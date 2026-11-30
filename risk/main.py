"""
Risk service — early-delinquency risk for a loan that hasn't been made yet.
Mortgage Readiness Navigator · ISTM 6227

Wraps the model bundle exported by MRI (model_bundle/, SPEC §15.8). Scoring is done by
the bundle's own score_reference.py, so scores match MRI's exactly; this file only adds
an HTTP interface, market-data fill-in and warnings.

Endpoints:
  GET  /health   bundle provenance, market-data dates, and a golden-case self-check
  POST /score    one borrower's inputs -> probability, tier, reasons, warnings
  GET  /docs     Swagger UI

Run from this folder:  python main.py      (port 8001; RISK_PORT to change)
"""
from __future__ import annotations

import csv
import importlib.util
import json
import math
import os
from pathlib import Path
from typing import Literal, Optional

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel, Field

BUNDLE = Path(os.environ.get("RISK_BUNDLE") or Path(__file__).resolve().parent / "model_bundle")


def _load_reference(bundle: Path):
    spec = importlib.util.spec_from_file_location("score_reference", bundle / "score_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_ref = _load_reference(BUNDLE)
SCORER = _ref.Scorer(BUNDLE)
METADATA = json.loads((BUNDLE / "metadata.json").read_text())
EXTERNAL = json.loads((BUNDLE / "external_latest.json").read_text())
FEATURES = {f["name"]: f for f in SCORER.features}

# Plain names for warnings, keyed by model feature
FRIENDLY = {
    "fico_min": "Credit score", "dti": "Debt-to-income ratio", "orig_ltv": "Loan-to-value",
    "orig_cltv": "Combined loan-to-value", "log_orig_upb": "Loan amount", "num_borrowers": "Number of borrowers",
    "num_units": "Number of units", "orig_term": "Loan term", "pmms30_orig": "Today's 30-year mortgage rate",
    "unemp_rate_orig": "State unemployment rate", "unemp_chg_12m_orig": "Change in state unemployment",
    "hpi_chg_12m_orig": "State house-price trend",
}


def _golden_check() -> dict:
    with open(BUNDLE / "golden_cases.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    got = SCORER.score(rows)
    worst = max(abs(g["probability"] - float(r["expected_probability"])) for r, g in zip(rows, got))
    tiers_ok = all(g["tier"] == r["expected_tier"] for r, g in zip(rows, got))
    return {"cases": len(rows), "max_abs_difference": worst, "passed": worst <= _ref.TOLERANCE and tiers_ok}


GOLDEN = _golden_check()


# ── Request / response ────────────────────────────────────────────────────────

class RiskRequest(BaseModel):
    """Raw inputs, named as in the bundle (metadata.json input_notes)."""
    borrower_fico: Optional[float] = Field(default=None, ge=300, le=850)
    coborrower_fico: Optional[float] = Field(default=None, ge=300, le=850)
    dti: Optional[float] = Field(
        default=None, ge=0, le=100,
        description="BACK-END DTI in whole percent: all monthly debts INCLUDING the full housing "
                    "payment (P&I, tax, insurance, MI, HOA) / gross monthly income x 100")
    ltv: float = Field(gt=0, le=200, description="Loan-to-value, whole percent (above 100 is scored as the training edge)")
    cltv: Optional[float] = Field(default=None, gt=0, le=200, description="Defaults to ltv")
    loan_amount: float = Field(gt=0, description="Dollars")
    num_borrowers: int = Field(default=1, ge=1, le=10)
    num_units: int = Field(default=1, ge=1, le=4)
    loan_term_months: int = Field(default=360, ge=60, le=480)
    property_type: Literal["SF", "PU", "CO", "CP", "MH"] = "SF"
    first_time_buyer: Optional[Literal["Y", "N"]] = Field(default="Y", description="null = unknown")
    state: str = Field(min_length=2, max_length=2, description="Property state")
    loan_type: Literal["conventional", "fha"] = "conventional"
    # Market inputs: leave empty to use the bundle's latest values (external_latest.json)
    pmms30: Optional[float] = None
    unemp_rate: Optional[float] = None
    unemp_chg_12m: Optional[float] = None
    hpi_chg_12m: Optional[float] = None
    use_latest_market: bool = Field(
        default=True, description="Fill empty market inputs from external_latest.json; false = score them as missing")


class Reason(BaseModel):
    group: str
    text: str
    hint: Optional[str] = None
    contribution: float


class RiskResponse(BaseModel):
    assessed: bool
    probability: Optional[float] = None
    tier: Optional[Literal["low", "moderate", "elevated"]] = None
    raw_score: Optional[float] = None
    reasons: list[Reason] = []
    market_reason: Optional[Reason] = None
    market_inputs: dict = {}
    warnings: list[str] = []
    note: Optional[str] = None
    model: dict = {}


MODEL_INFO = {
    "experiment": METADATA.get("experiment"),
    "horizon_months": METADATA.get("horizon_months"),
    "question": METADATA.get("question"),
    "git_commit": (METADATA.get("git") or {}).get("commit"),
    "tiers": SCORER.tiers["cutoffs"],
}


def _market(req: RiskRequest) -> tuple[dict, list[str]]:
    state, warnings = req.state.upper(), []
    unemp = EXTERNAL.get("unemployment_by_state", {}).get(state)
    hpi = EXTERNAL.get("hpi_by_state", {}).get(state)
    latest = {
        "pmms30": (EXTERNAL["pmms30"]["value"], EXTERNAL["pmms30"]["as_of_month"]),
        "unemp_rate": (unemp["unemp_rate"], unemp["as_of_month"]) if unemp else (None, None),
        "unemp_chg_12m": (unemp["unemp_chg_12m"], unemp["as_of_month"]) if unemp else (None, None),
        "hpi_chg_12m": (hpi["hpi_chg_12m"], hpi["as_of_month"]) if hpi else (None, None),
    }
    out = {}
    for name, (value, as_of) in latest.items():
        given = getattr(req, name)
        if given is not None:
            out[name] = {"value": given, "source": "request"}
        elif not req.use_latest_market:
            out[name] = {"value": None, "source": "missing"}
            warnings.append(f"No {name} given; scored as missing.")
        else:
            out[name] = {"value": value, "source": "external_latest.json", "as_of_month": as_of}
            if value is None:
                warnings.append(f"No {name} for state {state} in the bundle; scored as missing.")
    return out, warnings


def _range_warnings(row: dict) -> list[str]:
    X = SCORER.matrix([row])[0]
    out = []
    for j, f in enumerate(SCORER.features):
        if f.get("type") != "numeric" or math.isnan(float(X[j])):
            continue
        lo, hi, x = f.get("train_min"), f.get("train_max"), float(X[j])
        if lo is not None and hi is not None and not (lo - 1e-6 <= x <= hi + 1e-6):
            shown = math.exp(x) if f["transform"] == "log" else x
            lo_s, hi_s = (math.exp(lo), math.exp(hi)) if f["transform"] == "log" else (lo, hi)
            out.append(f"{FRIENDLY.get(f['name'], f['name'])} ({shown:,.4g}) is outside the range the model "
                       f"learned from ({lo_s:,.4g}–{hi_s:,.4g}); it is scored as the nearest edge.")
    return out


def score(req: RiskRequest) -> RiskResponse:
    if req.loan_type != "conventional":
        return RiskResponse(assessed=False, note="The Risk model covers conventional loans only; FHA is not assessed.",
                            model=MODEL_INFO)
    market, warnings = _market(req)
    row = {
        "borrower_fico": req.borrower_fico, "coborrower_fico": req.coborrower_fico, "dti": req.dti,
        "ltv": req.ltv, "cltv": req.cltv if req.cltv is not None else req.ltv,
        "loan_amount": req.loan_amount, "num_borrowers": req.num_borrowers, "num_units": req.num_units,
        "loan_term_months": req.loan_term_months, "property_type": req.property_type,
        "first_time_buyer": req.first_time_buyer, "state": req.state.upper(),
        **{k: v["value"] for k, v in market.items()},
    }
    if req.borrower_fico is None and req.coborrower_fico is None:
        warnings.append("No credit score given: the score is much less informative.")
    if req.dti is None:
        warnings.append("No debt-to-income ratio given: the score is much less informative.")
    if row["state"] not in (FEATURES["state"].get("levels") or []):
        warnings.append(f"State {row['state']} was not in the training data; scored as missing.")
    warnings += _range_warnings(row)

    s = SCORER.score([row])[0]
    r = SCORER.reasons(row)
    return RiskResponse(
        assessed=True, probability=s["probability"], tier=s["tier"], raw_score=s["raw_score"],
        reasons=[Reason(**x) for x in r["borrower"]],
        market_reason=Reason(**r["market"]) if r["market"] else None,
        market_inputs=market, warnings=warnings, model=MODEL_INFO,
        note="Lead with the tier: today's market inputs can be outside the training range.")


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="MRN Risk service",
              description="Early-delinquency risk for a loan not yet made (MRI origination-time model).")


@app.get("/health")
def health():
    return {
        "status": "ok" if GOLDEN["passed"] else "degraded",
        "bundle": str(BUNDLE),
        "model": MODEL_INFO,
        "trained_with": METADATA.get("versions"),
        "lightgbm_installed": _ref.lgb.__version__,
        "market_data_as_of": {
            "pmms30": EXTERNAL["pmms30"]["as_of_month"],
            "unemployment": max(v["as_of_month"] for v in EXTERNAL["unemployment_by_state"].values()),
            "hpi": max(v["as_of_month"] for v in EXTERNAL["hpi_by_state"].values()),
        },
        "golden_check": GOLDEN,
    }


@app.post("/score", response_model=RiskResponse)
def score_endpoint(req: RiskRequest) -> RiskResponse:
    return score(req)


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=int(os.environ.get("RISK_PORT", "8001")), log_level="info")
