"""エンティティの名前、候補比較、統合本文の純粋変換。"""

import json
import math
import re
import unicodedata


def _normalize_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(name or "")).strip().lower()
    normalized = re.sub(r"\s+", " ", normalized)
    normalized = re.sub(r"[「」『』【】\[\]()（）]", "", normalized)
    normalized = re.sub(r"(さん|ちゃん|くん|様|さま)$", "", normalized)
    return normalized.strip()


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(a) * float(a) for a in left))
    right_norm = math.sqrt(sum(float(b) * float(b) for b in right))
    if left_norm <= 0 or right_norm <= 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _merge_pair_key(left_id: str, right_id: str) -> str:
    return "::".join(sorted([str(left_id or ""), str(right_id or "")]))


def _clean_merge_text(text: str) -> str:
    if not text:
        return ""
    cleaned_lines = []
    skipping_merge_note = False
    for raw_line in str(text).splitlines():
        line = raw_line.rstrip()
        lowered = line.lower().strip()
        if lowered.startswith("--- merged entity memory ---"):
            skipping_merge_note = True
            continue
        if skipping_merge_note:
            if not line.strip():
                skipping_merge_note = False
            continue
        cleaned_lines.append(line)
    cleaned = "\n".join(cleaned_lines).strip()
    cleaned = re.sub(r"^#\s*Entity Memory:\s*.*$", "", cleaned, flags=re.MULTILINE).strip()
    cleaned = re.sub(r"^Created:\s*.*$", "", cleaned, flags=re.MULTILINE).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _build_entity_merge_prompt(target_name: str, source_name: str, target_content: str, source_content: str, reason: str = "") -> str:
    reason_block = f"\n【統合理由】\n{reason}\n" if reason else ""
    return f"""あなたはエンティティ記憶の統合作業者である。
以下の二つは同じ対象に関する別バージョンの記憶だとみなし、一本のエンティティ記憶に再構成せよ。

【対象名】
{target_name}

【統合元】
{source_name}

【既存本文】
{target_content}

【追加本文】
{source_content}
{reason_block}
【統合ルール】
1. 単なる追記や上下併記にはしない。
2. 重複する説明は一つにまとめる。
3. 事実が両方にまたがる場合は、より包括的で自然な表現に再構成する。
4. 矛盾がある場合は、断定を弱めて「記録上は〜」「現時点では〜」の形で統合する。
5. 追加された注記や統合ログは本文に残さない。
6. 出力は統合後の本文のみとし、前置きや解説は一切書かない。

【推奨構成】
# Entity Memory: {target_name}
## 定義と本質
## 構造と機能
## 私との関わり
## 現在の課題と展望
"""


def _extract_json_object(text: str) -> dict | None:
    if not text:
        return None
    cleaned = text.strip()
    json_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not json_match:
        return None
    try:
        parsed = json.loads(json_match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def make_entity_id(normalized_name, index):
    safe = re.sub(r"[^0-9a-zA-Z_]+", "_", normalized_name).strip("_")
    if not safe:
        safe = "entity"
    entity_id = f"ent_{safe[:48]}"
    if not index or entity_id not in index.get("entities", {}):
        return entity_id
    suffix = 2
    while f"{entity_id}_{suffix}" in index.get("entities", {}):
        suffix += 1
    return f"{entity_id}_{suffix}"


def split_name_root(normalized):
    separators = ["の", "・", " ", ":", "："]
    positions = [normalized.find(separator) for separator in separators if normalized.find(separator) > 0]
    if not positions:
        return normalized, False
    first = min(positions)
    return normalized[:first].strip(), True


def compare_roots(source_root, source_has_separator, target_root, target_has_separator, similarity):
    if source_root and target_root and source_root == target_root:
        return True, "root_match"
    if not source_has_separator and not target_has_separator and similarity >= 0.95:
        return True, "bare_name_high_similarity"
    return False, "root_mismatch"


def merge_cleaned_content(target_name, target_body, source_body):
    merged_chunks: list[str] = []
    seen = set()

    for chunk in (target_body, source_body):
        for part in re.split(r"\n{2,}", chunk):
            text = part.strip()
            if not text:
                continue
            normalized = re.sub(r"\s+", " ", text)
            if normalized in seen:
                continue
            seen.add(normalized)
            merged_chunks.append(text)

    merged_body = "\n\n".join(merged_chunks).strip()
    if not merged_body:
        merged_body = source_body or target_body
    if not merged_body.startswith("#"):
        merged_body = f"# Entity Memory: {target_name}\n\n{merged_body}".strip()
    return re.sub(r"\n{3,}", "\n\n", merged_body).strip()
