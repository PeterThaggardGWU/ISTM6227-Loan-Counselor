"""Mortgage Readiness Navigator: demo UI (Streamlit) with borrower and counselor views.

Run from orchestrator/, with the venv active:
    streamlit run app/streamlit_app.py

- Start from a demo persona (scripts/sample_profiles.py: PERSONAS) or your own numbers.
- Lender Match, Risk and Policy are used when their services answer at the URLs in the
  sidebar. A service that isn't running uses its stand-in, or, with "Use stand-ins" off,
  is reported as not assessed (demo step 6).
- Claude is off by default (forms and rule-based wording). The sidebar switch turns it on
  when ANTHROPIC_API_KEY is set: then the borrower can also type in plain English (their
  situation, answers to Intake, what-ifs), and each report costs a few Claude calls.
- The Graph tab draws the agent graph from the code, offline.
Sessions are kept in navigator_sessions.sqlite (D11), so a page refresh doesn't lose them.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent            # orchestrator/
sys.path.insert(0, str(ROOT / "scripts"))

from navigator import config  # noqa: E402
from navigator.graph import build_graph  # noqa: E402
from navigator.llm.usage import totals  # noqa: E402
from navigator.sessions import Navigator, apply_settings, service_up  # noqa: E402
from sample_profiles import DEFAULT_PERSONA, PERSONAS, TOWNHOUSE_MONTGOMERY  # noqa: E402

DB_PATH = os.environ.get("NAVIGATOR_DB", str(ROOT / "navigator_sessions.sqlite"))
log = logging.getLogger("navigator.app")
DEFAULT_RATE = 7.34   # Freddie Mac PMMS 30-year, 2026-10 (same as .env.example)

COUNTIES = {   # the service area (config.DC_METRO_FIPS)
    "11001": ("DC", "District of Columbia"),
    "24031": ("MD", "Montgomery County"), "24033": ("MD", "Prince George's County"),
    "24021": ("MD", "Frederick County"), "24017": ("MD", "Charles County"),
    "51013": ("VA", "Arlington County"), "51059": ("VA", "Fairfax County"),
    "51107": ("VA", "Loudoun County"), "51153": ("VA", "Prince William County"),
    "51510": ("VA", "Alexandria city"), "51610": ("VA", "Falls Church city"),
    "51600": ("VA", "Fairfax city"), "51683": ("VA", "Manassas city"), "51685": ("VA", "Manassas Park city"),
}
PROPERTY_TYPES = {
    "single_family": "Single-family house", "townhouse": "Townhouse (not sure if PUD or condo)",
    "townhouse_pud": "Townhouse in a planned community (PUD, you own the land)",
    "townhouse_condo": "Townhouse owned as a condo unit", "condo": "Condo",
}
SIGNAL_COLOR = {"green": "green", "yellow": "orange", "red": "red", "not_assessed": "gray"}
ROLE_LABEL = {"borrower": "Borrower", "counselor": "Counselor"}


# ── Setup ─────────────────────────────────────────────────────────────────────

@st.cache_resource
def navigator() -> Navigator:
    return Navigator(db_path=DB_PATH or None)


def money(x) -> str:
    return "—" if x is None else f"${x:,.0f}"


def pct(x, digits=1) -> str:
    return "—" if x is None else f"{x:.{digits}f}%"


def signal_badge(sig: str) -> str:
    return f":{SIGNAL_COLOR.get(sig, 'gray')}[**{sig.replace('_', ' ').upper()}**]"


def county_label(fips: str) -> str:
    st_, name = COUNTIES[fips]
    return f"{name}, {st_}"


def nested(path: str, value) -> dict:
    """'purchase.property_type', 'x' -> {'purchase': {'property_type': 'x'}}"""
    out: dict = value
    for key in reversed(path.split(".")):
        out = {key: out}
    return out


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def scenario(case: dict, sid: int) -> dict:
    return next(s for s in case["scenarios"] if s["id"] == sid)


def act(fn, *args):
    """Run one graph step with a spinner and keep the result in the session. If it fails, the
    page shows the message and reloads the session from its last saved step instead of crashing."""
    with st.spinner("Running the agents…"):
        try:
            st.session_state.view = fn(*args)
        except Exception as e:  # noqa: BLE001 - any failure: report it, keep the session
            log.exception("graph step failed")
            st.session_state.flash = (f"That step didn't finish ({type(e).__name__}: {e}). Your session is "
                                      "kept at its last completed step: try again, or start a new session.")
            view = st.session_state.get("view")
            if view:
                st.session_state.view = navigator().view(view.session_id) or view
    st.rerun()


# ── Sidebar: settings and sessions ────────────────────────────────────────────

def sidebar():
    st.sidebar.header("Settings")
    lm = st.sidebar.text_input("Lender Match URL", config.LENDER_MATCH_URL or "http://localhost:8000")
    rk = st.sidebar.text_input("Risk URL", config.RISK_URL or "http://localhost:8001")
    po = st.sidebar.text_input("Policy URL", config.POLICY_URL or "http://localhost:8002")
    rate = st.sidebar.number_input("Interest rate assumption (%)", 1.0, 15.0,
                                   float(config.ASSUMED_RATE_PCT or DEFAULT_RATE), 0.01,
                                   help="Needed for the monthly payment and DTI. Latest PMMS 30-year rate.")
    lm_up, rk_up, po_up = service_up(lm), service_up(rk), service_up(po)
    stand_ins = st.sidebar.toggle(
        "Use stand-ins for services that aren't running", True,
        help="On: a service that isn't running is replaced by placeholder numbers, labelled as such. "
             "Off: its URL is kept, so the call fails and the report says \"not assessed\", as it "
             "would in production (demo step 6: stop the Risk service and rerun).")
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    use_claude = st.sidebar.toggle(
        "Use Claude (plain English in, explanations out)", False, disabled=not has_key,
        help="Claude reads what you type in your own words (Intake answers and what-ifs), writes the "
             "explanation, and the Critic reviews it: a few Claude calls per report. Off: forms and "
             "rule-based wording, no API calls." if has_key else
             "Set ANTHROPIC_API_KEY before starting the app to turn this on.")
    if use_claude and has_key:
        model = st.sidebar.selectbox(
            "Claude model", config.MODEL_CHOICES,
            config.MODEL_CHOICES.index(config.EXPLAINER_MODEL) if config.EXPLAINER_MODEL in config.MODEL_CHOICES else 0,
            help="Reads plain English, writes the explanation and the action plan. Haiku is the cheapest; "
                 "the Critic stays on its own model so a different model checks the work.")
        config.LLM_MODEL = config.EXPLAINER_MODEL = model
        st.sidebar.caption(f"Critic: {config.CRITIC_MODEL}")
    # A service that isn't running is switched off (so its stand-in answers at once) unless
    # stand-ins are off: then the URL stays and the failed call is reported as not assessed.
    url = lambda u, up: u if up or not stand_ins else ""
    apply_settings(lender_match_url=url(lm, lm_up), risk_url=url(rk, rk_up), policy_url=url(po, po_up),
                   rate_pct=rate, llm="on" if use_claude and has_key else "off")
    config.SUGGEST_LEVERS = st.sidebar.toggle(
        "Suggest changes after the first report", config.SUGGEST_LEVERS,
        help="Scenario fan-out: tries a bigger down payment, paying off a debt and a cheaper home in "
             "parallel, then ranks them. Applies to new sessions.")
    down = ":orange[stand-in] (service not running)" if stand_ins else ":red[not running] (not assessed)"
    st.sidebar.markdown(
        f"- Lender Match: {':green[live model]' if lm_up else down}\n"
        f"- Risk: {':green[live model]' if rk_up else down}\n"
        f"- Policy: {':green[guideline index]' if po_up else down}\n"
        f"- Claude: {':green[on]' if use_claude and has_key else ':gray[off] (rule-based wording)'}")
    if st.sidebar.button("Recheck services"):
        st.rerun()

    st.sidebar.header("Session")
    view = st.session_state.get("view")
    if view:
        st.sidebar.caption(f"Session **{view.session_id}**")
    if st.sidebar.button("Start a new session", type="primary" if view else "secondary"):
        st.session_state.pop("view", None)
        st.rerun()
    ids = navigator().session_ids()
    if ids:
        pick = st.sidebar.selectbox("Open an earlier session", ["—", *ids])
        if pick != "—" and st.sidebar.button("Open"):
            st.session_state.view = navigator().view(pick)
            st.rerun()


# ── Start: a persona or the borrower's own numbers ────────────────────────────

OWN_NUMBERS = "own"
IN_WORDS = "words"
START_LABELS = {OWN_NUMBERS: "Enter my own numbers", IN_WORDS: "Describe my situation in my own words"}
NEEDS_CLAUDE = ("Turn on **Use Claude** in the sidebar to type in your own words "
                "(it needs ANTHROPIC_API_KEY set before the app starts).")


def start_screen():
    st.subheader("New session")
    names = [*PERSONAS, OWN_NUMBERS, IN_WORDS]
    pick = st.selectbox("Borrower", names, names.index(DEFAULT_PERSONA),
                        format_func=lambda n: PERSONAS[n]["title"] if n in PERSONAS else START_LABELS[n])
    if pick == OWN_NUMBERS:
        start_form()
        return
    if pick == IN_WORDS:
        describe_form()
        return
    persona = PERSONAS[pick]
    st.caption(f"Demo persona (fictional). {persona['shows']}")
    st.markdown(profile_summary(persona["profile"]))
    if persona["what_ifs"]:
        st.caption("Scripted what-if for the demo: " + "; ".join(w["label"] for w in persona["what_ifs"]))
    if st.button("Start session", type="primary"):
        act(navigator().start, copy.deepcopy(persona["profile"]))


def describe_form():
    st.caption("Say what you know: income, savings, debts, where and what you want to buy, the price and "
               "the down payment. Intake asks about anything missing. Don't include personal details "
               "like age, race or marital status; they're never used.")
    if not config.llm_enabled():
        st.info(NEEDS_CLAUDE)
    with st.form("describe"):
        text = st.text_area("Your situation", height=140, placeholder=(
            "I make about 120k a year and have 90k saved. I want a townhouse in Montgomery County, MD "
            "around 450k with 15% down. I pay $776 a month on my car (18k left) and $250 on student loans."))
        go = st.form_submit_button("Start session", type="primary", disabled=not config.llm_enabled())
    if go and text.strip():
        act(navigator().start, {}, None, text.strip())


def profile_summary(profile: dict) -> str:
    """A persona's numbers in a few lines; anything missing shows as 'not given' (Intake will ask)."""
    b, f, p = profile.get("borrower", {}), profile.get("finances", {}), profile.get("purchase", {})
    given = lambda v, fmt=str: fmt(v) if v is not None else ":orange[not given]"
    price, down = p.get("purchase_price"), p.get("down_payment")
    share = f" ({down / price:.1%})" if price and down is not None else ""
    debts = ", ".join(f"{d['name']} {money(d['monthly_payment'])}/month" for d in f.get("monthly_debts", [])) or "none"
    where = p.get("target_county_name") or (COUNTIES.get(p.get("target_county_fips"), ("", None))[1])
    return "\n".join([
        f"- **Home:** {PROPERTY_TYPES.get(p.get('property_type'), p.get('property_type'))}, "
        f"{given(where)}, {p.get('target_state', '')}; price {given(price, money)}, "
        f"down payment {given(down, money)}{share}; "
        f"{'FHA' if p.get('loan_type') == 'fha' else 'conventional'} loan",
        f"- **Money:** income {given(f.get('annual_income'), money)} a year, savings {given(f.get('savings'), money)}; "
        f"debts: {debts}",
        f"- **Borrower:** credit score {given(b.get('credit_score'))}, "
        f"{'first-time buyer' if b.get('first_time_buyer', True) else 'has owned before'}",
    ])


