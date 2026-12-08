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

# Policy service (policy/main.py): cited Selling/Servicing Guide passages. Empty = use the stand-in.
POLICY_URL = os.environ.get("POLICY_URL", "").strip().rstrip("/")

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

# Loop limits (stopping rules from the design review)
MAX_ROUNDS = int(os.environ.get("MAX_ROUNDS", "6"))        # scenarios per session
SUGGEST_LEVERS = os.environ.get("SUGGEST_LEVERS", "on").lower() not in ("off", "0", "false")  # scenario fan-out
MAX_SUGGESTIONS = int(os.environ.get("MAX_SUGGESTIONS", "3"))
NARRATIVE_MAX_WORDS = int(os.environ.get("NARRATIVE_MAX_WORDS", "250"))  # Critic rule 8, LLM drafts only
READABILITY_MAX_GRADE = float(os.environ.get("READABILITY_MAX_GRADE", "10"))  # Critic rule 10; the prompt aims for 8
MAX_REVISIONS = int(os.environ.get("MAX_REVISIONS", "2"))  # Explainer-Critic rounds per report (design §7.6)

# Traffic-light thresholds for "Can you get approved?" (best lender approval odds).
# PLACEHOLDERS for the team to set.
APPROVAL_GREEN = _float("APPROVAL_GREEN", 0.80)
APPROVAL_YELLOW = _float("APPROVAL_YELLOW", 0.60)

# Minimum historical applications for a lender to count toward the approval signal (D8).
MIN_LENDER_APPLICATIONS = int(os.environ.get("MIN_LENDER_APPLICATIONS", "200"))

# Escalation and stopping rules (design.md §7.7, §7.8)
MAX_INTAKE_TURNS = int(os.environ.get("MAX_INTAKE_TURNS", "8"))      # then a counselor takes over
NO_PROGRESS_ROUNDS = int(os.environ.get("NO_PROGRESS_ROUNDS", "2"))  # unchanged rounds before offering to wrap up
MATERIAL_ODDS_CHANGE = _float("MATERIAL_ODDS_CHANGE", 0.02)          # 2 points of approval odds
SPECIALIST_TIMEOUT_S = _float("SPECIALIST_TIMEOUT_S", 30.0)          # per specialist call (join timeout)

# LLM (Claude). NAVIGATOR_LLM: "on", "off", or "auto" (on when ANTHROPIC_API_KEY is set).
# Tests force "off"; every LLM agent then uses its rule-based fallback.
NAVIGATOR_LLM = os.environ.get("NAVIGATOR_LLM", "auto").strip().lower()
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-opus-5-5")            # Intake, Explainer, action plan
# The Explainer writes the most text per session; set EXPLAINER_MODEL=claude-haiku-5-5 to keep it cheap.
EXPLAINER_MODEL = os.environ.get("EXPLAINER_MODEL", "").strip() or LLM_MODEL
CRITIC_MODEL = os.environ.get("CRITIC_MODEL", "claude-sonnet-5-5")    # different model reviews the work (D6)
# The choices a UI offers (cheapest first); any model ID works through the env vars above.
MODEL_CHOICES = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
LLM_TIMEOUT_S = _float("LLM_TIMEOUT_S", 60.0)


def llm_enabled() -> bool:
    if NAVIGATOR_LLM == "on":
        return True
    if NAVIGATOR_LLM == "off":
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY"))

# Service area (D12): DC metro county FIPS codes. SERVICE_AREA=any turns the check off.
DC_METRO_FIPS = frozenset({
    "11001",                                   # District of Columbia
    "24031", "24033", "24021", "24017",        # MD: Montgomery, Prince George's, Frederick, Charles
    "51013", "51059", "51107", "51153",        # VA: Arlington, Fairfax, Loudoun, Prince William
    "51510", "51610", "51600", "51683", "51685",  # VA cities: Alexandria, Falls Church, Fairfax, Manassas, Manassas Park
})
SERVICE_AREA_ENFORCED = os.environ.get("SERVICE_AREA", "dc_metro").strip().lower() != "any"
