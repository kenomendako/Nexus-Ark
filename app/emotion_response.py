"""応答末尾の感情差分を、ルーム内の持続感情へ安全に反映する。

通常の ``persona_emotion``（その応答時の表出）とは別に、本人が応答中に
明示した持続感情の差分だけを扱う。モデルへ渡す値には内部IDやrevisionを
含めず、生成時に作った短命な参照値で状態の版と結び付ける。
"""

from __future__ import annotations

import json
import math
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from filelock import Timeout

from emotion_definition_manager import EMOTION_LABELS
from motivation_manager import MotivationManager


_REF_PATTERN = re.compile(r"e_[0-9a-f]{12}\Z")
_INTENSITY_PATTERN = re.compile(
    r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?\Z"
)
_ATTRIBUTE_PATTERN = re.compile(
    r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')"
)
_TAG_PATTERN = re.compile(
    r"<(?P<name>emotion_update|persona_emotion|memory_trace|entity_memory_trace)\b"
    r"(?P<attrs>[^<>]*?)/>",
    re.IGNORECASE,
)
_THOUGHT_OPEN_PATTERN = re.compile(
    r"(?:\[THOUGHTS?\]|【Thoughts?】|<thinking\b[^>]*>)", re.IGNORECASE
)
_THOUGHT_CLOSE_PATTERN = re.compile(
    r"(?:\[/THOUGHTS?\]|【/Thoughts?】|</thinking>)", re.IGNORECASE
)


def _new_ref(used: set[str]) -> str:
    """衝突しない短命参照値を作る。衝突時は同じ生成内だけ再試行する。"""
    while True:
        ref = "e_" + secrets.token_hex(6)
        if ref not in used:
            used.add(ref)
            return ref


def _catalog_rows(room_name: str) -> List[Dict[str, Any]]:
    """変更を起こさず、現在利用できる感情項目だけを返す。"""
    manager = MotivationManager(room_name, initialize=False)
    rows = manager.get_emotion_catalog()
    if not isinstance(rows, list):
        return []
    result: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        category = row.get("category")
        # neutralは定義管理・持続状態の対象ではないため、通常タグに任せる。
        if not isinstance(category, str) or category == "neutral":
            continue
        if category not in EMOTION_LABELS and not category.startswith("custom_"):
            continue
        if row.get("status") not in {"unreported", "active", "settled"}:
            continue
        if row.get("definition_valid") is not True or row.get("enabled") is not True:
            continue
        if row.get("configured_decay_policy_valid") is not True:
            continue
        result.append(row)
    return result


def _display_row(row: Dict[str, Any], ref: str) -> Dict[str, Any]:
    """モデルへ渡す、内部ID・版を含まない表示行を作る。"""
    display: Dict[str, Any] = {
        "ref": ref,
        "name": str(row.get("name") or row.get("category") or "感情"),
        "status": row["status"],
    }
    description = row.get("description")
    if isinstance(description, str) and description:
        display["description"] = description
    if row["status"] == "active":
        # intensityは本人の申告、current_intensityは減衰後の参考値である。
        if isinstance(row.get("intensity"), (int, float)) and not isinstance(row.get("intensity"), bool):
            display["reported_intensity"] = float(row["intensity"])
        if isinstance(row.get("current_intensity"), (int, float)) and not isinstance(row.get("current_intensity"), bool):
            display["current_reference_intensity"] = float(row["current_intensity"])
        if isinstance(row.get("started_at"), str):
            display["reported_at"] = row["started_at"]
    return display


def build_emotion_response_context(room_name: str) -> Tuple[str, Dict[str, Any]]:
    """応答生成用の感情一覧と、反映用の短命snapshotを返す。

    ``MotivationManager(..., initialize=False)`` と一覧の読み取りだけを使うため、
    未申告項目やログを初期化しない。返したsnapshotは同一応答にだけ使用する。
    """
    rows = _catalog_rows(room_name)
    used: set[str] = set()
    items: Dict[str, Dict[str, Any]] = {}
    display_rows: List[Dict[str, Any]] = []
    for row in rows:
        ref = _new_ref(used)
        revision = row.get("revision") if row.get("status") != "unreported" else None
        item = {
            "category": row["category"],
            "definition_revision": row.get("definition_revision"),
            "revision": revision,
            "status": row["status"],
        }
        items[ref] = item
        display_rows.append(_display_row(row, ref))
    snapshot: Dict[str, Any] = {"room_name": room_name, "items": items}
    if not display_rows:
        return "", snapshot
    payload = json.dumps(display_rows, ensure_ascii=False, separators=(",", ":"))
    text = (
        "\n### 応答中に見直せる感情（必要な項目だけ）\n"
        "基本感情と独自項目を同じ一覧で示します。全項目を採点する必要はありません。"
        "残したい変化・強さ・落ち着きを感じた項目だけ、応答の完全な末尾に"
        "<emotion_update ref=\"参照値\" intensity=\"0.0〜1.0\"/> または "
        "<emotion_update ref=\"参照値\" settle=\"true\"/> を付けられます。"
        "数値化しない、言葉だけで表す、何も記録しない選択もできます。"
        "同じ強さの転記は不要です。activeのreported_intensityは申告値、"
        "current_reference_intensityは時間減衰の参考値です。\n"
        "項目一覧（refはこの応答だけの参照値）：" + payload + "\n"
    )
    return text, snapshot


def _parse_attributes(raw: str) -> Optional[Dict[str, str]]:
    """XML風タグの属性を、未知属性・重複・連結を拒否して読む。"""
    attrs: Dict[str, str] = {}
    pos = 0
    raw = raw.strip()
    while pos < len(raw):
        match = _ATTRIBUTE_PATTERN.match(raw, pos)
        if match is None:
            return None
        name = match.group(1)
        if name in attrs:
            return None
        attrs[name] = match.group(2) if match.group(2) is not None else match.group(3)
        pos = match.end()
        if pos < len(raw) and not raw[pos].isspace():
            return None
        while pos < len(raw) and raw[pos].isspace():
            pos += 1
    return attrs


