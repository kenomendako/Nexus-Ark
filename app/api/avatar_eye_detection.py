"""透過立ち絵の左右の目をローカルで推定する。曖昧な場合は手動指定へ戻す。"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class _Feature:
    x: float
    y: float
    width: int
    height: int
    shade: float


def _features(gray, visible, *, lids=False, separate=False):
    # 起動時の負荷を増やさないよう、作成時だけ読み込む。
    from scipy import ndimage

    height, width = gray.shape
    thresholds = (45, 55, 65, 85, 105, 125, 145) if lids else (65, 105, 145, 185)
    for threshold in thresholds:
        dark = visible & (gray < threshold)
        if separate:
            # 髪の輪郭や眉につながる細い線を切り離し、太いまぶたと虹彩を残す。
            dark = ndimage.binary_opening(dark, structure=np.ones((3, 3), dtype=bool))
        labels, _ = ndimage.label(dark)
        candidates = []
        for label, (rows, cols) in enumerate(ndimage.find_objects(labels), 1):
            w, h = cols.stop - cols.start, rows.stop - rows.start
            if not (3 <= w <= width * .28 and 3 <= h <= height * .2 and .55 <= w / h <= 3.2):
                continue
            # 衣装・椅子の細部で候補数上限を使い切らないよう先に形と位置を絞る。
            if lids and (rows.start > height * .56 or w < width * .022 or w / h < 1.25):
                continue
            component = labels[rows, cols] == label
            density = component.mean()
            if lids:
                if not .22 <= density <= .80:
                    continue
            elif density < .32:
                continue
            candidates.append(_Feature(
                (cols.start + cols.stop) / 2, (rows.start + rows.stop) / 2, w, h,
                float(gray[rows, cols][component].mean()),
            ))
        # 風景や細かな模様のように候補が多すぎる階調は使わない。
        if len(candidates) <= 70:
            yield from combinations(sorted(candidates, key=lambda point: point.x), 2)


def _score(left, right, gray, visible, *, lids=False):
    height, width = gray.shape
    distance = right.x - left.x
    x, y = (left.x + right.x) / 2, (left.y + right.y) / 2
    # 頭頂からの距離、左右の傾き、瞳の大きさと間隔を相互に検査。
    min_spacing = width * (.045 if lids else .075)
    if not (max(12, min_spacing) <= distance <= width * .49
            and .5 * distance <= y <= 3 * distance and y <= .56 * height
            and abs(x - width / 2) <= .29 * width and abs(left.y - right.y) <= .17 * distance):
        return 0
    min_w, max_w, min_h, max_h = (.45, .86, .16, .52) if lids else (.075, .66, .065, .49)
    if any(not (min_w <= eye.width / distance <= max_w and min_h <= eye.height / distance <= max_h)
           for eye in (left, right)):
        return 0
    similarity = min(left.width / right.width, right.width / left.width,
                     left.height / right.height, right.height / left.height)
    if similarity < .64 or abs(left.shade - right.shade) > 40:
        return 0

    def sample(cx, cy, rx, ry):
        bounds = (slice(round(cy - ry * distance), round(cy + ry * distance)),
                  slice(round(cx - rx * distance), round(cx + rx * distance)))
        if any(s.start < 0 or s.stop > size for s, size in zip(bounds, gray.shape)):
            return None
        if visible[bounds].mean() < .96:
            return None
        return gray[bounds]

    # 両目の間や頬に透明な穴がある候補、暗い髪や衣服の模様を除く。
    bridge = sample(x, y, .13, .14)
    if bridge is None:
        return 0
    # 一様な背景上に二つの点があるだけでは目と判断しない。
    # 目の行を除いた頭部付近に、輪郭・髪・眉・口などの手がかりを求める。
    rows = np.arange(max(0, round(y - distance)), min(height, round(y + distance)))
    rows = rows[abs(rows - y) > .32 * distance]
    cols = slice(max(0, round(x - 1.4 * distance)), min(width, round(x + 1.4 * distance)))
    context = gray[rows, cols]
    if visible[rows, cols].all() and np.ptp(context) < 25:
        return 0
    contrasts = []
    for eye in (left, right):
        surround = sample(eye.x, eye.y, .38, .27)
        cheek = sample(eye.x, eye.y + .39 * distance, .22, .1)
        if surround is None or cheek is None:
            return 0
        contrast = min(float(bridge.mean()), float(cheek.mean()), np.percentile(surround, 85)) - eye.shade
        if contrast < 48:
            return 0
        contrasts.append(contrast)
    return (min(contrasts) * similarity ** .5 * (1 - abs(left.y - right.y) / distance)
            * min(1, min(left.height, right.height) / (.15 * distance)))


def detect_eyes(image: Image.Image) -> list[dict[str, float]] | None:
    """元キャンバス基準の矩形を画面左、右の順に返す。検出結果は保存しない。"""
    # 大きなキャンバスでの演算量を制限し、透明な余白を位置推定に含めない。
    thumb = image.copy()
    thumb.thumbnail((640, 640), Image.Resampling.LANCZOS)
    alpha = thumb.getchannel("A").point(lambda value: 255 if value >= 128 else 0)
    bounds = alpha.getbbox()
    if not bounds:
        return None
    gray = np.asarray(thumb.crop(bounds).convert("L"))
    visible = np.asarray(alpha.crop(bounds)) > 0
    pairs = []
    # 従来の瞳候補が競合する場合は、別の推定で上書きせず手動調整に戻す。
    # 細い線を切ると小さな目も欠けるので、元の暗部を先に試す。
    for lids, separate in ((False, False), (True, False), (True, True)):
        for left, right in _features(gray, visible, lids=lids, separate=separate):
            score = _score(left, right, gray, visible, lids=lids)
            if score >= (60 if lids else 42):
                pairs.append((score, left, right))
        if pairs:
            break
    if not pairs:
        return None
    pairs.sort(key=lambda pair: pair[0], reverse=True)
    best, left, right = pairs[0]
    distance = right.x - left.x
    # 同じ瞳を異なる階調で拾うことはある。別の組が拮抗する場合は送信しない。
    for score, a, b in pairs[1:]:
        if score < best * .8:
            break
        if max(abs(a.x-left.x), abs(a.y-left.y), abs(b.x-right.x), abs(b.y-right.y)) > .14 * distance:
            return None
    # 眉の影まで一体になった縦長の候補では、目は暗部の下寄りにある。
    y_offset, span_y = 0, .56
    if lids:
        has_shadow = (left.height + right.height) / 2 > .32 * distance
        y_offset, span_y = (.10, .34) if has_shadow else (.05, .44)
    w = min(.30, .78 * distance / thumb.width)
    h = min(.24, span_y * distance / thumb.height)
    regions = []
    for eye in (left, right):
        x = (bounds[0] + eye.x) / thumb.width - w / 2
        y = (bounds[1] + eye.y + y_offset * distance) / thumb.height - h / 2
        if x < 0 or y < 0 or x + w > 1 or y + h > 1:
            return None
        regions.append(dict(x=x, y=y, width=w, height=h))
    return regions
