from __future__ import annotations

import re

STOPWORDS = frozenset(
    """a an and are as at be but by can could do does for from had has have how i if in into is it its
    me my of on or our so than that the their them then there these they this to us was we were what when
    where which who whom why will with would you your yours about any get there here also just much many
    like want need please tell know""".split()
)

_TOKEN = re.compile(r"[a-z0-9$%]+(?:[-'][a-z0-9]+)*")


def stem(w: str) -> str:
    """Very light suffix stripping; enough to match 'cleanings' to 'cleaning'."""
    for suf in ("ings", "ing", "ies", "es", "s", "ed"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def tokenize(text: str, *, drop_stop: bool = False) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    if drop_stop:
        toks = [t for t in toks if t not in STOPWORDS]
    return [stem(t) for t in toks]


def content_terms(text: str) -> set[str]:
    return {t for t in tokenize(text, drop_stop=True) if len(t) > 1}


_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9$\"'(])")


def split_sentences(text: str) -> list[str]:
    out: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        out.extend(s.strip() for s in _SENT.split(line) if s.strip())
    return out


def normalize_question(q: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", q.lower())).strip()
