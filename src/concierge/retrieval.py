"""Hybrid retrieval: BM25 + dense (bge-small ONNX via fastembed), fused with reciprocal rank fusion."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .config import Settings
from .textutil import STOPWORDS, content_terms, split_sentences, stem, tokenize

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


# ---------------------------------------------------------------- embedders
class Embedder:
    name = "base"

    def embed_docs(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


class FastEmbedder(Embedder):
    def __init__(self, settings: Settings):
        from fastembed import TextEmbedding

        self.name = settings.embed_model
        settings.model_cache.mkdir(parents=True, exist_ok=True)
        self.model = TextEmbedding(model_name=settings.embed_model, cache_dir=str(settings.model_cache))

    def embed_docs(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 384), dtype="float32")
        return _norm(np.array(list(self.model.embed(texts, batch_size=32)), dtype="float32"))

    def embed_query(self, text: str) -> np.ndarray:
        return _norm(np.array(list(self.model.embed([QUERY_PREFIX + text])), dtype="float32"))[0]


class HashEmbedder(Embedder):
    """Deterministic bag-of-words hashing embedder. Used by the tests so they need no model download."""

    name = "hash-256"
    DIM = 256

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.DIM, dtype="float32")
        for t in tokenize(text, drop_stop=True):
            h = int(hashlib.md5(t.encode()).hexdigest()[:8], 16)
            v[h % self.DIM] += 1.0
        return v

    def embed_docs(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.DIM), dtype="float32")
        return _norm(np.vstack([self._vec(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return _norm(self._vec(text)[None, :])[0]


def _norm(a: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(a, axis=-1, keepdims=True)
    return a / np.maximum(n, 1e-9)


_EMBEDDERS: dict[str, Embedder] = {}


def get_embedder(settings: Settings) -> Embedder:
    key = f"{settings.embedder}:{settings.embed_model}:{settings.model_cache}"
    if key not in _EMBEDDERS:
        _EMBEDDERS[key] = HashEmbedder() if settings.embedder == "hash" else FastEmbedder(settings)
    return _EMBEDDERS[key]


# ---------------------------------------------------------------- BM25
class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype="float32")
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df: Counter = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.tf), dtype="float32")
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, c in enumerate(self.tf):
                f = c.get(t)
                if f:
                    out[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / (self.avg or 1)))
        return out


def rrf(rankings: list[list[int]], k: int = 60) -> dict[int, float]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for r, i in enumerate(ranking):
            fused[i] = fused.get(i, 0.0) + 1.0 / (k + r + 1)
    return fused


# ---------------------------------------------------------------- index
class Reranker:
    """Cross-encoder (ms-marco MiniLM, ONNX via fastembed). Scores how well a passage answers the question."""

    def __init__(self, settings: Settings):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        settings.model_cache.mkdir(parents=True, exist_ok=True)
        self.model = TextCrossEncoder(settings.reranker, cache_dir=str(settings.model_cache))

    def score_docs(self, query: str, docs: list[str]) -> list[float]:
        return [float(x) for x in self.model.rerank(query, docs, batch_size=64)]


_RERANKERS: dict[str, Reranker] = {}


def get_reranker(settings: Settings) -> Reranker | None:
    if settings.reranker in ("", "none"):
        return None
    if settings.reranker not in _RERANKERS:
        _RERANKERS[settings.reranker] = Reranker(settings)
    return _RERANKERS[settings.reranker]


@dataclass
class Hit:
    chunk: dict
    score: float  # fused RRF score
    dense: float  # cosine similarity to the query
    bm25: float
    coverage: float  # share of query content terms present in the chunk (with its title/heading)
    rerank: float | None = None  # cross-encoder logit, filled in for the top hits when a reranker is enabled
    extra: dict = field(default_factory=dict)  # answerability features (oov, ent_missing, type_miss), see SiteIndex.gate_features


@dataclass
class SiteIndex:
    chunks: list[dict]
    embs: np.ndarray
    embedder: Embedder
    bm25: BM25 = field(init=False)
    terms: list[set[str]] = field(init=False)
    _vocab: set | None = field(default=None, init=False, repr=False)

    def __post_init__(self):
        docs = [self._doc_text(c) for c in self.chunks]
        self.bm25 = BM25([tokenize(d) for d in docs])
        self.terms = [content_terms(d) for d in docs]

    @staticmethod
    def _doc_text(c: dict) -> str:
        return f"{c['title']} {c['heading_path']} {c['text']}"

    def coverage(self, q_terms: set[str], i: int) -> float:
        """IDF-weighted share of the question's content terms found in chunk i.
        A term that appears nowhere on the site (e.g. 'implants') gets the maximum weight, so a question built
        around something the site never mentions scores low even when generic words ('dental') match."""
        if not q_terms:
            return 0.0
        n = len(self.chunks)
        oov = math.log(1 + n)
        w = {t: self.bm25.idf.get(t, oov) for t in q_terms}
        return sum(w[t] for t in q_terms if t in self.terms[i]) / sum(w.values())

    def vocab(self) -> set[str]:
        if self._vocab is None:
            v: set[str] = set()
            for ts in self.terms:
                v |= ts
            v |= {_fold(t) for t in v}
            self._vocab = v
        return self._vocab

    def gate_features(self, question: str, chunk_i_text: str) -> dict:
        """Entity-level answerability signals for the question against ONE candidate chunk (the best-ranked).

        oov          IDF-mass share of question terms that exist nowhere on the site (typo-tolerant: a term within
                     edit distance of a site word does not count). 'grafting', 'portland', 'ibuprofen'.
        ent_missing  1.0 if a capitalised name in the question ('Reyes', 'Portland') is absent from the chunk.
        type_miss    1.0 if the question asks for a price/number and the chunk has no $ amount / no digits.
        """
        return gate_features(question, chunk_i_text, self.vocab(), self.bm25.idf, len(self.chunks))

    def search(self, query: str, k: int = 5) -> list[Hit]:
        if not self.chunks:
            return []
        qv = self.embedder.embed_query(query)
        dense = self.embs @ qv
        bm = self.bm25.scores(tokenize(query, drop_stop=True))
        n = len(self.chunks)
        dense_rank = list(np.argsort(-dense)[: max(k * 4, 20)])
        bm_rank = [int(i) for i in np.argsort(-bm)[: max(k * 4, 20)] if bm[i] > 0]
        fused = rrf([[int(i) for i in dense_rank], bm_rank])
        order = sorted(fused, key=lambda i: -fused[i])[:k]
        q_terms = content_terms(query)
        hits = []
        for i in order:
            cov = self.coverage(q_terms, i)
            hits.append(Hit(self.chunks[i], fused[i], float(dense[i]), float(bm[i]), cov))
        return hits


def build_site_index(chunks: list[dict], embs: np.ndarray, embedder: Embedder) -> SiteIndex:
    return SiteIndex(chunks, embs, embedder)


_PRICE_Q = re.compile(r"\b(how much|price|prices|cost|costs|fee|fees|charge|charges|pay|afford)\b", re.I)
_PHONE_Q = re.compile(r"\b(phone|number|call|cell|mobile)\b", re.I)
_EMAIL_Q = re.compile(r"\b(e-?mail)\b", re.I)
_TITLES = {"dr", "mr", "mrs", "ms", "dds", "dmd"}


def _fold(t: str) -> str:
    """Spelling-insensitive key: 'x-rays' ~ 'xrays', 'price' ~ 'prices' (the light stemmer treats them differently)."""
    t = t.replace("-", "").replace("'", "")
    return t[:-1] if len(t) > 4 and t.endswith("e") else t


def gate_features(question: str, chunk_text: str, vocab: set[str], idf: dict[str, float], n_chunks: int) -> dict:
    import difflib

    q_terms = content_terms(question)
    oov_w = tot_w = 0.0
    big = math.log(1 + n_chunks)
    for t in q_terms:
        w = idf.get(t, big)
        tot_w += w
        if t in vocab or _fold(t) in vocab or t.isdigit() or t.startswith("$"):
            continue
        if len(t) >= 5 and difflib.get_close_matches(_fold(t), vocab, n=1, cutoff=0.82):
            continue  # probably a typo of a word the site uses
        oov_w += w
    # sentence-level coverage: does ONE sentence (with its heading as context) contain the question's terms?
    sc = 0.0
    if q_terms and tot_w:
        wq = {t: idf.get(t, big) for t in q_terms}
        for sent in split_sentences(chunk_text):
            st = content_terms(sent)
            st |= {_fold(x) for x in st}
            sc = max(sc, sum(w for t, w in wq.items() if t in st or _fold(t) in st) / tot_w)
    ctext = chunk_text.lower()
    cterms = content_terms(chunk_text)
    ent = 0.0
    for i, m in enumerate(re.finditer(r"[A-Za-z][A-Za-z'-]+", question)):
        w = m.group(0)
        if m.start() == 0 or not w[0].isupper() or w.lower() in _TITLES or w == "I" or w.isupper() and len(w) <= 3:
            continue
        if w.lower() in STOPWORDS:
            continue
        if stem(w.lower()) not in cterms and w.lower() not in ctext:
            ent = 1.0
    type_miss = 0.0
    if _PRICE_Q.search(question) and "$" not in chunk_text and "free" not in ctext:
        type_miss = 1.0
    elif _PHONE_Q.search(question) and not re.search(r"\d{3}[)\s.-]+\d{3}", chunk_text):
        type_miss = 1.0
    elif _EMAIL_Q.search(question) and "@" not in chunk_text:
        type_miss = 1.0
    return {"oov": oov_w / tot_w if tot_w else 0.0, "ent_missing": ent, "type_miss": type_miss, "scov": sc}


class SpanQA:
    """SQuAD2-style extractive QA model (tinyroberta-squad2, int8 ONNX) used only as an answerability check.

    It can say 'no span in this passage answers the question': score = best-span logit minus the no-answer logit.
    Positive: the passage contains an answer-shaped span. It never writes text shown to the visitor.
    """

    REPO = "onnx-community/tinyroberta-squad2-ONNX"

    def __init__(self, settings: Settings):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        settings.model_cache.mkdir(parents=True, exist_ok=True)
        cd = str(settings.model_cache)
        path = hf_hub_download(self.REPO, "onnx/model_int8.onnx", cache_dir=cd)
        self.tok = Tokenizer.from_file(hf_hub_download(self.REPO, "tokenizer.json", cache_dir=cd))
        self.tok.enable_truncation(max_length=512, strategy="only_second")
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
        self.names = {i.name for i in self.sess.get_inputs()}

    def margin(self, question: str, context: str) -> float:
        enc = self.tok.encode(question, context)
        ids = np.array([enc.ids], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        start, end = self.sess.run(None, {k: v for k, v in feed.items() if k in self.names})[:2]
        s, e = start[0], end[0]
        seq = np.array(enc.sequence_ids)
        ctx = np.where(seq == 1)[0]
        if len(ctx) == 0:
            return -20.0
        null = float(s[0] + e[0])
        sc, ec = s[ctx], e[ctx]
        best = -1e9
        for i in range(len(ctx)):
            j = slice(i, min(len(ctx), i + 30))
            best = max(best, float(sc[i] + ec[j].max()))
        return best - null


_SPANQA: dict[str, SpanQA] = {}


def get_spanqa(settings: Settings) -> SpanQA | None:
    if settings.reranker in ("", "none") or getattr(settings, "span_qa", "on") == "off":
        return None
    if "qa" not in _SPANQA:
        _SPANQA["qa"] = SpanQA(settings)
    return _SPANQA["qa"]
