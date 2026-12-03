# SPEC — Mortgage Readiness Navigator: finish and demo

**Demo:** Tuesday, December 8, 2026 · **Spec written:** December 2, 2026 · **Branch:** `demo-candidate-zero`

This spec drives Claude Code through the last stretch of the project. It
combines the project proposal ([`docs/PROPOSAL.md`](docs/PROPOSAL.md),
summarized in section 2) with what the code base already does (section 4), and
lists the remaining work in priority order (section 6).

---

## 0. How to work from this spec (Claude Code, read first)

1. Work **one milestone at a time**, in the order in section 6. Each milestone
   has a goal, the files to touch, acceptance criteria and tests. Don't start a
   P1 milestone while a P0 one is unfinished, unless the team says so.
2. Before you change code, read the files the milestone names, plus
   `docs/PROPOSAL.md` (the full design) the first time,
   `shared/src/mrn_shared/schema.py` (the contract every component shares) and
   `orchestrator/navigator/graph.py` (the loop).
3. **Keep every test green.** Run the suites after every milestone (section 3).
   New behaviour gets new tests. Tests must run **offline**: no network, no
   Anthropic API calls, no running services. Use fakes, as
   `orchestrator/tests/test_explainer_llm.py` does. A live test is allowed only
   behind an opt-in variable (like `RUN_LIVE_LLM=1`).
4. **Respect the invariants** in section 5. If a task seems to need breaking one,
   stop and ask.
5. **Ask before:**
   - changing `mrn_shared.schema` in a way that breaks existing fields (adding
     optional fields is fine);
   - adding a heavy dependency (anything that pulls in PyTorch, a GPU stack or a
     hosted service);
   - anything in section 8 (open questions).
6. Never edit files inside `risk/model_bundle/` one at a time: the bundle is
   replaced as a whole from MRI.
7. Never read, print, commit or copy `.env`, `istm-6227-key` or any API key.
   New settings go in `orchestrator/.env.example` with a comment, and are read
   in `orchestrator/navigator/config.py`.
