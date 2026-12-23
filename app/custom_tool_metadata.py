"""ローカルツールとMCPのメタデータ整形。"""

from typing import Any, Dict, List, Optional


def metadata_key(source: str, source_name: str, tool_name: str) -> str:
    """設定保存用の安定キーを生成する。"""
    return f"{source}:{source_name}:{tool_name}"


def _shorten(text: str, limit: int = 180) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[:limit - 1].rstrip() + "..."


def normalize_tool_metadata(
    *,
    shorten, make_key, default_prompt,
    source: str,
    source_name: str,
    tool_name: str,
    description: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    meta = dict(metadata or {})
    summary = meta.get("summary") or shorten(description)
    return {
        "source": source,
        "source_name": source_name,
        "tool_name": tool_name,
        "display_name": meta.get("display_name") or tool_name,
        "summary": summary,
        "use_when": meta.get("use_when", ""),
        "result_prompt": meta.get("result_prompt") or default_prompt,
        "visibility": meta.get("visibility", "normal"),
        "metadata_key": make_key(source, source_name, tool_name),
    }


def extract_metadata(raw, tool_name: str) -> dict:
    if not isinstance(raw, dict):
        return {}

    if tool_name in raw and isinstance(raw.get(tool_name), dict):
        return dict(raw[tool_name])

    # 単一ツールファイル向けの省略形: NEXUS_TOOL_METADATA = {"summary": "..."}
    known_keys = {"display_name", "summary", "use_when", "result_prompt", "visibility"}
    if any(k in raw for k in known_keys):
        return dict(raw)
    return {}


def result_prompt(meta, was_error: bool, default_prompt: str) -> str:
    if not isinstance(meta, dict):
        return ""
    prompt = meta.get("result_prompt") or default_prompt
    if was_error and "失敗" not in prompt and "エラー" not in prompt:
        prompt += " 失敗やエラーが含まれる場合は、成功したように扱わず正直に説明してください。"
    return str(prompt).strip()


def get_dependencies(code: str) -> List[str]:
    """コード内の # dependencies: pkg1, pkg2 形式のコメントを抽出する"""
    deps = []
    for line in code.splitlines():
        line = line.strip()
        if line.startswith("# dependencies:"):
            parts = line.replace("# dependencies:", "").split(",")
            deps.extend([p.strip() for p in parts if p.strip()])
    return deps
