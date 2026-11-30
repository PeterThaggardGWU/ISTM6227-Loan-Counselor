"""Explainer: writes the borrower's report from the case file.

Two modes (EXPLAINER_MODE):
  template  deterministic text, no LLM calls (the default; also the fallback)
  llm       Claude writes the narrative from facts.py; code keeps every table, signal,
            the guideline texts and the disclaimer. Falls back to the template if the
            call fails or the Critic has rejected MAX_REVISIONS drafts.
"""
from __future__ import annotations

from mrn_shared import LenderMatchResult, PolicyResult, Report, RiskResult

from .. import config
from . import explainer_llm
from ._common import dump, load_case
from .facts import build_facts
from .signals import approval_signal, sustainability_signal  # noqa: F401 (re-exported)

DISCLAIMER = ("_This is an estimate to help you prepare. It is not a lending decision: "
              "only a lender can approve or deny a loan._")
WHAT_IF_PROMPT = ("Want to try a what-if? For example: a larger down payment, paying off a debt, "
                  "a different county or property type.")


def _money(x):
    return f"${x:,.0f}"


# ── Sections written by code in both modes (exact numbers, never by the LLM) ──

def deltas_section(scen, parent) -> list[str]:
    d, lm, rk = scen.derived, scen.lender_match, scen.risk
    best = lm.best_approval_probability if lm else None
    lines = []
    for path, value in scen.changes.items():
        lines.append(f"- `{path}` → {value}")
    if parent.lender_match and lm and parent.lender_match.best_approval_probability is not None and best is not None:
        lines.append(f"- Best approval odds: {parent.lender_match.best_approval_probability:.0%} → {best:.0%}")
    if parent.risk and rk and parent.risk.tier != rk.tier:
        lines.append(f"- Risk tier: {parent.risk.tier or 'not assessed'} → {rk.tier or 'not assessed'}")
    if parent.derived.dti_pct is not None and d.dti_pct is not None:
        lines.append(f"- Estimated DTI: {parent.derived.dti_pct}% → {d.dti_pct}%")
    lines.append(f"- Loan-to-value: {parent.derived.ltv_pct}% → {d.ltv_pct}%")
    return lines


def numbers_section(scen) -> list[str]:
    d = scen.derived
    lines = ["### Your numbers",
             f"- Loan amount {_money(d.loan_amount)}; down payment {d.down_payment_pct}% ({_money(scen.profile.purchase.down_payment)})",
             f"- Loan-to-value {d.ltv_pct}%"]
    if d.est_housing_payment is not None:
        lines.append(f"- Estimated monthly housing payment {_money(d.est_housing_payment)}:")
        src = d.payment_sources
        for label, key, value in (("Principal and interest", "principal_interest", d.est_principal_interest),
                                  ("Property tax", "property_tax", d.est_property_tax),
                                  ("Homeowner's insurance", "insurance", d.est_insurance),
                                  ("Mortgage insurance", "mortgage_insurance", d.est_mortgage_insurance),
                                  ("HOA dues", "hoa", d.hoa_monthly or None)):
            if value is not None and key in src:
                lines.append(f"    - {label} {_money(value)} ({src[key]})")
        if d.payment_not_included:
            lines.append(f"    - Not included (no assumption set): {', '.join(d.payment_not_included)}")
        if d.estimated_parts_monthly:
            lines.append(f"    - {_money(d.estimated_parts_monthly)} of this is estimated. Your own figures "
                         f"(the listing's property tax, an insurance quote) would make it more precise.")
    if d.dti_pct is not None:
        lines.append(f"- Debt-to-income {d.dti_pct}%: the new payment plus your other debts, against gross "
                     f"income ({d.front_end_dti_pct}% for housing alone)")
    for note in d.notes:
        lines.append(f"- _{note}_")
    lines.append(f"- Cash left after the down payment: {_money(d.cash_after_down_payment)}")
    if d.cash_after_down_payment <= 0:
        lines.append("- **Note:** this leaves nothing for closing costs or cash reserves, which lenders usually expect.")
    return lines


def lenders_section(scen) -> list[str]:
    lm = scen.lender_match
    if not (lm and lm.lenders):
        return []
    lines = ["### Lenders to consider", "| Lender | Est. approval odds |", "|---|---|"]
    lines += [f"| {l.name or l.lei} | {l.approval_probability:.0%} |" for l in lm.lenders]
    if lm.note:
        lines.append(f"\n_{lm.note}_")
    return lines


def warnings_section(scen, extra: str | None = None) -> list[str]:
    rk = scen.risk
    items = [f"- {w}" for w in (rk.warnings if rk else [])]
    if extra:
        items.insert(0, extra)
    return ["### About these estimates", *items] if items else []


