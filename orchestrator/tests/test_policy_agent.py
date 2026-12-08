"""Policy agent against a fake Policy service (no network): mapping, failures, FHA, the Critic."""
import httpx
import pytest

from mrn_shared import Citation, Report
from navigator import config
from navigator.agents import policy as policy_agent
from navigator.critic.rules import review
from navigator.explainer.template import DISCLAIMER

# A real-shaped answer, with words in the guide's text that the tool itself may never say
# ("guarantee", "qualify", "sex") and a threshold that isn't on the facts sheet (97%).
EXCERPT_MI = ("Unless the lender has provided another charter-compliant form of credit enhancement, the lender "
              "must obtain a primary mortgage insurance policy for a conventional first mortgage loan that has "
              "an LTV ratio greater than 80%. Lenders must produce evidence of any loan guarantee.")
EXCERPT_FAIR = ("Lenders must not discriminate on the basis of race, sex or marital status; loans up to 97% LTV "
                "qualify for this option.")
SERVICE_REPLY = {
    "citations": [
        {"source": "Fannie Mae Selling Guide", "section": "B7-1-01, Provision of Mortgage Insurance",
         "excerpt": EXCERPT_MI, "why": "Your down payment is under 20% of the price, so the loan needs mortgage insurance."},
        {"source": "Fannie Mae Servicing Guide", "section": "B-8.1-04, Termination of Conventional Mortgage Insurance",
         "excerpt": EXCERPT_FAIR, "why": "Mortgage insurance doesn't last forever."},
    ],
    "rules_matched": ["mortgage_insurance", "mortgage_insurance_ends"], "note": None,
}


class FakePost:
    def __init__(self, reply=SERVICE_REPLY, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, url, json=None, timeout=None):
        self.calls.append((url, json))
        if self.error:
            raise self.error
        return httpx.Response(200, json=self.reply, request=httpx.Request("POST", url))


@pytest.fixture
def service(monkeypatch):
    def use(**kw):
        fake = FakePost(**kw)
        monkeypatch.setattr(config, "POLICY_URL", "http://policy.test")
        monkeypatch.setattr(policy_agent.httpx, "post", fake)
        return fake
    return use


def test_sends_the_case_figures_and_maps_the_citations(session, service):
    fake = service()
    s = session()
    url, body = fake.calls[0]
    assert url == "http://policy.test/cite"
    assert body["property_type"] == "townhouse_pud" and body["fannie_property_type"] == "PU"
    assert body["ltv_pct"] > 80 and body["first_time_buyer"] is True and body["dti_pct"] is not None
    pol = s.scenarios[0]["policy"]
    assert pol["source"] == "service"
    assert [c["section"] for c in pol["citations"]] == [c["section"] for c in SERVICE_REPLY["citations"]]
    assert pol["citations"][0]["why"].startswith("Your down payment")


def test_real_guideline_text_passes_the_critic_and_shows_why(session, service):
    service()
    rep = session().scenarios[0]["report"]
    assert rep["status"] == "passed", rep["critic_notes"]
    assert EXCERPT_MI in rep["markdown"] and "Why this applies: Your down payment" in rep["markdown"]
    assert "(stand-in)" not in rep["markdown"]


def test_a_dead_service_means_unavailable_not_placeholders(session, service):
    service(error=httpx.ConnectError("refused"))
    s = session()
    assert s.scenarios[0]["policy"]["source"] == "unavailable" and s.scenarios[0]["policy"]["citations"] == []
    assert "Guideline references are unavailable" in s.scenarios[0]["report"]["markdown"]
    assert s.pause["type"] == "report"                                  # the report still goes out


def test_a_malformed_reply_is_unavailable(session, service):
    service(reply={"unexpected": True})
    assert session().scenarios[0]["policy"]["source"] == "unavailable"


def test_fha_note_is_shown_when_nothing_is_cited(session, service):
    service(reply={"citations": [], "rules_matched": [], "note": "FHA loans follow HUD's rules."})
    md = session().scenarios[0]["report"]["markdown"]
    assert "FHA loans follow HUD's rules." in md


def test_stand_in_is_labelled_when_no_url(session):
    pol = session().scenarios[0]["policy"]
    assert pol["source"] == "stub" and "isn't connected" in pol["note"]


GOOD = (f"**Can you get approved?** GREEN: odds are 87%.\n**Can you sustain the payments?** GREEN\n{DISCLAIMER}")


def _report(md, cites):
    return Report(approval_signal="green", sustainability_signal="green", markdown=md,
                  facts={"approval_odds": "87%"}, citations=cites)


def test_critic_ignores_the_guides_words_but_not_the_tools():
    c = Citation(source="Fannie Mae Selling Guide", section="B7-1-01, X", excerpt=EXCERPT_FAIR,
                 why="Your DTI is above 45%.")
    md = f"{GOOD}\n1. {c.excerpt} ({c.source}, {c.section})\n    - _Why this applies: {c.why}_"
    assert review(_report(md, [c]), [c]) == []
    flagged = review(_report(md + "\nGood news: you qualify!", [c]), [c])
    assert any("decision" in f for f in flagged)
    assert any("45" in f or "aren't in the case file" in f
               for f in review(_report(GOOD + "\nYour DTI is above 45%.", []), []))
