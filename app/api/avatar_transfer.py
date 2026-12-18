"""所有者だけが使う表情リストの編集と、ルーム間の外見コピー。"""
from __future__ import annotations

import base64
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

import constants
from api import avatar_animation as watch, avatar_blink as blink, avatar_cutout
from api import avatar_expressions as face
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_json_write, _atomic_text_write, get_file_lock


class EditName(BaseModel, extra="forbid"):
    action: Literal["add", "remove"]
    name: str = Field(min_length=1, max_length=64)
    revision: str = Field(pattern=blink.HASH)


Part = Literal["names", "images", "blink", "layout", "stopwatch"]


class Transfer(BaseModel, extra="forbid"):
    source_room: str = Field(min_length=1, max_length=255)
    sections: list[Part] = Field(min_length=1, max_length=5)
    confirmation: str | None = Field(default=None, pattern=blink.HASH)


def _names_path(root):
    path = root / constants.EXPRESSIONS_FILE
    if path.is_symlink() or Path(str(path) + ".lock").is_symlink():
        raise RecordNotesError("avatar_path_invalid", "表情の保存先を確認できません。")
    return within(root, path)


def _update_names(config, names):
    names = [n for n in names if n not in face.SLOTS]
    updated = dict(config, expressions=names)
    updated["hidden_defaults"] = [n for n in constants.DEFAULT_EXPRESSIONS if n not in names]
    updated.setdefault("default_expression", "neutral")
    if updated["default_expression"] not in (*names, *face.SLOTS):
        updated["default_expression"] = "neutral" if "neutral" in names else "idle"
    return updated


def edit_name(room, request):
    root = room_root(room)
    name = request.name.strip()
    if request.action == "add":
        name = name.lower()
    if (not face.NAME.fullmatch(name) or name.lower() in (*face.SLOTS, "profile") or
            (request.action == "add" and name.lower() in ("__proto__", "constructor", "prototype"))):
        raise RecordNotesError("avatar_name_invalid", "基本枠以外の表情名を指定してください。", 422)
    path = _names_path(root)
    with get_file_lock(str(face._path(root))), get_file_lock(str(path)):
        config = face._legacy_config(root)
        if face._revision(config) != request.revision:
            raise RecordNotesError("avatar_names_changed", "別の画面で表情が変更されました。読み直してください。", 409)
        names = face.names_from_config(config)
        if request.action == "add":
            if any(n.casefold() == name.casefold() for n in names):
                raise RecordNotesError("avatar_name_exists", "その表情は登録済みです。", 409)
            names.append(name)
        elif name in names:
            names.remove(name)
        else:
            raise RecordNotesError("avatar_name_missing", "表情が見つかりません。", 404)
        _atomic_json_write(str(path), _update_names(config, names), durable=True)
    return {"room_id": room, "name": name}


def _asset(asset):
    # 画像以外のキーを移さない。元のハッシュと実データも照合する。
    if not isinstance(asset, dict) or not isinstance(asset.get("data"), str):
        raise ValueError("missing image data")
    verified = watch._image(asset["data"])
    if verified["sha256"] != asset["sha256"]:
        raise RecordNotesError("avatar_asset_invalid", "元画像を確認できません。", 422)
    return verified


def _read_slot(root, state, slot):
    image = state.get("images", {}).get(slot)
    if image:
        if not isinstance(image, dict) or not image.get("data") or not image.get("sha256"):
            raise ValueError("invalid image data")
        return image["data"], image["sha256"]
    path = face._legacy_asset(root, slot)
    if not path:
        return None, None
    if path.is_symlink():
        raise RecordNotesError("avatar_path_invalid", "リンクされた画像はコピーできません。", 422)
    try:
        data = face.appearance_images._read_verified(root, within(root, path)).content
    except face.appearance_images._ImageProblem as exc:
        raise RecordNotesError("avatar_asset_invalid", "旧画像を確認できません。", 422) from exc
    return base64.b64encode(data).decode(), hashlib.sha256(data).hexdigest()


