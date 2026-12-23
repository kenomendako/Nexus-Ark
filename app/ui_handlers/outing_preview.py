"""外出用テキストと帰宅時の会話プレビュー。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_outing_update_preview(
    sys_text, sys_enabled,
    perm_text, perm_enabled,
    diary_text, diary_enabled,
    ep_text, ep_enabled,
    logs_text, logs_enabled,
    wrap_logs_with_tags=True
):
    """
    各セクションの内容と有効フラグに基づいて、エクスポート用の結合テキストを生成する。
    """
    sections = []

    if sys_enabled and sys_text and sys_text.strip():
        sections.append(f"## システムプロンプト\n\n{sys_text.strip()}")

    if perm_enabled and perm_text and perm_text.strip():
        sections.append(f"## コアメモリ（永続記憶）\n\n{perm_text.strip()}")

    if diary_enabled and diary_text and diary_text.strip():
        sections.append(f"## コアメモリ（日記要約）\n\n{diary_text.strip()}")

    if ep_enabled and ep_text and ep_text.strip():
        sections.append(f"## エピソード記憶\n\n{ep_text.strip()}")

    if logs_enabled and logs_text and logs_text.strip():
        log_content = logs_text.strip()
        if wrap_logs_with_tags:
            log_content = f"<nexus_ark_past_logs>\n{log_content}\n</nexus_ark_past_logs>"
        sections.append(f"## 直近の会話ログ\n\n{log_content}")

    if not sections:
        return ""

    combined = "\n\n---\n\n".join(sections)
    return combined


def _strip_past_logs(text: str) -> str:
    """
    <nexus_ark_past_logs>...</nexus_ark_past_logs> タグで囲まれた部分を除去する。
    「## 直近の会話ログ」見出しがその直前にある場合は、それも含めて除去する。
    """
    from . import re

    if not text:
        return ""

    # 1. 見出し + タグのパターン（改行や空白の揺らぎを許容）
    # ※ re.DOTALL により改行を含めてマッチング。見出しとタグの間の任意の空白・改行に対応。
    header_with_tag = re.compile(r'#+\s*直近の会話ログ\s*[\r\n\s]*<nexus_ark_past_logs>.*?</nexus_ark_past_logs>', re.DOTALL)
    text = header_with_tag.sub('', text)

    # 2. 見出しがない単独タグのパターン
    tag_only = re.compile(r'<nexus_ark_past_logs>.*?</nexus_ark_past_logs>', re.DOTALL)
    text = tag_only.sub('', text)

    return text.strip()


def handle_outing_import_preview(file_obj, source_name, user_header, agent_header, include_marker):
    """
    帰宅インポート ステップ1: ファイルを読み込み、パースして内部保存形式(## ROLE)でプレビューを生成する
    """
    from . import _strip_past_logs, gr, re

    if file_obj is None:
        return gr.update(), gr.update(visible=False), "ステータス: ⚠️ ファイルが選択されていません"

    if not source_name:
        source_name = "外出先"

    try:
        # UTF-8で読み込みを試みる
        try:
            with open(file_obj.name, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            with open(file_obj.name, "r", encoding="cp932") as f:
                content = f.read()

        # 過去ログタグを除去（重複防止ロジック）
        content = _strip_past_logs(content)

        # 正規表現で分割
        user_h = re.escape(user_header)
        agent_h = re.escape(agent_header)
        pattern = re.compile(f"(^{user_h}|^{agent_h})", re.MULTILINE)

        parts = pattern.split(content)
        if len(parts) <= 1:
            return gr.update(), gr.update(visible=False), "ステータス: ⚠️ ヘッダーが見つかりませんでした。設定を確認してください。"

        preview_entries = []
        for i in range(1, len(parts), 2):
            header = parts[i]
            text = parts[i+1].strip()
            if not text: continue

            # 保存用形式に変換してプレビュー表示
            if header == user_header:
                internal_header = "## USER:user"
            else:
                internal_header = f"## AGENT:外出先({source_name})"

            preview_entries.append(f"{internal_header}\n{text}")

        if not preview_entries:
            return gr.update(), gr.update(visible=False), "ステータス: ⚠️ メッセージが見つかりませんでした"

        preview_text = "\n\n".join(preview_entries)

        # マーカーありの場合はプレビューの前後に追加
        if include_marker:
            marker_start = f"## SYSTEM:外出\n\n--- {source_name} での会話開始 ---"
            marker_end = f"## SYSTEM:外出\n\n--- {source_name} での会話終了 ---"
            preview_text = f"{marker_start}\n\n{preview_text}\n\n{marker_end}"

        return gr.update(value=preview_text, visible=True), gr.update(visible=True), "ステータス: 📝 内容を確認・編集してください"

    except Exception as e:
        print(f"Import Preview Error: {e}")
        return gr.update(), gr.update(visible=False), f"ステータス: ❌ エラー: {str(e)}"
