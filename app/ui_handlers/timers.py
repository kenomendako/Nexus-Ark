"""通常タイマーとポモドーロの入力をタイマーツールに渡す。"""

# パッケージ側で差し替えられる依存は、初期化後の呼び出し時に取得する。


def handle_timer_submission(timer_type, duration, work, brk, cycles, room, work_theme, brk_theme, api_key_name, normal_theme):
    from . import gr, timer_tools, traceback

    if not room:
        return "エラー：通知先のルームを選択してください。"

    try:
        if timer_type == "通常タイマー":
            result_message = timer_tools.set_timer.func(
                duration_minutes=int(duration),
                theme=normal_theme or "時間になりました！",
                room_name=room
            )
            gr.Info("通常タイマーを設定しました。")
        elif timer_type == "ポモドーロタイマー":
            result_message = timer_tools.set_pomodoro_timer.func(
                work_minutes=int(work),
                break_minutes=int(brk),
                cycles=int(cycles),
                work_theme=work_theme or "休憩終了。作業を再開しましょう。",
                break_theme=brk_theme or "作業終了。休憩に入ってください。",
                room_name=room
            )
            gr.Info("ポモドーロタイマーを設定しました。")
        else:
            result_message = "エラー: 不明なタイマー種別です。"
        return result_message

    except Exception as e:
        traceback.print_exc()
        return f"タイマー開始エラー: {e}"
