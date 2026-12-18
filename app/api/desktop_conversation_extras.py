"""独自UI Phase 2B: トークン数表示・過去添付再利用・ユーザー用画像生成。"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import gemini_explicit_cache_manager
import pricing
import room_manager
import usage_ledger
import utils
from api import service
from api.chat_execution_service import attachment_metadata
from api.chat_history_search import conversation_search_paths
from api.record_notes import RecordNotesError, room_root
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

_THOUGHT_TAG_RE = re.compile(r"\[THOUGHT\].*?\[/THOUGHT\]", re.DOTALL | re.IGNORECASE)
_IMAGE_GEN_PATH_RE = re.compile(r"\[Generated Image:\s*(.*?)\]", re.DOTALL)

_ALLOWED_ATTACHMENT_DIRS: tuple[tuple[str, str], ...] = (
    ("attachments/api_uploads/chat_attachments", "upload"),
    ("attachments/api_uploads", "upload"),
    ("attachments", "legacy_attachment"),
    ("generated_images", "generated"),
    ("user_generated_images", "user_generated"),
)

_IMAGE_PROVIDERS = ("gemini", "openai", "pollinations", "huggingface")
_DEFAULT_IMAGE_MODELS: dict[str, list[str]] = {
    "gemini": ["gemini-2.5-flash-image", "gemini-3-pro-image-preview"],
    "openai": ["gpt-image-1", "dall-e-3"],
    "pollinations": ["flux", "zimage", "klein", "gptimage", "kontext"],
    "huggingface": ["black-forest-labs/FLUX.1-schnell"],
}


class ActivatePastAttachmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1000)


class UserImageTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["save", "delete"]
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: str = Field(min_length=1, max_length=120)
    instruction: str | None = Field(default=None, max_length=2000)


class UserImagePromptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=2000)


class UserImageGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=4000)
    provider: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=300)
    profile_name: str | None = Field(default=None, max_length=200)
    reference_paths: list[str] = Field(default_factory=list, max_length=8)
    use_scene_reference: bool = False


def _validate_room(room: str) -> Path:
    if room_manager.is_system_room_dir(room):
        raise RecordNotesError("invalid_room", "ルームを確認できません。", 404)
    return room_root(room)


def _format_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _read_ledger_fallback(room: str) -> dict[str, Any]:
    ledger_dir = Path(usage_ledger.USAGE_LOG_DIR)
    if not ledger_dir.is_dir():
        return {}
    now = datetime.datetime.now().astimezone()
    prev_month = (now.replace(day=1) - datetime.timedelta(days=1))
    candidates = [
        ledger_dir / f"usage_{now.strftime('%Y-%m')}.jsonl",
        ledger_dir / f"usage_{prev_month.strftime('%Y-%m')}.jsonl",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw_line in reversed(lines):
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                entry = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            if entry.get("source") == "chat" and entry.get("room") == room:
                return entry
    return {}


def _explicit_cache_standing_text(room: str) -> tuple[bool, str]:
    try:
        enabled = bool(gemini_explicit_cache_manager.is_enabled_for_room(room))
        if not enabled:
            return False, ""
        reason = gemini_explicit_cache_manager.get_disabled_reason(room)
        if reason:
            return True, "💾 明示キャッシュ ⚠️（条件未達で無効）"
        return True, "💾 明示キャッシュ ON（有料・待機中）"
    except Exception:
        return False, ""


def _format_cache_and_cost(usage: dict[str, Any]) -> str:
    parts: list[str] = []
    if "cache_total_input_tokens" in usage or "cache_read_tokens" in usage:
        cache_read = _format_int(usage.get("cache_read_tokens"))
        cache_create = _format_int(usage.get("cache_creation_tokens"))
        total_input = _format_int(usage.get("cache_total_input_tokens") or usage.get("total_input_tokens"))
        cache_mode = str(usage.get("cache_mode") or "").strip()
        is_paid_explicit = usage.get("cache_paid") is True or cache_mode == "gemini_explicit"
        paid_prefix = "有料・" if is_paid_explicit else ""
        cache_label = (
            "明示キャッシュ"
            if cache_mode == "gemini_explicit"
            else ("暗黙キャッシュ" if cache_mode == "gemini_implicit" else "キャッシュ")
        )
        if is_paid_explicit and usage.get("cache_just_created") is True:
            written = cache_read or cache_create or total_input
            parts.append(f"💾 明示キャッシュ 新規登録（有料・書込 {written:,}）")
        elif cache_read > 0 and total_input > 0:
            hit_rate = max(0, min(100, round((cache_read / total_input) * 100)))
            static_tokens = _format_int(usage.get("cache_static_tokens") or usage.get("cache_cached_tokens"))
            static_hit = ""
            if is_paid_explicit and static_tokens > 0:
                static_rate = max(0, min(100, round((cache_read / static_tokens) * 100)))
                static_hit = f"{static_rate}%（静的部）/"
            parts.append(f"💾 {cache_label} ヒット {static_hit}総入力比{hit_rate}%（{paid_prefix}読込 {cache_read:,}）")
        elif cache_create > 0:
            parts.append(f"💾 {cache_label} 初回書込（{paid_prefix}{cache_create:,}）")
        elif is_paid_explicit:
            parts.append("💾 明示キャッシュ 未ヒット（有料）")
        else:
            parts.append(f"💾 {cache_label} 未ヒット")

    try:
        estimate = pricing.estimate_turn_cost(usage)
    except Exception:
        estimate = None
    if estimate and estimate.get("cost") is not None:
        cost_str = pricing.format_usd_estimate(float(estimate["cost"]))
        if estimate.get("cost_estimate_basis") == "provider_reported":
            parts.append(f"💰 報告 {cost_str}")
        else:
            parts.append(f"💰 概算 {cost_str}")
    return "".join(f" / {item}" for item in parts)


def get_token_usage(room: str) -> dict[str, Any]:
    """直近のチャット実送信トークン数と明示キャッシュ状態を返す。"""
    _validate_room(room)
    usage = service.get_room_last_token_usage(room)
    if not usage:
        usage = _read_ledger_fallback(room)

    prompt_tokens = _format_int(
        usage.get("prompt_tokens")
        or usage.get("prompt")
        or usage.get("input_tokens")
        or usage.get("prompt_token_count")
    )
    completion_tokens = _format_int(
        usage.get("completion_tokens")
        or usage.get("completion")
        or usage.get("output_tokens")
        or usage.get("candidates_token_count")
    )
    total_tokens = _format_int(
        usage.get("total_tokens")
        or usage.get("total")
        or usage.get("total_token_count")
    )
    if not total_tokens and (prompt_tokens or completion_tokens):
        total_tokens = prompt_tokens + completion_tokens

    explicit_enabled, standing_text = _explicit_cache_standing_text(room)
    has_usage = bool(usage and (prompt_tokens > 0 or total_tokens > 0))
    if has_usage:
        summary_text = f"実入力: {prompt_tokens:,} / 実合計: {total_tokens:,}{_format_cache_and_cost(usage)}"
    else:
        summary_text = standing_text

    return {
        "room_id": room,
        "has_usage": has_usage,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cache_read_tokens": _format_int(usage.get("cache_read_tokens")),
        "cache_creation_tokens": _format_int(usage.get("cache_creation_tokens")),
        "cache_mode": str(usage.get("cache_mode") or ""),
        "explicit_cache_enabled": explicit_enabled,
        "model": str(usage.get("model_name") or usage.get("model") or ""),
        "timestamp": str(usage.get("timestamp") or usage.get("ts") or ""),
        "summary_text": summary_text,
    }


def _has_symlink_component(base: Path, target: Path) -> bool:
    current = target
    while True:
        if current.is_symlink():
            return True
        if current == base:
            return False
        if current.parent == current:
            return True
        current = current.parent


def _resolve_allowed_room_file(root: Path, raw_path: str) -> tuple[Path, str, dict[str, Any]]:
    raw = str(raw_path or "").strip()
    if not raw:
        raise RecordNotesError("invalid_attachment", "ファイルパスを指定してください。", 422)
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    if _has_symlink_component(root, candidate):
        raise RecordNotesError("invalid_attachment", "シンボリックリンクは指定できません。", 422)
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise RecordNotesError("attachment_not_found", "指定されたファイルが見つかりません。", 404) from exc
    if not resolved.is_file():
        raise RecordNotesError("invalid_attachment", "指定されたパスはファイルではありません。", 422)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise RecordNotesError("invalid_attachment", "他ルームやルーム外のファイルは指定できません。", 422) from exc

    matched_source = ""
    for subdir, source_kind in _ALLOWED_ATTACHMENT_DIRS:
        allowed_dir = (root / subdir).resolve(strict=False)
        if resolved.is_relative_to(allowed_dir):
            matched_source = source_kind
            break
    if not matched_source:
        raise RecordNotesError("invalid_attachment", "添付として許可されたフォルダ内のファイルのみ指定できます。", 422)

    try:
        meta = attachment_metadata(resolved)
    except ValueError as exc:
        raise RecordNotesError("invalid_attachment", str(exc), 422) from exc
    return resolved, resolved.relative_to(root).as_posix(), meta


def list_past_attachments(room: str, limit: int = 40) -> dict[str, Any]:
    """ルーム内の過去添付・生成画像一覧を新しい順に返す。"""
    root = _validate_room(room)
    capped = max(1, min(int(limit or 40), 100))
    collected: list[tuple[int, dict[str, Any]]] = []
    seen_paths: set[str] = set()

    for subdir, source_kind in _ALLOWED_ATTACHMENT_DIRS:
        base_dir = root / subdir
        if not base_dir.is_dir() or _has_symlink_component(root, base_dir):
            continue
        candidates: list[Path] = []
        try:
            for entry in base_dir.iterdir():
                if entry.name.startswith(".") or entry.is_symlink():
                    continue
                if entry.is_file():
                    candidates.append(entry)
                elif subdir == "attachments/api_uploads/chat_attachments" and entry.is_dir():
                    for nested in entry.iterdir():
                        if not nested.name.startswith(".") and not nested.is_symlink() and nested.is_file():
                            candidates.append(nested)
        except OSError:
            continue

        for file_path in candidates:
            try:
                resolved = file_path.resolve(strict=True)
                if not resolved.is_relative_to(root):
                    continue
                rel = resolved.relative_to(root).as_posix()
                if rel in seen_paths:
                    continue
                stat = resolved.stat()
                meta = attachment_metadata(resolved)
            except (OSError, ValueError):
                continue
            seen_paths.add(rel)
            modified_at = datetime.datetime.fromtimestamp(stat.st_mtime, tz=datetime.timezone.utc).astimezone().isoformat(timespec="seconds")
            collected.append(
                (
                    stat.st_mtime_ns,
                    {
                        "path": rel,
                        "name": resolved.name,
                        "media_type": meta["media_type"],
                        "size": meta["size"],
                        "modified_at": modified_at,
                        "source": source_kind,
                        "is_image": str(meta["media_type"]).startswith("image/"),
                    },
                )
            )

    collected.sort(key=lambda item: item[0], reverse=True)
    items = [entry for _, entry in collected[:capped]]
    return {"room_id": room, "items": items, "total": len(collected)}


def activate_past_attachment(room: str, request: ActivatePastAttachmentRequest) -> dict[str, Any]:
    """過去の添付または生成画像を次のチャット送信で使える状態へアクティブ化する。"""
    root = _validate_room(room)
    resolved, rel_path, meta = _resolve_allowed_room_file(root, request.path)
    api_uploads_root = (root / "attachments" / "api_uploads").resolve(strict=False)
    if resolved.is_relative_to(api_uploads_root):
        return {
            "attachment_id": rel_path,
            "name": resolved.name,
            "media_type": meta["media_type"],
            "size": meta["size"],
        }
    try:
        saved = service._save_upload_sync(
            room,
            resolved.name,
            meta["media_type"],
            resolved.read_bytes(),
            chat_attachment=True,
        )
        saved_rel = Path(saved.attachment_id).resolve(strict=True).relative_to(root).as_posix()
    except (OSError, ValueError) as exc:
        raise RecordNotesError("invalid_attachment", str(exc), 422) from exc
    return {
        "attachment_id": saved_rel,
        "name": resolved.name,
        "media_type": meta["media_type"],
        "size": meta["size"],
    }


def _resolve_scene_image(root: Path, room_cfg: dict[str, Any]) -> Path | None:
    raw = str(room_cfg.get("last_sent_scenery_image") or "").strip()
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    if _has_symlink_component(root, candidate):
        return None
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


_TEMPLATES = "user_image_gen_instruction_templates"
_SELECTED = "user_image_gen_selected_template_index"


def _template_options(config: dict) -> dict:
    raw = config.get(_TEMPLATES, [])
    templates = [
        {"name": row["name"], "instruction": row["instruction"]}
        for row in raw if isinstance(row, dict)
        and isinstance(row.get("name"), str) and isinstance(row.get("instruction"), str)
    ] if isinstance(raw, list) else []
    selected = _format_int(config.get(_SELECTED))
    return {
        "instruction_templates": templates,
        "selected_template_index": selected if selected < len(templates) else 0,
        "template_revision": value_revision(config, _TEMPLATES),
    }


def update_user_image_template(room: str, request: UserImageTemplateRequest) -> dict:
    """旧画面と共通の指示一覧を更新。表示できなかった既存項目は消さない。"""
    _validate_room(room)
    config = read_settings_json(constants.CONFIG_FILE)
    raw = config.get(_TEMPLATES, [])
    if not isinstance(raw, list) or len(raw) != len(_template_options(config)["instruction_templates"]):
        raise RecordNotesError("template_invalid", "保存済みのテンプレートを確認できません。", 422)
    name = request.name.strip()
    instruction = (request.instruction or "").strip()
    if not name or (request.action == "save" and not instruction):
        raise RecordNotesError("template_empty", "名前と指示を入力してください。", 422)
    rows = list(raw)
    matches = [i for i, row in enumerate(rows) if row["name"] == name]
    if len(matches) > 1:
        raise RecordNotesError("template_ambiguous", "同名のテンプレートが複数あります。", 422)
    try:
        if request.revision != value_revision(config, _TEMPLATES):
            raise SettingsConflictError
        if request.action == "delete":
            if not matches:
                raise RecordNotesError("template_missing", "削除対象がありません。", 404)
            rows.pop(matches[0])
            selected = 0
        elif matches:
            selected = matches[0]
            rows[selected] = {**rows[selected], "instruction": instruction}
        else:
            selected = len(rows)
            rows.append({"name": name, "instruction": instruction})
        updates = {_TEMPLATES: rows, _SELECTED: selected}
        config_manager.update_config_keys(updates, expected_value_hashes={
            _TEMPLATES: request.revision, _SELECTED: value_revision(config, _SELECTED),
        })
    except SettingsConflictError:
        raise RecordNotesError("template_conflict", "別の画面でテンプレートが変更されました。再読込してください。", 409) from None
    return _template_options(updates)


def get_user_image_gen_options(room: str) -> dict[str, Any]:
    """ユーザー用画像生成モーダル向けの初期値・モデル候補・テンプレートを返す。"""
    root = _validate_room(room)
    room_cfg = read_settings_json(root / "room_config.json")
    cfg = config_manager.CONFIG_GLOBAL
    raw_provider = str(cfg.get("image_generation_provider") or "gemini").strip()
    generation_disabled = raw_provider == "disabled"
    default_provider = raw_provider if raw_provider in _IMAGE_PROVIDERS else "gemini"
    default_model = str(cfg.get("image_generation_model") or "gemini-2.5-flash-image").strip()

    configured_models = cfg.get("available_image_models") if isinstance(cfg.get("available_image_models"), dict) else {}
    models_by_provider: dict[str, list[str]] = {}
    for prov in _IMAGE_PROVIDERS:
        raw_list = configured_models.get(prov)
        cleaned = [str(m).strip() for m in raw_list if isinstance(m, str) and str(m).strip()] if isinstance(raw_list, list) else []
        models_by_provider[prov] = list(dict.fromkeys(cleaned or _DEFAULT_IMAGE_MODELS[prov]))

    openai_profiles = list(config_manager.get_image_openai_profile_names() or [])
    openai_models_by_profile = {
        name: list(config_manager.get_image_models_for_openai_profile(name) or models_by_provider["openai"])
        for name in openai_profiles
    }

    from tools.image_tools import REFERENCE_IMAGE_LIMIT

    return {
        "room_id": room,
        "generation_disabled": generation_disabled,
        "default_provider": default_provider,
        "default_model": default_model,
        "models_by_provider": models_by_provider,
        "openai_profiles": openai_profiles,
        "openai_models_by_profile": openai_models_by_profile,
        **_template_options(read_settings_json(constants.CONFIG_FILE)),
        "reference_image_limit": int(REFERENCE_IMAGE_LIMIT),
        "has_scenery_image": _resolve_scene_image(root, room_cfg) is not None,
    }


def generate_user_image_prompt(room: str, request: UserImagePromptRequest) -> dict[str, Any]:
    """会話ログの直近文脈と指示から英語の画像生成プロンプトを作成する。"""
    root = _validate_room(room)
    instruction = request.instruction.strip()
    if not instruction:
        raise RecordNotesError("invalid_prompt_instruction", "依頼内容を入力してください。", 422)

    current_paths, _ = conversation_search_paths(root)
    recent_lines: list[str] = []
    for path in current_paths[-2:]:
        try:
            entries = utils.load_chat_log(str(path))
        except Exception:
            continue
        for entry in entries[-30:]:
            responder = str(entry.get("responder") or entry.get("role") or "Unknown")
            content = utils.extract_raw_text_from_html(str(entry.get("content") or ""))
            content = _THOUGHT_TAG_RE.sub("", content).strip()
            if content:
                recent_lines.append(f"{responder}: {content}")
    chat_context = "\n".join(recent_lines[-30:]) or f"(現在地: {utils.get_current_location(room) or '不明'})"

    system_prompt = (
        "あなたは画像生成AI（Gemini Image / Stable Diffusion / Flux等）のためのプロンプトエンジニアです。\n"
        "ユーザーから提供される「チャットログの断片」と「生成の指示」に基づき、最適な画像生成用プロンプト（英語）を1つだけ作成してください。\n\n"
        "**生成のルール**:\n"
        "1. 出力は「プロンプト文字列のみ」にしてください。解説や「Prompt:」などの接頭辞は不要です。\n"
        "2. 原則として英語で出力してください。\n"
        "3. チャットの文脈（場所、登場人物、雰囲気、現在の出来事）を反映してください。\n\n"
        f"**チャットログの断片**:\n{chat_context}\n\n"
        f"**ユーザーからの生成指示**:\n{instruction}"
    )

    from llm_factory import LLMFactory

    effective = config_manager.get_effective_settings(room)
    try:
        response, _used_key = LLMFactory.invoke_internal_llm(
            internal_role="processing",
            prompt=system_prompt,
            room_name=room,
            generation_config=effective,
        )
    except Exception as exc:
        raise RecordNotesError("prompt_generation_failed", "画像プロンプトを生成できませんでした。", 502) from exc

    generated_prompt = utils.get_content_as_string(response).strip()
    if not generated_prompt:
        raise RecordNotesError("prompt_generation_failed", "画像プロンプトを生成できませんでした（空応答）。", 502)
    if generated_prompt.startswith("```"):
        generated_prompt = re.sub(r"^```[a-zA-Z]*\n", "", generated_prompt)
        generated_prompt = re.sub(r"\n```$", "", generated_prompt)
    generated_prompt = generated_prompt.strip().strip('"').strip("'")
    return {"prompt": generated_prompt}


def _resolve_image_gemini_key(room: str) -> tuple[str, str]:
    cfg = config_manager.CONFIG_GLOBAL
    effective = config_manager.get_effective_settings(room)
    keys = cfg.get("gemini_api_keys")
    if not isinstance(keys, dict) or not keys:
        fallback_keys = getattr(config_manager, "GEMINI_API_KEYS", {})
        keys = fallback_keys if isinstance(fallback_keys, dict) else {}

    for candidate_name in (
        cfg.get("image_generation_api_key_name"),
        effective.get("api_key_name"),
        cfg.get("last_api_key_name"),
        cfg.get("default_gemini_api_key_name"),
        getattr(config_manager, "initial_api_key_name_global", ""),
    ):
        if isinstance(candidate_name, str) and candidate_name.strip():
            secret = keys.get(candidate_name.strip())
            if isinstance(secret, str) and secret.strip():
                return candidate_name.strip(), secret.strip()

    for name, secret in keys.items():
        if isinstance(name, str) and isinstance(secret, str) and secret.strip():
            return name, secret.strip()
    return "", ""


def generate_user_image(room: str, request: UserImageGenerateRequest) -> dict[str, Any]:
    """ユーザー指定のプロンプト・参照画像で画像を生成し、ルーム内相対パスを返す。"""
    root = _validate_room(room)
    prompt = request.prompt.strip()
    if not prompt:
        raise RecordNotesError("invalid_prompt", "プロンプトを入力してください。", 422)

    cfg = config_manager.CONFIG_GLOBAL
    provider = (request.provider or cfg.get("image_generation_provider") or "gemini").strip()
    if provider == "disabled":
        provider = "gemini"
    if provider not in _IMAGE_PROVIDERS:
        raise RecordNotesError("invalid_provider", "対応していない画像生成プロバイダーです。", 422)

    model = (request.model or "").strip() or None
    profile_name = (request.profile_name or "").strip() or None

    from tools.image_tools import REFERENCE_IMAGE_LIMIT, _generate_image_impl

    ref_paths: list[str] = []
    seen_refs: set[Path] = set()
    for raw_ref in request.reference_paths:
        resolved, _rel, meta = _resolve_allowed_room_file(root, raw_ref)
        if not str(meta["media_type"]).startswith("image/"):
            raise RecordNotesError("invalid_attachment", "参照画像には画像ファイルのみ指定できます。", 422)
        if resolved not in seen_refs:
            seen_refs.add(resolved)
            ref_paths.append(str(resolved))
        if len(ref_paths) >= REFERENCE_IMAGE_LIMIT:
            break

    if request.use_scene_reference and len(ref_paths) < REFERENCE_IMAGE_LIMIT:
        room_cfg = read_settings_json(root / "room_config.json")
        scene_path = _resolve_scene_image(root, room_cfg)
        if scene_path is not None and scene_path not in seen_refs:
            seen_refs.add(scene_path)
            ref_paths.append(str(scene_path))

    api_key_name, api_key = _resolve_image_gemini_key(room)
    try:
        result = _generate_image_impl(
            prompt=prompt,
            room_name=room,
            api_key=api_key,
            api_key_name=api_key_name or None,
            provider=provider,
            model_name=model,
            openai_profile_name=profile_name if provider == "openai" else None,
            save_subdir="user_generated_images",
            reference_image_paths=ref_paths or None,
        )
    except Exception as exc:
        raise RecordNotesError(
            "image_generation_failed",
            "画像を生成できませんでした。画像生成設定やAPIキーを確認してください。",
            502,
        ) from exc

    match = _IMAGE_GEN_PATH_RE.search(str(result or ""))
    if not match:
        raise RecordNotesError(
            "image_generation_failed",
            "画像を生成できませんでした。画像生成設定やAPIキーを確認してください。",
            502,
        )

    raw_generated = Path(match.group(1).strip()).expanduser()
    if not raw_generated.is_absolute():
        raw_generated = root / raw_generated
    try:
        resolved_gen = raw_generated.resolve(strict=True)
        resolved_gen.relative_to(root)
    except (OSError, ValueError) as exc:
        raise RecordNotesError("image_generation_failed", "生成された画像ファイルを確認できませんでした。", 502) from exc

    return {
        "path": resolved_gen.relative_to(root).as_posix(),
        "name": resolved_gen.name,
        "provider": provider,
        "model": model or "",
        "reference_count": len(ref_paths),
    }
