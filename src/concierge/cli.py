from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .answer import Engine
from .config import ROOT, Settings
from .pipeline import crawl_site, ingest_files
from .store import Store

DEMO_SITE = "demo"
DEMO_NAME = "Harbor Dental Studio"
DEMO_GREETING = "Hi, I'm the Harbor Dental assistant. I answer from this website: services, prices, hours, insurance and policies."
DEMO_SUGGESTIONS = ["How much is a routine cleaning?", "Do you take Delta Dental?", "What are your Saturday hours?", "What is your cancellation policy?"]


def _engine() -> tuple[Settings, Engine]:
    s = Settings.from_env()
    return s, Engine(s, Store(s.db_path))


def cmd_crawl(a) -> int:
    s, eng = _engine()
    r = crawl_site(eng, a.site, a.url, name=a.name, max_pages=a.max_pages, delay=a.delay, log=print)
    eng.store.upsert_site(a.site, greeting=a.greeting, suggestions=a.suggest or None)
    print(f"done: {r['pages']} pages, {r['chunks']} chunks indexed for site '{a.site}'")
    for url, why in r["skipped"][:20]:
        print(f"  skipped {url}: {why}")
    return 0


def cmd_ingest(a) -> int:
    s, eng = _engine()
    r = ingest_files(eng, a.site, Path(a.path), base_url=a.base_url or "", name=a.name, append=a.append)
    eng.store.upsert_site(a.site, greeting=a.greeting, suggestions=a.suggest or None)
    print(f"done: {r['documents']} documents, {r['chunks']} chunks indexed for site '{a.site}'")
    return 0


def cmd_ask(a) -> int:
    s, eng = _engine()
    ans = eng.answer(a.site, a.question, backend=a.backend)
    print(ans.text)
    for src in ans.sources:
        print(f"  [{src.n}] {src.title} - {src.heading}  {src.url}")
    print(f"(backend={ans.backend} confidence={ans.confidence:.2f} refused={ans.refused} {ans.latency_ms:.0f} ms; {ans.reason})")
    return 0


def cmd_setup_demo(a) -> int:
    s, eng = _engine()
    base = s.public_base_url + "/demo-site"
    ingest_files(eng, DEMO_SITE, ROOT / "demo_site", base_url=base, name=DEMO_NAME)
    eng.store.upsert_site(DEMO_SITE, source_url="/demo-site/", greeting=DEMO_GREETING, suggestions=DEMO_SUGGESTIONS, name=DEMO_NAME)
    print(f"demo indexed: {eng.store.page_count(DEMO_SITE)} pages, {eng.store.chunk_count(DEMO_SITE)} chunks")
    return 0


def cmd_serve(a) -> int:
    import uvicorn

    s = Settings.from_env()
    uvicorn.run("concierge.app:create_app", factory=True, host=a.host, port=a.port, log_level="info")
    return 0


def cmd_demo(a) -> int:
    cmd_setup_demo(a)
    s = Settings.from_env()
    print(f"\n  demo site : {s.public_base_url}/demo-site/\n  admin     : {s.public_base_url}/admin\n")
    return cmd_serve(a)


def cmd_reindex(a) -> int:
    s, eng = _engine()
    items, _ = eng.store.load_chunks(a.site)
    from .chunking import Chunk

    n = eng.reindex(a.site, [Chunk(i["url"], i["title"], i["heading_path"], i["text"], i["ord"]) for i in items])
    print(f"re-embedded {n} chunks for '{a.site}'")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="concierge", description="Embeddable site assistant")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("crawl", help="crawl a website into the index")
    c.add_argument("url")
    c.add_argument("--site", default="default")
    c.add_argument("--name", help="business name shown in the widget")
    c.add_argument("--max-pages", type=int, default=60)
    c.add_argument("--delay", type=float, default=0.5, help="seconds between requests")
    c.add_argument("--greeting", help="first message shown in the widget")
    c.add_argument("--suggest", action="append", help="suggested question chip (repeat up to 4 times)")
    c.set_defaults(fn=cmd_crawl)

    i = sub.add_parser("ingest", help="index local .md/.txt/.pdf/.html files or a folder")
    i.add_argument("path")
    i.add_argument("--site", default="default")
    i.add_argument("--name")
    i.add_argument("--base-url", help="citation URL prefix for these files")
    i.add_argument("--append", action="store_true", help="add to the site's existing content instead of replacing")
    i.add_argument("--greeting")
    i.add_argument("--suggest", action="append")
    i.set_defaults(fn=cmd_ingest)

    k = sub.add_parser("ask", help="ask a question from the terminal")
    k.add_argument("question")
    k.add_argument("--site", default="demo")
    k.add_argument("--backend", choices=["extractive", "local", "anthropic"])
    k.set_defaults(fn=cmd_ask)

    r = sub.add_parser("reindex", help="re-embed a site's stored chunks")
    r.add_argument("--site", default="demo")
    r.set_defaults(fn=cmd_reindex)

    for name, fn, h in (("serve", cmd_serve, "run the API, widget and admin"), ("demo", cmd_demo, "index the demo site and serve it")):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("--host", default="127.0.0.1")
        sp.add_argument("--port", type=int, default=8000)
        sp.set_defaults(fn=fn)
    sd = sub.add_parser("setup-demo", help="index demo_site/ without serving")
    sd.set_defaults(fn=cmd_setup_demo)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
