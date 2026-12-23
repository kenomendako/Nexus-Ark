"""Lite出発前の確認内容の検査と表示。"""

from typing import Any

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _lite_snapshot_safety_check(snapshot: dict[str, Any]) -> tuple[bool, str]:
    """生成済みsnapshotへ秘密らしい値やローカル絶対パスがないことを再検査する。"""
    from . import json, lite_travel

    serialized = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
    if lite_travel._SECRET_VALUE_PATTERN.search(serialized):
        return False, "秘密情報らしい値が見つかりました。ペルソナ設定と記憶を確認してください。"
    if lite_travel._ABSOLUTE_PATH_PATTERN.search(serialized):
        return False, "PC内の絶対パスが見つかりました。ペルソナ設定と記憶を確認してください。"
    return True, "秘密情報とPC内パスは検出されませんでした。"


def build_lite_departure_summary(snapshot: dict[str, Any], preview_expires_at: str) -> str:
    """生JSONを読まずに出発内容を判断できる一般向け要約を返す。"""
    from . import _lite_snapshot_safety_check, html, lite_travel

    personas = snapshot.get("personas") if isinstance(snapshot.get("personas"), list) else []
    names = [
        html.escape(str(item.get("persona_display_name") or item.get("persona_id") or "名称未設定"))
        for item in personas
        if isinstance(item, dict)
    ]
    parallel_count = sum(
        1 for item in personas
        if isinstance(item, dict) and item.get("presence_mode") == "parallel"
    )
    presence = (
        f"{parallel_count}人は本体にも残り、{len(personas) - parallel_count}人は本体で休みます。"
        if parallel_count
        else "全員、本体では帰宅まで休みます。"
    )
    safe, safety_message = _lite_snapshot_safety_check(snapshot)
    if not safe:
        raise lite_travel.LiteTravelError(safety_message)
    created_at = html.escape(str(snapshot.get("created_at") or "未記録"))
    expires_at = html.escape(preview_expires_at)
    section_lines = []
    for item in personas:
        if not isinstance(item, dict):
            continue
        label = html.escape(str(item.get("persona_display_name") or item.get("persona_id") or "名称未設定"))
        prompt_chars = len(str(item.get("system_prompt") or ""))
        memory_chars = len(str(item.get("core_memory") or ""))
        episodic_chars = len(str(item.get("episodic_summary") or ""))
        messages = item.get("recent_messages") if isinstance(item.get("recent_messages"), list) else []
        message_chars = sum(len(str(message.get("content") or "")) for message in messages if isinstance(message, dict))
        section_lines.append(
            f"  - **{label}:** システムプロンプト {prompt_chars:,}文字 / コアメモリ {memory_chars:,}文字 / "
            f"エピソード記憶 {episodic_chars:,}文字 / 直近の会話 {len(messages)}件・{message_chars:,}文字"
        )
    section_summary = "\n".join(section_lines) if section_lines else "  - 内容を取得できませんでした。"
    return (
        "### 出発前の確認\n"
        f"- **一緒に行く人:** {len(names)}人（{'、'.join(names)}）\n"
        f"- **本体での過ごし方:** {presence}\n"
        "- **持ち出す情報と量:**\n"
        f"{section_summary}\n"
        f"- **作成時刻:** `{created_at}`\n"
        f"- **この確認の有効期限:** `{expires_at}`（またはルームを切り替えるまで）\n"
        f"- **安全検査:** ✅ {html.escape(safety_message)}"
    )
