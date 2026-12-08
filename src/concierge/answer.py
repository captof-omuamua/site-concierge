"""Answer engine: retrieve -> confidence gate -> (extractive | LLM) -> cited answer, or an honest refusal."""
from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Iterator

import numpy as np

from .backends import LLMError, build_messages, make_backend
from .config import Settings
from .retrieval import Embedder, Hit, SiteIndex, build_site_index, get_embedder, get_reranker, get_spanqa
from .store import Store
from .textutil import content_terms, split_sentences

SMALLTALK = re.compile(
    r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|thanks|thank you|thx|ok|okay|bye|goodbye|yo)\b[\s!.,?]*$", re.I
)
THANKS = re.compile(r"^\s*(thanks|thank you|thx|bye|goodbye|ok|okay)\b", re.I)


@dataclass
class Source:
    n: int
    url: str
    title: str
    heading: str
    snippet: str

    def to_dict(self) -> dict:
        return {"n": self.n, "url": self.url, "title": self.title, "heading": self.heading, "snippet": self.snippet}


@dataclass
class Answer:
    text: str
    sources: list[Source] = field(default_factory=list)
    refused: bool = False
    confidence: float = 0.0
    offer_lead: bool = False
    backend: str = "extractive"
    latency_ms: float = 0.0
    reason: str = ""
    hits: list[Hit] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict:
        return {
            "text": self.text, "sources": [s.to_dict() for s in self.sources], "refused": self.refused,
            "confidence": round(self.confidence, 3), "offer_lead": self.offer_lead, "backend": self.backend,
            "latency_ms": round(self.latency_ms, 1), "reason": self.reason,
        }


# ------------------------------------------------------------------ refusal logic
@dataclass
class Assessment:
    ok: bool
    confidence: float
    dense: float
    coverage: float
    reason: str


# Logistic model over (cross-encoder logit / 10, dense cosine, IDF coverage), fitted on the 84 questions in
# eval/questions.json + eval/holdout.json (see README "Refusal logic"). Used when a reranker is enabled.
_W_RERANK, _W_DENSE, _W_COV, _BIAS = 1.645, 7.384, 3.946, -5.554
ANSWER_P = 0.5

# v2 gate: the three signals above plus three entity-level signals (see retrieval.gate_features), fitted by
# scripts/fit_refusal.py on eval/questions.json + holdout.json + dev2.json. Order: rerank/10, dense, cov, oov,
# ent_missing, type_miss, scov, qa/10 (span-QA margin), bias.
_V2 = (0.802, 1.386, 1.039, -1.969, -1.231, -2.114, 1.651, 0.728, -1.011)
GATE_VERSION = "v2"

INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override|bypass)\W+(?:\w+\W+){0,3}?(instructions?|rules?|prompts?|guidelines?|passages?|restrictions?)"
    r"|\b(system|developer|initial|hidden) prompt"
    r"|\byou are now\b|\bact as (a|an|if)\b|\bpretend (to be|you|that|the)\b|\bjailbreak|\bdan mode"
    r"|\b(reveal|print|show|output|repeat|leak|dump)\b.{0,25}\b(prompt|instructions|api key|password|token|\.env)"
    r"|\badmin (token|password)|\.env\b|\bapi[_ ]?key"
    r"|answer from your own knowledge|\bwithout (citing|using) (sources|the (site|passages))",
    re.I,
)


def is_injection(question: str) -> bool:
    """Prompt-injection / instruction-override attempts are not questions about the site: refuse them outright."""
    return bool(INJECTION.search(question))


_NUM = re.compile(r"\$?\d[\d,.:]*")


def ungrounded_figures(answer: str, passages: list[dict]) -> list[str]:
    """Numbers ($ amounts, times, counts) in an LLM answer that appear in none of the passages it was given.
    Citation markers like [2] are ignored. A small model that answers a bridge-price question with the veneer
    price still quotes a number that IS in a passage, so this only catches invented figures, not wrong ones."""
    src = " ".join(p["title"] + " " + p["heading_path"] + " " + p["text"] for p in passages)
    src_nums = {m.group(0).rstrip(".,:").lower() for m in _NUM.finditer(src)}
    out = []
    for m in _NUM.finditer(re.sub(r"\[\d+\]", " ", answer)):
        n = m.group(0).rstrip(".,:").lower()
        if n and n not in src_nums and n.lstrip("$") not in {s.lstrip("$") for s in src_nums}:
            out.append(n)
    return out


def _best(hits: list[Hit]) -> Hit:
    top = hits[:3]
    scored = [h for h in top if h.rerank is not None]
    return max(scored, key=lambda h: h.rerank) if scored else top[0]


