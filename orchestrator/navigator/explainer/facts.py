"""The facts sheet: every value a report may state, already formatted.

The LLM writer gets only these values, and the Critic checks that every dollar
amount and percentage in the report appears here (critic/rules.py, rule 3).
Comparisons with the parent scenario are included only when both results came
from the same kind of source, so stand-in or missing numbers are never compared
with real ones (design.md E-O6).
"""
from __future__ import annotations

from typing import Optional

from mrn_shared import Scenario

from .. import config

from .signals import SignalResult, approval_odds

# Plain-language context for each Risk factor, keyed by the reason text the Risk model
# returns (risk/model_bundle/reason_codes.json). Patterns from the historical loan data,
# not rules; worded so the borrower understands why the factor matters. (Peter, demo-candidate-zero)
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

# (facts key, label, Derived attribute, payment_sources key)
PAYMENT_PARTS = (("payment_principal_interest", "Principal and interest", "est_principal_interest", "principal_interest"),
                 ("payment_property_tax", "Property tax", "est_property_tax", "property_tax"),
                 ("payment_insurance", "Homeowner's insurance", "est_insurance", "insurance"),
                 ("payment_mortgage_insurance", "Mortgage insurance", "est_mortgage_insurance", "mortgage_insurance"),
                 ("payment_hoa", "HOA dues", "hoa_monthly", "hoa"))


def money(x: float) -> str:
    return f"${x:,.0f}"


def pct(x: float, digits: int = 0) -> str:
    return f"{x:.{digits}f}%"


def odds(p: float) -> str:
    return f"{p:.0%}"


def _comparable(a, b) -> bool:
    return a is not None and b is not None and a.source == b.source and a.source != "unavailable"


def build_facts(scen: Scenario, parent: Optional[Scenario],
                approval: SignalResult, sustain: SignalResult) -> dict[str, str]:
    d, p, f, b = scen.derived, scen.profile.purchase, scen.profile.finances, scen.profile.borrower
    facts: dict[str, str] = {
        "scenario": scen.label,
        "approval_signal": approval.signal.value,
        "sustainability_signal": sustain.signal.value,
        "purchase_price": money(p.purchase_price),
        "down_payment": money(p.down_payment),
        "down_payment_pct": pct(d.down_payment_pct, 1),
        "loan_amount": money(d.loan_amount),
        "ltv": pct(d.ltv_pct, 1),
        "annual_income": money(f.annual_income),
        "monthly_income": money(d.monthly_income),
        "monthly_debts_total": money(d.monthly_debt_payments),
        "savings": money(f.savings),
        "cash_after_down_payment": money(d.cash_after_down_payment),
        **({"save_first": money(scen.suggestion.short_by)} if scen.suggestion and scen.suggestion.short_by else {}),
        "county": p.target_county_name or p.target_county_fips or p.target_state,
        "property_type": p.property_type.value.replace("_", " "),
        "loan_type": p.loan_type,
        # thresholds printed in the signal rules
        "approval_green_threshold": odds(config.APPROVAL_GREEN),
        "approval_yellow_threshold": odds(config.APPROVAL_YELLOW),
        "dti_sustainability_limit": "50%",
    }
    # Why a signal is not assessed, capped or a stand-in (the writer must give the reason, rule 5).
    for name, sig in (("approval", approval), ("sustainability", sustain)):
        for i, note in enumerate(sig.notes, 1):
            facts[f"{name}_note_{i}"] = note
    for i, debt in enumerate(f.monthly_debts, 1):
        facts[f"debt_{i}"] = f"{debt.name}: {money(debt.monthly_payment)} a month"
    if b.credit_score is not None:
        facts["credit_score"] = str(b.credit_score)
    if p.second_loan_amount:
        facts["second_loan"] = money(p.second_loan_amount)
        facts["cltv"] = pct(d.cltv_pct, 1)
    facts.update(payment_facts(scen))
    if d.dti_pct is not None:
        facts["dti"] = pct(d.dti_pct, 1)
        facts["dti_housing_only"] = pct(d.front_end_dti_pct, 1)
    for i, note in enumerate(d.notes, 1):
        facts[f"note_{i}"] = note
    if approval.value is not None:
        facts["approval_odds"] = odds(approval.value)
    lm = scen.lender_match
    if lm and lm.lenders:
        for i, l in enumerate(sorted(lm.lenders, key=lambda l: l.approval_probability, reverse=True), 1):
            facts[f"lender_{i}"] = f"{l.name or 'Lender (LEI ' + l.lei + ')'}: {odds(l.approval_probability)}"
    rk = scen.risk
    if rk and rk.assessed:
        facts["risk_tier"] = rk.tier or ""
        if rk.top_factors:
            facts["risk_factors"] = ", ".join(rk.top_factors)
            for i, t in enumerate(rk.top_factors, 1):
                facts[f"risk_factor_{i}"] = f"{t}: {FACTOR_CONTEXT[t]}" if t in FACTOR_CONTEXT else t
        for i, hint in enumerate(rk.suggestions, 1):
            facts[f"risk_suggestion_{i}"] = hint
        if rk.market_factor:
            ctx = FACTOR_CONTEXT.get(rk.market_factor)
            facts["risk_market_factor"] = f"{rk.market_factor}: {ctx}" if ctx else rk.market_factor
    if rk:
        for i, w in enumerate(rk.warnings, 1):
            facts[f"risk_warning_{i}"] = w
    for i, idea in enumerate(what_if_ideas(scen), 1):
        facts[f"what_if_idea_{i}"] = idea

    if parent is not None:
        pd = parent.derived
        facts["previous_scenario"] = parent.label
        facts["previous_ltv"] = pct(pd.ltv_pct, 1)
        facts["previous_loan_amount"] = money(pd.loan_amount)
        if pd.dti_pct is not None and d.dti_pct is not None:
            facts["previous_dti"] = pct(pd.dti_pct, 1)
        if pd.est_housing_payment is not None and d.est_housing_payment is not None:
            facts["previous_housing_payment"] = money(pd.est_housing_payment)
        if _comparable(parent.lender_match, lm):
            prev, _ = approval_odds(parent.lender_match)
            if prev is not None:
                facts["previous_approval_odds"] = odds(prev)
        if parent.report:
            facts["previous_approval_signal"] = parent.report.approval_signal.value
            facts["previous_sustainability_signal"] = parent.report.sustainability_signal.value
        if _comparable(parent.risk, rk) and parent.risk.assessed:
            facts["previous_risk_tier"] = parent.risk.tier or ""
        for path, value in scen.changes.items():
            facts[f"change:{path}"] = money(value) if isinstance(value, (int, float)) and value > 1000 else str(value)
    return facts


