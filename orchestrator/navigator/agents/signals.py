"""Traffic-light signals. Decided by code from the models' outputs, never by the LLM."""
from __future__ import annotations

from mrn_shared import LenderMatchResult, RiskResult, Signal

from .. import config


def approval_signal(lm: LenderMatchResult | None) -> Signal:
    p = lm.best_approval_probability if lm else None
    if p is None:
        return Signal.NOT_ASSESSED
    return Signal.GREEN if p >= config.APPROVAL_GREEN else Signal.YELLOW if p >= config.APPROVAL_YELLOW else Signal.RED


def sustainability_signal(risk: RiskResult | None) -> Signal:
    if not risk or not risk.assessed:
        return Signal.NOT_ASSESSED
    return {"low": Signal.GREEN, "moderate": Signal.YELLOW, "elevated": Signal.RED}[risk.tier]
