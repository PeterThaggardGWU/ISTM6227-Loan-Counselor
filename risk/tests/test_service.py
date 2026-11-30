import csv
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main  # noqa: E402

client = TestClient(main.app)

BASE = {"borrower_fico": 720, "dti": 38, "ltv": 85, "loan_amount": 382500, "num_borrowers": 1,
        "property_type": "PU", "first_time_buyer": "Y", "state": "MD"}


def _golden():
    with open(ROOT / "model_bundle" / "golden_cases.csv", newline="") as f:
        return list(csv.DictReader(f))


def test_health_reports_a_passing_golden_check():
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["golden_check"]["passed"] and h["golden_check"]["cases"] == 56
    assert h["model"]["horizon_months"] == 24


@pytest.mark.parametrize("row", _golden(), ids=lambda r: r["case"])
def test_every_golden_case_reproduces_through_the_api(row):
    num = lambda k: float(row[k]) if row[k] != "" else None
    body = {k: num(k) for k in ("borrower_fico", "coborrower_fico", "dti", "ltv", "cltv", "loan_amount",
                                "pmms30", "unemp_rate", "unemp_chg_12m", "hpi_chg_12m")}
    body.update(num_borrowers=int(float(row["num_borrowers"])), num_units=int(float(row["num_units"])),
                loan_term_months=int(float(row["loan_term_months"])), property_type=row["property_type"],
                first_time_buyer=row["first_time_buyer"] or None, state=row["state"])
    body = {k: v for k, v in body.items() if v is not None or k == "first_time_buyer"}
    if "pmms30" not in body:         # the golden case scores market inputs as missing
        body["use_latest_market"] = False
    r = client.post("/score", json=body).json()
    assert r["probability"] == pytest.approx(float(row["expected_probability"]), abs=1e-9)
    assert r["tier"] == row["expected_tier"]


def test_market_inputs_come_from_the_bundle_when_not_given():
    r = client.post("/score", json=BASE).json()
    assert r["assessed"] and r["tier"] in ("low", "moderate", "elevated")
    assert r["market_inputs"]["pmms30"]["source"] == "external_latest.json"
    assert r["market_inputs"]["unemp_rate"]["as_of_month"]
    assert any("mortgage rate" in w for w in r["warnings"])          # 7.34% is above the training range


def test_better_credit_never_scores_worse():
    probs = [client.post("/score", json={**BASE, "borrower_fico": f}).json()["probability"]
             for f in (620, 660, 700, 740, 780)]
    assert probs == sorted(probs, reverse=True)


def test_reasons_are_borrower_facing_and_never_mention_state():
    r = client.post("/score", json={**BASE, "borrower_fico": 640, "dti": 49, "ltv": 97}).json()
    assert r["reasons"] and all(x["group"] != "state" for x in r["reasons"])


def test_fha_is_not_assessed_and_bad_input_is_rejected():
    assert client.post("/score", json={**BASE, "loan_type": "fha"}).json()["assessed"] is False
    assert client.post("/score", json={**BASE, "ltv": 250}).status_code == 422
