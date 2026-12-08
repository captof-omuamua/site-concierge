import json

import httpx

from concierge.answer import Assessment, assess, refusal_text
from concierge.backends import AnthropicBackend, LLMError, LocalBackend
from concierge.retrieval import Hit


def hit(dense, cov, rerank=None):
    return Hit({"url": "u", "title": "t", "heading_path": "", "text": "x"}, 0.03, dense, 0.0, cov, rerank)


def test_assess_rules_without_reranker(settings):
    assert assess([hit(0.70, 0.9)], settings).ok
    assert not assess([hit(0.70, 0.1)], settings).ok      # similar-looking but key terms absent
    assert not assess([hit(0.40, 1.0)], settings).ok      # lexical match without semantic support
    assert assess([hit(0.85, 0.3)], settings).ok          # very high similarity needs less coverage
    assert not assess([], settings).ok


def test_assess_with_reranker_uses_logistic_gate(settings):
    assert assess([hit(0.75, 0.8, rerank=6.0)], settings).ok
    assert not assess([hit(0.45, 0.1, rerank=-11.0)], settings).ok


def test_answers_from_content_with_citation(engine):
    a = engine.answer("bakery", "How much does a sourdough loaf cost?")
    assert not a.refused and "$8" in a.text
    assert a.sources and a.sources[0].url == "https://bakery.example/menu"
    assert "[1]" in a.text


def test_off_topic_is_refused_with_lead_offer(engine):
    a = engine.answer("bakery", "What is the capital of France?")
    assert a.refused and a.offer_lead and not a.sources == [] or a.refused
    assert "couldn't find" in a.text and "name and email" in a.text


def test_unknown_thing_on_topic_site_is_refused(engine):
    a = engine.answer("bakery", "Do you sell pizza or kombucha?")
    assert a.refused and a.offer_lead


def test_refusal_text_names_the_business():
    assert "Bayview Bakery's website" in refusal_text("Bayview Bakery")
    assert "this website" in refusal_text("")


def test_small_talk_is_not_a_refusal(engine):
    a = engine.answer("bakery", "hello")
    assert not a.refused and not a.offer_lead


def test_followup_borrows_previous_question(engine):
    hist = [{"role": "user", "content": "What are your opening hours?"}, {"role": "assistant", "content": "x"}]
    hits = engine.retrieve("bakery", "and Sunday?", hist)
    assert hits[0].chunk["url"].endswith("/hours")


def test_empty_site_refuses(settings):
    from concierge.answer import Engine
    from concierge.retrieval import HashEmbedder
    from concierge.store import Store

    eng = Engine(settings, Store(":memory:"), HashEmbedder())
    eng.store.upsert_site("empty", name="Empty")
    assert eng.answer("empty", "anything at all?").refused


# ---------------------------------------------------------------- LLM backends (mocked transports)
def sse(*events):
    return ("\n".join(f"data: {json.dumps(e)}\n" for e in events)).encode()


def test_anthropic_backend_streams_text_deltas(settings):
    settings.anthropic_key = "k"
    seen = {}

    def handler(req: httpx.Request):
        seen["headers"], seen["body"] = req.headers, json.loads(req.content)
        body = sse({"type": "message_start"}, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "A sourdough loaf is $8 "}},
                   {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "[1]."}}, {"type": "message_stop"})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    b = AnthropicBackend(settings, httpx.Client(transport=httpx.MockTransport(handler)))
    assert "".join(b.stream("sys", [{"role": "user", "content": "q"}])) == "A sourdough loaf is $8 [1]."
    assert seen["headers"]["x-api-key"] == "k" and seen["body"]["model"] == "claude-sonnet-5-5" and seen["body"]["stream"] is True


def test_anthropic_requires_key(settings):
    settings.anthropic_key = ""
    try:
        AnthropicBackend(settings)
        assert False
    except LLMError:
        pass


def local_engine(engine, settings, reply_tokens, status=200):
    def handler(req):
        chunks = [{"choices": [{"delta": {"content": t}}]} for t in reply_tokens]
        body = ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()
        return httpx.Response(status, content=body)

    engine._backends["local"] = LocalBackend(settings, httpx.Client(transport=httpx.MockTransport(handler)))
    return engine


def test_local_backend_answer_cites_only_used_sources(engine, settings):
    local_engine(engine, settings, ["Sourdough ", "is $8 ", "[1]."])
    a = engine.answer("bakery", "How much does a sourdough loaf cost?", backend="local")
    assert a.backend == "local" and a.text == "Sourdough is $8 [1]." and [s.n for s in a.sources] == [1]


def test_llm_no_answer_sentinel_becomes_refusal(engine, settings):
    local_engine(engine, settings, ["NO_", "ANSWER"])
    events = list(engine.stream("bakery", "How much does a sourdough loaf cost?", backend="local"))
    assert not any(e["type"] == "token" and "NO_" in e.get("text", "") for e in events)
    final = events[-1]["answer"]
    assert final.refused and final.offer_lead


def test_short_llm_answer_is_not_swallowed_by_sentinel_guard(engine, settings):
    local_engine(engine, settings, ["Yes."])
    events = list(engine.stream("bakery", "How much does a sourdough loaf cost?", backend="local"))
    assert any(e["type"] == "token" and e["text"] == "Yes." for e in events)


def test_llm_failure_falls_back_to_extractive(engine, settings):
    local_engine(engine, settings, [], status=500)
    a = engine.answer("bakery", "How much is a sourdough loaf?", backend="local")
    assert not a.refused and "$8" in a.text and "extractive fallback" in a.reason


def test_missing_key_falls_back_to_extractive(engine, settings):
    settings.anthropic_key = ""
    a = engine.answer("bakery", "How much is a sourdough loaf?", backend="anthropic")
    assert a.backend == "extractive" and "$8" in a.text
