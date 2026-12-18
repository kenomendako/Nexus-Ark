"""静止画アバター用のローカルモデル探索と、所有者が確認したモデルだけの取得。"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, StrictBool

from api.record_notes import RecordNotesError

DEPTH_MODEL = "depth-anything-v2-small.onnx"
CUTOUT_MODEL = "isnet-anime.onnx"


def _search_roots():
    app = Path(__file__).resolve().parents[1]
    return dict.fromkeys((Path.cwd(), app, app.parent))


def resolve_model(env_name: str, *names: str) -> Path | None:
    override = os.environ.get(env_name)
    if override:
        # 明示指定の誤りを別モデルへの暗黙の切替で隠さない。
        path = Path(override)
        return path if path.is_file() else None
    for root in _search_roots():
        for name in names:
            path = root / "models" / name
            if path.is_file():
                return path
    return None


@dataclass(frozen=True)
class Model:
    filename: str
    url: str
    size: int
    digest: str
    license: str = "Apache-2.0"


MODELS = {
    "cutout": Model(
        CUTOUT_MODEL, "https://huggingface.co/skytnt/anime-seg/resolve/"
        "a0a563c41338cbe0d23dfb4bfc3e243c518e5768/isnetis.onnx", 176069933,
        "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99",
    ),
    "depth": Model(
        DEPTH_MODEL, "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/"
        "413ce838e669ab7dfc01a6a396bf3d4397286d7f/onnx/model_quantized.onnx", 27258801,
        "fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d",
    ),
}
_DOWNLOAD = Lock()


class DownloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model_id: Literal["cutout", "depth"]
    confirmed: StrictBool


def _directory() -> Path:
    app = Path(__file__).resolve().parents[1]
    # 配布版の更新で差し替わる app の外に保存する。
    return (app.parent if app.name == "app" else app) / "models"


def _status(model_id: str) -> dict:
    from api import avatar_cutout, avatar_depth

    spec = MODELS[model_id]
    resolver = avatar_cutout if model_id == "cutout" else avatar_depth
    current = resolver._resolve_model_path()
    override = os.getenv(f"NEXUS_AVATAR_{model_id.upper()}_MODEL")
    return {"installed": current is not None, "size": spec.size, "license": spec.license,
            "path": str(current or override or _directory() / spec.filename), "override": bool(override)}


def status() -> dict:
    try:
        import onnxruntime
        available = bool(onnxruntime.get_available_providers())
    except (ImportError, OSError, RuntimeError):
        available = False
    return {"onnxruntime": available, "models": {key: _status(key) for key in MODELS}}


def _chunks(url: str):
    # 公開元の固定URLから署名付きCDNへリダイレクトされる。
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        if response.url.scheme != "https":
            raise RecordNotesError("model_transport", "取得元を確認できません。", 502)
        yield from response.iter_bytes(chunk_size=1024 * 1024)


def download(request: DownloadModel) -> dict:
    if not request.confirmed:
        raise RecordNotesError("model_confirmation", "取得の確認が必要です。", 422)
    if not _DOWNLOAD.acquire(blocking=False):
        raise RecordNotesError("model_busy", "モデルを取得中です。", 409)
    try:
        info = _status(request.model_id)
        if info["installed"]:
            return info
        if info["override"]:
            raise RecordNotesError("model_override", "環境変数の指定先を確認してください。", 409)
        spec = MODELS[request.model_id]
        directory = _directory()
        target = directory / spec.filename
        if directory.is_symlink() or target.is_symlink():
            raise RecordNotesError("model_directory", "モデルの保存先を確認してください。", 409)
        directory.mkdir(exist_ok=True)
        digest, size = hashlib.sha256(), 0
        output = NamedTemporaryFile(dir=directory, delete=False, suffix=".part")
        temp = Path(output.name)
        try:
            with output:
                for chunk in _chunks(spec.url):
                    size += len(chunk)
                    if size > spec.size:
                        raise RecordNotesError("model_size", "モデルの容量が上限を超えました。", 502)
                    digest.update(chunk)
                    output.write(chunk)
            if size != spec.size or digest.hexdigest() != spec.digest:
                raise RecordNotesError("model_digest", "モデルのSHA-256検証に失敗しました。", 502)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        return _status(request.model_id)
    except (httpx.HTTPError, OSError) as exc:
        raise RecordNotesError("model_download", "取得できません。通信と保存先を確認してください。", 502) from exc
    finally:
        _DOWNLOAD.release()
