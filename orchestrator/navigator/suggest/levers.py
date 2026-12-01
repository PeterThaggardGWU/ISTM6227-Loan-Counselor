"""Which what-ifs to try for the borrower, and which of them they could actually afford.

    candidate_levers(baseline) -> [Lever, ...]   (at most MAX_LEVERS, feasible only)

Every lever is built from the borrower's own numbers. Feasibility uses the same rule
as the action plan: savings must cover the change plus estimated closing costs (3%
of the price).
- Affordable now: paying off a debt takes the balance out of savings, so the
  scenario stays honest about cash.
- Not affordable yet ("stretch"): still tried, because it is often the change that
  helps most, but it ranks after every affordable lever and the report says how much
  more to save (`short_by`). Its scenario is "after you save that much".

Not tried, on purpose:
- a nearby county: needs county-adjacency data, and suggesting places is close to
  steering, so it stays a borrower-chosen what-if;
- condo instead of a house: a lifestyle choice, and condo HOA dues are unknown;
- a co-borrower: we don't know their income;
- a higher credit score: takes months, not a switch the borrower can flip.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from mrn_shared import Scenario

from ..explainer.facts import money
from ..stop.action_plan import closing_costs

MAX_LEVERS = 5
MIN_EXTRA_DOWN_SHARE = 0.01     # a bigger down payment must add at least 1% of the price
LOWER_PRICE_SHARE = 0.90        # try a home about 10% cheaper
PRICE_STEP = 5_000


@dataclass(frozen=True)
class Lever:
    key: str
    label: str
    changes: dict = field(default_factory=dict)
    cash_needed: Optional[float] = None     # extra savings it uses; None = unknown
    short_by: Optional[float] = None        # more to save before it's affordable; None = affordable now


def _bigger_down(s: Scenario, spare_for_down: float) -> Optional[float]:
    """The down payment to try: 20% if savings allow, else the most savings allow; None if
    that isn't meaningfully more than today."""
    p = s.profile.purchase
    if s.derived.ltv_pct <= 80:
        return None
    target = math.floor(min(0.20 * p.purchase_price, spare_for_down))
    return target if target >= p.down_payment + MIN_EXTRA_DOWN_SHARE * p.purchase_price else None


def _down_label(s: Scenario, target: float) -> str:
    if target >= 0.20 * s.profile.purchase.purchase_price:
        return "20% down"
    return f"{money(target)} down (the most your savings allow)"


def candidate_levers(s: Scenario) -> list[Lever]:
    p, f = s.profile.purchase, s.profile.finances
    closing = closing_costs(s)
    levers: list[Lever] = []

    stretch: list[Lever] = []
    down = _bigger_down(s, f.savings - closing)
    if down is not None:
        levers.append(Lever("bigger_down_payment", _down_label(s, down),
                            {"purchase.down_payment": down}, down - p.down_payment))
    twenty = math.ceil(0.20 * p.purchase_price)
    if s.derived.ltv_pct > 80 and (down is None or down < twenty):
        need = twenty + closing - f.savings
        stretch.append(Lever("bigger_down_payment_stretch", "20% down",
                             {"purchase.down_payment": twenty, "finances.savings": twenty + closing},
                             twenty - p.down_payment, need))

    debt = max(f.monthly_debts, key=lambda d: d.monthly_payment) if f.monthly_debts else None
    payoff: Optional[Lever] = None
    if debt is not None:
        label = f"Paying off the {debt.name}"
        if debt.balance is None:
            # Balance unknown: we can't check it's affordable, so the label says so.
            payoff = Lever("pay_off_debt", f"{label} (if you can)", {"finances.remove_debt": debt.name})
        elif f.savings - p.down_payment - debt.balance >= closing:
            payoff = Lever("pay_off_debt", label,
                           {"finances.remove_debt": debt.name, "finances.savings": f.savings - debt.balance},
                           debt.balance)
        else:
            need = debt.balance + p.down_payment + closing - f.savings
            # After saving `need` more and paying the balance, exactly the down payment and closing costs remain.
            stretch.append(Lever("pay_off_debt_stretch", label,
                                 {"finances.remove_debt": debt.name, "finances.savings": f.savings + need - debt.balance},
                                 debt.balance, need))
        if payoff:
            levers.append(payoff)

    cheaper = math.floor(LOWER_PRICE_SHARE * p.purchase_price / PRICE_STEP) * PRICE_STEP
    if p.down_payment < cheaper < p.purchase_price:
        levers.append(Lever("lower_price", f"A {money(cheaper)} home instead of {money(p.purchase_price)}",
                            {"purchase.purchase_price": cheaper}, 0))

    # Both at once, when the savings cover both (only with a known balance).
    if down is not None and payoff is not None and payoff.cash_needed is not None:
        both = _bigger_down(s, f.savings - payoff.cash_needed - closing)
        if both is not None:
            levers.append(Lever("down_and_pay_off",
                                f"{_down_label(s, both)} and paying off the {debt.name}",
                                {"purchase.down_payment": both, **payoff.changes},
                                both - p.down_payment + payoff.cash_needed))
    return [*levers, *stretch][:MAX_LEVERS]
