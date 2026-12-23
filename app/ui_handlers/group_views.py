"""ウォッチリストのグループ選択肢。"""


def handle_get_group_choices(room_name: str):
    """グループ選択用のドロップダウン選択肢を取得する"""
    from . import gr, traceback

    if not room_name:
        return gr.update(choices=[("グループなし", "")], value="")

    try:
        from watchlist_manager import WatchlistManager
        manager = WatchlistManager(room_name)
        groups = manager.get_groups()

        choices = [("グループなし", "")]
        for group in groups:
            choices.append((group["name"], group["id"]))

        return gr.update(choices=choices, value="")

    except Exception as e:
        traceback.print_exc()
        return gr.update(choices=[("グループなし", "")], value="")
