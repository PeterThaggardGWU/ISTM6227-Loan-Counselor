"""Report layout, and the rule-based narrative used when the LLM is off.

compose() builds every report, whoever wrote the narrative:

    ## Your readiness: <scenario>
    **Can you get approved?** <SIGNAL> ...          <- code (signals.py)
    **Can you sustain the payments?** <SIGNAL> ...  <- code
    <narrative>                                     <- LLM (writer.py) or template_narrative()
    ### Your numbers / What would help most / Lenders to consider / Guidelines that apply   <- code (facts)
    disclaimer + what-if offer                      <- code

The template version is also the "pipeline baseline" for evaluation (design.md §11.3).
"""
from __future__ import annotations

from typing import Optional

from mrn_shared import Citation, Scenario, Signal

from .facts import PAYMENT_PARTS, odds
from .signals import SignalResult

DISCLAIMER = ("_This is an estimate to help you prepare. It is not a lending decision: "
              "only a lender can approve or deny a loan._")
WHAT_IF_OFFER = ("Want to try a what-if? For example: a larger down payment, paying off a debt, "
                 "a different county or property type.")
SUGGESTIONS_NOTE = ("We tried these changes for you with the same models, best first. Pick one as your "
                    "next what-if to see the full report.")
LENDER_ORDER_NOTE = ("Lenders are listed by the model's estimated approval odds. This is not a "
                     "recommendation of any lender; compare offers from several.")


CHANGE_LABELS = {
    "purchase.purchase_price": "Purchase price", "purchase.down_payment": "Down payment",
    "purchase.target_state": "State", "purchase.target_county_fips": "County",
    "purchase.target_county_name": "County", "purchase.property_type": "Property type",
    "purchase.loan_type": "Loan type", "purchase.loan_term_months": "Loan term (months)",
    "finances.annual_income": "Yearly income", "finances.monthly_debts": "Monthly debts",
    "finances.remove_debt": "Paid off", "finances.savings": "Savings",
    "borrower.credit_score": "Credit score", "borrower.num_borrowers": "Number of borrowers",
    "borrower.first_time_buyer": "First-time buyer",
    "purchase.hoa_monthly": "HOA dues (monthly)", "purchase.second_loan_amount": "Second loan",
    "purchase.annual_property_tax": "Property tax (yearly)", "purchase.annual_insurance": "Insurance (yearly)",
}


def _numbered(facts: dict, prefix: str) -> list[str]:
    """Keys like risk_warning_1, risk_warning_2 ... in order."""
    return sorted((k for k in facts if k.startswith(prefix)), key=lambda k: int(k.rsplit("_", 1)[1]))


def signal_label(sig: Signal) -> str:
    return "NOT ASSESSED" if sig == Signal.NOT_ASSESSED else sig.value.upper()


def signal_lines(approval: SignalResult, sustain: SignalResult, facts: dict) -> list[str]:
    a = f"**Can you get approved?** {signal_label(approval.signal)}"
    if approval.value is not None:
        a += f": average estimated approval odds among the top lenders in your area are {facts['approval_odds']}."
    s = f"**Can you sustain the payments?** {signal_label(sustain.signal)}"
    if sustain.signal != Signal.NOT_ASSESSED:
        s += f": {facts.get('risk_tier', '')} risk of falling behind on payments in the first two years."
    lines = [a, *[f"- {n}" for n in approval.notes], f"  _Rule: {approval.rule}_", "",
             s, *[f"- {n}" for n in sustain.notes], f"  _Rule: {sustain.rule}_"]
    return lines


def template_narrative(facts: dict) -> list[str]:
    out = []
    if "risk_factors" in facts:
        out.append(f"The main factors behind the payment-risk estimate are: {facts['risk_factors']}.")
        out += [f"- {facts[k]}" for k in _numbered(facts, "risk_suggestion_")]
        if "risk_market_factor" in facts:
            out.append(f"- Market conditions: {facts['risk_market_factor']}")
    if "previous_scenario" in facts:
        out += ["", f"### What changed since \"{facts['previous_scenario']}\""]
        out += [f"- {CHANGE_LABELS.get(k.removeprefix('change:'), k.removeprefix('change:'))}: {v}"
                for k, v in facts.items() if k.startswith("change:")]
        if "previous_approval_odds" in facts and "approval_odds" in facts:
            out.append(f"- Approval odds: {facts['previous_approval_odds']} → {facts['approval_odds']}")
        if "previous_risk_tier" in facts and facts.get("previous_risk_tier") != facts.get("risk_tier"):
            out.append(f"- Risk tier: {facts['previous_risk_tier']} → {facts.get('risk_tier', 'not assessed')}")
        if "previous_dti" in facts and "dti" in facts:
            out.append(f"- Estimated debt-to-income: {facts['previous_dti']} → {facts['dti']}")
        if "previous_housing_payment" in facts and "housing_payment" in facts:
            out.append(f"- Estimated monthly housing payment: {facts['previous_housing_payment']} → "
                       f"{facts['housing_payment']}")
        out.append(f"- Loan-to-value: {facts['previous_ltv']} → {facts['ltv']}")
    return out


