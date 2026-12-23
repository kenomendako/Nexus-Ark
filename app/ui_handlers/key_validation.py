"""有料APIキー名の選択値の正規化。"""

from typing import List

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _normalize_paid_key_names(paid_key_names: List[str], valid_key_names: set[str]) -> List[str]:
    """CheckboxGroupの値を、保存可能なキー名リストへ正規化する。"""
    normalized_paid_keys = []
    for key_name in paid_key_names:
        if not isinstance(key_name, str):
            continue
        cleaned_key_name = key_name.strip()
        if cleaned_key_name in valid_key_names and cleaned_key_name not in normalized_paid_keys:
            normalized_paid_keys.append(cleaned_key_name)
    return normalized_paid_keys
