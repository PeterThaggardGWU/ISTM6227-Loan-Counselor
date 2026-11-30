"""The LLM Explainer, tested with a fake model: no API calls, no tokens spent.

Live test: set RUN_LIVE_LLM=1 and ANTHROPIC_API_KEY to call Claude for real
(python -m pytest -k live -s).
"""
import copy
import os
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from mrn_shared import Report  # noqa: E402
from navigator import config  # noqa: E402
from navigator.agents import explainer_llm  # noqa: E402
from navigator.agents.critic import review, unsupported_numbers  # noqa: E402
from navigator.agents.explainer_llm import ExplainerDraft  # noqa: E402
from navigator.agents.facts import FACTOR_CONTEXT  # noqa: E402
from navigator.graph import build_graph  # noqa: E402
from sample_profiles import TOWNHOUSE_MONTGOMERY  # noqa: E402

GOOD = ExplainerDraft(
    headline="You are in a solid position, with a few things you could strengthen.",
    approval="Lenders active in your area show strong estimated approval odds for a profile like yours.",
    sustainability="Your risk of falling seriously behind is in the tier shown below. A 15% down payment "
                   "means you will pay mortgage insurance, as the guidelines describe [1].",
    changes=None,
    estimates_note="Property tax and insurance are estimates; the listing's tax figure would firm them up.",
    next_steps=["Try a 20% down payment to remove mortgage insurance", "Try paying off the car loan"],
    citations_used=[1])
DECISION = GOOD.model_copy(update={"headline": "Good news: you will be approved."})
INVENTED = GOOD.model_copy(update={"approval": "Your payment would be about $9,999 a month."})


class FakeRaw:
    usage_metadata = {"input_tokens": 1800, "output_tokens": 350, "total_tokens": 2150}


class FakeLLM:
    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def invoke(self, messages):
        self.calls.append(messages)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return {"raw": FakeRaw(), "parsed": out, "parsing_error": None}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    for k, v in {"LENDER_MATCH_URL": "", "RISK_URL": "", "ASSUMED_RATE_PCT": 6.5, "PROPERTY_TAX_RATE_PCT": 1.0,
                 "INSURANCE_RATE_PCT": 0.5, "INSURANCE_RATE_CONDO_PCT": 0.15, "MI_RATE_PCT": None,
                 "EXPLAINER_MODE": "llm", "EXPLAINER_MODEL": "fake-model", "MAX_REVISIONS": 3}.items():
        monkeypatch.setattr(config, k, v)


def fake(monkeypatch, outputs):
    llm = FakeLLM(outputs)
    monkeypatch.setattr(explainer_llm, "make_structured_llm", lambda: llm)
    return llm


def run(profile=TOWNHOUSE_MONTGOMERY):
    graph = build_graph(checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "t"}}
    out = graph.invoke({"session_id": "t", "profile_input": copy.deepcopy(profile)}, cfg)
    return graph, cfg, out


def report(out, i=-1):
    return out["case"]["scenarios"][i]["report"]


# ── facts ──
def test_facts_carry_signals_payment_sources_factor_context_and_citations(monkeypatch):
    fake(monkeypatch, [GOOD, GOOD])
    graph, cfg, _ = run()
    out = graph.invoke(Command(resume={"action": "what_if", "changes": {"borrower.credit_score": 640}}), cfg)
    facts = out["facts"]
    assert facts["signals"]["can_you_sustain_the_payments"]["risk_tier"] == "moderate"
    assert {p["part"] for p in facts["payment"]["parts"]} >= {"Principal and interest", "Property tax",
                                                             "Homeowner's insurance", "Mortgage insurance"}
    assert all(p["source"] for p in facts["payment"]["parts"])
    assert facts["risk"]["factors"][0] == {"factor": "Credit score", "context": FACTOR_CONTEXT["Credit score"]}
    assert facts["citations"][0]["n"] == 1
    assert facts["changes"]["risk_tier"] == {"before": "low", "after": "moderate"}


