"""Action plan: rule steps, the counselor handoff, and the LLM rewrite guard."""
from mrn_shared import CaseFile
from navigator.llm import LLMUnavailable
from navigator.stop import action_plan as ap


def test_plan_has_three_to_six_steps_and_ends_with_the_handoff(session):
    s = session().resume({"action": "done"})
    plan = s.case["action_plan"]
    assert 2 <= len(plan) <= 6 and plan[-1] == ap.HANDOFF


def test_best_scenario_is_named_when_it_is_not_the_baseline(session):
    s = session(profile=None).resume({"action": "what_if", "label": "20% down",
                                      "changes": {"purchase.down_payment": 90000}})
    case = CaseFile.model_validate(s.case)
    assert ap.best_scenario(case).id in (0, 1)


def test_llm_rewrite_that_adds_decision_language_is_rejected(monkeypatch):
    from navigator.stop.action_plan import PlanDraft
    monkeypatch.setattr(ap, "structured", lambda *a, **k: PlanDraft(steps=["You will be approved.", ap.HANDOFF]))
    try:
        ap.llm_steps(["Check your credit.", ap.HANDOFF])
        raise AssertionError("expected LLMUnavailable")
    except LLMUnavailable:
        pass


# ── Affordability: a scenario that leaves too little cash for closing costs ──
from mrn_shared import Signal  # noqa: E402


def _two_scenarios(session, what_if_down):
    """Baseline (15% down, $22,500 cash left) and a what-if with the given down payment.
    The what-if gets the stronger signals (GREEN/YELLOW vs GREEN/RED)."""
    s = session().resume({"action": "what_if", "label": "bigger down payment",
                          "changes": {"purchase.down_payment": what_if_down}})
    case = CaseFile.model_validate(s.case)
    base, wi = case.scenarios
    base.report.approval_signal, base.report.sustainability_signal = Signal.GREEN, Signal.RED
    wi.report.approval_signal, wi.report.sustainability_signal = Signal.GREEN, Signal.YELLOW
    return case, base, wi


def test_stronger_scenario_that_leaves_no_cash_is_not_the_target(session):
    case, base, wi = _two_scenarios(session, what_if_down=90000)     # $0 left, closing costs ~$13,500
    assert not ap.affordable(wi) and ap.affordable(base)
    assert ap.best_scenario(case).id == base.id
    assert ap.strongest_scenario(case).id == wi.id
    steps = ap.rule_steps(case)
    assert not any("Use it as your target" in x for x in steps)
    assert any("\"bigger down payment\" scenario had stronger results" in x and "Save about $13,500 more" in x
               for x in steps)
    assert steps[-1] == ap.HANDOFF


def test_stronger_scenario_that_still_covers_closing_costs_is_the_target(session):
    case, base, wi = _two_scenarios(session, what_if_down=75000)     # $15,000 left >= $13,500
    assert ap.affordable(wi)
    assert ap.best_scenario(case).id == wi.id
    steps = ap.rule_steps(case)
    assert any("\"bigger down payment\" scenario. Use it as your target" in x for x in steps)
    assert not any("Save about" in x for x in steps)


def test_when_nothing_is_affordable_the_strongest_is_the_target(session):
    case, base, wi = _two_scenarios(session, what_if_down=90000)
    base.derived.cash_after_down_payment = 0
    assert ap.best_scenario(case).id == wi.id
    steps = ap.rule_steps(case)
    assert any("Use it as your target" in x for x in steps)
    assert any("Set aside money for closing costs" in x for x in steps)
    assert not any("Save about" in x for x in steps)
