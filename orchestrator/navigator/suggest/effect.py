"""How much a tried lever helped, compared with the scenario it started from.

    effect(base, lever) -> Effect     rank_key(effect) sorts the best first

Ranked by what actually moves, in this order:
1. the two readiness signals (red / yellow / green),
2. the Risk tier (elevated / moderate / low),
3. approval odds, only when they move by MATERIAL_ODDS_CHANGE or more
   (Lender Match can sit near 100% for strong borrowers, so small moves are noise),
4. debt-to-income,
5. then the lever that needs less of the borrower's cash.
Levers the borrower can afford now always rank before ones they'd need to save for.

Results are only compared when both come from the same kind of source (both the
model, or both stand-ins), the same rule the Explainer uses for before/after.
`worse` lists anything that got worse: better finances should never mean a worse
result (design: "make sure better finances never mean a worse score").
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from mrn_shared import Scenario, Signal

from .. import config
from ..explainer.facts import _comparable, money, odds, pct
from ..explainer.signals import approval_odds, approval_signal, sustainability_signal

_SIGNAL = {Signal.GREEN: 0, Signal.YELLOW: 1, Signal.RED: 2}
_TIER = {"low": 0, "moderate": 1, "elevated": 2}
MIN_DTI_DROP = 1.0      # percentage points of DTI that count as "helped"


@dataclass
class Effect:
    signal_gain: int = 0                 # steps of improvement across both signals
    tier_gain: int = 0
    odds_gain: float = 0.0               # only when material
    dti_drop: float = 0.0                # percentage points
    cash_needed: Optional[float] = None
    short_by: Optional[float] = None
    changes: list[str] = field(default_factory=list)    # plain "before → after" phrases
    worse: list[str] = field(default_factory=list)

    @property
    def helped(self) -> bool:
        return (self.signal_gain > 0 or self.tier_gain > 0 or self.odds_gain > 0
                or self.dti_drop >= MIN_DTI_DROP)


def _signal_step(name: str, before: Signal, after: Signal, e: Effect) -> None:
    if before in _SIGNAL and after in _SIGNAL and before != after:
        gain = _SIGNAL[before] - _SIGNAL[after]
        e.signal_gain += gain
        phrase = f"{name} signal {before.value} → {after.value}"
        (e.changes if gain > 0 else e.worse).append(phrase)


def effect(base: Scenario, lever: Scenario, cash_needed: Optional[float] = None,
           short_by: Optional[float] = None) -> Effect:
    e = Effect(cash_needed=cash_needed, short_by=short_by)
    _signal_step("approval", approval_signal(base).signal, approval_signal(lever).signal, e)
    _signal_step("sustainability", sustainability_signal(base).signal, sustainability_signal(lever).signal, e)

    if _comparable(base.risk, lever.risk) and base.risk.assessed and lever.risk.assessed:
        b, a = base.risk.tier, lever.risk.tier
        if b in _TIER and a in _TIER and a != b:
            e.tier_gain = _TIER[b] - _TIER[a]
            (e.changes if e.tier_gain > 0 else e.worse).append(f"risk tier {b} → {a}")

    if _comparable(base.lender_match, lever.lender_match):
        b, _ = approval_odds(base.lender_match)
        a, _ = approval_odds(lever.lender_match)
        if a is not None and b is not None and abs(a - b) >= config.MATERIAL_ODDS_CHANGE:
            if a > b:
                e.odds_gain = round(a - b, 2)    # whole percents, as shown
                e.changes.append(f"approval odds {odds(b)} → {odds(a)}")
            else:
                e.worse.append(f"approval odds {odds(b)} → {odds(a)}")

    bd, ad = base.derived.dti_pct, lever.derived.dti_pct
    if bd is not None and ad is not None and round(bd, 1) != round(ad, 1):
        e.dti_drop = bd - ad
        phrase = f"debt-to-income {pct(bd, 1)} → {pct(ad, 1)}"
        if e.dti_drop > 0:
            e.changes.append(phrase)
        elif e.dti_drop <= -MIN_DTI_DROP:
            e.worse.append(phrase)
    return e


def rank_key(e: Effect):
    return (e.short_by is not None, -e.signal_gain, -e.tier_gain, -e.odds_gain, -e.dti_drop,
            e.cash_needed if e.cash_needed is not None else float("inf"))


def summary(label: str, e: Effect) -> str:
    """One line for the report, every number taken from the case file."""
    text = f"{label}: " + ", ".join(e.changes)
    if e.short_by:
        text += f" (you'd need to save about {money(e.short_by)} more first)"
    elif e.cash_needed:
        text += f" (uses {money(e.cash_needed)} of your savings)"
    return text
