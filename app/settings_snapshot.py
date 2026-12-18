"""設定スナップショットの厳格読取と値版照合。

通常の設定読取には自己修復や初期化を許す既存経路がある一方、複数画面から
差分を保存する経路では、読取時の内容が正本と一致していることを確認してから
同じロック内で書き込む必要がある。このモジュールは、そのCAS経路だけで使う
副作用のない読取と、欠損/nullを区別する値ハッシュを提供する。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def _reject_constant(value):
    raise ValueError("設定内の非有限数は扱えません")


class SettingsConflictError(ValueError):
    """設定スナップショットが保存時の期待値と一致しない。"""


def read_settings_json(path: str | Path) -> dict[str, Any]:
    """既存のJSON設定を修復・初期化せず、辞書として厳格に読む。

    欠損ファイルは ``FileNotFoundError``、空・不正JSON・辞書以外は
    ``ValueError`` とする。呼び出し元がファイルロックを保持している場合も、
    この関数は追加のロックやバックアップ復元を行わない。
    """

    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(str(target))

    try:
        with target.open("r", encoding="utf-8") as handle:
            content = handle.read(8 * 1024 * 1024 + 1)
        if len(content.encode("utf-8")) > 8 * 1024 * 1024:
            raise ValueError("設定が読取上限を超えました")
        if not content.strip():
            raise ValueError(f"設定ファイルが空です: {target}")
        value = json.loads(content, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(f"設定ファイルのJSONが不正です: {target}") from exc
    except OSError:
        # I/O失敗は呼び出し元で保存失敗として扱えるよう、そのまま伝える。
        raise

    if not isinstance(value, dict):
        raise ValueError(f"設定ファイルのルートが辞書ではありません: {target}")
    return value


def _revision_payload(mapping: Mapping[str, Any], key: str) -> dict[str, Any]:
    if key not in mapping:
        return {"state": "absent"}
    value = mapping[key]
    if value is None:
        return {"state": "null"}
    return {"state": "value", "value": value}


def value_revision(mapping: Mapping[str, Any], key: str) -> str:
    """mapping[key]の値版を返す（キー欠損とnullを別値として扱う）。"""

    if not isinstance(mapping, Mapping):
        raise TypeError("value_revisionの対象は辞書相当である必要があります")
    payload = json.dumps(
        _revision_payload(mapping, key),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def assert_expected_value_hashes(
    mapping: Mapping[str, Any],
    expected_value_hashes: Mapping[str, str] | None,
) -> None:
    """期待値版を現在値と比較し、不一致なら ``SettingsConflictError`` を送出する。"""

    if expected_value_hashes is None:
        return
    if not isinstance(expected_value_hashes, Mapping):
        raise TypeError("expected_value_hashesは辞書相当である必要があります")
    for key, expected in expected_value_hashes.items():
        actual = value_revision(mapping, str(key))
        if actual != expected:
            raise SettingsConflictError(
                f"設定が更新されています: {key} (expected={expected}, actual={actual})"
            )
