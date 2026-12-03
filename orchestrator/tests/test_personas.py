"""Demo personas (M1): each runs end to end and shows what it's meant to show (stand-ins, no LLM)."""
import copy

import pytest
from sample_profiles import PERSONAS

import demo

NAMES = list(PERSONAS)


def baseline(case):
    return case["scenarios"][0]


@pytest.mark.parametrize("name", NAMES)
def test_every_persona_runs_end_to_end_with_its_scripted_replies(name):
    case = demo.run(name, printer=lambda out: None)
    p = PERSONAS[name]
    assert case["status"] == "signed_off" and case["action_plan"]
    assert len(case["scenarios"]) == 1 + len(p["what_ifs"])
    # "approved": escalated to the counselor (e.g. a red signal), who approved it
    assert all(s["report"]["status"] in ("passed", "approved") for s in case["scenarios"])


@pytest.mark.parametrize("name", NAMES)
def test_baseline_signals_match_what_the_persona_is_for(name):
    r = baseline(demo.run(name, rounds=0, printer=lambda out: None))["report"]
    expect = PERSONAS[name]["expect"]
    assert (r["approval_signal"], r["sustainability_signal"]) == (expect["approval"], expect["sustainability"])


def test_fha_persona_runs_lender_match_but_not_risk():
    s = baseline(demo.run("fha", rounds=0, printer=lambda out: None))
    assert s["lender_match"]["best_approval_probability"] and s["risk"]["assessed"] is False


def test_high_dti_persona_has_a_what_if_that_lowers_dti():
    case = demo.run("high_dti", printer=lambda out: None)
    before, after = case["scenarios"][0]["derived"]["dti_pct"], case["scenarios"][1]["derived"]["dti_pct"]
    assert before > 43 > after


def test_missing_info_persona_makes_intake_ask_before_any_agent_runs(session):
    s = session(profile=copy.deepcopy(PERSONAS["missing_info"]["profile"]))
    assert s.pause["type"] == "intake_questions"
    assert "finances.annual_income" in [q["field"] for q in s.pause["questions"]]
    assert not s.out.get("case", {}).get("scenarios")


def test_condo_persona_gets_condo_citations():
    s = baseline(demo.run("dc_condo", rounds=0, printer=lambda out: None))
    assert any("project eligibility" in c["excerpt"] for c in s["policy"]["citations"])
