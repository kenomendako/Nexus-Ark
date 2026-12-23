"""Googleカレンダーの接続状態と選択肢の表示。"""

import gradio as gr

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _gcal_settings() -> dict:
    from . import config_manager

    return config_manager.load_config_file().get("google_calendar_settings", {}) or {}


def get_gcal_status_md() -> str:
    """Googleカレンダー連携の接続ステータスを返す。"""
    from . import _gcal_settings

    s = _gcal_settings()
    if not s.get("client_id") or not s.get("client_secret"):
        return "🔴 **未設定** — Client ID / Client Secret を入力して保存してください。"
    if not s.get("refresh_token"):
        return "🔴 **未認証** — 認証URLを生成し、コードを貼り付けて認証してください。"
    try:
        import google_calendar_service as gcal
        cache = gcal.load_cache()
        last = cache.get("last_synced_at") or "未同期"
    except Exception:
        last = "不明"
    cals = s.get("selected_calendars") or []
    state = "🟢 **有効・接続済み**" if s.get("enabled") else "⚪ **無効（同期停止中）・接続済み**"
    return f"{state}\n- 同期対象カレンダー: {len(cals)}件\n- 最終同期: {last}"


def _gcal_calendar_choices() -> list:
    """認証済みアカウントのカレンダー一覧を選択肢（label, id）にして返す。"""
    import google_calendar_service as gcal
    svc = gcal.GoogleCalendarService()
    out = []
    for c in svc.list_calendars():
        label = c.get("summary") or c.get("id")
        if c.get("primary"):
            label = f"{label}（メイン）"
        out.append((label, c.get("id")))
    return out


def refresh_gcal_settings_ui():
    """
    共通カレンダー設定UIを現在の保存値から復元する（ブラウザのページリロード対策）。
    ブラウザのリロードはPython側のUI構築を再実行しないため、build時の古い値（起動時のまま）
    が表示され、保存済みの同期対象カレンダー等が巻き戻って見える問題を防ぐ。

    【freeze対策】`.change` を持つ gcal_enabled_cb はここでは触らない（GRADIO_STARTUP_EVENT_WAR.md）。
    他のコンポーネントは .change を持たないため値設定は安全。
    Returns: (status_md, client_id, client_secret, calendar_select, sync_interval,
              exclude_keywords, mask_private, reminder_sync) の gr.update。
    """
    from . import _gcal_settings, get_gcal_status_md, gr

    s = _gcal_settings()
    selected = list(s.get("selected_calendars") or [])
    pf = s.get("privacy_filter_default") or {}
    return (
        gr.update(value=get_gcal_status_md()),
        gr.update(value=s.get("client_id", "")),
        gr.update(value=s.get("client_secret", "")),
        gr.update(choices=[(c, c) for c in selected], value=selected),
        gr.update(value=s.get("sync_interval_minutes", 30)),
        gr.update(value=", ".join(pf.get("exclude_keywords", []))),
        gr.update(value=bool(pf.get("mask_private_events", True))),
        gr.update(value=bool(s.get("reminder_sync_enabled", True))),
    )


def load_room_calendar_settings(room_name: str):
    """
    ルーム切替時に、このルームのカレンダー個別設定を
    UIへ読み込む。ネットワークには触れず、設定とキャッシュのみ参照する。
    Returns: (inject_cb, reminder_cb, read_mode, read_calendars, write_dropdown) の gr.update タプル。
    """
    from . import gr, traceback

    try:
        import google_calendar_service as gcal
        cfg = gcal.get_room_calendar_override(room_name) if room_name else {}
        # 書き込み先カレンダー候補 = グローバルで同期対象に選択済みのカレンダー
        settings = gcal._get_settings()
        selected = settings.get("selected_calendars") or []
        visible = cfg.get("visible_calendars")
        if visible is None:
            read_mode = "inherit"
            read_value = list(selected)
        elif visible:
            read_mode = "custom"
            read_value = list(visible)
        else:
            read_mode = "none"
            read_value = []
        read_choices = [(cid, cid) for cid in selected]
        for cid in read_value:
            if cid not in selected:
                read_choices.append((cid, cid))
        choices = [("（書き込み無効）", "")] + [(cid, cid) for cid in selected]
        write_id = (cfg.get("persona_write_calendar_id") or "").strip()
        # 選択肢に無いIDが保存されていても表示できるよう補う
        if write_id and write_id not in selected:
            choices.append((write_id, write_id))
        return (
            gr.update(value=bool(cfg.get("inject_context", False))),
            gr.update(value=bool(cfg.get("reminder_enabled", False))),
            gr.update(value=read_mode),
            gr.update(choices=read_choices, value=read_value, interactive=read_mode == "custom"),
            gr.update(choices=choices, value=write_id),
        )
    except Exception:
        traceback.print_exc()
        return gr.update(), gr.update(), gr.update(), gr.update(), gr.update()


def handle_gcal_refresh_calendars() -> gr.update:
    """認証済みアカウントのカレンダー一覧を再取得する。"""
    from . import _gcal_calendar_choices, _gcal_settings, gr

    if not _gcal_settings().get("refresh_token"):
        gr.Warning("先に認証を完了してください。")
        return gr.update()
    try:
        choices = _gcal_calendar_choices()
    except Exception as e:
        gr.Warning(f"カレンダー一覧の取得に失敗しました: {e}")
        return gr.update()
    gr.Info(f"{len(choices)}件のカレンダーを取得しました。")
    return gr.update(choices=choices)
