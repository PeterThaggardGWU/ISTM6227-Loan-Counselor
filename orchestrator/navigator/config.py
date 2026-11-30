"""Settings, read from the environment (orchestrator/.env when present)."""
from __future__ import annotations

import os

try:  # python-dotenv is optional; langgraph dev also loads .env itself
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _float(name: str, default: float | None) -> float | None:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


# Where the Lender Match service runs. Empty = use the stand-in agent.
LENDER_MATCH_URL = os.environ.get("LENDER_MATCH_URL", "").strip().rstrip("/")

# Risk service (risk/main.py). Empty = use the stand-in agent.
RISK_URL = os.environ.get("RISK_URL", "").strip().rstrip("/")

# Assumptions for the full monthly housing payment, which feeds the back-end DTI that
# both Lender Match and Risk use. PLACEHOLDERS for the team to set.
#   interest rate: no default (it goes stale); set it in .env, e.g. the latest PMMS
#   30-year rate in risk/model_bundle/external_latest.json. Empty = no DTI at all.
ASSUMED_RATE_PCT = _float("ASSUMED_RATE_PCT", None)
# Property tax normally comes from the listing or the county/state average (mrn_shared.property_tax);
# this rate is only the FALLBACK when neither exists.
PROPERTY_TAX_RATE_PCT = _float("PROPERTY_TAX_RATE_PCT", 1.0)   # % of price per year
# Homeowner's insurance when the borrower has no quote. PLACEHOLDERS for the team to set.
INSURANCE_RATE_PCT = _float("INSURANCE_RATE_PCT", 0.5)               # house / PUD townhouse, % of price
INSURANCE_RATE_CONDO_PCT = _float("INSURANCE_RATE_CONDO_PCT", 0.15)  # condo unit-owner policy, % of price
# Mortgage insurance is estimated from LTV and credit score (mrn_shared.mortgage_insurance).
# Set MI_RATE_PCT only to force a flat rate instead.
MI_RATE_PCT = _float("MI_RATE_PCT", None)


def assumptions():
    from mrn_shared import Assumptions
    return Assumptions(interest_rate_pct=ASSUMED_RATE_PCT, property_tax_rate_pct=PROPERTY_TAX_RATE_PCT,
                       insurance_rate_pct=INSURANCE_RATE_PCT, insurance_rate_condo_pct=INSURANCE_RATE_CONDO_PCT,
                       mi_rate_pct=MI_RATE_PCT)

# Explainer: "template" (no LLM calls) or "llm" (Claude writes the narrative; needs ANTHROPIC_API_KEY)
EXPLAINER_MODE = os.environ.get("EXPLAINER_MODE", "template").strip().lower()
EXPLAINER_MODEL = os.environ.get("EXPLAINER_MODEL", "claude-haiku-5-5").strip()
EXPLAINER_MAX_TOKENS = int(os.environ.get("EXPLAINER_MAX_TOKENS", "1500"))

# Loop limits (stopping rules from the design review)
MAX_ROUNDS = int(os.environ.get("MAX_ROUNDS", "6"))        # scenarios per session
MAX_REVISIONS = int(os.environ.get("MAX_REVISIONS", "3"))  # Explainer-Critic rounds per report

# Traffic-light thresholds for "Can you get approved?" (best lender approval odds).
# PLACEHOLDERS for the team to set.
APPROVAL_GREEN = _float("APPROVAL_GREEN", 0.80)
APPROVAL_YELLOW = _float("APPROVAL_YELLOW", 0.60)
