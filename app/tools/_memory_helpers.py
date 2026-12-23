"""記憶検索の入力チェック、ログ解析、結果整形。"""

import re


def _memory_result_label(doc) -> str:
    metadata = getattr(doc, "metadata", {}) or {}
    source = metadata.get("source", "不明")
    doc_type = metadata.get("type", "unknown")
    if doc_type == "diary":
        return "日記"
    if doc_type == "identity":
        return "自己同一性記憶"
    if doc_type == "log_archive":
        return "過去の会話"
    if doc_type == "episodic_memory":
        return f"エピソード記憶（{metadata.get('date', '')}）"
    if doc_type == "lite_return_addendum":
        return f"帰宅補足エピソード（{metadata.get('date', '')}）"
    if doc_type == "dream_insight":
        return "夢の記録"
    if doc_type == "research_notes":
        return "研究・分析ノート"
    if doc_type == "creative_note":
        recorded_at = metadata.get("created_at") or metadata.get("date") or "日時不明"
        return f"創作ノート（記録日時: {recorded_at}／現在の事実・予定の根拠ではない）"
    return str(source)


def _format_recall_results(query, memory_results, _memory_result_label):
    if not memory_results:
        return f"【検索結果】「{query}」に関する記憶は見つかりませんでした。"

    result_text = f"【記憶検索の結果：「{query}」】\n\n"
    for doc in memory_results[:7]:  # 最大7件
        label = _memory_result_label(doc)

        # [2026-01-27] ヘッダーの簡略化 (## AGENT:ペルソナ -> ペルソナ)
        content = doc.page_content
        content = re.sub(r'^## (?:USER|AGENT|SYSTEM):(.*)$', r'\1', content, flags=re.MULTILINE)

        # 長すぎる場合はトリミング
        if len(content) > 500:
            content = content[:500] + "..."
        result_text += f"--- [{label}] ---\n{content}\n\n"

    return result_text.strip()


def _format_diary_results(query, diary_results, _memory_result_label):
    result_text = f"【記憶検索の結果：「{query}」】\n\n"
    for doc in diary_results[:5]:  # 最大5件
        label = _memory_result_label(doc)
        # 長すぎる場合はトリミング
        content = doc.page_content
        if len(content) > 500:
            content = content[:500] + "..."
        result_text += f"--- [出典: {label}] ---\n{content}\n\n"

    return result_text.strip()


def _history_exclusions(val, exclude_recent_messages):
    history_limit_option = str(val).strip()

    # 現在送信中のログを除外するための件数を計算
    # 「all」の場合でも、最低限のデフォルト除外（20ターン = 約40メッセージ）を適用
    # これにより「今話している内容」がノイズとして混入することを防止
    DEFAULT_EXCLUDE_TURNS = 20  # デフォルトで20ターン分を除外

    if history_limit_option == "all":
        # 「全履歴送信」設定でも、検索時は最新20ターン分を除外
        config_exclude_count = DEFAULT_EXCLUDE_TURNS * 2 + 2
    elif history_limit_option.isdigit():
        config_exclude_count = int(history_limit_option) * 2 + 2
    else:
        config_exclude_count = DEFAULT_EXCLUDE_TURNS * 2 + 2

    final_exclude_count = max(exclude_recent_messages, config_exclude_count)
    return config_exclude_count, final_exclude_count


def _conversation_date_patterns():
    date_patterns = [
        re.compile(r'(\d{4}-\d{2}-\d{2}) \(...\) \d{2}:\d{2}:\d{2}'),
        re.compile(r'###\s*(\d{4}-\d{2}-\d{2})')
    ]
    return date_patterns


def _matching_blocks(lines, search_end_line, header_indices, search_keywords, date_patterns, source):
    found_blocks = []
    processed_blocks_content = set()

    for i, line in enumerate(lines[:search_end_line]):
        if any(k in line.lower() for k in search_keywords):
            start_index = 0
            for h_idx in reversed(header_indices):
                if h_idx <= i:
                    start_index = h_idx
                    break

            end_index = len(lines)
            for h_idx in header_indices:
                if h_idx > start_index:
                    end_index = h_idx
                    break

            block_content = "".join(lines[start_index:end_index]).strip()
            if block_content not in processed_blocks_content:
                processed_blocks_content.add(block_content)

                block_date = None
                for pattern in date_patterns:
                    matches = list(pattern.finditer(block_content))
                    if matches:
                        block_date = matches[-1].group(1)
                        break

                found_blocks.append({
                    "content": block_content,
                    "date": block_date,
                    "source": source
                })
    return found_blocks


def _unique_recent_first(found_blocks):
    # 1. 日付順（新しい順）にソート
    found_blocks = sorted(found_blocks, key=lambda x: x.get('date') or '0000-00-00', reverse=True)

    # [2026-01-08 追加] コンテンツベースの重複除去
    unique_blocks = []
    seen_contents = set()
    for b in found_blocks:
        content_key = b.get('content', '')[:200]  # 先頭200文字で重複判定
        if content_key not in seen_contents:
            seen_contents.add(content_key)
            unique_blocks.append(b)
    return unique_blocks


