"""Prompt caching and token usage, with a fake Anthropic client (no network, no key)."""
import json
from types import SimpleNamespace

import pytest

from navigator import config
from navigator.critic.reviewer import Verdict
from navigator.explainer.writer import NarrativeDraft
from navigator.llm import client
from navigator.llm.usage import totals
from drafts import compliant

ANSWERS = {"NarrativeDraft": lambda facts: compliant("Your odds look solid.", facts), "Verdict": Verdict()}


class FakeAnthropic:
    """Answers parse() like the API: a parsed object and usage. The second call with the
    same system prompt reads it from the cache, like the real prompt cache."""

    def __init__(self):
        self.requests, self.seen = [], set()
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self.parse))

    def parse(self, **kw):
        self.requests.append(kw)
        system = kw["system"][0]["text"]
        cached = system in self.seen
        self.seen.add(system)
        usage = SimpleNamespace(input_tokens=200, output_tokens=150,
                                cache_read_input_tokens=1000 if cached else 0,
                                cache_creation_input_tokens=0 if cached else 1000)
        answer = ANSWERS.get(kw["output_format"].__name__)
        if callable(answer):                       # the Explainer: a draft that fits its facts
            try:
                facts = json.loads(kw["messages"][0]["content"])["facts"]
            except (ValueError, KeyError):         # a direct call with plain text: no facts
                facts = {}
            answer = answer(facts)
        return SimpleNamespace(stop_reason="end_turn", stop_details=None, model=kw["model"], usage=usage,
                               parsed_output=answer)


@pytest.fixture
def fake(monkeypatch):
    f = FakeAnthropic()
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "on")
    monkeypatch.setattr(client, "_get_client", lambda: f)
    return f


def test_system_prompt_is_sent_with_a_cache_breakpoint(fake):
    client.structured(NarrativeDraft, system="fixed instructions", user="this case")
    system = fake.requests[0]["system"]
    assert system == [{"type": "text", "text": "fixed instructions", "cache_control": {"type": "ephemeral"}}]
    assert fake.requests[0]["messages"] == [{"role": "user", "content": "this case"}]


def test_usage_is_collected_only_inside_track(fake):
    client.structured(NarrativeDraft, system="s", user="u")                 # outside: not recorded, no error
    with client.track() as calls:
        client.structured(NarrativeDraft, system="s", user="u")
    assert calls == [{"purpose": "NarrativeDraft", "model": config.LLM_MODEL, "input_tokens": 200,
                      "output_tokens": 150, "cache_read_tokens": 1000, "cache_write_tokens": 0}]


def test_a_session_records_every_claude_call_on_the_case_file(session, fake):
    s = session()
    calls = [e["detail"] for e in s.case["events"] if e["kind"] == "llm_call"]
    assert [(c["node"], c["purpose"]) for c in calls] == [("explainer", "NarrativeDraft"), ("critic", "Verdict")]
    assert s.scenarios[0]["report"]["writer"] == "llm"

    s.resume({"action": "what_if", "changes": {"finances.annual_income": 150000}})
    t = totals(s.case)
    assert t["calls"] == 4 and t["output_tokens"] == 600
    assert t["cache_read_tokens"] == 2000 and t["cache_hit_rate"] == 0.417   # round 2 reads both prompts from the cache


def test_no_claude_calls_means_no_usage_events(session):
    s = session()                                                          # conftest: LLM off
    assert totals(s.case) == {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                              "cache_write_tokens": 0, "cache_hit_rate": None}
