"""世界設定の読み込みと初期選択。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _load_world_snapshot(room_name):
    from . import gr, world_editor

    if not room_name:
        return {}
    try:
        return world_editor.get_world_settings(room_name)
    except (OSError, ValueError, RuntimeError):
        gr.Warning("世界設定を読み込めませんでした。")
        return {}


def handle_world_builder_load(room_name: str):
    from . import _load_world_snapshot, gr, utils

    snapshot = _load_world_snapshot(room_name)
    if not snapshot:
        return {}, gr.update(choices=[], value=None), "", gr.update(choices=[], value=None)
    world_data = snapshot["areas"]
    area_choices = sorted(world_data)
    raw_content = snapshot["raw"]

    current_location = utils.get_current_location(room_name)
    selected_area = None
    place_choices_for_selected_area = []

    if current_location:
        for area_name, places in world_data.items():
            if current_location in places:
                selected_area = area_name
                place_choices_for_selected_area = sorted(places.keys())
                break

    return (
        snapshot,
        gr.update(choices=area_choices, value=selected_area),
        raw_content,
        gr.update(choices=place_choices_for_selected_area, value=current_location)
    )
