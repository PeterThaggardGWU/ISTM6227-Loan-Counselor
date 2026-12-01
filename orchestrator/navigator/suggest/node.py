"""Scenario fan-out (design.md §7.9): after the baseline results are in, try a few likely
what-ifs at once and tell the borrower which one helps most.

    [lender_match ∥ risk ∥ policy] → suggest_levers ─Send×N→ score_lever → rank_levers → explainer
                                                   └─(not the baseline, or nothing to try)→ explainer

suggest_levers  stores the baseline results, picks feasible levers (levers.py) and builds a
                scenario for each.
route_levers    sends each lever scenario to score_lever with LangGraph's Send; they run in parallel.
score_lever     runs Lender Match and Risk on one lever, through the same guarded wrappers
                as the main round (timeouts and failures become "unavailable"). Policy is
                skipped: it doesn't change the ranking, and it runs if the borrower picks the lever.
rank_levers     compares each lever with the baseline (effect.py), keeps the ones that helped
                and made nothing worse, best first, in case.suggestions, and logs every result.
                Anything that got worse is also logged as lever_made_worse for the model owners.

No LLM calls: suggestions get numbers and a ranking, not their own report. The baseline
report (Explainer + Critic) lists them, and the borrower can pick one as their next what-if.
"""
from __future__ import annotations

from typing import Callable

from langgraph.types import Send

from mrn_shared import Scenario, Suggestion, apply_changes, derive

from .. import config
from ..core.case import dump, load_case
from ..core.routing import agents_to_rerun
from ..explainer.node import attach_results
from .effect import effect, rank_key, summary
from .levers import candidate_levers

SCORED_AGENTS = ("lender_match", "risk")


def suggest_levers(state):
    case = load_case(state)
    base = attach_results(state, case)          # the Explainer does this too; it's idempotent
    out = {"case": dump(case), "lever_scenarios": []}
    if not config.SUGGEST_LEVERS or base.kind != "baseline" or case.suggestions:
        return out
    scenarios = []
    for i, lever in enumerate(candidate_levers(base), 1):
        profile = apply_changes(base.profile, lever.changes)
        rerun = [a for a in agents_to_rerun(lever.changes) if a in SCORED_AGENTS]
        scen = Scenario(id=i, label=lever.label, kind="suggested", origin="system", parent_id=base.id,
                        changes=lever.changes, rerun=rerun, profile=profile,
                        derived=derive(profile, config.assumptions()),
                        lender_match=None if "lender_match" in rerun else base.lender_match,
                        risk=None if "risk" in rerun else base.risk, policy=base.policy)
        scenarios.append({"scenario": dump(scen), "cash_needed": lever.cash_needed, "short_by": lever.short_by})
    case.log("trying_levers", levers=[s["scenario"]["label"] for s in scenarios])
    return {"case": dump(case), "lever_scenarios": scenarios}


def route_levers(state):
    levers = state.get("lever_scenarios") or []
    return [Send("score_lever", lever) for lever in levers] or "explainer"


def make_score_lever(specialists: dict[str, Callable]):
    """specialists: the guarded Lender Match and Risk nodes the main round uses."""
    def score_lever(payload):
        scen = Scenario.model_validate(payload["scenario"])
        for name in scen.rerun:
            # Each specialist reads the scenario from the payload (core.case.current).
            result = specialists[name]({"scenario": payload["scenario"]})[name]
            setattr(scen, name, _result_model(name).model_validate(result))
        return {"lever_results": [{"scenario": dump(scen), "cash_needed": payload.get("cash_needed"),
                                   "short_by": payload.get("short_by")}]}
    return score_lever


def _result_model(name: str):
    from mrn_shared import LenderMatchResult, RiskResult
    return {"lender_match": LenderMatchResult, "risk": RiskResult}[name]


def rank_levers(state):
    case = load_case(state)
    base = case.current()
    scored = []
    for item in state.get("lever_results") or []:
        scen = Scenario.model_validate(item["scenario"])
        scored.append((scen, effect(base, scen, item.get("cash_needed"), item.get("short_by"))))
    scored.sort(key=lambda se: rank_key(se[1]))

    # A lever that made anything worse is never suggested, even if something else improved.
    helped = [(s, e) for s, e in scored if e.helped and not e.worse][:config.MAX_SUGGESTIONS]
    for rank, (scen, e) in enumerate(helped, 1):
        scen.id = rank                          # suggestions are numbered 1, 2, 3 in rank order
        scen.suggestion = Suggestion(summary=summary(scen.label, e), cash_needed=e.cash_needed,
                                     short_by=e.short_by)
    case.suggestions = [s for s, _ in helped]
    case.log("suggested_levers",
             tried=[{"label": s.label, "helped": e.helped, "summary": summary(s.label, e) if e.changes else None,
                     "worse": e.worse} for s, e in scored],
             suggested=[s.label for s, _ in helped])
    for scen, e in scored:
        if e.worse:     # better finances should never mean a worse result: flag it for the model owners
            case.log("lever_made_worse", label=scen.label, worse=e.worse)
    return {"case": dump(case), "lever_results": None, "lever_scenarios": []}
