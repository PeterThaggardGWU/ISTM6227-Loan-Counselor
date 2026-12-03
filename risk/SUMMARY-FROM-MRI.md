# Phase 6 summary: origination-time model for Mortgage Readiness Navigator

2026-11-29. SPEC §15. Step 4 of §15.9: **stop for review; Thaggard picks the variant (H = 24 already
adopted, D-053).** Details: `reports/phase6/INVENTORY.md` (step 1), `reports/phase6_h24/MODELS.md`
(step 3, validation only), `reports/phase6_h24/REPORT.md` (this step: test and stress sets).

## The model

For a purchase loan to a principal residence that hasn't been made yet: the probability of D90+ or a
foreclosure-track exit within the first 24 months of payments. Paying off early counts as a good
outcome (label 0). LightGBM, trained on 2010–2014 originations, with FICO, DTI, LTV and CLTV constrained so a
better profile never scores worse. Platt-calibrated on 2017–18 originations. Tiers: low < 0.5% ≤ moderate < 2% ≤ elevated.

## Results for the proposed variant (2: borrower profile + market conditions)

| | validation (2017–18) | **test (2022–24 windows)** | crisis (2005–08) | COVID (2018–21) |
|---|---:|---:|---:|---:|
| ROC-AUC | 0.827 | **0.798** | 0.832 | 0.756 |
| PR-AUC (÷ event rate) | 0.045 (5.0×) | **0.055 (3.7×)** | 0.116 (4.8×) | 0.091 (2.9×) |
| event rate, observed | 0.91% | **1.50%** | 2.44% | 3.13% |
| mean predicted | 0.91% | **0.88%** | 1.47% | 0.83% |
| tiers low / moderate / elevated: event rate | 0.19 / 1.05 / 3.98% | **0.37 / 2.02 / 5.68%** | 0.39 / 2.18 / 8.32% | 1.20 / 4.53 / 10.09% |
| share of loans in elevated | 12% | **12%** | 20% | 11% |

1. **Ranking holds up out of time.** On test the elevated tier defaults at 15× the rate of the low tier, and the top decile at
   100× the bottom decile.
2. **The level does not hold up.** For 2022–24 originations, risk was ~1.7× what the model, calibrated on 2017–18, predicts.
   The gap is a near-constant odds factor across the score range: an intercept shift, not a shape
   problem. The market inputs capture part of it, but not most.
3. **Monotone constraints are free:** ±0.002 PR-AUC on every set with no consistent sign. Without them,
   almost every profile had a point where a worse profile scored better.
4. **LightGBM beats the logistic benchmark everywhere** (test +0.003 PR-AUC, +0.008 ROC-AUC; crisis +0.016 PR-AUC).
5. **Exits as 0 vs dropped:** about the same ranking. Keep exits as 0, which is the question MRN asks.

## Decision 1: feature variant

| Variant | test PR-AUC | crisis PR-AUC | COVID PR-AUC | test level (pred ÷ obs) | MRN must ask for |
|---|---:|---:|---:|---:|---|
| 1 base | **0.0558** | 0.1050 | 0.0896 | 0.51 | borrower profile |
| **2 + market** | 0.0547 | 0.1159 | 0.0909 | **0.59** | borrower profile (market data from MRI's feeds) |
| 3 + note rate | 0.0543 | **0.1263** | **0.0955** | 0.54 | profile + a rate quote |

**Recommendation: variant 2.** It is 2% behind variant 1 on test ranking, but 10% ahead in the crisis vintages,
with the best level on test, and its probability moves with market conditions, which is what MRN needs
when it scores borrowers today. Variant 3's note rate helps only in the stress periods (not on test: −0.0004,
not significant), so it doesn't justify asking borrowers for a rate quote. Variant 1 is the fallback if MRN
can't refresh market inputs (`external_latest.json` covers this, §15.8).

## Decision 2: the probability level in the export

The reported metrics stay exactly as above, with calibration from validation. The question is what MRN shows.

- **A. Ship the validation calibration as is.** Probabilities are honest about 2017–18 and ~40% low for
  recent vintages. MRN leads with the tier and relative wording ("about twice the typical risk").
- **B. (recommended) Re-fit only the Platt intercept on the most recent complete vintages (the test
  originations) after this evaluation is frozen.** The slope and the model stay fixed. Checked within the test
  years: a shift fitted on 2021–22 originations (odds ×1.82) predicts 1.40% for 2023–24 against 1.24%
  observed (unshifted: 0.78%). On all test vintages the shift is ×1.74. With the same 0.5% / 2% cut-offs the
  tiers become 41% / 37% / 21% of recent borrowers at 0.23% / 1.22% / 4.43%. The export's `metadata.json`
  would state this plainly, and there would be no held-out check of the shifted level beyond the year-split above.
- **C. Refit the model on later vintages.** Train and validation would have to move past the COVID gap, which leaves only the
  test years. Not recommended now; a candidate for docs/LATER_EXPERIMENTS.md.

Whichever you choose, the tier cut-offs (0.5% / 2%) apply to the probability MRN shows. Under B, more of
today's borrowers land in moderate and elevated, which reflects the riskier 2022–24 experience.

## Decision 3: confirm the rest of D-055

Monotone constraints on (adopted). Platt rather than isotonic: isotonic is worse on PR-AUC everywhere and on
the crisis level. Tiers at fixed probabilities 0.5% / 2%. Non-event exits labelled 0.

## Decisions taken (2026-11-29, D-057)

Variant 2; option B (Platt slope from validation, intercept re-fitted on the test vintages: odds ×1.742); D-055 confirmed.

## Step 5: export bundle (D-058)

`conda run -n capstone python scripts/run_pipeline.py --config config/experiment/phase6_h24.yaml` runs
labels → features → train → evaluate → export in ~2 minutes and writes `artifacts/phase6_h24/export/`:
`model.txt`, `feature_spec.json`, `calibration.json`, `tiers.json`, `reason_codes.json`, `external_latest.json`,
`golden_cases.csv` (56 rows), `metadata.json`, and `score_reference.py`, a reference scorer that needs only numpy and
lightgbm. MRN checks a copy of the bundle with `python score_reference.py --check`.

With the exported calibration, the test-period borrowers split 41% / 37% / 21% into low / moderate /
elevated, with event rates 0.23% / 1.22% / 4.43%.

**Know before using it:** today's 30-year rate (7.34%, 2026-10) is above every rate the model trained on
(3.35–5.10%, 2010–14 originations), and a tree model treats it as 5.10%. So the model can't express
"rates are higher now" beyond what the re-fitted intercept absorbs on average. `metadata.json`
(`out_of_training_range_today`) lists such inputs. A later experiment could train on post-2022 vintages once more
complete windows exist (candidate for docs/LATER_EXPERIMENTS.md).

The H = 12 / 36 comparison runs were not made (H = 24 adopted at step 1).
