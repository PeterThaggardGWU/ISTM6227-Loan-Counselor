
---

## 15. Phase 6 — Origination-time model for Mortgage Readiness Navigator

Added 2026-11-29. Read §1–§14 first: everything there still holds unless this section says otherwise. Phase 6 adds a **second, separate model**. It does not change Phases 0–5, their configs or their artifacts. Add "Phase 6 — origination-time model for MRN (§15)" to the phase list in §11, update the "Current phase" note in CLAUDE.md, and number new decisions from D-050.

### 15.1 Why
Mortgage Readiness Navigator (MRN) is an ISTM 6227 group project: a multi-agent assistant that helps a prospective first-time homebuyer *before* they apply for a mortgage. Its Risk agent needs one answer: **for a loan that has not been made yet, how likely is it to become seriously delinquent in its first H months?**

MRI's existing models can't answer that. They score loans already being repaid (§5.3: current, `min_seasoning: 6`, quarterly observation months), and the production model (`phase3_h12`) depends on families B, C, D and E, which need a repayment history. Phase 6 reuses MRI's machinery (schema, label logic, splits, LightGBM, reason codes) to train an origination-time model instead.

§1's thesis ("flag loans early, well over the horizon") does not apply to this model. It scores at origination, so there is no "already sliding" zone and no blackout gap.

### 15.2 Population
- **One row per loan: its entry row**, the loan's first reporting month in the panel.
- Loan purpose = purchase; occupancy = principal residence; 1–4 units; all property types. MRN's borrowers are buying a home to live in.
- Exclude loans whose entry row has `loan_age > max_entry_age` (default 6; confirm in step 1) or `dlq_status > 0`: their early history is not observable.
- Portfolio loans (§6) stay excluded, as in every experiment.
- Record how many loans each filter removes.

Fannie Mae data is conventional only, which matches MRN's scope (FHA is out of scope for its Risk agent).

### 15.3 Label
Event = the primary event of §5.4 (D90+ or a foreclosure-track exit) at any month with `loan_age <= H`. The window is counted from the first payment, using `loan_age`, not from the entry month.

- **label = 1:** the event occurs at `loan_age` 1 … H.
- **label = 0:** no event through `loan_age = H`, **or the loan exited without the event before H** (prepaid, refinanced, repurchased, …). This departs from §5.5, which drops such rows. At origination, "paid off without trouble" is a good outcome, and dropping prepayments would remove the 2012–13 and 2020–21 refinance waves non-randomly. Report how many rows this covers. As an experiment, also train with them dropped (the §5.5 rule) and compare.
- **Dropped:** the data ends before `loan_age = H` with no event (true right-censoring).
- **No gap:** G = 0.
- **Horizons:** H ∈ {12, 24, 36}; default **H = 24**. Choose after the event-rate study.
- **COVID:** D-042 applies. No train, validation or test label window may touch 2020-04 … 2021-12; vintages whose window does go to a COVID stress set.
- **Strict event (§5.4):** report event rates only.

Reuse `labels.py` (`event_predicate`, the status constants). Add the origination observation rule beside `observations_sql`, not inside it.

### 15.4 Features: only what a prospective borrower can supply
Every feature must be something MRN can supply for a loan not yet made, at scoring time, from the borrower's answers or public data.

