"""Run one Navigator session in the terminal and print every pause.

    python scripts/demo.py                       # stand-ins; LLM on only if ANTHROPIC_API_KEY is set
    NAVIGATOR_LLM=off python scripts/demo.py     # fully offline
    LENDER_MATCH_URL=http://localhost:8000 python scripts/demo.py   # real Lender Match

Script: Intake asks PUD or condo -> baseline report -> what-if "20% down,
car paid off" -> done -> action plan -> counselor signs off. If a report is
escalated (e.g. RED risk from the real Risk model), the counselor approves it first.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from navigator.graph import build_graph
from sample_profiles import TOWNHOUSE_MONTGOMERY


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


INTAKE_REPLY = {"purchase": {"property_type": "townhouse_pud"}}
BORROWER_REPLIES = [
    {"action": "what_if", "label": "20% down, car loan paid off",
     "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}},
    {"action": "done"},
]
COUNSELOR_REPLY = {"action": "approve", "note": "Reviewed with the borrower."}
MAX_STEPS = 20


def reply_to(pause, borrower_replies):
    """Answer whichever step the session paused at. A report can be escalated to a
    counselor review (e.g. a RED signal from the real Risk model) before the
    borrower sees it, so the replies can't be a fixed sequence."""
    kind = pause["type"]
    if kind == "intake_questions":
        return INTAKE_REPLY
    if kind == "report":
        return borrower_replies.pop(0) if borrower_replies else {"action": "done"}
    if kind in ("counselor_review", "counselor_signoff"):
        return COUNSELOR_REPLY
    raise RuntimeError(f"demo.py doesn't know how to answer a {kind!r} pause")


def main():
    graph = build_graph(checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "demo"}}
    borrower_replies = list(BORROWER_REPLIES)
    out = graph.invoke({"session_id": "demo", "profile_input": TOWNHOUSE_MONTGOMERY}, cfg)
    show(out)
    for _ in range(MAX_STEPS):
        pauses = out.get("__interrupt__")
        if not pauses:
            return
        out = graph.invoke(Command(resume=reply_to(pauses[0].value, borrower_replies)), cfg)
        show(out)
    raise RuntimeError(f"Session didn't end within {MAX_STEPS} replies")


if __name__ == "__main__":
    main()
