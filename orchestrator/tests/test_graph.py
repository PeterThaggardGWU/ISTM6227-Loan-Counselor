"""End-to-end loop with stand-in specialists and the LLM off."""
import copy

from navigator import config
from navigator.core.routing import agents_to_rerun


def test_baseline_runs_every_agent_then_waits_for_the_borrower(session):
    s = session()
    assert s.pause["type"] == "report" and s.pause["role"] == "borrower"
    scen = s.scenarios[0]
    assert scen["rerun"] == ["lender_match", "risk", "policy"] and scen["kind"] == "baseline"
    assert scen["lender_match"] and scen["risk"] and scen["policy"] and scen["report"]
    assert scen["report"]["status"] == "passed" and scen["report"]["writer"] == "template"
    assert s.case["status"] == "awaiting_borrower"
    assert s.event_kinds()[:2] == ["intake_complete", "ran_agents"]


def test_down_payment_what_if_reruns_all_three_agents(session):
    s = session().resume({"action": "what_if", "changes": {
        "purchase.down_payment": 90000, "finances.remove_debt": "car loan"}})
    base, wi = s.scenarios
    assert wi["rerun"] == ["lender_match", "risk", "policy"] and wi["kind"] == "what_if"
    assert wi["derived"]["ltv_pct"] == 80.0
    assert wi["derived"]["dti_pct"] < base["derived"]["dti_pct"]
    assert not any("mortgage insurance" in c["excerpt"] for c in wi["policy"]["citations"])
    assert "What changed since" in wi["report"]["markdown"]


def test_credit_score_what_if_reruns_risk_and_lender_match_and_carries_policy(session):
    s = session().resume({"action": "what_if", "changes": {"borrower.credit_score": 640}})
    base, wi = s.scenarios
    assert wi["rerun"] == ["lender_match", "risk"]               # MI rate changes DTI
    assert wi["policy"] == base["policy"]                       # carried over, not rerun
    assert wi["derived"]["est_mortgage_insurance"] > base["derived"]["est_mortgage_insurance"]
    assert wi["risk"]["tier"] == "moderate" and "Credit score" in wi["risk"]["top_factors"]


def test_savings_change_reruns_no_model_only_policy(session):
    # savings feed the reserves guideline (cash after the down payment), not any model
    s = session().resume({"action": "what_if", "changes": {"finances.savings": 100000}})
    assert s.scenarios[1]["rerun"] == ["policy"] and s.scenarios[1]["report"] is not None
    assert s.scenarios[1]["lender_match"] == s.scenarios[0]["lender_match"]


def test_paying_off_a_debt_reruns_policy_because_dti_changes(session):
    s = session().resume({"action": "what_if", "changes": {"finances.remove_debt": "car loan"}})
    assert "policy" in s.scenarios[1]["rerun"]


def test_done_goes_to_action_plan_then_counselor_signoff(session):
    s = session().resume({"action": "done"})
    assert s.pause["type"] == "counselor_signoff" and s.pause["role"] == "counselor"
    assert s.case["ended_reason"] == "done"
    assert s.case["action_plan"][-1].startswith("Review this plan with your housing counselor")
    s.resume({"action": "approve", "note": "Discussed credit reports."})
    assert s.pause is None
    assert s.case["status"] == "signed_off"
    assert s.case["counselor_notes"][0]["text"] == "Discussed credit reports."


def test_give_up_still_ends_with_a_plan(session):
    s = session().resume({"action": "give_up"})
    assert s.case["ended_reason"] == "gave_up" and s.case["status"] == "gave_up"
    assert s.pause["type"] == "counselor_signoff" and s.case["action_plan"]


def test_unknown_field_reruns_every_agent():
    assert agents_to_rerun(["purchase.something_new"]) == ["lender_match", "risk", "policy"]


def test_report_shows_the_full_housing_payment_and_back_end_dti(session):
    s = session()
    d = s.scenarios[0]["derived"]
    assert d["est_property_tax"] and d["est_insurance"] and d["est_mortgage_insurance"] and d["hoa_monthly"] == 100
    assert "typical mortgage insurance prices" in d["payment_sources"]["mortgage_insurance"]
    assert d["dti_pct"] > d["front_end_dti_pct"]
    md = s.scenarios[0]["report"]["markdown"]
    assert "Estimated monthly housing payment" in md and "for housing alone" in md and "is estimated" in md


def test_risk_payload_matches_the_model_inputs():
    from mrn_shared import BorrowerProfile, Scenario, derive
    from navigator.agents.risk import payload
    from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD
    prof = BorrowerProfile.model_validate(copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD))
    scen = Scenario(id=0, label="x", profile=prof, derived=derive(prof, config.assumptions()))
    body = payload(scen)
    assert body["property_type"] == "PU" and body["first_time_buyer"] == "Y" and body["state"] == "MD"
    assert body["borrower_fico"] == 715 and body["dti"] == scen.derived.dti_pct and body["cltv"] == 85.0
