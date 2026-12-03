"""LLM paths with a fake model: the writer's text is used, the Critic's LLM review runs,
and a refusal falls back to the template and flags the case for a counselor."""
from navigator import config
from navigator.critic.reviewer import Issue, Verdict
from navigator.explainer.writer import NarrativeDraft
from navigator.llm import LLMUnavailable, client
from drafts import writer


def fake_structured(responses):
    def call(output, **kwargs):
        r = responses.get(output.__name__)
        if isinstance(r, Exception):
            raise r
        return r(output, **kwargs) if callable(r) else r
    return call


def test_disabled_llm_raises_immediately(monkeypatch):
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "off")
    try:
        client.structured(NarrativeDraft, system="s", user="u")
        raise AssertionError("expected LLMUnavailable")
    except LLMUnavailable as e:
        assert str(e) == "disabled"


def test_llm_narrative_is_used_and_reviewed(session, monkeypatch):
    calls = []
    fake = fake_structured({"NarrativeDraft": writer("Your odds look solid at 87%."),
                            "Verdict": Verdict()})
    monkeypatch.setattr("navigator.explainer.writer.structured", lambda o, **k: calls.append("w") or fake(o, **k))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: calls.append("c") or fake(o, **k))
    s = session()
    rep = s.scenarios[0]["report"]
    assert rep["writer"] == "llm" and "Your odds look solid at 87%." in rep["markdown"]
    assert rep["critic_rounds"][0]["reviewer"] == "rules+llm" and calls == ["w", "c"]


def test_llm_review_issue_sends_the_draft_back(session, monkeypatch):
    verdicts = iter([Verdict(issues=[Issue(kind="jargon", quote="loan-to-value", fix="Explain loan-to-value.")]), Verdict()])
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        writer("Your loan-to-value is explained."))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: next(verdicts))
    rep = session().scenarios[0]["report"]
    assert [r["passed"] for r in rep["critic_rounds"]] == [False, True] and rep["revisions"] == 1


def test_refusal_falls_back_to_template_and_escalates(session, monkeypatch):
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        fake_structured({"NarrativeDraft": LLMUnavailable("refusal (cyber)")}))
    s = session()
    assert s.scenarios[0]["report"]["writer"] == "template"
    assert s.pause["type"] == "counselor_review"
    assert any("refusal" in r for r in s.pause["reasons"])


def test_invented_number_goes_back_with_the_fix(session, monkeypatch):
    drafts = writer("Your income of $9,999 a month is solid.", "Your income supports this price.")
    prompts = []
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        lambda o, **k: prompts.append(k["user"]) or drafts(o, **k))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict())
    rep = session().scenarios[0]["report"]
    assert "9999" in prompts[1]                                   # the fix reached the writer
    assert rep["writer"] == "llm" and [r["passed"] for r in rep["critic_rounds"]] == [False, True]


def test_after_max_rejections_the_template_is_published(session, monkeypatch):
    calls = []
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        lambda o, **k: calls.append(1) or writer("You will be approved.")(o, **k))
    s = session()
    rep = s.scenarios[0]["report"]
    assert len(calls) == config.MAX_REVISIONS
    assert rep["writer"] == "template" and "rejected" in rep["fallback_reason"]
    assert rep["status"] == "passed" and "You will be approved" not in rep["markdown"]


def test_writer_uses_the_shared_prompt_file_and_explainer_model(session, monkeypatch):
    seen = {}
    monkeypatch.setattr(config, "EXPLAINER_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        lambda o, **k: seen.update(k) or writer("Fine.")(o, **k))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict())
    session()
    assert seen["model"] == "claude-haiku-5-5" and "Numbers come only from facts" in seen["system"]


def test_llm_review_sees_only_the_narrative_and_ignores_layout_quotes(session, monkeypatch):
    seen = {}
    issues = [Issue(kind="jargon", quote="Can you sustain the payments?", fix="Layout, not the writer's."),
              Issue(kind="jargon", quote="HOA", fix="Spell out HOA.")]
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        writer("Your HOA dues are included."))
    monkeypatch.setattr("navigator.critic.reviewer.structured",
                        lambda o, **k: seen.update(k) or Verdict(issues=issues))
    monkeypatch.setattr(config, "MAX_REVISIONS", 1)
    rep = session().scenarios[0]["report"]
    assert '"draft_to_review": "**Where you stand:** Your HOA dues are included.' in seen["user"]
    assert rep["critic_rounds"][0]["fixes"] == ['[jargon] "HOA": Spell out HOA.']


def test_stand_in_notes_are_plain_language(session):
    md = session().scenarios[0]["report"]["markdown"]
    assert "URL" not in md and "STAND-IN" not in md and "delinquency" not in md
    assert "Placeholder estimate" in md and "Placeholder lenders" in md


def test_a_long_llm_narrative_is_sent_back(session, monkeypatch):
    # one 300-word sentence: nothing to trim sentence by sentence, so the Critic sends it back
    monkeypatch.setattr("navigator.explainer.writer.structured",
                        writer("Your payment " + "includes many parts and " * 74 + "taxes.",
                               "Your payment is mostly the loan itself."))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict())
    rep = session().scenarios[0]["report"]
    assert "words; keep it under 250" in rep["critic_rounds"][0]["fixes"][0]
    assert rep["writer"] == "llm" and rep["critic_rounds"][1]["passed"]


import os  # noqa: E402

import pytest  # noqa: E402


