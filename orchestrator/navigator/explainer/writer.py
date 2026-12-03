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

from pydantic import BaseModel, Field

from mrn_shared import Citation

from .. import config
from ..llm import structured


class NarrativeDraft(BaseModel):
    paragraphs: list[str] = Field(
        description="3 to 6 short paragraphs or markdown bullet lists. No headings for signals.")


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
    return [p for para in draft.paragraphs for p in (para.strip(), "") if para.strip()][:-1] or []
