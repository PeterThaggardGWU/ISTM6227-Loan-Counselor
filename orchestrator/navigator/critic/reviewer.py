"""LLM second opinion on a draft that passed the rules.

A different model (CRITIC_MODEL) and a different prompt from the Explainer, so
the writer isn't grading its own work (D6). Looks for what regexes miss:
claims a citation doesn't support, paraphrased decisions ("you're a lock"),
steering, a discouraging tone, unexplained jargon.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from mrn_shared import Report

from .. import config
from ..llm import structured


class Issue(BaseModel):
    kind: Literal["unsupported_claim", "decision_language", "steering", "discouraging", "jargon"]
    quote: str = Field(description="The exact words from the report")
    fix: str = Field(description="One sentence telling the writer what to change")


class Verdict(BaseModel):
    issues: list[Issue] = Field(default_factory=list)


SYSTEM = """You review a mortgage-readiness report before a first-time homebuyer sees it.
Report only real problems of these kinds:
- unsupported_claim: a statement the cited guideline or the facts don't support
- decision_language: anything that says or implies the borrower is approved, denied, qualified or certain to get a loan
- steering: favoring or discouraging a specific lender, or a neighborhood for any reason other than cost
- discouraging: shaming or needlessly negative wording
- jargon: a mortgage term used without a plain explanation (DTI, LTV, PMI, PUD...)
You get the writer's paragraphs ("draft_to_review") and, for context only, the whole report.
The rest of the report (headings, traffic-light lines, numbers, lender table, guidelines,
disclaimer) is fixed by code and reviewed separately: quote and flag only words that appear
in draft_to_review. Terms the fixed part of the report already explains (such as
debt-to-income or loan-to-value) don't need explaining again.
Not problems: stating the approval signal colour and the estimated approval odds shown in the
report, framed as an estimate; and calling a suggestion "ranked first" (the ranking puts
changes the borrower can afford now ahead of ones needing more cash, so another change may
move a single number more).
List only what the writer must change: if a sentence is acceptable, leave it out (never
list an item whose fix is "no change needed"). Return an empty list when the draft is fine.
Don't invent issues."""


def llm_review(report: Report) -> list[str]:
    user = json.dumps({"draft_to_review": "\n".join(report.narrative),
                       "full_report_for_context": report.markdown, "facts": report.facts,
                       "citations": [c.model_dump() for c in report.citations]}, indent=1)
    verdict = structured(Verdict, system=SYSTEM, user=user, model=config.CRITIC_MODEL, effort="low")
    # The writer can only change its own paragraphs: drop issues quoting the fixed layout.
    # And an "issue" whose own fix says nothing needs changing isn't one: the prompt says not to
    # list those, but a small model sometimes does, and it would reject a good draft.
    draft = _norm(" ".join(report.narrative))
    return [f"[{i.kind}] \"{i.quote}\": {i.fix}" for i in verdict.issues
            if _norm(i.quote) in draft and not NOT_AN_ISSUE.search(i.fix)]


NOT_AN_ISSUE = re.compile(
    r"no change (?:is )?needed|no changes? (?:is |are )?(?:needed|required|necessary)|acceptable as (?:stated|is|written)"
    r"|(?:is|are) (?:fine|acceptable|correct) as (?:is|written|stated)|keep (?:it|this) as is|leave (?:it|this) as is"
    r"|nothing to (?:change|fix)|remove nothing", re.I)


def _norm(text: str) -> str:
    """Compare quotes without markdown emphasis, case or spacing differences."""
    return " ".join(text.replace("*", "").replace("_", "").lower().split())
