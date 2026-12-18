"""独自UIで読む公開用ユーザーガイド。"""
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

GUIDE_ROOT = Path(__file__).resolve().parents[1] / "docs" / "user_guide"
_TOC_ENTRY = re.compile(r"^\d+\. \[([^\]\n]+)\]\(([0-9][0-9][a-z]?_[a-z0-9_]+\.md)\)$", re.MULTILINE)
_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")


def _read(root: Path, name: str) -> str:
    path = root / name
    if path.is_symlink():
        raise OSError("Guide symlinks are unavailable")
    return path.read_text(encoding="utf-8")


def load_public_guide(root: Path = GUIDE_ROOT) -> dict:
    index = _TOC_ENTRY.findall(_read(root, "README.md"))
    chapters = dict((name, title) for title, name in index)
    if not chapters or len(index) != len(chapters):
        raise ValueError("Invalid guide table of contents")

    result = []
    for name, title in chapters.items():
        tokens = _MARKDOWN.parse(_read(root, name))
        for block in tokens:
            for token in block.children or []:
                if token.type != "link_open":
                    continue
                href = token.attrGet("href") or ""
                url = urlsplit(href)
                chapter = unquote(url.path).removeprefix("./") or name
                token.attrs.pop("href", None)
                if url.scheme in {"http", "https"} and url.netloc:
                    token.attrSet("href", href)
                    token.attrSet("target", "_blank")
                    token.attrSet("rel", "noopener noreferrer")
                elif not url.scheme and not url.netloc and not url.query and chapter in chapters:
                    token.attrSet("href", f"#{chapter.removesuffix('.md')}")
                    token.attrSet("data-guide-file", chapter)
                    token.attrSet("data-guide-heading", unquote(url.fragment))
        result.append({"file": name, "title": title, "html": _MARKDOWN.renderer.render(tokens, _MARKDOWN.options, {})})
    return {"chapters": result}
