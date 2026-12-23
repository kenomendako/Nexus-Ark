"""埋め込みモデルとClaudeの選択肢・説明表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_internal_embedding_provider_change(provider: str):
    """
    エンベディングプロバイダが変更されたときにモデルリストを更新する。
    """
    from . import config_manager, gr

    choices = []
    default_val = ""

    if provider == "google":
        choices = [
            ("gemini-embedding-2 (最新・推奨)", "gemini-embedding-2"),
            ("gemini-embedding-001 (旧推奨・8月廃止予定)", "gemini-embedding-001")
        ]
        current = config_manager.get_internal_model_settings().get("embedding_model", "")
        default_val = current if current in ["gemini-embedding-2", "gemini-embedding-001"] else "gemini-embedding-2"
    elif provider == "openai":
        choices = [
            ("text-embedding-3-small (安価・高速)", "text-embedding-3-small"),
            ("text-embedding-3-large (高精度)", "text-embedding-3-large"),
            ("text-embedding-ada-002 (旧式)", "text-embedding-ada-002")
        ]
        default_val = "text-embedding-3-small"
    elif provider == "local":
        choices = [
            ("multilingual-e5-large (推奨)", "intfloat/multilingual-e5-large"),
            ("multilingual-e5-base", "intfloat/multilingual-e5-base"),
            ("multilingual-e5-small", "intfloat/multilingual-e5-small")
        ]
        default_val = "intfloat/multilingual-e5-large"

    return gr.update(choices=choices, value=default_val)


def _claude_subscription_model_choices(models: list[dict]) -> list[tuple[str, str]]:
    choices: list[tuple[str, str]] = []
    for model in models:
        value = str(model.get("value") or "").strip()
        if not value:
            continue
        display_name = str(model.get("displayName") or value).strip()
        choices.append((f"{display_name} ({value})", value))
    return choices


def _claude_subscription_model_descriptions(models: list[dict], *, fallback: bool, auth_source: str | None = None) -> str:
    lines = []
    if fallback:
        lines.append("⚠️ モデル一覧を取得できなかったため、既定リストを表示しています。")
    else:
        lines.append(f"✅ Claudeサブスクリプションのモデル一覧を取得しました（auth.source: `{auth_source or 'unknown'}`）。")
    for model in models[:8]:
        value = str(model.get("value") or "").strip()
        display_name = str(model.get("displayName") or value).strip()
        description = str(model.get("description") or "").strip()
        if description:
            lines.append(f"- `{value}`: {display_name} - {description}")
        else:
            lines.append(f"- `{value}`: {display_name}")
    if len(models) > 8:
        lines.append(f"- ...ほか {len(models) - 8} 件")
    return "\n".join(lines)
