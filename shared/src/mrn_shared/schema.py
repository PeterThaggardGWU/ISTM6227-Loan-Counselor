"""
Case-file schema for Mortgage Readiness Navigator — DRAFT v0.1.

Every component reads and writes these structures:
  - Intake fills a BorrowerProfile.
  - Each round of the loop is a Scenario: one version of the profile, the figures
    derived from it, and the results each agent computed from it.
  - The CaseFile holds every scenario, so the Explainer can compare rounds and the
    Orchestrator can rerun only the agents a change affects.

Fields marked PROVISIONAL depend on the Risk model, which is still being designed
(an origination-time model trained in MRI; see risk/README.md).
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

__all__ = [
    "PropertyType", "Debt", "Borrower", "Finances", "Purchase", "BorrowerProfile",
    "Assumptions", "Derived", "LenderOption", "LenderMatchResult", "RiskResult", "Citation",
    "PolicyResult", "Signal", "Report", "Scenario", "CaseFile",
]


# ── Borrower profile (what Intake collects) ───────────────────────────────────

class PropertyType(str, Enum):
    SINGLE_FAMILY = "single_family"   # detached house
    TOWNHOUSE = "townhouse"           # Fannie Mae codes it as PUD or condo: see townhouse_ownership
    CONDO = "condo"


class Debt(BaseModel):
    name: str = Field(description="What the debt is, in the borrower's words, e.g. 'car loan'")
    monthly_payment: float = Field(ge=0, description="Required monthly payment, dollars")
    balance: Optional[float] = Field(default=None, ge=0, description="Amount still owed, dollars")


class Borrower(BaseModel):
    num_borrowers: int = Field(default=1, ge=1, le=4)
    credit_score: Optional[int] = Field(
        default=None, ge=300, le=850,
        description="Lowest representative credit score among the borrowers (each borrower's "
                    "representative score: the middle of three bureau scores, or the lower of two). "
                    "Risk input; Lender Match does not use it (public HMDA data has no credit scores).")
    first_time_buyer: bool = True
    current_state: Optional[str] = Field(default=None, min_length=2, max_length=2,
                                         description="Where the borrower lives now")
    current_county_fips: Optional[str] = Field(default=None, pattern=r"^\d{5}$")


class Finances(BaseModel):
    annual_income: float = Field(ge=0, description="Gross yearly income of all borrowers, dollars")
    monthly_debts: list[Debt] = Field(default_factory=list,
                                      description="Recurring debts that will remain after closing")
    savings: float = Field(default=0, ge=0,
                           description="Cash available for down payment, closing costs and reserves")


class Purchase(BaseModel):
    target_state: str = Field(min_length=2, max_length=2, description="Two-letter state code")
    target_county_fips: Optional[str] = Field(default=None, pattern=r"^\d{5}$")
    target_county_name: Optional[str] = None
    property_type: PropertyType = PropertyType.SINGLE_FAMILY
    purchase_price: float = Field(gt=0, description="Expected price, dollars")
    down_payment: float = Field(ge=0, description="Dollars")
    second_loan_amount: float = Field(
        default=0, ge=0, description="Any second mortgage or HELOC taken at purchase, dollars (raises CLTV)")
    hoa_monthly: float = Field(default=0, ge=0, description="HOA or condo dues per month, dollars")
    annual_property_tax: Optional[float] = Field(
        default=None, ge=0,
        description="Yearly property tax from the listing, if the borrower has a specific home in mind. "
                    "Overrides the county average.")
    annual_insurance: Optional[float] = Field(
        default=None, ge=0, description="Yearly homeowner's insurance from a quote, if the borrower has one")
    townhouse_ownership: Optional[Literal["pud", "condo"]] = Field(
        default=None,
        description="For a townhouse: owned as part of a planned unit development (you own the land) "
                    "or as a condo. Intake should ask; unknown is treated as PUD.")
    loan_type: Literal["conventional", "fha"] = Field(
        default="conventional",
        description="Risk assesses conventional loans only (Decision 2); Lender Match handles both.")
    loan_term_months: int = Field(default=360, ge=60, le=480)
    occupancy: Literal["primary"] = "primary"   # scope: buyers purchasing a home to live in
    units: int = Field(default=1, ge=1, le=4)


class BorrowerProfile(BaseModel):
    borrower: Borrower = Field(default_factory=Borrower)
    finances: Finances
    purchase: Purchase


class Assumptions(BaseModel):
    """Rates used to estimate the full monthly housing payment.

    PLACEHOLDERS for the team to set (orchestrator/.env). A rate left as None is
    left out of the payment, and Derived.payment_not_included says so.
    """
    interest_rate_pct: Optional[float] = Field(default=None, description="Note rate, % per year")
    property_tax_rate_pct: Optional[float] = Field(
        default=None, description="FALLBACK % of price per year, used only when neither the listing's tax "
                                  "nor a county or state average is available")
    insurance_rate_pct: Optional[float] = Field(
        default=None, description="Homeowner's insurance for a house or PUD townhouse, % of price per year")
    insurance_rate_condo_pct: Optional[float] = Field(
        default=None, description="Condo unit-owner (HO-6) insurance, % of price per year; the HOA's master "
                                  "policy covers the building, so this is much lower")
    mi_rate_pct: Optional[float] = Field(
        default=None, description="Flat mortgage-insurance OVERRIDE, % of the loan per year. None = estimate "
                                  "from LTV and credit score (mrn_shared.mortgage_insurance)")


class Derived(BaseModel):
    """Figures computed from a profile by mrn_shared.derive(); never entered by hand."""
    loan_amount: float
    ltv_pct: float
    cltv_pct: float
    down_payment_pct: float
    fannie_property_type: Literal["SF", "PU", "CO"] = Field(
        description="Fannie Mae property-type code, as the Risk model expects")
    monthly_income: float
    monthly_debt_payments: float = Field(description="Debts other than the new housing payment")
    assumptions: Assumptions = Field(default_factory=Assumptions)
    est_principal_interest: Optional[float] = None
    est_property_tax: Optional[float] = None
    est_insurance: Optional[float] = None
    est_mortgage_insurance: Optional[float] = None
    hoa_monthly: float = 0
    est_housing_payment: Optional[float] = Field(
        default=None, description="Monthly: principal and interest + tax + insurance + mortgage insurance + HOA")
    payment_not_included: list[str] = Field(
        default_factory=list, description="Payment parts left out because their assumption is missing")
    payment_sources: dict[str, str] = Field(
        default_factory=dict, description="Where each payment part came from, in plain words")
    estimated_parts_monthly: Optional[float] = Field(
        default=None, description="Tax + insurance + mortgage insurance that rest on estimates, not the borrower's figures")
    front_end_dti_pct: Optional[float] = Field(default=None, description="Housing payment / gross monthly income")
    dti_pct: Optional[float] = Field(
        default=None,
        description="BACK-END ratio: (all other debts + full housing payment) / gross monthly income x 100. "
                    "This is the DTI the Risk model and HMDA use. None without an interest rate.")
    cash_after_down_payment: float
    notes: list[str] = Field(default_factory=list)


# ── Agent results ─────────────────────────────────────────────────────────────

Source = Literal["service", "stub"]


class LenderOption(BaseModel):
    lei: str
    name: Optional[str] = None
    approval_probability: float
    historical_approval_rate: Optional[float] = None
    historical_applications: Optional[int] = None


class LenderMatchResult(BaseModel):
    source: Source
    lenders: list[LenderOption] = Field(default_factory=list)
    best_approval_probability: Optional[float] = None
    note: Optional[str] = None


class RiskResult(BaseModel):
    """Early-delinquency risk: chance of 90+ days delinquent or foreclosure-track exit in the
    first 24 months (origination-time model trained in MRI; see risk/README.md)."""
    source: Source
    assessed: bool
    probability: Optional[float] = Field(default=None, description="Calibrated; lead with the tier")
    tier: Optional[Literal["low", "moderate", "elevated"]] = None
    top_factors: list[str] = Field(default_factory=list, description="Borrower factors raising the risk most")
    suggestions: list[str] = Field(default_factory=list, description="What the borrower could change")
    market_factor: Optional[str] = None
    warnings: list[str] = Field(default_factory=list, description="e.g. inputs outside the training range")
    note: Optional[str] = None


class Citation(BaseModel):
    source: str = Field(description="e.g. 'Fannie Mae Selling Guide'")
    section: Optional[str] = None
    excerpt: str


class PolicyResult(BaseModel):
    source: Source
    citations: list[Citation] = Field(default_factory=list)


# ── Report and case file ──────────────────────────────────────────────────────

class Signal(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"
    NOT_ASSESSED = "not_assessed"


class Report(BaseModel):
    approval_signal: Signal = Field(description="'Can you get approved?' — from Lender Match")
    sustainability_signal: Signal = Field(description="'Can you sustain the payments?' — from Risk")
    markdown: str
    citations: list[Citation] = Field(default_factory=list)
    critic_notes: list[str] = Field(default_factory=list)
    revisions: int = 0
    generated_by: str = Field(default="template", description="'template' or 'llm:<model>'")
    narrative: Optional[str] = Field(default=None, description="The LLM-written text alone, for the Critic's checks")
    fallback_reason: Optional[str] = Field(default=None, description="Why the template was used instead of the LLM")
    usage: Optional[dict] = Field(default=None, description="LLM token usage for this draft")


class Scenario(BaseModel):
    id: int
    label: str
    parent_id: Optional[int] = None
    changes: dict[str, Any] = Field(default_factory=dict,
                                    description="Dotted field path -> new value, relative to the parent")
    rerun: list[str] = Field(default_factory=list, description="Agents rerun for this scenario")
    profile: BorrowerProfile
    derived: Derived
    lender_match: Optional[LenderMatchResult] = None
    risk: Optional[RiskResult] = None
    policy: Optional[PolicyResult] = None
    report: Optional[Report] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CaseFile(BaseModel):
    session_id: str
    status: Literal["intake", "running", "awaiting_borrower", "done", "gave_up"] = "intake"
    scenarios: list[Scenario] = Field(default_factory=list)

    def current(self) -> Scenario:
        return self.scenarios[-1]

    def get(self, scenario_id: int) -> Scenario:
        return next(s for s in self.scenarios if s.id == scenario_id)
