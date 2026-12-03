# Policy

Cites the Fannie Mae guideline passages that apply to a borrower's situation, so the
Explainer can quote them and the Critic can check them. Runs as an HTTP service on
port 8002; the Orchestrator's Policy agent (`orchestrator/navigator/agents/policy.py`)
calls it when `POLICY_URL` is set.

**Indexed:** the Fannie Mae Selling Guide (November 4, 2026) and Servicing Guide
(October 14, 2026): 728 topics, 3,907 passages (index: 3.8 MB). Regulation B and HMDA rules are not
indexed yet (see [Adding a source](#adding-a-source)).

## How it works

```
build time (once, on any machine)               query time (the service)
──────────────────────────────────               ──────────────────────────────────────────
sources/*.pdf                                    POST /cite  {ltv_pct: 85, property_type: ...}
  │ pypdfium2: text + bookmarks                    │ case rules decide which topics apply
  ▼                                                │   (LTV > 80 → mortgage insurance, ...)
topics  "B3-6-02, Debt-to-Income Ratios"           ▼
  │ paragraphs, ~1,200-char passages             verbatim excerpt (≤ 600 chars) from each
  ▼                                                topic, with its ID, title and guide
index/  chunks.jsonl.gz  (text, BM25 rebuilt       │
        vectors.npy       at load)                 ▼
        manifest.json    (sources, hashes,       {citations: [{source, section, excerpt, why}]}
                          model, settings)
                                                 POST /search  {query: "can I get rid of PMI?"}
                                                   hybrid: BM25 + embeddings, fused by rank
```

- **Topics come from the PDFs' bookmarks.** Each guide bookmarks every topic as
  `<ID>, <Title> (<date>)`, so every passage carries an exact, checkable citation such as
  `B3-6-02, Debt-to-Income Ratios`. Page headers, footnote marks, each topic's
  introduction boilerplate and its "Recent Related Announcements" table are dropped.
- **Hybrid retrieval.** BM25 (keywords; also matches topic IDs and exact terms) and
  embeddings from `BAAI/bge-small-en-v1.5` (meaning; catches paraphrases), fused by
  weighted reciprocal rank (embeddings weight 1.0, BM25 0.5). A small glossary maps
  borrower words the guides never use ("PMI", "DTI", "lose my job") to the guides'
  terms. A topic ID in a query puts that topic first.
- **Code decides what applies, not an LLM.** `policyrag/situations.py` holds nine rules:
  mortgage insurance (LTV > 80), when mortgage insurance ends (LTV > 80, Servicing
  Guide), condo project review, PUD project rules, maximum DTI (DTI > 45),
  homeownership education (first-time buyer), reserves (cash after the down payment
  under 3% of the price), subordinate financing (CLTV above LTV) and hardship options
  (DTI > 45, Servicing Guide). The first five distinct topics in that order are cited.
  Each rule names its topics and an anchor: the verbatim phrases where its excerpt
  starts and ends. If a new edition of a guide drops an anchor phrase, the rule picks
  the passage closest to its query by embedding similarity instead, and the opt-in
  test below fails so someone updates the anchor.
- **FHA:** no citations, with a note that FHA follows HUD's rules (not indexed).

## Retrieval accuracy

`python evaluate.py` scores free-text search on `eval/gold.jsonl` (30 questions, half in
the guides' wording, half in a borrower's) and `eval/holdout.jsonl` (15 questions
written after the settings were chosen). hit@5 = an expected topic is in the top 5.

| Set | Mode | hit@1 | hit@5 | MRR |
|---|---|---|---|---|
| gold (30) | BM25 | 0.50 | 0.83 | 0.63 |
| gold (30) | embeddings | 0.77 | 0.97 | 0.84 |
| gold (30) | hybrid | 0.67 | 0.97 | 0.79 |
| holdout (15) | BM25 | 0.33 | 0.67 | 0.47 |
| holdout (15) | embeddings | 0.60 | 0.73 | 0.66 |
| holdout (15) | hybrid | 0.33 | 0.80 | 0.52 |

Embeddings carry borrower-worded questions; BM25 alone misses many of them. Hybrid
matches or beats embeddings on hit@5 but ranks the right topic first less often: on
paraphrases, BM25 sometimes pulls a keyword-heavy neighbour above it. Hybrid stays the default because
it also handles exact terms and topic IDs, which embeddings miss. The glossary was written
with the gold set in view, so the holdout numbers are the honest ones; both sets are small.
The case rules don't depend on these rankings: they cite fixed topics and anchored passages.

## Run it

Python 3.12, from this folder (Git Bash on Windows; on macOS/Linux use `.venv/bin/python`):

```bash
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.in
.venv/Scripts/python fetch_model.py      # once per machine: ~65 MB into models/ (needs internet)
.venv/Scripts/python main.py             # http://localhost:8002/health
```

`/health` reports `"mode": "hybrid"`. Without `fetch_model.py` the service still runs,
in `"mode": "bm25"`, and `mode_reason` says why. Set `POLICY_URL=http://localhost:8002`
in `orchestrator/.env` (`.env.example` has it).

| Endpoint | Body | Returns |
|---|---|---|
| `GET /health` | — | mode, chunk count, build time, embedding model, each source's file, pages, topics and SHA-256 |
| `POST /cite` | `Situation`: `ltv_pct`, `purchase_price` (required); `cltv_pct`, `dti_pct`, `property_type`, `fannie_property_type`, `first_time_buyer`, `loan_type`, `cash_after_down_payment`, `units` | up to 5 citations: `source`, `section`, `excerpt`, `why`, `rule`, `page`, `date`; `rules_matched`; `note` |
| `POST /search` | `query`, `k` (≤ 20), `sources` (e.g. `["servicing"]`) | ranked passages with excerpts and each ranking's position |

## Deploying to another machine

Nothing in the index depends on this machine: no absolute paths, no database, no
pickles. The index is committed, so the target machine never parses the PDFs.

1. Clone the repo (it includes `policy/index/`, 3.8 MB).
2. Create the venv and install `requirements.in` (above).
3. Run `python fetch_model.py` once, with internet access. For a machine with no
   internet, copy the `models/` folder from a machine that ran it.
4. `python main.py`. No network is used from here on: the model loads with
   `local_files_only` and `HF_HUB_OFFLINE=1`.

Settings (environment variables, all optional): `POLICY_PORT` (8002), `POLICY_HOST`
(127.0.0.1), `POLICY_INDEX` (`index/`), `POLICY_MODELS` (`models/`),
`POLICY_EMBED_MODEL` (`BAAI/bge-small-en-v1.5`; changing it means rebuilding the index).

## Rebuilding the index

Only when a source changes or is added, or after changing the chunking or the model:

```bash
.venv/Scripts/python build_index.py           # ~2 minutes on a laptop CPU
.venv/Scripts/python evaluate.py --misses     # check retrieval didn't get worse
RUN_POLICY_INDEX=1 .venv/Scripts/python -m pytest -k real   # every rule's anchor still found
```

Rebuilding from the same PDFs gives byte-identical `chunks.jsonl.gz`. The manifest
records each source's SHA-256, so `/health` shows exactly which editions are indexed.
`build_index.py --no-embed` writes a BM25-only index without the model.

### Adding a source

Put the file in `sources/`, add an entry to `sources.json`, rebuild. A Fannie Mae guide
PDF (`"kind": "fannie_guide_pdf"`) needs no code. Another shape (Regulation B or HMDA
rules from eCFR, for example) needs an extractor in `policyrag/extract.py` that returns
topics with an ID, title and text; the rest of the pipeline is unchanged. To cite it from
a case, add a rule in `policyrag/situations.py`.

## Tests

```bash
.venv/Scripts/python -m pytest                       # offline: fixture index, fake embedder
RUN_POLICY_INDEX=1 .venv/Scripts/python -m pytest    # also the real index and model
```

The default run uses a 12-passage fixture index and a fake embedder: no PDFs, no model,
no network.

## Files

| Path | What it is |
|---|---|
| `sources/`, `sources.json` | The guides, and the list of documents to index |
| `build_index.py`, `fetch_model.py`, `evaluate.py` | Build the index, download the model, score retrieval |
| `main.py` | The service |
| `policyrag/extract.py` | PDF → topics → passages |
| `policyrag/store.py` | Index files, BM25 + embeddings, hybrid search |
| `policyrag/situations.py` | Case rules → citations |
| `policyrag/text.py`, `bm25.py`, `embed.py` | Tokenizer, glossary and excerpts; BM25; the embedding model |
| `index/` | The built index (committed) |
| `models/` | The embedding model (gitignored; `fetch_model.py`) |
| `eval/` | Gold and holdout questions |
