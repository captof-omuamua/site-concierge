"""Fit the v2 refusal gate: logistic regression of 'answerable' on six features.

    uv run python scripts/fit_refusal.py eval/questions.json eval/holdout.json eval/dev2.json [--cv]

Features (see answer.assess): cross-encoder logit/10, dense cosine, IDF coverage, oov mass, ent_missing, type_miss.
Prints the weights to paste into answer._V2 plus in-sample refusal rates at p=0.5. With --cv it also reports
leave-one-file-out numbers, which are the honest estimate of how the fit generalises. Never pass final_test.json.
"""
import json, sys
import numpy as np
from concierge.answer import Engine, _best
from concierge.config import Settings
from concierge.store import Store

FEATS = ["rerank", "dense", "cov", "oov", "ent_missing", "type_miss", "scov", "qa"]


def load(eng, f):
    X, y = [], []
    for q in json.load(open(f, encoding="utf-8"))["questions"]:
        hits = eng.retrieve("demo", q["question"])
        top = hits[:3]
        ex = _best(hits).extra
        rr = max(h.rerank for h in top)
        X.append([np.clip(rr, -12, 10) / 10, max(h.dense for h in top), max(h.coverage for h in top),
                  ex["oov"], ex["ent_missing"], ex["type_miss"], ex["scov"], np.clip(ex["qa"], -20, 15) / 10])
        y.append(int(q["answerable"]))
    return np.array(X), np.array(y)


def fit(X, y, l2=0.05, steps=20000):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w, b = np.zeros(X.shape[1]), 0.0
    # unanswerable and answerable errors weigh equally (class-balanced)
    sw = np.where(y == 1, 0.5 / (y == 1).sum(), 0.5 / (y == 0).sum()) * len(y)
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        g = (p - y) * sw
        w -= 0.05 * (Z.T @ g / len(y) + l2 * w)
        b -= 0.05 * g.mean()
    wr = w / sd
    return np.append(wr, b - (w * mu / sd).sum())


def rates(X, y, w):
    p = 1 / (1 + np.exp(-(X @ w[:-1] + w[-1])))
    ref = p < 0.5
    return (ref & (y == 0)).sum() / max(1, (y == 0).sum()), (ref & (y == 1)).sum() / max(1, (y == 1).sum())


if __name__ == "__main__":
    files = [a for a in sys.argv[1:] if not a.startswith("--")] or ["eval/questions.json"]
    assert not any("final_test" in f for f in files), "final_test.json must never be used for fitting"
    s = Settings.from_env()
    eng = Engine(s, Store(s.db_path))
    data = {f: load(eng, f) for f in files}
    X = np.vstack([d[0] for d in data.values()]); y = np.concatenate([d[1] for d in data.values()])
    w = fit(X, y)
    print("_V2 = (" + ", ".join(f"{v:.3f}" for v in w) + ")   # " + ", ".join(FEATS) + ", bias")
    cr, fr = rates(X, y, w)
    print(f"n={len(y)}  in-sample correct_refusal={cr:.3f}  false_refusal={fr:.3f}")
    if "--cv" in sys.argv:
        for f in files:
            Xtr = np.vstack([d[0] for g, d in data.items() if g != f]); ytr = np.concatenate([d[1] for g, d in data.items() if g != f])
            cr, fr = rates(*data[f], fit(Xtr, ytr))
            print(f"leave-out {f}: correct_refusal={cr:.3f} false_refusal={fr:.3f}")
