"""日記の区切り・版照合・アーカイブ処理を共有する。"""
from datetime import date, datetime
from pathlib import Path
import re

from file_lock_utils import _atomic_text_write, get_file_lock
from note_storage import content_hash

DAY = re.compile(r"^[ \t]*(?:#{1,6}[ \t]+|\*+[ \t]*)?\**[ \t]*(\d{4}-\d{2}-\d{2})(?:[（(][^\n）)]*[）)])?[:：* \t]*$", re.MULTILINE)
SECTION = re.compile(r"^#{1,2}[ \t]+", re.MULTILINE)
SUMMARY = "## アーカイブ要約 (Archive Summary)"


class DiaryConflict(ValueError):
    pass


def day_spans(content):
    matches = list(DAY.finditer(content))
    for index, match in enumerate(matches):
        try:
            date.fromisoformat(match[1])
        except ValueError:
            continue
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        section = SECTION.search(content, match.end(), stop)
        yield match[1], match.start(), match.end(), section.start() if section else stop


def validate_text(content):
    if not isinstance(content, str) or content.strip() == "None" or "\x00" in content or len(content) > 1_000_000:
        raise ValueError("日記本文は有効な100万文字以内のテキストを指定してください。")
    return content.replace("\r\n", "\n").replace("\r", "\n")


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def assert_version(content, base_hash):
    if base_hash is not None and content_hash(content) != base_hash:
        raise DiaryConflict("日記が更新されました。編集内容を控えて再読み込みしてください。")


def save(path, content, *, base_hash=None, entry_id=None, backup=None):
    content = validate_text(content)
    with get_file_lock(path.as_posix()):
        previous = read(path)
        assert_version(previous, base_hash)
        if entry_id is not None:
            entries = list(day_spans(previous))
            if not 0 <= entry_id < len(entries):
                raise ValueError("指定された日記エントリがありません。")
            _, _, start, stop = entries[entry_id]
            if DAY.search(content):
                raise ValueError("日付見出しを編集するには RAW 編集を使ってください。")
            content = previous[:start] + "\n" + content.strip() + "\n\n" + previous[stop:]
        if content != previous:
            if previous and backup:
                backup()
            _atomic_text_write(str(path), content, durable=True)
        return content


def archive(path, cutoff, api_key, *, base_hash=None, backup=None):
    """古い日記を要約し、原文をアーカイブに保全する。"""
    from llm_factory import LLMFactory
    from utils import extract_text_from_llm_content

    date.fromisoformat(cutoff)
    with get_file_lock(path.as_posix()):
        previous = read(path)
        assert_version(previous, base_hash)
    targets = [(start, stop) for day, start, _, stop in day_spans(previous) if day <= cutoff]
    if not targets:
        raise ValueError("指定日以前にアーカイブできる日記がありません。")
    text = "\n\n".join(previous[start:stop].strip() for start, stop in targets)
    model = LLMFactory.create_chat_model(api_key=api_key, generation_config={}, internal_role="summarization")
    prompt = "以下の過去の日記を、索引向けに3〜5行程度の箇条書きで要約してください。\n\n" + text
    summary = extract_text_from_llm_content(model.invoke(prompt).content).strip()
    if not summary:
        raise ValueError("要約が空のため、日記を保持しました。")
    fragments = []
    cursor = 0
    for start, stop in targets:
        fragments.append(previous[cursor:start])
        cursor = stop
    fragments.append(previous[cursor:])
    remaining = "".join(fragments)
    line = f"- {datetime.now():%Y-%m-%d} アーカイブ ({cutoff}まで): {summary}"
    if SUMMARY in remaining:
        remaining = remaining.replace(SUMMARY, SUMMARY + "\n" + line, 1)
    else:
        remaining = remaining.rstrip() + "\n\n" + SUMMARY + "\n" + line + "\n"
    with get_file_lock(path.as_posix()):
        assert_version(read(path), content_hash(previous))
        if backup:
            backup()
        numbers = []
        for candidate in path.parent.glob("memory_archived_*.txt"):
            match = re.fullmatch(r"memory_archived_(\d+)\.txt", candidate.name)
            if match:
                numbers.append(int(match[1]))
        target = path.parent / f"memory_archived_{max(numbers, default=0) + 1:03d}.txt"
        _atomic_text_write(str(target), text, durable=True)
        _atomic_text_write(str(path), remaining, durable=True)
    return len(targets), target.name
