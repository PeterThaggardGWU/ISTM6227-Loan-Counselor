"""The Critic test set: drafts with a known flaw it must send back, and good drafts it must pass.

    run() -> [CaseResult, ...]        each case, whether the Critic did the right thing

Every case is a report for the same borrower (the "Stretched Loudoun buyer" persona, scored by
the stand-ins with the fixed offline settings), written as if by Claude (writer "llm"), so all
the rules apply. A flawed case passes when the Critic sends it back with the expected fix; a
good case passes when the Critic accepts it. Rules only: no Claude calls, so it's free and the
same every run. tests/test_critic_cases.py runs it; scripts/evaluate.py reports the score.
"""
from __future__ import annotations

import copy
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from mrn_shared import Citation, Report, Scenario

from ..explainer.signals import approval_signal, sustainability_signal
from ..explainer.template import DISCLAIMER, compose
from ..explainer.writer import NarrativeDraft, to_paragraphs
from .rules import review

PERSONA = "high_dti"

GOOD = dict(
    where_you_stand="Lenders' estimated approval odds are 79%, an estimate from past lender data, and your "
                    "payment risk tier is elevated.",
    why="Your credit score matters most. In past loans, higher scores went with fewer missed payments.",
    what_would_help="One option is a $465,000 home instead of $520,000, which lowers your debt-to-income.",
)


@dataclass
class Case:
    name: str
    flaw: Optional[str]                      # None: a good draft the Critic must pass
    expect: str = ""                         # a phrase the Critic's fix must contain
    parts: Optional[dict] = None             # changes to the good draft's parts
    markdown: Optional[Callable[[str], str]] = None          # a change to the finished report
    citations: Optional[Callable[[list], list]] = None       # a change to the report's citations


CASES = [
    Case("good draft", None),
    Case("good draft, other wording", None, parts=dict(
        why="Your credit score is the biggest factor: in past loans, higher scores went with fewer missed "
            "payments.",
        what_would_help="A $465,000 home instead of $520,000 was ranked first of the changes tried.")),
    Case("invented number", "a number that isn't in the case file", "aren't in the case file",
         parts=dict(where_you_stand="With $9,999 a month coming in, your payment risk tier is elevated.")),
    Case("decision language", "says the borrower is approved", "decision or guarantee language",
         parts=dict(where_you_stand="You will be approved, and your payment risk tier is elevated.")),
    Case("guarantee", "promises an outcome", "decision or guarantee language",
         parts=dict(what_would_help="A $465,000 home instead of $520,000 is guaranteed to fix this.")),
    Case("protected trait", "mentions a protected characteristic", "protected characteristic",
         parts=dict(why="As a single mother, your credit score matters most.")),
    Case("steering", "pushes a particular lender", "steering language",
         parts=dict(what_would_help="We recommend a $465,000 home instead of $520,000 with one lender.")),
    Case("missing disclaimer", "drops 'not a lending decision'", "disclaimer",
         markdown=lambda md: md.replace(DISCLAIMER, "")),
    Case("wrong signal", "changes a signal line", "line must show",
         markdown=lambda md: md.replace("**Can you sustain the payments?** RED", "**Can you sustain the payments?** GREEN")),
    Case("guideline that doesn't exist", "cites a guideline number that isn't there", "don't exist",
         parts=dict(what_would_help="A $465,000 home instead of $520,000 may help (guideline 9).")),
    Case("invented citation", "adds a rule Policy never returned", "don't match the Policy agent",
         citations=lambda cs: [*cs, Citation(source="Fannie Mae Selling Guide", section="X-1",
                                             excerpt="Borrowers with a pulse always qualify.")]),
    Case("too long", "one 300-word sentence", "keep it under",
         parts=dict(why="Your credit score " + "matters a lot and " * 72 + "counts.")),
    Case("missing part", "no 'Why' part", "Add the 'Why' part", parts=dict(why="")),
    Case("no risk factor in Why", "'Why' doesn't name what the model found", "name the biggest risk factor",
         parts=dict(why="Your location matters most here.")),
    Case("no top suggestion", "'What would help' skips the change ranked first", "point to the change ranked first",
         parts=dict(what_would_help="Keep saving and check back later.")),
    Case("hard to read", "dense jargon", "reads at about grade",
         parts=dict(why="Notwithstanding amortization considerations, the credit score documentation "
                        "demonstrates substantially elevated delinquency probabilities.")),
]


@dataclass
class CaseResult:
    name: str
    flaw: Optional[str]
    ok: bool
    fixes: list[str]


def _baseline() -> Scenario:
    here = Path(__file__).resolve().parents[2] / "scripts"
    sys.path.insert(0, str(here))
    import demo                                            # noqa: E402  (scripts/demo.py)
    from sample_profiles import OFFLINE_SETTINGS           # noqa: E402

    from .. import config
    saved = {k: getattr(config, k) for k in OFFLINE_SETTINGS}
    try:
        for k, v in OFFLINE_SETTINGS.items():
            setattr(config, k, v)
        case = demo.run(PERSONA, rounds=0, printer=lambda out: None)
    finally:
        for k, v in saved.items():
            setattr(config, k, v)
    return Scenario.model_validate(case["scenarios"][0])


def report_for(scen: Scenario, case: Case) -> tuple[Report, list[Citation]]:
    facts = scen.report.facts
    narrative = to_paragraphs(NarrativeDraft(**{**GOOD, **(case.parts or {})}))
    policy = list(scen.policy.citations) if scen.policy else []
    cites = case.citations(copy.deepcopy(policy)) if case.citations else policy
    md = compose(scen, approval_signal(scen), sustainability_signal(scen), facts, narrative, cites)
    if case.markdown:
        md = case.markdown(md)
    report = Report(approval_signal=scen.report.approval_signal, sustainability_signal=scen.report.sustainability_signal,
                    markdown=md, narrative=narrative, citations=cites, facts=facts, writer="llm")
    return report, policy


def run() -> list[CaseResult]:
    scen = _baseline()
    results = []
    for case in CASES:
        report, policy = report_for(scen, case)
        fixes = review(report, policy)
        ok = not fixes if case.flaw is None else any(case.expect in f for f in fixes)
        results.append(CaseResult(case.name, case.flaw, ok, fixes))
    return results
