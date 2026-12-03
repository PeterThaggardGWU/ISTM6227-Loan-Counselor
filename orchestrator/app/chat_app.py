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
</style>"""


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
        st.markdown("Hi! I'll show how ready you are for a mortgage: **can you get approved**, and **can you "
                    "sustain the payments**. Then we can try changes together. A housing counselor checks "
                    "anything risky, and signs off your plan at the end.")
    typed = said(view.session_id)
    with bubble(YOU, "You"):
        if typed:
            st.markdown(typed[0])
        else:
            st.markdown("Here's my situation:")
        if profile:
            st.markdown(ui.profile_summary(profile))


def agents_line(scen: dict, reused: bool) -> str:
    names = {"lender_match": "Lender Match", "risk": "Risk", "policy": "Policy"}
    ran = [names[a] for a in scen.get("rerun") or [] if a in names]
    if not ran:
        return "Only the explanation needed updating."
    text = "Checked with " + ", ".join(ran)
    if reused:
        text += " (Lender Match and Risk reused from the suggestion, which already scored this)"
    return text + "."


def report_card(view, scen: dict, latest: bool):
    rep = scen["report"]
    ui.report_header(rep)
    if latest:
        with st.container(border=True):
            st.markdown(rep["markdown"])
        ui.review_trail(rep)
    else:
        with st.expander(f"Full report: {scen['label']}"):
            st.markdown(rep["markdown"])
            ui.review_trail(rep)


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
            with bubble(NAV, "Navigator · Intake"):
                st.markdown(f"I needed {turns} more detail{'s' if turns > 1 else ''} before checking lenders "
                            "and risk. Thanks, that's everything.")
                for t in typed[1:]:
                    st.caption(f"You said: “{t}”")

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
            with bubble(NAV, f"Navigator · {'Your first report' if s['kind'] == 'baseline' else 'New report'}"):
                st.markdown(f"**{s['label']}** · {agents_line(s, 'from_suggestion' in ev)}")
                if ev.get("asked"):
                    ui.echo_what_if(case, {"scenario_id": s["id"]})
                report_card(view, s, latest)
                if latest and pause and pause["type"] == "report":
                    ui.next_steps(view, case, pause)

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
            st.markdown("A few more details before I check lenders and risk:")
            if config.llm_enabled():                        # answered in the chat box below
                st.markdown("\n".join(f"- {q['question']}" for q in pause["questions"]))
            else:                                           # answered in the form
                ui.intake_panel(view, {**pause, "understood": None})
    elif pause["type"] == "counselor_review":
        with bubble(NAV, "Navigator"):
            st.markdown("⏳ **Your report is with a housing counselor.** Something was flagged, so a person "
                        "checks it before you see it. This keeps risky advice from reaching you unchecked.")
    elif pause["type"] == "counselor_signoff":
        with bubble(YOU, "You"):
            st.markdown("I'm done. What should I do next?")
        with bubble(NAV, "Navigator"):
            st.markdown("⏳ **I've drafted your action plan, and a housing counselor is checking it** before "
                        "it's final.")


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


# ── The counselor's desk ───────────────────────────────────────────────────────

def counselor_desk(view):
    pause = view.pause if view else None
    waiting = bool(pause and pause["role"] == "counselor" and not view.ended)
    with st.container(border=True):
        st.markdown(f'<div class="mrn-desk-head">{COUNSELOR} Counselor desk</div>'
                    '<div class="mrn-mini">The human in the loop: a HUD-approved housing counselor</div>',
                    unsafe_allow_html=True)
        if not view:
            st.caption("Sessions that need a person appear here.")
        elif waiting and pause["type"] == "counselor_review":
            ui.counselor_review_panel(view, pause)          # opens with why it was flagged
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
        st.markdown('<div class="mrn-mini"><b>Steps in when:</b> payment risk is red · approval is red and '
                    'risk unknown · the models are down · the Critic can\'t fix a report · Claude fails · and '
                    'always to sign off the action plan.</div>', unsafe_allow_html=True)
        if view and view.case:
            history = [e for e in view.case["events"] if e["kind"] in ("escalated", "counselor_action")]
            if history:
                with st.expander(f"Desk history ({len(history)})"):
                    for e in history:
                        d = e["detail"]
                        what = ("Flagged: " + "; ".join(d.get("reasons", []))) if e["kind"] == "escalated" \
                            else f"Counselor: {d.get('action')}"
                        st.markdown(f"- {e['at'][11:16]} · {what}")


# ── The right-hand panel: counselor desk, case file, how it works ──────────────

PANELS = ["Counselor desk", "Case file", "How it works"]


def side_panel(view):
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

def start_chat():
    with bubble(NAV, "Navigator"):
        st.markdown("Hi! I'll show how ready you are for a mortgage: **can you get approved**, and **can you "
                    "sustain the payments**. Then we try changes together, and you leave with a plan a housing "
                    "counselor has checked. No credit check, and I never approve or deny a loan.")
        names = [*ui.PERSONAS, ui.OWN_NUMBERS]
        pick = st.selectbox("Start with a demo borrower, or your own numbers", names,
                            names.index(ui.DEFAULT_PERSONA),
                            format_func=lambda n: ui.PERSONAS[n]["title"] if n in ui.PERSONAS
                            else "Enter my own numbers")
        if pick == ui.OWN_NUMBERS:
            ui.start_form()
        else:
            persona = ui.PERSONAS[pick]
            st.caption(f"Demo persona (fictional). {persona['shows']}")
            st.markdown(ui.profile_summary(persona["profile"]))
            if st.button("Start with this borrower", type="primary"):
                ui.act(ui.navigator().start, copy.deepcopy(persona["profile"]))
    if config.llm_enabled():
        text = st.chat_input("Or tell me about your situation in your own words…")
        if text:
            st.session_state.pending_said = text
            ui.act(ui.navigator().start, {}, None, text)
    else:
        st.chat_input("Turn on “Use Claude” in the sidebar to describe your situation in your own words",
                      disabled=True)


def scroll_to_latest():
    import streamlit.components.v1 as components
    # the new report may render a moment after this script, so try for a second and a half
    components.html("<script>let n = 0; const go = () => {"
                    "const all = window.parent.document.querySelectorAll('.mrn-latest');"
                    "const el = all[all.length - 1];"
                    "if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'});"
                    "else if (n++ < 15) setTimeout(go, 100); }; setTimeout(go, 150);</script>", height=0)


# ── Page ───────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(page_title="Mortgage Readiness Navigator", layout="wide")
    st.html(ui.STYLE + CHAT_STYLE)
    st.title("Mortgage Readiness Navigator")
    ui.sidebar()
    if st.session_state.get("flash"):
        st.error(st.session_state.pop("flash"))
    view = st.session_state.get("view")
    if view and st.session_state.get("pending_said"):        # the first message, typed before the session existed
        said(view.session_id).insert(0, st.session_state.pop("pending_said"))

    if view:
        ui.stepper(ui.stage(view))
        agent_strip(view)
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(f"##### {YOU} Borrower: the customer")
        if view:
            borrower_thread(view)
            chat_box(view)
        else:
            start_chat()
    with right:
        side_panel(view)

    turn = (view.session_id, (view.pause or {}).get("type"), len((view.case or {}).get("events", []))) if view else None
    if turn and st.session_state.get("chat_turn") not in (None, turn):
        scroll_to_latest()
    st.session_state.chat_turn = turn


main()
