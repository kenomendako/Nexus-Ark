"""分割音声の再生準備・選択と再生UIのリセット。"""

from typing import List, Optional

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _prepare_audio_for_gradio_playback(audio_filepath: str) -> str:
    """Gradio再生用にASCIIパスへコピーし、ブラウザ側のURL解決を安定させる。"""
    from . import datetime, hashlib, os, shutil

    if not audio_filepath or not os.path.exists(audio_filepath):
        return audio_filepath

    source_path = os.path.abspath(audio_filepath)
    playback_dir = os.path.abspath(os.path.join("data", "audio_playback"))
    os.makedirs(playback_dir, exist_ok=True)

    _, extension = os.path.splitext(source_path)
    extension = extension if extension else ".wav"
    digest = hashlib.sha1(source_path.encode("utf-8")).hexdigest()[:12]
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    playback_path = os.path.join(playback_dir, f"{timestamp}_{digest}{extension}")
    shutil.copy2(source_path, playback_path)

    try:
        files = sorted(
            (os.path.join(playback_dir, name) for name in os.listdir(playback_dir)),
            key=os.path.getmtime,
            reverse=True,
        )
        for old_path in files[30:]:
            if os.path.isfile(old_path):
                os.remove(old_path)
    except Exception as e:
        print(f"--- [Audio Playback Cache] 古い再生用音声の整理に失敗: {e} ---")

    return playback_path


def handle_play_tts_segment(segment_path: str, playlist_paths: Optional[List[str]] = None):
    """分割TTSの選択された音声ファイルを再生する。"""
    from . import gr

    if not segment_path:
        raise gr.Error("再生する分割音声が選択されていません。")
    playlist_paths = playlist_paths or []
    current_index = playlist_paths.index(segment_path) if segment_path in playlist_paths else 0
    return gr.update(value=segment_path, visible=True), current_index


def handle_play_next_tts_segment(playlist_paths: Optional[List[str]], current_index: int = 0):
    """分割TTSの次の音声ファイルを自動再生する。"""
    from . import gr

    playlist_paths = playlist_paths or []
    try:
        current_index = int(current_index or 0)
    except (TypeError, ValueError):
        current_index = 0
    next_index = current_index + 1
    if next_index >= len(playlist_paths):
        return gr.update(), current_index
    return gr.update(value=playlist_paths[next_index], visible=True), next_index


def _reset_play_audio_on_failure():
    """「選択した発言を再生」ボタンが失敗したときに、UIを元の状態に戻す。"""
    from . import gr

    return (
        gr.update(visible=False), # audio_player
        gr.update(value="🔊 選択した発言を再生", interactive=True), # play_audio_button
        gr.update(interactive=True), # rerun_button
        gr.update(choices=[], value=None, interactive=False), # tts_segment_dropdown
        gr.update(interactive=False), # play_tts_segment_button
        [], # tts_playlist_state
        0, # tts_playlist_index_state
    )


def _reset_play_audio_on_failure_basic():
    """旧式の本体UI向けの音声再生失敗時リセット。"""
    from . import gr

    return (
        gr.update(visible=False),
        gr.update(value="🔊 選択した発言を再生", interactive=True),
        gr.update(interactive=True),
    )


def _reset_preview_on_failure():
    """「試聴」ボタンが失敗したときに、UIを元の状態に戻す。"""
    from . import gr

    print("--- [DEBUG:Preview] _reset_preview_on_failure が呼び出されました！ ---")
    import traceback
    traceback.print_stack()
    return (
        gr.update(visible=False), # audio_player
        gr.update(interactive=True), # play_audio_button
        gr.update(value="試聴", interactive=True) # room_preview_voice_button
    )
