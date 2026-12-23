"""調査結果と未解決の問いの表示・選択。"""

import gradio as gr

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_question_row_selection(df, evt: gr.SelectData):
    """
    DataFrameの行選択イベント。選択された行の話題をStateに保存。

    Args:
        df: DataFrameのデータ（Pandas DataFrame）
        evt: Gradio SelectData（選択されたセルの情報）

    Returns:
        (selected_topics_list, status_text)
    """
    from . import traceback

    try:
        if evt is None or evt.index is None:
            return [], "---"

        # evt.indexは[行, 列]のリスト
        row_idx = evt.index[0] if isinstance(evt.index, list) else evt.index

        # DataFrameから該当行の話題（最初の列）を取得
        import pandas as pd
        if isinstance(df, pd.DataFrame):
            if row_idx < len(df):
                topic = df.iloc[row_idx, 0]  # 最初の列が「話題」
                return [topic], f"選択中: {topic}"
        elif isinstance(df, list) and len(df) > row_idx:
            topic = df[row_idx][0]  # リスト形式の場合
            return [topic], f"選択中: {topic}"

        return [], "---"
    except Exception as e:
        print(f"Question Row Selection Error: {e}")
        traceback.print_exc()
        return [], "---"


def _parse_search_results(results_text: str) -> list:
    """検索結果テキストをパースしてリストに変換"""
    import re

    parsed = []

    # URLとタイトルを抽出（よくある形式をパース）
    # 形式1: "タイトル: URL" or "タイトル (URL)"
    # 形式2: マークダウンリンク [タイトル](URL)

    # マークダウンリンク形式
    md_pattern = r'\[([^\]]+)\]\((https?://[^\)]+)\)'
    for match in re.finditer(md_pattern, results_text):
        title, url = match.groups()
        parsed.append({"title": title.strip(), "url": url.strip()})

    # URLのみ抽出（上記でマッチしなかった場合）
    if not parsed:
        url_pattern = r'(https?://[^\s\)\]<>\"]+)'
        urls = re.findall(url_pattern, results_text)
        for url in urls:
            # タイトルはURLから推測
            domain = url.split('/')[2] if len(url.split('/')) > 2 else url
            parsed.append({"title": domain, "url": url})

    return parsed


def _render_open_questions_dataframe(questions: list) -> list:
    """
    未解決の問いをDataFrame用のリスト形式に変換する（フィルタリング含む）。
    """
    from . import datetime

    df_data = []
    for q in questions:
        # 解決済み、または記憶変換済みの問いは表示しない
        if q.get("resolved_at") or q.get("converted_to_memory"):
            continue

        # 日時を読みやすくフォーマット
        # detect_at という古いフィールド名の可能性も考慮しつつ、asked_at または created_at を探す
        timestamp_str = q.get("asked_at") or q.get("created_at") or q.get("detected_at") or ""

        if timestamp_str:
            try:
                dt = datetime.datetime.fromisoformat(timestamp_str)
                timestamp_str = dt.strftime("%Y-%m-%d %H:%M")
            except (ValueError, TypeError):
                pass

        df_data.append([
            q.get("topic", ""),
            q.get("context", ""),
            round(q.get("priority", 0.5), 2),
            timestamp_str if timestamp_str else "未回答"
        ])
    return df_data
