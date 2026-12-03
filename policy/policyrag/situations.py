"""A borrower's situation -> the guideline passages it raises (what the Policy agent cites).

Code, not an LLM, decides which topics apply: each rule has a plain condition on the case
(LTV over 80, a condo, a DTI over 45, ...), a query that describes the sentence a borrower
needs, and the topics it may cite. best_passage() then compares every verbatim excerpt
window (at most 600 characters) in those topics with the query, by embedding similarity
(BM25 term overlap without the model), and cites the closest. The topic list keeps a demo citation from drifting to an
unrelated topic; if a rebuilt index no longer has any of a rule's topics (the guide renumbered
them), the rule searches the whole source instead and the result says so (scoped = False).

Rules run in priority order; the first MAX_CITATIONS distinct topics win.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal, Optional

import numpy as np
from pydantic import BaseModel, Field

from .store import PolicyIndex
from .text import excerpt, expand_query, span, tokenize, windows

MAX_CITATIONS = 5
EXCERPT_CHARS = 600
PASSAGE_CANDIDATES = 4      # chunks whose windows compete for the excerpt when a rule's topics are missing
SCOPED_CHUNKS_MAX = 60      # with the topics present, every chunk of them competes (up to this many)
DTI_HIGH = 45.0              # SPEC M3: "DTI above 45 -> maximum DTI"
CLOSING_COST_SHARE = 0.03    # cash after the down payment below this share of the price -> reserves


class Situation(BaseModel):
    """What the Orchestrator knows about the case (all from mrn_shared Scenario / Derived)."""
    loan_type: Literal["conventional", "fha"] = "conventional"
    property_type: str = Field("single_family", description="mrn_shared PropertyType value")
    fannie_property_type: Literal["SF", "PU", "CO"] = "SF"
    ltv_pct: float
    cltv_pct: Optional[float] = None
    dti_pct: Optional[float] = None
    first_time_buyer: bool = True
    purchase_price: float
    cash_after_down_payment: float = 0
    units: int = 1


@dataclass(frozen=True)
class Rule:
    id: str
    why: str                                   # plain words for the borrower: why this passage is here
    when: Callable[[Situation], bool]
    query: str
    sections: tuple[str, ...]                  # topics it may cite
    source: str = "selling"
    # (start, end) phrases, verbatim from the guide, that mark the excerpt: the sentence with
    # `start` through the sentence with `end`. If the guide's wording changes and a phrase is
    # gone, the excerpt falls back to best_passage() (and the opt-in real-index test fails).
    anchor: Optional[tuple[str, Optional[str]]] = None


def _condo(s: Situation) -> bool:
    return s.fannie_property_type == "CO" or s.property_type in ("condo", "townhouse_condo")


RULES: tuple[Rule, ...] = (
    Rule("mortgage_insurance",
         "Your down payment is under 20% of the price, so the loan needs mortgage insurance.",
         lambda s: s.ltv_pct > 80,
         "the lender must obtain mortgage insurance for a conventional loan with an LTV ratio greater than 80%",
         ("B7-1-02", "B7-1-01"),
         anchor=("Unless the lender has provided another charter-compliant", "securitized by Fannie Mae.)")),
    Rule("condo_project",
         "You're buying a condo, so the lender also reviews the condo project.",
         _condo,
         "the lender must review the condo project and confirm it meets eligibility requirements before the loan",
         ("B4-2.1-01", "B4-2.1-03", "B4-2.2-01"),
         anchor=("Before delivering a loan secured by an individual unit in a project",
                 "distinct from the credit risk presented by individual borrowers")),
    Rule("pud_project",
         "The home is in a planned unit development (PUD), which has its own project rules.",
         lambda s: s.fannie_property_type == "PU" or s.property_type == "townhouse_pud",
         "for a project to qualify as a PUD unit owners must be members of the HOA and pay assessments",
         ("B4-2.3-01",),
         anchor=("For a project to qualify as a PUD", "Zoning is not a basis for classifying")),
    Rule("max_dti",
         "Your debt-to-income ratio is above 45%, close to the highest Fannie Mae allows.",
         lambda s: s.dti_pct is not None and s.dti_pct > DTI_HIGH,
         "the maximum debt-to-income ratio for manually underwritten loans and for loans underwritten through DU",
         ("B3-6-02",),
         anchor=("For manually underwritten loans, Fannie Mae's maximum total DTI", "maximum allowable DTI ratio is 50%")),
    Rule("homebuyer_education",
         "If every borrower is a first-time buyer, a homeownership education course is required for a "
         "HomeReady loan or a loan above 95% of the price.",
         lambda s: s.first_time_buyer,
         "when all borrowers are first-time homebuyers at least one borrower must complete homeownership education",
         ("B2-2-06",),
         anchor=("HomeReady purchase transactions when all occupying borrowers", "greater than 95%")),
    Rule("mortgage_insurance_ends",
         "Mortgage insurance doesn't last forever: this is when it can be cancelled or ends.",
         lambda s: s.ltv_pct > 80,
         "mortgage insurance terminates automatically when the principal balance reaches 78% of the original value, or the borrower can request cancellation",
         ("B-8.1-04",), source="servicing",
         anchor=("The applicable termination date is", "does not reach 78% before the mid-point")),
    Rule("reserves",
         "Little cash is left after the down payment; lenders may want reserves after closing.",
         lambda s: s.cash_after_down_payment < CLOSING_COST_SHARE * s.purchase_price,
         "reserves are liquid assets available to the borrower after the mortgage closes, measured in months of payments",
         ("B3-4.1-01",),
         anchor=("Liquid financial reserves are those", "using their financial assets")),
    Rule("subordinate_financing",
         "A second loan at purchase raises the combined loan-to-value (CLTV).",
         lambda s: s.cltv_pct is not None and s.cltv_pct > s.ltv_pct + 0.5,
         "subordinate financing is a second loan at purchase; the CLTV ratio includes it",
         ("B2-1.2-04", "B5-5.1-01"),
         anchor=("The lender must consider all subordinate liens secured by the subject property", None)),
    Rule("hardship_options",
         "With a high debt-to-income ratio, it helps to know the options if money gets tight later.",
         lambda s: s.dti_pct is not None and s.dti_pct > DTI_HIGH,
         "a forbearance plan reduces or suspends the borrower's mortgage payments during a hardship",
         ("D2-3.2-01",), source="servicing",
         anchor=("The borrower's monthly payment must be reduced or suspended during the forbearance", None)),
)

FHA_NOTE = ("Fannie Mae's guides cover conventional loans. FHA loans follow HUD's rules, which "
            "aren't in the Policy index, so no guideline passages are cited.")


class CitationOut(BaseModel):
    source: str                  # "Fannie Mae Selling Guide"
    source_id: str
    section: str                 # "B7-1-02, Mortgage Insurance Coverage Requirements"
    section_id: str
    title: str
    date: str
    page: int
    excerpt: str
    rule: str
    why: str
    scoped: bool = True          # False: the rule's topics weren't in the index; searched the whole guide
    anchored: bool = False       # True: the excerpt is the rule's anchored passage


class CiteResult(BaseModel):
    citations: list[CitationOut]
    rules_matched: list[str]
    note: Optional[str] = None


_WINDOW_VECS: dict[tuple[str, str], np.ndarray] = {}   # (model, window text) -> unit vector


def _window_vectors(embedder, texts: list[str]) -> np.ndarray:
    todo = [t for t in dict.fromkeys(texts) if (embedder.model_name, t) not in _WINDOW_VECS]
    if todo:
        for t, v in zip(todo, embedder.embed_docs(todo)):
            _WINDOW_VECS[(embedder.model_name, t)] = v
    return np.stack([_WINDOW_VECS[(embedder.model_name, t)] for t in texts])


def best_passage(index: PolicyIndex, chunks: list, query: str) -> tuple:
    """(chunk, excerpt): the excerpt window, among all the chunks' windows, closest to the query.

    With the embedding model: cosine similarity of each window to the query (the vectors judge
    meaning, so the rule's sentence wins over a heading list that merely repeats its words).
    BM25-only: the window sharing the most query terms. A window that stops at a colon (a
    lead-in to a list it doesn't include) ranks below every complete one. Ties go to the
    earlier chunk and window. Window vectors are cached (this path runs only when
    a rule has no anchor, or its anchor isn't found).
    """
    terms = set(tokenize(expand_query(query)))
    cands = [(c, w) for c in chunks for w in windows(c.text, EXCERPT_CHARS)]
    if not cands:
        return chunks[0], excerpt(chunks[0].text, terms, EXCERPT_CHARS)
    if index.embedder is not None:
        sims = _window_vectors(index.embedder, [w for _, w in cands]) @ index.embedder.embed_query(query)
        scores = [round(float(x), 6) for x in sims]
    else:
        scores = [len(set(tokenize(w)) & terms) for _, w in cands]
    best = max(range(len(cands)), key=lambda i: (not cands[i][1].endswith(":"), scores[i], -i))
    return cands[best]


def _rule_chunks(index: PolicyIndex, rule: Rule) -> list:
    return [index.chunks[i] for sid in rule.sections for i in index.sections.get(sid, [])
            if index.chunks[i].source_id == rule.source][:SCOPED_CHUNKS_MAX]


def cite(index: PolicyIndex, sit: Situation, max_citations: int = MAX_CITATIONS) -> CiteResult:
    if sit.loan_type == "fha":
        return CiteResult(citations=[], rules_matched=[], note=FHA_NOTE)
    matched = [r for r in RULES if r.when(sit)]
    out: list[CitationOut] = []
    seen: set[tuple[str, str]] = set()
    for rule in matched:
        if len(out) == max_citations:
            break
        chunks = _rule_chunks(index, rule)
        scoped = bool(chunks)
        if not scoped:   # the guide renumbered the rule's topics: search the whole source instead
            chunks = [h.chunk for h in index.search(rule.query, k=PASSAGE_CANDIDATES, sources=[rule.source],
                                                    one_per_section=False)]
        chunks = [c for c in chunks if (c.source_id, c.section_id) not in seen]
        if not chunks:
            continue
        found = None
        if rule.anchor and scoped:
            found = next(((c, t) for c in chunks if (t := span(c.text, *rule.anchor, limit=EXCERPT_CHARS))), None)
        c, text = found or best_passage(index, chunks, rule.query)
        seen.add((c.source_id, c.section_id))
        out.append(CitationOut(source=c.source, source_id=c.source_id, section=f"{c.section_id}, {c.title}",
                               section_id=c.section_id, title=c.title, date=c.date, page=c.page,
                               excerpt=text, rule=rule.id, why=rule.why, scoped=scoped,
                               anchored=found is not None))
    return CiteResult(citations=out, rules_matched=[r.id for r in matched])