def start_form():
    st.caption("Pre-filled with the Montgomery County borrower. \"Townhouse (not sure…)\" makes Intake "
               "ask a question first.")
    d = copy.deepcopy(TOWNHOUSE_MONTGOMERY)
    b, f, p = d["borrower"], d["finances"], d["purchase"]
    with st.form("start"):
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**Borrower**")
            num_borrowers = st.number_input("Borrowers on the loan", 1, 4, b["num_borrowers"])
            credit = st.number_input("Credit score (lowest among borrowers)", 300, 850, b["credit_score"])
            first_time = st.checkbox("First-time buyer", b["first_time_buyer"])
            current_state = st.selectbox("Lives in now", ["DC", "MD", "VA", "Other"],
                                         ["DC", "MD", "VA", "Other"].index(b["current_state"]))
        with c2:
            st.markdown("**Finances**")
            income = st.number_input("Yearly income before taxes, all borrowers ($)", 1, None,
                                     int(f["annual_income"]), 1000)
            savings = st.number_input("Savings for down payment, closing and reserves ($)", 0, None,
                                      int(f["savings"]), 1000)
            debts = st.data_editor(pd.DataFrame(f["monthly_debts"]), num_rows="dynamic", hide_index=True,
                                   column_config={"name": "Debt", "monthly_payment": "Monthly ($)",
                                                  "balance": "Balance ($)"}, key="debts")
        with c3:
            st.markdown("**Purchase**")
            fips = st.selectbox("County", list(COUNTIES), list(COUNTIES).index(p["target_county_fips"]),
                                format_func=county_label)
            ptype = st.selectbox("Property type", list(PROPERTY_TYPES), list(PROPERTY_TYPES).index(p["property_type"]),
                                 format_func=PROPERTY_TYPES.get)
            price = st.number_input("Expected price ($)", 1, None, int(p["purchase_price"]), 5000)
            down = st.number_input("Down payment ($)", 0, None, int(p["down_payment"]), 1000)
            hoa = st.number_input("HOA dues per month ($)", 0, None, int(p["hoa_monthly"]), 10)
            loan_type = st.selectbox("Loan type", ["conventional", "fha"])
        go = st.form_submit_button("Start session", type="primary")
    if go:
        rows = [r for r in debts.to_dict("records") if r.get("name") and pd.notna(r.get("monthly_payment"))]
        profile = {
            "borrower": {"num_borrowers": num_borrowers, "credit_score": credit, "first_time_buyer": first_time,
                         **({"current_state": current_state} if current_state != "Other" else {})},
            "finances": {"annual_income": income, "savings": savings,
                         "monthly_debts": [{k: v for k, v in r.items() if pd.notna(v)} for r in rows]},
            "purchase": {"target_state": COUNTIES[fips][0], "target_county_fips": fips,
                         "target_county_name": COUNTIES[fips][1], "property_type": ptype,
                         "purchase_price": price, "down_payment": down, "hoa_monthly": hoa,
                         "loan_type": loan_type},
        }
        act(navigator().start, profile)


