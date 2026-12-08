"""HTML / text -> heading-aware chunks.

A chunk is a run of blocks under one heading path, capped at ~MAX_WORDS words. Every chunk keeps
its URL and heading path so answers can be cited precisely.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup, NavigableString, Tag

MAX_WORDS = 170
DROP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "form", "svg", "template", "iframe", "button", "aside"}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}
LEAF_BLOCKS = {"p", "li", "dt", "dd", "pre", "figcaption", "caption"}
_WS = re.compile(r"[ \t\r\f\v]+")


@dataclass
class Chunk:
    url: str
    title: str
    heading_path: str
    text: str
    ord: int = 0

    @property
    def embed_text(self) -> str:
        ctx = " > ".join(p for p in (self.title, self.heading_path) if p)
        return f"{ctx}\n{self.text}" if ctx else self.text


def clean(s: str) -> str:
    return _WS.sub(" ", s.replace("\xa0", " ")).strip()


def _words(s: str) -> int:
    return len(s.split())


def _has_block_child(tag: Tag) -> bool:
    return any(isinstance(c, Tag) and c.name in {"ul", "ol", "table", "div", "p", "dl"} for c in tag.children)


def _walk(node: Tag, path: list[tuple[int, str]], blocks: list[tuple[tuple[str, ...], str]]) -> None:
    for child in node.children:
        if isinstance(child, NavigableString) or not isinstance(child, Tag):
            continue
        name = child.name
        if name in DROP_TAGS or child.get("data-concierge") == "ignore" or child.get("hidden") is not None:
            continue
        if name in HEADINGS or name == "summary":
            level = HEADINGS.get(name, 3)
            text = clean(child.get_text(" "))
            if not text:
                continue
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, text))
            continue
        if name == "details":
            # <details><summary>Q</summary> A </details>: summary opens a scope that closes with the element
            saved = list(path)
            _walk(child, path, blocks)
            path[:] = saved
            continue
        if name == "tr":
            if child.find("td") is None:  # header row ("Service | Fee"): adds noise, not facts
                continue
            cells = [clean(c.get_text(" ")) for c in child.find_all(["th", "td"])]
            cells = [c for c in cells if c]
            if cells:
                blocks.append((tuple(t for _, t in path), " | ".join(cells)))
            continue
        if name in LEAF_BLOCKS and not (name == "li" and _has_block_child(child)):
            text = clean(child.get_text(" "))
            if text:
                blocks.append((tuple(t for _, t in path), text))
            continue
        if name == "li":
            # li with nested list: own text first, then recurse
            own = clean(" ".join(str(s) for s in child.find_all(string=True, recursive=False)))
            if own:
                blocks.append((tuple(t for _, t in path), own))
        _walk(child, path, blocks)


def html_to_blocks(html: str) -> tuple[str, list[tuple[tuple[str, ...], str]], dict]:
    soup = BeautifulSoup(html, "html.parser")
    title = clean(soup.title.get_text()) if soup.title else ""
    robots = soup.find("meta", attrs={"name": re.compile("^robots$", re.I)})
    meta = {"noindex": bool(robots and "noindex" in (robots.get("content") or "").lower())}
    body = soup.body or soup
    main = body.find("main") or body
    h1 = main.find("h1")
    blocks: list[tuple[tuple[str, ...], str]] = []
    path: list[tuple[int, str]] = []
    _walk(main, path, blocks)
    if not title and h1:
        title = clean(h1.get_text())
    return title, blocks, meta


def blocks_to_chunks(url: str, title: str, blocks: list[tuple[tuple[str, ...], str]]) -> list[Chunk]:
    """Group consecutive blocks under the same heading path; split when over MAX_WORDS."""
    groups: list[tuple[tuple[str, ...], list[str]]] = []
    for hp, text in blocks:
        if groups and groups[-1][0] == hp:
            groups[-1][1].append(text)
        else:
            groups.append((hp, [text]))
    chunks: list[Chunk] = []
    for hp, texts in groups:
        # drop the page-level h1 when it just repeats the title
        shown = hp[1:] if hp and hp[0] == title and len(hp) > 1 else hp
        cur: list[str] = []
        n = 0
        for t in texts:
            w = _words(t)
            if cur and n + w > MAX_WORDS:
                chunks.append(Chunk(url, title, " > ".join(shown), "\n".join(cur)))
                cur, n = [], 0
            cur.append(t)
            n += w
        if cur:
            chunks.append(Chunk(url, title, " > ".join(shown), "\n".join(cur)))
    merged = chunks
    merged = [c for c in merged if _words(c.text) >= 3]
    for i, c in enumerate(merged):
        c.ord = i
    return merged


def chunk_html(url: str, html: str) -> tuple[str, list[Chunk], dict]:
    title, blocks, meta = html_to_blocks(html)
    return title, blocks_to_chunks(url, title, blocks), meta


def chunk_text(url: str, title: str, text: str) -> list[Chunk]:
    """Plain text / markdown: headings (# ...) form the path, blank lines separate blocks."""
    blocks: list[tuple[tuple[str, ...], str]] = []
    path: list[tuple[int, str]] = []
    for para in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        para = para.strip()
        if not para:
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", para.split("\n", 1)[0])
        if m:
            level = len(m.group(1))
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, m.group(2).strip()))
            para = para.split("\n", 1)[1].strip() if "\n" in para else ""
            if not para:
                continue
        blocks.append((tuple(t for _, t in path), clean(para.replace("\n", " ")) if not para.lstrip().startswith(("-", "*", "|")) else para))
    return blocks_to_chunks(url, title, blocks)
