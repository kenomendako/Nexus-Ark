"""最新通常テキスト応答の再生成に使う、隔離された text-only 入口。

このモジュールは通常の agent graph を再開しない。供給された表示用の
テキスト履歴と ``SystemPrompt.txt`` だけをモデルへ渡し、ツールや RAG、
記憶更新などを持たないモデル呼び出しを行う。保存・対象発言の
同時実行制御・旧返答の保持は呼び出し側の再生成サービスが担当する。
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

import config_manager
import constants
import gemini_retry_policy
from api.chat_attachment_limits import MAX_USER_ATTACHMENTS
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage


logger = logging.getLogger(__name__)
_GEMINI_REQUEST_TIMEOUT_SECONDS = 180
_TIMEOUT_RETRY_DELAY_SECONDS = 2


class TextRegenerationError(ValueError):
    """呼出し段階や応答検証の失敗を、値を含まないコードで伝える。"""

    def __init__(self, message: str, code: str = "regeneration_model_setup_failed"):
        self.code = code
        super().__init__(message)


def _provider_failure_code(error: Exception) -> str:
    # SDKラッパーを辿る場合も、コードだけを採用して例外の本文は保存しない。
    cause: BaseException | None = error
    for _ in range(4):
        if cause is None:
            break
        status = getattr(cause, "status_code", None) or getattr(cause, "code", None)
        if not isinstance(status, int):
            status = getattr(getattr(cause, "response", None), "status_code", None)
        if status == 429:
            return "regeneration_rate_limited"
        if status in (401, 403):
            return "regeneration_provider_auth_failed"
        if status in (408, 504) or isinstance(cause, TimeoutError) or "timeout" in type(cause).__name__.lower():
            return "regeneration_provider_timeout"
        if isinstance(status, int) and 500 <= status <= 599:
            return "regeneration_provider_unavailable"
        cause = cause.__cause__ or cause.__context__
    return "regeneration_provider_request_failed"


# 会話ログに埋め込まれる内部輸送・思考・添付の表現は、そのまま再送しない。
_INTERNAL_MARKER_RE = re.compile(
    r"(?:"
    r"\[/?\s*THOUGHTS?\b|"
    r"\[/?\s*RAW_RESULT\b|"
    r"</?\s*thinking\b|"
    r"<\s*(?:persona_emotion|memory_trace|entity_memory_trace)\b|"
    r"\[\s*(?:VIEW_IMAGE|Generated\s+Image|ファイル添付)\s*:|"
    r"##\s*SYSTEM\s*:"
    r")",
    re.IGNORECASE,
)

_RESPONSE_ATTACHMENT_KEYS = frozenset(
    {"attachment", "attachments", "image", "images", "audio", "video", "media", "files"}
)


def _room_name(room_id: str) -> str:
    if not isinstance(room_id, str) or not room_id.strip():
        raise TextRegenerationError("room_id が空です。")
    name = room_id.strip()
    # ルーム名はディレクトリ名だけを受け付け、別ルーム・任意パスを読まない。
    if name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
        raise TextRegenerationError("不正な room_id です。")
    return name


def _validate_history(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    if not isinstance(messages, list) or not messages:
        raise TextRegenerationError("表示用の会話履歴が必要です。")

    validated: list[dict[str, str]] = []
    for index, item in enumerate(messages):
        if not isinstance(item, dict) or set(item) != {"role", "content"}:
            raise TextRegenerationError(f"履歴 {index} は role と content だけを持つ必要があります。")
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "agent"} or not isinstance(content, str):
            raise TextRegenerationError(f"履歴 {index} は user/agent の可視テキストではありません。")
        if not content.strip() or _INTERNAL_MARKER_RE.search(content):
            raise TextRegenerationError(f"履歴 {index} に空本文または内部マーカーがあります。")
        validated.append({"role": role, "content": content})
    return validated


def _load_system_prompt(room_id: str) -> str:
    base = Path(constants.ROOMS_DIR).resolve()
    room_path = Path(constants.ROOMS_DIR) / room_id
    # ルームディレクトリ自体とSystemPromptのsymlinkを許可しない。resolve後に
    # base配下だけを確認すると、base内の別ルームへのsymlinkも見逃さない。
    if room_path.is_symlink():
        raise TextRegenerationError("ルーム境界を確認できないためSystemPromptを読み取れません。")
    resolved_room = room_path.resolve()
    if resolved_room.parent != base or resolved_room.name != room_id:
        raise TextRegenerationError("ルーム境界を確認できないためSystemPromptを読み取れません。")
    path = resolved_room / "SystemPrompt.txt"
    try:
        if path.is_symlink() or path.resolve().parent != resolved_room:
            raise TextRegenerationError("SystemPromptのsymlinkは読み取れません。")
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise TextRegenerationError("SystemPrompt.txt を読み取れません。") from exc


def _effective_model_name(room_id: str) -> tuple[str, dict[str, Any]]:
    try:
        settings = config_manager.get_effective_settings(
            room_id, global_model_from_ui=config_manager.get_current_global_model(),
        )
    except Exception as exc:
        raise TextRegenerationError("通常応答の設定を読み取れません。") from exc
    if not isinstance(settings, dict):
        settings = {}
    else:
        settings = dict(settings)
    try:
        active_provider = config_manager.get_active_provider(room_id)
    except Exception as exc:
        raise TextRegenerationError("通常応答のプロバイダを確認できません。") from exc
    if active_provider == "claude_subscription":
        # Claude Agent SDKは専用実行経路であり、ここでtext-only/no-toolsを
        # 証明できないため、限定再生成では対象外にする。
        raise TextRegenerationError("Claude Agent SDKの再生成は今回の限定対象外です。")
    # 個別設定の選択を後段の接続引数とusage計上へ引き継ぐ。
    # 内部のprovider値はAPI応答へ返さない。
    settings["_active_provider"] = active_provider
    model_name = settings.get("model_name")
    if not isinstance(model_name, str) or not model_name.strip():
        model_name = config_manager.get_current_global_model()
    if not isinstance(model_name, str) or not model_name.strip():
        raise TextRegenerationError("通常応答のモデルが設定されていません。")
    return model_name.strip(), settings


def _effective_gemini_connection(room_id: str) -> dict[str, Any]:
    """Factoryとusage ledgerで同じGemini接続snapshotを使う。"""
    try:
        import gemini_connection

        connection = gemini_connection.get_connection(room_name=room_id)
        if not isinstance(connection, dict):
            raise TextRegenerationError("通常応答の接続先が不正です。")
        return dict(connection)
    except Exception as exc:
        raise TextRegenerationError("通常応答の接続先を固定できません。") from exc


def _openai_generation_config(settings: dict[str, Any]) -> dict[str, Any] | None:
    """ルーム個別OpenAI設定から、factoryが読む項目だけを移送する。"""
    room_settings = settings.get("openai_settings")
    if not isinstance(room_settings, dict) or not room_settings.get("base_url"):
        return None
    allowed = {"base_url", "api_key", "name", "temperature", "top_p", "max_tokens"}
    sanitized = {key: room_settings[key] for key in allowed if key in room_settings and room_settings[key] is not None}
    return {"openai_settings": sanitized} if sanitized.get("base_url") else None


def _response_text(response: Any) -> str:
    if response is None:
        raise TextRegenerationError("モデル応答が空です。", "regeneration_empty_output")
    if getattr(response, "tool_calls", None):
        raise TextRegenerationError("text-only 再生成でツール呼び出しを受け取りました。", "regeneration_output_unsupported")
    if getattr(response, "invalid_tool_calls", None):
        raise TextRegenerationError("不正なツール呼び出しを含む応答は保存できません。", "regeneration_output_unsupported")

    for key in _RESPONSE_ATTACHMENT_KEYS:
        if getattr(response, key, None):
            raise TextRegenerationError("添付を含む応答は通常テキスト再生成の対象外です。", "regeneration_output_unsupported")
    additional_kwargs = getattr(response, "additional_kwargs", None)
    if isinstance(additional_kwargs, dict):
        if any(additional_kwargs.get(key) for key in _RESPONSE_ATTACHMENT_KEYS):
            raise TextRegenerationError("添付を含む応答は通常テキスト再生成の対象外です。", "regeneration_output_unsupported")
        if any(additional_kwargs.get(key) for key in ("tool_calls", "invalid_tool_calls", "function_call")):
            raise TextRegenerationError("tool metadataを含む応答は保存できません。", "regeneration_output_unsupported")

    content = getattr(response, "content", None)
    if isinstance(content, str):
        text = content
    elif isinstance(content, (list, tuple)):
        text_parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                raise TextRegenerationError("応答ブロックの形式が不正です。", "regeneration_output_unsupported")
            if any(
                block.get(key)
                for key in (*_RESPONSE_ATTACHMENT_KEYS, "tool_calls", "invalid_tool_calls", "function_call")
            ):
                raise TextRegenerationError("tool metadataまたは添付を含む応答は保存できません。", "regeneration_output_unsupported")
            # 通常modelの内部推論は可視の発言ではない。署名も履歴へ戻さず、
            # 可視textだけを単一AGENTへ保存する。tool／mediaは上で拒否する。
            if block.get("type") in {"thinking", "reasoning", "redacted_thinking"} or (
                block.get("type") in {"text", "output_text"} and block.get("thought") is True
            ):
                continue
            if block.get("type") not in {"text", "output_text"}:
                raise TextRegenerationError("非テキストの応答ブロックは保存できません。", "regeneration_output_unsupported")
            block_text = block.get("text")
            if not isinstance(block_text, str):
                raise TextRegenerationError("テキストブロックの本文が不正です。", "regeneration_output_unsupported")
            text_parts.append(block_text)
        text = "".join(text_parts)
    else:
        raise TextRegenerationError("モデル応答の本文が通常のテキストではありません。", "regeneration_output_unsupported")

    text = text.strip()
    if not text:
        raise TextRegenerationError("モデル応答が空です。", "regeneration_empty_output")
    if _INTERNAL_MARKER_RE.search(text):
        raise TextRegenerationError("空本文または内部マーカーを含む応答は保存できません。", "regeneration_output_unsupported")
    return text


def _record_usage(response: Any, llm: Any, model_name: str, settings: dict[str, Any]) -> None:
    """既存ledgerへ一回分だけ記録する。記録失敗で本文の契約を変えない。"""
    try:
        import usage_ledger
        from llm_factory import _usage_route_metadata

        api_key_name = settings.get("api_key_name") or getattr(
            config_manager, "initial_api_key_name_global", ""
        )
        usage_ledger.record_response(
            response,
            model_name,
            "chat",
            extra_usage=_usage_route_metadata(llm, settings.get("gemini_connection")),
            api_key_name=api_key_name or "",
        )
    except Exception:
        # Usage ledger は観測用であり、再生成の旧返答保全を妨げない。
        return


def generate_text(
    room_id: str,
    messages: list[dict[str, str]],
    *,
    image_urls: tuple[str, ...] = (),
    attachment_parts: tuple[dict[str, Any], ...] = (),
) -> dict[str, str]:
    """供給された可視テキストだけから、通常応答モデルを一回だけ呼び出す。

    ``messages`` は ``{"role": "user"|"agent", "content": str}`` のみを
    受け付ける。ツール、添付、内部メタデータ、履歴検索、要約、動機づけ更新は
    この入口には存在しない。モデルが契約外の応答を返した場合は例外にして、
    呼び出し側が旧返答を保留できるようにする。
    """
    room_name = _room_name(room_id)
    validated = _validate_history(messages)
    model_name, settings = _effective_model_name(room_name)
    settings = dict(settings)
    active_provider = settings.pop("_active_provider", None)
    is_google_provider = str(active_provider or "").strip().lower() in {
        "google", "google (gemini)", "google (gemini native)", "gemini",
    }
    if is_google_provider:
        settings["gemini_connection"] = _effective_gemini_connection(room_name)
    system_prompt = _load_system_prompt(room_name)

    prompt_messages = []
    if system_prompt:
        prompt_messages.append(SystemMessage(content=system_prompt))
    for index, item in enumerate(validated):
        if item["role"] == "agent":
            prompt_messages.append(AIMessage(content=item["content"]))
        elif (image_urls or attachment_parts) and index == len(validated) - 1:
            if len(image_urls) > MAX_USER_ATTACHMENTS or any(not url.startswith(("data:image/png;base64,", "data:image/jpeg;base64,",
                                                               "data:image/webp;base64,")) for url in image_urls):
                raise TextRegenerationError("元の画像添付を確認できませんでした。", "regeneration_original_attachment")
            if not isinstance(attachment_parts, (list, tuple)) or len(image_urls) + len(attachment_parts) > MAX_USER_ATTACHMENTS:
                raise TextRegenerationError("元の添付を確認できませんでした。", "regeneration_original_attachment")
            for part in attachment_parts:
                if not isinstance(part, dict) or part.get("type") not in {"image_url", "file", "text"}:
                    raise TextRegenerationError("元の添付を確認できませんでした。", "regeneration_original_attachment")
            prompt_messages.append(HumanMessage(content=[
                {"type": "text", "text": item["content"]},
                *({"type": "image_url", "image_url": {"url": url}} for url in image_urls),
                *attachment_parts,
            ]))
        else:
            prompt_messages.append(HumanMessage(content=item["content"]))

    return _invoke_prepared(room_name, model_name, settings, active_provider, is_google_provider, prompt_messages)


def generate_from_final_input(room_id: str, checkpoint) -> dict[str, str]:
    from gemini_connection import connection_id
    from gemini_model_features import normalize_model_name

    room_name = _room_name(room_id)
    saved_model, saved_connection, prompt_messages = checkpoint
    model_name, settings = _effective_model_name(room_name)
    settings = dict(settings)
    provider = settings.pop("_active_provider", None)
    is_google = provider == "google"
    same_connection = False
    if is_google:
        settings["gemini_connection"] = _effective_gemini_connection(room_name)
        same_connection = connection_id(settings["gemini_connection"]) == saved_connection
    if not same_connection or normalize_model_name(model_name) != saved_model:
        from agent.graph import _flatten_tool_call_history_for_model

        prompt_messages = [message.model_copy(deep=True) for message in prompt_messages]
        for message in prompt_messages:
            # Tool results stay in the conversation as text/media. Provider
            # signatures and original tool metadata must not cross models.
            message.additional_kwargs = {}
            if isinstance(message, AIMessage):
                message.invalid_tool_calls = []
            if isinstance(message.content, list):
                message.content = [
                    {key: value for key, value in part.items() if key not in {"extras", "signature", "thought_signature"}}
                    if isinstance(part, dict) else part
                    for part in message.content
                    if not isinstance(part, dict) or (
                        not part.get("thought") and part.get("type") not in {"thinking", "thought", "reasoning"}
                    )
                ]
        prompt_messages = _flatten_tool_call_history_for_model(
            prompt_messages, model_name, saved_connection, force_plain=True,
        )
    return _invoke_prepared(room_name, model_name, settings, provider, is_google, prompt_messages)


def _invoke_prepared(room_name, model_name, settings, active_provider, is_google_provider, prompt_messages):
    # response_model=True だけを継承し、通常のagent実行は再開しない。
    # gemini_cached_content=None は明示キャッシュの生成・再利用を禁止するための指定。
    from llm_factory import LLMFactory

    factory_kwargs = {
        "model_name": model_name,
        "room_name": room_name,
        "response_model": True,
        "max_retries": 0,
        "gemini_cached_content": None,
    }
    if is_google_provider:
        factory_kwargs["gemini_connection_config"] = settings["gemini_connection"]
        factory_kwargs["gemini_request_timeout"] = _GEMINI_REQUEST_TIMEOUT_SECONDS
    elif str(active_provider or "").strip().lower() == "openai":
        generation_config = _openai_generation_config(settings)
        if generation_config is not None:
            factory_kwargs["generation_config"] = generation_config

    developer = is_google_provider and settings["gemini_connection"].get("backend") == "developer"
    common = config_manager.CONFIG_GLOBAL
    rotation = gemini_retry_policy.rotation_enabled(settings, common)
    paid_keys = common.get("paid_api_key_names", [])
    key_name = config_manager.get_active_gemini_api_key_name(room_name, model_name=model_name) if developer else None
    attempted_keys = {key_name} if key_name else set()
    retries_used = 0
    unavailable_retries_used = 0
    timeout_retried = False
    attempt = 0
    while True:
        if key_name:
            factory_kwargs["api_key"] = config_manager.GEMINI_API_KEYS.get(key_name)
        try:
            llm = LLMFactory.create_chat_model(**factory_kwargs)
            if llm is None:
                raise ValueError("missing chat model")
        except Exception as exc:
            raise TextRegenerationError("再生成用のモデルを準備できませんでした。") from exc
        attempt += 1
        print(f"[再生成] モデル呼び出し開始（試行 {attempt}）", flush=True)
        started = time.monotonic()
        try:
            response = llm.invoke(prompt_messages)
        except Exception as exc:
            code = _provider_failure_code(exc)
            if code == "regeneration_provider_request_failed":
                from agent.graph import _is_model_image_unsupported_error

                if _is_model_image_unsupported_error(exc):
                    code = "regeneration_image_unsupported"
            elapsed = time.monotonic() - started
            print(f"[再生成] モデル呼び出し失敗（試行 {attempt}、{elapsed:.1f}秒、{code}）", flush=True)
            if is_google_provider and code == "regeneration_provider_timeout" and not timeout_retried:
                timeout_retried = True
                print(f"[再生成] {_TIMEOUT_RETRY_DELAY_SECONDS}秒後にタイムアウトを再試行します。", flush=True)
                time.sleep(_TIMEOUT_RETRY_DELAY_SECONDS)
                continue
            if key_name and code == "regeneration_provider_unavailable":
                delay = gemini_retry_policy.unavailable_delay(unavailable_retries_used)
                if delay is not None:
                    unavailable_retries_used += 1
                    logger.info("再生成: 接続先の一時障害。%s秒後に同じキーで再試行します。", delay)
                    time.sleep(delay)
                    continue
            if key_name and code == "regeneration_rate_limited" and key_name in paid_keys:
                delay = gemini_retry_policy.paid_quota_delay(retries_used)
                if delay is not None:
                    retries_used += 1
                    logger.info("再生成: 有料キーの割り当て制限。%s秒後に再試行します。", delay)
                    time.sleep(delay)
                    continue
            if rotation and key_name and retries_used < gemini_retry_policy.MAX_RETRIES and code in {
                "regeneration_provider_unavailable", "regeneration_rate_limited",
            }:
                if code == "regeneration_rate_limited":
                    cause = exc.__cause__ or exc
                    config_manager.mark_key_as_exhausted(
                        key_name, model_name=model_name,
                        limit_type=gemini_retry_policy.classify_quota_limit(str(cause)),
                    )
                next_key = config_manager.get_next_available_gemini_key(
                    current_exhausted_key=key_name, excluded_keys=attempted_keys, model_name=model_name,
                )
                if next_key and next_key not in attempted_keys and config_manager.GEMINI_API_KEYS.get(next_key):
                    attempted_keys.add(next_key)
                    key_name = next_key
                    retries_used += 1
                    unavailable_retries_used = 0
                    delay = gemini_retry_policy.rotation_delay(retries_used)
                    logger.info("再生成: %s。%s秒後に別のキーで再試行します。", code, delay)
                    time.sleep(delay)
                    continue
            raise TextRegenerationError("モデルへの再生成リクエストに失敗しました。", code) from exc
        print(f"[再生成] モデル応答を受信（試行 {attempt}、{time.monotonic() - started:.1f}秒）", flush=True)
        if key_name:
            settings["api_key_name"] = key_name
        _record_usage(response, llm, model_name, settings)
        return {"text": _response_text(response), "model": model_name}