def _copy_frame(saved, encoded, grip):
    request = blink.SaveBlink.model_validate(saved)
    if not request.image:
        raise ValueError("missing closed image")
    data = base64.b64decode(encoded, validate=True)
    if hashlib.sha256(data).hexdigest() != request.source_sha256:
        raise ValueError("invalid blink source")
    canvas = avatar_cutout.canvas(data)
    boxes = blink._boxes(canvas, request.eyes)
    for frame in (request.image, request.half_image):
        if frame:
            blink._validated_frame(frame, canvas, boxes)
    result = request.model_dump(mode="json", exclude_none=True, exclude={"revision", "frame"})
    if grip:
        result["gaze"] = False
        result.pop("gaze_settings", None)
    result["revision"] = blink._digest(json.dumps(result, sort_keys=True).encode())
    return result


class CopyPlan:
    def __init__(self, source, dest, sections):
        self.source, self.dest = source, dest
        self.src, self.dst = room_root(source), room_root(dest)
        self.sections = set(sections)
        self.changes = {}
        self.summary = {"add": [], "overwrite": [], "skip": []}
        self.checks = [source, dest, sorted(self.sections)]

    def record(self, label, previous, new):
        if previous != new:
            self.summary["overwrite" if previous else "add"].append(label)

    def eyes(self, target, slot, source_asset, dest_hash):
        encoded, sha = source_asset
        if not sha:
            return
        saved = blink._saved(self.src, target, slot)
        if not saved or saved.get("source_sha256") != sha:
            return
        label = ("本体" if target == "desktop" else "StopWatch") + "・瞬きと視線 " + slot
        if sha != dest_hash:
            self.summary["skip"].append(label + "（元画像が異なります）")
            return
        previous = blink._saved(self.dst, target, slot)
        updated = _copy_frame(saved, encoded, target == "stopwatch" and slot == "grip")
        self.checks.append(face._revision(previous))
        if previous != updated:
            self.record(label, previous, updated)
            self.changes[blink._path(self.dst, target, slot)] = updated

    def desktop(self, slots, available, source, dest):
        images = dict(dest.get("images", {}))
        originals = dict(dest.get("originals", {}))
        updated = dict(dest, images=images)
        if "layout" in self.sections:
            for key, model, label in (("framing", watch.AnimationFraming, "本体の構図"),
                                      ("breathing", face.AvatarBreathing, "呼吸・視差")):
                if key in source:
                    updated[key] = model.model_validate(source[key]).model_dump()
                    self.record(label, dest.get(key), updated[key])
        if self.sections & {"images", "blink"}:
            for slot in slots:
                encoded, sha = _read_slot(self.src, source, slot)
                if not sha:
                    continue
                if slot not in available:
                    self.summary["skip"].append(slot + "（表情リストの追加が必要です）")
                    continue
                _, old = _read_slot(self.dst, dest, slot)
                self.checks.append((slot, sha, old))
                if "images" in self.sections:
                    asset = _asset({"data": encoded, "sha256": sha})
                    original = source.get("images", {}).get(slot, {}).get("original_sha256")
                    if original:
                        item = _asset(source.get("originals", {}).get(original))
                        if item["sha256"] != original:
                            raise ValueError("invalid original")
                        originals[original] = item
                        asset["original_sha256"] = original
                    if sha != old or original != images.get(slot, {}).get("original_sha256"):
                        self.record("静止画 " + slot, old and (old, images.get(slot, {}).get("original_sha256")),
                                    (sha, original))
                        images[slot] = asset
                    old = sha
                if "blink" in self.sections:
                    self.eyes("desktop", slot, (encoded, sha), old)
        if "blink" in self.sections:
            # プロフィール自体は移さない。同一のプロフィール画像にだけ目元を適用。
            self.eyes("desktop", "profile", _read_slot(self.src, source, "profile"),
                      _read_slot(self.dst, dest, "profile")[1])
        if originals:
            updated["originals"] = originals
        if updated != (dest or {"images": {}}):
            if len(json.dumps(updated, ensure_ascii=False, indent=2).encode()) > face.MAX_STORE:
                raise RecordNotesError("avatar_image_capacity", "コピー先の画像容量を超えます。", 422)
            self.changes[face._path(self.dst)] = updated
        return updated

    def stopwatch(self, source, dest):
        path = watch._path(self.dest)
        original = watch._read(watch._path(self.source))
        current = watch._read(path)
        self.checks.extend([watch._revision(original), watch._revision(current)])
        updated = dict(current)
        if original:
            view = watch._view(self.source, original)
            if view["idle_source"] not in ("avatar", "custom") or (
                    view["idle_source"] == "custom" and not view["idle"]):
                raise ValueError("invalid idle source")
            for slot in ("idle", "grip"):
                if original.get(slot):
                    updated[slot] = _asset(original[slot])
                    self.record("StopWatch " + slot, current.get(slot), updated[slot])
            for key in ("idle_source", "framing"):
                if key in original:
                    updated[key] = view[key]
                    self.record("StopWatch " + ("待機画像の指定" if key == "idle_source" else "構図"),
                                current.get(key), updated[key])
            if current != updated:
                self.changes[path] = {watch.KEY: updated}
        if original.get("grip"):
            grip = updated["grip"]
            self.eyes("stopwatch", "grip", (grip["data"], grip["sha256"]), grip["sha256"])
        if original.get("idle_source") == "custom":
            idle = updated["idle"]
            self.eyes("stopwatch", "idle", (idle["data"], idle["sha256"]), idle["sha256"])
        elif updated.get("idle_source", "avatar") == "avatar":
            def idle_image(root, state):
                image = _read_slot(root, state, "idle")
                return image if image[1] else _read_slot(root, state, "profile")
            self.eyes("stopwatch", "idle", idle_image(self.src, source), idle_image(self.dst, dest)[1])

    def prepare(self):
        src_names, dst_names = face.expression_names(self.src), face.expression_names(self.dst)
        config = face._legacy_config(self.dst)
        self.checks.extend([src_names, face._revision(config)])
        if "names" in self.sections:
            extra = [n for n in src_names if n not in dst_names]
            if extra:
                dst_names.extend(extra)
                self.changes[_names_path(self.dst)] = _update_names(config, dst_names)
                self.summary["add"].extend("表情名 " + name for name in extra)
        if self.sections != {"names"}:
            source, dest = face._state(self.src), face._state(self.dst)
            self.checks.extend([face._revision(source), face._revision(dest)])
            updated = self.desktop(src_names, dst_names, source, dest)
            if "stopwatch" in self.sections:
                self.stopwatch(source, updated)
        # 確認時の両ルーム・選択・差分・上書き前の内容に結びつける。画像本体は返さない。
        changes = {path.name: face._revision(data) for path, data in self.changes.items()}
        return face._revision([self.checks, self.summary, changes])

    def apply(self):
        apply_changes(self.changes)


