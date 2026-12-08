from __future__ import annotations

import csv
import hmac
import io
import json
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .answer import Engine
from .config import ROOT, Settings
from .pipeline import crawl_site, resolve_source
from .store import Store

STATIC = Path(__file__).parent / "static"
DEMO = ROOT / "demo_site"


class ChatIn(BaseModel):
    site: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=500)
    conversation_id: str | None = Field(default=None, max_length=32)


class LeadIn(BaseModel):
    site: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    question: str = Field(default="", max_length=1000)
    conversation_id: str | None = Field(default=None, max_length=32)
    website: str = ""  # honeypot: real visitors leave it empty


class RecrawlIn(BaseModel):
    site: str


class RateLimiter:
    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_min:
                return False
            q.append(now)
            return True


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    s = settings or Settings.from_env()
    store = engine.store if engine else Store(s.db_path)
    eng = engine or Engine(s, store)
    limiter = RateLimiter(s.rate_limit_per_min)
    app = FastAPI(title="site-concierge", docs_url=None, redoc_url=None)
    app.state.engine, app.state.settings = eng, s
    if s.embedder != "hash":
        threading.Thread(target=eng.warm, daemon=True).start()
    app.add_middleware(
        CORSMiddleware, allow_origins=s.allowed_origins, allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization", "X-Admin-Token"], allow_credentials=False,
    )

    def admin(request: Request) -> None:
        if not s.admin_token:
            raise HTTPException(503, "Admin is disabled: set ADMIN_TOKEN in .env")
        tok = request.headers.get("x-admin-token") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not tok or not hmac.compare_digest(tok.encode(), s.admin_token.encode()):
            raise HTTPException(401, "Invalid admin token")

    def throttle(request: Request) -> None:
        ip = request.client.host if request.client else "?"
        if not limiter.check(ip):
            raise HTTPException(429, "Too many messages, please slow down a little.")

    @app.get("/health")
    def health():
        return {"ok": True, "sites": store.list_sites(), "backend": s.backend}

    @app.get("/")
    def root():
        return RedirectResponse("/demo-site/")

    @app.get("/widget.js")
    def widget():
        return FileResponse(STATIC / "widget.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/api/config")
    def config(site: str):
        cfg = store.get_site(site)
        if not cfg:
            raise HTTPException(404, "Unknown site")
        return {"site": site, "name": cfg["name"] or site, "greeting": cfg["greeting"], "suggestions": cfg["suggestions"],
                "ready": store.chunk_count(site) > 0}

    def _prep(body: ChatIn, request: Request):
        if not store.get_site(body.site):
            raise HTTPException(404, "Unknown site")
        cid = store.ensure_conversation(body.conversation_id, body.site, request.headers.get("user-agent", ""))
        history = store.history(cid)
        return cid, history

    def _record(cid: str, body: ChatIn, ans) -> None:
        store.add_message(cid, "user", body.message)
        store.add_message(cid, "assistant", ans.text, refused=ans.refused, confidence=ans.confidence, backend=ans.backend,
                          sources=[x.to_dict() for x in ans.sources], latency_ms=ans.latency_ms)

    @app.post("/api/chat", dependencies=[Depends(throttle)])
    def chat(body: ChatIn, request: Request):
        cid, history = _prep(body, request)
        ans = eng.answer(body.site, body.message, history)
        _record(cid, body, ans)
        return {**ans.to_dict(), "conversation_id": cid}

    @app.post("/api/chat/stream", dependencies=[Depends(throttle)])
    def chat_stream(body: ChatIn, request: Request):
        cid, history = _prep(body, request)

        def gen():
            yield _sse("start", {"conversation_id": cid})
            final = None
            for ev in eng.stream(body.site, body.message, history):
                if ev["type"] == "done":
                    final = ev["answer"]
                else:
                    yield _sse(ev["type"], {k: v for k, v in ev.items() if k != "type"})
            if final:
                _record(cid, body, final)
                yield _sse("done", {**final.to_dict(), "conversation_id": cid})

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/lead", dependencies=[Depends(throttle)])
    def lead(body: LeadIn):
        if not store.get_site(body.site):
            raise HTTPException(404, "Unknown site")
        if body.website:  # honeypot tripped: pretend success
            return {"ok": True}
        try:
            lid = store.add_lead(body.site, body.name, body.email, body.question, body.conversation_id or "")
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"ok": True, "id": lid}

    # ------------------------------------------------------------ admin
    @app.get("/admin")
    def admin_page():
        return FileResponse(STATIC / "admin.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/admin/overview", dependencies=[Depends(admin)])
    def overview():
        sites = []
        for name in store.list_sites():
            cfg = store.get_site(name)
            sites.append({**{k: cfg[k] for k in ("site", "name", "source_url", "last_crawled", "crawl_status", "max_pages")},
                          "pages": store.page_count(name), "chunks": store.chunk_count(name)})
        return {"sites": sites, "stats": store.stats(), "backend": s.backend}

    @app.get("/api/admin/conversations", dependencies=[Depends(admin)])
    def conversations(site: str | None = None, limit: int = 50):
        return store.conversations(site, min(limit, 200))

    @app.get("/api/admin/unanswered", dependencies=[Depends(admin)])
    def unanswered(site: str | None = None):
        return store.unanswered(site)

    @app.get("/api/admin/leads", dependencies=[Depends(admin)])
    def leads(site: str | None = None):
        return store.leads(site)

    @app.get("/api/admin/leads.csv", dependencies=[Depends(admin)])
    def leads_csv(site: str | None = None):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "site", "received_utc", "name", "email", "question", "conversation_id"])
        for r in store.leads(site):
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r["ts"]))
            w.writerow([r["id"], r["site"], when, *(_csv_safe(r[k]) for k in ("name", "email", "question")), r["conversation_id"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="leads.csv"'})

    @app.post("/api/admin/recrawl", dependencies=[Depends(admin)], status_code=202)
    def recrawl(body: RecrawlIn, request: Request, bg: BackgroundTasks):
        cfg = store.get_site(body.site)
        if not cfg or not cfg["source_url"]:
            raise HTTPException(404, "Site has no crawl source (it was ingested from files). Re-run `concierge ingest`.")
        if cfg["crawl_status"] == "running":
            raise HTTPException(409, "A crawl is already running")
        url = resolve_source(cfg["source_url"], s.public_base_url)
        store.upsert_site(body.site, crawl_status="running")

        def job():
            try:
                crawl_site(eng, body.site, url, max_pages=cfg["max_pages"], delay=0.2)
            except Exception:
                pass  # status already recorded by crawl_site

        bg.add_task(job)
        return {"started": True, "url": url}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    if DEMO.exists():
        app.mount("/demo-site", StaticFiles(directory=DEMO, html=True), name="demo")
    return app


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _csv_safe(v: str) -> str:
    """Stop spreadsheet formula injection from visitor-supplied text."""
    return "'" + v if v and v[0] in "=+-@\t\r" else v
