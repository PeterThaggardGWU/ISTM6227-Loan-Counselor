"""The chat layout (app/chat_app.py): borrower thread and counselor desk side by side."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import navigator.graph
import navigator.sessions
from mrn_shared import RiskResult

APP = str(Path(__file__).resolve().parent.parent / "app" / "chat_app.py")


def _start(tmp_path, monkeypatch, risk_tier=None):
    if risk_tier:
        monkeypatch.setitem(navigator.graph.SPECIALISTS, "risk", lambda state: {"risk": RiskResult(
            source="service", assessed=True, tier=risk_tier).model_dump(mode="json")})
    # Ignore the developer's own .env (config.py loads it into the environment): no key here.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("NAVIGATOR_LLM", raising=False)
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "ui.sqlite"))
    monkeypatch.setattr(navigator.sessions, "service_up", lambda url, timeout=2.0: False)
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _text(at) -> str:
    return "\n".join(m.value for m in at.markdown)


def _to_report(at):
    _button(at, "Start with this borrower").click().run()
    assert not at.exception
    assert "A few more details first" in _text(at)
    at.radio[0].set_value("townhouse_pud")
    _button(at, "Send answers").click().run()
    assert not at.exception


def test_whole_session_in_the_chat_layout(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    assert "Counselor desk" in _text(at) and "Borrower: the customer" in _text(at)
    _to_report(at)
    text = _text(at)
    assert "Your readiness: Baseline" in text                         # inside "Read the full report"
    assert [m.label for m in at.metric][:4] == ["Approval odds", "Payment risk", "Debt-to-income",
                                                "Payment / mo"]
    assert "Helps most:" in text and any(e.label == "Read the full report" for e in at.expander)
    assert "Nothing waiting. The borrower has the next step." in text
    assert "✓ Intake" in text and "Counselor · not needed" in text

    at.session_state["chat_next"] = "✏️ My own what-if"
    at.run()
    next(n for n in at.number_input if n.label == "Down payment ($)").set_value(90000)
    _button(at, "Run what-if").click().run()
    assert not at.exception
    assert "What if: **down payment $90,000**?" in _text(at)

    at.session_state["chat_next"] = "✅ Finish"
    at.run()
    _button(at, "I'm done: make my plan").click().run()
    assert "Action plan waiting for your sign-off" in "\n".join(e.value for e in at.error)
    _button(at, "Sign off").click().run()
    assert not at.exception
    assert "I've reviewed your plan and signed off" in _text(at) and "✓ Counselor signed off" in _text(at)


def test_a_flagged_report_waits_on_the_counselor_desk(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch, risk_tier="elevated")
    _to_report(at)
    assert "A housing counselor is checking your report" in _text(at)
    assert "Your readiness: Baseline" in _text(at)                     # on the desk, not yet in the thread
    assert "Check before the borrower sees it" in _text(at) and "Sustainability is red" in _text(at)
    assert "Counselor · reviewing ⏳" in _text(at)
    _button(at, "Send to the borrower").click().run()
    assert not at.exception
    assert "I reviewed this report before you saw it, and it's ready." in _text(at)
    assert "✓ Counselor approved" in _text(at)


def test_without_claude_the_chat_box_says_how_to_turn_it_on(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    assert at.chat_input[0].disabled
    assert "Use Claude" in at.chat_input[0].placeholder


def test_case_file_panel_shows_the_session_at_a_glance(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    _to_report(at)
    at.session_state["panel"] = "Case file"
    at.run()
    assert not at.exception
    case_metrics = [m for m in at.metric if m.label in ("Scenarios", "Changes tried", "Counselor checks",
                                                         "Claude calls")]
    assert [m.label for m in case_metrics] == ["Scenarios", "Changes tried", "Counselor checks", "Claude calls"]
    assert case_metrics[0].value == "1"
    assert any(b.label == "⛶ Open full case file" for b in at.button)
    assert any(s.label == "Open a scenario's report" for s in at.selectbox)


def test_panel_opens_on_the_desk_when_a_person_is_needed(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch, risk_tier="elevated")
    at.session_state["panel"] = "How it works"
    at.run()
    _to_report(at)                                                   # flagged: the desk takes over
    assert at.session_state["panel"] == "Counselor desk"
    assert "Check before the borrower sees it" in _text(at)


def test_situation_is_one_line_of_pills(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    assert "💵 $120k income" in _text(at) and "🧾 2 debts · $1,026/mo" in _text(at)
    assert "📍 Montgomery County, MD" in _text(at)
