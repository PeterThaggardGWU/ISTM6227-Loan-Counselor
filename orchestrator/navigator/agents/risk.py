"""Risk: early-delinquency risk for the current scenario.

Calls the Risk service (risk/main.py, POST /score) when RISK_URL is set. Otherwise,
or if the service can't be reached, returns STAND-IN results (placeholder rules, not
the model) so the loop keeps running.
"""
from __future__ import annotations

import logging

import httpx

from mrn_shared import RiskResult

from .. import config
from ._common import current, dump

log = logging.getLogger(__name__)
STAND_IN_NOTE = ("Placeholder estimate: the payment-risk model isn't connected, so simple rules "
                 "were used instead.")


def payload(scen) -> dict:
    """Map a scenario to the Risk model's inputs (risk/model_bundle/metadata.json input_notes)."""
    b, p, d = scen.profile.borrower, scen.profile.purchase, scen.derived
    return {
        "borrower_fico": b.credit_score,       # already the lowest score; the model takes the minimum
        "dti": d.dti_pct,                      # back-end: all debts + full housing payment
        "ltv": d.ltv_pct,
        "cltv": d.cltv_pct,
        "loan_amount": d.loan_amount,
        "num_borrowers": b.num_borrowers,
        "num_units": p.units,
        "loan_term_months": p.loan_term_months,
        "property_type": d.fannie_property_type,
        "first_time_buyer": "Y" if b.first_time_buyer else "N",
        "state": p.target_state.upper(),
        "loan_type": p.loan_type,
    }


def _from_service(scen) -> RiskResult:
    r = httpx.post(f"{config.RISK_URL}/score", json=payload(scen), timeout=30)
    r.raise_for_status()
    x = r.json()
    reasons = x.get("reasons") or []
    return RiskResult(
        source="service", assessed=x["assessed"], probability=x.get("probability"), tier=x.get("tier"),
        top_factors=[y["text"] for y in reasons],
        suggestions=[y["hint"] for y in reasons if y.get("hint")],
        market_factor=(x.get("market_reason") or {}).get("text"),
        warnings=x.get("warnings") or [], note=x.get("note"))


def _stand_in(scen, note: str) -> RiskResult:
    """STAND-IN rules, not the model."""
    p, d, b = scen.profile.purchase, scen.derived, scen.profile.borrower
    if p.loan_type != "conventional":
        return RiskResult(source="stub", assessed=False, note="Risk covers conventional loans only (FHA not assessed).")
    if b.credit_score is None:
        return RiskResult(source="stub", assessed=False, note="Needs a credit score.")
    dti = d.dti_pct if d.dti_pct is not None else 0
    factors = []
    if b.credit_score < 680: factors.append("Credit score")
    if dti > 43: factors.append("Monthly debts compared with income (debt-to-income ratio)")
    if d.ltv_pct > 90: factors.append("Size of the down payment (loan-to-value)")
    tier = "elevated" if len(factors) >= 2 else "moderate" if factors else "low"
    return RiskResult(source="stub", assessed=True, tier=tier, top_factors=factors, note=note)


def risk(state):
    scen = current(state)
    if config.RISK_URL:
        try:
            result = _from_service(scen)
        except (httpx.HTTPError, KeyError, ValueError) as e:
            log.warning("Risk service unavailable (%s); using stand-in rules", type(e).__name__)
            result = _stand_in(scen, STAND_IN_NOTE)
    else:
        log.info("RISK_URL not set; using stand-in rules")
        result = _stand_in(scen, STAND_IN_NOTE)
    return {"risk": dump(result)}