**From family A (`origination.py`):**
- Keep: `fico_min`, `dti`, `orig_ltv`, `orig_cltv`, `log_orig_upb`, `num_borrowers`, `num_units`, `property_type`, `first_time_buyer`, `state`.
- Add: `orig_term` (MRN asks for the loan term).
- Drop: `channel` (a borrower doesn't know it yet), `orig_year` (meaningless for a loan made today), and `loan_purpose` and `occupancy` (constant after the §15.2 filters). Don't add `mi_pct`, seller or servicer fields, for the same reason as `channel`.

**Rate and market variants.** MRN will not know the borrower's actual note rate, only a market estimate. Train these variants, all else equal, and report the lift of each (ablation on the validation set only):
1. **base:** the family A list above, no rate fields;
2. **+ market:** base plus conditions at origination: PMMS 30-year rate, state unemployment rate and its 12-month change (family G-state, same lag rules), and the state HPI change over the prior 12 months (family E's HPI series);
3. **+ note rate:** variant 2 plus `orig_rate` and `orig_rate − PMMS`, the borrower's risk-priced spread.

Default preference: variant 2, unless variant 3 lifts PR-AUC materially; MRN would then have to ask the borrower for a rate quote. Record the choice as a decision.

**Leakage (§5.6) applies.** Features read only the entry row and external data as of the origination month, with the publication lags MRI already uses. Add the §5.6 toy-loan test for the new rule.

### 15.5 Model
- **Models:** the logistic benchmark (§8.1) and LightGBM (§8.2), with the same training conventions: negative down-sampling with case weights, early stopping on validation.
- **Monotone constraints in LightGBM:** the score is non-increasing in `fico_min` and non-decreasing in `dti`, `orig_ltv` and `orig_cltv`. MRN's "what-if" game lets a borrower raise the down payment or pay off debt, and a model that rewards a worse profile would destroy trust. Add a test: on a grid of synthetic profiles, raising FICO or lowering DTI or LTV never raises the score. Report what the constraints cost in metrics compared with an unconstrained model.
- **Calibration:** MRN shows probabilities, so they must be calibrated. Report reliability and Brier score. Add post-hoc calibration (isotonic or Platt, fitted on validation) only if needed, and export it.
- **Tiers:** propose cut-offs for low / moderate / elevated on validation (for example, relative to the base rate), and report the test event rate in each tier.

### 15.6 Evaluation
Use `evaluate.py` where it fits. §9.2's top-K outreach metrics and lead-time distribution don't apply to this model. Report instead:
- ROC-AUC, PR-AUC (and PR-AUC ÷ event rate), Brier score, reliability curve;
- event rate and lift by score decile and by tier;
- the same on two stress sets: crisis vintages (originations 2005–2008) and COVID vintages;
- the feature-variant ablation (§15.4) and the cost of the monotone constraints (§15.5).

Write `reports/phase6/SUMMARY.md`, plus a `REPORT.md` per experiment.

### 15.7 Splits
By origination month, never random; no loan in more than one set. Suggested starting point:
- train on post-crisis vintages (about 2010–2016 originations);
- validate on later vintages;
- test on vintages whose H-month window starts after 2021-12. For H = 24, that means originations from 2022-01 to data end − 24.

Apply D-042's embargo and COVID rules. Propose exact boundaries after the event-rate study.

### 15.8 Export for MRN — the interface contract
MRN's Risk service lives in a different repository, on Windows, in its own virtual environment. It can't import `mri` or read the panel. For each adopted experiment, export one self-contained bundle to `artifacts/<experiment>/export/`:

| File | Contents |
|---|---|
| `model.txt` | the LightGBM booster in `save_model` text format. Not a pickle: `model.pkl` needs the `mri` package and exact library versions to load |
| `feature_spec.json` | the feature names in the exact order the booster expects. For each feature: its type; its transform from raw inputs (e.g. `log_orig_upb = ln(orig_upb)`, `fico_min = min(borrower, co-borrower)`); categorical levels and their encoding as LightGBM saw them; its monotone constraint; the min and max seen in training |
| `calibration.json` | post-hoc calibration, if any: method and parameters |
| `tiers.json` | tier cut-offs on the final probability, with the test event rate of each tier |
| `reason_codes.json` | feature → borrower-facing group and wording, in the style of D-039, limited to things a borrower can understand or act on |
| `external_latest.json` | the latest value of every external input (PMMS rate; unemployment rate and change by state; HPI change by state) with its as-of month, so MRN can score today's borrowers before it has its own data feeds |
| `golden_cases.csv` | about 50 rows of raw inputs → expected probability (10 decimal places) and tier: held-out test loans plus edge cases, so MRN can check it reproduces scores exactly |
| `metadata.json` | experiment name, H, filters, split windows, metrics, data end, git commit; exact versions of Python, lightgbm, numpy and pandas; and `input_notes` (below) |

`input_notes` must state how MRN has to compute each input to match the training data. In particular: Fannie Mae's DTI is the **back-end** ratio (all monthly debt payments, including the full housing payment, ÷ gross monthly income).

Add `scripts/export_mrn.py --config …`, and a test that loads `model.txt` and `feature_spec.json` **without any `mri` import** and reproduces `golden_cases.csv`.

### 15.9 Steps and acceptance
1. **Inventory and event-rate study.**
   - Show the distribution of entry `loan_age` and the count removed by each §15.2 filter.
   - For H ∈ {12, 24, 36}, by origination year: rows, positives, non-event exits, censored. Repeat for the strict event.
   - Propose `max_entry_age`, H and split boundaries.
   - **Stop for review.**
2. **Labels and features** for the origination rule, with unit tests: an event at loan age 1, at H and at H + 1; a prepayment before H → 0; data ending before H → dropped; an entry age above the maximum → excluded. Also the §15.4 leakage test.
3. **Models:** the benchmark and LightGBM for the three feature variants; the ablation; the monotone constraints and their test; calibration; tiers.
4. **Reports (§15.6). Stop for review.** Thaggard picks the variant and H.
5. **The export bundle (§15.8)** and its reproduction test.

**Done when** one command runs labels → features → train → evaluate → export for the chosen experiment; all tests pass; and the export bundle reproduces the golden cases without `mri` imports.

### 15.10 Out of scope
The MRN Risk service itself (FastAPI and MCP, in MRN's `risk/` folder); Freddie Mac data; FHA and VA loans; refinance and investor loans.
