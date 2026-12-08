"""Policy: the guideline passages this case raises, cited from the Fannie Mae guides.

Calls the Policy service (policy/main.py, POST /cite) when POLICY_URL is set. The service
decides which topics apply from the case's figures (LTV, DTI, property type, ...) and
returns verbatim excerpts with their topic IDs, from the Selling Guide and the Servicing
Guide (hybrid BM25 + embedding retrieval over a prebuilt index).

- POLICY_URL set, service fails or times out: "unavailable", and the report says the
  guideline references are unavailable. No placeholder text stands in for a real rule.
- POLICY_URL empty (development): the STAND-IN placeholders below, labelled as such.
"""
from __future__ import annotations

import logging

import httpx

from mrn_shared import Citation, PolicyResult

from .. import config
from ._common import current, dump

log = logging.getLogger(__name__)
SG = "Fannie Mae Selling Guide"


def situation(scen) -> dict:
    """The case as the Policy service reads it (policy/policyrag/situations.py: Situation)."""
    b, p, d = scen.profile.borrower, scen.profile.purchase, scen.derived
    return {
        "loan_type": p.loan_type,
        "property_type": p.property_type.value,
        "fannie_property_type": d.fannie_property_type,
        "ltv_pct": d.ltv_pct,
        "cltv_pct": d.cltv_pct,
        "dti_pct": d.dti_pct,                       # back-end; None without an interest rate
        "first_time_buyer": b.first_time_buyer,
        "purchase_price": p.purchase_price,
        "cash_after_down_payment": d.cash_after_down_payment,
        "units": p.units,
    }


def _from_service(scen) -> PolicyResult:
    r = httpx.post(f"{config.POLICY_URL}/cite", json=situation(scen), timeout=config.SPECIALIST_TIMEOUT_S)
    r.raise_for_status()
    body = r.json()
    cites = [Citation(source=c["source"], section=c["section"], excerpt=c["excerpt"], why=c.get("why"))
             for c in body["citations"]]
    return PolicyResult(source="service", citations=cites, note=body.get("note"))


def _stand_in(scen) -> PolicyResult:
    """STAND-IN placeholders, used only when POLICY_URL is empty."""
    p, d = scen.profile.purchase, scen.derived
    cites = [Citation(source=SG, section="(stand-in)",
                      excerpt="Placeholder: the Policy agent will cite the eligibility passages for this purchase.")]
    if d.ltv_pct > 80:
        cites.append(Citation(source=SG, section="(stand-in)",
                              excerpt="Placeholder: down payments under 20% normally mean mortgage insurance; "
                                      "the Policy agent will cite the exact passage."))
    if d.fannie_property_type == "CO" or p.property_type.value == "townhouse":   # condo, condo townhouse, or not yet known
        cites.append(Citation(source=SG, section="(stand-in)",
                              excerpt="Placeholder: condo (and some townhouse) purchases involve a project "
                                      "eligibility review; the Policy agent will cite the exact passage."))
    return PolicyResult(source="stub", citations=cites,
                        note="Placeholder guideline references: the Policy service isn't connected.")


def policy(state):
    scen = current(state)
    if config.POLICY_URL:
        try:
            result = _from_service(scen)
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
            log.warning("Policy service unavailable (%s)", type(e).__name__)
            result = PolicyResult(source="unavailable", note=f"Policy service unavailable ({type(e).__name__})")
    else:
        log.info("POLICY_URL not set; using stand-in citations")
        result = _stand_in(scen)
    return {"policy": dump(result)}