# ── Pauses ────────────────────────────────────────────────────────────────────

def intake_panel(view, pause):
    st.info(pause.get("message") or "A few more details first.")
    if pause.get("error"):
        st.error(pause["error"])
    if pause.get("understood"):
        with st.expander("What I have so far (check it)", expanded=True):
            st.markdown(profile_summary(pause["understood"]))
    if config.llm_enabled():
        with st.form("intake_words"):
            words = st.text_input("Answer in your own words",
                                  placeholder="e.g. it's a PUD, and I make about 120k a year")
            said = st.form_submit_button("Send", type="primary")
        if said and words.strip():
            act(navigator().reply, view.session_id, {"text": words.strip()})
        st.caption("Or answer field by field:")
    else:
        st.caption("Answer below. " + NEEDS_CLAUDE.replace("Turn on", "Or turn on"))
    answer: dict = {}
    with st.form("intake"):
        for q in pause["questions"]:
            field, label = q["field"], q["question"]
            if field == "purchase.property_type":
                v = st.radio(label, ["townhouse_pud", "townhouse_condo", "single_family", "condo"],
                             format_func=PROPERTY_TYPES.get)
            elif field.startswith("confirm."):
                v = st.radio(label, ["Yes, the numbers are right", "No, I'll start over with new numbers"]) \
                    .startswith("Yes")
                if not v:
                    st.caption("Start a new session from the sidebar to change the numbers.")
            elif field == "purchase.target_state":
                v = st.selectbox(label, ["DC", "MD", "VA"])
            elif field in ("purchase.target_county_fips", "purchase.target_county_name"):
                fips = st.selectbox(label, list(COUNTIES), format_func=county_label)
                answer = merge(answer, {"purchase": {"target_state": COUNTIES[fips][0], "target_county_fips": fips,
                                                     "target_county_name": COUNTIES[fips][1]}})
                continue
            elif field == "purchase.loan_type":
                v = st.selectbox(label, ["conventional", "fha"])
            elif field == "borrower.credit_score":
                v = st.number_input(label, 300, 850, 700)
            elif field == "finances.monthly_debts":
                v = st.number_input(f"{label} Total per month ($)", 0, None, 0, 50)
                v = [{"name": "monthly debts", "monthly_payment": v}] if v else []
            else:
                v = st.number_input(label, 0, None, 0, 1000)
            answer = merge(answer, nested(field, v))
        go = st.form_submit_button("Send answers", type="primary")
    if go:
        act(navigator().reply, view.session_id, answer)


