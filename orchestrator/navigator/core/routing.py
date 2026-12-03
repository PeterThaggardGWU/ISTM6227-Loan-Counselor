"""Which agents a what-if change affects ("rerun only what changed").

Keys are dotted profile paths (see mrn_shared.schema). A change to a field not
listed here reruns every agent, which is always safe. The Explainer and Critic
run every round regardless.

Policy reads LTV, CLTV, DTI, property type, loan type, first-time-buyer status and the
cash left after the down payment (policy/policyrag/situations.py), so any change to
those reruns it. It is a local index lookup, so the rerun is cheap. Credit score is
left out on purpose: it moves DTI only through the mortgage-insurance rate (a few
dollars a month), and no Policy rule reads the score itself.
"""
from __future__ import annotations

from typing import Iterable

AGENTS = ("lender_match", "risk", "policy")
ALL = frozenset(AGENTS)

AFFECTS: dict[str, frozenset[str]] = {
    "purchase.purchase_price":     ALL,                              # LTV: mortgage insurance rules
    "purchase.down_payment":       ALL,                              # LTV: mortgage insurance rules
    "purchase.target_state":       ALL,
    "purchase.target_county_fips": ALL,
    "purchase.target_county_name": ALL,
    "purchase.property_type":      ALL,      # risk; condo rules (policy); condo insurance (DTI)
    "purchase.loan_type":          ALL,
    "purchase.loan_term_months":   ALL,                              # payment -> DTI
    "purchase.hoa_monthly":        ALL,                              # DTI (Policy: maximum DTI rule)
    "purchase.second_loan_amount": ALL,                                # CLTV
    "purchase.annual_property_tax": ALL,                              # DTI (Policy: maximum DTI rule)
    "purchase.annual_insurance":   ALL,                              # DTI (Policy: maximum DTI rule)
    "finances.annual_income":      ALL,
    "finances.monthly_debts":      ALL,
    "finances.remove_debt":        ALL,
    "finances.savings":            frozenset({"policy"}),            # reserves guideline; no model reads it
    "borrower.credit_score":       frozenset({"lender_match", "risk"}),  # risk; MI rate -> DTI (HMDA has no scores)
    "borrower.num_borrowers":      frozenset({"risk"}),
    "borrower.first_time_buyer":   frozenset({"risk", "policy"}),
}


# What a borrower (or counselor) may change in a what-if. Anything else, including
# where the borrower lives now and any field that could carry a protected trait,
# is rejected before a scenario is created (design.md E-W5, §10.1).
EDITABLE_PATHS: frozenset[str] = frozenset(AFFECTS)


def agents_to_rerun(changed_paths: Iterable[str]) -> list[str]:
    needed: set[str] = set()
    for path in changed_paths:
        needed |= AFFECTS.get(path, ALL)
    return [a for a in AGENTS if a in needed]   # stable order
