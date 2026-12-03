# Showing the agent graph in LangGraph Studio

LangGraph Studio draws **our actual graph** and runs it live: you see each agent run, the
state after every step, the pauses where a person answers, and you can replay from any
point. In the course you built workflows in Dify; Studio plays that part here, with the
real multi-agent graph instead of a re-drawn copy.

Use it for the "how it works" part of the demo; the borrower and counselor experience is
the chat app (`app/chat_app.py`). Both run the same graph.

## Start it (about 2 minutes)

1. Start the models, each in its own terminal (from the repo folder):
   ```bash
   cd lender_match && .venv/bin/python -c "import lightgbm, runpy; runpy.run_path('main.py', run_name='__main__')"
   cd risk && .venv/bin/python -m uvicorn main:app --port 8001
   cd policy && .venv/bin/python main.py
   ```
2. Start Studio's server from `orchestrator/` with the venv active:
   ```bash
   POLICY_URL=http://localhost:8002 langgraph dev
   ```
   (Or add `POLICY_URL=http://localhost:8002` to `.env` and run `langgraph dev`.) It prints
   the Studio link and opens it in the browser:
   <https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024>
3. Sign in with a free LangSmith account (first time only). Studio's page is hosted, but it
   talks to the server on your Mac; with `LANGSMITH_TRACING=false` in `.env`, run data stays
   on your Mac.
4. Pick the **navigator** graph. Claude follows `NAVIGATOR_LLM` in `.env` (`off` costs nothing).

## Run the Montgomery session

Paste each value as JSON. Studio pauses at every person's step and asks for the resume value.

| Step | Studio shows | Paste |
|---|---|---|
| **Input** (start a new thread) | the input form | `session_id`: `"demo"`; `profile_input`: the Montgomery profile below |
| Pause 1: **intake** | "Is the townhouse … PUD or condo?" | `{"purchase": {"property_type": "townhouse_pud"}}` |
| Lender Match, Risk and Policy run **side by side**, then the suggested changes are scored in parallel, the Explainer writes and the Critic checks | | |
| Pause 2: **counselor_review** | payment risk is red, so a counselor checks first | `{"action": "approve"}` |
| Pause 3: **await_borrower** | the report | `{"action": "what_if", "label": "20% down, car paid off", "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}}` |
| Only the affected agents rerun; new report | | |
| Pause 4: **await_borrower** | the new report | `{"action": "done"}` |
| Pause 5: **counselor_signoff** | the action plan | `{"action": "approve", "note": "Reviewed with the borrower."}` |
| Done | the case file in the state panel | |

Montgomery profile (`profile_input`):
```json
{"borrower": {"num_borrowers": 1, "credit_score": 715, "first_time_buyer": true, "current_state": "DC"},
 "finances": {"annual_income": 120000, "savings": 90000,
              "monthly_debts": [{"name": "car loan", "monthly_payment": 776, "balance": 18000},
                                {"name": "student loan", "monthly_payment": 250}]},
 "purchase": {"target_state": "MD", "target_county_fips": "24031", "target_county_name": "Montgomery County",
              "property_type": "townhouse", "hoa_monthly": 100, "purchase_price": 450000, "down_payment": 67500}}
```

Expected (live models, 2026-12-03): baseline green / red (risk elevated), citing B7-1-01,
B4-2.3-01, B2-2-06 and B-8.1-04; after the what-if green / yellow (risk moderate), the
mortgage-insurance rules drop out and the reserves rule B3-4.1-01 appears.

## What to point out

- **The graph is the system.** Intake → the three specialists in parallel → scenario
  fan-out (`score_lever` runs once per change, in parallel) → Explainer ⇄ Critic loop →
  counselor review when flagged → borrower → what-if loop → action plan → sign-off.
- **The pauses are the people.** Each one is a LangGraph interrupt; the session waits,
  saved, until the borrower or counselor answers, minutes or days later.
- **State after every step.** Click a node to see what it changed: the case file grows
  with each scenario, result and event.
- **What-ifs rerun only what changed** (`rerun` on the new scenario).
- **Replay.** Pick an earlier step in the thread's history and fork it with a different
  answer (for example "condo" instead of "PUD") to show how the path changes.

## If something goes wrong

- *"Failed to load graph"*: run `langgraph dev` from `orchestrator/` with its venv active.
- Lender Match, Risk or Policy shows `stub` in the state: that service isn't running, or its
  URL isn't set (Policy needs `POLICY_URL`).
- To reset, start a new thread.
