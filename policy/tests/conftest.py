"""A tiny fixture index (hand-written passages in the guides' shape) and a fake embedder.

Tests never read the PDFs, the real index or the embedding model, and make no network calls.
"""
import hashlib
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from policyrag import INDEX_FORMAT  # noqa: E402
from policyrag.store import Chunk, Manifest, PolicyIndex, save  # noqa: E402

SG, SV = "Fannie Mae Selling Guide", "Fannie Mae Servicing Guide"


def _c(src, sid, title, n, text, page=100):
    name = SG if src == "selling" else SV
    return Chunk(id=f"{src}:{sid}#{n}", source_id=src, source=name, section_id=sid, title=title,
                 date="2025-01-01", page=page, text=text)


CHUNKS = [
    _c("selling", "B7-1-01", "Provision of Mortgage Insurance", 0,
       "General Requirements\nLenders must obtain a primary mortgage insurance policy for a conventional first "
       "mortgage loan that has an LTV ratio greater than 80%. Mortgage insurance protects the lender."),
    _c("selling", "B7-1-02", "Mortgage Insurance Coverage Requirements", 0,
       "Coverage Requirements\nThe required mortgage insurance coverage depends on the LTV ratio and the loan term. "
       "Higher LTV ratios require more coverage."),
    _c("selling", "B4-2.1-01", "General Information on Project Standards", 0,
       "Lenders must review condo projects for project eligibility. A condo project review is required "
       "for units in condo projects."),
    _c("selling", "B4-2.3-01", "Eligibility Requirements for Units in PUD Projects", 0,
       "PUD Project Requirements\nFor a project to qualify as a PUD, each unit owner's membership in the HOA "
       "must be automatic. Lenders must determine that the PUD project meets the requirements."),
    _c("selling", "B3-6-02", "Debt-to-Income Ratios", 0,
       "Maximum DTI Ratios\nFor manually underwritten loans, the maximum total DTI ratio is 36% of stable "
       "monthly income. For loan casefiles underwritten through DU, the maximum allowable DTI ratio is 50%."),
    _c("selling", "B2-2-06", "Homeownership Education and Housing Counseling", 0,
       "When all borrowers are first-time homebuyers, at least one borrower must complete homeownership "
       "education. Housing counseling from a HUD-approved agency may be used instead."),
    _c("selling", "B3-4.1-01", "Minimum Reserve Requirements", 0,
       "Liquid financial reserves are assets available to a borrower after the mortgage closes. "
       "Minimum reserve requirements depend on the transaction."),
    _c("selling", "B2-1.2-04", "Subordinate Financing", 0,
       "Subordinate financing is any loan secured by the property that is subordinate to the first mortgage. "
       "The CLTV ratio includes the subordinate financing."),
    _c("selling", "B3-4.3-04", "Personal Gifts", 0,
       "A gift from a relative can be used for the down payment, closing costs or reserves. The donor "
       "must sign a gift letter."),
    _c("servicing", "B-8.1-04", "Termination of Conventional Mortgage Insurance", 0,
       "Automatic Termination of Conventional Mortgage Insurance\nThe servicer must terminate mortgage "
       "insurance automatically when the loan reaches the scheduled termination date and payments are current. "
       "A borrower may request termination when the LTV ratio falls to 80%."),
    _c("servicing", "D2-3.2-01", "Forbearance Plan", 0,
       "A forbearance plan reduces or suspends the borrower's payments for a period when the borrower "
       "has a hardship."),
    _c("servicing", "B-1-01", "Administering an Escrow Account and Paying Expenses", 0,
       "The servicer must use the escrow account to pay property taxes and insurance premiums."),
]

SOURCES = [{"id": "selling", "name": SG, "file": "fixture.pdf", "published": "2026-11-04", "sha256": "0" * 64,
            "pages": 1, "topics": 9, "chunks": 9},
           {"id": "servicing", "name": SV, "file": "fixture2.pdf", "published": "2026-10-14", "sha256": "1" * 64,
            "pages": 1, "topics": 3, "chunks": 3}]


class FakeEmbedder:
    """Deterministic bag-of-words hashing: shares words -> similar vectors. Knows one synonym."""
    model_name = "fake/bow-64"
    query_prefix = ""

    def _vec(self, text):
        v = np.zeros(64, dtype=np.float32)
        for w in re.findall(r"[a-z]+", text.lower().replace("relative", "parent")):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
        return v / max(np.linalg.norm(v), 1e-12)

    def embed_docs(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)


def _manifest(embedding):
    return Manifest(format=INDEX_FORMAT, built_at="2026-12-02T00:00:00+00:00", sources=SOURCES,
                    chunking={"target_chars": 1200}, embedding=embedding)


@pytest.fixture(scope="session")
def bm25_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("index_bm25")
    save(d, CHUNKS, None, _manifest(None))
    return d


@pytest.fixture(scope="session")
def hybrid_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("index_hybrid")
    emb = FakeEmbedder()
    save(d, CHUNKS, emb.embed_docs([c.indexed_text() for c in CHUNKS]),
         _manifest({"model": emb.model_name, "dim": 64, "query_prefix": ""}))
    return d


@pytest.fixture
def bm25_index(bm25_dir):
    return PolicyIndex.load(bm25_dir)


@pytest.fixture
def hybrid_index(hybrid_dir):
    return PolicyIndex.load(hybrid_dir, FakeEmbedder())
