"""Polite same-domain crawler: robots.txt, sitemap, rate limit, page cap, noindex."""
from __future__ import annotations

import re
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urldefrag, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .chunking import Chunk, chunk_html

USER_AGENT = "SiteConciergeBot/0.1 (+site assistant crawler)"
SKIP_EXT = re.compile(r"\.(jpe?g|png|gif|webp|svg|ico|css|js|mjs|json|xml|zip|gz|mp4|mp3|woff2?|ttf|docx?|xlsx?|pptx?)$", re.I)


def _host(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def normalize_url(url: str) -> str:
    url, _ = urldefrag(url)
    p = urlparse(url)
    path = p.path or "/"
    if path.endswith("/index.html"):
        path = path[: -len("index.html")]
    q = f"?{p.query}" if p.query else ""
    return f"{p.scheme}://{p.netloc.lower()}{path}{q}"


@dataclass
class CrawlResult:
    chunks: list[Chunk] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (url, reason)


class Crawler:
    def __init__(self, start_url: str, *, max_pages: int = 50, delay: float = 0.5, user_agent: str = USER_AGENT,
                 client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep,
                 respect_robots: bool = True, timeout: float = 15.0, log: Callable[[str], None] | None = None):
        self.start = normalize_url(start_url)
        self.max_pages = max_pages
        self.delay = delay
        self.ua = user_agent
        self.client = client or httpx.Client(follow_redirects=True, timeout=timeout, headers={"User-Agent": user_agent})
        self.sleep = sleep
        self.respect_robots = respect_robots
        self.log = log or (lambda m: None)
        self.host = _host(self.start)
        self.robots = urllib.robotparser.RobotFileParser()
        self.robots_loaded = False
        self.sitemaps: list[str] = []
        self._last_fetch = 0.0

    # ---- robots / sitemap
    def _load_robots(self) -> None:
        p = urlparse(self.start)
        url = f"{p.scheme}://{p.netloc}/robots.txt"
        try:
            r = self.client.get(url)
            if r.status_code == 200:
                self.robots.parse(r.text.splitlines())
                self.sitemaps = list(self.robots.site_maps() or [])
            elif r.status_code in (401, 403):
                self.robots.disallow_all = True
            else:
                self.robots.allow_all = True
        except httpx.HTTPError:
            self.robots.allow_all = True
        self.robots_loaded = True
        cd = self.robots.crawl_delay(self.ua) if not getattr(self.robots, "allow_all", False) else None
        if cd:
            self.delay = max(self.delay, float(cd))

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        if not self.robots_loaded:
            self._load_robots()
        return self.robots.can_fetch(self.ua, url)

    def _sitemap_urls(self) -> list[str]:
        p = urlparse(self.start)
        candidates = self.sitemaps or [f"{p.scheme}://{p.netloc}/sitemap.xml"]
        out: list[str] = []
        seen: set[str] = set()
        queue = list(candidates)
        while queue and len(seen) < 10:
            sm = queue.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            try:
                r = self.client.get(sm)
                if r.status_code != 200:
                    continue
                root = ET.fromstring(r.content)
            except (httpx.HTTPError, ET.ParseError):
                continue
            for el in root.iter():
                if el.tag.endswith("loc") and el.text:
                    u = el.text.strip()
                    (queue if u.endswith(".xml") else out).append(u)
        return out

    # ---- fetching
    def _fetch(self, url: str) -> httpx.Response | None:
        wait = self.delay - (time.monotonic() - self._last_fetch)
        if wait > 0:
            self.sleep(wait)
        self._last_fetch = time.monotonic()
        try:
            return self.client.get(url)
        except httpx.HTTPError as e:
            self.log(f"error {url}: {e}")
            return None

    def same_site(self, url: str) -> bool:
        p = urlparse(url)
        return p.scheme in ("http", "https") and _host(url) == self.host

    def crawl(self) -> CrawlResult:
        res = CrawlResult()
        queue: deque[str] = deque([self.start])
        seen: set[str] = {self.start}
        if self.respect_robots:
            self._load_robots()
        for u in self._sitemap_urls():
            nu = normalize_url(u)
            if self.same_site(nu) and nu not in seen:
                seen.add(nu)
                queue.append(nu)
        seen_text: set[str] = set()
        while queue and len(res.pages) < self.max_pages:
            url = queue.popleft()
            if SKIP_EXT.search(urlparse(url).path):
                res.skipped.append((url, "non-html extension"))
                continue
            if not self.allowed(url):
                res.skipped.append((url, "disallowed by robots.txt"))
                self.log(f"robots-blocked {url}")
                continue
            r = self._fetch(url)
            if r is None or r.status_code != 200:
                res.skipped.append((url, f"http {r.status_code if r is not None else 'error'}"))
                continue
            if "html" not in r.headers.get("content-type", "html").lower():
                res.skipped.append((url, "not html"))
                continue
            final = normalize_url(str(r.url))
            if not self.same_site(final):
                res.skipped.append((url, "redirected off-site"))
                continue
            title, chunks, meta = chunk_html(final, r.text)
            if meta["noindex"]:
                res.skipped.append((url, "noindex"))
            else:
                chunks = [c for c in chunks if c.text not in seen_text]
                seen_text.update(c.text for c in chunks)
                res.pages.append(final)
                res.chunks.extend(chunks)
                self.log(f"[{len(res.pages)}/{self.max_pages}] {final}  ({len(chunks)} chunks)")
            soup = BeautifulSoup(r.text, "html.parser")
            if soup.find("meta", attrs={"name": re.compile("^robots$", re.I), "content": re.compile("nofollow", re.I)}):
                continue
            for a in soup.find_all("a", href=True):
                if a.get("rel") and "nofollow" in a["rel"]:
                    continue
                nu = normalize_url(urljoin(final, a["href"]))
                if nu not in seen and self.same_site(nu) and not nu.startswith(("mailto:", "tel:")):
                    seen.add(nu)
                    queue.append(nu)
        return res
