# Project status

What is built, what is left, and who owns it. Update this file in the same
commit as the work it describes. Item IDs (B1, D9, E-W1, …) refer to the
redesign document `design.md` (sections 9, 12 and 13).

_Last updated: 2026-12-03 · branch `feat/policy-rag` (on top of `feat/streamlit-ui`, which builds on `integrate/demo-candidate-zero`: Alekya's `feat/orchestrator-agents` with Peter's `demo-candidate-zero` merged in)_

## Ownership

| Area | Owner | Where |
|---|---|---|
| Lender Match service, Risk model, Policy index (the gray boxes in the architecture diagram) | Peter | `lender_match/`, `risk/`, `policy/`, `orchestrator/navigator/agents/` |
| Orchestrator, Intake, Explainer, Critic, borrower and counselor loop, action plan, shared schema | Alekya | `orchestrator/navigator/` (all but `agents/`), `shared/` |
| UI, evaluation, fairness | Not assigned | — |

## Built (on `integrate/demo-candidate-zero`, not merged into `main` yet)

**Merged from Peter's `demo-candidate-zero` (2026-11-30)**
- **Risk service** (`risk/`): MRI LightGBM model with calibration, tiers, reason codes and suggestions, as an HTTP service (port 8001) and MCP server. `agents/risk.py` calls it when `RISK_URL` is set.
- **Full housing payment and back-end DTI** (`shared/derive.py`, `property_tax.py`, `mortgage_insurance.py`): principal and interest, county/state property tax (ACS table), insurance (house vs. condo), mortgage insurance from LTV and credit score, HOA; front-end and back-end DTI, CLTV. Closes **D9 / B6**.
- Report content ported into the Explainer: payment breakdown with sources, plain-language risk factors, model suggestions and warnings, what-if ideas; prompt moved to `prompts/explainer.md`.
- Critic: whole-number rounding only (no relative tolerance), and "(guideline N)" must exist.
- After `MAX_REVISIONS` rejected LLM drafts the template is used, with `report.fallback_reason`.
- Peter's separate Explainer/Critic/Intake in `agents/` were folded into the modular packages and removed; one townhouse model kept (`townhouse_pud` / `townhouse_condo`; Peter's `townhouse_ownership` field dropped).

**Fixed in the merge**
- **B1:** Lender Match now converts income from dollars to HMDA thousands before scoring (`lender_match/schemas.py: income_for_model`, used in `main.py`; tests in `lender_match/tests/`). Before, a $120,000 income reached the model as $120 million.
- Policy stand-in treats `townhouse_condo` as a condo.
- `scripts/demo.py` answers whichever step the session pauses at. Before, it sent fixed replies, so with the real Risk model (RED → counselor review) the what-if and sign-off never ran.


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

**Tests** (2026-12-03): orchestrator 135 pass + 1 opt-in live test (`RUN_LIVE_LLM=1`) after merging `feat/policy-rag` with the personas and UI work (macOS); shared 11; lender_match 19 + 1 expected failure; risk 61; policy 28 + 1 opt-in test of the built index (`RUN_POLICY_INDEX=1`, passes; run by Peter on Linux). Orchestrator and shared run with `NAVIGATOR_LLM=off` and stand-in specialists (no network, no API key).

**Testing each agent on its own** (each in its own venv, from its folder, `python -m pytest`):

