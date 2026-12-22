"""自動想起専用。原ログの解析結果だけを短時間保持し、採用は呼び出し元で行う。"""
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import os
from pathlib import Path
import random
import re
import threading
from time import monotonic, time_ns

import chat_latency
from api.chat_execution_log import text_has_history_mutations
from api.chat_history_search import conversation_search_paths, read_conversation_search_log


_HEADER = re.compile(r"## (?:USER|AGENT):.*")
_DATES = (re.compile(r"(\d{4}-\d{2}-\d{2}) \(...\) \d{2}:\d{2}:\d{2}"),
          re.compile(r"###\s*(\d{4}-\d{2}-\d{2})"))
_TTL = 30.0
_MAX_ENTRIES = 128
_MAX_SOURCE_BYTES = 8 * 1024 * 1024
_lock = threading.Lock()
_cache = OrderedDict()


class _Changed(Exception):
    """読み取り中に正本の世代が変わった。"""


@dataclass(frozen=True)
class _Version:
    path: Path
    day: date
    device: int
    inode: int
    size: int
    modified: int
    changed: int
    digest: bytes | None


def _version(root, path, started_ns, checkpoint):
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("検索対象がルーム外です")
    st = resolved.stat()
    # 同一時刻刻みでの上書きとmtime復元に備える。Windowsのctimeは作成時刻。
    # POSIXの変更時刻が十分古い月は本文の読み直しを避ける。
    digest = None
    if os.name == "nt" or started_ns - st.st_ctime_ns < 2_000_000_000:
        hasher = sha256()
        with resolved.open("rb") as stream:
            while chunk := stream.read(256 * 1024):
                checkpoint()
                hasher.update(chunk)
        digest = hasher.digest()
    return _Version(resolved, date.today(), st.st_dev, st.st_ino,
                    st.st_size, st.st_mtime_ns, st.st_ctime_ns, digest)


def _load(scan, path, version, kind, read, checkpoint):
    # 解析中も他のルームや同時検索を待たせない。失敗や更新途中の結果は保存しない。
    key = scan.root, path, kind
    if scan.use_cache:
        with _lock:
            now = monotonic()
            for old in [k for k, (_, expiry, _, _) in _cache.items() if expiry <= now]:
                del _cache[old]
            item = _cache.get(key)
            if item and item[0] == version:
                _cache.move_to_end(key)
                if kind == "blocks":
                    with chat_latency.span("log_cache_hit"):
                        return item[2]
                return item[2]
    value = read()
    if _version(scan.root, path, scan.started_ns, checkpoint) != version:
        raise _Changed
    size = version.size if kind == "blocks" else 0
    if scan.use_cache and size <= _MAX_SOURCE_BYTES:
        with _lock:
            _cache[key] = version, monotonic() + _TTL, value, size
            _cache.move_to_end(key)
            total = sum(entry[3] for entry in _cache.values())
            while len(_cache) > _MAX_ENTRIES or total > _MAX_SOURCE_BYTES:
                total -= _cache.popitem(last=False)[1][3]
    return value


def _parse(root, path, checkpoint):
    with chat_latency.span("log_parse"):
        lines = read_conversation_search_log(root, path).splitlines(keepends=True)
        starts = []
        for i, line in enumerate(lines):
            if i % 256 == 0:
                checkpoint()
            if _HEADER.fullmatch(line.strip()):
                starts.append(i)
        if not starts:
            return 0, ()
        # ヘッダー前の前置きも元の範囲に合わせる。直近件数には含めない。
        count = len(starts)
        if starts[0]:
            starts.insert(0, 0)
        starts.append(len(lines))
        blocks = []
        for i, (start, end) in enumerate(zip(starts, starts[1:])):
            if i % 128 == 0:
                checkpoint()
            content = "".join(lines[start:end]).strip()
            block_date = None
            for pattern in _DATES:
                for match in pattern.finditer(content):
                    block_date = match.group(1)
                if block_date:
                    break
            blocks.append((content, block_date))
        return count, tuple(blocks)