def report_header(pause_or_scen: dict):
    a = pause_or_scen.get("approval_signal") or pause_or_scen["report"]["approval_signal"]
    s = pause_or_scen.get("sustainability_signal") or pause_or_scen["report"]["sustainability_signal"]
    c1, c2 = st.columns(2)
    c1.markdown(f"**Can you get approved?** {signal_badge(a)}")
    c2.markdown(f"**Can you sustain the payments?** {signal_badge(s)}")


def borrower_panel(view, pause):
    case = view.case
    if pause.get("error"):
        st.error(pause["error"])
    if pause.get("message"):
        st.warning(pause["message"])
    st.markdown(f"### {pause['label']}" + ("  :green[(reviewed by a counselor)]" if pause.get("counselor_reviewed") else ""))
    echo_what_if(case, pause)
    report_header(pause)
    with st.container(border=True):
        st.markdown(pause["report_markdown"])
    review_trail(scenario(case, pause["scenario_id"]).get("report"))
    suggestions_panel(view, case, pause)
    st.divider()
    what_if_form(view, case, pause)


def review_trail(report: dict | None, expanded: bool = False):
    """How the report was written and checked: who wrote it, each Critic pass and what it asked
    to fix, and the draft it rejected (demo step 5)."""
    if not report:
        return
    rounds = report.get("critic_rounds") or []
    writer = "Claude" if report.get("writer") == "llm" else "the rule-based template"
    sent_back = sum(not r["passed"] for r in rounds)
    title = (f"How this report was checked: written by {writer}, "
             + (f"sent back {sent_back} time{'s' if sent_back != 1 else ''} by the Critic" if sent_back
                else "passed the Critic first time"))
    with st.expander(title, expanded=expanded):
        if report.get("fallback_reason"):
            st.caption(f"Template used because: {report['fallback_reason']}")
        for i, r in enumerate(rounds, 1):
            who = "rules and an LLM review" if r.get("reviewer") == "rules+llm" else "rules"
            verdict = ":green[passed]" if r["passed"] else ":red[sent back]"
            st.markdown(f"**Pass {i}** ({who}): {verdict}")
            for fix in r.get("fixes") or []:
                st.markdown(f"- {fix}")
            if not r["passed"] and r.get("narrative"):
                st.caption("The draft it sent back:")
                st.markdown("> " + "\n>\n> ".join(r["narrative"]))
        if report.get("status") == "approved":
            st.caption("A counselor reviewed and approved this report before the borrower saw it.")