def apply_changes(changes):
    from api import avatar_depth

    # 置換後の同期に失敗する場合も含め、書き始めたファイルを逆順で戻す。
    backups = {}
    try:
        for path, data in changes.items():
            backups[path] = path.read_bytes() if path.exists() else None
            if path.suffix == ".png":
                avatar_depth._write_png(path, data)
            else:
                _atomic_json_write(str(path), data, durable=True)
    except Exception:
        failed = []
        for path, raw in reversed(backups.items()):
            try:
                if raw is None:
                    path.unlink(missing_ok=True)
                elif path.suffix == ".png":
                    avatar_depth._write_png(path, raw)
                else:
                    _atomic_text_write(str(path), raw.decode("utf-8"), durable=True, newline="")
            except OSError:
                failed.append(path.name)
        if failed:
            raise RecordNotesError("avatar_restore_failed", "復旧に失敗しました。コピー先の設定を確認してください。")
        raise


def transfer(room, request):
    plan = CopyPlan(request.source_room, room, request.sections)
    if plan.src.samefile(plan.dst):
        raise RecordNotesError("avatar_same_room", "別のルームを選択してください。", 422)
    with ExitStack() as locks:
        # 瞬き保存と同じく端末→本体の順。逆方向のコピーも同じルーム順で取得する。
        for root in sorted((plan.src, plan.dst)):
            names = _names_path(root)
            if request.confirmation:
                for path in (watch._path(root.name), face._path(root), names):
                    locks.enter_context(get_file_lock(str(path)))
        revision = plan.prepare()
        if request.confirmation:
            if request.confirmation != revision:
                raise RecordNotesError("avatar_copy_changed", "確認後に設定が変わりました。もう一度確認してください。", 409)
            plan.apply()
        return {"room_id": room, "source_room": request.source_room, "confirmation": revision,
                "applied": bool(request.confirmation), "changes": plan.summary}
