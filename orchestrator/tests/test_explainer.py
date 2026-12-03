"""Signals are computed by rule; facts cover every number; comparisons need like sources."""
import copy

from mrn_shared import (BorrowerProfile, LenderMatchResult, LenderOption, RiskResult, Scenario, Signal, derive)
from navigator import config
from navigator.explainer.facts import FACTOR_CONTEXT, build_facts
from navigator.explainer.signals import approval_odds, approval_signal, sustainability_signal
from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD


def scen(credit=715, income=None, lenders=None, risk=None):
    d = copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD)
    d["borrower"]["credit_score"] = credit
    if income:
        d["finances"]["annual_income"] = income
    prof = BorrowerProfile.model_validate(d)
    return Scenario(id=0, label="Baseline", profile=prof, derived=derive(prof, config.assumptions()),
                    lender_match=lenders, risk=risk)


def lm(*probs, apps=None):
    return LenderMatchResult(source="service", lenders=[
        LenderOption(lei=f"L{i}", name=f"Lender {i}", approval_probability=p,
                     historical_applications=(apps[i] if apps else None)) for i, p in enumerate(probs)])


def test_approval_uses_mean_of_top_three_not_the_max():                  # D8 / B8
    odds, n = approval_odds(lm(0.99, 0.70, 0.65, 0.60))
    assert n == 3 and round(odds, 3) == 0.78


def test_lenders_with_little_history_are_left_out():
    odds, _ = approval_odds(lm(0.99, 0.70, 0.65, 0.60, apps=[10, 500, 500, 500]))
    assert round(odds, 3) == 0.65


def test_low_credit_caps_approval_at_yellow():                           # E-M7
    assert approval_signal(scen(credit=600, lenders=lm(0.95, 0.94, 0.93))).signal == Signal.YELLOW


def test_dti_above_50_raises_sustainability_to_yellow():
    s = scen(income=55000, risk=RiskResult(source="service", assessed=True, tier="low"))
    assert s.derived.dti_pct > 50
    assert sustainability_signal(s).signal == Signal.YELLOW


def test_unavailable_lender_match_is_not_assessed():
    s = scen(lenders=LenderMatchResult(source="unavailable", note="down"))
    assert approval_signal(s).signal == Signal.NOT_ASSESSED


def test_no_comparison_between_different_sources():                      # E-O6
    parent = scen(lenders=LenderMatchResult(source="stub", lenders=lm(0.9).lenders))
    parent.id, child = 0, scen(lenders=lm(0.8))
    child.id, child.parent_id = 1, 0
    facts = build_facts(child, parent, approval_signal(child), sustainability_signal(child))
    assert "previous_approval_odds" not in facts


def test_facts_carry_payment_parts_risk_context_and_what_if_ideas():
    rk = RiskResult(source="service", assessed=True, tier="moderate", top_factors=["Credit score"],
                    suggestions=["Raising your credit score would help most."], warnings=["Outside training range."])
    s = scen(lenders=lm(0.9), risk=rk)
    facts = build_facts(s, None, approval_signal(s), sustainability_signal(s))
    assert facts["housing_payment"].startswith("$") and "Property tax" in facts["payment_property_tax"]
    assert facts["dti_housing_only"].endswith("%") and facts["payment_estimated_part"].startswith("$")
    assert facts["risk_factor_1"] == f"Credit score: {FACTOR_CONTEXT['Credit score']}"
    assert facts["risk_suggestion_1"] and facts["risk_warning_1"] == "Outside training range."
    assert any("20% or more" in v for k, v in facts.items() if k.startswith("what_if_idea_"))


def test_what_if_ideas_dont_promise_fha_mortgage_insurance_ends_at_20_percent():
    from navigator.explainer.facts import what_if_ideas
    conv = scen()                                                     # 15% down, conventional
    assert any("removes mortgage insurance" in i for i in what_if_ideas(conv))
    d = copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD)
    d["purchase"]["loan_type"] = "fha"
    prof = BorrowerProfile.model_validate(d)
    fha = Scenario(id=0, label="Baseline", profile=prof, derived=derive(prof, config.assumptions()))
    ideas = what_if_ideas(fha)
    assert not any("removes mortgage insurance" in i for i in ideas)
    assert any("FHA" in i for i in ideas)


def test_facts_give_the_reason_a_signal_is_not_assessed():
    from navigator.explainer.facts import build_facts
    d = copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD)
    d["purchase"]["loan_type"] = "fha"
    prof = BorrowerProfile.model_validate(d)
    s = Scenario(id=0, label="Baseline", profile=prof, derived=derive(prof, config.assumptions()),
                 risk=RiskResult(source="stub", assessed=False,
                                 note="Risk covers conventional loans only (FHA not assessed)."))
    facts = build_facts(s, None, approval_signal(s), sustainability_signal(s))
    assert facts["sustainability_signal"] == "not_assessed"
    assert "conventional loans only" in facts["sustainability_note_1"]
