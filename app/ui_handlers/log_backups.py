"""会話ログのバックアップ、復元と保存間隔の設定。"""

# パッケージ側で差し替えられる依存は、初期化後の呼び出し時に取得する。


def _get_backup_dropdown_update(room_name: str):
    """復元ドロップダウンの選択肢を更新するヘルパー関数"""
    from . import gr, room_manager

    choices = room_manager.list_log_backups(room_name)
    return gr.update(choices=choices, value=None)


def handle_manual_backup(room_name: str):
    """今すぐバックアップボタン"""
    from . import _get_backup_dropdown_update, datetime, gr, room_manager

    if not room_name:
        return gr.update(), "⚠️ ルームが選択されていません"

    result = room_manager.create_backup(room_name, 'log')
    now_str = datetime.datetime.now().strftime("%H:%M")
    if result:
        gr.Info("会話ログのバックアップを作成しました。")
        return _get_backup_dropdown_update(room_name), f"✅ バックアップ完了 ({now_str})"
    else:
        gr.Info("前回のバックアップから変更がないため、スキップしました。")
        return gr.update(), f"ℹ️ 変更なし・スキップ ({now_str})"


def handle_restore_from_backup(room_name: str, selected_backup: str):
    """選択されたバックアップからログを復元する"""
    from . import (
        LegacyChatWriteBlocked,
        _allow_legacy_chat_rewrite,
        _get_backup_dropdown_update,
        gr,
        room_manager,
    )

    if not selected_backup:
        gr.Warning("復元するバックアップを選択してください。")
        return gr.update(), "⚠️ 選択されていません"

    if not _allow_legacy_chat_rewrite(room_name):
        return gr.update(), "正式な受領・変更記録を保全するため、旧形式の復元を保留しました。"
    try:
        success = room_manager.restore_log_from_backup(room_name, selected_backup)
    except LegacyChatWriteBlocked as exc:
        gr.Warning(str(exc))
        return gr.update(), str(exc)
    if success:
        gr.Info("バックアップから会話ログを復元しました。ログ管理タブを再読込してください。")
        return _get_backup_dropdown_update(room_name), "✅ 復元成功（再読込推奨）"
    else:
        gr.Error("復元に失敗しました。")
        return gr.update(), "❌ 復元失敗"


def handle_refresh_backup_list(room_name: str):
    """復元ドロップダウンの選択肢を更新する"""
    from . import _get_backup_dropdown_update

    return _get_backup_dropdown_update(room_name)


def handle_save_log_backup_rotation_count(count: int):
    """ログ専用バックアップ件数を保存する"""
    from . import gr, handle_save_global_setting_delta

    if count is None or not isinstance(count, (int, float)) or count < 1:
        gr.Warning("バックアップ保存件数は1以上の整数で指定してください。")
        return "共通設定: バックアップ保存件数は1以上の整数で指定してください"

    int_count = int(count)
    return handle_save_global_setting_delta("log_backup_rotation_count", int_count, f"会話ログのバックアップ保存件数 {int_count} 件", skip_grace=True)


def handle_periodic_backup_interval_change(interval_str: str):
    """定期バックアップ間隔を変更する"""
    from . import handle_save_global_setting_delta

    try:
        interval = int(interval_str)
        label = f"定期バックアップ間隔 {interval // 3600}時間ごと" if interval > 0 else "定期バックアップ無効"
        return handle_save_global_setting_delta("periodic_backup_interval", interval, label, skip_grace=True)
    except ValueError:
        return "共通設定: 定期バックアップ間隔の保存に失敗しました"
