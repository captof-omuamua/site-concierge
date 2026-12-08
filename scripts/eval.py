"""Evaluate retrieval, answers and refusals on the demo site.

    uv run python scripts/eval.py --backend extractive
    uv run python scripts/eval.py --backend local --spawn-llama
    uv run python scripts/eval.py --backend anthropic            # needs ANTHROPIC_API_KEY

Latency is measured in-process around Engine.answer (retrieval + answering, no HTTP overhead), after one
warm-up question. Results are written to eval/results_<name>_<backend>.json.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

from concierge.answer import Engine
from concierge.config import ROOT, Settings
from concierge.store import Store


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def spawn_llama(settings: Settings, port: int) -> subprocess.Popen:
    binary = os.environ.get("LLAMA_SERVER_BIN") or shutil.which("llama-server")
    model = os.environ.get("LLAMA_MODEL")
    if not binary or not model:
        sys.exit("set LLAMA_SERVER_BIN and LLAMA_MODEL (see .env.example) to use --spawn-llama")
    cmd = [binary, "-m", model, "--port", str(port), "-c", "4096", "-ngl", os.environ.get("LLAMA_GPU_LAYERS", "99"), "--no-webui"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(1)
    proc.kill()
    sys.exit("llama-server did not become healthy in 120 s")


def gpu_info() -> str:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used", "--format=csv,noheader"], capture_output=True, text=True, timeout=10)
        return out.stdout.strip()
    except Exception:
        return "n/a"


def run(engine: Engine, questions: list[dict], site: str, backend: str) -> dict:
    engine.answer(site, "What are your opening hours?", backend=backend)  # warm-up (model load, caches)
    rows = []
    for q in questions:
        hits = engine.retrieve(site, q["question"])
        ans = engine.answer(site, q["question"], backend=backend)
        row = {"id": q["id"], "question": q["question"], "answerable": q["answerable"], "refused": ans.refused,
               "latency_ms": round(ans.latency_ms, 1), "confidence": round(ans.confidence, 3), "answer": ans.text,
               "backend_used": ans.backend, "sources": [s.url for s in ans.sources]}
        if q["answerable"]:
            urls = [h.chunk["url"] for h in hits]
            gold = q["gold_url"]
            row["gold_url"] = gold
            row["hit1"] = bool(urls) and urls[0].endswith(gold)
            row["hit3"] = any(u.endswith(gold) for u in urls[:3])
            row["has_fact"] = (not ans.refused) and any(f.lower() in ans.text.lower() for f in q["facts"])
            row["cites_gold"] = (not ans.refused) and any(u.endswith(gold) for u in row["sources"])
        rows.append(row)
    A = [r for r in rows if r["answerable"]]
    U = [r for r in rows if not r["answerable"]]
    lat = [r["latency_ms"] for r in rows]
    mean = lambda xs: round(100 * sum(xs) / len(xs), 1) if xs else None
    return {
        "n_answerable": len(A), "n_unanswerable": len(U),
        "hit@1": mean([r["hit1"] for r in A]), "hit@3": mean([r["hit3"] for r in A]),
        "answer_has_fact": mean([r["has_fact"] for r in A]),
        "cites_gold_page": mean([r["cites_gold"] for r in A]),
        "correct_refusal": mean([r["refused"] for r in U]),
        "false_refusal": mean([r["refused"] for r in A]),
        "latency_p50_ms": round(statistics.median(lat), 1), "latency_p95_ms": round(pct(lat, 0.95), 1),
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="extractive", choices=["extractive", "local", "anthropic"])
    ap.add_argument("--questions", nargs="+", default=["eval/questions.json"])
    ap.add_argument("--name", default=None, help="label for the result file (default: question file stem)")
    ap.add_argument("--site", default="demo")
    ap.add_argument("--gate", default="v2", choices=["v1", "v2"], help="refusal gate version (v1 = the original three-signal gate)")
    ap.add_argument("--spawn-llama", action="store_true", help="start llama-server for the local backend, stop it afterwards")
    ap.add_argument("--llama-port", type=int, default=8081)
    args = ap.parse_args()

    import concierge.answer as answer_mod
    answer_mod.GATE_VERSION = args.gate
    settings = Settings.from_env()
    if args.backend == "anthropic" and not settings.anthropic_key:
        sys.exit("ANTHROPIC_API_KEY is not set; skipping the anthropic backend")
    proc = None
    if args.backend == "local":
        settings.llama_url = f"http://127.0.0.1:{args.llama_port}"
        if args.spawn_llama:
            proc = spawn_llama(settings, args.llama_port)
    engine = Engine(settings, Store(settings.db_path))
    try:
        for qfile in args.questions:
            qs = json.loads((ROOT / qfile).read_text(encoding="utf-8"))["questions"]
            name = args.name or Path(qfile).stem
            res = run(engine, qs, args.site, args.backend)
            res["meta"] = {
                "backend": args.backend, "questions_file": qfile, "date": time.strftime("%Y-%m-%d"),
                "machine": platform.platform(), "gpu": gpu_info() if args.backend == "local" else "not used",
                "gate": args.gate, "embed_model": settings.embed_model, "dense_lo": settings.dense_lo, "dense_hi": settings.dense_hi,
                "coverage_min": settings.coverage_min, "model": {"anthropic": settings.anthropic_model, "local": os.environ.get("LLAMA_MODEL", "local").replace("\\", "/").split("/")[-1], "extractive": "none"}[args.backend],
                "command": "uv run python scripts/eval.py " + " ".join(sys.argv[1:]),
            }
            out = ROOT / "eval" / f"results_{name}_{args.backend}.json"
            out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
            summary = {k: v for k, v in res.items() if k not in ("rows", "meta")}
            print(f"\n== {name} / {args.backend} -> {out.relative_to(ROOT)}")
            print(json.dumps(summary, indent=1))
            for r in res["rows"]:
                bad = (r["answerable"] and (r["refused"] or not r["has_fact"])) or (not r["answerable"] and not r["refused"])
                if bad:
                    print(f"  MISS {r['id']} {'(answerable)' if r['answerable'] else '(unanswerable)'} {r['question']!r} -> {r['answer'][:100]!r}")
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    main()