def citations_section(citations) -> list[str]:
    if not citations:
        return []
    return ["### Guidelines that apply",
            *[f"{i}. {c.excerpt} ({c.source}{', ' + c.section if c.section else ''})"
              for i, c in enumerate(citations, 1)]]


def _assemble(*blocks: list[str]) -> str:
    out: list[str] = []
    for block in blocks:
        if block:
            if out:
                out.append("")
            out += block
    return "\n".join(out)


# ── Template mode ──

def write_report(scen, parent) -> Report:
    lm, rk, pol = scen.lender_match, scen.risk, scen.policy
    a_sig, s_sig = approval_signal(lm), sustainability_signal(rk)
    citations = list(pol.citations) if pol else []
    best = lm.best_approval_probability if lm else None

    head = [f"## Your readiness: {scen.label}", "",
            f"**Can you get approved?** {a_sig.value.upper()}"
            + (f": the best estimated approval odds among lenders active in your area are {best:.0%}." if best is not None else ".")]
    if rk and rk.assessed:
        head.append(f"**Can you sustain the payments?** {s_sig.value.upper()}: {rk.tier} risk of falling "
                    f"seriously behind (90+ days) in the first two years.")
        if rk.top_factors:
            head.append("- What raises it most: " + "; ".join(rk.top_factors) + ".")
        head += [f"- {hint}" for hint in rk.suggestions]
        if rk.market_factor:
            head.append(f"- Market conditions: {rk.market_factor.lower()}.")
        if rk.source == "stub" and rk.note:
            head.append(f"\n_{rk.note}_")
    else:
        head.append(f"**Can you sustain the payments?** NOT ASSESSED. {rk.note if rk else ''}".rstrip())

    changes = [f"### What changed since \"{parent.label}\"", *deltas_section(scen, parent)] if parent else []
    markdown = _assemble(head, changes, numbers_section(scen), lenders_section(scen), warnings_section(scen),
                         citations_section(citations), [DISCLAIMER], [WHAT_IF_PROMPT])
    return Report(approval_signal=a_sig, sustainability_signal=s_sig, markdown=markdown,
                  citations=citations, generated_by="template")


# ── LLM mode ──

def write_report_llm(scen, parent, facts) -> Report:
    draft, usage = explainer_llm.draft(facts)
    lm, rk, pol = scen.lender_match, scen.risk, scen.policy
    a_sig, s_sig = approval_signal(lm), sustainability_signal(rk)
    citations = list(pol.citations) if pol else []

    narrative_parts = [draft.headline, draft.approval, draft.sustainability, draft.changes or "",
                       draft.estimates_note or "", *draft.next_steps]
    head = [f"## Your readiness: {scen.label}", "", draft.headline, "",
            f"**Can you get approved?** {a_sig.value.upper()}", draft.approval, "",
            f"**Can you sustain the payments?** {s_sig.value.upper()}", draft.sustainability]
    changes = ([f"### What changed since \"{parent.label}\"", draft.changes or "", "", *deltas_section(scen, parent)]
               if parent else [])
    steps = ["### Next steps to try", *[f"- {s}" for s in draft.next_steps]] if draft.next_steps else []
    markdown = _assemble(head, changes, steps, numbers_section(scen), lenders_section(scen),
                         warnings_section(scen, draft.estimates_note), citations_section(citations),
                         [DISCLAIMER], [WHAT_IF_PROMPT])
    return Report(approval_signal=a_sig, sustainability_signal=s_sig, markdown=markdown, citations=citations,
                  generated_by=f"llm:{config.EXPLAINER_MODEL}",
                  narrative="\n\n".join(x for x in narrative_parts if x), usage=usage)


# ── The node ──

def _attach_results(state, case):
    """Store this round's results on the scenario; carried-over results stay as they are."""
    scen = case.current()
    for key, model in (("lender_match", LenderMatchResult), ("risk", RiskResult), ("policy", PolicyResult)):
        if key in scen.rerun and state.get(key):
            setattr(scen, key, model.model_validate(state[key]))
    return scen


def explainer(state):
    case = load_case(state)
    scen = _attach_results(state, case)
    parent = case.get(scen.parent_id) if scen.parent_id is not None else None
    fixes = (state.get("critic") or {}).get("fixes") or []
    facts = build_facts(scen, parent, fixes)

    report, fallback = None, None
    if config.EXPLAINER_MODE == "llm":
        if state.get("revisions", 0) >= config.MAX_REVISIONS:
            fallback = f"the Critic rejected {config.MAX_REVISIONS} LLM drafts"
        else:
            try:
                report = write_report_llm(scen, parent, facts)
            except Exception as e:  # API down, no key, unparseable output: keep the loop going
                fallback = f"LLM call failed ({type(e).__name__}: {str(e)[:200]})"
    if report is None:
        report = write_report(scen, parent)
        report.fallback_reason = fallback
    return {"case": dump(case), "draft": dump(report), "facts": facts}
