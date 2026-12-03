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


# --- start screen, sidebar switches, graph tab --------------------------------------------------

def _toggle(at, label_start):
    return next(t for t in at.sidebar.toggle if t.label.startswith(label_start))


def test_persona_picker_starts_the_fha_persona(app):
    at = app
    next(s for s in at.selectbox if s.label == "Borrower").set_value("fha").run()
    assert "FHA" in _text(at) and "$11,900" in _text(at)
    _button(at, "Start session").click().run()
    assert not at.exception
    assert "Your readiness: Baseline" in _text(at)
    assert "NOT ASSESSED" in _text(at)                               # Risk covers conventional loans only


def test_missing_info_persona_shows_what_intake_will_ask(app):
    at = app
    next(s for s in at.selectbox if s.label == "Borrower").set_value("missing_info").run()
    assert "not given" in _text(at)
    _button(at, "Start session").click().run()
    assert not at.exception
    assert any("income" in n.label.lower() for n in at.number_input)


def test_own_numbers_shows_the_profile_form(app):
    at = app
    next(s for s in at.selectbox if s.label == "Borrower").set_value("own").run()
    assert any(n.label == "Expected price ($)" for n in at.number_input)


def test_graph_tab_draws_every_agent_offline(app):
    from navigator.graph import build_graph
    dot = app.get("graphviz_chart")[0].proto.spec
    for node in build_graph().get_graph().nodes:
        assert f'"{node}"' in dot


def test_claude_switch_is_off_and_disabled_without_a_key(app, monkeypatch):
    from navigator import config
    t = _toggle(app, "Use Claude")
    assert t.value is False and t.disabled and config.NAVIGATOR_LLM == "off"


def test_claude_switch_turns_the_llm_on_when_a_key_is_set(tmp_path, monkeypatch):
    from navigator import config
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "ui.sqlite"))
    monkeypatch.setattr(navigator.sessions, "service_up", lambda url, timeout=2.0: False)
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "off")
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    t = _toggle(at, "Use Claude")
    assert not t.disabled and config.NAVIGATOR_LLM == "off"           # off until switched on
    t.set_value(True).run()
    assert config.NAVIGATOR_LLM == "on" and ":green[on]" in "\n".join(m.value for m in at.sidebar.markdown)


def test_with_stand_ins_off_a_stopped_service_keeps_its_url(app):
    """Demo step 6: the call fails and the report says 'not assessed' instead of using placeholders."""
    from navigator import config
    assert config.RISK_URL == ""                                     # default: stand-in
    _toggle(app, "Use stand-ins").set_value(False).run()
    assert config.RISK_URL == "http://localhost:8001" and config.POLICY_URL == "http://localhost:8002"
    assert "not assessed" in "\n".join(m.value for m in app.sidebar.markdown)


# --- plain English (M2): describe, answer Intake, ask a what-if; Claude faked -------------------

@pytest.fixture
def claude_app(tmp_path, monkeypatch):
    """The app with 'Use Claude' on, a fake Anthropic client, and the extractors faked."""
    import copy

    from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD
    from test_llm_usage import FakeAnthropic

    from navigator import config
    from navigator.intake.extractor import ChangeDraft, WhatIfDraft
    from navigator.llm import client

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "ui.sqlite"))
    monkeypatch.setattr(navigator.sessions, "service_up", lambda url, timeout=2.0: False)
    monkeypatch.setattr(client, "_get_client", lambda: FakeAnthropic())
    said = []

    def extract(text, known, asked=None):
        said.append(text)
        if not known:                                  # a first description: the whole profile
            return copy.deepcopy(TOWNHOUSE_MONTGOMERY_PUD)
        return {"finances": {"annual_income": 115000},  # an answer to the missing-info questions
                "purchase": {"target_county_fips": "51013", "target_county_name": "Arlington County"}}

    monkeypatch.setattr("navigator.intake.node.extract_profile", extract)
    monkeypatch.setattr("navigator.human.borrower.parse_what_if", lambda text, profile: WhatIfDraft(
        label="20% down, car paid off",
        changes=[ChangeDraft(path="purchase.down_payment", number=90000),
                 ChangeDraft(path="finances.remove_debt", text="car loan")]))
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "off")
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    _toggle(at, "Use Claude").set_value(True).run()
    assert config.NAVIGATOR_LLM == "on"
    at.said = said
    return at


def test_describe_your_situation_in_words_starts_a_session(claude_app):
    at = claude_app
    next(s for s in at.selectbox if s.label == "Borrower").set_value("words").run()
    next(t for t in at.text_area if t.label == "Your situation").set_value("I make 120k ...")
    next(b for b in at.button if b.label == "Start session").click().run()
    assert not at.exception
    assert at.said == ["I make 120k ..."] and "Your readiness: Baseline" in _text(at)


def test_intake_questions_can_be_answered_in_words_and_show_what_it_has(claude_app):
    at = claude_app
    next(s for s in at.selectbox if s.label == "Borrower").set_value("missing_info").run()
    _button(at, "Start session").click().run()
    assert any(e.label.startswith("What I have so far") for e in at.expander)
    next(t for t in at.text_input if t.label == "Answer in your own words").set_value("115k, Arlington")
    _button(at, "Send").click().run()
    assert not at.exception
    assert at.said == ["115k, Arlington"] and "Your readiness: Baseline" in _text(at)


def test_a_what_if_in_words_echoes_what_was_understood(claude_app):
    at = claude_app
    _button(at, "Start session").click().run()                       # Montgomery: PUD or condo?
    at.radio[0].set_value("townhouse_pud")
    _button(at, "Send answers").click().run()
    next(t for t in at.text_input if t.label == "Ask in your own words").set_value(
        "what if I put 20% down and pay off the car?")
    _button(at, "Ask").click().run()
    assert not at.exception
    echo = "\n".join(i.value for i in at.info)
    assert "You asked: \"what if I put 20% down and pay off the car?\"" in echo
    assert "down payment $90,000; car loan paid off" in echo


def test_without_claude_the_words_box_is_off_and_says_why(app):
    next(s for s in app.selectbox if s.label == "Borrower").set_value("words").run()
    assert any("Use Claude" in i.value for i in app.info)
    assert next(b for b in app.button if b.label == "Start session").disabled
