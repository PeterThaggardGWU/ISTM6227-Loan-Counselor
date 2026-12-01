"""Scenario fan-out (navigator/suggest/): which levers are tried, how they rank, and the loop around them."""
import copy

from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD

from mrn_shared import RiskResult, Scenario, derive
from navigator import config
from navigator.agents.risk import risk as stand_in_risk
from navigator.core.case import current, dump
from navigator.suggest.effect import effect, rank_key
from navigator.suggest.levers import candidate_levers


def _scenario(profile=None, **changes):
    p = copy.deepcopy(profile or TOWNHOUSE_MONTGOMERY_PUD)
    for path, value in changes.items():
        section, field = path.split("__")
        p[section][field] = value
    from mrn_shared import BorrowerProfile
    prof = BorrowerProfile.model_validate(p)
    return Scenario(id=0, label="Baseline", profile=prof, derived=derive(prof, config.assumptions()))


def counting(fn, calls, name):
    def wrapped(state):
        calls.append(name)
        return fn(state)
    return wrapped


# --- which levers -----------------------------------------------------------------------------

def test_levers_from_the_borrowers_own_numbers():
    # $450k, $67.5k down, $90k savings, car loan $776/month with $18k owed; closing costs ~ $13.5k
    levers = {l.key: l for l in candidate_levers(_scenario())}
    assert levers["bigger_down_payment"].changes == {"purchase.down_payment": 76500}     # 90k - 13.5k closing
    assert levers["lower_price"].changes == {"purchase.purchase_price": 405000}
    assert levers["pay_off_debt_stretch"].short_by == 9000      # 18k + 67.5k + 13.5k - 90k
    # after saving 9k more and paying 18k, exactly the down payment + closing costs remain
    assert levers["pay_off_debt_stretch"].changes["finances.savings"] == 81000
    assert levers["bigger_down_payment_stretch"].short_by == 13500
    assert all(l.short_by is None for k, l in levers.items() if not k.endswith("_stretch"))


def test_affordable_payoff_takes_the_balance_out_of_savings():
    levers = {l.key: l for l in candidate_levers(_scenario(finances__savings=150000))}
    assert levers["pay_off_debt"].changes == {"finances.remove_debt": "car loan", "finances.savings": 132000}
    assert "down_and_pay_off" in levers and "pay_off_debt_stretch" not in levers


def test_no_down_payment_lever_at_20_percent_and_no_payoff_without_debts():
    s = _scenario(purchase__down_payment=90000, finances__monthly_debts=[])
    assert {l.key for l in candidate_levers(s)} == {"lower_price"}


# --- ranking ----------------------------------------------------------------------------------

def _with_risk(s, tier):
    return s.model_copy(update={"risk": RiskResult(source="service", assessed=True, tier=tier)})


def test_affordable_levers_rank_before_ones_to_save_for():
    base = _with_risk(_scenario(), "moderate")
    better = _with_risk(_scenario(), "low")
    stretch, now = effect(base, better, 18000, short_by=9000), effect(base, base, 0)
    now.dti_drop = 2.0
    assert sorted([stretch, now], key=rank_key)[0] is now


def test_a_lever_that_makes_risk_worse_is_flagged():
    e = effect(_with_risk(_scenario(), "low"), _with_risk(_scenario(), "elevated"))
    assert e.worse == ["sustainability signal green → red", "risk tier low → elevated"] and not e.helped


# --- in the loop -----------------------------------------------------------------------------

def test_baseline_report_lists_ranked_suggestions(session):
    s = session()
    case = s.case
    assert 1 <= len(case["suggestions"]) <= config.MAX_SUGGESTIONS
    assert [x["id"] for x in case["suggestions"]] == list(range(1, len(case["suggestions"]) + 1))
    assert len(s.scenarios) == 1                              # suggestions aren't borrower rounds
    rep = s.scenarios[0]["report"]
    assert "### What would help most" in rep["markdown"] and rep["status"] == "passed"
    assert [x["number"] for x in s.pause["suggestions"]] == [x["id"] for x in case["suggestions"]]
    assert {"trying_levers", "suggested_levers"} <= set(s.event_kinds())


def test_fan_out_can_be_switched_off(session, monkeypatch):
    monkeypatch.setattr(config, "SUGGEST_LEVERS", False)
    s = session()
    assert s.case["suggestions"] == [] and "What would help most" not in s.scenarios[0]["report"]["markdown"]


def test_picking_a_suggestion_reuses_its_results(session):
    calls = []
    s = session(specialists={"risk": counting(stand_in_risk, calls, "risk")})
    tried = len(s.case["suggestions"])
    first = s.case["suggestions"][0]
    before = len(calls)
    s.resume({"action": "what_if", "suggestion": 1})
    w = s.scenarios[-1]
    assert w["changes"] == first["changes"] and w["label"] == first["label"] and w["kind"] == "what_if"
    assert len(calls) == before                               # Risk already ran on this profile
    assert w["risk"] == first["risk"] and w["report"]
    assert len(s.case["suggestions"]) == tried                # no new fan-out after the baseline


def test_unknown_suggestion_is_rejected(session):
    s = session().resume({"action": "what_if", "suggestion": 9})
    assert s.pause["error"] == "There's no suggestion 9." and len(s.scenarios) == 1


def test_what_if_rounds_do_not_fan_out_again(session):
    calls = []
    s = session(specialists={"risk": counting(stand_in_risk, calls, "risk")})
    before = len(calls)
    s.resume({"action": "what_if", "changes": {"finances.annual_income": 150000}})
    assert len(calls) == before + 1


def test_a_failing_specialist_doesnt_stop_the_fan_out(session):
    def boom(state):
        raise RuntimeError("down")
    s = session(specialists={"risk": boom})
    assert s.scenarios[0]["report"] and s.pause["type"] in ("report", "counselor_review")


def test_specialists_read_the_scenario_from_a_send_payload():
    scen = _scenario()
    scen.label = "From the payload"
    assert current({"scenario": dump(scen)}).label == "From the payload"


def test_a_lever_that_makes_anything_worse_is_logged_not_suggested(session):
    def contrary_risk(state):
        out = stand_in_risk(state)
        scen = current(state)
        if scen.kind == "suggested" and "purchase.purchase_price" in scen.changes:   # cheaper home looks riskier
            out["risk"] = {**out["risk"], "tier": "elevated"}
        return out
    s = session(specialists={"risk": contrary_risk})
    labels = [x["label"] for x in s.case["suggestions"]]
    assert labels and not any("home instead of" in l for l in labels)
    worse = [e for e in s.case["events"] if e["kind"] == "lever_made_worse"]
    assert worse and "home instead of" in worse[0]["detail"]["label"]


def test_a_picked_stretch_suggestion_says_how_much_to_save_first(session):
    s = session()
    stretch = next(x for x in s.case["suggestions"] if x["suggestion"]["short_by"])
    s.resume({"action": "what_if", "suggestion": stretch["id"]})
    w = s.scenarios[-1]
    need = f"${stretch['suggestion']['short_by']:,.0f}"
    assert w["suggestion"]["short_by"] == stretch["suggestion"]["short_by"]
    assert f"assumes you first save about {need} more" in w["report"]["markdown"]
    assert w["report"]["status"] == "passed"                  # the Critic's number check accepts it
    s.resume({"action": "done"})
    plan = s.pause["action_plan"]
    assert stretch["label"] in plan[0]                         # it became the target
    assert plan[1] == f"Save about {need} more first: the \"{stretch['label']}\" scenario assumes it."
