"""Liteのお出かけ段階と進捗表示。"""

from typing import Any

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def build_lite_outing_ui_state(
    room_name: str,
    connectivity: dict[str, Any],
    *,
    return_preview_ready: bool = False,
) -> dict[str, Any]:
    """接続・存在状態を、通常導線で一つだけ開くLiteお出かけ段階へ変換する。"""
    from . import _LITE_OUTING_STAGE_LABELS, lite_travel

    connection_ready = (
        connectivity.get("home_state") == "ready"
        and connectivity.get("worker_state") in {"ready", "maintenance_overdue"}
        and connectivity.get("device_state") == "ready"
    )
    presence = lite_travel.presence_status(room_name) if room_name else None
    presence_status = str((presence or {}).get("status") or "")
    if presence_status in {"armed", "active", "returning"}:
        # 出発済みセッションは、クラウド更新より先に必ず帰宅できる画面を出す。
        stage = "ready_to_return" if return_preview_ready else "away"
    elif not connection_ready:
        stage = "needs_connection"
    else:
        if presence_status in {"closed", "emergency_reclaimed"}:
            stage = "ready_to_depart" if connectivity.get("standby_state") == "ready" else "closed"
        elif connectivity.get("standby_state") != "ready":
            stage = "needs_standby"
        else:
            stage = "ready_to_depart"
    title, action = _LITE_OUTING_STAGE_LABELS[stage]
    return {"stage": stage, "title": title, "primary_action": action}


def build_lite_outing_progress(stage: str) -> str:
    """現在段階だけを強調した短い4段階表示を返す。"""
    from . import _LITE_OUTING_STAGE_LABELS, html

    active_index = {
        "needs_connection": 0,
        "needs_standby": 1,
        "closed": 1,
        "ready_to_depart": 2,
        "departure_preview_ready": 2,
        "away": 3,
        "ready_to_return": 3,
        "error": 0,
    }.get(stage, 0)
    labels = ("接続", "準備", "出発", "帰宅")
    items = "".join(
        f'<span data-state="{"current" if index == active_index else "other"}">{index + 1}. {label}</span>'
        for index, label in enumerate(labels)
    )
    title, action = _LITE_OUTING_STAGE_LABELS.get(stage, _LITE_OUTING_STAGE_LABELS["error"])
    return (
        '<section class="lite-outing-progress">'
        f'<div>{items}</div><strong>{html.escape(title)}</strong>'
        f'<small>次にすること: {html.escape(action)}</small>'
        "</section>"
    )


def _lite_outing_stage_updates(ui_state: dict[str, Any]) -> tuple:
    from . import build_lite_outing_progress, gr

    stage = str(ui_state.get("stage") or "error")
    return (
        build_lite_outing_progress(stage),
        gr.update(visible=stage in {"needs_connection", "error"}),
        gr.update(visible=stage in {"needs_standby", "closed", "ready_to_depart"}),
        gr.update(visible=stage == "ready_to_depart"),
        gr.update(visible=stage in {"away", "ready_to_return"}),
        gr.update(value="選んだペルソナの出発内容を作る", variant="primary", interactive=True),
        gr.update(value="表示内容を確認して出発する", variant="secondary", interactive=False),
        gr.update(value="帰宅する内容を確認", variant="primary", interactive=True),
        gr.update(value="確認した内容を本体へ戻す", variant="secondary", interactive=False),
        gr.update(value="出発前の確認: 未作成"),
        gr.update(value=""),
        gr.update(value="帰宅内容: 未確認"),
        None,
    )


def build_lite_outing_focus(room_name, room_choices):
    """本体のチャット選択と独立に、帰宅対象を明示して選べるようにする。"""
    from . import lite_travel

    choices, active = [], []
    for item in room_choices:
        label, key = item if isinstance(item, (tuple, list)) else (item, item)
        status = str((lite_travel.presence_status(key) or {}).get("status") or "")
        if status in {"armed", "active", "returning"}:
            active.append(key)
        choices.append((label, key))
    valid = [key for _, key in choices]
    selected = room_name if room_name in active else (
        active[0] if active else room_name if room_name in valid else valid[0] if valid else None
    )
    return choices, selected
