"""The orchestrator's side of Lender Match and Risk, without the services running.

Each agent is a plain function: agent(state) -> {"lender_match": ...} or {"risk": ...}.
These tests call it directly, outside the graph, with the HTTP call replaced by a fake,
so they check:
- what we send: the request Peter's service expects, built from the borrower's numbers;
- what we read: the service's reply turned into the shared schema;
- what happens when the service is down: stand-in results, never a crash.
The services themselves are tested in lender_match/tests and risk/tests.
"""
import copy
import importlib.util
from pathlib import Path

import httpx
import pytest
from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD

from mrn_shared import BorrowerProfile, Scenario, derive
from navigator import config
from navigator.agents import lender_match as lm
from navigator.agents import risk as rk
from navigator.core.case import dump

ROOT = Path(__file__).resolve().parents[2]


def scenario(**purchase):
    p = copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD)
    p["purchase"].update(purchase)
    prof = BorrowerProfile.model_validate(p)
    return Scenario(id=0, label="Baseline", profile=prof, derived=derive(prof, config.assumptions()))


def state(scen):
    return {"scenario": dump(scen)}


class FakeHTTP:
    """Stands in for httpx.post: records the request and returns a canned reply (or raises)."""

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, url, json, timeout):
        self.calls.append((url, json))
        if self.error:
            raise self.error
        return httpx.Response(200, json=self.reply, request=httpx.Request("POST", url))


# --- Lender Match -----------------------------------------------------------------------------

LM_REPLY = {"recommendations": [
    {"rank": 1, "lei": "549300UXY7OP0IC38293", "approval_probability": 0.97, "lender_name": "Northpointe Bank",
     "historical_approval_rate": 0.92, "historical_application_count": 3431, "confidence": "high"},
    {"rank": 2, "lei": "5493006L4FQIQFVFNS72", "approval_probability": 0.91, "lender_name": None,
     "historical_approval_rate": None, "historical_application_count": None, "confidence": "low"}]}


def test_lender_match_request_uses_the_borrowers_numbers():
    s = scenario()
    body = lm._payload(s)
    assert body["state_code"] == "MD" and body["county_code"] == "24031"
    assert body["loan_amount"] == 382500 and body["income"] == 120000 and body["property_value"] == 450000
    assert body["debt_to_income_ratio"] == pytest.approx(s.derived.dti_pct)
    assert body["model_variant"] == "B"                     # never the model that uses protected traits
    assert not {"derived_race", "derived_sex", "derived_ethnicity", "applicant_age"} & body.keys()


def test_lender_match_request_maps_fha_and_county_name():
    body = lm._payload(scenario(loan_type="fha", target_county_fips=None))
    assert body["loan_type"] == 2 and body["county_name"] == "Montgomery County" and "county_code" not in body


def test_lender_match_request_passes_the_services_own_validation():
    """Contract test: the request is valid for Peter's schema (lender_match/schemas.py)."""
    spec = importlib.util.spec_from_file_location("lm_schemas", ROOT / "lender_match" / "schemas.py")
    schemas = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(schemas)
    for s in (scenario(), scenario(loan_type="fha", target_county_fips=None)):
        schemas.BorrowerProfile.model_validate(lm._payload(s))


def test_lender_match_reads_the_service_reply(monkeypatch):
    fake = FakeHTTP(LM_REPLY)
    monkeypatch.setattr(config, "LENDER_MATCH_URL", "http://lm")
    monkeypatch.setattr(lm.httpx, "post", fake)
    out = lm.lender_match(state(scenario()))["lender_match"]
    assert fake.calls[0][0] == "http://lm/recommend"
    assert out["source"] == "service" and out["best_approval_probability"] == 0.97
    first = out["lenders"][0]
    assert first["name"] == "Northpointe Bank" and first["historical_applications"] == 3431
    assert out["lenders"][1]["name"] is None


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_lender_match_falls_back_to_stand_ins_when_the_service_is_down(monkeypatch, error):
    monkeypatch.setattr(config, "LENDER_MATCH_URL", "http://lm")
    monkeypatch.setattr(lm.httpx, "post", FakeHTTP(error=error))
    out = lm.lender_match(state(scenario()))["lender_match"]
    assert out["source"] == "stub" and out["note"] == lm.STAND_IN_NOTE and len(out["lenders"]) == 5


def test_lender_match_without_a_url_never_calls_the_network(monkeypatch):
    fake = FakeHTTP(LM_REPLY)
    monkeypatch.setattr(lm.httpx, "post", fake)
    assert lm.lender_match(state(scenario()))["lender_match"]["source"] == "stub" and not fake.calls


# --- Risk -------------------------------------------------------------------------------------

RISK_REPLY = {"assessed": True, "probability": 0.031, "tier": "elevated",
              "reasons": [{"group": "credit", "text": "Credit score", "hint": "Raise your score", "contribution": 0.4},
                          {"group": "dti", "text": "Debt-to-income", "contribution": 0.2}],
              "market_reason": {"group": "market", "text": "Mortgage rates", "contribution": 0.1},
              "warnings": ["mortgage rate above the training range"], "note": None}


def test_risk_request_uses_the_borrowers_numbers():
    s = scenario()
    body = rk.payload(s)
    assert body == {**body, "borrower_fico": 715, "ltv": pytest.approx(85.0), "loan_amount": 382500,
                    "num_borrowers": 1, "num_units": 1, "loan_term_months": 360, "property_type": "PU",
                    "first_time_buyer": "Y", "state": "MD", "loan_type": "conventional"}
    assert body["dti"] == pytest.approx(s.derived.dti_pct)


def test_risk_request_values_are_ones_the_service_accepts():
    body = rk.payload(scenario())
    assert 300 <= body["borrower_fico"] <= 850 and 0 < body["ltv"] <= 200
    assert body["property_type"] in ("SF", "PU", "CO", "CP", "MH")      # risk/main.py RiskRequest


def test_risk_reads_the_service_reply(monkeypatch):
    fake = FakeHTTP(RISK_REPLY)
    monkeypatch.setattr(config, "RISK_URL", "http://risk")
    monkeypatch.setattr(rk.httpx, "post", fake)
    out = rk.risk(state(scenario()))["risk"]
    assert fake.calls[0][0] == "http://risk/score"
    assert out["source"] == "service" and out["tier"] == "elevated" and out["probability"] == 0.031
    assert out["top_factors"] == ["Credit score", "Debt-to-income"]
    assert out["suggestions"] == ["Raise your score"]                   # only reasons with a hint
    assert out["market_factor"] == "Mortgage rates" and out["warnings"]


def test_risk_falls_back_to_stand_ins_when_the_service_is_down(monkeypatch):
    monkeypatch.setattr(config, "RISK_URL", "http://risk")
    monkeypatch.setattr(rk.httpx, "post", FakeHTTP(error=httpx.ConnectError("refused")))
    out = rk.risk(state(scenario()))["risk"]
    assert out["source"] == "stub" and out["note"] == rk.STAND_IN_NOTE


def test_risk_stand_in_does_not_score_fha():
    out = rk.risk(state(scenario(loan_type="fha")))["risk"]
    assert out["assessed"] is False and "FHA" in out["note"]
