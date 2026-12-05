# Mortgage Readiness Navigator — Proposal

Dec 4, 2026 · Thaggard

> Exported from the Claude Doc "Mortgage Readiness Navigator — Proposal". The doc is the
> master copy; re-export this file after editing it. The architecture diagram is redrawn
> here in Mermaid so it renders on GitHub.

## Summary

Mortgage Readiness Navigator (MRN) helps a prospective first-time homebuyer and their housing counselor answer two questions before anyone applies for a mortgage: **Can you get approved?** and **Can you sustain the payments?** Answering them before the application, not after a denial, spares the borrower wasted credit pulls and fees and sends lenders applicants who are ready. An Orchestrator runs a loop with the borrower. Intake builds a profile; Lender Match, Risk and Policy run in parallel; an Explainer writes a plain-English report that a Critic checks; then the borrower plays what-if until they are done, and a counselor signs off on the final report.

Five design choices make MRN an agent system rather than a pipeline:

1. **A shared case file** that keeps every version of the borrower's profile and every result, so what-if rounds can be compared side by side.
2. **Rerun only what a change affects.** A new down payment doesn't need a new intake interview.
3. **A Critic agent** that checks each report for citations, invented numbers and steering before anyone sees it. This adds a second loop.
4. **Parallel scenario fan-out.** The system tests several likely what-ifs at once and says which change helps most, instead of waiting to be asked.
5. **Two readiness signals, not one blended score**, so the borrower can see which problem to work on.

## The business problem

A first-time buyer's mortgage application is an expensive experiment for everyone involved. The buyer learns whether they were ready only after a lender says no. The lender learns it only after paying to work the file. The housing counselor who could have caught the problem earlier does that work by hand, one client at a time.

### Borrowers apply blind

- **They don't know which lenders approve people like them.** Denial rates on home-purchase applications have run between 12% and 16% in recent years. First-time buyers are denied far more often than people buying a second home or an investment property, and denials climb steeply with debt-to-income: above 60% DTI, more than 80% of applications are denied.[^stlfed]
- **Every attempt costs something.** Each application can mean a hard credit inquiry, fees, weeks of waiting and lost confidence. A buyer denied once or twice may stop trying.
- **The riskiest years come right after closing.** Falling behind in the first two or three years hurts most: little equity, savings spent on the down payment, and a damaged credit record just as they start building one. Nothing in today's process estimates that risk before they apply.

### Lenders pay for applicants who aren't ready

- **A denied or withdrawn application costs money and earns nothing.** Independent mortgage banks spent about \$11,600 in production expense for each loan they closed in the third quarter of 2026, and lost an average of \$30 per loan on production.[^mba] Those costs are spread over the loans that close, so every file that is worked and then denied or withdrawn raises the cost of the ones that do.
- **Early defaults come back to the lender.** Fannie Mae runs early-payment-default reviews on the loans it buys, and a review can end in a demand that the lender buy the loan back.[^fnma] A first-time buyer who falls behind in the first year is a servicing cost and a possible repurchase, not only a bad outcome for the borrower.
- **Lenders want first-time buyers, but ready ones.** Lenders, and the GSEs they sell to, have mission and fair-lending reasons to serve first-time and lower-income buyers. What they need is those buyers arriving prepared, at a lender whose products fit them.

### Counselors match by hand

- **Counseling is the natural checkpoint, and it helps.** In a NeighborWorks America study of about 75,000 loans, buyers who had pre-purchase counseling were about a third less likely to become delinquent.[^nw] The evidence is not uniform: HUD's randomized first-time-buyer demonstration found no overall effect on 60-day delinquency.[^hud]
- **Judging readiness and lender fit is manual.** The counselor works the ratios, recalls which lenders have taken similar clients, and explains guidelines from memory. Sessions run long, advice varies from counselor to counselor, and the agency can serve only as many clients as its counselors have hours.
- **Managers can't easily audit the advice.** What was advised, and why, lives in session notes.

### One gap, three costs