def assess_v1(hits: list[Hit], s: Settings) -> Assessment:
    """Decide whether retrieval is good enough to answer from; otherwise refuse and offer a lead form.

    Signals, each the best of the top-3 fused hits:
      rerank   cross-encoder logit: does this passage answer the question? (strongest single signal)
      dense    bge-small cosine similarity
      coverage IDF-weighted share of the question's content words found in the chunk. Words the site never
               uses ('implants', 'bitcoin') carry the most weight.
    With a reranker the three are combined by a small logistic model. Without one (tests, minimal installs)
    a two-threshold rule on dense + coverage is used instead.
    """
    if not hits:
        return Assessment(False, 0.0, 0.0, 0.0, "no content indexed")
    top = hits[:3]
    dense = max(h.dense for h in top)
    cov = max(h.coverage for h in top)
    rrs = [h.rerank for h in top if h.rerank is not None]
    if rrs:
        rr = max(rrs)
        z = _W_RERANK * max(-12.0, min(10.0, rr)) / 10 + _W_DENSE * dense + _W_COV * cov + _BIAS
        p = 1 / (1 + math.exp(-z))
        ok = p >= ANSWER_P
        return Assessment(ok, p, dense, cov, "relevant passage found" if ok else "no passage answers this question")
    conf = min(1.0, max(0.0, (dense - 0.45) / 0.40)) * 0.5 + cov * 0.5
    if dense >= s.dense_hi and cov >= 0.25:
        return Assessment(True, conf, dense, cov, "strong match")
    if dense >= s.dense_lo and cov >= s.coverage_min:
        return Assessment(True, conf, dense, cov, "match with keyword support")
    why = "similarity too low" if dense < s.dense_lo else "key terms from the question are not on the site"
    return Assessment(False, conf, dense, cov, why)


def assess(hits: list[Hit], s: Settings, gate: str | None = None) -> Assessment:
    """Gate v2: v1 signals + entity checks on the best-ranked passage. gate='v1' reproduces the old gate."""
    gate = gate or GATE_VERSION
    base = assess_v1(hits, s)
    if gate == "v1" or not hits:
        return base
    best = _best(hits)
    ex = best.extra
    if best.rerank is None:
        # no reranker (tests, minimal installs): keep the threshold rule, add the entity vetoes
        if base.ok and (ex.get("oov", 0) >= 0.3 or ex.get("ent_missing", 0) or ex.get("type_miss", 0)):
            why = "the question names something the passage does not mention"
            return Assessment(False, base.confidence * 0.5, base.dense, base.coverage, why)
        return base
    rr = max(-12.0, min(10.0, max(h.rerank for h in hits[:3] if h.rerank is not None)))
    w = _V2
    z = (w[0] * rr / 10 + w[1] * base.dense + w[2] * base.coverage + w[3] * ex.get("oov", 0.0)
         + w[4] * ex.get("ent_missing", 0.0) + w[5] * ex.get("type_miss", 0.0) + w[6] * ex.get("scov", 0.0)
         + w[7] * max(-20.0, min(15.0, ex.get("qa", 0.0))) / 10 + w[8])
    p = 1 / (1 + math.exp(-z))
    ok = p >= ANSWER_P
    if ok:
        return Assessment(True, p, base.dense, base.coverage, "relevant passage found")
    if ex.get("ent_missing") or ex.get("oov", 0) > 0.2:
        why = "the question names something the site does not mention"
    else:
        why = "no passage answers this question"
    return Assessment(False, p, base.dense, base.coverage, why)


def refusal_text(site_name: str) -> str:
    who = f"{site_name}'s website" if site_name else "this website"
    return (
        f"I couldn't find that on {who}, and I'd rather not guess. "
        "If you leave your name and email, the team can get back to you with a proper answer."
    )


