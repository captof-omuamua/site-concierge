import numpy as np

from concierge.chunking import chunk_html
from concierge.retrieval import BM25, HashEmbedder, build_site_index, rrf
from concierge.textutil import tokenize
from conftest import PAGES


def test_bm25_ranks_exact_term_first():
    docs = [tokenize(t) for t in ["sourdough loaf costs eight dollars", "we close on sunday", "birthday cakes need notice"]]
    bm = BM25(docs)
    assert int(np.argmax(bm.scores(tokenize("sunday closing")))) == 1


def test_rrf_prefers_items_ranked_well_in_both_lists():
    fused = rrf([[1, 2, 3], [3, 1, 2]])
    assert max(fused, key=fused.get) == 1


def _index():
    chunks = []
    for p in ("/", "/menu", "/hours"):
        chunks += [{"url": c.url, "title": c.title, "heading_path": c.heading_path, "text": c.text} for c in chunk_html(f"https://bakery.example{p}", PAGES[p])[1]]
    emb = HashEmbedder()
    return build_site_index(chunks, emb.embed_docs([f"{c['title']} {c['heading_path']} {c['text']}" for c in chunks]), emb)


def test_hybrid_search_finds_right_page():
    idx = _index()
    assert idx.search("when are you open on sunday", 3)[0].chunk["url"].endswith("/hours")
    assert idx.search("how much is a custom birthday cake", 3)[0].chunk["url"].endswith("/menu")


def test_coverage_is_low_for_terms_missing_from_site():
    idx = _index()
    covered = idx.search("sourdough loaf price", 1)[0].coverage
    missing = idx.search("do you sell pizza", 1)[0].coverage
    assert covered > missing


def test_index_persists_and_reloads(engine, settings):
    from concierge.answer import Engine
    from concierge.store import Store
    import sqlite3

    # a second engine over the same SQLite file sees the stored chunks and embeddings
    path = settings.data_dir / "persist.sqlite"
    e1 = Engine(settings, Store(path), embedder=HashEmbedder())
    chunks = chunk_html("https://bakery.example/hours", PAGES["/hours"])[1]
    e1.reindex("b", chunks)
    e1.store.db.close()
    e2 = Engine(settings, Store(path), embedder=HashEmbedder())
    assert e2.store.chunk_count("b") == len(chunks)
    assert e2.retrieve("b", "closed on monday")[0].chunk["url"].endswith("/hours")
