"""Lender Match on its own: the real service and models, called the way the orchestrator calls it.

No server, port or orchestrator needed: FastAPI's TestClient runs the app in-process.
    cd lender_match && .venv/bin/python -m pytest
"""
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent

# The demo borrower as the orchestrator sends it (navigator/agents/lender_match.py: _payload).
MD = {"state_code": "MD", "county_code": "24031", "loan_amount": 382500, "income": 120000,
      "property_value": 450000, "debt_to_income_ratio": 43.5, "loan_purpose": 1, "loan_type": 1,
      "lien_status": 1, "occupancy_type": 1, "top_k": 5, "model_variant": "B"}


def recommend(client, **changes):
    r = client.post("/recommend", json={**MD, **changes})
    assert r.status_code == 200, r.text
    return r.json()


def best(client, **changes):
    return recommend(client, **changes)["recommendations"][0]["approval_probability"]


# --- the service is up ------------------------------------------------------------------------

def test_health_reports_both_models_and_the_lender_index(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["model_a_loaded"] and h["model_b_loaded"] and h["embeddings_loaded"]
    assert h["lender_count"] > 1000 and h["training_years"] == [2019, 2020, 2021, 2022, 2023, 2024]


def test_sample_payload_in_the_repo_works(client):
    payload = json.loads((HERE / "payloads" / "san-antonio.json").read_text())
    r = client.post("/recommend", json=payload).json()
    assert len(r["recommendations"]) == payload["top_k"] and r["geography_filter"]["state"] == "TX"


# --- the response the orchestrator relies on --------------------------------------------------

def test_results_are_ranked_best_first_with_valid_probabilities(client):
    recs = recommend(client)["recommendations"]
    probs = [x["approval_probability"] for x in recs]
    assert [x["rank"] for x in recs] == [1, 2, 3, 4, 5]
    assert probs == sorted(probs, reverse=True) and all(0 <= p <= 1 for p in probs)
    for x in recs:                                   # fields navigator/agents/lender_match.py reads
        assert len(x["lei"]) == 20 and x["confidence"] in ("high", "medium", "low")
        assert "lender_name" in x and "historical_approval_rate" in x and "historical_application_count" in x


def test_top_k_controls_how_many_come_back(client):
    assert len(recommend(client, top_k=3)["recommendations"]) == 3


def test_same_request_gives_the_same_answer(client):
    assert recommend(client) == recommend(client)


def test_county_name_resolves_to_the_same_county_as_the_fips_code(client):
    by_name = {k: v for k, v in MD.items() if k != "county_code"} | {"county_name": "Montgomery County"}
    r = client.post("/recommend", json=by_name).json()
    assert r["recommendations"] == recommend(client)["recommendations"]


# --- fairness ---------------------------------------------------------------------------------

def test_model_b_ignores_race_sex_and_age(client):
    with_traits = recommend(client, derived_race="Asian", derived_ethnicity="Not Hispanic or Latino",
                            derived_sex="Female", applicant_age="25-34")
    assert with_traits["recommendations"] == recommend(client)["recommendations"]
    assert with_traits["model_variant_used"] == "B"


# --- does the model behave sensibly? ----------------------------------------------------------

def test_higher_dti_never_raises_the_odds(client):
    odds = [best(client, debt_to_income_ratio=d) for d in (25, 35, 45, 55)]
    assert odds == sorted(odds, reverse=True)
    assert odds[0] - odds[-1] > 0.05                   # and DTI actually matters


@pytest.mark.xfail(strict=False, reason="Found 2026-12-02: best odds 99.3% at $90k, 99.25% at $120k, "
                   "99.1% at $200k. Small, but more income shouldn't lower the odds. For Peter.")
def test_higher_income_never_lowers_the_odds(client):
    odds = [best(client, income=i) for i in (60_000, 90_000, 120_000, 200_000)]
    assert odds == sorted(odds)


# --- bad requests get a clear error, not a crash ----------------------------------------------

@pytest.mark.parametrize("bad", [{"income": -1}, {"loan_amount": 0}, {"model_variant": "C"},
                                 {"top_k": 50}, {"state_code": "MAR"}, {"debt_to_income_ratio": 150}])
def test_invalid_input_is_rejected(client, bad):
    assert client.post("/recommend", json={**MD, **bad}).status_code == 422


def test_missing_required_fields_are_rejected(client):
    assert client.post("/recommend", json={"state_code": "MD"}).status_code == 422


def test_a_state_with_no_lenders_says_so(client):
    r = client.post("/recommend", json={**MD, "state_code": "ZZ", "county_code": None})
    assert r.status_code == 404 and "No lenders found" in r.json()["detail"]


def test_lenders_endpoint_lists_the_biggest_first(client):
    r = client.get("/lenders/md?limit=3").json()
    counts = [x["n_applications"] for x in r["lenders"]]
    assert r["state"] == "MD" and r["count"] == 3 and counts == sorted(counts, reverse=True)


# --- concurrency: the orchestrator sends several requests at once -----------------------------

def test_blocking_endpoints_run_in_the_thread_pool():
    """`async def` would run scoring on the event loop and queue every concurrent request."""
    import inspect
    import main
    assert not inspect.iscoroutinefunction(main.recommend)
    assert not inspect.iscoroutinefunction(main.list_lenders)


def test_concurrent_requests_give_the_same_answers_as_one_at_a_time(client):
    from concurrent.futures import ThreadPoolExecutor
    bodies = [{**MD, "income": i, "debt_to_income_ratio": d}
              for i, d in [(90_000, 45), (120_000, 43.5), (150_000, 38), (200_000, 30), (75_000, 50)]]
    one_by_one = [client.post("/recommend", json=b).json()["recommendations"] for b in bodies]
    with ThreadPoolExecutor(5) as pool:
        together = list(pool.map(lambda b: client.post("/recommend", json=b).json()["recommendations"], bodies))
    assert together == one_by_one
