"""Figures derived from a BorrowerProfile. Plain arithmetic and lookups; no LLM, no model.

Each part of the housing payment uses the best source available:
  property tax   the listing's figure > county average (ACS) > state average > fallback rate
  insurance      the borrower's quote > estimate (house or condo rate)
  mortgage ins.  none at LTV <= 80 > flat override if set > estimate from the rate card for LTV and credit score
"""
from __future__ import annotations

from typing import Optional

from . import mortgage_insurance, property_tax
from .schema import Assumptions, BorrowerProfile, Derived, PropertyType


def monthly_payment(principal: float, annual_rate_pct: float, term_months: int) -> float:
    """Standard fully amortizing principal-and-interest payment."""
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return principal / term_months
    return principal * r / (1 - (1 + r) ** -term_months)


def fannie_property_type(profile: BorrowerProfile) -> tuple[str, Optional[str]]:
    p = profile.purchase
    if p.property_type == PropertyType.SINGLE_FAMILY:
        return "SF", None
    if p.property_type in (PropertyType.CONDO, PropertyType.TOWNHOUSE_CONDO):
        return "CO", None
    if p.property_type == PropertyType.TOWNHOUSE:   # Intake normally resolves this before any report
        return "PU", "Townhouse ownership not given; treated as a planned unit development (PUD)."
    return "PU", None                                # TOWNHOUSE_PUD


def _property_tax(profile, a, price) -> tuple[Optional[float], Optional[str], bool]:
    """(monthly tax, source, is_estimate)"""
    p = profile.purchase
    if p.annual_property_tax is not None:
        return p.annual_property_tax / 12, "your listing", False
    found = property_tax.lookup(p.target_county_fips, p.target_state)
    if found:
        rate, where = found
        return price * rate / 100 / 12, f"{where}: {rate:.2f}% of value a year", True
    if a.property_tax_rate_pct is not None:
        return (price * a.property_tax_rate_pct / 100 / 12,
                f"assumed {a.property_tax_rate_pct}% of value a year; no local average found", True)
    return None, None, True


def _insurance(profile, a, price, code) -> tuple[Optional[float], Optional[str], bool]:
    p = profile.purchase
    if p.annual_insurance is not None:
        return p.annual_insurance / 12, "your quote", False
    if code == "CO":
        rate, kind = a.insurance_rate_condo_pct, "condo unit-owner policy"
    else:
        rate, kind = a.insurance_rate_pct, "homeowner's policy"
    if rate is None:
        return None, None, True
    return price * rate / 100 / 12, f"estimate, {kind} at {rate}% of price a year", True


def _mortgage_insurance(profile, a, loan, ltv) -> tuple[Optional[float], str, list[str]]:
    if ltv <= 80:
        return 0.0, "not needed (loan-to-value 80% or less)", []
    if a.mi_rate_pct is not None:
        return loan * a.mi_rate_pct / 100 / 12, f"assumed flat {a.mi_rate_pct}% of the loan a year", []
    p, b = profile.purchase, profile.borrower
    rate, notes = mortgage_insurance.annual_rate_pct(ltv, b.credit_score, p.units, p.loan_term_months)
    return loan * rate / 100 / 12, f"{mortgage_insurance.SOURCE}: {rate:.2f}% of the loan a year", notes


def derive(profile: BorrowerProfile, assumptions: Optional[Assumptions] = None) -> Derived:
    a = assumptions or Assumptions()
    p, f = profile.purchase, profile.finances
    price = p.purchase_price
    loan = max(price - p.down_payment, 0.0)
    ltv = 100 * loan / price
    monthly_income = f.annual_income / 12
    debts = sum(d.monthly_payment for d in f.monthly_debts)
    code, note = fannie_property_type(profile)
    notes = [note] if note else []

    pi = None if a.interest_rate_pct is None else monthly_payment(loan, a.interest_rate_pct, p.loan_term_months)
    tax, tax_src, tax_est = _property_tax(profile, a, price)
    ins, ins_src, ins_est = _insurance(profile, a, price, code)
    mi, mi_src, mi_notes = _mortgage_insurance(profile, a, loan, ltv)
    notes += mi_notes

    sources = {}
    if pi is not None:
        sources["principal_interest"] = f"assumed {a.interest_rate_pct}% interest rate"
    for key, src in (("property_tax", tax_src), ("insurance", ins_src), ("mortgage_insurance", mi_src)):
        if src:
            sources[key] = src
    if p.hoa_monthly:
        sources["hoa"] = "your figure"

    missing = [name for name, v in [("principal and interest", pi), ("property tax", tax),
                                    ("homeowner's insurance", ins)] if v is None]
    estimated = sum(v for v, est in ((tax, tax_est), (ins, ins_est), (mi, True)) if v and est)

    housing = front = back = None
    if pi is not None:
        housing = pi + (tax or 0) + (ins or 0) + (mi or 0) + p.hoa_monthly
        if monthly_income > 0:
            front = round(100 * housing / monthly_income, 1)
            back = round(100 * (housing + debts) / monthly_income, 1)

    r2 = lambda x: None if x is None else round(x, 2)
    return Derived(
        loan_amount=round(loan, 2),
        ltv_pct=round(ltv, 2),
        cltv_pct=round(100 * (loan + p.second_loan_amount) / price, 2),
        down_payment_pct=round(100 * p.down_payment / price, 2),
        fannie_property_type=code,
        monthly_income=round(monthly_income, 2),
        monthly_debt_payments=round(debts, 2),
        assumptions=a,
        est_principal_interest=r2(pi), est_property_tax=r2(tax), est_insurance=r2(ins),
        est_mortgage_insurance=r2(mi), hoa_monthly=p.hoa_monthly,
        est_housing_payment=r2(housing), payment_not_included=missing,
        payment_sources=sources, estimated_parts_monthly=r2(estimated),
        front_end_dti_pct=front, dti_pct=back,
        cash_after_down_payment=round(f.savings - p.down_payment, 2),
        notes=notes,
    )
