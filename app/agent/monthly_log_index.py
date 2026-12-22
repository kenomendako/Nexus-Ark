"""月別ログだけを正本にする、ローカル専用の派生索引。"""
from concurrent.futures import CancelledError, ThreadPoolExecutor, wait
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
from zipfile import BadZipFile
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore, Event
from time import monotonic
from typing import Protocol

import chat_latency
from api.chat_history_search import conversation_search_paths, read_conversation_search_log
from agent.log_blocks import _DATES

_SCHEMA = 2
_MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])\.txt")
_HEADER = re.compile(r"^## (USER|AGENT|SYSTEM):[^\n]*", re.M)
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monthly-log")
_slot = BoundedSemaphore(1)
_logger = logging.getLogger(__name__)


class Encoder(Protocol):
    model_key: str

    def embed_documents(self, texts: list[str]): ...
    def embed_query(self, text: str): ...


class LocalE5:
    model_key = "intfloat/multilingual-e5-small"

    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(self.model_key, device="cpu", local_files_only=True)

    def embed_documents(self, texts):
        return self.model.encode(["passage: " + s for s in texts], show_progress_bar=False)

    def embed_query(self, text):
        return self.model.encode("query: " + text, show_progress_bar=False)


@lru_cache(maxsize=1)
def encoder():
    return LocalE5()


@dataclass(frozen=True)
class Turn:
    source: str
    turn_index: int
    start: int
    messages: tuple

    @property
    def date(self):
        return next((m["date"] for m in self.messages if m["date"]), None)

    @property
    def speakers(self):
        return [m["speaker"] for m in self.messages]

    @property
    def text(self):
        return "\n".join(m["content"].partition("\n")[2].strip() for m in self.messages)


def parse_turns(text, source):
    headers = list(_HEADER.finditer(text))
    turns = []
    position = 0
    for i, header in enumerate(headers):
        role = header[1]
        if role == "SYSTEM":
            continue
        end = headers[i+1].start() if i+1 < len(headers) else len(text)
        content = text[header.start():end].strip()
        dates = [d for pattern in _DATES for d in pattern.findall(content)]
        msg = dict(source=source, date=dates[-1] if dates else None,
                   speaker=header[0][3:].strip(), content=content, position=position)
        if role == "AGENT" and i and headers[i-1][1] == "USER":
            previous = turns.pop()
            turn = Turn(source, previous.turn_index, previous.start, previous.messages + (msg,))
        else:
            turn = Turn(source, len(turns), position, (msg,))
        turns.append(turn)
        position += 1
    return turns


def _stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _paths(root):
    # 常にコピーを除外する。採用時の全ファイル再読を避ける。
    current, _ = conversation_search_paths(root, check_file=lambda _: True)
    return [(p, _stamp(p)) for p in current if _MONTH.fullmatch(p.name)
            and p.resolve().is_relative_to(root.resolve())]


def _cache_file(root, model_key, path):
    key = sha256(model_key.encode()).hexdigest()
    folder = root / "cache" / "monthly_log_index" / key / path.stem
    if folder.resolve() != root.resolve() / folder.relative_to(root):
        raise ValueError("月別索引の保存先が不正です")
    return folder / "flat.npz"


def _matrix(rows):
    import numpy as np
    data = np.asarray(rows, dtype="float32", order="C")
    if data.ndim != 2 or not np.isfinite(data).all():
        raise ValueError("埋め込みが不正です")
    norms = np.linalg.norm(data, axis=1, keepdims=True)
    if (norms == 0).any():
        raise ValueError("空の埋め込みです")
    return data / norms


def _load(file, meta, width):
    """完全一致、または追記前の不変な先頭部分だけを再利用する。"""
    import numpy as np
    try:
        # FAISSのstandalone codecだけを復元し、任意のpickleや索引型を読み込まない。
        if file.is_symlink():
            return None
        with np.load(file, allow_pickle=False) as data:
            old = json.loads(str(data["metadata"]))
            if not isinstance(old, dict) or any(old.get(k) != meta[k] for k in ("schema", "model", "source")):
                return None
            rows = old.get("turns")
            if not isinstance(rows, list):
                return None
            if old != meta and not (0 < len(rows) < len(meta["turns"]) and rows == meta["turns"][:len(rows)]):
                return None
            codes = data["codes"]
            if (codes.dtype == np.uint8 and codes.shape == (len(rows), width)
                    and np.isfinite(codes.view(np.float32)).all()):
                return codes
    except (OSError, ValueError, KeyError, EOFError, BadZipFile):
        pass
    return None


def _save(file, meta, codes, check):
    import numpy as np
    file.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=file.parent, delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            np.savez(stream, metadata=json.dumps(meta, ensure_ascii=False), codes=codes)
        check()
        os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


@dataclass
class Matches:
    root: Path
    versions: list
    turns: list

    def valid(self):
        try:
            return self.versions == _paths(self.root)
        except (OSError, ValueError):
            return False


