"""navigator.sessions: start / reply / view, and sessions kept in SQLite across restarts."""
import copy

from navigator import config
from navigator.sessions import Navigator, apply_settings, service_up
from sample_profiles import TOWNHOUSE_MONTGOMERY

WHAT_IF = {"action": "what_if", "label": "20% down, car loan paid off",
           "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}}


def _run_to_end(nav, v):
    replies = [WHAT_IF, {"action": "done"}]
    for _ in range(20):
        if not v.pause:
            return v
        kind = v.pause["type"]
        if kind == "intake_questions":
            v = nav.reply(v.session_id, {"purchase": {"property_type": "townhouse_pud"}})
        elif kind == "report":
            v = nav.reply(v.session_id, replies.pop(0) if replies else {"action": "done"})
        else:
            v = nav.reply(v.session_id, {"action": "approve"})
    raise AssertionError("session didn't end")


def test_full_session_in_memory():
    nav = Navigator()
    v = nav.start(copy.deepcopy(TOWNHOUSE_MONTGOMERY), session_id="s1")
    assert v.pause["type"] == "intake_questions" and v.waiting_on == "borrower" and v.case is None
    v = _run_to_end(nav, v)
    assert v.ended and v.case["status"] == "signed_off" and len(v.case["scenarios"]) == 2


def test_session_survives_a_restart_with_sqlite(tmp_path):
    db = tmp_path / "s.sqlite"
    v = Navigator(db_path=db).start(copy.deepcopy(TOWNHOUSE_MONTGOMERY), session_id="keep")
    v = Navigator(db_path=db).reply("keep", {"purchase": {"property_type": "townhouse_pud"}})
    assert v.pause["type"] == "report"

    later = Navigator(db_path=db)                 # a new process, same file
    assert "keep" in later.session_ids()
    v = later.view("keep")
    assert v.pause["type"] == "report" and v.case["scenarios"][0]["label"] == "Baseline"
    assert _run_to_end(later, v).case["status"] == "signed_off"


def test_unknown_session_has_no_view():
    assert Navigator().view("nope") is None


def test_settings_change_config_at_runtime():
    apply_settings(lender_match_url="http://x:1/", risk_url="", rate_pct=7.0, llm="off")
    assert config.LENDER_MATCH_URL == "http://x:1" and config.RISK_URL == "" and config.ASSUMED_RATE_PCT == 7.0


def test_service_up_is_false_when_nothing_answers():
    assert service_up("") is False
    assert service_up("http://127.0.0.1:9", timeout=0.5) is False
