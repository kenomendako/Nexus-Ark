"""移動先の一覧と世界設定のエリア・場所選択。"""

from typing import Dict, Optional

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _get_location_choices_for_ui(room_name: str) -> list:
    """
    UIの移動先Dropdown用の、エリアごとにグループ化された選択肢リストを生成する。
    """
    from . import _world_location_choices, get_world_settings_path, utils

    if not room_name: return []

    world_settings_path = get_world_settings_path(room_name)
    world_data = utils.parse_world_file(world_settings_path)

    return _world_location_choices(world_data)


def _world_location_choices(world_data):
    if not world_data: return []

    choices = []
    for area_name in sorted(world_data.keys()):
        choices.append((f"[{area_name}]", f"__AREA_HEADER_{area_name}"))

        places = world_data[area_name]
        for place_name in sorted(places.keys()):
            if place_name.startswith("__"): continue
            choices.append((f"\u00A0\u00A0→ {place_name}", place_name))

    return choices


def handle_wb_add_place_button_click(area_selector_value: Optional[str]):
    from . import gr

    if not area_selector_value:
        gr.Warning("まず、場所を追加したいエリアを選択してください。")
        return "place", gr.update(visible=False), "#### 新しい場所の作成"
    return "place", gr.update(visible=True), "#### 新しい場所の作成"


def handle_wb_area_select(snapshot: Dict, area_name: str):
    from . import gr

    places = sorted(snapshot.get("areas", {}).get(area_name, {}))
    return gr.update(choices=places, value=None)


def handle_wb_place_select(snapshot: Dict, area_name: str, place_name: str):
    from . import gr

    places = snapshot.get("areas", {}).get(area_name, {})
    if not place_name or place_name not in places:
        return gr.update(value="", visible=False), gr.update(visible=False), gr.update(visible=False), {}
    binding = (snapshot["room_id"], snapshot["version"], area_name, place_name)
    return gr.update(value=places[place_name], visible=True), gr.update(visible=True), gr.update(visible=True), binding


def _world_locations(snapshot):
    from . import _world_location_choices, gr

    return gr.update(choices=_world_location_choices(snapshot["areas"]))