# ── the LLM path ──
def test_a_passing_llm_draft_is_published_with_code_written_tables(monkeypatch):
    llm = fake(monkeypatch, [GOOD])
    _, _, out = run()
    r = report(out)
    assert len(llm.calls) == 1
    assert r["generated_by"] == "llm:fake-model" and r["usage"]["total_tokens"] == 2150
    assert r["narrative"].startswith(GOOD.headline)
    md = r["markdown"]
    assert "### Next steps to try" in md and "### Your numbers" in md and "### Lenders to consider" in md
    assert "not a lending decision" in md


def test_decision_language_goes_back_with_fixes_and_the_rewrite_is_published(monkeypatch):
    llm = fake(monkeypatch, [DECISION, GOOD])
    _, _, out = run()
    assert len(llm.calls) == 2
    second_prompt = llm.calls[1][1].content
    assert "fixes_required" in second_prompt and "Remove approve" in second_prompt
    r = report(out)
    assert r["generated_by"] == "llm:fake-model" and r["revisions"] == 1 and r["critic_notes"] == []


def test_an_invented_number_is_caught_and_sent_back(monkeypatch):
    llm = fake(monkeypatch, [INVENTED, GOOD])
    _, _, out = run()
    assert "$9,999" in llm.calls[1][1].content
    assert report(out)["generated_by"] == "llm:fake-model"


def test_after_max_rejections_the_template_is_used(monkeypatch):
    llm = fake(monkeypatch, [DECISION, DECISION, DECISION])
    _, _, out = run()
    r = report(out)
    assert len(llm.calls) == 3
    assert r["generated_by"] == "template" and "rejected 3" in r["fallback_reason"]


def test_an_api_error_falls_back_to_the_template(monkeypatch):
    fake(monkeypatch, [RuntimeError("API unavailable")])
    _, _, out = run()
    r = report(out)
    assert r["generated_by"] == "template" and "LLM call failed" in r["fallback_reason"]
    assert out["__interrupt__"][0].value["type"] == "report"      # the loop keeps going


# ── the Critic's new checks ──
def test_numbers_check_allows_rounding_and_known_thresholds_only():
    facts = {"payment": 3372.04, "odds": 0.85, "dti": 44.0}
    assert unsupported_numbers("About $3,372 a month, 85% odds, DTI 44%, a 30-year loan, 20% down.", facts) == []
    assert unsupported_numbers("About $3,500 a month.", facts) == ["$3,500"]
    assert unsupported_numbers("As the guideline says [3].", facts) == []      # citation markers ignored


def test_citations_must_exist():
    r = Report(approval_signal="green", sustainability_signal="green",
               markdown="text. This is not a lending decision.", narrative="See [1] and [7].", citations=[])
    fixes = review(r, policy_citation_count=2, facts={})
    assert any("[7]" in f or "7" in f for f in fixes)


def test_system_prompt_is_cached_and_facts_are_sent():
    msgs = explainer_llm.messages({"scenario": {"label": "Baseline"}})
    assert msgs[0].content[0]["cache_control"] == {"type": "ephemeral"}
    assert "Numbers come only from FACTS" in msgs[0].content[0]["text"]
    assert '"label": "Baseline"' in msgs[1].content


# ── opt-in live test ──
@pytest.mark.skipif(not (os.environ.get("RUN_LIVE_LLM") == "1" and os.environ.get("ANTHROPIC_API_KEY")),
                    reason="set RUN_LIVE_LLM=1 and ANTHROPIC_API_KEY to call Claude")
def test_live_claude_draft_passes_the_critic(monkeypatch):
    monkeypatch.setattr(config, "EXPLAINER_MODEL", os.environ.get("EXPLAINER_MODEL", "claude-haiku-5-5"))
    _, _, out = run()
    r = report(out)
    print("\n" + r["markdown"] + f"\n\n[generated_by={r['generated_by']} revisions={r['revisions']} usage={r['usage']}]")
    assert r["generated_by"].startswith("llm:"), r["fallback_reason"]


def test_every_risk_model_reason_has_plain_language_context():
    import json
    bundle = Path(__file__).resolve().parents[2] / "risk" / "model_bundle" / "reason_codes.json"
    if not bundle.exists():
        pytest.skip("risk model bundle not present")
    groups = json.loads(bundle.read_text())["groups"]
    shown = [g["text"] for g in groups.values() if not g.get("internal")]
    assert [t for t in shown if t not in FACTOR_CONTEXT] == []
