"""Liteの持ち出しプリセットと入力欄の表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_lite_snapshot_preset_change(
    preset, include_core_memory, include_episodic_memory, episodic_memory_days, recent_message_limit,
):
    """持ち出しデータの選び方を、簡単なプリセットと詳細調整へ分ける。"""
    from . import _LITE_SNAPSHOT_PRESETS, gr

    selected = str(preset or "recommended")
    if selected == "custom":
        episodic_enabled = bool(include_episodic_memory)
        return (
            gr.update(value=bool(include_core_memory), interactive=True),
            gr.update(value=episodic_enabled, interactive=True),
            gr.update(value=int(episodic_memory_days or 0), interactive=episodic_enabled),
            gr.update(value=int(recent_message_limit or 0), interactive=True),
            "自分で選ぶ: コアメモリ、エピソード記憶、直近の会話を個別に調整できます。",
        )
    values = _LITE_SNAPSHOT_PRESETS.get(selected, _LITE_SNAPSHOT_PRESETS["recommended"])
    return (
        gr.update(value=values["include_core_memory"], interactive=False),
        gr.update(value=values["include_episodic_memory"], interactive=False),
        gr.update(value=values["episodic_memory_days"], interactive=False),
        gr.update(value=values["recent_message_limit"], interactive=False),
        values["summary"],
    )


def handle_lite_snapshot_episodic_toggle(enabled, preset):
    """自分で選ぶ場合だけ、エピソード日数を記憶の有無と連動させる。"""
    from . import gr

    return gr.update(interactive=str(preset or "") == "custom" and bool(enabled))