def _format_conversation_results(query, limited_blocks):
    result_parts = [f'【過去の会話ログからの検索結果：「{query}」】\n']

    for res in limited_blocks:
        date_str = f"日付: {res['date']}頃" if res['date'] else "日付不明"
        source_file = res['source']
        # [2026-01-27] ヘッダーの簡略化 (## AGENT:ペルソナ -> ペルソナ)
        raw_content = res['content']
        raw_content = re.sub(r'^## (?:USER|AGENT|SYSTEM):(.*)$', r'\1', raw_content, flags=re.MULTILINE)

        # [2026-01-07 追加] 長すぎるブロックを切り捨て（500文字上限）
        if len(raw_content) > 500:
            raw_content = raw_content[:500] + "\n...【続きあり→read_memory_context使用】"

        result_parts.append(f"- [出典: {source_file}, {date_str}]\n{raw_content}")

    final_result = "\n\n".join(result_parts)
    return final_result


def _context_input_error(search_text, room_name):
    if not search_text or not room_name:
        return "【エラー】検索テキストとルーム名が必要です。"

    # 検索テキストが短すぎる場合は警告
    if len(search_text) < 10:
        return "【エラー】検索テキストが短すぎます。検索結果に含まれていた文章の一部（10文字以上）を指定してください。"
    return None


def _trim_context(found_context, search_text):
    # 上限（2000文字）を適用
    MAX_CONTEXT_LENGTH = 2000
    if len(found_context) > MAX_CONTEXT_LENGTH:
        # 検索テキストの位置を中心に切り出す
        search_pos = found_context.find(search_text)
        if search_pos != -1:
            half_len = MAX_CONTEXT_LENGTH // 2
            start = max(0, search_pos - half_len)
            end = min(len(found_context), search_pos + len(search_text) + half_len)
            found_context = found_context[start:end]
            if start > 0:
                found_context = "...（前略）...\n" + found_context
            if end < len(found_context):
                found_context = found_context + "\n...（後略）..."
    return found_context


def _find_context(content, search_text, context_lines):
    # 検索テキストが含まれているかチェック
    if search_text not in content:
        return None

    lines = content.split('\n')

    # 検索テキストを含む行を見つける
    target_line_idx = None
    for i, line in enumerate(lines):
        if search_text in line:
            target_line_idx = i
            break

    # 行が見つからない場合（複数行にまたがる場合）
    if target_line_idx is None:
        # 全体から該当部分を抽出
        start_idx = content.find(search_text)
        if start_idx != -1:
            # 前後2000文字を取得
            context_start = max(0, start_idx - 1000)
            context_end = min(len(content), start_idx + len(search_text) + 1000)
            found_context = content[context_start:context_end]
            return found_context
    else:
        # 行ベースで前後のコンテキストを取得
        start_line = max(0, target_line_idx - context_lines // 2)
        end_line = min(len(lines), target_line_idx + context_lines // 2)

        context_lines_list = lines[start_line:end_line]
        found_context = '\n'.join(context_lines_list)
        return found_context


def _memory_search_error(query, room_name, api_key):
    if not query or not room_name:
        return "【エラー】検索クエリとルーム名が必要です。"

    if not api_key:
        return "【エラー】APIキーが必要です。"
    return None


def _diary_entry(instructions, now):
    date_header = f"### {now.strftime('%Y-%m-%d')}"
    timestamp = now.strftime("[%H:%M]")

    # 追記内容の構築
    append_content = ""
    for inst in instructions:
        text = inst.get("content", "")
        if text and str(text).strip() and str(text).strip() != 'None':
            append_content += f"{timestamp} {text}\n"
    return date_header, append_content


def _insert_diary_entry(content, date_header, append_content):
    # 日付ヘッダーが既にあるかチェック
    if date_header not in content:
        # 日記セクションの直後（理想的）またはファイルの最後に日付ヘッダーを追加
        if "## 日記 (Diary)" in content:
            content = content.replace("## 日記 (Diary)", f"## 日記 (Diary)\n\n{date_header}\n", 1)
        else:
            content += f"\n\n{date_header}\n"

    # 該当の日付ヘッダーの直後に追記
    # 次の日のヘッダー(###, **)、または次の大セクション(## )を探す
    header_pos = content.find(date_header)
    search_start = header_pos + len(date_header)
    next_boundary_match = re.search(r'^[\*\s]*(?:###|##|\*\*|#)', content[search_start:], re.MULTILINE)

    if next_boundary_match:
        next_section_pos = search_start + next_boundary_match.start()
        # セクション末尾に追記
        content = content[:next_section_pos].strip() + "\n" + append_content + "\n" + content[next_section_pos:]
    else:
        # 文末に追記
        content = content.strip() + "\n" + append_content
    return content