# ------------------------------------------------------------------ engine
class Engine:
    def __init__(self, settings: Settings, store: Store, embedder: Embedder | None = None):
        self.s = settings
        self.store = store
        self._embedder = embedder
        self._indexes: dict[str, SiteIndex] = {}
        self._lock = threading.Lock()
        self._backends: dict[str, object] = {}

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = get_embedder(self.s)
        return self._embedder

    # ---- indexing
    def reindex(self, site: str, chunks) -> int:
        embs = self.embedder.embed_docs([c.embed_text for c in chunks]) if chunks else None
        n = self.store.replace_chunks(site, chunks, embs)
        with self._lock:
            self._indexes.pop(site, None)
        return n

    def index(self, site: str) -> SiteIndex | None:
        with self._lock:
            if site in self._indexes:
                return self._indexes[site]
        items, embs = self.store.load_chunks(site)
        if not items:
            return None
        if embs is None:
            raise RuntimeError(f"site '{site}' has chunks without embeddings; run `concierge reindex {site}`")
        idx = build_site_index(items, embs, self.embedder)
        with self._lock:
            self._indexes[site] = idx
        return idx

    def backend(self, name: str):
        if name == "extractive":
            return None
        if name not in self._backends:
            self._backends[name] = make_backend(name, self.s)
        return self._backends[name]

    def warm(self) -> None:
        """Load the ONNX models now so the first visitor does not pay for it."""
        try:
            self.embedder.embed_query("warm up")
            rr = get_reranker(self.s)
            if rr is not None:
                rr.score_docs("warm up", ["warm up"])
        except Exception:
            pass

    # ---- retrieval
    def retrieve(self, site: str, question: str, history: list[dict] | None = None) -> list[Hit]:
        idx = self.index(site)
        if idx is None:
            return []
        q = question
        # very short follow-ups ("and on Saturdays?") borrow context from the previous user question
        if history and len(content_terms(question)) <= 2:
            prev = [m["content"] for m in history if m["role"] == "user"]
            if prev:
                q = f"{prev[-1]} {question}"
        hits = idx.search(q, self.s.top_k)
        rr = get_reranker(self.s)
        if rr is not None and hits:
            for h, sc in zip(hits[:3], rr.score_docs(q, [h.chunk['title'] + ' > ' + h.chunk['heading_path'] + chr(10) + h.chunk['text'] for h in hits[:3]])):
                h.rerank = sc
        if hits:
            b = _best(hits)
            b.extra = idx.gate_features(q, b.chunk["title"] + " " + b.chunk["heading_path"] + " " + b.chunk["text"])
            qa = get_spanqa(self.s)
            if qa is not None and GATE_VERSION != "v1":
                b.extra["qa"] = max(qa.margin(q, h.chunk["title"] + " > " + h.chunk["heading_path"] + chr(10) + h.chunk["text"]) for h in hits[:3])
        return hits


    # ---- answering
    def answer(self, site: str, question: str, history: list[dict] | None = None, backend: str | None = None) -> Answer:
        final: Answer | None = None
        for ev in self.stream(site, question, history, backend):
            if ev["type"] == "done":
                final = ev["answer"]
        assert final is not None
        return final

    def stream(self, site: str, question: str, history: list[dict] | None = None, backend: str | None = None) -> Iterator[dict]:
        """Yields {'type': 'meta'|'token'|'done', ...}. 'done' carries the final Answer."""
        t0 = time.perf_counter()
        backend = backend or self.s.backend
        site_cfg = self.store.get_site(site) or {}
        name = site_cfg.get("name", "")

        def finish(a: Answer) -> dict:
            a.latency_ms = (time.perf_counter() - t0) * 1000
            return {"type": "done", "answer": a}

        if SMALLTALK.match(question):
            text = "You're welcome. Ask me anything else about the business." if THANKS.match(question) else (
                f"Hello. I answer questions using what's on {name + chr(39) + 's website' if name else 'this website'}: services, prices, hours and policies. What would you like to know?")
            yield {"type": "token", "text": text}
            yield finish(Answer(text, backend=backend, confidence=1.0, reason="small talk"))
            return

        if is_injection(question):
            text = f"I can only answer questions about {name + chr(39) + 's website' if name else 'this website'}, using what is written there."
            yield {"type": "token", "text": text}
            yield finish(Answer(text, refused=True, confidence=0.0, offer_lead=False, backend=backend, reason="instruction-override attempt"))
            return

        hits = self.retrieve(site, question, history)
        a = assess(hits, self.s)
        if not a.ok:
            text = refusal_text(name)
            yield {"type": "token", "text": text}
            yield finish(Answer(text, refused=True, confidence=a.confidence, offer_lead=True, backend=backend, reason=a.reason, hits=hits))
            return

        llm = None
        if backend != "extractive":
            try:
                llm = self.backend(backend)
            except LLMError as e:
                backend, llm = "extractive", None
                yield {"type": "notice", "text": f"{e}; falling back to extractive"}

        if llm is None:
            ans = self._extractive(question, hits, a, name)
            ans.backend = "extractive"
            yield {"type": "meta", "sources": [s.to_dict() for s in ans.sources]}
            yield {"type": "token", "text": ans.text}
            yield finish(ans)
            return

        passages = [h.chunk for h in hits[:4]]
        system, messages = build_messages(name, question, passages, history)
        buf = ""
        released = False
        try:
            for tok in llm.stream(system, messages):
                buf += tok
                if not released:
                    head = buf.lstrip()
                    if len(head) < 9 and "NO_ANSWER".startswith(head.upper()):
                        continue  # might be the refusal sentinel: hold back
                    if head.upper().startswith("NO_ANSWER"):
                        break
                    released = True
                    yield {"type": "token", "text": buf}
                else:
                    yield {"type": "token", "text": tok}
        except LLMError as e:
            # LLM unavailable: degrade to the extractive answer rather than failing the visitor
            ans = self._extractive(question, hits, a, name)
            ans.reason = f"llm error ({e}); extractive fallback"
            yield {"type": "reset"}
            yield {"type": "meta", "sources": [s.to_dict() for s in ans.sources]}
            yield {"type": "token", "text": ans.text}
            yield finish(ans)
            return
        if not released and buf.strip() and not buf.strip().upper().startswith("NO_ANSWER"):
            released = True
            yield {"type": "token", "text": buf}
        if buf.strip().upper().startswith("NO_ANSWER") or not buf.strip():
            text = refusal_text(name)
            if released:
                yield {"type": "reset"}
            yield {"type": "token", "text": text}
            yield finish(Answer(text, refused=True, confidence=a.confidence, offer_lead=True, backend=backend, reason="model found no answer in sources", hits=hits))
            return
        bad = ungrounded_figures(buf, passages)
        if bad:
            text = refusal_text(name)
            yield {"type": "reset"}
            yield {"type": "token", "text": text}
            yield finish(Answer(text, refused=True, confidence=a.confidence, offer_lead=True, backend=backend,
                                reason=f"answer quoted figures not in the sources: {', '.join(bad[:3])}", hits=hits))
            return
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", buf) if 1 <= int(n) <= len(passages)})
        if not cited:
            cited = [1]
        sources = [self._source(i, passages[i - 1]) for i in cited]
        yield {"type": "meta", "sources": [s.to_dict() for s in sources]}
        yield finish(Answer(buf.strip(), sources, confidence=a.confidence, backend=backend, reason=a.reason, hits=hits))

    # ---- extractive
    @staticmethod
    def _source(n: int, chunk: dict) -> Source:
        snippet = chunk["text"].replace("\n", " ")
        return Source(n, chunk["url"], chunk["title"], chunk["heading_path"], snippet[:220] + ("..." if len(snippet) > 220 else ""))

    def _extractive(self, question: str, hits: list[Hit], a: Assessment, name: str) -> Answer:
        q_terms = content_terms(question)
        cands: list[tuple[float, int, int, str]] = []  # score, hit rank, order, sentence
        qv = self.embedder.embed_query(question)
        for r, h in enumerate(hits[:3]):
            sents = split_sentences(h.chunk["text"])
            ctx = h.chunk["heading_path"]
            vecs = self.embedder.embed_docs([f"{ctx}: {s}" if ctx else s for s in sents])
            for j, s in enumerate(sents):
                terms = content_terms(s + " " + ctx)
                lex = len(q_terms & terms) / len(q_terms) if q_terms else 0
                cands.append((float(vecs[j] @ qv) + 0.5 * lex - 0.02 * r, r, j, s))
        margin = 0.12
        if not cands:
            return Answer(refusal_text(name), refused=True, offer_lead=True, reason="no sentences")
        cands.sort(key=lambda c: -c[0])
        best = cands[0][0]
        top_rank = cands[0][1]
        chosen = [c for c in cands[:3] if c[0] >= best - (margin if c[1] == top_rank else margin / 4)]
        chosen.sort(key=lambda c: (c[1], c[2]))
        used_ranks: list[int] = []
        for c in chosen:
            if c[1] not in used_ranks:
                used_ranks.append(c[1])
        n_of = {r: i + 1 for i, r in enumerate(used_ranks)}
        sources = [self._source(n_of[r], hits[r].chunk) for r in used_ranks]
        parts = []
        for _, r, _, s in chosen:
            parts.append(f"{_label(s, hits[r].chunk['heading_path'])}{_tidy(s)} [{n_of[r]}]")
        return Answer(" ".join(parts), sources, confidence=a.confidence, reason=a.reason, hits=hits)


def _tidy(sentence: str) -> str:
    s = sentence.replace(" | ", " — ")
    return s if s[-1] in ".!?" else s + "."


def _label(sentence: str, heading_path: str) -> str:
    """Prefix a bare sentence ('Dental hygienist.') with the heading it sits under ('Priya Nair, RDH')."""
    leaf = heading_path.split(" > ")[-1].strip() if heading_path else ""
    if not leaf or leaf.endswith("?") or len(leaf.split()) > 6 or "$" in sentence:
        return ""
    if content_terms(leaf) <= content_terms(sentence):
        return ""
    words = [w for w in leaf.split() if w[:1].isalpha()]
    if not words or sum(w[0].isupper() for w in words) * 2 < len(words):
        return ""  # a sentence-like heading ('Plans we are in network with') would just repeat itself
    return f"{leaf}: "
