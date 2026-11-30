# Orchestrator

The Orchestrator runs the Navigator's loop with the borrower, using
[LangGraph](https://docs.langchain.com/oss/python/langgraph). It holds the case
file (every scenario the borrower has tried) and decides which agents to run,
when to ask the borrower, and when to stop.

**Status: skeleton with stand-in agents.** The loop, the parallel fan-out, the
Explainer–Critic review loop, the what-if loop and the "rerun only what changed"
routing all work. The agents themselves are deterministic placeholders, so no
LLM calls are made yet:

| Agent | File | Now | Next |
|---|---|---|---|
| Intake | `navigator/agents/intake.py` | validates a structured profile; asks for missing fields | LLM interview producing the same profile |
| Lender Match | `navigator/agents/lender_match.py` | **calls the real Lender Match service** when `LENDER_MATCH_URL` is set; stand-in otherwise | — |
| Risk | `navigator/agents/risk.py` | **calls the real Risk service** (MRI's origination-time model) when `RISK_URL` is set; stand-in rules otherwise | — |
| Policy | `navigator/agents/policy.py` | placeholder citations | retrieval (RAG) over `policy/sources/` |
| Explainer | `navigator/agents/explainer.py`, `explainer_llm.py`, `facts.py`; prompt in `prompts/explainer.md` | **template** by default; with `EXPLAINER_MODE=llm`, Claude writes the narrative from the facts and code writes every table, signal and the disclaimer | baseline-vs-final prompt comparison on the personas |
| Critic | `navigator/agents/critic.py` | rule checks: no approve/deny language, citations, disclaimer; for LLM text, every number must be in the facts and every [n] citation must exist. Fixes go back to the Explainer | LLM review of tone and steering |

## The graph

Solid arrows always run; dashed arrows are routing decisions.

```mermaid
graph TD;
	__start__([<p>__start__</p>]):::first
	intake(intake)
	lender_match(lender_match)
	risk(risk)
	policy(policy)
	explainer(explainer)
	critic(critic)
	publish_report(publish_report)
	await_borrower(await_borrower)
	apply_what_if(apply_what_if)
	finish(finish)
	__end__([<p>__end__</p>]):::last
	__start__ --> intake;
	apply_what_if -.-> await_borrower;
	apply_what_if -.-> explainer;
	apply_what_if -.-> lender_match;
	apply_what_if -.-> policy;
	apply_what_if -.-> risk;
	await_borrower -.-> apply_what_if;
	await_borrower -.-> finish;
	critic -.-> explainer;
	critic -.-> publish_report;
	explainer --> critic;
	intake -.-> explainer;
	intake -.-> lender_match;
	intake -.-> policy;
	intake -.-> risk;
	lender_match --> explainer;
	policy --> explainer;
	publish_report -.-> await_borrower;
	publish_report -.-> finish;
	risk --> explainer;
	finish --> __end__;
	await_borrower -.-> await_borrower;
```

- **Parallel stage:** after Intake or a what-if, only the agents the change
  affects run, side by side (`navigator/routing.py`). The rest carry over
  from the previous scenario. The Explainer starts when they have all finished.
- **Review loop:** the Critic sends the draft back to the Explainer until it
  passes, at most `MAX_REVISIONS` times.
- **Borrower loop:** `await_borrower` pauses the graph (a LangGraph
  `interrupt`) with the report. The reply is a what-if, `done` or `give_up`.
  A session ends after `MAX_ROUNDS` scenarios at most.

## Setup (Windows, Git Bash)

The step-by-step version, including the optional services, is in the root
README under **Try it out**.

```bash
cd orchestrator
py -3.12 -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt    # pinned versions; also installs ../shared and this package (editable)
cp .env.example .env               # then edit .env
```

## Run it

```bash
python -m pytest                   # 21 tests (one live test is skipped unless switched on)
python scripts/demo.py             # one session in the terminal: baseline, a what-if, done
python scripts/draw_graph.py       # writes docs/graph.mmd and docs/graph.png
langgraph dev                      # opens LangGraph Studio in the browser
```

For `demo.py` and Studio to use the real services, start each in its own
terminal first (`cd lender_match && python main.py`, port 8000;
`cd risk && python main.py`, port 8001) and set `LENDER_MATCH_URL` and
`RISK_URL` in `.env`.

In Studio, the graph pauses at `await_borrower` and shows the report. Resume it
with a reply such as:

```json
{"action": "what_if", "label": "20% down, car paid off",
 "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}}
```

Studio needs a free LangSmith account. `LANGSMITH_TRACING=false` in `.env`
keeps run data on your machine.

## Settings (`.env`)

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | for the LLM agents (not used by the stand-ins) |
| `LENDER_MATCH_URL` | Lender Match service; empty = stand-in |
| `RISK_URL` | Risk service; empty = stand-in |
| `ASSUMED_RATE_PCT` | interest rate for the payment estimate; no default (use the latest PMMS rate). Empty = no DTI |
| `PROPERTY_TAX_RATE_PCT` | **fallback only** (default 1.0): property tax comes from the listing if the borrower has it, else the county or state average |
| `INSURANCE_RATE_PCT`, `INSURANCE_RATE_CONDO_PCT` | **placeholder** insurance rates when the borrower has no quote (defaults 0.5 and 0.15) |
| `MI_RATE_PCT` | unset = estimate mortgage insurance from LTV and credit score (rate card); set only to force a flat rate |

DTI is the **back-end** ratio, as both models expect: other debts plus the full
housing payment (principal and interest, property tax, insurance, mortgage
insurance, HOA), over gross monthly income. The report shows where each part came
from and how much of it is estimated.
| `EXPLAINER_MODE` | `template` (default, no LLM calls) or `llm` |
| `EXPLAINER_MODEL`, `EXPLAINER_MAX_TOKENS` | Claude model for the Explainer (default `claude-haiku-5-5`) and its output cap (1500) |
| `MAX_ROUNDS`, `MAX_REVISIONS` | loop limits (defaults 6 and 3) |
| `APPROVAL_GREEN`, `APPROVAL_YELLOW` | **placeholder** thresholds for the approval traffic light (defaults 0.80 and 0.60) |

## The LLM Explainer

With `EXPLAINER_MODE=llm`, each report is written in three layers:

1. **Facts** (`navigator/agents/facts.py`): code collects everything the report may
   say: the traffic-light signals, every payment part with its source, the risk
   factors with a plain-language explanation of each, the lenders, numbered guideline
   citations, what changed since the last scenario, and what-if ideas.
2. **Narrative** (`navigator/agents/explainer_llm.py`): Claude writes the headline,
   the two signal explanations, what changed, a note on estimates and next steps,
   following `prompts/explainer.md`, as structured output. The system prompt is
   marked for prompt caching. Token usage is saved on each report (`report.usage`).
3. **Exact sections** (`navigator/agents/explainer.py`): code adds the numbers, the
   lender table, the guideline texts and the disclaimer around Claude's text.

The Critic then checks the draft. A rejected draft goes back to Claude with the fixes
listed; after `MAX_REVISIONS` rejections, or if the API call fails, the template is
used instead and `report.fallback_reason` says why.

To try it live (spends API credit):

```bash
EXPLAINER_MODE=llm python scripts/demo.py
RUN_LIVE_LLM=1 python -m pytest -k live -s     # one real call, prints the report and token usage
```
