"""読み上げテキストと音声パラメータの整形。"""

from typing import Any, Dict, Optional


def _safe_filename_part(value: Any) -> str:
    safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in str(value or "voice"))
    return safe[:80] or "voice"


def _normalize_voicevox_base_url(base_url: Optional[str], provider: str) -> str:
    default_urls = {
        "aivisspeech": "http://127.0.0.1:10101",
        "voicevox": "http://127.0.0.1:50021",
        "coeiroink": "http://127.0.0.1:50032",
    }
    normalized = (base_url or default_urls.get(provider) or default_urls["voicevox"]).strip()
    return normalized.rstrip("/") + "/"


def _parse_voicevox_parameters(style_prompt: Optional[str]) -> Dict[str, float]:
    """
    style_promptからVOICEVOX用の音響パラメータを抽出する。
    対応フォーマット例:
      "話速: 1.2, 音高: -0.05, 抑揚: 1.1, 音量: 1.0"
      "speedScale=1.2; pitchScale=-0.05"
    """
    import re
    params = {}
    if not style_prompt:
        return params

    patterns = {
        "speedScale": [
            r"話速[:= ]?\s*([0-9.]+)",
            r"speedScale\s*[:= ]?\s*([0-9.]+)",
            r"speed\s*[:= ]?\s*([0-9.]+)"
        ],
        "pitchScale": [
            r"音高[:= ]?\s*([-0-9.]+)",
            r"pitchScale\s*[:= ]?\s*([-0-9.]+)",
            r"pitch\s*[:= ]?\s*([-0-9.]+)"
        ],
        "intonationScale": [
            r"抑揚[:= ]?\s*([0-9.]+)",
            r"intonationScale\s*[:= ]?\s*([0-9.]+)",
            r"intonation\s*[:= ]?\s*([0-9.]+)"
        ],
        "volumeScale": [
            r"音量[:= ]?\s*([0-9.]+)",
            r"volumeScale\s*[:= ]?\s*([0-9.]+)",
            r"volume\s*[:= ]?\s*([0-9.]+)"
        ]
    }

    for key, pat_list in patterns.items():
        for pat in pat_list:
            match = re.search(pat, style_prompt, re.IGNORECASE)
            if match:
                try:
                    params[key] = float(match.group(1))
                    break
                except ValueError:
                    pass
    return params


def _parse_speakers_json(provider: str, speakers_data: Any) -> Dict[str, str]:
    parsed = {}
    if not isinstance(speakers_data, list):
        return parsed

    provider = provider.strip().lower()
    if provider == "coeiroink":
        for spk in speakers_data:
            spk_name = spk.get("speakerName", "")
            spk_uuid = spk.get("speakerUuid", "")
            for style in spk.get("styles", []):
                style_name = style.get("styleName", "")
                style_id = style.get("styleId")
                if spk_uuid and style_id is not None:
                    key = f"{spk_uuid}:{style_id}"
                    parsed[key] = f"{spk_name} ({style_name})"
    else:
        for spk in speakers_data:
            spk_name = spk.get("name", "")
            for style in spk.get("styles", []):
                style_name = style.get("name", "")
                style_id = style.get("id")
                if style_id is not None:
                    parsed[str(style_id)] = f"{spk_name} ({style_name})"
    return parsed


def _format_prompt(text_to_speak: str, style_prompt: Optional[str]) -> str:
    if style_prompt and style_prompt.strip():
        return f"{style_prompt.strip()}: {text_to_speak}"
    return text_to_speak


def _model_path(model_name: str) -> str:
    model = model_name.strip()
    return model if model.startswith("models/") else f"models/{model}"
