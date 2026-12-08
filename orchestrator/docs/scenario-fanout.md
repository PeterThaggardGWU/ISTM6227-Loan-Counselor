# Scenario fan-out: how it works and why it's built this way

Design reference: the redesign document's "Parallel scenario fan-out" ("the strongest
showcase") and STATUS.md §7.9 (`suggest_levers`: fan-out with `Send`, feasibility
filter, ranking). Code: `navigator/suggest/`. Tests: `tests/test_suggest.py`.

## What the borrower sees

After the baseline results come in, the Navigator tries a few likely changes at once
and the first report gains a section like this (sample borrower, stand-in models):

> ### What would help most
> 1. A $405,000 home instead of $450,000: approval odds 84% → 86%, debt-to-income 41.3% → 37.9%
> 2. Paying off the car loan: approval odds 84% → 87%, debt-to-income 41.3% → 33.6% (you'd need to save about $9,000 more first)
> 3. 20% down: approval odds 84% → 87%, debt-to-income 41.3% → 39.1% (you'd need to save about $13,500 more first)

The borrower can reply `{"action": "what_if", "suggestion": 1}` to make one their next
what-if and get the full report for it.

## Where it sits in the graph

```
intake → [lender_match ∥ risk ∥ policy] → suggest_levers ─Send×N→ score_lever (∥) → rank_levers → explainer → critic → …
                                                       └─ not the baseline / nothing to try ─────────→ explainer
```

| Node | Job |
|---|---|
| `suggest_levers` | Stores the baseline results, picks the levers (`levers.py`), builds one scenario per lever |
| `score_lever` | Runs **Lender Match and Risk** for one lever. LangGraph's `Send` starts one copy per lever and they run in parallel |
| `rank_levers` | Compares each lever with the baseline (`effect.py`), keeps the ones that helped, best first |

All three are plain rules. No LLM decides anything here.

## Decisions, and why

**1. Only for the baseline.** The design says "after the baseline report". What-if rounds
skip it, so a borrower's own what-ifs aren't slowed down.

**2. Levers come from the borrower's own numbers, and only realistic ones.**

| Lever | When it's tried |
|---|---|
| Bigger down payment | LTV above 80%: 20% down, or the most their savings allow after closing costs |
| Pay off the biggest debt | They have debts. With a known balance, the payoff comes out of savings |
| A cheaper home | Always: about 10% lower, rounded to $5,000 |
| Both down payment and payoff | When savings cover both |

Feasibility uses the same rule as the action plan: savings must cover the change plus
closing costs (3% of the price). Changes the borrower **can't afford yet** are still
tried, because they're often the ones that help most (paying off the car loan above).
They always rank after affordable ones, and the report says how much more to save.

Left out on purpose:
- **Nearby county:** needs county-adjacency data, and the system suggesting places is close to steering.
- **Condo instead of a house:** a lifestyle choice, and condo HOA dues are unknown.
- **Co-borrower:** we don't know their income.
- **Credit score:** takes months; it's not a switch.

**3. Ranked by what actually moves.** In order:
1. the two readiness signals
2. the Risk tier
3. approval odds, only when they move by 2 points or more (`MATERIAL_ODDS_CHANGE`)
4. DTI
5. the cheaper lever

Approval odds are deliberately not first. Lender Match sits near 98–100% for strong
borrowers today, so ranking on odds alone would make every lever look the same.

**4. Same comparison rules as the rest of the report.** Results are compared only when
both come from the same kind of source (both from the model, or both stand-ins). This is
the same rule the Explainer uses for before/after, so a stand-in number is never compared
with a model number.

**5. "Better finances never mean a worse result" is checked on every borrower.** If a lever
makes anything worse (a signal, the Risk tier, odds or DTI), it is **never suggested**.
It is logged as a `lever_made_worse` event in the case file. This is the design's
monotonicity check running live. **Peter: these events are for you.** They point at
model behavior worth a look.

**6. No extra Claude calls.** Suggestions get numbers and a ranking, not their own
report. The lines in "What would help most" are written by code from the case file, so
the Critic's number check passes them. Claude (Explainer) only points to the top one in
a sentence.

**7. Picking a suggestion doesn't rerun what already ran.** Lender Match and Risk already
scored that exact profile, so their results are reused. Only what's still missing runs
(for example Policy, after a price change).

**8. Suggestions are kept apart from the borrower's scenarios** (`case.suggestions`, not
`case.scenarios`). They never become "the current scenario", never count toward
`MAX_ROUNDS` or the no-progress rule, and the action plan ignores them. Picking one
creates a normal what-if scenario.

**9. Failures behave like the main round.** Each lever calls the specialists through
the same `guarded()` wrapper, with the same timeout. A failed or slow service makes that
lever "unavailable"; it isn't compared, and the session carries on.

## What changed outside `suggest/`

| File | Change |
|---|---|
| `shared/.../schema.py` | `CaseFile.suggestions`, `Scenario.suggestion` (summary, cash needed, how much more to save) |
| `core/case.py` | `current(state)` reads a `scenario` carried in a `Send` payload first, so **Peter's agents work unchanged** for each lever |
| `state.py` | `lever_scenarios`, and `lever_results` with a reducer that collects the parallel branches |
| `graph.py` | The three nodes and their edges |
| `explainer/` | `suggestion_N` facts and the "What would help most" section; prompt rule 9 |
| `human/borrower.py` | `suggestions` in the pause, the `{"suggestion": n}` reply, reuse of results |

## Settings

`SUGGEST_LEVERS=on|off` (default on), `MAX_SUGGESTIONS=3`.

## For Peter: what this needs from the models

- **Lender Match saturation.** Odds at 98–100% barely move, so today the ranking
  mostly rests on the Risk tier and DTI. Once calibration is fixed, odds count
  automatically.
- **Rate outside Risk's training range.** 7.34% is scored as 5.1%, so the payment's
  effect on risk is understated for every lever.
- **Speed.** Each lever is 1 Lender Match and 1 Risk call, at most 5 levers, run in
  parallel. Both services must handle about 5 calls at once. The shared pool has 8 workers.
- **Watch for `lever_made_worse` events** on real runs. Risk has monotone constraints;
  Lender Match may not.

## Not done yet

- Not run yet against the real Lender Match and Risk services (only offline stand-ins).
- The Streamlit UI shows suggestions with a Try this button on `feat/streamlit-ui` (merged there; not on `feat/scenario-fanout`).
- `orchestrator/docs/graph.png` isn't regenerated, because `scripts/draw_graph.py` sends
  the graph to mermaid.ink. The Mermaid source in the README is up to date.