def search(root, query, model: Encoder, exclude_count=0, exclude_since_date="", *,
           threshold=0.88, max_build=2, check=lambda: None):
    import faiss
    import numpy as np
    versions = _paths(root)
    if not versions:
        return Matches(root, [], [])
    check()
    vector = _matrix([model.embed_query(query)])
    remaining = exclude_count
    ranked = []
    for path, stamp in reversed(versions):
        check()
        text = read_conversation_search_log(root, path)
        digest = sha256(path.read_bytes()).hexdigest()
        if _stamp(path) != stamp:
            return Matches(root, [], [])
        turns = parse_turns(text, path.name)
        count = sum(len(t.messages) for t in turns)
        limit = count - remaining
        remaining = max(0, remaining-count)
        file = _cache_file(root, model.model_key, path)
        meta = dict(schema=_SCHEMA, model=model.model_key, source=path.name,
                    size=stamp[2], mtime_ns=stamp[3], sha256=digest,
                    turns=[dict(date=t.date, speakers=t.speakers, turn_index=t.turn_index,
                                digest=sha256(t.text.encode()).hexdigest()) for t in turns])
        index = faiss.IndexFlatIP(vector.shape[1])
        codes = _load(file, meta, index.sa_code_size())
        if not turns:
            if codes is None and file.is_file():
                _save(file, meta, np.empty((0, index.sa_code_size()), dtype=np.uint8), check)
            continue
        offset = len(codes) if codes is not None else 0
        if offset < len(turns):
            if not max_build:
                continue
            max_build -= 1
            batches = []
            for start in range(offset, len(turns), 32):
                check()
                batch = turns[start:start+32]
                vectors = _matrix(model.embed_documents([t.text for t in batch]))
                if vectors.shape != (len(batch), index.d):
                    raise ValueError("埋め込みの次元または件数が違います")
                batches.append(index.sa_encode(vectors))
            if stamp != _stamp(path):
                return Matches(root, [], [])
            codes = np.concatenate(([codes] if offset else []) + batches)
            _save(file, meta, codes, check)
        check()
        index.add_sa_codes(codes)
        scores, ids = index.search(vector, len(turns))
        for score, idx in zip(scores[0], ids[0]):
            if score < threshold:
                break
            turn = turns[idx]
            if turn.start + len(turn.messages) > limit:
                continue
            if exclude_since_date and any((m["date"] or path.stem+"-31") >= exclude_since_date
                                          for m in turn.messages):
                continue
            ranked.append((float(score), turn))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return Matches(root, versions, [t for _, t in ranked[:10]])


def bounded_search(root, query, count, since, checkpoint, *, timeout=0.4):
    """待ち行列なし。時間切れでも開始した月の構築は進め、中断時は次のバッチで止める。"""
    checkpoint()
    if not query or not _slot.acquire(blocking=False):
        return None
    cancelled = Event()

    def check():
        if cancelled.is_set():
            raise CancelledError()

    def run():
        try:
            return search(root, query, encoder(), count, since, check=check)
        except CancelledError:
            raise
        except Exception as exc:
            _logger.warning("月別ログの意味検索を省略 (%s)", type(exc).__name__)
            return None

    try:
        future = _pool.submit(run)
    except RuntimeError:
        _slot.release()
        return None
    future.add_done_callback(lambda _: _slot.release())
    deadline = monotonic() + timeout
    try:
        with chat_latency.span("monthly_log"):
            while not future.done():
                checkpoint()
                left = deadline - monotonic()
                if left <= 0:
                    return None
                wait([future], timeout=min(0.025, left))
            checkpoint()
            return future.result()
    except BaseException:
        cancelled.set()
        raise


def combine(keywords, matches):
    """両経路の上位を交互に採用。同じ発言があれば往復の文脈を維持する。"""
    turns = matches.turns if matches and matches.valid() else []
    paired = {(m["source"], m["content"]): t for t in turns for m in t.messages}
    selected = {}
    semantic = False
    for i in range(max(len(keywords), len(turns))):
        groups = []
        if i < len(keywords):
            block = keywords[i]
            pair = paired.get((block["source"], block["content"]))
            groups.append((pair.messages if pair else (block,), bool(pair)))
        if i < len(turns):
            groups.append((turns[i].messages, True))
        for messages, from_index in groups:
            key = tuple((m["source"], m["content"]) for m in messages)
            if key not in selected and len(selected) < 5:
                selected[key] = messages
                semantic |= from_index

    if not selected:
        return None
    lines = ["【過去の会話ログからの検索結果】\n同一話題では最新の日付と訂正内容を優先して確認すること。"
             "発言者と話題の人物、誰が誰にしたかを区別し、根拠がなければ断定しないこと。"]
    messages = [m for group in selected.values() for m in group]
    for msg in sorted(messages, key=lambda m: (m.get("date") or m["source"][:7], m.get("position", 0))):
        header, _, body = msg["content"].partition("\n")
        speaker = msg.get("speaker") or header.removeprefix("## ").strip()
        stamp = msg.get("date") or "日付不明"
        lines.append(f"[{stamp} / {speaker}] {msg['source']}\n" + body[:500]
                     + ("\n…【続きあり】" if len(body) > 500 else ""))
    return "conversation", "\n\n".join(lines), "rag" if semantic else "keyword", len(selected)
