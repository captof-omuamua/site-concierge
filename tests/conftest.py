import os
from pathlib import Path

import pytest

os.environ["CONCIERGE_EMBEDDER"] = "hash"
os.environ["CONCIERGE_RERANKER"] = "none"

from concierge.answer import Engine  # noqa: E402
from concierge.chunking import chunk_html  # noqa: E402
from concierge.config import Settings  # noqa: E402
from concierge.store import Store  # noqa: E402

PAGES = {
    "/": '<html><head><title>Bayview Bakery</title></head><body><nav><a href="/menu">Menu</a></nav><main><h1>Bayview Bakery</h1>'
         '<p>Family bakery serving sourdough, croissants and custom cakes since 1998.</p>'
         '<p><a href="/menu">Menu</a> <a href="/hours">Hours</a> <a href="https://other.example/x">Elsewhere</a> <a href="/private/secret">Secret</a></p></main></body></html>',
    "/menu": '<html><head><title>Menu</title></head><body><main><h1>Menu</h1><h2>Breads</h2><p>Sourdough loaf costs $8. Rye loaf costs $9.</p>'
             '<h2>Cakes</h2><p>Custom birthday cakes start at $55 and need three days notice.</p>'
             '<table><tr><th>Item</th><th>Price</th></tr><tr><td>Croissant</td><td>$4</td></tr></table></main></body></html>',
    "/hours": '<html><head><title>Hours</title></head><body><main><h1>Opening hours</h1><p>We are open Tuesday to Saturday from 7 am to 3 pm. '
              'Closed on Sunday and Monday.</p></main></body></html>',
    "/private/secret": '<html><body><main><h1>Secret</h1><p>Staff-only recipe notes that must not be indexed.</p></main></body></html>',
    "/hidden": '<html><head><meta name="robots" content="noindex"><title>Hidden</title></head><body><main><h1>Hidden</h1><p>Do not index this page at all.</p></main></body></html>',
    "/robots.txt": "User-agent: *\nDisallow: /private/\nCrawl-delay: 0\nSitemap: https://bakery.example/sitemap.xml\n",
    "/sitemap.xml": '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://bakery.example/hidden</loc></url>'
                    '<url><loc>https://bakery.example/hours</loc></url></urlset>',
}


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings()
    s.data_dir = tmp_path
    s.embedder = "hash"
    s.reranker = "none"
    s.admin_token = "test-token"
    s.rate_limit_per_min = 1000
    return s


@pytest.fixture
def engine(settings) -> Engine:
    eng = Engine(settings, Store(":memory:"))
    chunks = []
    for path in ("/", "/menu", "/hours"):
        _, cs, _ = chunk_html(f"https://bakery.example{path}", PAGES[path])
        chunks += cs
    eng.reindex("bakery", chunks)
    eng.store.upsert_site("bakery", name="Bayview Bakery", source_url="https://bakery.example/")
    return eng
