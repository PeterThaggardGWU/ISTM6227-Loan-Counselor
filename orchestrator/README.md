# Orchestrator

The Orchestrator runs the Navigator's loop with the borrower, using
[LangGraph](https://docs.langchain.com/oss/python/langgraph). It holds the case
file (every scenario the borrower has tried), decides which agents to run,
when to ask the borrower or a counselor, and when to stop.

The visual module design is in [`docs/modular-design.html`](docs/modular-design.html).

## Who owns what

| Box in the architecture | Package | Owner | Status |
|---|---|---|---|
| Orchestrator | `navigator/core/` + `graph.py` | Alekya | Rules: routing, specialist guard, stopping, escalation |
| Intake | `navigator/intake/` | Alekya | Interview loop; LLM reads free-text answers and what-ifs |
| Explainer | `navigator/explainer/`; prompt in `prompts/explainer.md` | Alekya (payment and risk facts: Peter) | Signals and facts by code; LLM narrative, template fallback |
| Critic | `navigator/critic/` | Alekya | 7 rule checks + LLM review; rejected drafts go back with fixes |
| Borrower + counselor | `navigator/human/` | Alekya | Report, what-if, counselor review and sign-off |
| Stop | `navigator/stop/` | Alekya | Action plan + counselor sign-off |
| Lender Match, Risk, Policy (gray) | `navigator/agents/` | Peter | Each calls its service when `LENDER_MATCH_URL` / `RISK_URL` / `POLICY_URL` is set; Policy cites Selling and Servicing Guide passages |
| Claude gateway | `navigator/llm/` | shared | `structured()` → Pydantic model or `LLMUnavailable` |

**Contract for a specialist (Peter's agents):** `fn(state) -> {"<name>": result}`
with a `LenderMatchResult`, `RiskResult` or `PolicyResult` from `mrn_shared`.
The graph wraps each in `core/specialists.guarded()`: an exception or a timeout
(`SPECIALIST_TIMEOUT_S`) becomes `source="unavailable"`, and the report says
*not assessed*. The session never stops because a specialist failed.

**LLM vs. rules (design D7):** the LLM reads the borrower's words and writes
prose. Code decides the signals, every number, the lender list, the citations
and every graph edge. Every LLM agent has a rule-based fallback, so the whole
loop runs with `NAVIGATOR_LLM=off`, which is how the tests run.

## The graph

Solid arrows always run; dashed arrows are routing decisions (`graph.py`).

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	intake(intake)
	lender_match(lender_match)
	risk(risk)
	policy(policy)
	suggest_levers(suggest_levers)
	score_lever(score_lever)
	rank_levers(rank_levers)
	explainer(explainer)
	critic(critic)
	publish_report(publish_report)
	counselor_review(counselor_review)
	await_borrower(await_borrower)
	apply_what_if(apply_what_if)
	action_plan(action_plan)
	counselor_signoff(counselor_signoff)
	__end__([<p>__end__</p>]):::last
	__start__ --> intake;
	action_plan --> counselor_signoff;
	apply_what_if -.-> await_borrower;
	apply_what_if -.-> explainer;
	apply_what_if -.-> lender_match;
	apply_what_if -.-> policy;
	apply_what_if -.-> risk;
	await_borrower -.-> action_plan;
	await_borrower -.-> apply_what_if;
	counselor_review -.-> action_plan;
	counselor_review -.-> await_borrower;
	counselor_signoff -.-> __end__;
	critic -.-> explainer;
	critic -.-> publish_report;
	explainer --> critic;
	intake -.-> explainer;
	intake -.-> lender_match;
	intake -.-> policy;
	intake -.-> risk;
	lender_match --> suggest_levers;
	policy --> suggest_levers;
	publish_report -.-> action_plan;
	publish_report -.-> await_borrower;
	publish_report -.-> counselor_review;
	rank_levers --> explainer;
	risk --> suggest_levers;
	score_lever --> rank_levers;
	suggest_levers -.-> explainer;
	suggest_levers -.-> score_lever;
	await_borrower -.-> await_borrower;
	counselor_review -.-> counselor_review;
	counselor_signoff -.-> counselor_signoff;
	intake -.-> intake;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

- **Intake loop:** each run of `intake` is one turn; it asks up to 3 questions
  (`interrupt`) until the profile is complete and consistent, then fans out.
  After `MAX_INTAKE_TURNS` the questions go to a counselor.
- **Parallel stage:** only the specialists a change affects run
  (`core/routing.py`); the others carry over.
- **Review loop:** the Critic sends the draft back at most `MAX_REVISIONS` times.
  A report that still fails is **never shown to the borrower**: it goes to
  `counselor_review` (D15).
- **Escalation:** `publish_report` also sends a report to a counselor first when
  sustainability is red, approval is red with risk not assessed, Lender Match
  and Risk were both unavailable, or an LLM refused (`core/escalation.py`).
- **Borrower loop:** `await_borrower` pauses with the report. After rounds that
  change nothing material it offers to wrap up (`core/stopping.py`).
- **Stop:** done, give up or `MAX_ROUNDS` → `action_plan` → `counselor_signoff` → end.

## Replies at each pause

| Pause (`type`) | Who | Reply |
|---|---|---|
| `intake_questions` | borrower, or counselor after the turn cap | `{"purchase": {"target_state": "MD"}}` or free text |
| `report` | borrower | `{"action": "what_if", "changes": {"purchase.down_payment": 90000}}`, `{"action": "what_if", "text": "what if I put 20% down?"}`, `{"action": "what_if", "suggestion": 1}` (one of the ranked suggestions in the pause's `suggestions`), add `"from_scenario": 0` to branch, `{"action": "done"}`, `{"action": "give_up"}` |
| `counselor_review` | counselor | `{"action": "approve"}`, `{"action": "annotate", "note": "..."}`, `{"action": "edit", "markdown": "...", "note": "..."}` |
| `counselor_signoff` | counselor | `{"action": "approve", "note": "..."}`, `{"action": "edit_plan", "steps": ["..."]}` |

What-ifs may change only the fields in `core/routing.EDITABLE_PATHS`.

## Setup

The step-by-step version, including the optional services, is in the root
README under **Try it out**.

```bash
cd orchestrator
py -3.12 -m venv .venv               # macOS/Linux: python3.12 -m venv .venv
source .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt      # pinned versions; also installs ../shared and this package (editable)
cp .env.example .env               # then edit .env
```

## Run it

```bash
python -m pytest                   # 135 tests: no network, no LLM (one live test runs only with RUN_LIVE_LLM=1)
python scripts/demo.py             # one session: PUD/condo question, baseline, a what-if, done, sign-off
python scripts/demo.py --list      # the demo personas; run one with --persona fha (--rounds 0: baseline only)
python scripts/evaluate.py         # every persona, offline: writes eval/results/<date>-offline.md (--live: real services)
streamlit run app/streamlit_app.py # demo UI in the browser: borrower and counselor views (below)
python scripts/draw_graph.py       # writes docs/graph.mmd and docs/graph.png
langgraph dev                      # opens LangGraph Studio in the browser
```

For `demo.py` and Studio to use the real services, start each in its own
terminal first (`cd lender_match && python main.py`, port 8000;
`cd risk && python main.py`, port 8001; `cd policy && python main.py`, port 8002)
and set `LENDER_MATCH_URL`, `RISK_URL` and `POLICY_URL` in `.env`. Studio needs a free LangSmith account;
`LANGSMITH_TRACING=false` keeps run data on your machine.

## Demo UI (Streamlit)

`streamlit run app/streamlit_app.py` opens the Navigator at <http://localhost:8501>:

- **Start** screen: pick a demo persona (`scripts/sample_profiles.py: PERSONAS`, below) and
  start, or choose "Enter my own numbers" for the profile form.
- **Borrower** tab: Intake's
  questions, each report, what-ifs (down payment, price, income, credit score, paying off
  a debt, county, property type, term; branch from any earlier scenario), then *done* or *stop*.
- **Counselor** tab: escalated reports (approve, approve with a note, or edit) and the
  final sign-off, where the action plan can be edited.
- **Case file** tab: every scenario side by side (signals, odds, risk tier, DTI, LTV,
  payment, cash left, which results came from the live models), the event log and notes.
- **Graph** tab: the agent graph drawn from the compiled code with Graphviz in the
  browser (no network, always current), coloured by kind of node.
- **Sidebar:** the Lender Match, Risk and Policy URLs, the interest-rate assumption
  (default 7.34), and earlier sessions to reopen. Switches:
  - *Use stand-ins for services that aren't running* (on): a service that doesn't answer
    its `/health` check is replaced by its stand-in. Off: its URL is kept, so the call
    fails and the report says "not assessed" (demo step 6).
  - *Use Claude*: enabled only when `ANTHROPIC_API_KEY` is set
    before starting the app. It starts where `NAVIGATOR_LLM` in `.env` says (`on`, or
    `auto` with a key: on; `off`: off) and can be flipped during a session. On, each
    report costs a few Claude calls.
  - *Suggest changes after the first report* (on): scenario fan-out.

| Persona | Shows |
|---|---|
| `montgomery` (default) | Intake asks PUD or condo; with the real models, approval green but payment risk red |
| `strong` | Green on both questions, nothing for a counselor to flag |
| `dc_condo` | 5% down on a condo: mortgage insurance, condo dues, condo citations |
| `fha` | FHA: Lender Match runs, payment risk "not assessed" |
| `high_dti` | Red payment risk; the scripted what-if brings DTI under 43% |
| `missing_info` | No income or county: Intake asks before any agent runs |

Each persona also has its Intake answers and a scripted what-if, used by `demo.py` and
`tests/test_personas.py` (which checks each persona's expected signals with stand-ins). Sessions are
saved in `navigator_sessions.sqlite` (set `NAVIGATOR_DB` to move it), so a refresh or a
restart doesn't lose them. The file holds borrower profiles and is git-ignored.
The UI calls `navigator/sessions.py` (start, reply, view), which a web API can wrap later.

## Settings

Every variable is listed with its default in [`.env.example`](.env.example) and read in
`navigator/config.py`. The main ones:

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY`, `NAVIGATOR_LLM` | Claude key; `auto` (default) turns the LLM on when a key is set, `off` forces the rule-based fallbacks |
| `LLM_MODEL`, `EXPLAINER_MODEL`, `CRITIC_MODEL` | models; `EXPLAINER_MODEL=claude-haiku-5-5` keeps development cheap |
| `LENDER_MATCH_URL`, `RISK_URL`, `POLICY_URL` | Peter's services; empty = stand-in. A Policy URL that is set but fails gives "guideline references unavailable", not placeholders |
| `ASSUMED_RATE_PCT` | interest rate for the payment estimate; no default (use the latest PMMS rate). Empty = no DTI |
| `PROPERTY_TAX_RATE_PCT` | **fallback only** (default 1.0): property tax comes from the listing if the borrower has it, else the county or state average |
| `INSURANCE_RATE_PCT`, `INSURANCE_RATE_CONDO_PCT` | **placeholder** insurance rates when the borrower has no quote (defaults 0.5 and 0.15) |
| `MI_RATE_PCT` | unset = estimate mortgage insurance from LTV and credit score (rate card); set only to force a flat rate |
| `MAX_ROUNDS`, `MAX_REVISIONS` | loop limits (defaults 6 and 2) |
| `SUGGEST_LEVERS`, `MAX_SUGGESTIONS` | scenario fan-out after the baseline (default on) and how many ranked suggestions the report shows (default 3); see [docs/scenario-fanout.md](docs/scenario-fanout.md) |
| `APPROVAL_GREEN`, `APPROVAL_YELLOW` | **placeholder** thresholds for the approval traffic light (defaults 0.80 and 0.60) |

DTI is the **back-end** ratio, as both models expect: other debts plus the full
housing payment (principal and interest, property tax, insurance, mortgage
insurance, HOA), over gross monthly income. The report shows where each part came
from and how much of it is estimated.

## How a report is written

1. **Facts** (`navigator/explainer/facts.py`): code collects everything the report may
   say, already formatted: the signals, every payment part with its source, the risk
   factors with a plain-language explanation of each, the model's suggestions and
   warnings, the lenders, what changed since the last scenario, and what-if ideas.
2. **Narrative** (`navigator/explainer/writer.py`): Claude writes the explanation from
   the facts only, following `prompts/explainer.md`. With the LLM off, a template
   writes it instead (`template.py`).
3. **Exact sections** (`template.compose()`): code adds the signal lines, the numbers,
   the lender table, the guideline texts and the disclaimer around the narrative.

The Critic then checks the draft: rules first (decision language, protected traits,
steering, disclaimer, every number must be on the facts sheet, citations, signal lines),
then an LLM review by a different model. A rejected draft goes back with the fixes;
after `MAX_REVISIONS` rejections the template is used and `report.fallback_reason`
says why. A template draft that still fails goes to a counselor, not the borrower.

To try it live (spends API credit):

```bash
NAVIGATOR_LLM=on EXPLAINER_MODEL=claude-haiku-5-5 python scripts/demo.py
RUN_LIVE_LLM=1 python -m pytest -k live -s     # one real session; prints the report
```