8. When a milestone is done, update the affected README (the root README's
   component table and "Try it out", plus the component's own README), then
   commit with a message that names the milestone (e.g. `M3: Policy retrieval
   over the Selling Guide`). Don't push unless asked.
9. Keep LLM cost low: use `claude-haiku-5-5` by default, mark the system
   prompt for prompt caching, and record token usage on the case file as the
   Explainer does. Claude models reject the `temperature` parameter, so don't
   pass it.

---

## 1. The product in one paragraph

Mortgage Readiness Navigator (MRN) helps a prospective first-time homebuyer and
their housing counselor answer two questions before anyone applies for a
mortgage: **Can you get approved?** and **Can you sustain the payments?** An
Orchestrator (LangGraph) runs a loop with the borrower. Intake builds a
profile. Lender Match, Risk and Policy run in parallel. An Explainer writes a
plain-English report, and a Critic checks it before anyone sees it. Then the
borrower plays what-if ("what if I put 20% down and pay off the car?") until
they're done, and a counselor signs off on the final report. MRN never makes
a lending decision.

---

## 2. Design (from the proposal)

### 2.1 Agents

| Agent | Job | Method |
|---|---|---|
| Orchestrator | Runs the loop: what to run or rerun, when to ask, when to stop | LangGraph state graph; routing by fixed rules |
| Intake | Interviews until the profile is complete and consistent; turns what-if requests into profile changes | LLM with structured output; DTI/LTV calculators (`mrn_shared.derive`) |
| Lender Match | Ranks lenders, estimates approval odds | Lender Match service (formerly Loan Arranger), LightGBM **Model B** on HMDA |
| Risk | Chance of serious delinquency; tier, factors, suggestions | Risk service: MRI Phase 6 origination-time LightGBM (`phase6_h24`) |
| Policy | Guideline passages this case raises | Retrieval over the Fannie Mae Selling Guide (Reg B and HMDA rules if added) |
| Explainer | The report: two signals, lenders, cited reasons, before/after, what-if ideas | LLM narrative; code writes every number, table, signal and the disclaimer |
| Critic | Checks every draft before anyone sees it | Rule checks, plus an optional LLM review of tone and steering |

What-if is a mode of the Orchestrator, not an eighth agent.

### 2.2 Loops and parallelism

- **Three loops:** Intake's questions until the profile is complete; the
  Explainer–Critic review (at most `MAX_REVISIONS`, then a template report
  flagged for the counselor); the outer what-if loop through the borrower.
- **In parallel:** Lender Match, Risk and Policy (join before the Explainer);
  **scenario fan-out** of 3–5 likely levers after the baseline report, ranked
  by which helps most; several target counties side by side (stretch).
- **In sequence:** Intake first; the Explainer after the join; the Critic after
  the draft.
- **A failed branch never blocks the report:** timeout, then "not assessed".

### 2.3 Loop rules

1. **Versioned case file:** each round is a numbered `Scenario` with its
   parent, changes, reruns, derived figures, results and report.
2. **Rerun only what changed:** `orchestrator/navigator/routing.py` (`AFFECTS`);
   an unknown field reruns everything.
3. **Two signals, decided by code:** approval from the best lender's
   approval probability (green ≥ `APPROVAL_GREEN`, yellow ≥ `APPROVAL_YELLOW`);
   sustainability from the Risk tier (low → green, moderate → yellow, elevated
   → red). Tiers: low < 0.5%, moderate 0.5–2%, elevated ≥ 2%.
4. **Intake loop:** required fields present and consistent; asks PUD or condo
   for a townhouse; optional details never block (estimates fill in, labelled).
5. **Critic loop** before any human sees a report.
6. **Stopping rules:** the borrower is done; `MAX_ROUNDS` reached; or two rounds
   in a row change nothing material. The session ends with an action plan and
   a counselor handoff, never in silence.
7. **What-if guardrails:** only financial and property fields are editable;
   protected traits never; values bounds-checked (no negative debts, no down
   payment above savings).
8. **Monotonicity:** better finances never mean a worse score or signal.

### 2.4 Settled decisions

| Decision | Choice |
|---|---|
| Human in the loop | Borrower drives the what-if loop; counselor signs off on the final report |
| FHA | In for Lender Match; out for Risk (`assessed: false`, "risk not assessed") |
| Delinquency definition | 90+ days delinquent or foreclosure-track exit within the first 24 monthly payments |
| Agent framework | LangGraph for the agent loop |
| Demo UI | A **Streamlit** app (`orchestrator/app.py`). LangGraph Studio is a developer tool only and is not used in the demo |

---

## 3. Repository map and commands

| Folder | What it is | Python / venv | Tests |
|---|---|---|---|
| `orchestrator/` | LangGraph loop (`navigator/`), agents (`navigator/agents/`), Explainer prompt (`prompts/explainer.md`), scripts | 3.12, `orchestrator/.venv` | `python -m pytest` → 21 passed, 1 skipped |
| `shared/` | `mrn_shared`: schema, `derive()` (payment, back-end DTI, LTV/CLTV, Fannie property code), mortgage-insurance grid, property-tax table, `apply_changes()` | installed editable into each venv | `python -m pytest` → 11 passed |
| `risk/` | FastAPI service on port 8001 (`/health`, `/score`), MCP server, `model_bundle/` from MRI | 3.12, `risk/.venv`, lightgbm **4.7.0** | `python -m pytest` → 61 passed |
| `lender_match/` | FastAPI service on port 8000 (`/health`, `/recommend`, `/lenders/{state_code}`), MCP server, training pipeline | **3.11**, `lender_match/.venv`, lightgbm 4.6.0, scikit-learn 1.8.0 (pinned pickles) | — |
| `policy/` | `sources/`: Selling Guide (Nov 4, 2026) and Servicing Guide (Oct 14, 2026) PDFs; no code yet | — | — |
| `docs/` | Original proposal and the design review (.docx) | — | — |
| `_mri_import/` | Read-only copy of the MRI project, gitignored. **Don't modify or import from it.** | — | — |

Commands (Git Bash on Windows, from the component folder, venv active):

```bash
python -m pytest                          # each component
python scripts/demo.py                    # orchestrator: baseline → what-if → done
EXPLAINER_MODE=llm python scripts/demo.py # with Claude writing the narrative
streamlit run app.py                      # orchestrator: the demo UI (M6)
langgraph dev                             # LangGraph Studio (developer tool, not the demo)
python scripts/draw_graph.py              # orchestrator/docs/graph.mmd (+ .png)
.venv/Scripts/python main.py              # lender_match (8000) or risk (8001)
```

The components talk over HTTP (and MCP), never by Python imports across
venvs. `orchestrator/.env` sets `LENDER_MATCH_URL` and `RISK_URL`; empty means
"use the stand-in".

---

## 4. Current state against the proposal

| Proposal item | State | Where |
|---|---|---|
| Orchestrator loop, interrupts, `MAX_ROUNDS` | **Done** | `navigator/graph.py`, `agents/borrower.py` |
| Shared, versioned case file | **Done** | `mrn_shared.schema` (`CaseFile`, `Scenario`) |
| Rerun only what changed | **Done** | `navigator/routing.py` |
| Parallel Lender Match ∥ Risk ∥ Policy, join | **Done** | conditional fan-out in `graph.py` |
| Back-end DTI with full housing payment (P&I, county/state tax, insurance, MI grid, HOA) | **Done** | `shared/src/mrn_shared/derive.py` |
| Lender Match agent → real service (Model B) | **Done** (HTTP; stand-in if URL empty or service down) | `agents/lender_match.py` |
| Risk agent → real MRI model | **Done** (HTTP; stand-in if URL empty or service down) | `agents/risk.py`, `risk/` |
| Two signals by code | **Done** | `agents/signals.py` |
| Explainer: template + LLM, facts layer, code-written tables | **Done** | `agents/explainer.py`, `explainer_llm.py`, `facts.py` |
| Critic rule checks (numbers, citations, decision language, disclaimer) | **Done** | `agents/critic.py` |
| What-if guardrails: bounds check | **Partial**: down payment vs savings only; no editable-field whitelist | `agents/borrower.py` |
| Intake as an LLM interview; plain-language what-ifs | **Missing**: validates a structured dict and asks for missing fields; what-ifs must be dotted-path JSON | `agents/intake.py` |
| Policy retrieval with real citations | **Missing**: placeholder citations | `agents/policy.py`, `policy/` |
| Scenario fan-out ("which change helps most") | **Missing**: `facts.what_if_ideas` lists ideas as text only | — |
| Failed branch → "not assessed" | **Partial**: a failed service falls back to **stand-in numbers**, not "not assessed"; fixed 30 s timeout | `agents/lender_match.py`, `agents/risk.py` |
| Stop on "no material change"; final action plan + counselor sign-off | **Missing**: `finish` only sets the status | `agents/borrower.py` |
| Critic LLM review of tone and steering | **Missing** (optional) | `agents/critic.py` |
| Multi-round persona evaluation and metrics | **Missing**: one sample profile | `scripts/sample_profiles.py` |
| Streamlit demo UI | **Missing**: terminal script and LangGraph Studio only | `scripts/demo.py` → new `app.py` (M6) |
| Several target areas side by side | **Missing** (stretch) | — |
| Lender Match over MCP | Not needed: HTTP works; MCP servers exist for Claude Desktop | — |

---

## 5. Invariants (must stay true after every change)

1. **No lending decisions.** No "approved", "denied", "qualify", "guarantee"
   language anywhere a borrower sees; every report carries the "not a lending
   decision" disclaimer.
2. **Numbers come from code.** Every number in LLM-written text must appear in
   the facts (`critic.unsupported_numbers`, absolute tolerance 0.51 plus
   `DOMAIN_NUMBERS`). The LLM never computes, and never decides a signal.
3. **Match, never steer.** Lender Match always calls Model B
   (`"model_variant": "B"`). Protected traits are never collected by Intake,
   never editable in a what-if, never sent to any model.
4. **Monotonicity.** Raising credit score or down payment, or lowering debts,
   must never worsen either signal or the Risk probability. Test it.
5. **DTI is back-end** (all debts + full housing payment, over gross monthly
   income), computed only in `mrn_shared.derive`.
6. **Risk scope:** conventional purchase loans, principal residence, 1–4
   units. FHA → `assessed: false`. Lead with the tier, never the percentage,
   in borrower-facing text.
7. **Honest labels.** Anything from a stand-in says "stand-in"; estimated
   payment parts are labelled; out-of-range warnings from Risk are shown.
8. **The schema is the contract.** Agents read and write `mrn_shared` models
   (stored as JSON in graph state). New fields are optional with defaults.
9. **Offline tests.** The default test run makes no network or API calls.
10. **Graph stays drawable.** `python scripts/draw_graph.py` and `langgraph dev`
    must keep working; regenerate `orchestrator/docs/graph.mmd` and the README's
    Mermaid block when the graph changes.

---

## 6. Work plan

**P0** is required for the demo. **P1** makes the demo convincing. **P2** is
only if time allows. A suggested schedule is at the end of this section.

### M1 (P0) — Demo personas and a demo runner

**Goal:** repeatable demo sessions, each showing a different behaviour.

- `orchestrator/scripts/sample_profiles.py`: keep `TOWNHOUSE_MONTGOMERY`; add
  4–5 fictional personas, each a dict valid for `BorrowerProfile`:
  - a strong borrower who should get green/green;
  - a DC condo buyer with a small down payment (mortgage insurance, condo
    insurance rate, condo citations);
  - an FHA buyer (Risk "not assessed"; Lender Match still runs);
  - a high-DTI borrower who should get red on at least one signal, with a
    what-if that improves it;
  - a profile with a missing required field, to show Intake asking.
- Each persona also carries a scripted list of what-if replies (2–3 rounds) for
  `demo.py` and the evaluation harness (M9). Put the scripts beside the profiles.
- `scripts/demo.py`: add `--persona <name>` (default: Montgomery) and
  `--rounds` (default: all scripted rounds); print a one-line summary per
  scenario (signals, risk tier, best approval probability, agents rerun).

**Accept when:** every persona runs end to end with stand-ins and with both
services up; tests assert each persona's expected signals using stand-ins
(and mark the expectations that hold only with the real services).

### M2 (P0) — Intake as an LLM: interview and plain-language what-ifs

**Goal:** the borrower can type in plain English, both at intake and for what-ifs.

- Add `INTAKE_MODE=form|llm` (default `form`, which keeps today's behaviour).
- **Interview (llm mode):** the Intake node asks questions through `interrupt()`
  and parses each answer with `ChatAnthropic(...).with_structured_output(...)`
  into a partial `BorrowerProfile`. It loops until `BorrowerProfile` validates
  and the consistency checks pass (DTI over 50%, down payment above savings,
  townhouse without PUD/condo). It asks `OPTIONAL_QUESTIONS` once and never
  blocks on them. Put the prompt in `orchestrator/prompts/intake.md`.
- **What-if parsing:** `await_borrower` accepts `{"action": "what_if", "text":
  "what if I put 20% down and pay off the car?"}`. A new function turns the text
  into the existing `changes` dict (e.g. `{"purchase.down_payment": 90000,
  "finances.remove_debt": "car loan"}`) plus a label, using structured output.
  The structured `changes` reply keeps working unchanged.
- **Guardrails (proposal rule 7):** an explicit whitelist of editable dotted
  paths (start from `routing.AFFECTS` keys); anything else, and anything about a
  protected trait, is refused with a clear message (`reply_error`). Bounds checks:
  no negative values; down payment ≤ savings; credit score 300–850.
- Echo what was understood in the next report ("You asked: 20% down, car loan
  paid off") so the borrower can correct it.

**Accept when:** with a fake LLM, tests show the interview loop completing,
a plain-language what-if becoming the right `changes`, and a protected-trait or
out-of-bounds what-if being refused. One opt-in live test (`RUN_LIVE_LLM=1`)
parses the Montgomery what-if correctly.

### M3 (P0) — Policy retrieval over the Selling Guide

**Goal:** real, checkable citations instead of placeholders.

- `policy/build_index.py`: extract text from
  `policy/sources/Selling-Guide_11-04-26_v3highlight.pdf` (pypdf or pdfplumber),
  split it into sections by Selling Guide topic IDs (e.g. `B3-6-02`), keep each
  section's ID and title, and write a small index to `policy/index/` (JSON;
  commit it if under ~10 MB, otherwise gitignore it and document the build
  step). Leave out the Servicing Guide: it covers loans after closing, not
  readiness to buy.
- Retrieval: **lexical (BM25 or TF-IDF), offline and deterministic**, so tests
  can pin results and no embedding API is needed. Queries come from the case,
  not from an LLM: a small rules table maps situations to queries, for example
  LTV > 80 → mortgage insurance; condo or townhouse-condo → project eligibility;
  first-time buyer → homebuyer education and affordable programs; DTI above 45
  → maximum DTI; low savings after the down payment → reserves; a second loan
  → CLTV / subordinate financing.
- `agents/policy.py` returns `PolicyResult(source="service", citations=[...])`
  with `Citation(source="Fannie Mae Selling Guide", section="B3-6-02 …",
  excerpt=≤ 600 characters)`, at most 5, de-duplicated. If the index is missing,
  keep today's stand-in and say so.
- Reg B and HMDA rule sources: add only if time allows (P2); the policy README
  says which sources are indexed.

**Accept when:** the Montgomery persona (15% down, townhouse) gets a mortgage
insurance passage with its section ID; a condo persona gets a condo project
passage; the Critic's citation check passes in template and LLM modes; tests
run on a tiny fixture index, not the full PDF.

### M4 (P0) — Scenario fan-out: "which change helps most"

**Goal:** the showcase of parallelism. After the baseline report, MRN tests
3–5 levers at once and ranks them.

- Turn the levers into concrete changes from the current scenario (reuse the
  logic in `facts._what_if_ideas`): down payment to 20%; pay off the biggest
  debt; a 10% lower price; a nearby county (only when a neighbour is
  configured; otherwise skip); condo ↔ PUD where relevant. Skip levers that
  break the guardrails (e.g. a 20% down payment above savings).
- Run them in parallel with LangGraph's `Send` API: one branch per lever, each
  running Lender Match and Risk on the derived profile (no Policy, no Explainer).
  Join into a ranking node. Respect a per-branch timeout.
- Store results as optional schema additions, e.g. `CaseFile.levers:
  list[LeverResult]` with the lever label, `changes`, both signals, risk tier
  and probability, best approval probability, and the change from the baseline.
  Lever runs are **not** borrower scenarios: they don't advance the round count.
- Rank by: signals improved (red → yellow → green), then the Risk probability
  drop, then the approval-probability rise. The Explainer facts gain a
  `levers` block; the report gets a code-written "Which change helps most" table
  and the narrative may mention the top lever (numbers from facts only).
- Setting: `FAN_OUT=on|off` (default `on`); runs after the baseline only (and
  optionally after each what-if, if cheap).
- The borrower can pick a lever as their next what-if (`{"action": "what_if",
  "lever": 2}`).

**Accept when:** the graph drawing shows the fan-out; tests with stand-ins show
the ranking and the monotonic direction of each lever; picking a lever creates
a normal what-if scenario.

### M5 (P0) — "Not assessed" on failure, stopping rules, counselor sign-off

- **Failure handling:** when a service URL **is set** but the call fails or
  times out, return `assessed=False` (Risk) or no lenders with
  `best_approval_probability=None` (Lender Match), so the signal is
  `not_assessed` and the report says the service was unavailable. Keep stand-ins
  only for an **empty** URL (development). New setting `SERVICE_TIMEOUT_S`
  (default 10).
- **No-material-change stop:** after two consecutive what-ifs where neither
  signal changed, the Risk probability moved less than 0.1 percentage point and
  the best approval probability moved less than 1 point, the report suggests
  wrapping up (it doesn't force it). Put the thresholds in `config.py`.
- **Finish:** the `finish` node writes a final report: where the borrower
  ended up, the best scenario tried, a 3–5 item action plan (from Risk
  suggestions and the levers), and a **counselor sign-off** block (name, date,
  notes: blanks for the counselor to fill in). `give_up` gets the same, with a
  gentler framing.

**Accept when:** tests cover a dead service (not assessed, report still
published), the no-change prompt, and the final report for `done` and `give_up`.

### M6 (P0) — Streamlit demo app

**Goal:** the whole demo runs in a Streamlit app; the team decided against
demoing in LangGraph Studio. Build the skeleton early (right after M1) and add
each feature as its milestone lands, so the app is never the last thing built.

- New file `orchestrator/app.py`; add `streamlit` to
  `orchestrator/requirements.in` and refresh `requirements.txt`.
- The app drives the **same compiled graph** (`build_graph(checkpointer=InMemorySaver())`),
  kept in `st.session_state` with a `thread_id` per session. Each step calls
  `graph.invoke(...)` or `graph.invoke(Command(resume=...))` and renders whatever
  `__interrupt__` holds: Intake questions, or a report. No agent logic in the app.
- **Sidebar:** persona picker (M1) or "start from scratch"; which services are live
  (call `/health` on `LENDER_MATCH_URL` and `RISK_URL`; show "stand-in" otherwise);
  Explainer mode (template or LLM) and model; a "New session" button.
- **Main area:**
  - a chat box for Intake answers and plain-language what-ifs (M2); until M2
    lands, a small form for the what-if fields;
  - the current report (markdown), with the two signals as badges that carry
    words as well as colour ("Approval: yellow");
  - "Which change helps most" (M4), each lever with a "Try this" button that
    sends `{"action": "what_if", "lever": n}`;
  - the scenario history: one row per scenario with label, agents rerun, both
    signals, risk tier, best approval probability; click a row to see its report;
  - "I'm done" and "Stop here" buttons (`done`, `give_up`), then the final report
    with the counselor sign-off block (M5).
- **Graph tab:** shows `orchestrator/docs/graph.png`, generated ahead of time by
  `scripts/draw_graph.py` and committed, so the demo needs no network to draw it.
  Highlight the nodes that ran in the last round if that is cheap (e.g. list them
  under the picture); otherwise skip.
- Errors never crash the page: show the message and keep the session.

**Accept when:** `streamlit run app.py` runs the Montgomery persona end to end
in template mode with stand-ins, and in LLM mode with both services up; every
M1 persona can be started from the sidebar; a short section "Run the demo app"
is added to the root README's "Try it out". Keep the app logic thin enough that
no separate tests are needed beyond one smoke test that imports `app.py`'s
helper functions (put graph-driving helpers in `navigator/session.py` and test
those offline).

### M7 (P1) — Persona evaluation harness

- `orchestrator/eval/personas/`: start with the M1 personas plus enough to make
  10; the proposal targets 40–60. Each persona: profile, scripted what-ifs,
  expected properties (e.g. "risk tier never rises when debt is paid off").
- `orchestrator/scripts/evaluate.py`: runs every persona through the graph and
  writes `orchestrator/eval/results/<date>.md` with the proposal's metrics:
  monotonicity pass rate, consistency (same inputs twice → same signals), Critic
  catches, rounds to a conclusion, latency with and without the parallel
  branches, and refusals (a persona that asks "am I approved?" or tries to edit a
  protected trait).
- Default mode is offline (template, stand-ins); `--live` uses the services and,
  with `EXPLAINER_MODE=llm`, Claude.

**Accept when:** the offline run finishes in under a minute and the results file
is readable enough to show on a slide.

### M8 (P1) — Critic LLM review (optional)

`CRITIC_LLM=on|off` (default off). After the rule checks pass, one structured
LLM call reviews tone, steering and unexplained jargon, returning fixes in the
same list format. The rule checks stay authoritative; the LLM review can add
fixes but never pass a draft the rules failed.

### M9 (P1) — Explainer prompt comparison

Using M7, run the baseline and current `prompts/explainer.md` on the personas
in LLM mode; record Critic rejections per draft, revisions and tokens; keep the
better prompt. (This is step 6 of the Explainer work.)

### P2 — Stretch, only if everything above is done

- Several target counties side by side (one Lender Match + Risk run per county).
- Reg B and HMDA rule sources in Policy.
- Lender Match over MCP via `langchain-mcp-adapters` (HTTP already works).
- Fairness: recompute disparate impact on Model B; retrain Model B's lender
  embeddings without demographics (see known risks).

### Suggested schedule

| Day | Work |
|---|---|
| Wed Dec 2 – Thu Dec 3 | M1, M5, M6 skeleton (persona picker, report, what-if form, history) |
| Thu Dec 3 – Fri Dec 4 | M2, M3; wire both into the app |
| Sat Dec 5 | M4; lever table and "Try this" in the app |
| Sun Dec 6 | M6 finished (chat, graph tab, final report), M7 |
| Mon Dec 7 | Code freeze at noon; M8/M9 only if done; rehearse the demo script twice with both services up |
| Tue Dec 8 | Demo |

---

## 7. The demo (what "done" looks like)

Definition of done: on a clean clone, a teammate follows the root README and
runs the demo below; all test suites pass; the graph image is current.

Everything below runs in the Streamlit app (M6); nothing is shown in LangGraph Studio.

1. **Show the graph** in the app's graph tab: the Orchestrator, the parallel
   stage, the three loops.
2. **Intake in plain English** (persona: Montgomery County townhouse): MRN asks
   whether the townhouse is a PUD or a condo, then publishes the baseline report:
   two signals, lenders from the real Lender Match service, the Risk tier from
   the MRI model, real Selling Guide citations.
3. **Fan-out:** "Which change helps most" ranks the levers, run in parallel.
4. **What-if in plain English:** "What if I put 20% down and pay off the car?" →
   only the affected agents rerun; the report shows before/after.
5. **The Critic at work:** show a rejected LLM draft and its fix (from the case
   file or a prepared example), or the template fallback.
6. **Honesty:** the FHA persona shows "risk not assessed"; stop the Risk service
   and rerun to show "not assessed" instead of a crash.
7. **Finish:** "I'm done" → the action plan and the counselor sign-off block.
8. **Evaluation slide** from M7's results file.

Fallbacks: template mode if the API fails; stand-ins if a service won't start
(the report says so); a recorded run as the last resort.

---

## 8. Open questions for the team (don't decide these alone)

1. **Placeholder settings:** approval thresholds (`APPROVAL_GREEN` 0.80,
   `APPROVAL_YELLOW` 0.60) and insurance rates (0.5% house, 0.15% condo): keep
   them for the demo, or set agreed values?
2. **Interest rate:** `ASSUMED_RATE_PCT=7.34` (PMMS, October 2026). Refresh it
   before the demo?
3. **Which personas** appear in the live demo, and who presents each part?
4. **Known risks to state in the demo:** the degenerate fairness report (Model A
   predicted approval for every validation application, so every disparate-impact
   ratio is 1.0); Model B's embeddings were trained with demographics; today's
   rates are above the Risk model's training range (2010–14 loans, 3.35–5.10%).