class _Scan:
    def __init__(self, root, use_cache):
        self.started_ns = time_ns()
        self.root = root
        self.use_cache = use_cache
        self.checked = {}

    def snapshot(self, checkpoint):
        # 改訂前の複製を混ぜない。正本のパス選定を毎回通し、変更月だけを再判定する。
        versions = {}

        def check_file(path):
            checkpoint()
            version = _version(self.root, path, self.started_ns, checkpoint)
            versions[path] = version
            if (path, version) not in self.checked:
                self.checked[path, version] = _load(
                    self, path, version, "mutation",
                    lambda: text_has_history_mutations(path.read_text(encoding="utf-8")),
                    checkpoint,
                )
            return self.checked[path, version]

        current, copies = conversation_search_paths(self.root, check_file=check_file)
        files = []
        for path in current + copies:
            checkpoint()
            try:
                version = versions.get(path) or _version(self.root, path, self.started_ns, checkpoint)
            except ValueError:
                # ルーム外を指すアーカイブは従来どおり参照しない。
                continue
            files.append((path, version, path in current, bool(current and path == current[-1])))
        return tuple(files)


class _Candidates(list):
    def __init__(self, blocks, scan, snapshot):
        super().__init__(blocks)
        self.scan = scan
        self.snapshot = snapshot


def find_blocks(base_path: Path, keywords: list[str], exclude_recent_count: int,
                exclude_since_date: str = "", *, checkpoint, use_cache: bool = True, across_months: bool = False) -> list[dict]:
    """副作用のある抽選は行わず、世代を確認した日付降順の候補を返す。"""
    if not keywords:
        return []
    terms = [word.lower() for word in keywords]
    scan = _Scan(base_path.absolute(), use_cache)
    for _ in range(2):
        checkpoint()
        try:
            snapshot = scan.snapshot(checkpoint)
            found = []
            remaining = exclude_recent_count
            for path, version, current, newest in (reversed(snapshot) if across_months else snapshot):
                checkpoint()
                if not version.size:
                    continue
                try:
                    count, blocks = _load(
                        scan, path, version, "blocks",
                        lambda: _parse(scan.root, path, checkpoint), checkpoint,
                    )
                except (OSError, ValueError):
                    continue
                if across_months and current and remaining > 0:
                    skip = min(count, remaining)
                    remaining -= skip
                    if skip:
                        blocks = blocks[:-skip]
                elif newest and not across_months and exclude_recent_count > 0:
                    if count <= exclude_recent_count:
                        continue
                    blocks = blocks[:-exclude_recent_count]
                for i, (content, stamp) in enumerate(blocks):
                    if i % 128 == 0:
                        checkpoint()
                    if len(content) < 30 or (current and exclude_since_date and stamp and stamp >= exclude_since_date):
                        continue
                    folded = content.lower()
                    if any(term in folded for term in terms):
                        hit = {"content": content, "date": stamp, "source": path.name}
                        if across_months:
                            hit["position"] = i
                        found.append(hit)
            if scan.snapshot(checkpoint) != snapshot:
                continue
            found.sort(key=lambda block: block["date"] or "0000-00-00", reverse=True)
            unique = {}
            for block in found:
                unique.setdefault(block["content"][:200], block)
            checkpoint()
            return _Candidates(unique.values(), scan, snapshot)
        except (_Changed, OSError, ValueError):
            continue
    return []


def select_blocks(unique_blocks, *, checkpoint=lambda: None):
    """採用直前にも世代を検査。破棄する候補について乱数状態を変更しない。"""
    if isinstance(unique_blocks, _Candidates):
        try:
            if unique_blocks.scan.snapshot(checkpoint) != unique_blocks.snapshot:
                return []
        except (_Changed, OSError, ValueError):
            return []
    checkpoint()
    if len(unique_blocks) <= 5:
        return list(unique_blocks)
    return unique_blocks[:2] + unique_blocks[-2:] + [random.choice(unique_blocks[2:-2])]
