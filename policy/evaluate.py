"""Retrieval accuracy on the gold set (eval/gold.jsonl): BM25 vs. embeddings vs. hybrid.

    python evaluate.py              # needs index/ and, for dense/hybrid, models/
    python evaluate.py --misses     # also list the questions each mode gets wrong

hit@1 / hit@5: share of questions whose top 1 / top 5 sections include an expected one.
MRR: mean of 1/rank of the first expected section (0 when it's not in the top 5).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from policyrag import embed
from policyrag.store import PolicyIndex

HERE = Path(__file__).resolve().parent


def run(index: PolicyIndex, gold: list[dict], mode: str, k: int = 5) -> dict:
    rows = []
    for g in gold:
        got = [h.chunk.section_id for h in index.search(g["q"], k=k, mode=mode)]
        rank = next((r for r, s in enumerate(got, 1) if s in g["expect"]), None)
        rows.append({**g, "got": got, "rank": rank})
    n = len(rows)
    out = {"mode": mode, "n": n,
           "hit@1": sum(r["rank"] == 1 for r in rows) / n,
           "hit@5": sum(r["rank"] is not None for r in rows) / n,
           "mrr": sum(1 / r["rank"] for r in rows if r["rank"]) / n, "rows": rows}
    for style in sorted({r["style"] for r in rows}):
        sub = [r for r in rows if r["style"] == style]
        out[f"hit@5 {style}"] = sum(r["rank"] is not None for r in sub) / len(sub)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, default=HERE / "eval" / "gold.jsonl")
    ap.add_argument("--index", type=Path, default=HERE / "index")
    ap.add_argument("--misses", action="store_true")
    args = ap.parse_args()

    gold = [json.loads(l) for l in args.gold.read_text(encoding="utf-8").splitlines() if l.strip()]
    emb, why = embed.load()
    index = PolicyIndex.load(args.index, emb)
    modes = ["bm25"] + (["dense", "hybrid"] if index.mode == "hybrid" else [])
    if index.mode != "hybrid":
        print(f"(dense and hybrid skipped: {index.mode_reason})")
    print(f"{len(gold)} questions\n\n| mode | hit@1 | hit@5 | MRR | hit@5 rule-style | hit@5 borrower-style |\n|---|---|---|---|---|---|")
    results = [run(index, gold, m) for m in modes]
    for r in results:
        print(f"| {r['mode']} | {r['hit@1']:.2f} | {r['hit@5']:.2f} | {r['mrr']:.2f} | "
              f"{r.get('hit@5 rule', 0):.2f} | {r.get('hit@5 borrower', 0):.2f} |")
    if args.misses:
        for r in results:
            print(f"\n{r['mode']} misses:")
            for row in r["rows"]:
                if row["rank"] != 1:
                    print(f"  [{row['rank'] or '-'}] {row['q']!r}: want {row['expect']}, got {row['got']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