def payment_facts(scen: Scenario) -> dict[str, str]:
    """The full monthly housing payment and where each part came from (mrn_shared.derive)."""
    d = scen.derived
    out: dict[str, str] = {}
    if d.est_housing_payment is None:
        return out
    out["housing_payment"] = money(d.est_housing_payment)
    out["assumed_rate"] = pct(d.assumptions.interest_rate_pct, 2)
    for key, label, attr, src_key in PAYMENT_PARTS:
        value = getattr(d, attr)
        if value and src_key in d.payment_sources:
            out[key] = f"{label} {money(value)} ({d.payment_sources[src_key]})"
    if d.payment_not_included:
        out["payment_not_included"] = ", ".join(d.payment_not_included)
    if d.estimated_parts_monthly:
        out["payment_estimated_part"] = money(d.estimated_parts_monthly)
    return out


def suggestion_facts(scen: Scenario, suggestions: list[Scenario]) -> dict[str, str]:
    """suggestion_N: what each tried lever changed, best first (suggest/). Empty for other scenarios."""
    return {f"suggestion_{s.id}": s.suggestion.summary
            for s in suggestions if s.parent_id == scen.id and s.suggestion}


def what_if_ideas(scen: Scenario) -> list[str]:
    """Concrete, checkable what-ifs the borrower could try; the writer picks from these."""
    p, d, f = scen.profile.purchase, scen.derived, scen.profile.finances
    ideas = []
    if d.ltv_pct > 80 and p.loan_type == "fha":
        # FHA mortgage insurance comes with the program; 20% down doesn't remove it.
        ideas.append("A larger down payment, which lowers the loan and the monthly payment "
                     "(on an FHA loan, mortgage insurance stays even at 20% down)")
    elif d.ltv_pct > 80:
        ideas.append("A down payment of 20% or more, which removes mortgage insurance")
    if f.monthly_debts:
        biggest = max(f.monthly_debts, key=lambda x: x.monthly_payment)
        ideas.append(f"Paying off the {biggest.name} ({money(biggest.monthly_payment)} a month)")
    if scen.profile.borrower.num_borrowers == 1:
        ideas.append("Adding a co-borrower with income")
    ideas.append("A lower purchase price")
    if p.annual_property_tax is None or p.annual_insurance is None:
        ideas.append("Entering the listing's property tax and an insurance quote, to firm up the estimate")
    return ideas