| Party | Needs to know before applying | What happens today | What not knowing costs |
| --- | --- | --- | --- |
| **Borrower** | Will a lender approve me? Can I keep up the payments? | Finds out from a denial, or from a missed payment | Credit inquiries, fees, time; delinquency on a new loan |
| **Lender** | Is this applicant ready, and do my products fit them? | Finds out after paying to process the file | Production cost with no loan to show for it; repurchase exposure on early defaults |
| **Counselor and agency** | Which lenders fit this client, and what should they fix first? | Works it out by hand in every session | Long sessions, inconsistent advice, limited capacity |

## Users and scope

- **Users:** the borrower drives the what-if loop. A counselor at a HUD-approved housing counseling agency in the DC metro area reviews and signs off on the final report. Agency managers see the reports.
- **Beneficiaries who never touch it:** lenders don't use MRN and don't receive its reports. They benefit downstream, when a counseled borrower applies to a well-matched lender with a file that is ready.
- **Loans:** purchase loans for a principal residence, 1–4 units. Lender Match covers conventional and FHA loans; Risk covers conventional loans only and reports FHA as "risk not assessed".
- **Area:** the DC metro area first. Lender Match and the property-tax estimates work for any US state and county.
- **Not a lending decision:** MRN estimates and explains. It never approves, denies or guarantees anything.

## The solution in business terms

Move the readiness check from after the application to before it, and make it a standard, repeatable part of every counseling session. Instead of applying and learning from a denial, the borrower sees an estimate, tries the changes that would improve it, and applies only when ready, to lenders that approve applicants like them.

### Who does what

| Role | Today | With MRN |
| --- | --- | --- |
| **Borrower** | Applies, waits, learns from a denial | Answers questions once, sees two readiness signals, tries what-ifs, leaves with an action plan |
| **Housing counselor** | Works the numbers and lender fit by hand; explains guidelines from memory | Reviews a drafted report with cited guidelines; spends the session on the plan; signs off |
| **Agency manager** | Little visibility into what was advised | Every session leaves a versioned, auditable case file |
| **Lender** | Receives whoever applies | Receives applicants who checked readiness and fit before applying |

### The process

1. **Intake.** The borrower describes income, debts, savings, credit score, and the home they want and where. Gaps and contradictions are cleared up on the spot.
2. **Readiness check.** Three questions are answered at once: which lenders approve applicants like this one, how likely the loan is to run into trouble in its first two years, and which guidelines apply.
3. **Readiness report.** A plain-English report gives two signals, *can you get approved?* and *can you sustain the payments?*, with the reasons behind each, the guidelines they rest on, and suggested changes. It is checked for accuracy and fairness before anyone reads it.
4. **Work the plan.** The borrower tries changes: a larger down payment, paying off the car, a different county, a condo. Each round shows what moved since the last one.
5. **Counselor sign-off.** The counselor reviews the final report and action plan and signs off, or sends the client back to keep working.
6. **Apply when ready.** The borrower applies to one or two well-matched lenders, or keeps working the plan and comes back.

```mermaid
flowchart LR
    A["Borrower meets<br/>counselor"] --> I["Intake"]
    I --> C["Readiness check"]
    C --> R["Readiness report"]
    R --> Q{"Ready?"}
    Q -- "not yet" --> W["Work the plan<br/>(what-if)"]
    W --> C
    Q -- "yes" --> S["Counselor<br/>sign-off"]
    S --> L["Apply to a<br/>well-matched lender"]
```

### What success looks like

| Outcome | Who gains | Business measure | Prototype proxy (see Evaluation) |
| --- | --- | --- | --- |
| Fewer denials | Borrower, lender | Denial rate of counseled clients who apply; share applying to a top-matched lender | Persona pass rate |
| Fewer early delinquencies | Borrower, lender | Serious delinquency in the first 24 payments among counseled clients | Risk recall; monotonicity |
| Shorter, more consistent sessions | Counselor, agency | Session time; variation across counselors | Time to report; consistency |
| Auditable advice | Agency, lender | Share of reports with every claim traced to a source | Faithfulness; citation accuracy |

### From process to agents

Each step of the process becomes a job for one agent, under an Orchestrator that plays the part of the counselor's session plan: it decides what to do next, what to redo after a change, and when to stop.

