"""SQLite persistence: chunks (+ embeddings), sites, conversations, messages, leads."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from .chunking import Chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
  site TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '',
  greeting TEXT NOT NULL DEFAULT '', suggestions TEXT NOT NULL DEFAULT '[]',
  max_pages INTEGER NOT NULL DEFAULT 60, last_crawled REAL, crawl_status TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
  heading_path TEXT NOT NULL, text TEXT NOT NULL, ord INTEGER NOT NULL, emb BLOB
);
CREATE INDEX IF NOT EXISTS chunks_site ON chunks(site);
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, site TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, user_agent TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, ts REAL NOT NULL,
  role TEXT NOT NULL, content TEXT NOT NULL, refused INTEGER NOT NULL DEFAULT 0,
  confidence REAL, backend TEXT, sources TEXT NOT NULL DEFAULT '[]', latency_ms REAL
);
CREATE INDEX IF NOT EXISTS msg_conv ON messages(conversation_id);
CREATE TABLE IF NOT EXISTS leads (
  id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, ts REAL NOT NULL, name TEXT NOT NULL,
  email TEXT NOT NULL, question TEXT NOT NULL DEFAULT '', conversation_id TEXT NOT NULL DEFAULT ''
);
"""

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}$")


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    # ---------- sites ----------
    def upsert_site(self, site: str, **fields) -> None:
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO sites(site) VALUES (?)", (site,))
            for k, v in fields.items():
                if v is None:
                    continue
                if k == "suggestions":
                    v = json.dumps(v)
                self.db.execute(f"UPDATE sites SET {k}=? WHERE site=?", (v, site))
            self.db.commit()

    def get_site(self, site: str) -> dict | None:
        r = self.db.execute("SELECT * FROM sites WHERE site=?", (site,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["suggestions"] = json.loads(d["suggestions"] or "[]")
        return d

    def list_sites(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT site FROM sites ORDER BY site")]

    # ---------- chunks ----------
    def replace_chunks(self, site: str, chunks: list[Chunk], embs: np.ndarray | None) -> int:
        with self._lock:
            self.db.execute("DELETE FROM chunks WHERE site=?", (site,))
            rows = []
            for i, c in enumerate(chunks):
                blob = embs[i].astype("float32").tobytes() if embs is not None else None
                rows.append((site, c.url, c.title, c.heading_path, c.text, c.ord, blob))
            self.db.executemany(
                "INSERT INTO chunks(site,url,title,heading_path,text,ord,emb) VALUES (?,?,?,?,?,?,?)", rows
            )
            self.db.commit()
        return len(chunks)

    def load_chunks(self, site: str) -> tuple[list[dict], np.ndarray | None]:
        rows = self.db.execute("SELECT * FROM chunks WHERE site=? ORDER BY id", (site,)).fetchall()
        items = [dict(r) for r in rows]
        embs = None
        if items and all(r["emb"] for r in items):
            embs = np.vstack([np.frombuffer(r["emb"], dtype="float32") for r in items])
        for it in items:
            it.pop("emb", None)
        return items, embs

    def chunk_count(self, site: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM chunks WHERE site=?", (site,)).fetchone()[0]

    def page_count(self, site: str) -> int:
        return self.db.execute("SELECT COUNT(DISTINCT url) FROM chunks WHERE site=?", (site,)).fetchone()[0]

    # ---------- conversations ----------
    def ensure_conversation(self, conv_id: str | None, site: str, user_agent: str = "") -> str:
        now = time.time()
        with self._lock:
            if conv_id:
                r = self.db.execute("SELECT id FROM conversations WHERE id=? AND site=?", (conv_id, site)).fetchone()
                if r:
                    self.db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, conv_id))
                    self.db.commit()
                    return conv_id
            cid = uuid.uuid4().hex[:12]
            self.db.execute(
                "INSERT INTO conversations(id,site,created,updated,user_agent) VALUES (?,?,?,?,?)",
                (cid, site, now, now, user_agent[:200]),
            )
            self.db.commit()
            return cid

    def add_message(self, conv_id: str, role: str, content: str, *, refused: bool = False, confidence: float | None = None,
                    backend: str | None = None, sources: list | None = None, latency_ms: float | None = None) -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO messages(conversation_id,ts,role,content,refused,confidence,backend,sources,latency_ms)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (conv_id, time.time(), role, content, int(refused), confidence, backend, json.dumps(sources or []), latency_ms),
            )
            self.db.commit()

    def history(self, conv_id: str, limit: int = 6) -> list[dict]:
        rows = self.db.execute(
            "SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conv_id, limit)
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def conversations(self, site: str | None = None, limit: int = 100) -> list[dict]:
        q = "SELECT * FROM conversations" + (" WHERE site=?" if site else "") + " ORDER BY updated DESC LIMIT ?"
        args = ((site,) if site else ()) + (limit,)
        out = []
        for c in self.db.execute(q, args).fetchall():
            d = dict(c)
            msgs = self.db.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (d["id"],)).fetchall()
            d["messages"] = [{**dict(m), "sources": json.loads(m["sources"])} for m in msgs]
            out.append(d)
        return out

    def unanswered(self, site: str | None = None) -> list[dict]:
        """Refused user questions, grouped by normalised text, most frequent first."""
        from .textutil import normalize_question

        q = (
            "SELECT m.id, m.ts, c.site, c.id AS conv, m.confidence, "
            "(SELECT content FROM messages u WHERE u.conversation_id=m.conversation_id AND u.role='user' AND u.id<m.id ORDER BY u.id DESC LIMIT 1) AS question "
            "FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE m.role='assistant' AND m.refused=1"
            + (" AND c.site=?" if site else "")
        )
        groups: dict[tuple[str, str], dict] = {}
        for r in self.db.execute(q, ((site,) if site else ())).fetchall():
            if not r["question"]:
                continue
            key = (r["site"], normalize_question(r["question"]))
            g = groups.setdefault(key, {"site": r["site"], "question": r["question"], "count": 0, "last_ts": 0, "avg_confidence": 0.0})
            g["count"] += 1
            g["last_ts"] = max(g["last_ts"], r["ts"])
            g["avg_confidence"] += r["confidence"] or 0
        for g in groups.values():
            g["avg_confidence"] = round(g["avg_confidence"] / g["count"], 3)
        return sorted(groups.values(), key=lambda g: (-g["count"], -g["last_ts"]))

    # ---------- leads ----------
    def add_lead(self, site: str, name: str, email: str, question: str = "", conversation_id: str = "") -> int:
        name, email = name.strip()[:120], email.strip()[:254]
        if not name:
            raise ValueError("name is required")
        if not EMAIL_RE.match(email):
            raise ValueError("a valid email is required")
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO leads(site,ts,name,email,question,conversation_id) VALUES (?,?,?,?,?,?)",
                (site, time.time(), name, email, question.strip()[:1000], conversation_id),
            )
            self.db.commit()
            return cur.lastrowid

    def leads(self, site: str | None = None) -> list[dict]:
        q = "SELECT * FROM leads" + (" WHERE site=?" if site else "") + " ORDER BY ts DESC"
        return [dict(r) for r in self.db.execute(q, ((site,) if site else ())).fetchall()]

    def stats(self, site: str | None = None) -> dict:
        w, a = (" WHERE c.site=?", (site,)) if site else ("", ())
        n_conv = self.db.execute(f"SELECT COUNT(*) FROM conversations c{w}", a).fetchone()[0]
        row = self.db.execute(
            f"SELECT COUNT(*), COALESCE(SUM(m.refused),0) FROM messages m JOIN conversations c ON c.id=m.conversation_id "
            f"AND m.role='assistant'{(' AND c.site=?' if site else '')}", a).fetchone()
        n_leads = self.db.execute("SELECT COUNT(*) FROM leads" + (" WHERE site=?" if site else ""), a).fetchone()[0]
        return {"conversations": n_conv, "answers": row[0], "unanswered": row[1], "leads": n_leads}
