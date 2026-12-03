"""
Policy service — cited guideline passages for a borrower's situation.
Mortgage Readiness Navigator · ISTM 6227

Hybrid retrieval (BM25 + local embeddings) over the Fannie Mae Selling and Servicing Guides,
indexed by build_index.py into index/. No network at query time: the embedding model is read
from models/ (fetch_model.py); without it, search runs BM25-only and /health says so.

Endpoints:
  GET  /health   index provenance (sources, hashes, build time), search mode
  POST /cite     a borrower's situation -> up to 5 cited passages (what the Policy agent uses)
  POST /search   free-text question -> ranked passages
  GET  /docs     Swagger UI

Run from this folder:  python main.py      (port 8002; POLICY_PORT to change)
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel, Field

from policyrag import embed
from policyrag.situations import CiteResult, Situation, cite
from policyrag.store import PolicyIndex
from policyrag.text import excerpt, expand_query, tokenize

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
HERE = Path(__file__).resolve().parent
INDEX_DIR = Path(os.environ.get("POLICY_INDEX") or HERE / "index")

_embedder, _embed_why = embed.load()
INDEX = PolicyIndex.load(INDEX_DIR, _embedder)

app = FastAPI(title="MRN Policy service", version="1.0",
              description="Cited Fannie Mae guideline passages for a borrower's situation.")


@app.get("/health")
def health() -> dict:
    m = INDEX.manifest
    return {
        "status": "ok",
        "mode": INDEX.mode,                         # "hybrid" or "bm25"
        "mode_reason": INDEX.mode_reason or None,   # why it's BM25-only, if it is
        "chunks": m.chunks,
        "built_at": m.built_at,
        "embedding_model": (m.embedding or {}).get("model"),
        "sources": [{k: s[k] for k in ("id", "name", "file", "published", "pages", "topics", "sha256")}
                    for s in m.sources],
    }


@app.post("/cite", response_model=CiteResult)
def cite_endpoint(situation: Situation) -> CiteResult:
    return cite(INDEX, situation)


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    k: int = Field(5, ge=1, le=20)
    sources: Optional[list[str]] = Field(None, description="source ids, e.g. ['selling']; None = all")


class SearchHit(BaseModel):
    source: str
    section: str
    section_id: str
    date: str
    page: int
    excerpt: str
    score: float
    bm25_rank: Optional[int] = None
    dense_rank: Optional[int] = None


@app.post("/search", response_model=list[SearchHit])
def search_endpoint(req: SearchRequest) -> list[SearchHit]:
    terms = set(tokenize(expand_query(req.query)))
    return [SearchHit(source=h.chunk.source, section=f"{h.chunk.section_id}, {h.chunk.title}",
                      section_id=h.chunk.section_id, date=h.chunk.date, page=h.chunk.page,
                      excerpt=excerpt(h.chunk.text, terms), score=h.score,
                      bm25_rank=h.bm25_rank, dense_rank=h.dense_rank)
            for h in INDEX.search(req.query, k=req.k, sources=req.sources)]


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("POLICY_HOST", "127.0.0.1"), port=int(os.environ.get("POLICY_PORT", "8002")))
