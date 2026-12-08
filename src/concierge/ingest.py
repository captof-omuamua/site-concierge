"""Ingest local files (.md, .txt, .pdf, .html) into chunks."""
from __future__ import annotations

from pathlib import Path

from .chunking import Chunk, chunk_html, chunk_text

SUPPORTED = {".md", ".markdown", ".txt", ".pdf", ".html", ".htm"}


def _pdf_text(path: Path) -> list[tuple[int, str]]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]


def ingest_path(path: Path, *, base_url: str = "", root: Path | None = None) -> list[Chunk]:
    """Chunks for one file or every supported file below a directory.

    base_url: if given, a file's citation URL is base_url + its path relative to `root`; otherwise file:// style
    relative paths are used so citations still say which document an answer came from.
    """
    path = Path(path)
    if path.is_dir():
        chunks: list[Chunk] = []
        for f in sorted(path.rglob("*")):
            if f.is_file() and f.suffix.lower() in SUPPORTED:
                chunks.extend(ingest_path(f, base_url=base_url, root=root or path))
        return chunks
    rel = path.relative_to(root).as_posix() if root else path.name
    url = (base_url.rstrip("/") + "/" + rel) if base_url else rel
    if url.endswith("/index.html"):
        url = url[: -len("index.html")]
    suf = path.suffix.lower()
    if suf in (".html", ".htm"):
        _, chunks, meta = chunk_html(url, path.read_text(encoding="utf-8", errors="replace"))
        return [] if meta["noindex"] else chunks
    if suf == ".pdf":
        out: list[Chunk] = []
        for pageno, text in _pdf_text(path):
            for c in chunk_text(f"{url}#page={pageno}", path.stem, text):
                out.append(c)
        return out
    return chunk_text(url, path.stem.replace("-", " ").replace("_", " "), path.read_text(encoding="utf-8", errors="replace"))