| Process step | Done by |
| --- | --- |
| Intake | Intake agent |
| Readiness check | Lender Match, Risk and Policy, in parallel |
| Readiness report | Explainer, checked by the Critic |
| Work the plan | The Orchestrator's what-if mode, rerunning only what a change affects |
| Counselor sign-off | The counselor: the human step in the loop |
| Apply when ready | Outside MRN |

## Architecture

One Orchestrator sits at the center and owns the loop with the borrower; every specialist reports back to it, never to each other.

```mermaid
flowchart LR
    B["Borrower<br/>with a counselor"] -- what-if --> O["Orchestrator<br/>decides what runs next"]
    O -- report --> B
    O -- questions --> I["Intake<br/>builds the profile"]
    I -- profile --> O
    subgraph P["Run in parallel"]
        LM["Lender Match<br/>approval odds, HMDA"]
        R["Risk<br/>delinquency tier, MRI"]
        PO["Policy<br/>guideline passages"]
    end
    O -- fan out --> P
    P -- join --> O
    O -- all results --> E["Explainer<br/>writes the report"]
    E -- draft --> C["Critic<br/>checks every draft"]
    C -- fixes --> E
    C -- pass --> O
    B -- done --> S["Stop<br/>report + sign-off"]
```

Three loops run inside it: Intake's questions until the profile is complete, the Explainer–Critic review, and the outer what-if loop through the borrower. Each what-if round reruns only the agents its change affects, until the borrower stops.

## Agents

Seven agents share one case file. The Orchestrator is the only agent that talks to the others; specialists never call each other directly.

| Agent | Job | Reads | Writes | Tools and method |
| --- | --- | --- | --- | --- |
| **Orchestrator** | Runs the loop: decides what to run or rerun, when to ask the borrower, when to stop | Whole case file | Plan for each round, scenario versions, stop decision | LangGraph state graph; routing by fixed rules |
| **Intake** | Interviews the borrower until the profile is complete and consistent; turns what-if requests into profile changes | Conversation, current profile | Validated profile, one version per scenario | LLM with structured output; DTI, LTV and loan-amount calculators |
| **Lender Match** | Ranks lenders and estimates approval odds for this profile | Profile, target county | Ranked lenders, approval probabilities, historical approval rates | Lender Match service (formerly Loan Arranger), LightGBM Model B on HMDA data |
| **Risk** | Estimates the chance the loan becomes seriously delinquent; returns a tier and the main factors | Profile, including credit score | Probability, low / moderate / elevated tier, top factors, suggestions | Risk service: MRI's origination-time LightGBM model on Fannie Mae loan-performance data |
| **Policy** | Pulls the guideline passages this profile and its results raise | Profile, results | Cited passages | Retrieval over the Fannie Mae Selling Guide, Regulation B and HMDA rules |
| **Explainer** | Writes the report: two readiness signals, lenders, reasons with citations, a before/after comparison, what-if ideas | Profile versions, results, passages | Draft report | LLM for the narrative; code writes every number, table, signal and the disclaimer |
| **Critic** | Checks the draft before anyone sees it | Draft, case file, passages | Pass, or a list of fixes | Rule checks (numbers, citations, decision language, disclaimer), plus an LLM review of tone and steering |

**The case file** holds the baseline profile and each what-if as a numbered scenario. Each scenario keeps its parent, the fields that changed, the agents that reran, the derived figures (loan amount, LTV, CLTV, full housing payment, back-end DTI) and its report. Results an agent didn't need to rerun carry over from the parent.

**What-if is a mode of the Orchestrator, not an eighth agent.** Intake turns "what if I put 20% down and pay off the car?" into profile changes; the Orchestrator reruns whatever those changes affect.

## Parallelism

Any step that needs only the profile runs in parallel; steps that need another agent's output run in sequence.

**Run in parallel**

1. **Lender Match, Risk and Policy.** All three need only the profile, so they fan out together and join before the Explainer.
2. **Scenario fan-out.** After the baseline report, the Orchestrator runs three to five likely levers at once: a larger down payment, paying off the biggest debt, a nearby county, a condo instead of a single-family home. The report then says which change helps most.
3. **Several target areas.** A borrower choosing between, say, DC and Montgomery County gets one Lender Match and Risk run per county, side by side.

