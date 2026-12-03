"""Better finances never mean a worse result (design: "make sure better finances never mean
a worse score").

    check(profile) -> [Finding, ...]    one per improvement, with anything that got worse

Each improvement changes one thing for the better and nothing else:
- 10% more income
- the biggest debt paid off (savings unchanged, so it's purely less debt)
- 5% of the price more down payment, with the savings to cover it
- a credit score 40 points higher (when known)

Lender Match and Risk are scored on the profile before and after, through the same
agent functions the graph uses: stand-ins when their URLs are empty, the real services
when they're set. "Worse" uses the same comparison as the fan-out (suggest/effect.py):
a signal or Risk tier that drops, approval odds that fall by MATERIAL_ODDS_CHANGE or
more, or debt-to-income that rises by a point or more.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from mrn_shared import BorrowerProfile, LenderMatchResult, RiskResult, Scenario, apply_changes, derive

from . import config
from .agents.lender_match import lender_match
from .agents.risk import risk
from .core.case import dump
from .suggest.effect import effect

CREDIT_STEP = 40
INCOME_SHARE = 0.10
DOWN_SHARE = 0.05


@dataclass
class Finding:
    improvement: str
    changes: dict
    worse: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.worse


def improvements(p: BorrowerProfile) -> list[tuple[str, dict]]:
    f, pu, b = p.finances, p.purchase, p.borrower
    out = [("10% more income", {"finances.annual_income": round(f.annual_income * (1 + INCOME_SHARE))})]
    if f.monthly_debts:
        biggest = max(f.monthly_debts, key=lambda d: d.monthly_payment)
        out.append((f"{biggest.name} paid off", {"finances.remove_debt": biggest.name}))
    extra = round(DOWN_SHARE * pu.purchase_price)
    if pu.down_payment + extra <= pu.purchase_price:
        out.append(("5% more down", {"purchase.down_payment": pu.down_payment + extra,
                                     "finances.savings": f.savings + extra}))
    if b.credit_score is not None and b.credit_score < 850:
        out.append((f"credit score +{CREDIT_STEP}",
                    {"borrower.credit_score": min(850, b.credit_score + CREDIT_STEP)}))
    return out


def scored(profile: BorrowerProfile, label: str = "") -> Scenario:
    """A scenario with Lender Match and Risk results, scored by the graph's own agent functions."""
    scen = Scenario(id=0, label=label, profile=profile, derived=derive(profile, config.assumptions()))
    state = {"scenario": dump(scen)}
    return scen.model_copy(update={
        "lender_match": LenderMatchResult.model_validate(lender_match(state)["lender_match"]),
        "risk": RiskResult.model_validate(risk(state)["risk"]),
    })


def check(profile: BorrowerProfile) -> list[Finding]:
    base = scored(profile, "base")
    findings = []
    for name, changes in improvements(profile):
        after = scored(apply_changes(profile, changes), name)
        findings.append(Finding(name, changes, effect(base, after).worse))
    return findings