@pytest.mark.skipif(os.environ.get("RUN_LIVE_LLM") != "1", reason="spends API credit; set RUN_LIVE_LLM=1")
def test_live_session_with_claude(session, monkeypatch):
    """One real session: Claude writes, the Critic reviews. Prints the report."""
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "on")
    rep = session().scenarios[0]["report"]
    print("\n" + rep["markdown"] + f"\n\nwriter={rep['writer']} fallback={rep['fallback_reason']} "
          f"critic_rounds={rep['critic_rounds']}")
    assert rep["writer"] == "llm", rep["fallback_reason"]


@pytest.mark.skipif(os.environ.get("RUN_LIVE_LLM") != "1", reason="spends API credit; set RUN_LIVE_LLM=1")
def test_live_plain_english_what_if_and_intake(monkeypatch):
    """M2 with real Claude: the Montgomery what-if and a first description become the right fields."""
    from mrn_shared import BorrowerProfile
    from sample_profiles import TOWNHOUSE_MONTGOMERY_PUD

    from navigator.intake.extractor import changes_dict, extract_profile, parse_what_if
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "on")
    prof = BorrowerProfile.model_validate(TOWNHOUSE_MONTGOMERY_PUD)
    with client.track() as calls:
        changes = changes_dict(parse_what_if("what if I put 20% down and pay off the car?", prof))
        got = extract_profile("I make about 120k and have 90k saved. Looking at a $450K townhouse in "
                              "Montgomery County, MD, not sure if it's a condo.", {})
    print("\nwhat-if:", changes, "\nintake:", got, "\nusage:", calls)
    assert changes == {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}
    assert got["finances"] == {"annual_income": 120000, "savings": 90000}
    assert got["purchase"]["purchase_price"] == 450000 and got["purchase"]["property_type"] == "townhouse"


@pytest.mark.skipif(os.environ.get("RUN_LIVE_LLM") != "1", reason="spends API credit; set RUN_LIVE_LLM=1")
def test_live_first_message_keeps_location_and_debts(monkeypatch):
    """The 2026-12-03 miss: Haiku dropped the state, county and debts from this exact message."""
    from navigator.intake.extractor import extract_profile
    monkeypatch.setattr(config, "NAVIGATOR_LLM", "on")
    got = extract_profile("I make about 120k a year and have 90k saved, credit score about 715. I want a "
                          "townhouse in Montgomery County, MD around 450k with 15% down. I pay $776 a month "
                          "on my car with 18k left, and $250 on student loans.", {})
    print("\nintake:", got)
    assert got["borrower"]["credit_score"] == 715
    assert got["purchase"]["target_state"] == "MD" and "Montgomery" in got["purchase"]["target_county_name"]
    debts = {round(d["monthly_payment"]) for d in got["finances"]["monthly_debts"]}
    assert debts == {776, 250}
    car = next(d for d in got["finances"]["monthly_debts"] if round(d["monthly_payment"]) == 776)
    assert car.get("balance") == 18000


# --- fixes from the 2026-12-03 live run ----------------------------------------------------------

def test_an_answer_without_debts_keeps_the_debts_given_earlier(monkeypatch):
    from navigator.intake import extractor
    from navigator.intake.extractor import DebtDraft, ProfileDraft
    from navigator.intake.node import merge
    first = extractor._draft_to_nested(ProfileDraft(monthly_debts=[DebtDraft(name="car loan", monthly_payment=776)]))
    answer = extractor._draft_to_nested(ProfileDraft(property_type="townhouse_pud", monthly_debts=[]))
    assert merge(first, answer)["finances"]["monthly_debts"] == [{"name": "car loan", "monthly_payment": 776.0}]


def test_claude_is_not_given_placeholder_guidelines_to_cite(session, monkeypatch):
    seen = []

    def explainer_call(output, **kwargs):
        seen.append(kwargs["user"])
        return writer("Short and clear.")(output, **kwargs)

    monkeypatch.setattr("navigator.explainer.writer.structured", explainer_call)
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict())
    rep = session().scenarios[0]["report"]                       # Policy is the stand-in here
    assert '"guidelines": []' in seen[0] and rep["writer"] == "llm"
    assert "Placeholder" in rep["markdown"]                       # the template still lists them, labelled


def test_a_long_draft_is_trimmed_sentence_by_sentence_and_keeps_every_part(session, monkeypatch):
    from navigator.explainer.node import fit_to_limit
    long = ["**Where you stand:** " + "Word word word. " * 40, "",
            "**Why:** " + "More more more. " * 40, "", "**What would help:** Try this."]
    out = fit_to_limit(long, 100)
    assert len(" ".join(out).split()) <= 100 and [p.split(":")[0] for p in out if p] == \
        ["**Where you stand", "**Why", "**What would help"]
    monkeypatch.setattr("navigator.explainer.writer.structured", writer("Word word word. " * 120))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict())
    rep = session().scenarios[0]["report"]
    assert rep["writer"] == "llm" and rep["critic_rounds"][0]["passed"]

def test_a_review_item_that_says_no_change_is_needed_does_not_reject_the_draft(session, monkeypatch):
    """A live Haiku review listed '"ranked first": This is acceptable as stated, so no change is needed'."""
    from navigator.critic.reviewer import Issue
    monkeypatch.setattr("navigator.explainer.writer.structured", writer("Your estimated approval odds are an estimate."))
    monkeypatch.setattr("navigator.critic.reviewer.structured", lambda o, **k: Verdict(issues=[
        Issue(kind="unsupported_claim", quote="matters most",
              fix="This is acceptable as stated, so no change is needed; remove nothing.")]))
    rep = session().scenarios[0]["report"]
    assert rep["writer"] == "llm" and rep["critic_rounds"][0]["passed"]