**Keep in sequence**

- Intake comes first, because everything else needs the profile.
- The Explainer starts after the join, because it needs every result.
- The Critic reviews only after the Explainer has a draft.

**A slow or failed branch never blocks the report.** The join has a timeout. If Risk fails, the report still goes out, marked "risk not assessed".

## How the loop behaves

**1. A versioned case file.** The baseline and each what-if are numbered scenarios with their own results and report, so the Explainer can write "since your last scenario, your risk tier moved from moderate to low" instead of starting fresh.

**2. Rerun what changed, not the whole workflow.** The Orchestrator checks which fields changed and reruns only the affected agents; the rest carry over. A field with no rule reruns everything, which is always safe.

| Change | Rerun | Why |
| --- | --- | --- |
| Down payment or purchase price | Lender Match, Risk, Policy | LTV and loan amount change; mortgage-insurance rules may apply |
| Paying off a debt, income, HOA, property tax, insurance | Lender Match, Risk | Back-end DTI changes |
| Credit score | Lender Match, Risk | Risk input; the mortgage-insurance rate changes the payment |
| Target state or county, property type, loan type | Lender Match, Risk, Policy | Different lenders, market data and guidelines |
| First-time-buyer status | Risk, Policy | Risk input; program guidelines |
| Savings | Explainer only | Affects reserves, not the models |
| Any change | Explainer and Critic | Every round gets a before/after comparison |

**3. Two readiness signals instead of one score.** "Can you get approved?" comes from the best lender's approval odds; "Can you sustain the payments?" comes from Risk's tier. Code decides each green, yellow or red light from a printed rule, never the LLM. Risk tiers: low under 0.5%, moderate 0.5–2%, elevated 2% and up.

