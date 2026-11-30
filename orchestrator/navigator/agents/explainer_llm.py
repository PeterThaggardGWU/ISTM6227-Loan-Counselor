"""LLM Explainer: Claude turns the facts into plain English.

Code still decides every fact, number and signal (facts.py, signals.py) and writes the
exact tables. Claude writes only the narrative, as structured output (ExplainerDraft).
The Critic then checks it; see critic.py.

Tests replace make_structured_llm() with a fake, so they never call the API.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from .. import config

PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / "explainer.md"


class ExplainerDraft(BaseModel):
    """What Claude returns. Field descriptions double as instructions."""
    headline: str = Field(description="One sentence summing up where the borrower stands")
    approval: str = Field(description="2-4 sentences explaining the 'Can you get approved?' signal")
    sustainability: str = Field(description="3-6 sentences explaining the 'Can you sustain the payments?' "
                                            "signal and each risk factor")
    changes: Optional[str] = Field(default=None, description="For a what-if: 2-4 sentences on what changed; else null")
    estimates_note: Optional[str] = Field(default=None, description="1-2 sentences on which figures are estimates, or null")
    next_steps: list[str] = Field(description="2-4 short, concrete things to try")
    citations_used: list[int] = Field(default_factory=list, description="The [n] citation numbers used")


@lru_cache(maxsize=1)
def system_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


def make_structured_llm():
    """Claude with structured output. include_raw keeps the token usage for monitoring."""
    from langchain_anthropic import ChatAnthropic
    # No temperature: current Claude models reject it ("temperature is deprecated for this model").
    llm = ChatAnthropic(model=config.EXPLAINER_MODEL,
                        max_tokens=config.EXPLAINER_MAX_TOKENS, timeout=60, max_retries=2)
    return llm.with_structured_output(ExplainerDraft, include_raw=True)


def messages(facts: dict) -> list:
    # The system prompt is the same on every call, so it is marked for prompt caching.
    system = SystemMessage(content=[{"type": "text", "text": system_prompt(),
                                     "cache_control": {"type": "ephemeral"}}])
    human = HumanMessage(content="FACTS:\n" + json.dumps(facts, indent=1, ensure_ascii=False))
    return [system, human]


def draft(facts: dict) -> tuple[ExplainerDraft, Optional[dict]]:
    """Call Claude. Returns the draft and the token usage (if reported)."""
    out = make_structured_llm().invoke(messages(facts))
    if out.get("parsing_error") or out.get("parsed") is None:
        raise ValueError(f"Explainer output could not be parsed: {out.get('parsing_error')}")
    raw = out.get("raw")
    usage = getattr(raw, "usage_metadata", None) if raw is not None else None
    return out["parsed"], (dict(usage) if usage else None)
