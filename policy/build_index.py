"""Build the Policy index: sources.json documents -> policy/index/ (chunks, BM25 text, embeddings).

Run from this folder, venv active:

    python fetch_model.py           # once per machine, if models/ is empty
    python build_index.py           # about two minutes on a laptop CPU
    python build_index.py --no-embed   # BM25-only index (no model needed)

The output is plain files with relative names only (see policyrag/store.py), so the folder can be
committed and served from any machine. The run is deterministic: the same sources and model give
the same chunks and (to float16 rounding) the same vectors.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from policyrag import INDEX_FORMAT, embed
from policyrag.extract import CHUNK_MAX, CHUNK_TARGET, OVERLAP_MAX, chunk_topic, read_guide_pdf
from policyrag.store import Manifest, save

HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", type=Path, default=HERE / "sources.json")
    ap.add_argument("--out", type=Path, default=HERE / "index")
    ap.add_argument("--no-embed", action="store_true", help="BM25-only index (no embedding model needed)")
    args = ap.parse_args()

    spec = json.loads(args.sources.read_text(encoding="utf-8"))
    base = args.sources.parent
    chunks, sources = [], []
    for src in spec["sources"]:
        path = base / src["file"]
        if src.get("kind", "fannie_guide_pdf") != "fannie_guide_pdf":
            sys.exit(f"Unknown source kind {src['kind']!r} for {src['id']}; add an extractor in policyrag/extract.py")
        t = time.time()
        topics, pages = read_guide_pdf(path)
        mine = [c for topic in topics for c in chunk_topic(topic, src["id"], src["name"])]
        chunks += mine
        sources.append({"id": src["id"], "name": src["name"], "file": Path(src["file"]).name,
                        "published": src.get("published"), "sha256": sha256(path), "pages": pages,
                        "topics": len(topics), "chunks": len(mine)})
        print(f"{src['name']}: {pages} pages, {len(topics)} topics, {len(mine)} chunks ({time.time() - t:.1f} s)")

    vectors, emb_info = None, None
    if not args.no_embed:
        emb, why = embed.load()
        if emb is None:
            sys.exit(f"No embedding model: {why}. Run `python fetch_model.py` first, or build with --no-embed.")
        t = time.time()
        vectors = emb.embed_docs([c.indexed_text() for c in chunks])
        emb_info = {"model": emb.model_name, "dim": int(vectors.shape[1]), "query_prefix": emb.query_prefix,
                    "normalized": True, "dtype": "float16"}
        print(f"Embedded {len(chunks)} chunks with {emb.model_name} ({time.time() - t:.1f} s)")

    manifest = Manifest(format=INDEX_FORMAT, built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        sources=sources,
                        chunking={"target_chars": CHUNK_TARGET, "max_chars": CHUNK_MAX, "overlap_max_chars": OVERLAP_MAX,
                                  "unit": "topic (PDF bookmark), split into paragraphs"},
                        embedding=emb_info)
    save(args.out, chunks, vectors, manifest)
    size = sum(f.stat().st_size for f in args.out.iterdir()) / 1e6
    print(f"Wrote {args.out} ({len(chunks)} chunks, {size:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