def compose(scen: Scenario, approval: SignalResult, sustain: SignalResult, facts: dict,
            narrative: list[str], citations: list[Citation]) -> str:
    lines = [f"## Your readiness: {scen.label}", "", *signal_lines(approval, sustain, facts)]
    if narrative:
        lines += ["", *narrative]

    lines += ["", "### Your numbers",
              f"- Loan amount {facts['loan_amount']}; down payment {facts['down_payment_pct']} ({facts['down_payment']})",
              f"- Loan-to-value {facts['ltv']}"]
    if "cltv" in facts:
        lines.append(f"- Combined loan-to-value with the {facts['second_loan']} second loan: {facts['cltv']}")
    if "housing_payment" in facts:
        lines.append(f"- Estimated monthly housing payment {facts['housing_payment']}:")
        lines += [f"    - {facts[k]}" for k, *_ in PAYMENT_PARTS if k in facts]
        if "payment_not_included" in facts:
            lines.append(f"    - Not included (no assumption set): {facts['payment_not_included']}")
        if "payment_estimated_part" in facts:
            lines.append(f"    - {facts['payment_estimated_part']} of this is estimated. Your own figures "
                         "(the listing's property tax, an insurance quote) would make it more precise.")
    if "dti" in facts:
        lines.append(f"- Debt-to-income {facts['dti']}: the new payment plus your other debts, against "
                     f"gross income ({facts['dti_housing_only']} for housing alone)")
    lines += [f"- _{facts[k]}_" for k in _numbered(facts, "note_")]
    lines.append(f"- Cash left after the down payment: {facts['cash_after_down_payment']}")
    if "save_first" in facts:
        lines.append(f"- **This scenario assumes you first save about {facts['save_first']} more.** "
                     "With today's savings it isn't affordable yet.")
    if scen.derived.cash_after_down_payment <= 0:
        lines.append("- **Note:** this leaves nothing for closing costs or cash reserves, which lenders usually expect.")

    suggestions = _numbered(facts, "suggestion_")
    if suggestions:
        lines += ["", "### What would help most", *[f"{i}. {facts[k]}" for i, k in enumerate(suggestions, 1)],
                  "", f"_{SUGGESTIONS_NOTE}_"]

    lm = scen.lender_match
    if lm and lm.lenders:
        lines += ["", "### Lenders to consider", "| Lender | Est. approval odds |", "|---|---|"]
        for l in sorted(lm.lenders, key=lambda l: l.approval_probability, reverse=True):
            lines.append(f"| {l.name or 'Lender (LEI ' + l.lei + ')'} | {odds(l.approval_probability)} |")
        lines += ["", f"_{LENDER_ORDER_NOTE}_"]
        if lm.note:
            lines.append(f"_{lm.note}_")

    warnings = _numbered(facts, "risk_warning_")
    if warnings:
        lines += ["", "### About these estimates", *[f"- {facts[k]}" for k in warnings]]

    if citations:
        lines += ["", "### Guidelines that apply"]
        for i, c in enumerate(citations, 1):
            lines.append(f"{i}. {c.excerpt} ({c.source}{', ' + c.section if c.section else ''})")
            if c.why:
                lines.append(f"    - _Why this applies: {c.why}_")
    elif scen.policy and scen.policy.source == "unavailable":
        lines += ["", "_Guideline references are unavailable for this report._"]
    elif scen.policy and scen.policy.note:
        lines += ["", f"_{scen.policy.note}_"]

    lines += ["", DISCLAIMER, "", WHAT_IF_OFFER]
    return "\n".join(lines)
