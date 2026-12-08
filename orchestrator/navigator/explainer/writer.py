"""LLM narrative: the explanation paragraphs between the signals and the numbers.

The instructions live in prompts/explainer.md so the team can edit them without
touching code. The model sees only the facts sheet, the signal rules and the citations; never
the borrower's raw text (so injected instructions can't reach it, E-S3). It
must answer every Critic fix. Raises LLMUnavailable on any failure; the node
then uses template_narrative().
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from typing import Optional

from pydantic import BaseModel, Field

from mrn_shared import Citation

from .. import config
from ..llm import structured


class NarrativeDraft(BaseModel):
    """The same three short parts every time (four for a what-if), so every report reads the
    same way: where you stand, why, what would help."""
    where_you_stand: str = Field(
        description="1-2 short sentences: both answers in plain words, naming the estimated approval odds and "
                    "the risk tier.")
    what_changed: Optional[str] = Field(
        None, description="Only when facts include previous_scenario: 1-2 sentences on what this change moved, "
                          "quoting previous_* and current values. Otherwise null.")
    why: str = Field(
        description="1-3 short sentences: the biggest risk factor or two (risk_factor_N) and why each matters. "
                    "If payment risk was not assessed, say why instead.")
    what_would_help: str = Field(
        description="1-3 short sentences: the change ranked first (suggestion_1) and what it moves, offered as "
                    "an option; otherwise one or two what_if_idea_N. Plus which figures are estimates, if any.")


# Part labels as they appear in the report, in order (the Critic checks them, rule 9).
PARTS = [("where_you_stand", "Where you stand"), ("what_changed", "What changed"),
         ("why", "Why"), ("what_would_help", "What would help")]
REQUIRED_PARTS = ("Where you stand", "Why", "What would help")


def to_paragraphs(draft: NarrativeDraft) -> list[str]:
    """The parts as labelled paragraphs, blank lines between, e.g. '**Why:** ...'."""
    out: list[str] = []
    for key, title in PARTS:
        text = (getattr(draft, key) or "").strip()
        if text:
            out += [f"**{title}:** {text}", ""]
    return out[:-1]


PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / "explainer.md"


@lru_cache(maxsize=1)
def system_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


def write_narrative(facts: dict, rules: dict, citations: list[Citation], fixes: list[str]) -> list[str]:
    user = json.dumps({
        "facts": facts,
        "signal_rules": rules,
        "guidelines": [{"number": i, "source": c.source, "section": c.section, "excerpt": c.excerpt,
                        "why_it_applies": c.why}
                       for i, c in enumerate(citations, 1)],
        "critic_fixes_to_address": fixes,
    }, indent=1)
    draft = structured(NarrativeDraft, system=system_prompt(), user=user,
                       model=config.EXPLAINER_MODEL, effort="medium")
    return to_paragraphs(draft)
