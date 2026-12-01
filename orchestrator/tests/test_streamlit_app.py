"""Drive the Streamlit demo UI through one whole session (stand-ins, no LLM, no network)."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import navigator.sessions

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "ui.sqlite"))
    monkeypatch.setattr(navigator.sessions, "service_up", lambda url, timeout=2.0: False)   # stand-ins
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _text(at) -> str:
    return "\n".join(m.value for m in at.markdown)


def test_demo_session_through_the_ui(app):
    at = app
    assert "stand-in" in "\n".join(m.value for m in at.sidebar.markdown)

    _button(at, "Start session").click().run()                       # demo borrower: townhouse, PUD or condo?
    assert not at.exception
    at.radio[0].set_value("townhouse_pud")
    _button(at, "Send answers").click().run()
    assert not at.exception
    assert "Your readiness: Baseline" in _text(at)

    next(n for n in at.number_input if n.label == "Down payment ($)").set_value(90000)
    next(s for s in at.selectbox if s.label == "Pay off a debt").set_value("car loan")
    _button(at, "Run what-if").click().run()
    assert not at.exception
    assert "What changed since \"Baseline\"" in _text(at)

    _button(at, "I'm done: make my action plan").click().run()      # -> counselor sign-off
    assert not at.exception
    assert "Action plan" in _text(at)
    _button(at, "Sign off").click().run()
    assert not at.exception
    assert any("signed off" in s.value for s in at.success)
    assert len(at.dataframe) >= 2                                    # case file: scenarios and events


def test_escalated_report_goes_to_the_counselor_tab_first(tmp_path, monkeypatch):
    from mrn_shared import RiskResult
    import navigator.graph

    def elevated_risk(state):
        return {"risk": RiskResult(source="service", assessed=True, tier="elevated").model_dump(mode="json")}

    monkeypatch.setitem(navigator.graph.SPECIALISTS, "risk", elevated_risk)
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "ui.sqlite"))
    monkeypatch.setattr(navigator.sessions, "service_up", lambda url, timeout=2.0: False)
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    _button(at, "Start session").click().run()
    at.radio[0].set_value("townhouse_pud")
    _button(at, "Send answers").click().run()
    assert not at.exception
    assert "waiting on the **Counselor**" in _text(at)
    assert any("needs a counselor's review" in w.value for w in at.warning)

    at.radio[0].set_value("annotate")                              # the review form's decision
    next(t for t in at.text_area if t.label.startswith("Note for the case file")).set_value("Talked it through.")
    _button(at, "Send to the borrower").click().run()
    assert not at.exception
    assert "waiting on the **Borrower**" in _text(at)
    assert "(reviewed by a counselor)" in _text(at)
