"""The index on disk, and hybrid search over it.

policy/index/ holds three plain files, with no absolute paths, database or pickles, so the folder
can be committed and copied to any machine:

  manifest.json       format version, build time, each source (file name, SHA-256, pages, topics),
                      chunking settings, and the embedding model (name, dimension) or null
  chunks.jsonl.gz     one JSON object per chunk (store.Chunk), in a fixed order; gzip with no
                      timestamp, so the same build gives the same bytes
  vectors.npy         float16 [chunks x dim], L2-normalized; absent for a BM25-only build

Search fuses two rankings by reciprocal rank (RRF, k=60): BM25 over the chunk text with its
topic ID and title, and cosine similarity of embeddings. If the embedding model is missing or
differs from the one the index was built with, search is BM25-only and says so (mode).
"""
from __future__ import annotations

import gzip
import io
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from . import INDEX_FORMAT
from .bm25 import BM25
from .text import expand_query

log = logging.getLogger(__name__)

RRF_K = 60
CANDIDATES = 50          # from each ranking, before fusion
# Weight of each ranking in the fusion. Embeddings carry more: on the gold set (eval/gold.jsonl)
# they beat BM25 on borrower-worded questions, while BM25 adds exact terms and topic IDs.
WEIGHTS = {"bm25": 0.5, "dense": 1.0}
# A topic ID in the query ("B3-6-02", "B-8.1-04") puts that topic first: neither ranking finds IDs reliably.
TOPIC_ID = re.compile(r"\b[A-F]\d*-[\d.]+-\d{2}\b")


@dataclass
class Chunk:
    id: str                 # "<source_id>:<section_id>#<n>"
    source_id: str          # "selling", "servicing" (policy/sources.json)
    source: str             # "Fannie Mae Selling Guide"
    section_id: str         # "B3-6-02"
    title: str              # "Debt-to-Income Ratios"
    date: str               # topic date, ISO
    page: int               # 1-based PDF page the chunk starts on
    text: str

    def indexed_text(self) -> str:
        """What BM25 and the embedding model see: the topic ID and title, then the text."""
        return f"{self.section_id} {self.title}\n{self.text}"


@dataclass
class Hit:
    chunk: Chunk
    score: float                       # fused RRF score (or BM25 score when mode is bm25)
    bm25_rank: Optional[int] = None    # 1-based; None = not in BM25's top candidates
    dense_rank: Optional[int] = None


@dataclass
class Manifest:
    format: int
    built_at: str
    sources: list[dict]
    chunking: dict
    embedding: Optional[dict]          # {"model": ..., "dim": ..., "query_prefix": ...} or None
    chunks: int = 0
    extra: dict = field(default_factory=dict)


# ── Writing ───────────────────────────────────────────────────────────────────

