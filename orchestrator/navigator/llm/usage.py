"""Claude token usage on the case file.

    metered("explainer", explainer)  -> the same node, plus an `llm_call` event per Claude call

Each event records the node, what it asked for, the model, and input, output, cache-read
and cache-write tokens. Intake can call Claude before the case file exists; those calls
wait in `llm_pending` and are written by the next node that returns the case file.
`totals(case)` adds them up for the UI and the evaluation.
"""
from __future__ import annotations

from mrn_shared import CaseFile

from ..core.case import dump
from .client import track

FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def metered(name: str, fn):
    def node(state):
        with track() as calls:
            out = fn(state)
        new = [{"node": name, **c} for c in calls]
        waiting = [*(state.get("llm_pending") or []), *new]
        if not waiting:
            return out
        if out and out.get("case"):
            case = CaseFile.model_validate(out["case"])
            for c in waiting:
                case.log("llm_call", **c)
            return {**out, "case": dump(case), "llm_pending": []}
        if new:
            return {**(out or {}), "llm_pending": waiting}
        return out
    node.__name__ = getattr(fn, "__name__", name)
    return node


def totals(case: dict | CaseFile) -> dict:
    data = dump(case) if isinstance(case, CaseFile) else case
    calls = [e["detail"] for e in data.get("events", []) if e["kind"] == "llm_call"]
    out = {"calls": len(calls), **{f: sum(c.get(f, 0) for c in calls) for f in FIELDS}}
    read, fresh = out["cache_read_tokens"], out["input_tokens"] + out["cache_write_tokens"]
    out["cache_hit_rate"] = round(read / (read + fresh), 3) if read + fresh else None
    return out
