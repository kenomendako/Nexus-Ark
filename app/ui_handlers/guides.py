"""ガイドの読み込みとドキュメントビューアーの開閉。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_open_user_guide():
    """ユーザーガイド全章を読み込み、モーダルを表示する。"""
    from . import Path, _UI_HANDLERS_PROJECT_ROOT, gr

    guide_dir = Path(_UI_HANDLERS_PROJECT_ROOT) / "docs" / "user_guide"
    guide_paths = sorted(path for path in guide_dir.glob("*.md") if path.name != "README.md")
    if not guide_paths:
        return gr.update(visible=True), f"ガイドファイルが見つかりません: {guide_dir}"

    try:
        sections = ["# Nexus Ark 使い方ガイド"]
        for path in guide_paths:
            sections.append(path.read_text(encoding="utf-8").strip())
        return gr.update(visible=True), "\n\n---\n\n".join(sections)
    except Exception as e:
        return gr.update(visible=True), f"ガイドの読み込みに失敗しました: {e}"


def handle_open_local_llm_guide():
    """
    ローカルLLM導入ガイドを読み込み、モーダルを表示する。
    """
    from . import gr, os

    guide_path = os.path.join("assets", "guides", "local_llm_setup_guide.md")
    try:
        if not os.path.exists(guide_path):
             return gr.update(visible=True), f"ガイドファイルが見つかりません: {guide_path}"

        with open(guide_path, "r", encoding="utf-8") as f:
            content = f.read()
        return gr.update(visible=True), content
    except Exception as e:
        return gr.update(visible=True), f"ガイドの読み込みに失敗しました: {e}"


def handle_open_gcal_guide():
    """
    Googleカレンダー連携のセットアップガイドを読み込み、モーダルを表示する。
    """
    from . import gr, os

    guide_path = os.path.join("assets", "guides", "google_calendar_setup_guide.md")
    try:
        if not os.path.exists(guide_path):
            return gr.update(visible=True), f"ガイドファイルが見つかりません: {guide_path}"

        with open(guide_path, "r", encoding="utf-8") as f:
            content = f.read()
        return gr.update(visible=True), content
    except Exception as e:
        return gr.update(visible=True), f"ガイドの読み込みに失敗しました: {e}"


def handle_open_explicit_cache_guide():
    """
    Gemini Explicit（明示）キャッシュの詳細解説を読み込み、モーダルを表示する。
    """
    from . import gr, os

    guide_path = os.path.join("assets", "guides", "gemini_explicit_cache_guide.md")
    try:
        if not os.path.exists(guide_path):
            return gr.update(visible=True), f"ガイドファイルが見つかりません: {guide_path}"

        with open(guide_path, "r", encoding="utf-8") as f:
            content = f.read()
        return gr.update(visible=True), content
    except Exception as e:
        return gr.update(visible=True), f"ガイドの読み込みに失敗しました: {e}"


def _handle_open_project_markdown(relative_path: str):
    """プロジェクト同梱Markdownを共通ビューアへ安全に読み込む。"""
    from . import Path, _UI_HANDLERS_PROJECT_ROOT, gr

    project_root = Path(_UI_HANDLERS_PROJECT_ROOT).resolve()
    guide_path = (project_root / relative_path).resolve()
    try:
        guide_path.relative_to(project_root)
    except ValueError:
        return gr.update(visible=True), "ガイドの場所がNexus Arkの外を指しています。"
    try:
        if not guide_path.is_file():
            return gr.update(visible=True), f"ガイドファイルが見つかりません: {relative_path}"
        return gr.update(visible=True), guide_path.read_text(encoding="utf-8")
    except Exception as exc:
        return gr.update(visible=True), f"ガイドの読み込みに失敗しました: {exc}"


def handle_open_lite_cloud_quick_guide():
    """一般ユーザー向けのLite用クラウド初回準備ガイドを開く。"""
    from . import _handle_open_project_markdown

    return _handle_open_project_markdown("docs/user_guide/07a_lite_cloud_setup.md")


def handle_close_doc_viewer():
    """
    ドキュメントビューアーを閉じる。
    """
    from . import gr

    return gr.update(visible=False)
