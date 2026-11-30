"""The facts the Explainer may use: one deterministic, JSON-ready dict built from the case file.

Everything a report says must come from here. The LLM Explainer receives it as its only
source of truth, and the Critic checks the LLM's numbers against it. Code, not the LLM,
decides the traffic-light signals.
"""
from __future__ import annotations

from typing import Optional

from mrn_shared import Scenario

from .signals import approval_signal, sustainability_signal

# Plain-language context for each Risk factor, keyed by the reason text the Risk model
# returns (risk/model_bundle/reason_codes.json). Patterns from the historical loan data,
# not rules; worded so the borrower understands why the factor matters.
FACTOR_CONTEXT = {
    "Credit score":
        "A credit score summarizes how reliably someone has repaid debts before; in the historical "
        "loan data, higher scores went with fewer missed payments.",
    "Monthly debts compared with income (debt-to-income ratio)":
        "This is the share of gross income already committed each month. Less room in the budget "
        "makes a missed payment more likely after an unexpected expense.",
    "Size of the down payment (loan-to-value)":
        "A smaller down payment means less equity at the start, so there is less cushion if money "
        "gets tight or home prices dip.",
    "Loan amount":
        "Loan size is linked to risk in the historical data alongside the other factors; it is a "
        "pattern, not a rule.",
    "Single borrower on the loan":
        "With one income behind the payment, a job loss or illness affects the whole payment; in "
        "the historical data, loans with two or more borrowers fell behind less often.",
    "Loan term":
        "In the historical data, 30-year loans fell behind more often than 15- or 20-year loans. "
        "Shorter terms have higher payments but build equity faster; this alone is not a reason "
        "to choose one term over another.",
    "Type of property":
        "Early-payment records differed by property type (detached house, townhouse, condo) in "
        "the historical data.",
    "First-time buyer":
        "First-time buyers' early-payment record differed from repeat buyers' in the historical "
        "data; it is one factor among many.",
    "Current mortgage rates":
        "Market rates affect payments for everyone borrowing now, not just this borrower.",
    "Unemployment in the property's state":
        "Local job conditions affect how easily households keep up with payments.",
    "Recent house-price trend in the property's state":
        "Slowing or falling local prices reduce the equity cushion a new owner builds.",
}

PAYMENT_PARTS = (("principal_interest", "Principal and interest", "est_principal_interest"),
                 ("property_tax", "Property tax", "est_property_tax"),
                 ("insurance", "Homeowner's insurance", "est_insurance"),
                 ("mortgage_insurance", "Mortgage insurance", "est_mortgage_insurance"),
                 ("hoa", "HOA dues", "hoa_monthly"))


def _r(x, nd=2):
    return None if x is None else round(x, nd)


def _payment(scen: Scenario) -> dict:
    d = scen.derived
    parts = []
    for key, label, attr in PAYMENT_PARTS:
        value = getattr(d, attr)
        if value is not None and key in d.payment_sources:
            parts.append({"part": label, "monthly": _r(value), "source": d.payment_sources[key]})
    return {
        "monthly_total": _r(d.est_housing_payment),
        "parts": parts,
        "not_included": d.payment_not_included,
        "estimated_monthly": _r(d.estimated_parts_monthly),
        "assumed_interest_rate_pct": d.assumptions.interest_rate_pct,
    }


def _what_if_ideas(scen: Scenario) -> list[str]:
    """Concrete, checkable what-ifs the borrower could try; the Explainer picks from these."""
    p, d, f = scen.profile.purchase, scen.derived, scen.profile.finances
    ideas = []
    if d.ltv_pct > 80:
        ideas.append("A down payment of 20% or more, which removes mortgage insurance")
    if f.monthly_debts:
        biggest = max(f.monthly_debts, key=lambda x: x.monthly_payment)
        ideas.append(f"Paying off the {biggest.name} (${biggest.monthly_payment:,.0f} a month)")
    if scen.profile.borrower.num_borrowers == 1:
        ideas.append("Adding a co-borrower with income")
    ideas.append("A lower purchase price")
    if p.annual_property_tax is None or p.annual_insurance is None:
        ideas.append("Entering the listing's property tax and an insurance quote, to firm up the estimate")
    return ideas


