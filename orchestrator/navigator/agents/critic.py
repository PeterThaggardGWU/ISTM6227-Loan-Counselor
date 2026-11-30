"""Critic: checks each draft before anyone sees it. Rejected LLM drafts go back to the
Explainer with the fixes listed (they land in facts["fixes_required"]).

Checks (all deterministic, no LLM):
  - no approve / deny / guarantee language                       (whole report)
  - guideline passages are cited when the Policy agent found some
  - the "not a lending decision" disclaimer is present
  - LLM text only: every number appears in the facts (no invented figures)
  - LLM text only: every [n] citation exists
A later version can add an LLM review of tone and steering on top of these.
"""
from __future__ import annotations

import re

from mrn_shared import Report

from ._common import load_case

DECISION_LANGUAGE = re.compile(
    r"\b(you\s+(are|will\s+be|would\s+be)\s+(approved|denied|rejected)|you\s+(qualify|will\s+qualify)"
    r"|guarantee[ds]?)\b", re.I)
NUMBER = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?%?")
CITE = re.compile(r"\[(\d+)\]")
# Small counts and well-known thresholds the narrative may use without them being in the facts
# (e.g. "first 2 years", "30-year loan", "20% down", "90+ days").
DOMAIN_NUMBERS = {*range(0, 13), 15, 20, 24, 30, 80, 90, 100}


def _num(token: str) -> float:
    return float(token.strip("$%").replace(",", ""))


def _collect(obj, out: set) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(float(obj))
        if 0 < obj <= 1:
            out.add(float(obj) * 100)          # probabilities may be written as percentages
    elif isinstance(obj, str):
        for tok in NUMBER.findall(obj):
            out.add(_num(tok))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)


def unsupported_numbers(text: str, facts: dict) -> list[str]:
    """Numbers in `text` that don't match any number in the facts (allowing for rounding)."""
    allowed: set = {float(n) for n in DOMAIN_NUMBERS}
    _collect(facts, allowed)
    bad = []
    for tok in NUMBER.findall(CITE.sub("", text)):
        x = _num(tok)
        # Allow only rounding to a whole number (3372.04 -> $3,372; 44.0 -> 44%), nothing looser:
        # a relative tolerance would let "$9,999" pass for a $10,000 income.
        if not any(abs(x - v) <= 0.51 for v in allowed):
            bad.append(tok)
    return bad


def review(report: Report, policy_citation_count: int, facts: dict | None = None) -> list[str]:
    fixes = []
    if DECISION_LANGUAGE.search(report.markdown):
        fixes.append("Remove approve/deny, 'qualify' or guarantee language; the tool never makes a lending decision.")
    if policy_citation_count and not report.citations:
        fixes.append("Cite the guideline passages the Policy agent found.")
    if "not a lending decision" not in report.markdown:
        fixes.append("Add the 'not a lending decision' disclaimer.")
    if report.narrative:
        if facts is not None:
            bad = unsupported_numbers(report.narrative, facts)
            if bad:
                fixes.append(f"These numbers are not in FACTS; remove them or use the FACTS values: {', '.join(sorted(set(bad)))}.")
        refs = {int(n) for n in CITE.findall(report.narrative)}
        invalid = sorted(n for n in refs if not 1 <= n <= policy_citation_count)
        if invalid:
            fixes.append(f"Citation numbers {invalid} don't exist; cite only [1]..[{policy_citation_count}].")
    return fixes


def critic(state):
    case = load_case(state)
    scen = case.current()
    report = Report.model_validate(state["draft"])
    n_cites = len(scen.policy.citations) if scen.policy else 0
    fixes = review(report, n_cites, state.get("facts"))
    return {"critic": {"passed": not fixes, "fixes": fixes, "generated_by": report.generated_by},
            "revisions": state.get("revisions", 0) + (1 if fixes else 0)}
