# Policy: working rules

Read `SPEC-IMPROVED-MODEL.md` first. It is the plan; `README.md` describes the code as it was before the plan.

## How to work
- Do **one step** of Section 10 per session, then stop. Run the tests, summarize what changed and what you measured,
  and wait for a decision. Don't start the next step.
- Work in `policy/`. Don't change other folders without asking.
- Commit on the current branch when the owner agrees. Don't push or merge.
- If the spec is wrong or unclear, say so and propose a change to it. Don't work around it silently.
- Report results as they are, including ones that got worse. Never choose settings with `eval/check.jsonl`.

## Never add
- `PyMuPDF`/`fitz`, `chromadb`, or anything under AGPL or GPL.
- Qwen or BAAI (`bge-*`) models. The bge already here stays only as the baseline.
- `trust_remote_code=True`, pickle files, or network calls when the service runs.
- Anything that isn't from the two public PDFs in `sources/`.

## Must keep working
- `POST /cite` and its existing fields. The orchestrator uses them.
- All existing tests, unedited. New passage fields need defaults.
- Fallback: with a model missing, the service still answers and says which mode it is in.

## Commands (from `policy/`, environment active)
```bash
python -m pytest                       # offline, about a second: 28 pass, 1 skipped
RUN_POLICY_INDEX=1 python -m pytest    # also the real index and model
python fetch_model.py                  # once per machine: baseline model
python build_index.py --out /tmp/idx   # rebuild; without --out it replaces index/
python evaluate.py                     # retrieval scores
```
Model work runs on the Omen under WSL2 (RTX 5090, conda). The service must also run on a CPU, on Windows and Linux.