def save(index_dir: Path, chunks: list[Chunk], vectors: Optional[np.ndarray], manifest: Manifest) -> None:
    index_dir.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, filename="") as gz:
        for c in chunks:
            gz.write((json.dumps(asdict(c), ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    (index_dir / "chunks.jsonl.gz").write_bytes(buf.getvalue())
    vec_path = index_dir / "vectors.npy"
    if vectors is not None:
        np.save(vec_path, vectors.astype(np.float16))
    elif vec_path.exists():
        vec_path.unlink()
    manifest.chunks = len(chunks)
    (index_dir / "manifest.json").write_text(json.dumps(asdict(manifest), indent=2) + "\n", encoding="utf-8")


# ── Reading and searching ─────────────────────────────────────────────────────

class PolicyIndex:
    def __init__(self, chunks: list[Chunk], manifest: Manifest, vectors: Optional[np.ndarray] = None,
                 embedder=None):
        self.chunks, self.manifest = chunks, manifest
        self.bm25 = BM25([c.indexed_text() for c in chunks])
        self.vectors = None if vectors is None else vectors.astype(np.float32)
        self.embedder = None
        self.mode_reason = ""
        if self.vectors is None:
            self.mode_reason = "the index was built without embeddings"
        elif embedder is None:
            self.mode_reason = "the embedding model isn't installed (run fetch_model.py)"
        elif not manifest.embedding or embedder.model_name != manifest.embedding.get("model"):
            self.mode_reason = (f"the embedding model ({embedder.model_name}) differs from the index's "
                                f"({(manifest.embedding or {}).get('model')}); rebuild the index")
        else:
            self.embedder = embedder
        if self.embedder is None:
            log.warning("Policy search is BM25-only: %s", self.mode_reason)
        self.sections: dict[str, list[int]] = {}       # topic ID -> chunk positions, in document order
        for i, c in enumerate(chunks):
            self.sections.setdefault(c.section_id, []).append(i)

    @property
    def mode(self) -> str:
        return "hybrid" if self.embedder is not None else "bm25"

    @classmethod
    def load(cls, index_dir: Path, embedder=None) -> "PolicyIndex":
        manifest = Manifest(**json.loads((index_dir / "manifest.json").read_text(encoding="utf-8")))
        if manifest.format != INDEX_FORMAT:
            raise ValueError(f"Index format {manifest.format} in {index_dir}; this code reads format "
                             f"{INDEX_FORMAT}. Rebuild it with build_index.py.")
        with gzip.open(index_dir / "chunks.jsonl.gz", "rt", encoding="utf-8") as f:
            chunks = [Chunk(**json.loads(line)) for line in f]
        vec_path = index_dir / "vectors.npy"
        vectors = np.load(vec_path) if vec_path.exists() else None
        if vectors is not None and len(vectors) != len(chunks):
            raise ValueError(f"{vec_path} has {len(vectors)} rows for {len(chunks)} chunks; rebuild the index.")
        return cls(chunks, manifest, vectors, embedder)

    def search(self, query: str, k: int = 5, sources: Optional[Iterable[str]] = None,
               one_per_section: bool = True, mode: Optional[str] = None,
               sections: Optional[Iterable[str]] = None, weights: Optional[dict] = None,
               expand: bool = True) -> list[Hit]:
        """Best k chunks for the query. sources: source_ids to keep (None = all).
        one_per_section keeps only the best chunk of each topic. mode: force "bm25" or "dense".
        sections: topic IDs to search within (None = all). expand: add glossary terms (text.expand)."""
        allowed = None if sources is None else set(sources)
        scope = None if sections is None else set(sections)
        keep = np.array([(allowed is None or c.source_id in allowed) and (scope is None or c.section_id in scope)
                         for c in self.chunks], dtype=bool)
        weights = weights or WEIGHTS
        named = [sid for sid in TOPIC_ID.findall(query) if sid in self.sections]
        if expand:
            query = expand_query(query)

        use_bm25 = mode in (None, "hybrid", "bm25")
        use_dense = mode in (None, "hybrid", "dense") and self.embedder is not None
        if mode == "dense" and self.embedder is None:
            raise ValueError(f"Dense search unavailable: {self.mode_reason}")

        rankings: dict[str, dict[int, int]] = {}
        raw: dict[int, float] = {}
        if use_bm25:
            s = self.bm25.scores(query)
            s[~keep] = -1
            order = [int(i) for i in np.argsort(-s, kind="stable")[:CANDIDATES] if s[i] > 0]
            rankings["bm25"] = {i: r for r, i in enumerate(order, 1)}
            raw.update({i: float(s[i]) for i in order})
        if use_dense:
            q = self.embedder.embed_query(query)
            s = self.vectors @ q
            s[~keep] = -2
            order = [int(i) for i in np.argsort(-s, kind="stable")[:CANDIDATES] if keep[i]]
            rankings["dense"] = {i: r for r, i in enumerate(order, 1)}
            if not use_bm25:
                raw.update({i: float(s[i]) for i in order})

        if len(rankings) == 1:
            ranked = sorted(raw, key=lambda i: (-raw[i], i))
            score = raw
        else:
            ids = set().union(*rankings.values())
            score = {i: sum(weights[name] / (RRF_K + r[i]) for name, r in rankings.items() if i in r) for i in ids}
            ranked = sorted(ids, key=lambda i: (-score[i], i))

        if named:
            pos = {i: r for r, i in enumerate(ranked)}
            first = [min((i for i in self.sections[sid] if keep[i]), key=lambda i: pos.get(i, len(pos) + i), default=None)
                     for sid in named]
            first = [i for i in first if i is not None]
            ranked = first + [i for i in ranked if i not in first]
            score = {**{i: 0.0 for i in first}, **score}

        hits, seen = [], set()
        for i in ranked:
            c = self.chunks[i]
            if one_per_section and (c.source_id, c.section_id) in seen:
                continue
            seen.add((c.source_id, c.section_id))
            hits.append(Hit(chunk=c, score=round(score[i], 6),
                            bm25_rank=rankings.get("bm25", {}).get(i), dense_rank=rankings.get("dense", {}).get(i)))
            if len(hits) == k:
                break
        return hits