| Agent | Standalone tests | What they cover |
|---|---|---|
| Lender Match | `lender_match/tests/` (real models, in-process, no server) | Health, sample payload, ranking and response fields, `top_k`, county name = FIPS, Model B ignores protected traits, DTI direction, 422/404 on bad input, income units (B1). Known issue as `xfail`: odds fall slightly as income rises past ~$90k |
| Risk | `risk/tests/` (real model, in-process) | All 56 golden cases through the API, market inputs, credit-score direction, reason wording |
| Orchestrator side of both | `orchestrator/tests/test_agent_adapters.py` (no services, HTTP faked) | The request built from the borrower's numbers, a contract check against `lender_match/schemas.py`, reading the reply, stand-in fallback when a service is down |
| Intake, Explainer, Critic, Stop, fan-out | `orchestrator/tests/test_intake.py`, `test_explainer.py`, `test_critic.py`, `test_stop.py`, `test_suggest.py` | Each node's rules, mostly without running the graph |
| Policy | `policy/tests/` (tiny fixture index, no server; `RUN_POLICY_INDEX=1` adds the real index); `orchestrator/tests/test_policy_agent.py` (HTTP faked) | Text cleanup and splitting into passages, BM25 and hybrid search (and BM25-only without the model), portable index files, the nine rules and their anchored excerpts, FHA, the `/health`, `/cite` and `/search` endpoints; on the orchestrator side the request, reading the reply, stand-in vs. unavailable, and the Critic skipping the guides' own text |

**Docs:** `SPEC.md` (finish-and-demo plan, milestones M1–M9), `policy/README.md` (how retrieval works, eval scores), `orchestrator/README.md` (run and reply formats), `orchestrator/docs/modular-design.html` (module design), `orchestrator/docs/graph.png`.

## Not verified yet

- [x] **Live LLM path on the merged code.** Peter's version reached Claude through LangChain; the merged code uses the `anthropic` SDK client in `navigator/llm/`. Run `RUN_LIVE_LLM=1 python -m pytest -k live -s` once with a key. First run (2026-12-01, Haiku for writer and Critic, `MAX_REVISIONS=1`): both calls reached Claude, but the Critic rejected the draft over text the writer can't change (template headings, `RISK_URL not set` notes). Fixed: the Critic's LLM review now sees only the writer's paragraphs (`Report.narrative`) and drops issues quoting the fixed layout; stand-in notes and the risk line are in plain language. Rerun with `MAX_REVISIONS=2`. Second run (2026-12-01, Haiku, `MAX_REVISIONS=2`): passed, `writer=llm`; the Critic asked for one fix (explain "rate-card estimate") and passed the rewrite. Four Claude calls. Follow-up: "rate-card estimate" is now plain wording, and the Explainer is asked to stay under 200 words without restating the numbers section; Critic rule 8 sends back an LLM explanation over `NARRATIVE_MAX_WORDS` (250). Not rerun live yet.
- [x] Full session against the real Lender Match and Risk services, after the B1 fix (2026-11-30, macOS, `NAVIGATOR_LLM=off`, `ASSUMED_RATE_PCT=7.34`): baseline GREEN 99% / RED risk (DTI 43.5%), escalated and approved; what-if (20% down, car loan paid off) GREEN 99% / YELLOW risk (DTI 33.4%); sign-off. Without `ASSUMED_RATE_PCT` (no `.env`) there is no housing payment, so DTI is empty and Risk warns "No debt-to-income ratio given". Things for Peter to check:
  - Lender odds sit at 98–100% for this borrower and don't move with the what-if (99% → 99%); is the model saturating for borrowers like this?
  - The 7.34% rate is outside the Risk model's training range (3.345–5.098) and is scored as 5.098.
  - On macOS, `lender_match/requirements.txt` won't install (`pywin32`, `torch==…+cpu`), and `main.py` segfaults when it loads or scores the LightGBM model after `import torch` (OpenMP clash). Importing `lightgbm` before `torch` fixes it.
