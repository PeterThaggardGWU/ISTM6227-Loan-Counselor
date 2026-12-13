# Mortgage Readiness Navigator

A multi-agent assistant that helps first-time homebuyers and their housing
counselors answer two questions before anyone applies for a mortgage:
**Can this borrower get approved?** and **Can they sustain the payments?**

An Orchestrator agent runs a loop with the borrower. Intake interviews the
borrower and builds a structured profile. Lender Match, Risk and Policy then
work in parallel, and an Explainer writes a plain-English report that a
Critic checks before anyone sees it. The borrower can then play "what-if"
(more down payment, a paid-off car loan, a different county); the
Orchestrator reruns only the agents each change affects and reports what
moved. The loop ends when the borrower is done, with a counselor signing off
on the final report.

ISTM 6227, Fall 2026 · Peter Thaggard, Kushi Khandoji, Kritika Berry,
Alekya Kowta

---

## Components

| Folder | What it is | Status |
|---|---|---|
| [`lender_match/`](lender_match/README.md) | HMDA-trained lender-recommendation service and its MCP server, formerly **Loan Arranger** | Working |
| [`orchestrator/`](orchestrator/README.md) | The Orchestrator loop (LangGraph) and its agents: Intake, Explainer, Critic, the borrower and counselor steps, and the action plan; it calls Lender Match, Risk and Policy | Loop, escalation and stopping rules done; LLM agents with rule-based fallbacks; calls the real Lender Match, Risk and Policy services |
| [`shared/`](shared/README.md) | The borrower-profile and case-file schema, plus the full housing-payment and DTI math, that every component uses | Draft v0.2 |
| [`risk/`](risk/README.md) | Early-delinquency risk for a new conventional loan (model trained in the MRI project), as a service and MCP server | Working |
| [`policy/`](policy/README.md) | Cited guideline passages (hybrid BM25 + embedding retrieval) over the Fannie Mae Selling and Servicing Guides, as a service | Working; Regulation B and HMDA not indexed yet |
| `docs/` | Proposal and design documents | — |

What is built and what is left: [`STATUS.md`](STATUS.md).

## One virtual environment per program

Each component that runs as its own program has its own virtual
environment and its own `requirements.txt` inside its folder:

- Python: 3.11 for `lender_match/` (its tested environment), 3.12 for the
  Orchestrator, Risk and Policy.
- `lender_match/.venv` holds PyTorch, LightGBM 4.6.0 and scikit-learn 1.8.0.
  The pickled models load reliably only with these exact versions.
- `risk/.venv` pins LightGBM 4.7.0, the version the MRI model was saved with.
- `policy/.venv` holds the PDF reader and a small embedding model that runs on
  ONNX Runtime (no PyTorch).
- `orchestrator/.venv` holds the agent framework and the LLM SDK, which
  every agent shares because they all run in the Orchestrator's process.

The components talk to each other over MCP and HTTP, not Python imports, so
separate environments cost nothing. `shared/` will be installed into each
environment with `pip install -e ../shared`. Never commit a `.venv` folder.

## Try it out

This gets the Orchestrator running on your machine in about 15 minutes. By
default it needs **no API key and no other services**: agents that aren't
connected use stand-ins, and every report says which ones those are.

### What you need

- **Git**, and on Windows **Git Bash** (comes with Git for Windows). The commands
  below are for Git Bash; macOS/Linux differences are noted.
- **Python 3.12** (and 3.11 only if you also want to run Lender Match). On
  Windows, the python.org installer includes the `py` launcher used below; run
  `py -0` to list the versions you have.