def echo_what_if(case, pause):
    """For a what-if typed in plain English: what was asked and what it was understood as."""
    ev = next((e["detail"] for e in reversed(case["events"]) if e["kind"] == "ran_agents"
               and e["detail"].get("scenario_id") == pause.get("scenario_id")), None)
    if not ev or not ev.get("asked"):
        return
    understood = "; ".join(_describe(k, v) for k, v in ev["changes"].items()
                           if k not in ("purchase.target_state", "purchase.target_county_name"))
    parent = scenario(case, pause["scenario_id"]).get("parent_id")
    st.info(f"You asked: \"{ev['asked']}\"  \nI understood: **{understood}**.  \n"
            f"Not right? Ask again from scenario {parent}, or use the form.")


def suggestions_panel(view, case, pause):
    """The changes the system tried after the baseline (scenario fan-out), each with a Try this button."""
    items = pause.get("suggestions") or []
    if not items:
        return
    base = scenario(case, case["suggestions"][0]["parent_id"])["label"] if case.get("suggestions") else "Baseline"
    st.markdown("### Suggested changes")
    st.caption(f"Tried for you from \"{base}\" with the same models, best first. "
               "Try one to get its full report.")
    tried = {e["detail"]["from_suggestion"]: e["detail"]["scenario_id"] for e in case["events"]
             if e["kind"] == "ran_agents" and "from_suggestion" in e["detail"]}
    for s in items:
        with st.container(border=True):
            c_text, c_btn = st.columns([5, 1])
            c_text.markdown(f"**{s['number']}. {s['label']}**  \n{s['summary'].split(': ', 1)[-1] if s.get('summary') else ''}")
            if s["number"] in tried:
                c_btn.caption(f"Tried: scenario {tried[s['number']]}")
            elif c_btn.button("Try this", key=f"suggestion_{s['number']}", type="primary" if not tried and s["number"] == 1 else "secondary"):
                act(navigator().reply, view.session_id, {"action": "what_if", "suggestion": s["number"]})


