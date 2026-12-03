"""Mortgage Readiness Navigator: the chat layout (borrower and counselor side by side).

Run from orchestrator/, with the venv active:
    streamlit run app/chat_app.py

The same graph and sessions as app/streamlit_app.py (the tabbed layout, which stays as it is);
this file only arranges them differently:
- left: the borrower's conversation. Their messages, the Navigator's replies and report cards,
  and one box at the bottom: an answer during Intake, a what-if after a report (needs Claude;
  without it, small forms appear in the thread instead);
- right: the counselor's desk, the human in the loop. It lights up when a report is flagged
  and at the end for sign-off;
- across the top: progress, and a row of agent ticks showing what ran for the latest step.
It reuses the tabbed app's panels (forms, report cards, counselor review), so behaviour matches.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit_app as ui  # noqa: E402  (its main() runs only under `streamlit run app/streamlit_app.py`)
from navigator import config  # noqa: E402

YOU, NAV, COUNSELOR = "🏠", "🧭", "🧑‍💼"

CHAT_STYLE = """<style>
.mrn-agents { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin: 0 0 12px; font-size: 0.86rem; }
.mrn-agent { padding: 3px 10px; border-radius: 8px; border: 1px solid #e5e7eb; background: #ffffff; color: #374151; }
.mrn-agent.ok { background: #f0fdf4; border-color: #bbf7d0; color: #166534; }
.mrn-agent.stub { background: #fffbeb; border-color: #fde68a; color: #92400e; }
.mrn-agent.wait { background: #fef2f2; border-color: #fecaca; color: #991b1b; font-weight: 600; }
.mrn-agent.off { color: #9ca3af; }
.mrn-arrow { color: #9ca3af; }
.mrn-desk-head { font-weight: 700; font-size: 1.05rem; }
.mrn-who { font-size: 0.78rem; color: #6b7280; margin-bottom: 2px; }
.mrn-mini { font-size: 0.85rem; color: #6b7280; }
.mrn-line { display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 4px; }
.mrn-pill { background: #f3f4f6; border-radius: 999px; padding: 3px 10px; font-size: 0.9rem; color: #374151; }
.mrn-why { margin: 4px 0 2px; font-size: 0.95rem; }
.mrn-why b { color: #374151; }
.mrn-help { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 10px; padding: 8px 12px;
            margin: 6px 0 4px; font-size: 0.95rem; }
.mrn-flag { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; border-radius: 10px;
            padding: 8px 12px; margin: 4px 0 8px; font-size: 0.95rem; }
div[data-testid="stMetricValue"] { font-size: 1.5rem; }
/* Two panes that scroll on their own; the page itself stays put. */
.st-key-chat_pane, .st-key-side_pane { height: calc(100vh - 255px) !important; min-height: 380px; }
.st-key-chat_pane_start, .st-key-side_pane_start { height: calc(100vh - 190px) !important; min-height: 380px; }
.mrn-head { font-size: 1.35rem; font-weight: 700; margin: -2.2rem 0 0.2rem; }
.mrn-pane-title { font-weight: 600; color: #374151; margin-bottom: 2px; }
div[data-testid="stMetricLabel"] p { font-size: 0.85rem; }
</style>"""


# ── Short, scannable pieces ────────────────────────────────────────────────────

def k(x) -> str:
    """$120,000 -> $120k; $450,000 -> $450k; $1,026 -> $1,026."""
    return "—" if x is None else f"${x / 1000:,.0f}k" if x >= 10_000 else f"${x:,.0f}"


def profile_line(profile: dict) -> str:
    """The borrower's situation as a row of pills (anything missing says so)."""
    b, f, p = profile.get("borrower", {}), profile.get("finances", {}), profile.get("purchase", {})
    debts = f.get("monthly_debts")
    kind = ui.PROPERTY_TYPES.get(p.get("property_type"), p.get("property_type") or "home").split(" (")[0]
    kind = {"Townhouse in a planned community": "townhouse (PUD)", "Townhouse owned as a condo unit":
            "townhouse (condo)"}.get(kind, kind.lower())
    price, down = p.get("purchase_price"), p.get("down_payment")
    place = ", ".join(x for x in (p.get("target_county_name"), p.get("target_state")) if x)
    pills = [
        f"💵 {k(f.get('annual_income'))} income" if f.get("annual_income") else "💵 income ?",
        f"🏦 {k(f.get('savings'))} saved" if f.get("savings") is not None else "🏦 savings ?",
        f"🏠 {k(price)} {kind}" + (f", {down / price:.0%} down" if price and down is not None else ""),
        "🧾 no debts" if debts == [] else
        f"🧾 {len(debts)} debt{'s' if len(debts) > 1 else ''} · {k(sum(d['monthly_payment'] for d in debts))}/mo"
        if debts else "🧾 debts ?",
        f"📊 credit {b['credit_score']}" if b.get("credit_score") else "📊 credit ?",
        f"📍 {place}" if place else "📍 where ?",
    ]
    if p.get("loan_type") == "fha":
        pills.append("FHA loan")
    return '<div class="mrn-line">' + "".join(f'<span class="mrn-pill">{x}</span>' for x in pills) + "</div>"


def summary_card(case: dict, scen: dict, with_help: bool = True):
    """The report at a glance: two answers, four numbers, why, and what helps most.
    The full report and how it was checked are one click away."""
    rep, d = scen["report"], scen["derived"]
    lm, rk = scen.get("lender_match") or {}, scen.get("risk") or {}
    ui.report_header(rep)
    odds = lm.get("best_approval_probability")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Approval odds", f"{odds:.0%}" if odds is not None else "—")
    c2.metric("Payment risk", (rk.get("tier") or "not assessed").capitalize() if rk.get("assessed", True)
              else "Not assessed")
    c3.metric("Debt-to-income", ui.pct(d.get("dti_pct")))
    c4.metric("Payment / mo", ui.money(d.get("est_housing_payment")))
    why = [w.split(" (")[0] for w in (rk.get("top_factors") or [])][:3]
    if why:
        st.markdown(f'<div class="mrn-why"><b>Biggest risk factors:</b> {", ".join(why).lower().capitalize()}</div>',
                    unsafe_allow_html=True)
    if with_help and scen["kind"] == "baseline" and case.get("suggestions"):
        top = case["suggestions"][0]
        effect = (top.get("suggestion") or {}).get("summary", "").split(": ", 1)[-1]
        st.markdown(f'<div class="mrn-help">💡 <b>Helps most:</b> {top["label"]}'
                    f'{" · " + effect if effect else ""}</div>', unsafe_allow_html=True)
    with st.expander("Read the full report"):
        st.markdown(rep["markdown"])
    ui.review_trail(rep)


# ── Who said what: the thread is rebuilt from the case file on every run ─────────

def said(session_id: str) -> list[str]:
    """What the borrower typed during Intake (the case file starts after Intake)."""
    return st.session_state.setdefault("said", {}).setdefault(session_id, [])


def reply(view, value: dict, typed: str | None = None):
    if typed:
        said(view.session_id).append(typed)
    ui.act(ui.navigator().reply, view.session_id, value)


def bubble(who: str, name: str | None = None):
    msg = st.chat_message("user" if who == YOU else "assistant", avatar=who)
    if name:
        msg.markdown(f'<div class="mrn-who">{name}</div>', unsafe_allow_html=True)
    return msg


def opening(view, profile: dict | None):
    with bubble(NAV, "Navigator"):
        st.markdown("Hi! I'll check **can you get approved** and **can you afford the payments**, then we'll "
                    "try changes together.")
    typed = said(view.session_id)
    with bubble(YOU, "You"):
        if typed:
            st.markdown(typed[0])
        if profile:
            st.markdown(profile_line(profile), unsafe_allow_html=True)


def agents_line(scen: dict, reused: bool) -> str:
    names = {"lender_match": "Lender Match", "risk": "Risk", "policy": "Policy"}
    ran = [names[a] for a in scen.get("rerun") or [] if a in names]
    if reused:
        return "reused the suggestion's scores"
    return ("checked by " + ", ".join(ran)) if ran else "only the explanation changed"


def report_card(view, scen: dict, latest: bool):
    case = view.case
    if latest:
        summary_card(case, scen)
    else:                                     # earlier reports: one line, details on click
        rep = scen["report"]
        st.markdown(f"Approval **{ui.SIGNAL_TEXT.get(rep['approval_signal'], (rep['approval_signal'],))[0]}** · "
                    f"Payments **{ui.SIGNAL_TEXT.get(rep['sustainability_signal'], (rep['sustainability_signal'],))[0]}**")
        with st.expander("Open this report"):
            summary_card(case, scen, with_help=False)


def counselor_said(case: dict, scen_id: int) -> str | None:
    acts = [e["detail"].get("action") for e in case["events"]
            if e["kind"] == "counselor_action" and e["detail"].get("scenario_id") == scen_id]
    if not acts:
        return None
    notes = [n["text"] for n in case.get("counselor_notes") or [] if n.get("scenario_id") == scen_id]
    text = {"approve": "I reviewed this report before you saw it, and it's ready.",
            "annotate": "I reviewed this report before you saw it, and added a note.",
            "edit": "I reviewed this report and edited it before you saw it."}.get(acts[-1], "I reviewed this report.")
    return text + "".join(f"\n\n> {n}" for n in notes)


def borrower_thread(view):
    case, pause = view.case, view.pause
    profile = case["scenarios"][0]["profile"] if case else (pause or {}).get("understood")
    opening(view, profile)
    typed = said(view.session_id)

    if case:
        turns = next((e["detail"].get("turns", 0) for e in case["events"] if e["kind"] == "intake_complete"), 0)
        if turns:
            for t in typed[1:]:
                with bubble(YOU, "You"):
                    st.markdown(t)

        pending = pause and pause["type"] == "counselor_review"
        shown = [s for s in case["scenarios"] if s.get("report")
                 and not (pending and s["id"] == pause["scenario_id"])]
        events = {e["detail"].get("scenario_id"): e["detail"] for e in case["events"] if e["kind"] == "ran_agents"}
        for i, s in enumerate(shown):
            ev = events.get(s["id"], {})
            latest = i == len(shown) - 1 and not pending
            if s["kind"] == "what_if":
                with bubble(YOU, "You"):
                    if ev.get("asked"):
                        st.markdown(ev["asked"])
                    elif "from_suggestion" in ev:
                        st.markdown(f"Let's try suggestion {ev['from_suggestion']}: **{s['label']}**")
                    else:
                        st.markdown(f"What if: **{s['label']}**?")
            note = counselor_said(case, s["id"])
            if note:
                with bubble(COUNSELOR, "Housing counselor"):
                    st.markdown(note)
            if latest:
                st.markdown('<div class="mrn-latest"></div>', unsafe_allow_html=True)
            with bubble(NAV, f"Navigator · {s['label']} · {agents_line(s, 'from_suggestion' in ev)}"):
                if ev.get("asked"):
                    ui.echo_what_if(case, {"scenario_id": s["id"]})
                report_card(view, s, latest)
                if latest and pause and pause["type"] == "report":
                    next_steps(view, case, pause)

    if view.ended:
        with bubble(YOU, "You"):
            st.markdown("I'm done. What should I do next?")
        with bubble(COUNSELOR, "Housing counselor"):
            st.markdown("I've reviewed your plan and signed off. Here are your next steps:")
            st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(case["action_plan"], 1)))
            for n in case.get("counselor_notes") or []:
                if n.get("scenario_id") is None:
                    st.markdown(f"> {n['text']}")
        return
    if not pause:
        return
    if pause["type"] == "intake_questions" and pause["role"] == "borrower":
        with bubble(NAV, "Navigator · Intake"):
            st.markdown("A few more details first:")
            if config.llm_enabled():                        # answered in the chat box below
                st.markdown("\n".join(f"- {q['question']}" for q in pause["questions"]))
            else:                                           # answered in the form
                ui.intake_panel(view, {**pause, "understood": None})
    elif pause["type"] == "counselor_review":
        with bubble(NAV, "Navigator"):
            st.markdown("⏳ **A housing counselor is checking your report** before you see it.")
    elif pause["type"] == "counselor_signoff":
        with bubble(YOU, "You"):
            st.markdown("I'm done. What should I do next?")
        with bubble(NAV, "Navigator"):
            st.markdown("⏳ **A housing counselor is checking your action plan.**")


def chat_box(view):
    pause = view.pause
    if view.ended or not pause or pause["role"] != "borrower":
        st.chat_input("Waiting on the counselor…" if pause else "Session finished", disabled=True)
        return
    if not config.llm_enabled():
        st.chat_input("Turn on “Use Claude” in the sidebar to type here; use the forms above meanwhile",
                      disabled=True)
        return
    kind = pause["type"]
    text = st.chat_input("Answer in your own words…" if kind == "intake_questions"
                         else "Ask a what-if, e.g. what if I put 20% down and pay off the car?")
    if text:
        if kind == "intake_questions":
            reply(view, {"text": text}, typed=text)
        else:
            reply(view, {"action": "what_if", "text": text})


NEXT = ["💡 Suggestions", "✏️ My own what-if", "✅ Finish"]


def next_steps(view, case, pause):
    """What next, in one row: try a suggestion, your own what-if, or finish."""
    options = NEXT if pause.get("suggestions") else NEXT[1:]
    if pause.get("error") or st.session_state.get("what_if_problem"):
        st.session_state.chat_next = "✏️ My own what-if"
    if st.session_state.get("chat_next") not in options:
        st.session_state.chat_next = options[0]
    choice = st.segmented_control("What next?", options, key="chat_next")
    if choice == "💡 Suggestions":
        tried = {e["detail"]["from_suggestion"]: e["detail"]["scenario_id"] for e in case["events"]
                 if e["kind"] == "ran_agents" and "from_suggestion" in e["detail"]}
        for sug in pause["suggestions"]:
            effect = (sug.get("summary") or "").split(": ", 1)[-1]
            c_text, c_btn = st.columns([4, 1], vertical_alignment="center")
            c_text.markdown(f"**{sug['label']}**  \n<span class='mrn-mini'>{effect}</span>", unsafe_allow_html=True)
            if sug["number"] in tried:
                c_btn.caption("✓ tried")
            elif c_btn.button("Try", key=f"try_{sug['number']}", width="stretch",
                              type="primary" if sug["number"] == 1 and not tried else "secondary"):
                reply(view, {"action": "what_if", "suggestion": sug["number"]})
    elif choice == "✏️ My own what-if":
        if pause.get("error"):
            st.error(pause["error"])
        if config.llm_enabled():
            st.caption("Type it in the box at the bottom, or change the numbers here:")
        _what_if(view, case, pause)
    else:
        c1, c2 = st.columns(2)
        if c1.button("I'm done: make my plan", type="primary", width="stretch"):
            reply(view, {"action": "done"})
        if c2.button("Stop here", width="stretch"):
            reply(view, {"action": "give_up"})


def _what_if(view, case, pause):
    with st.container():
        ui.what_if_form(view, case, pause)


# ── The counselor's desk ───────────────────────────────────────────────────────

def counselor_desk(view):
    pause = view.pause if view else None
    waiting = bool(pause and pause["role"] == "counselor" and not view.ended)
    with st.container():                     # the pane around it has the border
        st.markdown(f'<div class="mrn-desk-head">{COUNSELOR} Counselor desk</div>', unsafe_allow_html=True)
        if not view:
            st.caption("Sessions that need a person appear here.")
        elif waiting and pause["type"] == "counselor_review":
            review(view, pause)
        elif waiting and pause["type"] == "counselor_signoff":
            st.error("**Action plan waiting for your sign-off**")
            ui.signoff_panel(view, pause)
        elif waiting and pause["type"] == "intake_questions":
            st.error("**Intake handed over: please complete the profile**")
            ui.intake_panel(view, pause)
        elif view.ended:
            st.success("Signed off. Nothing waiting.")
        else:
            st.markdown("✓ Nothing waiting. The borrower has the next step.")
        st.caption("Steps in when something is flagged, and signs off every plan.",
                   help="Flagged: payment risk is red · approval is red and risk unknown · the models are "
                        "down · the Critic can't fix a report · Claude fails.")
        if view and view.case:
            history = [e for e in view.case["events"] if e["kind"] in ("escalated", "counselor_action")]
            if history:
                with st.expander(f"Desk history ({len(history)})"):
                    for e in history:
                        d = e["detail"]
                        what = ("Flagged: " + "; ".join(d.get("reasons", []))) if e["kind"] == "escalated" \
                            else f"Counselor: {d.get('action')}"
                        st.markdown(f"- {e['at'][11:16]} · {what}")


def review(view, pause):
    """A flagged report: why, the summary card, and the decision. Full report on a click."""
    if pause.get("error"):
        st.error(pause["error"])
    reasons = "".join(f"<div>⚠️ {r}</div>" for r in pause.get("reasons") or [])
    st.markdown(f'<div class="mrn-flag"><b>Check before the borrower sees it</b>{reasons}</div>',
                unsafe_allow_html=True)
    scen = ui.scenario(view.case, pause["scenario_id"])
    summary_card(view.case, scen, with_help=False)
    action = st.radio("Decision", ["approve", "annotate", "edit"], horizontal=True, key="review_action",
                      format_func={"approve": "Approve", "annotate": "Approve with a note",
                                   "edit": "Edit"}.get)
    with st.form("review"):
        note = st.text_input("Note" + (" (required)" if action == "annotate" else " (optional)"))
        markdown = pause["report_markdown"]
        if action == "edit":
            markdown = st.text_area("Edit the report", pause["report_markdown"], height=300)
        go = st.form_submit_button("Send to the borrower", type="primary")
    if go:
        if action == "annotate" and not note.strip():
            st.warning("Add a note first.")
            return
        out = {"action": action, **({"note": note.strip()} if note.strip() else {}),
               **({"markdown": markdown} if action == "edit" else {})}
        ui.act(ui.navigator().reply, view.session_id, out)


# ── The right-hand panel: counselor desk, case file, how it works ──────────────

PANELS = ["Counselor desk", "Case file", "How it works"]


def side_panel(view, pane_key: str = "side_pane"):
    """Half the page: the counselor's desk, the case file, or the diagram. It opens on the desk
    whenever a person is needed; otherwise it stays on what the user picked."""
    pause = view.pause if view else None
    needs_person = bool(pause and pause["role"] == "counselor" and not view.ended)
    turn = (view.session_id, (pause or {}).get("type"), (pause or {}).get("scenario_id")) if view else None
    if st.session_state.get("panel_turn") != turn:
        st.session_state.panel_turn = turn
        if needs_person or st.session_state.get("panel") not in PANELS:
            st.session_state.panel = "Counselor desk"
    options = PANELS if view else ["Counselor desk", "How it works"]
    if st.session_state.get("panel") not in options:
        st.session_state.panel = "Counselor desk"
    labels = {"Counselor desk": f"{COUNSELOR} Counselor desk" + (" ⏳" if needs_person else ""),
              "Case file": "📁 Case file", "How it works": "🧭 How it works"}
    panel = st.segmented_control("Panel", options, key="panel", format_func=labels.get,
                                 label_visibility="collapsed", width="stretch")
    with st.container(height=560, border=True, key=pane_key):
        if panel == "Case file":
            case_panel(view)
        elif panel == "How it works":
            ui.graph_tab(view.case if view else None)
        else:
            counselor_desk(view)


def case_panel(view):
    case = view.case
    if not case:
        st.info("The case file starts once Intake has the whole profile.")
        return
    events = case["events"]
    use = ui.totals(case)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Scenarios", len(case["scenarios"]))
    c2.metric("Changes tried", len(case.get("suggestions") or []) and
              len(next((e["detail"]["tried"] for e in events if e["kind"] == "suggested_levers"), [])))
    c3.metric("Counselor checks", sum(e["kind"] == "counselor_action" for e in events))
    c4.metric("Claude calls", use["calls"])
    if st.button("⛶ Open full case file", width="stretch"):
        full_case_file(view)
    ui.case_file(view, key="case_report_panel")


@st.dialog("Case file: everything the Navigator did", width="large")
def full_case_file(view):
    ui.case_file(view, key="case_report_dialog")


# ── Agent ticks: what ran for the latest step ──────────────────────────────────

def chip(text: str, kind: str = "") -> str:
    return f'<span class="mrn-agent {kind}">{text}</span>'


def agent_strip(view):
    case, pause = view.case, view.pause
    arrow = '<span class="mrn-arrow">→</span>'
    if not case:
        chips = [chip("Intake: asking", "wait"), chip("Lender Match", "off"), chip("Risk", "off"),
                 chip("Policy", "off"), chip("Explainer", "off"), chip("Critic", "off"), chip("Counselor", "off")]
    else:
        scen = case["scenarios"][-1]
        rep, rerun = scen.get("report") or {}, set(scen.get("rerun") or [])

        def svc(key, label):
            r = scen.get(key) or {}
            src = r.get("source")
            if key not in rerun and src:
                return chip(f"{label} · reused", "off")
            return {"service": chip(f"✓ {label}", "ok"), "stub": chip(f"{label} · stand-in", "stub"),
                    "unavailable": chip(f"{label} · unavailable", "wait")}.get(src, chip(label, "off"))
        rounds = rep.get("critic_rounds") or []
        sent_back = sum(not r["passed"] for r in rounds)
        critic = chip(f"✓ Critic{f' · sent back {sent_back}×' if sent_back else ''}", "ok") if rounds \
            else chip("Critic", "off")
        writer = chip("✓ Explainer · Claude" if rep.get("writer") == "llm" else "✓ Explainer · template", "ok") \
            if rep else chip("Explainer", "off")
        fan = [chip(f"✓ Suggested changes · {len(case['suggestions'])}", "ok")] \
            if scen["kind"] == "baseline" and case.get("suggestions") else []
        if pause and pause["role"] == "counselor" and not view.ended:
            counselor = chip("Counselor · reviewing ⏳", "wait")
        elif view.ended:
            counselor = chip("✓ Counselor signed off", "ok")
        elif rep.get("status") == "approved":
            counselor = chip("✓ Counselor approved", "ok")
        else:
            counselor = chip("Counselor · not needed", "off")
        chips = [chip("✓ Intake", "ok"), svc("lender_match", "Lender Match"), svc("risk", "Risk"),
                 svc("policy", "Policy"), *fan, writer, critic, counselor]
    st.markdown(f'<div class="mrn-agents">{arrow.join(chips)}</div>', unsafe_allow_html=True)


# ── Start: pick a demo borrower or describe yourself ───────────────────────────

def start_chat(input_box: bool = True):
    with bubble(NAV, "Navigator"):
        st.markdown("Hi! I'll check **can you get approved** and **can you afford the payments**, then we'll "
                    "try changes together. No credit check.")
        names = [*ui.PERSONAS, ui.OWN_NUMBERS]
        pick = st.selectbox("Start with a demo borrower, or your own numbers", names,
                            names.index(ui.DEFAULT_PERSONA),
                            format_func=lambda n: ui.PERSONAS[n]["title"] if n in ui.PERSONAS
                            else "Enter my own numbers")
        if pick == ui.OWN_NUMBERS:
            ui.start_form()
        else:
            persona = ui.PERSONAS[pick]
            st.markdown(profile_line(persona["profile"]), unsafe_allow_html=True)
            st.caption(f"Demo borrower (fictional): {persona['shows']}")
            if st.button("Start with this borrower", type="primary"):
                ui.act(ui.navigator().start, copy.deepcopy(persona["profile"]))
    if input_box:
        start_input()


def start_input():
    if config.llm_enabled():
        text = st.chat_input("Or tell me about your situation in your own words…")
        if text:
            st.session_state.pending_said = text
            ui.act(ui.navigator().start, {}, None, text)
    else:
        st.chat_input("Turn on “Use Claude” in the sidebar to describe your situation in your own words",
                      disabled=True)


def scroll_to_latest(selector: str = ".mrn-latest"):
    """Scroll the chat pane (not the page) to the newest report or the end of the conversation.
    The new content may render a moment after this script, so it retries for about 1.5 s."""
    import streamlit.components.v1 as components
    components.html("<script>let n = 0; const go = () => {"
                    f"const all = window.parent.document.querySelectorAll('{selector}');"
                    "const el = all[all.length - 1];"
                    "if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'});"
                    "else if (n++ < 15) setTimeout(go, 100); }; setTimeout(go, 150);</script>", height=0)


# ── Page ───────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(page_title="Mortgage Readiness Navigator", layout="wide",
                       initial_sidebar_state="collapsed")
    st.html(ui.STYLE + CHAT_STYLE)
    st.markdown('<div class="mrn-head">🧭 Mortgage Readiness Navigator</div>', unsafe_allow_html=True)
    ui.sidebar()
    if st.session_state.get("flash"):
        st.error(st.session_state.pop("flash"))
    view = st.session_state.get("view")
    if view and st.session_state.get("pending_said"):        # the first message, typed before the session existed
        said(view.session_id).insert(0, st.session_state.pop("pending_said"))

    if view:
        ui.stepper(ui.stage(view))
        agent_strip(view)
    left, right = st.columns(2, gap="medium")
    suffix = "" if view else "_start"
    with left:
        st.markdown(f'<div class="mrn-pane-title">{YOU} Borrower: the customer</div>', unsafe_allow_html=True)
        with st.container(height=560, border=True, key=f"chat_pane{suffix}"):
            if view:
                borrower_thread(view)
                st.markdown('<div class="mrn-end"></div>', unsafe_allow_html=True)
            else:
                start_chat(input_box=False)
        if view:
            chat_box(view)
        else:
            start_input()
    with right:
        side_panel(view, pane_key=f"side_pane{suffix}")

    turn = (view.session_id, (view.pause or {}).get("type"), len((view.case or {}).get("events", []))) if view else None
    if turn and st.session_state.get("chat_turn") != turn:
        # a report: show its top; anything else (a question, a wait, the plan): show the end
        scroll_to_latest(".mrn-latest" if (view.pause or {}).get("type") == "report" else ".mrn-end")
    st.session_state.chat_turn = turn


main()