**Shortcut:** after cloning, `bash install-venvs.sh` (from the repo folder, in Git Bash or
macOS/Linux bash) does steps 1 and 4's setup for all four components: it creates each
venv with the right Python, installs its requirements, downloads Policy's embedding model
and creates `orchestrator/.env` from `.env.example` (the team's settings), then asks for
your Claude API key (Enter alone skips it; Claude then stays off). It's safe to run again after a pull;
`bash install-venvs.sh --help` lists the options. Then `bash start-all.sh` starts Lender Match,
Risk, Policy and the chat app together (Ctrl+C stops them). The manual steps follow.

### 1. Clone and set up the Orchestrator

```bash
git clone https://github.com/PeterThaggardGWU/ISTM6227-Loan-Counselor.git
cd ISTM6227-Loan-Counselor/orchestrator

py -3.12 -m venv .venv               # macOS/Linux: python3.12 -m venv .venv
source .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
python --version                     # should say Python 3.12.x
pip install -r requirements.txt      # also installs ../shared and the Orchestrator in editable mode
cp .env.example .env
```

Run `pip install` from inside `orchestrator/`: two lines in `requirements.txt`
point to `../shared` and `.`.

### 2. Run it

From `orchestrator/`, with the venv active (your prompt starts with `(.venv)`):

| To do this | Run |
|---|---|
| Run the tests (no API calls) | `python -m pytest` |
| Run a full session in the terminal: a baseline report, a what-if (20% down, car loan paid off), then stop | `python scripts/demo.py` (`--list` for the 10 personas, `--persona fha` to run one) |
| Run sessions in the browser: the demo app (below) | `streamlit run app/streamlit_app.py`, then open <http://localhost:8501> |
| Evaluate every persona and write a results table | `python scripts/evaluate.py` (`--live` for the running services) |
| Open the graph in LangGraph Studio and step through it (needs a free LangSmith account; guide: `orchestrator/docs/studio-demo.md`) | `langgraph dev` |
| Draw the graph as a picture (`docs/graph.png`) | `python scripts/draw_graph.py` |

#### Run the demo app

1. Optional, for live models: start Lender Match (port 8000), Risk (8001) and Policy
   (8002), each from its own folder and venv. The sidebar shows each as "live model" or
   "stand-in"; **Recheck services** after starting one.
2. `streamlit run app/streamlit_app.py` from `orchestrator/`.
3. On **Start**, pick a persona (or enter your own numbers) and click **Start session**.
   The **Borrower** tab has the report, "How it was checked", the suggested
   changes and the what-if form; the **Counselor** tab has reviews and sign-off; the
   **Case file** tab has every scenario (open any one's report) and Claude's token use; the
   **Graph** tab outlines what ran last.
4. Optional: with `ANTHROPIC_API_KEY` set (step 3 below), **Use Claude** in the sidebar
   starts on (unless `NAVIGATOR_LLM=off`); use it to type in plain English and have Claude write the explanation; pick the model
   there (Haiku is cheapest).
5. To show "not assessed": stop a service, switch off **Use stand-ins for services that
   aren't running**, and start a session.

In Studio, the graph pauses at `await_borrower` with the report. Resume it with
a reply such as
`{"action": "what_if", "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}}`
or `{"action": "done"}`.

### 3. Optional: turn on Claude

This spends API credit, billed to the Claude Console organization that issued the key.
You don't need a key for anything else: the tests, `demo.py` and the Streamlit app all
run without one (the app's **Use Claude** switch stays off until a key is set). Only the Orchestrator uses the key; Lender Match, Risk and Policy run
their models locally.

1. Create an API key in your Claude Console (platform.claude.com → Settings →
   API keys) and put it in `orchestrator/.env` as `ANTHROPIC_API_KEY=...`.
2. With a key in `.env`, the LLM is on automatically (`NAVIGATOR_LLM=auto`): Claude
   reads free-text answers in Intake, writes the report's explanation, reviews it as
   the Critic, and drafts the action plan. Every step falls back to rules if a call
   fails. Set `NAVIGATOR_LLM=off` to go back to the rule-based version.

| To do this | Run |
|---|---|
| A full session with Claude | `python scripts/demo.py` |
| One real session; prints the report and how the Critic judged it | `RUN_LIVE_LLM=1 python -m pytest -k live -s` |

`.env.example` sets `EXPLAINER_MODEL=claude-haiku-5-5` to keep development cheap;
clear it to use `LLM_MODEL` (`claude-opus-5-5`) for evaluation runs. In PowerShell,
set variables first: `$env:RUN_LIVE_LLM="1"; python -m pytest -k live -s`.

**Keys: one per person, never in Git**

- Each team member has their own `orchestrator/.env` with their own key. Create it
  with `cp .env.example .env`, so the other settings (`ASSUMED_RATE_PCT`, the service
  URLs) match everyone else's, then add the key.
- `.gitignore` keeps `orchestrator/.env` out of Git. Never force it in with
  `git add -f`, and don't paste a key into chat, email or a screenshot. If a key
  leaks, revoke it in the Console and create a new one.
- A key is billed to the Console organization that issued it. For one bill, one
  person creates a team organization in the Console and invites the others; each
  member still creates their own key there, so any one key can be revoked without
  affecting the rest.

### 4. Optional: use the real Lender Match, Risk and Policy services

Each runs in its own terminal window, with its own virtual environment.

**Lender Match** (Python 3.11, port 8000):

```bash
cd ISTM6227-Loan-Counselor/lender_match
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # macOS/Linux: .venv/bin/python
.venv/Scripts/python main.py
```

**Risk** (Python 3.12, port 8001):

```bash
cd ISTM6227-Loan-Counselor/risk
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.in
.venv/Scripts/python main.py
```

**Policy** (Python 3.12, port 8002). The guideline index is in the repo; the
embedding model is downloaded once per machine (about 65 MB) by `fetch_model.py`:

```bash
cd ISTM6227-Loan-Counselor/policy
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.in
.venv/Scripts/python fetch_model.py      # once per machine, needs internet
.venv/Scripts/python main.py
```

Leave the windows running. `orchestrator/.env` already points to them
(`LENDER_MATCH_URL=http://localhost:8000`, `RISK_URL=http://localhost:8001`,
`POLICY_URL=http://localhost:8002`), so the next `python scripts/demo.py` uses the
real models and real guideline citations. Check each service at
<http://localhost:8000/health>, <http://localhost:8001/health> and
<http://localhost:8002/health>.

### Troubleshooting

| Problem | Fix |
|---|---|
| `python --version` shows the wrong version | Create the venv with `py -3.12` (or `py -3.11` for Lender Match), not plain `python` |
| In Git Bash, the Lender Match venv's Python is only found inside `lender_match/` | A Python 3.11 bug in the Git Bash activate script. Call `.venv/Scripts/python` directly, as above, or see the fix in `lender_match/README.md` |
| Windows: "DLL load failed … An Application Control policy has blocked this file" | Windows security (e.g. Smart App Control) is blocking a newly downloaded package file. Check Event Viewer → Applications and Services Logs → Microsoft → Windows → CodeIntegrity → Operational to see what blocked it |
| The report says "stand-in" for Lender Match or Risk, or cites "(stand-in)" guidelines | That service isn't running or its URL isn't set in `.env`; see step 4 |
| Policy `/health` says `"mode": "bm25"` | The embedding model isn't in `policy/models/`: run `python fetch_model.py` in `policy/` once. Search still works, keyword-only |
| `generated_by=template` with a `fallback_reason` | The Claude call failed; the reason says why (missing key, model name, API error) |

Each component's own README has more detail:
[`orchestrator/`](orchestrator/README.md), [`lender_match/`](lender_match/README.md),
[`risk/`](risk/README.md), [`policy/`](policy/README.md), [`shared/`](shared/README.md).

## Large files

Raw data and large intermediate files stay out of Git; see `.gitignore`.
Each component's README explains how to download or rebuild what it needs.
Every pattern in `.gitignore` that contains a `/` is matched from the
repository root, so a new component's ignore rules must start with its
folder name (for example, `risk/data/*`).
