"""Download the embedding model into policy/models/ (once per machine; needs internet once).

    python fetch_model.py

After this the Policy service and build_index.py load the model from disk only. Without it the
service still runs, BM25-only, and /health says so. To set up a machine with no internet, copy
the models/ folder from a machine that ran this script.
"""
from __future__ import annotations

from policyrag import embed


def main() -> int:
    print(f"Fetching {embed.MODEL_NAME} into {embed.MODELS_DIR} ...")
    emb = embed.fetch()
    v = emb.embed_query("When can mortgage insurance be cancelled?")
    print(f"OK: {emb.model_name} loads offline ({v.shape[0]} dimensions).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