def build_facts(scen: Scenario, parent: Optional[Scenario], fixes: Optional[list[str]] = None) -> dict:
    p, d, b = scen.profile.purchase, scen.derived, scen.profile.borrower
    lm, rk, pol = scen.lender_match, scen.risk, scen.policy

    facts: dict = {
        "scenario": {"label": scen.label, "is_what_if": parent is not None},
        "signals": {
            "can_you_get_approved": {
                "signal": approval_signal(lm).value,
                "best_lender_approval_odds_pct": _r(100 * lm.best_approval_probability, 0)
                if lm and lm.best_approval_probability is not None else None,
                "source": lm.source if lm else None,
            },
            "can_you_sustain_the_payments": {
                "signal": sustainability_signal(rk).value,
                "risk_tier": rk.tier if rk else None,
                "assessed": bool(rk and rk.assessed),
                "what_it_measures": "chance of falling 90+ days behind, or foreclosure, in the first two years",
                "source": rk.source if rk else None,
                "note": rk.note if rk else None,
            },
        },
        "borrower": {
            "credit_score": b.credit_score, "num_borrowers": b.num_borrowers,
            "first_time_buyer": b.first_time_buyer,
            "monthly_income": _r(d.monthly_income), "other_monthly_debts": _r(d.monthly_debt_payments),
            "cash_after_down_payment": _r(d.cash_after_down_payment),
        },
        "purchase": {
            "state": p.target_state, "county": p.target_county_name, "property_type": p.property_type.value,
            "price": p.purchase_price, "down_payment": p.down_payment, "down_payment_pct": d.down_payment_pct,
            "loan_amount": d.loan_amount, "loan_term_years": round(p.loan_term_months / 12),
            "ltv_pct": d.ltv_pct, "cltv_pct": d.cltv_pct,
        },
        "payment": _payment(scen),
        "dti": {"back_end_pct": d.dti_pct, "housing_only_pct": d.front_end_dti_pct},
        "risk": {
            "factors": [{"factor": t, "context": FACTOR_CONTEXT.get(t)} for t in (rk.top_factors if rk else [])],
            "suggestions_from_model": rk.suggestions if rk else [],
            "market_factor": ({"factor": rk.market_factor, "context": FACTOR_CONTEXT.get(rk.market_factor)}
                              if rk and rk.market_factor else None),
            "warnings": rk.warnings if rk else [],
        },
        "lenders": [{"name": l.name or l.lei, "approval_odds_pct": _r(100 * l.approval_probability, 0)}
                    for l in (lm.lenders if lm else [])],
        "lender_note": lm.note if lm else None,
        "citations": [{"n": i, "source": c.source, "section": c.section, "excerpt": c.excerpt}
                      for i, c in enumerate(pol.citations if pol else [], 1)],
        "notes": d.notes,
        "what_if_ideas": _what_if_ideas(scen),
    }

    if parent is not None:
        pd_, plm, prk = parent.derived, parent.lender_match, parent.risk
        facts["changes"] = {
            "since": parent.label,
            "what_changed": scen.changes,
            "best_lender_approval_odds_pct": {
                "before": _r(100 * plm.best_approval_probability, 0) if plm and plm.best_approval_probability is not None else None,
                "after": facts["signals"]["can_you_get_approved"]["best_lender_approval_odds_pct"]},
            "risk_tier": {"before": prk.tier if prk else None, "after": rk.tier if rk else None},
            "dti_back_end_pct": {"before": pd_.dti_pct, "after": d.dti_pct},
            "ltv_pct": {"before": pd_.ltv_pct, "after": d.ltv_pct},
            "monthly_housing_payment": {"before": _r(pd_.est_housing_payment), "after": _r(d.est_housing_payment)},
        }
    if fixes:
        facts["fixes_required"] = list(fixes)
    return facts