def what_if_form(view, case, pause):
    st.markdown("### Try a what-if")
    scen_ids = [s["id"] for s in case["scenarios"] if s.get("report")]
    base_id = st.selectbox("Start from scenario", scen_ids, scen_ids.index(pause["scenario_id"]),
                           format_func=lambda i: f"{i}: {scenario(case, i)['label']}")
    if config.llm_enabled():
        with st.form(f"what_if_words_{base_id}"):
            words = st.text_input("Ask in your own words",
                                  placeholder="e.g. what if I put 20% down and pay off the car?")
            asked = st.form_submit_button("Ask", type="primary")
        if asked and words.strip():
            act(navigator().reply, view.session_id,
                {"action": "what_if", "text": words.strip(), "from_scenario": base_id})
        st.caption("Or change the numbers:")
    else:
        st.caption("Change the numbers below. " + NEEDS_CLAUDE.replace("Turn on", "Or turn on"))
    base = scenario(case, base_id)["profile"]
    b, f, p = base["borrower"], base["finances"], base["purchase"]
    debts = [d["name"] for d in f["monthly_debts"]]
    with st.form(f"what_if_{base_id}"):
        c1, c2, c3 = st.columns(3)
        with c1:
            down = st.number_input("Down payment ($)", 0, None, int(p["down_payment"]), 1000)
            price = st.number_input("Price ($)", 1, None, int(p["purchase_price"]), 5000)
            savings = st.number_input("Savings ($)", 0, None, int(f["savings"]), 1000)
        with c2:
            income = st.number_input("Yearly income ($)", 1, None, int(f["annual_income"]), 1000)
            credit = st.number_input("Credit score", 300, 850, int(b["credit_score"] or 700))
            payoff = st.selectbox("Pay off a debt", ["(none)", *debts])
        with c3:
            fips = st.selectbox("County", list(COUNTIES), list(COUNTIES).index(p["target_county_fips"])
                                if p.get("target_county_fips") in COUNTIES else 0, format_func=county_label)
            ptype = st.selectbox("Property type", list(PROPERTY_TYPES)[2:] + ["single_family"],
                                 (list(PROPERTY_TYPES)[2:] + ["single_family"]).index(p["property_type"])
                                 if p["property_type"] in PROPERTY_TYPES and p["property_type"] != "townhouse" else 0,
                                 format_func=PROPERTY_TYPES.get)
            term = st.selectbox("Loan term", [360, 240, 180], [360, 240, 180].index(p["loan_term_months"])
                                if p["loan_term_months"] in (360, 240, 180) else 0,
                                format_func=lambda m: f"{m // 12} years")
        label = st.text_input("Name this scenario (optional)")
        c_run, c_done, c_quit = st.columns(3)
        run = c_run.form_submit_button("Run what-if", type="primary")
        done = c_done.form_submit_button("I'm done: make my action plan")
        quit_ = c_quit.form_submit_button("Stop here")

    if run:
        changes = {}
        for path, new, old in [("purchase.down_payment", down, p["down_payment"]),
                               ("purchase.purchase_price", price, p["purchase_price"]),
                               ("finances.savings", savings, f["savings"]),
                               ("finances.annual_income", income, f["annual_income"]),
                               ("borrower.credit_score", credit, b["credit_score"] or 700),
                               ("purchase.property_type", ptype, p["property_type"]),
                               ("purchase.loan_term_months", term, p["loan_term_months"])]:
            if new != old:
                changes[path] = new
        if fips != p.get("target_county_fips"):
            changes |= {"purchase.target_state": COUNTIES[fips][0], "purchase.target_county_fips": fips,
                        "purchase.target_county_name": COUNTIES[fips][1]}
        if payoff != "(none)":
            changes["finances.remove_debt"] = payoff
        if not changes:
            st.warning("Change at least one value first.")
            return
        reply = {"action": "what_if", "changes": changes, "from_scenario": base_id}
        if label.strip():
            reply["label"] = label.strip()
        else:
            reply["label"] = ", ".join(_describe(k, v) for k, v in changes.items()
                                       if k not in ("purchase.target_state", "purchase.target_county_name"))
        act(navigator().reply, view.session_id, reply)
    if done:
        act(navigator().reply, view.session_id, {"action": "done"})
    if quit_:
        act(navigator().reply, view.session_id, {"action": "give_up"})


def _describe(path: str, v) -> str:
    names = {"purchase.down_payment": "down payment", "purchase.purchase_price": "price",
             "finances.savings": "savings", "finances.annual_income": "income",
             "borrower.credit_score": "credit score", "purchase.loan_term_months": "term"}
    if path == "finances.remove_debt":
        return f"{v} paid off"
    if path == "purchase.property_type":
        return PROPERTY_TYPES.get(v, v).split(" (")[0].lower()
    if path == "purchase.target_county_fips":
        return COUNTIES[v][1]
    if path == "purchase.loan_term_months":
        return f"{v // 12}-year term"
    return f"{names.get(path, path)} {money(v) if path != 'borrower.credit_score' else v}"


def counselor_review_panel(view, pause):
    if pause.get("error"):
        st.error(pause["error"])
    st.warning("**This report needs a counselor's review before the borrower sees it.**\n\n"
               + "\n".join(f"- {r}" for r in pause.get("reasons") or []))
    if pause.get("critic_notes"):
        with st.expander("Critic notes"):
            st.markdown("\n".join(f"- {n}" for n in pause["critic_notes"]))
    with st.container(border=True):
        st.markdown(pause["report_markdown"])
    if view.case and pause.get("scenario_id") is not None:
        review_trail(scenario(view.case, pause["scenario_id"]).get("report"))
    with st.form("review"):
        action = st.radio("Decision", ["approve", "annotate", "edit"], horizontal=True,
                          format_func={"approve": "Approve as is", "annotate": "Approve with a note",
                                       "edit": "Edit the report"}.get)
        note = st.text_area("Note for the case file (needed to annotate)")
        markdown = st.text_area("Edited report (used only with Edit)", pause["report_markdown"], height=300)
        go = st.form_submit_button("Send to the borrower", type="primary")
    if go:
        reply = {"action": action}
        if note.strip():
            reply["note"] = note.strip()
        if action == "edit":
            reply["markdown"] = markdown
        if action == "annotate" and not note.strip():
            st.warning("Add a note to annotate.")
            return
        act(navigator().reply, view.session_id, reply)