- [ ] Peter reviews the merge (his Explainer/Critic were folded into Alekya's packages), then a PR into `main`

## Left to do

### Orchestrator side (Alekya, or unassigned)
- [x] `suggest_levers`: scenario fan-out with `Send`, feasibility filter, ranking (§7.9), on branch `feat/scenario-fanout` (2026-12-01). After the baseline, up to 5 levers (bigger down payment, pay off the biggest debt, cheaper home, both) run through Lender Match and Risk in parallel; the report lists the top 3 under "What would help most" and the borrower can pick one (`{"suggestion": n}`). No extra Claude calls. How and why: `orchestrator/docs/scenario-fanout.md`. Not yet run against the real services. Merged into `feat/streamlit-ui` (2026-12-01): the Borrower tab shows "Suggested changes" with a Try this button (tried ones marked), the Case file tab lists every change tried, and a sidebar toggle turns fan-out off.
- [ ] Rate snapshot in config with a startup check (D10). For now `ASSUMED_RATE_PCT` must be set by hand (`.env.example` has 7.34, PMMS as of 2026-10).
- [ ] Intake doesn't ask for HOA dues, a listing's tax or an insurance quote yet; they can only be set in the profile or as a what-if.
- [x] Streamlit app with borrower and counselor views and a SQLite checkpointer (D11), on branch `feat/streamlit-ui` (2026-11-30): `orchestrator/app/streamlit_app.py` on top of `navigator/sessions.py` (start / reply / view, reusable for a web API). Borrower tab (profile, Intake questions, report, what-ifs, done), Counselor tab (review, sign-off), Case file tab (scenarios side by side, events). Live services used when their `/health` answers, else stand-ins. 2026-12-03: persona picker (M1), Graph tab (drawn offline from the code), a "Use Claude" switch (needs `ANTHROPIC_API_KEY`; starts where `NAVIGATOR_LLM` in `.env` says), and a "Use stand-ins" switch: off keeps a stopped service's URL so the report says "not assessed" (demo step 6; for Lender Match and Risk this needs Peter's B7 change). Still missing from M6: the chat box for plain-English answers and what-ifs (needs M2).
- [x] Monotonicity (2026-12-03): `navigator/monotonicity.py` checks that more income, a debt paid off, more down and a higher credit score never make a signal, the Risk tier, the odds or DTI worse, for every persona. `tests/test_monotonicity.py`; passes with stand-ins and with both real services (`RUN_LIVE_MODELS=1`).
- [x] Prompt caching and token usage (2026-12-03): system prompts carry a cache breakpoint (the Explainer's is the only one over the 512-token minimum); every Claude call is an `llm_call` event on the case file (node, model, input/output/cache tokens); totals in the Case file tab and `demo.py`. `tests/test_llm_usage.py` uses a fake client. Not yet measured against the real API.
- [x] Consistent explanations (2026-12-03): Claude's text is always the same parts, labelled in the report: **Where you stand**, **What changed** (what-ifs only), **Why**, **What would help** (`explainer/writer.py: NarrativeDraft`, prompt "What to return"). Two new Critic rules for Claude's drafts (`critic/quality.py`): rule 9, every part is there, "Why" names a risk factor the model found and "What would help" names the change ranked first; rule 10, about an 8th-grade reading level (Flesch-Kincaid, `READABILITY_MAX_GRADE`=10). A long draft is shortened sentence by sentence and never loses a part. The Critic test set (`critic/cases.py`): 14 flawed drafts (invented number, decision language, guarantee, protected trait, steering, missing disclaimer, wrong signal, invented or missing guideline, too long, missing part, no risk factor, no top suggestion, hard to read) and 2 good ones; all 16 right, shown in `scripts/evaluate.py`. No Claude calls; not yet measured against the real API.
- [x] Chat layout (2026-12-03), `streamlit run app/chat_app.py`: the borrower's conversation and the counselor's panel (Counselor desk / Case file / How it works) in two panes that scroll on their own; reports as summary cards (the two answers, four numbers, top risk factors, the change that helps most) with the full report one click away; agent ticks and progress on top; the panel opens on the desk when a person is needed. The tabbed layout (`app/streamlit_app.py`) still works. Fixes from the live Claude run: Intake keeps location, debts and credit score from plain English and asks for debts it never got; Claude cites only real Policy passages; long drafts are trimmed to the word limit.
- [x] UI for first-time users (2026-12-03): "How it works" strip on the Start screen; a progress bar (Your details → Your report → Try what-ifs → Action plan → Counselor sign-off); a "Now: …" line on every screen; the view switches itself to whoever has the next step (Borrower / Counselor), with buttons to switch; the two answers as coloured cards; "What would you like to do next?" groups Suggested changes, Your own what-if and Finish; a what-if is checked before it runs (down payment above savings or price) with the message next to the form; a new step scrolls to the top with a "New report ready" toast; the counselor's report editor appears only for "Edit the report"; the "How it works" view is a plain-language flow diagram with the compiled LangGraph graph in an expander; the "Press Enter to submit form" overlay is hidden.
- [x] UI finishing (2026-12-03): "How this report was checked" under every report and in the counselor review (writer, each Critic pass, its fixes, and the draft it sent back: demo step 5); a failing step shows a message and keeps the session instead of crashing; the Case file opens any scenario's report and lists which agents reran; a Claude model choice when Claude is on (the Critic keeps its own model); the Graph tab outlines what ran for the latest scenario; root README "Run the demo app". `CriticRound` now records the writer and the paragraphs it reviewed.
- [x] M2 in the UI (2026-12-03): with **Use Claude** on, the borrower can describe their situation in their own words (Start screen), answer Intake's questions in words (with "What I have so far" shown to check), and ask what-ifs in words; the app echoes "You asked … I understood …" (kept in the `ran_agents` event as `asked`). With Claude off these boxes are hidden or disabled and say why. Tests fake Claude; `RUN_LIVE_LLM=1 python -m pytest -k plain_english -s` checks real parsing (not run yet).
- [x] M7 persona evaluation (2026-12-03): `scripts/evaluate.py` (offline by default, `--live` for the configured services) writes `eval/results/<date>-<mode>.md` and `.json`: completion, expected signals, monotonicity, consistency, Critic first pass and send-backs, escalations, guardrail refusals (protected trait, where they live, impossible values, "am I approved?"), specialist latency, Claude tokens. Ten personas. Offline run: 2 s, all 100%. Live (Lender Match and Risk real, Policy stand-in, Claude off): all 100%, 8 escalations. Found: Lender Match handled one request at a time (`async def recommend` did blocking work on the event loop), so 5 calls at once took as long as 5 in a row. **Fixed** the same day: `/recommend` and `/lenders` are plain `def`, so FastAPI runs them in its thread pool; 5 at once now take 0.85 s instead of 2.1 s (2.5x). `lender_match/tests/test_service.py` checks concurrent answers match one-at-a-time ones.
- [x] Installs on macOS and Linux (2026-12-03): `pywin32` carries a Windows-only marker in `orchestrator/` and `lender_match/requirements.txt`; Lender Match's torch is `2.15.0+cpu` on Windows and Linux and plain `2.15.0` on macOS (no `+cpu` build there). Checked by resolving both files for macOS 14+ (arm64), Linux x86_64 and Windows. `install-venvs.sh` activates the venv on any OS and notes the macOS LightGBM-before-torch workaround.
- [x] M1 demo personas (2026-12-03): ten (six at first) in `scripts/sample_profiles.py: PERSONAS` (montgomery, strong, dc_condo, fha, high_dti, missing_info), each with Intake answers and a scripted what-if; `demo.py --persona/--rounds/--list` prints a one-line summary per scenario; `tests/test_personas.py`.
- [ ] Claude in the UI (LLM Intake free text, Explainer wording, Critic, action plan): needs an API key; the UI forces `NAVIGATOR_LLM=off` today
- [ ] Dify front end: a small HTTP API over `navigator/sessions.py`, then a Dify app (YAML DSL) that calls it
- [ ] Persona sets (24, then 48) plus `run_eval.py`; baseline vs. no-Critic vs. full comparison
- [ ] Seeded Critic set (25 bad and 25 good drafts) and an LLM golden set (5 personas)
- [ ] GitHub Actions running `pytest` for `shared/` and `orchestrator/`
- [x] ~~The action plan can call a scenario that leaves $0 cash the "strongest"~~ fixed (2026-11-30): `stop/action_plan.py` now aims for the strongest scenario whose cash left after the down payment covers estimated closing costs (3% of the price, `CLOSING_COST_SHARE`). A stronger scenario the borrower can't afford yet is named with how much more to save; if none is affordable, the strongest one is the target, as before. Still open: the check covers closing costs only, not months of payment reserves.

### Peter (specialists)
- [x] ~~**B1 (High):** income sent in dollars, but the model was trained in thousands~~ fixed in the merge; please confirm the odds look sensible on real runs
- [ ] Lender Match calibration on held-out DC-metro HMDA 2024; real thresholds replace the placeholder 80% / 60%
- [ ] Lender Match returns `source="unavailable"` on failure, not stand-in numbers (B7)
- [ ] Keep filling `historical_applications`: the Explainer drops lenders with fewer than 200
- [x] ~~The Policy stand-in should treat `townhouse_condo` as a condo~~ fixed in the merge
- [x] Real Policy index (2026-12-02, branch `feat/policy-rag`): `policy/` service on port 8002 over the Selling **and** Servicing Guides (728 topics from the PDF bookmarks, 3,907 passages). Hybrid retrieval: BM25 plus local `bge-small-en-v1.5` embeddings on ONNX Runtime (no PyTorch, no API key), fused by weighted rank. Nine code rules turn the case (LTV, CLTV, DTI, property type, first-time buyer, cash after the down payment) into up to 5 verbatim, anchored excerpts with topic IDs and a plain-language "why this applies". Index committed (3.8 MB, no absolute paths); the model is fetched once per machine (`fetch_model.py`); without it the service runs BM25-only. Gold set of 30 questions plus a 15-question holdout (`policy/evaluate.py`; numbers in `policy/README.md`). No Chroma: a flat numpy search over 3,907 vectors needs no database and copies as plain files. Reg B and Reg C still to add.
  - Changes outside `policy/` (Alekya, please review): `core/routing.py` now reruns Policy when DTI inputs (income, debts, HOA, tax, insurance, loan term) or savings change, since rules read DTI and cash after the down payment; `critic/rules.py` runs the language and number checks on the report minus the Policy agent's excerpts, sections and reasons (the guides' own text says "guarantee", "qualify", "sex", "marital"); the template prints each citation's "why" and the Policy note (FHA); `Citation.why` and `PolicyResult.note` are new optional schema fields.
  - `POLICY_URL` set but the service down → `source="unavailable"` and "Guideline references are unavailable" (M5 behaviour), not placeholders. Empty URL → the labelled stand-in, as before.
