"""お出かけ画面の表示切替と文字数集計。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _build_outing_mode_updates(mode: str):
    """お出かけ画面内の各モードを、タブを増やさず切り替える。"""
    from . import gr

    selected = mode if mode in {"lite_setup", "lite_independent", "export", "import"} else "lite_setup"
    lite_selected = selected in {"lite_setup", "lite_independent"}
    setup_visible = selected == "lite_setup"
    daily_visible = selected == "lite_independent"
    export_visible = selected == "export"
    import_visible = selected == "import"
    return (
        gr.update(visible=setup_visible),
        gr.update(visible=daily_visible),
        gr.update(visible=export_visible),
        gr.update(visible=import_visible),
        gr.update(variant="primary" if lite_selected else "secondary"),
        gr.update(variant="primary" if export_visible else "secondary"),
        gr.update(variant="primary" if import_visible else "secondary"),
    )


def handle_outing_show_lite():
    """Nexus Ark Liteのモード選択・接続設定を表示する。"""
    from . import _build_outing_mode_updates

    return _build_outing_mode_updates("lite_setup")


def handle_outing_show_lite_independent():
    """Lite独立モードの準備・日常操作を表示する。"""
    from . import _build_outing_mode_updates

    return _build_outing_mode_updates("lite_independent")


def handle_outing_show_export():
    """外部AIへの持ち出し画面を表示する。"""
    from . import _build_outing_mode_updates

    return _build_outing_mode_updates("export")


def handle_outing_show_import():
    """外部AIからの帰宅画面を表示する。"""
    from . import _build_outing_mode_updates

    return _build_outing_mode_updates("import")


def handle_outing_update_total_chars(
    sys_text: str, sys_enabled: bool,
    perm_text: str, perm_enabled: bool,
    diary_text: str, diary_enabled: bool,
    ep_text: str, ep_enabled: bool,
    logs_text: str, logs_enabled: bool
):
    """
    有効なセクションの合計文字数を計算して返す
    """
    total = 0
    if sys_enabled:
        total += len(sys_text) if sys_text else 0
    if perm_enabled:
        total += len(perm_text) if perm_text else 0
    if diary_enabled:
        total += len(diary_text) if diary_text else 0
    if ep_enabled:
        total += len(ep_text) if ep_text else 0
    if logs_enabled:
        total += len(logs_text) if logs_text else 0

    return f"📝 合計文字数: **{total:,}** 文字"