def signoff_panel(view, pause):
    if pause.get("error"):
        st.error(pause["error"])
    st.info(f"The session ended ({pause.get('ended_reason')}). Review the action plan and sign off.")
    st.markdown("**Scenarios tried**\n" + "\n".join(f"- {s}" for s in pause.get("scenarios") or []))
    st.markdown("**Action plan**\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(pause["action_plan"], 1)))
    with st.form("signoff"):
        steps = st.text_area("Edit the plan (one step per line)", "\n".join(pause["action_plan"]), height=220)
        note = st.text_area("Counselor note (optional)")
        go = st.form_submit_button("Sign off", type="primary")
    if go:
        new = [s.strip() for s in steps.splitlines() if s.strip()]
        reply = {"action": "approve"} if new == pause["action_plan"] else {"action": "edit_plan", "steps": new}
        if note.strip():
            reply["note"] = note.strip()
        act(navigator().reply, view.session_id, reply)


def ended_panel(view):
    case = view.case
    st.success(f"Session signed off ({case.get('ended_reason')}).")
    st.markdown("### Action plan\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(case["action_plan"], 1)))
    for n in case.get("counselor_notes") or []:
        st.caption(f"Counselor note: {n['text']}")
    final = case["scenarios"][-1]
    if final.get("report"):
        with st.expander(f"Final report: {final['label']}"):
            st.markdown(final["report"]["markdown"])


# ── Case file ─────────────────────────────────────────────────────────────────

def case_file(view):
    case = view.case
    if not case:
        st.caption("The case file starts once Intake has a complete profile.")
        return
    rows = []
    for s in case["scenarios"]:
        d, r, lm, rk = s["derived"], s.get("report") or {}, s.get("lender_match") or {}, s.get("risk") or {}
        rows.append({
            "#": s["id"], "Scenario": s["label"], "From": s.get("parent_id"),
            "Approval": (r.get("approval_signal") or "—").upper(),
            "Payments": (r.get("sustainability_signal") or "—").upper(),
            "Best odds": pct(100 * lm["best_approval_probability"], 0) if lm.get("best_approval_probability") else "—",
            "Risk tier": rk.get("tier") or "—",
            "DTI": pct(d.get("dti_pct")), "LTV": pct(d.get("ltv_pct")),
            "Payment": money(d.get("est_housing_payment")), "Cash left": money(d.get("cash_after_down_payment")),
            "Lender Match": lm.get("source", "—"), "Risk": rk.get("source", "—"),
            "Reran": ", ".join(s.get("rerun") or []) or "—",
            "Report": r.get("status", "—"),
        })
    st.markdown("**Scenarios**")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with_reports = [s["id"] for s in case["scenarios"] if s.get("report")]
    if with_reports:
        sid = st.selectbox("Open a scenario's report", with_reports, len(with_reports) - 1,
                           format_func=lambda i: f"{i}: {scenario(case, i)['label']}", key="case_report")
        rep = scenario(case, sid)["report"]
        with st.container(border=True):
            report_header(rep)
            st.markdown(rep["markdown"])
        review_trail(rep)
    tried = next((e["detail"] for e in case["events"] if e["kind"] == "suggested_levers"), None)
    if tried:
        st.markdown("**Changes the system tried (scenario fan-out)**")
        st.dataframe(pd.DataFrame([{"Change": t["label"], "Suggested": t["label"] in tried["suggested"],
                                    "Effect": (t["summary"] or "no material change").split(": ", 1)[-1],
                                    "Made worse": ", ".join(t["worse"]) or "—"}
                                   for t in tried["tried"]]), hide_index=True, width="stretch")
    use = totals(case)
    if use["calls"]:
        hit = f", {use['cache_hit_rate']:.0%} of input read from the prompt cache" if use["cache_hit_rate"] else ""
        st.markdown(f"**Claude usage:** {use['calls']} calls, "
                    f"{use['input_tokens'] + use['cache_read_tokens'] + use['cache_write_tokens']:,} input tokens, "
                    f"{use['output_tokens']:,} output tokens{hit}")
    st.markdown("**Events**")
    st.dataframe(pd.DataFrame([{"When": e["at"][11:19], "Event": e["kind"],
                                "Details": json.dumps({k: v for k, v in e.items() if k not in ("at", "kind")})}
                               for e in case["events"]]), hide_index=True, width="stretch")
    if case.get("counselor_notes"):
        st.markdown("**Counselor notes**\n" + "\n".join(f"- {n['text']}" for n in case["counselor_notes"]))
    with st.expander("Raw case file (JSON)"):
        st.json(case, expanded=False)


# ── Graph ─────────────────────────────────────────────────────────────────────

NODE_GROUPS = {   # node -> (fill colour, what it is)
    "intake": ("#dbeafe", "agent"), "explainer": ("#dbeafe", "agent"), "critic": ("#dbeafe", "agent"),
    "lender_match": ("#e5e7eb", "model service"), "risk": ("#e5e7eb", "model service"),
    "policy": ("#e5e7eb", "model service"),
    "suggest_levers": ("#dcfce7", "fan-out"), "score_lever": ("#dcfce7", "fan-out"),
    "rank_levers": ("#dcfce7", "fan-out"),
    "await_borrower": ("#fef3c7", "waits for a person"), "counselor_review": ("#fef3c7", "waits for a person"),
    "counselor_signoff": ("#fef3c7", "waits for a person"),
}


@st.cache_data
def graph_dot(ran: tuple[str, ...] = ()) -> str:
    """The compiled LangGraph as Graphviz DOT, drawn in the browser (no network, always current).
    Nodes in `ran` get a thick outline (what ran in the last round)."""
    g = build_graph().get_graph()
    lines = ['digraph G {', 'rankdir=TB; nodesep=0.35; ranksep=0.4;',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, fillcolor="#ffffff"];',
             'edge [fontname="Helvetica", fontsize=9, color="#6b7280"];']
    for n in g.nodes:
        if n in ("__start__", "__end__"):
            lines.append(f'"{n}" [label="{n.strip("_")}", shape=oval, fillcolor="#f3f4f6"];')
        else:
            fill, _ = NODE_GROUPS.get(n, ("#ffffff", ""))
            bold = ', penwidth=3, color="#b91c1c"' if n in ran else ""
            lines.append(f'"{n}" [label="{n}", fillcolor="{fill}"{bold}];')
    for e in g.edges:
        lines.append(f'"{e.source}" -> "{e.target}"' + (' [style=dashed];' if e.conditional else ';'))
    lines.append("}")
    return "\n".join(lines)


def last_round(case: dict | None) -> tuple[str, ...]:
    """The agents that ran in the latest round (from the case file), plus the Explainer and Critic."""
    if not case:
        return ()
    ev = next((e["detail"] for e in reversed(case["events"]) if e["kind"] == "ran_agents"), None)
    if not ev:
        return ()
    fanout = ("suggest_levers", "score_lever", "rank_levers") if ev.get("scenario_id") == 0 and case.get("suggestions") else ()
    return tuple(ev.get("agents") or ()) + fanout + ("explainer", "critic")


def graph_tab(case: dict | None = None):
    st.caption("The agent graph, drawn from the code. Solid arrows always run; dashed arrows are "
               "decisions (which agents to rerun, whether to escalate, whether the borrower is done). "
               "Lender Match, Risk and Policy run in parallel; score_lever runs once per suggested "
               "change, in parallel.")
    legend = {}
    for fill, kind in NODE_GROUPS.values():
        legend.setdefault(kind, fill)
    st.markdown("  ".join(f'<span style="background:{fill};padding:2px 8px;border-radius:6px;'
                          f'border:1px solid #d1d5db">{kind}</span>' for kind, fill in legend.items()),
                unsafe_allow_html=True)
    ran = last_round(case)
    if ran:
        st.caption("Outlined in red: what ran for the latest scenario: " + ", ".join(ran) + ".")
    st.graphviz_chart(graph_dot(ran), width="stretch")


# ── Page ──────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(page_title="Mortgage Readiness Navigator", layout="wide")
    st.title("Mortgage Readiness Navigator")
    sidebar()
    if st.session_state.get("flash"):
        st.error(st.session_state.pop("flash"))
    view = st.session_state.get("view")
    if not view:
        start_tab, graph = st.tabs(["Start", "Graph"])
        with start_tab:
            start_screen()
        with graph:
            graph_tab()
        return

    pause = view.pause
    who = ROLE_LABEL.get(view.waiting_on) if pause else None
    if pause:
        st.markdown(f"Session `{view.session_id}` · waiting on the **{who}**")
    tabs = st.tabs(["Borrower", "Counselor", "Case file", "Graph"])
    with tabs[0]:
        if view.ended:
            ended_panel(view)
        elif pause["role"] == "borrower" and pause["type"] == "intake_questions":
            intake_panel(view, pause)
        elif pause["role"] == "borrower":
            borrower_panel(view, pause)
        else:
            st.info("Waiting on the counselor. Open the **Counselor** tab.")
    with tabs[1]:
        if view.ended:
            ended_panel(view)
        elif pause["role"] != "counselor":
            st.info("Nothing to review right now. The borrower has the next step.")
        elif pause["type"] == "intake_questions":
            intake_panel(view, pause)
        elif pause["type"] == "counselor_review":
            counselor_review_panel(view, pause)
        elif pause["type"] == "counselor_signoff":
            signoff_panel(view, pause)
    with tabs[2]:
        case_file(view)
    with tabs[3]:
        graph_tab(view.case)


main()
