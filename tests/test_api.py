import json

import pytest
from fastapi.testclient import TestClient

from concierge.app import create_app

H = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client(engine, settings):
    engine.store.upsert_site("bakery", greeting="Hello", suggestions=["What are your hours?"])
    return TestClient(create_app(settings, engine))


def chat(client, msg, cid=None):
    return client.post("/api/chat", json={"site": "bakery", "message": msg, "conversation_id": cid})


def test_health_and_static_assets(client):
    assert client.get("/health").json()["ok"]
    r = client.get("/widget.js")
    assert r.status_code == 200 and "attachShadow" in r.text and "javascript" in r.headers["content-type"]
    assert client.get("/admin").status_code == 200


def test_config(client):
    j = client.get("/api/config", params={"site": "bakery"}).json()
    assert j["name"] == "Bayview Bakery" and j["suggestions"] == ["What are your hours?"] and j["ready"]
    assert client.get("/api/config", params={"site": "nope"}).status_code == 404


def test_chat_answer_and_conversation_continuity(client):
    a = chat(client, "How much is a sourdough loaf?").json()
    assert not a["refused"] and a["sources"][0]["url"].endswith("/menu") and a["conversation_id"]
    b = chat(client, "What are your opening hours?", a["conversation_id"]).json()
    assert b["conversation_id"] == a["conversation_id"]


def test_chat_validation(client):
    assert client.post("/api/chat", json={"site": "bakery", "message": ""}).status_code == 422
    assert client.post("/api/chat", json={"site": "bakery", "message": "x" * 501}).status_code == 422
    assert client.post("/api/chat", json={"site": "../etc", "message": "hi"}).status_code == 422
    assert chat(client, "hi") is not None
    assert client.post("/api/chat", json={"site": "ghost", "message": "hi there"}).status_code == 404


def test_stream_endpoint_emits_sse_events(client):
    with client.stream("POST", "/api/chat/stream", json={"site": "bakery", "message": "How much is a sourdough loaf?"}) as r:
        body = "".join(r.iter_text())
    events = [blk.split("\n")[0].removeprefix("event: ") for blk in body.strip().split("\n\n")]
    assert events[0] == "start" and "token" in events and events[-1] == "done"
    done = json.loads(body.strip().split("\n\n")[-1].split("data: ")[1])
    assert "$8" in done["text"] and done["sources"]


def test_lead_capture_flow(client):
    q = chat(client, "Do you sell pizza or kombucha?").json()
    assert q["refused"] and q["offer_lead"]
    r = client.post("/api/lead", json={"site": "bakery", "name": "Sam Rivera", "email": "sam@example.com", "question": "Do you sell pizza?", "conversation_id": q["conversation_id"]})
    assert r.status_code == 200 and r.json()["ok"]
    leads = client.get("/api/admin/leads", headers=H).json()
    assert leads[0]["email"] == "sam@example.com" and leads[0]["question"] == "Do you sell pizza?"


@pytest.mark.parametrize("email", ["nope", "a@b", "a b@c.com", "@c.com"])
def test_lead_rejects_bad_email(client, email):
    assert client.post("/api/lead", json={"site": "bakery", "name": "Sam", "email": email}).status_code == 422


def test_lead_honeypot_is_silently_dropped(client):
    r = client.post("/api/lead", json={"site": "bakery", "name": "Bot", "email": "bot@example.com", "website": "http://spam"})
    assert r.status_code == 200
    assert client.get("/api/admin/leads", headers=H).json() == []


def test_admin_requires_token(client):
    for path in ("overview", "conversations", "unanswered", "leads", "leads.csv"):
        assert client.get(f"/api/admin/{path}").status_code == 401
        assert client.get(f"/api/admin/{path}", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get(f"/api/admin/{path}", headers=H).status_code == 200
    assert client.get("/api/admin/overview", headers={"X-Admin-Token": "test-token"}).status_code == 200


def test_admin_disabled_without_token(engine, settings):
    settings.admin_token = ""
    c = TestClient(create_app(settings, engine))
    assert c.get("/api/admin/overview", headers=H).status_code == 503


def test_unanswered_groups_repeated_questions(client):
    for _ in range(2):
        chat(client, "Do you sell pizza or kombucha?")
    chat(client, "do you sell pizza or kombucha")
    chat(client, "What is the capital of France?")
    chat(client, "How much is a sourdough loaf?")
    un = client.get("/api/admin/unanswered", headers=H).json()
    assert un[0]["count"] == 3 and "pizza" in un[0]["question"].lower()
    assert all("sourdough" not in u["question"].lower() for u in un)


def test_conversations_listing_includes_sources(client):
    chat(client, "How much is a sourdough loaf?")
    convs = client.get("/api/admin/conversations", headers=H).json()
    assert convs[0]["messages"][0]["role"] == "user" and convs[0]["messages"][1]["sources"]


def test_csv_export_and_formula_injection_guard(client):
    client.post("/api/lead", json={"site": "bakery", "name": "=HYPERLINK(\"http://x\")", "email": "a@example.com", "question": "+cmd|' /C calc'!A0"})
    r = client.get("/api/admin/leads.csv", headers=H)
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("id,site,received_utc,name,email,question")
    assert "'=HYPERLINK" in r.text and "'+cmd" in r.text


def test_rate_limit(engine, settings):
    settings.rate_limit_per_min = 3
    c = TestClient(create_app(settings, engine))
    codes = [c.post("/api/chat", json={"site": "bakery", "message": "hello"}).status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and 429 in codes[3:]


def test_recrawl_endpoint(client, engine, monkeypatch):
    called = {}

    def fake(eng, site, url, **kw):
        called.update(site=site, url=url)
        return {}

    monkeypatch.setattr("concierge.app.crawl_site", fake)
    r = client.post("/api/admin/recrawl", json={"site": "bakery"}, headers=H)
    assert r.status_code == 202 and called["url"] == "https://bakery.example/"
    engine.store.upsert_site("files", name="Files")
    assert client.post("/api/admin/recrawl", json={"site": "files"}, headers=H).status_code == 404
    assert client.post("/api/admin/recrawl", json={"site": "bakery"}).status_code == 401


def test_crawl_site_pipeline_replaces_index(engine):
    import httpx
    from conftest import PAGES
    from concierge.pipeline import crawl_site
    from test_crawler import make_client

    res = crawl_site(engine, "fresh", "https://bakery.example/", name="Fresh", delay=0, client=make_client(), sleep=lambda s: None)
    assert res["pages"] >= 3 and engine.store.chunk_count("fresh") == res["chunks"]
    assert engine.store.get_site("fresh")["crawl_status"].startswith("ok")
    assert engine.answer("fresh", "When are you open on Sunday?").text
