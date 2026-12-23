"""衣装カタログと外見表示の整形。"""

from pathlib import Path
from typing import Any, Dict, List, Optional


def _normalize_reference_images(reference_images) -> List[str]:
    if not reference_images:
        return []
    if isinstance(reference_images, str):
        items = [line.strip() for line in reference_images.splitlines()]
    else:
        items = [str(item or "").strip() for item in reference_images]
    result = []
    for item in items:
        if not item or item in result:
            continue
        if ".." in Path(item).parts:
            continue
        result.append(item)
    return result


def _normalize_tags(tags) -> List[str]:
    if not tags:
        return []
    if isinstance(tags, str):
        items = [item.strip() for item in tags.replace("\n", ",").split(",")]
    else:
        items = [str(item or "").strip() for item in tags]
    result = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


def _appearance_item_line(item: Optional[Dict[str, Any]]) -> Optional[str]:
    if not item:
        return None
    name = str(item.get("name") or "").strip()
    if not name:
        return None
    part = str(item.get("part") or "").strip()
    description = str(item.get("description") or "").strip()
    line = name
    if part:
        line += f"（{part}）"
    if description:
        line += f": {description}"
    return line


def _catalog_from_items(records, normalize_item) -> Dict[str, Any]:
    items = []
    seen = set()
    for item in records:
        normalized = normalize_item(item)
        if not normalized or normalized["id"] in seen:
            continue
        seen.add(normalized["id"])
        items.append(normalized)
    return {"items": items}


def _format_outfit_line(display_name: str, note: str, names: List[str]) -> str:
    if note and names:
        content = f"{note}（着用: {', '.join(names)}）"
    elif note:
        content = note
    elif names:
        content = f"着用: {', '.join(names)}"
    else:
        content = "特に指定なし"

    return f"- {display_name}: {content}"


def _format_appearance_prompt(base: str, note: str, item_lines: List[str], extra: str) -> str:
    prompt_lines = [
        "Generate a full-body appearance image based on the current appearance profile and outfit.",
    ]
    if base:
        prompt_lines.append(f"Base appearance: {base}")
    if note:
        prompt_lines.append(f"Current outfit note: {note}")
    if item_lines:
        prompt_lines.append("Worn items:")
        prompt_lines.extend(f"- {line}" for line in item_lines)
    if extra:
        prompt_lines.append(f"Additional request: {extra}")

    if len(prompt_lines) == 1:
        return ""
    return "\n".join(prompt_lines)
