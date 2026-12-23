"""ワールドの見出しとモデル応答のテキスト変換。"""


def parse_world_content(content: str, *, warn=print) -> dict:
    world_data = {}
    current_area_key = current_place_key = None
    for line in content.splitlines():
        line_strip = line.strip()
        if line_strip.startswith("## "):
            current_area_key = line_strip[3:].strip()
            world_data.setdefault(current_area_key, {})
            current_place_key = None
        elif line_strip.startswith("### "):
            if current_area_key:
                current_place_key = line_strip[4:].strip()
                world_data[current_area_key][current_place_key] = ""
            else:
                warn(f"警告: エリアが定義される前に場所 '{line_strip}' が見つかりました。")
        elif current_area_key and current_place_key:
            places = world_data[current_area_key]
            if places[current_place_key]:
                places[current_place_key] += "\n" + line
            else:
                places[current_place_key] = line
    for places in world_data.values():
        for place, text in places.items():
            places[place] = text.strip()
    return world_data


def get_content_as_string(message) -> str:
    """
    LangChainのメッセージオブジェクトまたは文字列から、テキストコンテンツを安全に抽出する。
    マルチモーダル（リスト形式）のコンテンツにも対応。
    Google GenAI SDK (google-genai) の Response オブジェクトも考慮する。
    """
    if message is None:
        return ""
    if isinstance(message, str):
        return message

    # [2026-04-16 防御] message 自体が Response オブジェクト（属性アクセスのみ可）である可能性を考慮
    # 属性アクセスを徹底し、添え字アクセス( [] )を避ける

    # 1. content 属性の取得試行（AIMessage/AIMessageChunk等）
    content = getattr(message, 'content', message)

    # 2. Response オブジェクト (google-genai SDK / langgraph chunks) の判定
    # candidates 属性、あるいは text 属性を直接持つ場合（SDKの構造）
    try:
        # text 属性を直接持つ場合 (単純な応答オブジェクト)
        if hasattr(content, 'text') and isinstance(content.text, str):
            return content.text

        # candidates -> parts -> text の入れ子構造 (詳細な応答オブジェクト)
        if hasattr(content, 'candidates') and len(content.candidates) > 0:
            candidate = content.candidates[0]
            # candidate.content.parts
            candidate_content = getattr(candidate, 'content', None)
            if candidate_content and hasattr(candidate_content, 'parts'):
                text_parts = []
                for part in candidate_content.parts:
                    # part.text
                    p_text = getattr(part, 'text', None)
                    if p_text and isinstance(p_text, str):
                        text_parts.append(p_text)
                if text_parts:
                    return "\n".join(text_parts)
    except Exception:
        # 属性アクセスでも失敗する場合は諦めてフォールバックへ
        pass

    # 3. 既知の型（str, list, dict）の処理
    # ここからは message ではなく content (getattr後の値) を処理
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        # リストの場合（マルチモーダル）、type='text' の部分を結合する
        text_parts = []
        for part in content:
            if isinstance(part, dict):
                p_type = part.get('type')
                if p_type == 'text' or part.get("thought") is True:
                    text_parts.append(part.get('text', ''))
            elif hasattr(part, "text"):
                p_text = getattr(part, "text", None)
                if isinstance(p_text, str):
                    text_parts.append(p_text)
            elif isinstance(part, str):
                text_parts.append(part)
        return "\n".join(text_parts)

    # 万が一、content 属性のないオブジェクトが渡された場合のフォールバック
    if hasattr(message, 'text') and isinstance(message.text, str):
        return message.text

    return str(content) if content is not None else ""


def extract_text_from_llm_content(raw_content, *, unwrap, remove_thoughts) -> str:
    """応答をテキスト化し、呼び出し側の思考ログ除去処理を適用する。"""
    text = ""
    if raw_content is not None and not isinstance(raw_content, (str, list, dict)) and hasattr(raw_content, "content"):
        return unwrap(raw_content.content)
    if isinstance(raw_content, list):
        parts = []
        for item in raw_content:
            if isinstance(item, dict):
                # 'thinking' パートは明示的にタグで囲んで結合する
                if "thinking" in item:
                    parts.append(f"[THOUGHT]\n{item['thinking']}\n[/THOUGHT]")
                if "text" in item or "content" in item:
                    val = item.get("text") or item.get("content") or ""
                    parts.append(str(val))
            else:
                parts.append(str(item))
        text = "\n".join(parts).strip()
    elif isinstance(raw_content, dict):
        if "thinking" in raw_content:
            text = f"[THOUGHT]\n{raw_content['thinking']}\n[/THOUGHT]\n"
            text += str(raw_content.get("text") or raw_content.get("content") or "")
        else:
            text = str(raw_content.get("text") or raw_content.get("content") or raw_content).strip()
    elif raw_content is None:
        text = ""
    else:
        text = str(raw_content).strip()
    return remove_thoughts(text)
