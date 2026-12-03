"""The Explainer node: store this round's results, compute signals and facts,
write the narrative (LLM, or template on any LLM failure) and compose the draft."""
from __future__ import annotations

from mrn_shared import LenderMatchResult, PolicyResult, Report, RiskResult

from .. import config
from ..core.case import dump, load_case, parent_of
from ..llm import LLMUnavailable
from .facts import build_facts, suggestion_facts
from .signals import approval_signal, sustainability_signal
from .template import compose, template_narrative
from .writer import write_narrative

_RESULTS = (("lender_match", LenderMatchResult), ("risk", RiskResult), ("policy", PolicyResult))


def attach_results(state, case):
    """Store this round's specialist results on the scenario; carried-over results stay."""
    scen = case.current()
    for key, model in _RESULTS:
        if key in scen.rerun and state.get(key):
            setattr(scen, key, model.model_validate(state[key]))
    return scen


def fit_to_limit(narrative: list[str], limit: int | None = None) -> list[str]:
    """Shorten an over-long explanation to the Critic's word limit (rule 8) by dropping the last
    sentence of whichever part has the most, until it fits. Every part keeps its first sentence,
    so no part disappears; what's left is Claude's own text and still goes through the Critic."""
    import re
    limit = limit or config.NARRATIVE_MAX_WORDS
    count = lambda ps: len(" ".join(ps).split())  # noqa: E731  (the Critic's own count)
    out = list(narrative)
    split = lambda p: re.split(r"(?<=[.!?])\s+", p.strip())  # noqa: E731
    while count(out) > limit:
        sizes = [(len(split(p)), i) for i, p in enumerate(out) if p]
        n, i = max(sizes) if sizes else (0, -1)
        if n <= 1:
            break
        out[i] = " ".join(split(out[i])[:-1])
    return out


def explainer(state):
    case = load_case(state)
    scen = attach_results(state, case)
    parent = parent_of(case, scen)
    approval, sustain = approval_signal(scen), sustainability_signal(scen)
    facts = build_facts(scen, parent, approval, sustain)
    facts.update(suggestion_facts(scen, case.suggestions))
    citations = list(scen.policy.citations) if scen.policy else []
    # Claude sees only real guideline passages: stand-in placeholders aren't anything to cite
    # (a live run cited "guideline 2, a placeholder text" and the Critic rightly rejected it).
    to_cite = citations if scen.policy and scen.policy.source == "service" else []

    previous = state.get("draft") or {}
    # Every fix from every earlier round, so a revision doesn't bring back an earlier problem.
    fixes = list(dict.fromkeys(f for r in previous.get("critic_rounds", []) for f in r.get("fixes", [])))
    flags = list(state.get("llm_flags") or [])
    writer, fallback = "llm", None
    if state.get("revisions", 0) >= config.MAX_REVISIONS:
        # The Critic rejected MAX_REVISIONS LLM drafts: the template can't invent anything.
        writer, fallback = "template", f"the Critic rejected {config.MAX_REVISIONS} LLM drafts"
        narrative = template_narrative(facts)
        flags.append(f"Explainer fell back to the template ({fallback})")
    else:
        try:
            narrative = fit_to_limit(write_narrative(
                facts, {"approval": approval.rule, "sustainability": sustain.rule}, to_cite, fixes))
        except LLMUnavailable as e:
            writer, narrative = "template", template_narrative(facts)
            if str(e) != "disabled":
                fallback = str(e)
                flags.append(f"Explainer fell back to the template ({e})")

    report = Report(approval_signal=approval.signal, sustainability_signal=sustain.signal,
                    markdown=compose(scen, approval, sustain, facts, narrative, citations),
                    narrative=narrative,
                    citations=citations, facts=facts, writer=writer, fallback_reason=fallback,
                    critic_rounds=previous.get("critic_rounds", []))
    return {"case": dump(case), "draft": dump(report), "llm_flags": flags}