- [x] Risk model and its service in `risk/` (in `demo-candidate-zero`). Go/no-go on Dec 4 still stands.
- [ ] B12, B13, B14 cleanups

### Team
- [ ] Confirm due dates (design.md §15) and fill in owners for the week-by-week plan
- [ ] Fairness analysis, model cards, version freeze, demo rehearsal and backup video

## Known caveats when testing

- `ASSUMED_RATE_PCT` must be set (e.g. 7.34), otherwise DTI is empty and the DTI checks are skipped.
- Lender Match, Risk and Policy are stand-ins unless their services are running; the report says so. Policy without `fetch_model.py` runs BM25-only (`/health` shows `"mode": "bm25"`).
- With a key in `.env`, `NAVIGATOR_LLM=auto` turns the LLM on for every LLM step; set `NAVIGATOR_LLM=off` to avoid spending credit.
- DTI is now back-end with the full payment, so it is higher than before; more profiles hit the "DTI above 50%" confirm question.
- Only DC-metro counties are accepted; `SERVICE_AREA=any` turns that off.
- A plain `townhouse` profile now gets a PUD-or-condo question before the first report.
- `MAX_REVISIONS` default is 2. A template draft that fails the Critic goes to a counselor at once (rewriting the template can't fix it).
- `scripts/draw_graph.py` sends the graph structure (no borrower data) to mermaid.ink to render the PNG.