def _inside_thought(text: str, position: int) -> bool:
    """本文に残った思考ブロック内のタグを保存対象から除く。"""
    prefix = text[:position]
    return len(_THOUGHT_OPEN_PATTERN.findall(prefix)) > len(_THOUGHT_CLOSE_PATTERN.findall(prefix))


def _inside_fence(text: str, position: int) -> bool:
    """未完了のMarkdownコードフェンス内のタグを保存対象から除く。

    行頭（最大3空白）のbacktick/tildeだけをフェンスとして扱う。本文中の
    ````` ``や、開きと異なる文字・短い閉じフェンスはリテラルとして残す。
    """
    state: Optional[Tuple[str, int]] = None
    prefix = text[:position]
    for line in prefix.splitlines():
        match = re.match(r"^[ ]{0,3}(?P<run>`{3,}|~{3,})(?P<rest>.*)$", line)
        if match is None:
            continue
        run = match.group("run")
        rest = match.group("rest")
        if state is None:
            state = (run[0], len(run))
            continue
        if run[0] == state[0] and len(run) >= state[1] and not rest.strip():
            state = None
    return state is not None


def _inside_markdown_example(text: str, position: int) -> bool:
    """引用行・4空白インデントコード内のタグを保存対象から除く。"""
    line_start = text.rfind("\n", 0, position) + 1
    line_prefix = text[line_start:position]
    if re.match(r"^[ ]{0,3}>", line_prefix):
        return True
    return line_prefix.startswith("    ")


def _trailing_tag_matches(text: str):
    """末尾の連続した既知メタデータタグ群だけを返す。"""
    matches = list(_TAG_PATTERN.finditer(text))
    if not matches:
        return []
    selected = [matches[-1]]
    cursor = matches[-1].start()
    for match in reversed(matches[:-1]):
        between = text[match.end():cursor]
        if between.strip():
            break
        selected.append(match)
        cursor = match.start()
    selected.reverse()
    if text[selected[-1].end():].strip():
        return []
    return selected


def _parse_update(match) -> Optional[Tuple[str, str, Optional[float]]]:
    attrs = _parse_attributes(match.group("attrs"))
    if attrs is None or set(attrs) not in ({"ref", "intensity"}, {"ref", "settle"}):
        return None
    ref = attrs.get("ref", "")
    if _REF_PATTERN.fullmatch(ref) is None:
        return None
    if "settle" in attrs:
        if attrs["settle"] != "true":
            return None
        return ref, "settle", None
    intensity_text = attrs["intensity"].strip()
    if _INTENSITY_PATTERN.fullmatch(intensity_text) is None:
        return None
    try:
        intensity = float(intensity_text)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(intensity) or not 0 <= intensity <= 1:
        return None
    return ref, "reassess", intensity


def apply_emotion_response(room_name: str, response_text: str, snapshot: Dict[str, Any]) -> List[str]:
    """末尾の感情差分を保存し、成功したカテゴリ名を返す。

    不正なタグ・古いsnapshot・競合するrevisionはその項目だけを拒否する。
    応答本文や、別の独立した項目の更新を巻き戻さない。差分が一つも有効でない
    場合は ``MotivationManager`` の書き込み処理を呼ばない。
    """
    if not isinstance(room_name, str) or not isinstance(response_text, str) or not isinstance(snapshot, dict):
        return []
    if snapshot.get("room_name") != room_name or not isinstance(snapshot.get("items"), dict):
        return []
    matches = _trailing_tag_matches(response_text)
    updates: List[Tuple[str, str, Optional[float]]] = []
    tag_ref_counts: Dict[str, int] = {}
    for match in matches:
        if match.group("name").lower() != "emotion_update":
            continue
        if (_inside_thought(response_text, match.start())
                or _inside_fence(response_text, match.start())
                or _inside_markdown_example(response_text, match.start())):
            continue
        # 他属性が壊れたタグも、そのrefと正常なタグが重なっていれば採用しない。
        for attribute in _ATTRIBUTE_PATTERN.finditer(match.group("attrs")):
            if attribute.group(1) != "ref":
                continue
            raw_ref = attribute.group(2) if attribute.group(2) is not None else attribute.group(3)
            if _REF_PATTERN.fullmatch(raw_ref):
                tag_ref_counts[raw_ref] = tag_ref_counts.get(raw_ref, 0) + 1
        parsed = _parse_update(match)
        if parsed is not None:
            updates.append(parsed)
    if not updates:
        return []

    successful: List[str] = []
    manager = MotivationManager(room_name, initialize=False)
    for ref, action, intensity in updates:
        if tag_ref_counts.get(ref) != 1:
            continue
        item = snapshot["items"].get(ref)
        if not isinstance(item, dict):
            continue
        category = item.get("category")
        definition_revision = item.get("definition_revision")
        if not isinstance(category, str) or not isinstance(definition_revision, str):
            continue
        revision = item.get("revision")
        if revision is not None and not isinstance(revision, str):
            continue
        try:
            updated = manager.review_emotion(
                category,
                action,
                intensity=intensity,
                expected_revision=revision,
                expected_definition_revision=definition_revision,
                skip_unchanged=True,
            )
        except (ValueError, TypeError, OSError, Timeout):
            continue
        # skip_unchangedのno-opは保存成功ではあるが、今回の変化として返さない。
        if (revision is not None and isinstance(updated, dict)
                and updated.get("revision") == revision):
            continue
        successful.append(category)
    return successful
