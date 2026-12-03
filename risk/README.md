# Risk service

Estimates how likely a **new conventional purchase loan** is to become seriously
delinquent (90+ days, or a foreclosure-track exit) **within its first 24 monthly
payments**, for a borrower who hasn't taken out the loan yet.

The model was trained in the MRI project (WSL) as its Phase 6; see
[`MRI_SPEC_PHASE6.md`](MRI_SPEC_PHASE6.md) and [`SUMMARY-FROM-MRI.md`](SUMMARY-FROM-MRI.md).
MRI exports a self-contained bundle; this folder serves it.

| Path | What it is |
|---|---|
| `model_bundle/` | the bundle exported by MRI (`phase6_h24`): model, input spec, calibration, tiers, reason codes, latest market data, 56 golden cases, metadata, and `score_reference.py`. **Replace it as a whole, never file by file.** |
| `main.py` | FastAPI service: `/health`, `/score`, `/docs` (port 8001) |
| `mcp_server/server.py` | MCP server with two tools, for Claude Desktop or an LLM agent |
| `tests/` | 61 tests, including every golden case scored through the API |

Scoring is done by the bundle's own `score_reference.py`, so the service's scores
are MRI's scores. `main.py` adds the HTTP interface, fills in market data from the
bundle, and adds warnings.

## Setup and run (Windows, Git Bash)

```bash
cd risk
py -3.12 -m venv .venv               # the model was trained under Python 3.12
source .venv/Scripts/activate
pip install -r requirements.in
python model_bundle/score_reference.py --check   # expect: mismatches 0, SHAP additivity True
python -m pytest                     # 61 tests
python main.py                       # http://localhost:8001/docs
```

`lightgbm` must stay at the version in `model_bundle/metadata.json` (4.7.0).

## The model in one paragraph

LightGBM on Fannie Mae purchase loans for a primary residence, trained on 2010–14
originations. Inputs: credit score, back-end DTI, LTV, CLTV, loan amount, number
of borrowers and units, term, property type, first-time buyer, state, plus four
market figures (30-year rate, state unemployment and its 12-month change, state
house-price trend). On 2022–24 loans it ranks well (ROC-AUC 0.80; the elevated tier
defaults about 15 times as often as the low tier). Tiers: **low** under 0.5%,
**moderate** 0.5–2%, **elevated** from 2%. Better credit, lower DTI and lower LTV
never raise the score (monotone constraints).

## Using it correctly

- **DTI is the back-end ratio:** all monthly debts *including* the full new housing
  payment (principal, interest, property tax, insurance, mortgage insurance, HOA),
  divided by gross monthly income. The Orchestrator computes it in
  `mrn_shared.derive`.
- **Property type** uses Fannie Mae codes: `SF`, `PU` (planned unit development),
  `CO` (condo), `CP`, `MH`. A townhouse is `PU` or `CO` depending on ownership.
- **Lead with the tier, not the percentage.** Today's 30-year rate (7.34%) is above
  every rate in the training years (3.35–5.10%), so the model treats it as 5.10%;
  the service returns a warning whenever an input is outside the training range.
- **Market data goes stale.** `/health` shows its dates. To refresh: in MRI, run
  `scripts/fetch_external.py`, then
  `run_pipeline.py --config config/experiment/phase6_h24.yaml --from-stage export`,
  and copy the whole `artifacts/phase6_h24/export/` folder over `model_bundle/`.
- **Scope:** conventional purchase loans for a principal residence, 1–4 units.
  FHA requests return `assessed: false`.

## Claude Desktop (MCP)

```json
"mrn-risk": {
  "command": "C:/path/to/ISTM6227-Loan-Counselor/risk/.venv/Scripts/python.exe",
  "args": ["C:/path/to/ISTM6227-Loan-Counselor/risk/mcp_server/server.py"],
  "env": {"RISK_SERVICE_URL": "http://localhost:8001"}
}
```

Tools: `assess_early_delinquency_risk`, `check_risk_service_health`.
