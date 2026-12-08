"""Run one Navigator session in the terminal and print every pause.

    python scripts/demo.py                       # stand-ins; LLM on only if ANTHROPIC_API_KEY is set
    python scripts/demo.py --persona fha         # another persona (sample_profiles.PERSONAS)
    python scripts/demo.py --list                # the personas and what each shows
    python scripts/demo.py --rounds 0            # baseline only, no scripted what-ifs
    NAVIGATOR_LLM=off python scripts/demo.py     # fully offline
    LENDER_MATCH_URL=http://localhost:8000 python scripts/demo.py   # real Lender Match

Script (default persona, Montgomery): Intake asks PUD or condo -> baseline report ->
what-if "20% down, car paid off" -> done -> action plan -> counselor signs off. If a
report is escalated (e.g. RED risk from the real Risk model), the counselor approves it
first. Each persona carries its own Intake answers and what-ifs.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from navigator.graph import build_graph
from navigator.llm.usage import totals
from sample_profiles import DEFAULT_PERSONA, PERSONAS


def show(out):
    for intr in out.get("__interrupt__", []):
        v = intr.value
        print("=" * 78, f"\n[{v['type']} -> {v.get('role')}]")
        if v.get("error"):
            print("!!", v["error"])
        if v["type"] == "intake_questions":
            for q in v["questions"]:
                print(" ?", q["question"])
        elif v["type"] == "counselor_signoff":
            print("Ended:", v["ended_reason"])
            for i, step in enumerate(v["action_plan"], 1):
                print(f" {i}. {step}")
        else:
            print(v.get("report_markdown", v))
    if not out.get("__interrupt__"):
        case = out["case"]
        print("=" * 78, f"\nSession {case['status']} ({case['ended_reason']}), "
              f"{len(case['scenarios'])} scenario(s).")
        print("Events:", " → ".join(e["kind"] for e in case["events"]))
        print("Scenarios:")
        for s in case["scenarios"]:
            print(" ", scenario_line(s))
        use = totals(case)
        if use["calls"]:
            print(f"Claude: {use['calls']} calls, input {use['input_tokens']:,} new + "
                  f"{use['cache_read_tokens']:,} cached + {use['cache_write_tokens']:,} cache-write, "
                  f"output {use['output_tokens']:,}")


def scenario_line(s: dict) -> str:
    """One line per scenario: signals, risk tier, best approval odds, agents rerun."""
    r, lm, rk = s.get("report") or {}, s.get("lender_match") or {}, s.get("risk") or {}
    odds = lm.get("best_approval_probability")
    return (f"{s['id']}. {s['label']}: approval {r.get('approval_signal', '—')}, "
            f"payments {r.get('sustainability_signal', '—')}, risk tier {rk.get('tier') or '—'}, "
            f"best odds {f'{odds:.0%}' if odds is not None else '—'}, reran {', '.join(s.get('rerun') or []) or '—'}")


COUNSELOR_REPLY = {"action": "approve", "note": "Reviewed with the borrower."}
MAX_STEPS = 20


def reply_to(pause, persona, borrower_replies):
    """Answer whichever step the session paused at. A report can be escalated to a
    counselor review (e.g. a RED signal from the real Risk model) before the
    borrower sees it, so the replies can't be a fixed sequence."""
    kind = pause["type"]
    if kind == "intake_questions":
        asked = {q["field"] for q in pause["questions"]}
        confirms = {f.split(".", 1)[1]: True for f in asked if f.startswith("confirm.")}
        return {**persona["intake"], **({"confirm": confirms} if confirms else {})}
    if kind == "report":
        return borrower_replies.pop(0) if borrower_replies else {"action": "done"}
    if kind in ("counselor_review", "counselor_signoff"):
        return COUNSELOR_REPLY
    raise RuntimeError(f"demo.py doesn't know how to answer a {kind!r} pause")


def run(name: str = DEFAULT_PERSONA, rounds: int | None = None, printer=show) -> dict:
    """Run one persona end to end and return the final case file."""
    persona = PERSONAS[name]
    graph = build_graph(checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": name}}
    borrower_replies = list(persona["what_ifs"][:rounds] if rounds is not None else persona["what_ifs"])
    out = graph.invoke({"session_id": name, "profile_input": persona["profile"]}, cfg)
    printer(out)
    for _ in range(MAX_STEPS):
        pauses = out.get("__interrupt__")
        if not pauses:
            return out["case"]
        out = graph.invoke(Command(resume=reply_to(pauses[0].value, persona, borrower_replies)), cfg)
        printer(out)
    raise RuntimeError(f"Session didn't end within {MAX_STEPS} replies")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--persona", default=DEFAULT_PERSONA, choices=list(PERSONAS))
    ap.add_argument("--rounds", type=int, default=None, help="scripted what-ifs to run (default: all)")
    ap.add_argument("--list", action="store_true", help="list the personas and exit")
    args = ap.parse_args()
    if args.list:
        for name, p in PERSONAS.items():
            print(f"{name:13} {p['title']}: {p['shows']}")
        return
    run(args.persona, args.rounds)


if __name__ == "__main__":
    main()