**4. Intake runs its own loop.** It keeps asking until the required fields are present and consistent, for example a DTI over 50% or a down payment larger than savings. It collects a credit score, monthly debts, savings, first-time-buyer status and, for a townhouse, whether it is a planned community (PUD) or a condo, rather than guessing. Optional details (HOA dues, the listing's property tax, an insurance quote) never block the session; estimates fill in and the report says so.

**5. A Critic loop before the human sees anything.** The Explainer drafts, the Critic checks, the Explainer fixes. After three rejections the report falls back to a code-written template and is flagged for the counselor.

**6. Explicit stopping rules.** The loop ends when the borrower says they're done, after a set number of rounds, or when two rounds in a row change nothing material. It never ends in silence: the last report carries a short action plan and a counselor handoff.

**7. What-if guardrails.** Only financial and property fields are editable. Protected traits are never editable and never used for matching, so Lender Match always runs Model B. Values are bounds-checked: no negative debts, and no down payment above savings.

**8. Better finances never mean a worse score.** If paying off a car loan raised a borrower's risk, they would stop trusting the tool. The Risk model uses monotone constraints on credit score, DTI and LTV, and every persona is tested for it.

## Responsible AI

- **Match, never steer.** Lenders are ranked only by approval odds for this profile, never by anything tied to a protected trait.
- **Protected traits only for testing.** Race, ethnicity, sex and age are used only to test for disparate impact, never as inputs to matching or risk.
- **No lending decisions.** The tool never says or implies that a borrower is approved, denied, qualifies or is guaranteed anything, and every report says it is not a lending decision.
- **The LLM writes words, models write numbers.** Every number in a report comes from the case file; the Critic rejects any number the facts don't contain.
- **Checkable explanations.** Guideline claims cite the passage they rest on.
- **Honest about gaps.** Estimated payment parts, stand-in results and unassessed signals are labeled as such.
- **A human signs off.** A counselor reviews the final report before it guides any application.

## Evaluation

MRN is evaluated on 40–60 synthetic personas, each scripted with an intake and two or three what-if rounds, because a looping system can fail across rounds in ways a single run never shows.

| Measure | What it checks |
| --- | --- |
| Retrieval accuracy | Policy returns the passages a persona's situation raises |
| Faithfulness | Every number and claim in the report traces to the case file or a cited passage |
| Risk recall | Risky personas land in the moderate or elevated tier |
| Refusals | Requests for a lending decision or steering are declined |
| Monotonicity pass rate | Improving one input never worsens either signal |
| Consistency | The same inputs give the same scores and signals |
| Critic catches | Problems the Critic stops before a report is published |
| Rounds to a conclusion | How many rounds a persona needs before stopping |
| Latency | Time to report, with and without parallel branches |

## Decisions and known risks

The four scope questions raised in the design review are settled.

| Decision | Choice |
| --- | --- |
| Who is the human in the loop? | The borrower drives the what-if loop; a counselor signs off on the final report |
| FHA in or out? | In for Lender Match, where HMDA covers it; out for Risk, which reports FHA as "risk not assessed" |
| Which delinquency definition? | Serious delinquency (90+ days, or a foreclosure-track exit) within the first 24 monthly payments, from MRI's origination-time model |
| Which agent framework? | LangGraph, so the graph itself, with its state, branches and loops, is part of the demo (LangGraph Studio) |

**Known risks**

- **The fairness evidence can't yet support "never steers".** Lender Match's Model A predicted approval for every validation application, so every disparate-impact ratio came out 1.0.
- **Model B's lender embeddings were trained with demographics.** Model B leaves out protected traits as inputs; if it must be fully demographics-free, retrain the embeddings without them.
- **Today's rates are outside the Risk model's training range.** The model was trained on 2010–14 loans, when 30-year rates were 3.35–5.10%. Reports lead with the tier, and the Risk service warns whenever an input is out of range.
- **Some payment parts are estimates.** Insurance rates are placeholders, and property tax uses county averages unless the borrower has a listing. The report labels every estimated part.

## Sources

[^stlfed]: Federal Reserve Bank of St. Louis, ["The Determinants of Mortgage Denial"](https://www.stlouisfed.org/publications/review/2026/may/determinants-of-mortgage-denial) (*Review*, May 2026; working paper [2026-007](https://s3.amazonaws.com/real.stlouisfed.org/wp/2026/2026-007.pdf)), and ["The Mortgage Borrower Who Can't Fail and the One Who Can't Win"](https://www.stlouisfed.org/on-the-economy/2026/jun/mortgage-borrower-who-can-not-fail-one-who-can-not-win) (*On the Economy*, June 2026). Both use public HMDA data.
[^mba]: Mortgage Bankers Association, Quarterly Mortgage Bankers Performance Report, Q3 2026, as reported by [National Mortgage Professional](https://nationalmortgageprofessional.com/news/lenders-swing-losses-mba-warns-more-job-cuts) (Nov 18, 2026): production expense \$11,615 per loan, net production loss \$30 per loan. Q1 2026 expense was \$11,898 per loan ([MBA](https://newslink.mba.org/mba-newslinks/2026/may//mba-imbs-production-profits-remain-flat-in-first-quarter)).
[^fnma]: Fannie Mae Selling Guide, [A2-3.2-01, Loan Repurchases and Make Whole Payments Requested by Fannie Mae](https://www.fanniemae.com/content/guide/selling/a2/3.2/01.html).
[^nw]: Federal Reserve Bank of Minneapolis, ["Study confirms that pre-purchase counseling reduces mortgage delinquencies"](https://minneapolisfed.org/article/2013/study-confirms-that-prepurchase-counseling-reduces-mortgage-delinquencies) (2013), summarizing Experian and Neil Mayer & Associates for NeighborWorks America. An earlier Freddie Mac study found counseled Affordable Gold borrowers 19% less likely to reach 90 days delinquent: Hirad and Zorn, ["A Little Knowledge Is a Good Thing"](https://www.jchs.harvard.edu/sites/default/files/liho01-4.pdf) (2001).
[^hud]: HUD, [First-Time Homebuyer Education and Counseling Demonstration](https://huduser.gov/portal//portal/sites/default/files/pdf/FTHB-Education-and-Counseling-Demonstration.pdf).
