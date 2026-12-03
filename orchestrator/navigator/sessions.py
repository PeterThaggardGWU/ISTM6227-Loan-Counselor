"""Run Navigator sessions from a UI or an API: start, reply, read where a session stands.

The graph pauses (LangGraph interrupts) whenever it needs the borrower or a counselor.
A Session wraps one graph thread: `start` runs it to the first pause, `reply` resumes it,
and `view` reads the current pause and case file back from the checkpointer, so a page
refresh or a second process can pick a session up again.

Used by the Streamlit app (app/streamlit_app.py). A web API (e.g. for Dify) can wrap
the same three calls.

    nav = Navigator(db_path="navigator_sessions.sqlite")   # or Navigator() for in-memory
    v = nav.start(profile_dict)
    while v.pause:
        v = nav.reply(v.session_id, {...})                  # reply formats: see v.pause["how_to_reply"]
"""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from . import config
from .graph import build_graph


@dataclass
class View:
    """Where one session stands."""
    session_id: str
    pause: Optional[dict]          # the interrupt payload the graph is waiting on; None once ended
    case: Optional[dict]           # the case file (None until Intake has a complete profile)

    @property
    def ended(self) -> bool:
        return self.pause is None and self.case is not None

    @property
    def waiting_on(self) -> Optional[str]:
        return self.pause.get("role") if self.pause else None


class Navigator:
    def __init__(self, db_path: str | Path | None = None, specialists: dict | None = None):
        """db_path: SQLite file that keeps sessions across restarts (D11). None = in memory."""
        if db_path:
            from langgraph.checkpoint.sqlite import SqliteSaver   # langgraph-checkpoint-sqlite
            self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
            self.checkpointer = SqliteSaver(self._conn)
        else:
            self._conn = None
            self.checkpointer = InMemorySaver()
        self.graph = build_graph(checkpointer=self.checkpointer, specialists=specialists)

    @staticmethod
    def _cfg(session_id: str) -> dict:
        return {"configurable": {"thread_id": session_id}}

    def start(self, profile: dict, session_id: str | None = None, intake_text: str | None = None) -> View:
        session_id = session_id or uuid.uuid4().hex[:8]
        start: dict[str, Any] = {"session_id": session_id, "profile_input": profile}
        if intake_text:
            start["intake_text"] = intake_text
        self.graph.invoke(start, self._cfg(session_id))
        return self.view(session_id)

    def reply(self, session_id: str, value: dict) -> View:
        self.graph.invoke(Command(resume=value), self._cfg(session_id))
        return self.view(session_id)

    def view(self, session_id: str) -> Optional[View]:
        snap = self.graph.get_state(self._cfg(session_id))
        if not snap.values:
            return None
        pauses = [i.value for t in snap.tasks for i in t.interrupts]
        return View(session_id=session_id, pause=pauses[0] if pauses else None, case=snap.values.get("case"))

    def session_ids(self) -> list[str]:
        """Sessions in the checkpointer, most recent first."""
        seen: list[str] = []
        for cp in self.checkpointer.list(None):
            tid = cp.config["configurable"]["thread_id"]
            if tid not in seen:
                seen.append(tid)
        return seen


# ── Settings a UI can change at runtime (they're read from navigator.config on each call) ──

def apply_settings(*, lender_match_url: str | None = None, risk_url: str | None = None,
                   policy_url: str | None = None, rate_pct: float | None = None, llm: str | None = None) -> None:
    if lender_match_url is not None:
        config.LENDER_MATCH_URL = lender_match_url.strip().rstrip("/")
    if risk_url is not None:
        config.RISK_URL = risk_url.strip().rstrip("/")
    if policy_url is not None:
        config.POLICY_URL = policy_url.strip().rstrip("/")
    if rate_pct is not None:
        config.ASSUMED_RATE_PCT = rate_pct
    if llm is not None:
        config.NAVIGATOR_LLM = llm


def service_up(url: str, timeout: float = 2.0) -> bool:
    """True if url/health answers with status ok."""
    if not url:
        return False
    try:
        r = httpx.get(f"{url.rstrip('/')}/health", timeout=timeout)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False
