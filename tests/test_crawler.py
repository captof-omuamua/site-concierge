import httpx
import pytest

from concierge.crawler import Crawler, normalize_url
from conftest import PAGES


def make_client(pages=PAGES, log=None, host="bakery.example"):
    def handler(request: httpx.Request) -> httpx.Response:
        if log is not None:
            log.append(str(request.url))
        if request.url.host != host:
            return httpx.Response(200, html="<html><body><main><h1>Other</h1><p>should never be fetched</p></main></body></html>")
        path = request.url.path or "/"
        if path in pages:
            body = pages[path]
            ctype = "text/xml" if path.endswith(".xml") else "text/plain" if path.endswith(".txt") else "text/html"
            return httpx.Response(200, content=body.encode(), headers={"content-type": ctype})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def crawl(**kw):
    log: list[str] = []
    c = Crawler("https://bakery.example/", client=make_client(log=log), delay=0, sleep=lambda s: None, **kw)
    return c.crawl(), log


def test_crawls_same_domain_only():
    res, log = crawl()
    assert all(u.startswith("https://bakery.example") for u in res.pages)
    assert not any("other.example" in u for u in log)
    assert "https://bakery.example/menu" in res.pages


def test_respects_robots_disallow():
    res, log = crawl()
    assert not any("/private/" in u for u in log if not u.endswith("robots.txt"))
    assert any("disallowed by robots.txt" in why for _, why in res.skipped)
    assert not any("Staff-only" in c.text for c in res.chunks)


def test_ignores_robots_when_asked():
    c = Crawler("https://bakery.example/", client=make_client(), delay=0, sleep=lambda s: None, respect_robots=False)
    res = c.crawl()
    assert any("Staff-only" in ch.text for ch in res.chunks)


def test_sitemap_urls_are_discovered_and_noindex_honoured():
    res, _ = crawl()
    assert "https://bakery.example/hours" in res.pages
    assert "https://bakery.example/hidden" not in res.pages  # listed in sitemap but noindex
    assert any(url.endswith("/hidden") and why == "noindex" for url, why in res.skipped)


def test_max_pages_cap():
    res, _ = crawl(max_pages=2)
    assert len(res.pages) == 2


def test_rate_limit_sleeps_between_requests():
    sleeps: list[float] = []
    c = Crawler("https://bakery.example/", client=make_client(), delay=0.5, sleep=sleeps.append)
    c.crawl()
    assert sleeps and all(0 < s <= 0.5 for s in sleeps)


def test_robots_crawl_delay_raises_delay():
    pages = {**PAGES, "/robots.txt": "User-agent: *\nCrawl-delay: 3\n"}
    c = Crawler("https://bakery.example/", client=make_client(pages), delay=0.1, sleep=lambda s: None)
    c.crawl()
    assert c.delay == 3


def test_chunks_carry_url_and_heading():
    res, _ = crawl()
    cake = [c for c in res.chunks if "birthday cakes" in c.text][0]
    assert cake.url == "https://bakery.example/menu" and cake.heading_path == "Cakes"


def test_www_and_fragment_normalisation():
    assert normalize_url("https://bakery.example/menu#top") == "https://bakery.example/menu"
    assert normalize_url("https://bakery.example/index.html") == "https://bakery.example/"
    c = Crawler("https://www.bakery.example/", client=make_client(), delay=0)
    assert c.same_site("https://bakery.example/menu") and not c.same_site("https://other.example/")


def test_robots_403_blocks_everything():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(403)
        return httpx.Response(200, html="<html><body><main><p>content that should not be read</p></main></body></html>")

    c = Crawler("https://bakery.example/", client=httpx.Client(transport=httpx.MockTransport(handler)), delay=0, sleep=lambda s: None)
    assert c.crawl().pages == []
