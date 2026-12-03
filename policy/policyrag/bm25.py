"""Okapi BM25 over tokenized chunks. Pure Python + numpy; rebuilt from the chunks at load time."""
from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

from .text import tokenize


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b, self.n = k1, b, len(docs)
        tokens = [tokenize(d) for d in docs]
        self.doc_len = np.array([len(t) for t in tokens], dtype=np.float32)
        self.avgdl = float(self.doc_len.mean()) if self.n else 0.0
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, toks in enumerate(tokens):
            for term, tf in Counter(toks).items():
                postings[term].append((i, tf))
        self.postings = {t: (np.array([i for i, _ in p], dtype=np.int32), np.array([tf for _, tf in p], dtype=np.float32))
                         for t, p in postings.items()}
        # BM25+ style floor keeps idf positive for very common terms
        self.idf = {t: math.log(1 + (self.n - len(p[0]) + 0.5) / (len(p[0]) + 0.5)) for t, p in self.postings.items()}

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(self.n, dtype=np.float32)
        norm = self.k1 * (1 - self.b + self.b * self.doc_len / (self.avgdl or 1))
        for term in set(tokenize(query)):
            if term not in self.postings:
                continue
            ids, tf = self.postings[term]
            out[ids] += self.idf[term] * tf * (self.k1 + 1) / (tf + norm[ids])
        return out
