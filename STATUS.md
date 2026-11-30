# Project status

What is built, what is left, and who owns it. Update this file in the same
commit as the work it describes. Item IDs (B1, D9, E-W1, …) refer to the
redesign document `design.md` (sections 9, 12 and 13).

_Last updated: 2026-11-17 · branch `feat/orchestrator-agents` (commit `9294fd9`), based on `initial-repo-reorg`_

## Ownership

| Area | Owner | Where |
|---|---|---|
| Lender Match service, Risk model, Policy index (the gray boxes in the architecture diagram) | Peter | `lender_match/`, `risk/`, `policy/`, `orchestrator/navigator/agents/` |
| Orchestrator, Intake, Explainer, Critic, borrower and counselor loop, action plan, shared schema | Alekya | `orchestrator/navigator/` (all but `agents/`), `shared/` |
| UI, evaluation, fairness | Not assigned | — |

## Built (on `feat/orchestrator-agents`, not merged yet)

**Shared schema v0.2** (`shared/src/mrn_shared/schema.py`)
- `SCHEMA_VERSION`, townhouse split into `townhouse_pud` / `townhouse_condo`
- Validators: income > 0, down payment ≤ price and ≤ savings, county matches state (B4, B5)
- `Source="unavailable"`, `Report.status` / `facts` / `critic_rounds`, `CaseFile.events` audit log, `ended_reason`, counselor notes, action plan

**Orchestrator** (`orchestrator/navigator/`), one package per box in the architecture

| Package | What it does | Closes |
|---|---|---|
| `core/` | Case file helpers, "rerun only what changed" routing, timeout guard around Peter's agents, stopping rules, escalation rules | B7 (partly), E-O2, E-O3 |
| `intake/` | Validates the profile, asks at most 3 questions per turn (PUD or condo, out-of-area county, high DTI), turn cap hands off to the counselor; LLM reads free text | E-I1/3/5/7/9/15 |
| `explainer/` | Signals from rules (top-3 lender mean, credit < 620 caps at yellow, DTI > 50% raises to yellow), facts sheet, template report, LLM wording | B8, D8, E-M7, E-M8, E-O6 |
| `critic/` | Rule checks (decision language, protected traits, steering, disclaimer, every number in the facts sheet, citations, signal lines) plus LLM review; up to 2 revisions | §7.6 rules 1–7 |
| `human/` | Publishes the report, borrower what-ifs (allow-list, no-op check, branch from an earlier scenario, free text), counselor review and sign-off | B2, B9, B10, B11, D15, E-W1/2/5/6/9/10/12, E-O1 |
| `stop/` | Action plan from the strongest scenario, end reason | — |
| `llm/` | One Anthropic SDK wrapper; any failure falls back to the rule-based path | E-O4, E-O5 |

**Tests:** 56 pass with `NAVIGATOR_LLM=off` and stand-in specialists (no network, no API key).
**Docs:** `orchestrator/README.md` (run and reply formats), `orchestrator/docs/modular-design.html` (module design), `orchestrator/docs/graph.png`.

## Not verified yet

- [ ] **Live LLM path.** Request shapes were checked offline, but no real call has run. Needs `ANTHROPIC_API_KEY` and `NAVIGATOR_LLM=on`.
- [ ] Full session against the real Lender Match service (`LENDER_MATCH_URL`)
- [ ] Alekya's manual test of the branch, then the PR into `initial-repo-reorg` (or into `main` once that merges)

## Left to do

### Orchestrator side (Alekya, or unassigned)
- [ ] `suggest_levers`: scenario fan-out with `Send`, feasibility filter, ranking (§7.9). Waits on real Lender Match and Risk numbers.
- [ ] Back-end DTI with tax, insurance, MI and HOA, plus a county tax-rate table (D9, B6). Agree the inputs with Peter first.
- [ ] Rate snapshot in config with a startup check (D10). For now `ASSUMED_RATE_PCT` must be set by hand.
- [ ] Streamlit app with borrower and counselor views and a SQLite checkpointer (D11)
- [ ] Persona sets (24, then 48) plus `run_eval.py`; baseline vs. no-Critic vs. full comparison
- [ ] Seeded Critic set (25 bad and 25 good drafts) and an LLM golden set (5 personas)
- [ ] GitHub Actions running `pytest` for `shared/` and `orchestrator/`
- [ ] The action plan can call a scenario that leaves $0 cash the "strongest"; add a cash-reserve check

### Peter (specialists)
- [ ] **B1 (High):** income sent in dollars, but the model was trained in thousands
- [ ] Lender Match calibration on held-out DC-metro HMDA 2024; real thresholds replace the placeholder 80% / 60%
- [ ] Lender Match returns `source="unavailable"` on failure, not stand-in numbers (B7)
- [ ] Keep filling `historical_applications`: the Explainer drops lenders with fewer than 200
- [ ] The Policy stand-in should treat `townhouse_condo` as a condo (today it matches only `"townhouse"`)
- [ ] Real Policy index: Selling Guide B2/B3/B4-2/B7, Reg B, Reg C; Chroma plus BM25; 30-pair gold set
- [ ] Risk model and its service in `risk/`. Go/no-go on Dec 4, otherwise fallback D3.
- [ ] B12, B13, B14 cleanups

### Team
- [ ] Confirm due dates (design.md §15) and fill in owners for the week-by-week plan
- [ ] Fairness analysis, model cards, version freeze, demo rehearsal and backup video

## Known caveats when testing

- `ASSUMED_RATE_PCT` must be set (e.g. 6.5), otherwise DTI is empty and the DTI checks are skipped.
- Risk and Policy are stand-ins. Lender Match is too unless the service is running.
- Only DC-metro counties are accepted; `SERVICE_AREA=any` turns that off.
- A plain `townhouse` profile now gets a PUD-or-condo question before the first report.
- `MAX_REVISIONS` default is now 2.
- `scripts/draw_graph.py` sends the graph structure (no borrower data) to mermaid.ink to render the PNG.
