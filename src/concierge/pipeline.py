from __future__ import annotations

import time
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin

from .answer import Engine
from .crawler import Crawler
from .ingest import ingest_path


def crawl_site(engine: Engine, site: str, url: str, *, name: str | None = None, max_pages: int = 60, delay: float = 0.5,
               log: Callable[[str], None] | None = None, client=None, sleep=time.sleep) -> dict:
    engine.store.upsert_site(site, name=name, source_url=url, max_pages=max_pages, crawl_status="running")
    try:
        kw = {"client": client} if client is not None else {}
        res = Crawler(url, max_pages=max_pages, delay=delay, log=log, sleep=sleep, **kw).crawl()
        n = engine.reindex(site, res.chunks)
        engine.store.upsert_site(site, last_crawled=time.time(), crawl_status=f"ok: {len(res.pages)} pages, {n} chunks")
        return {"pages": len(res.pages), "chunks": n, "skipped": res.skipped}
    except Exception as e:  # keep the admin UI informative
        engine.store.upsert_site(site, crawl_status=f"failed: {e}")
        raise


def ingest_files(engine: Engine, site: str, path: Path, *, base_url: str = "", name: str | None = None, append: bool = False) -> dict:
    chunks = ingest_path(path, base_url=base_url)
    if append:
        items, _ = engine.store.load_chunks(site)
        from .chunking import Chunk
        old = [Chunk(i["url"], i["title"], i["heading_path"], i["text"], i["ord"]) for i in items]
        chunks = old + chunks
    n = engine.reindex(site, chunks)
    engine.store.upsert_site(site, name=name, last_crawled=time.time(), crawl_status=f"ok: {len({c.url for c in chunks})} documents, {n} chunks")
    return {"documents": len({c.url for c in chunks}), "chunks": n}


def resolve_source(source: str, base: str) -> str:
    return urljoin(base.rstrip("/") + "/", source) if source.startswith("/") else source
