# SPEC: Improved Policy retrieval for the Fannie Mae Selling and Servicing Guides

**Status:** ready to build, one step at a time (Section 10) · **Written:** December 30, 2026 · **Applies to:** `policy/`

This replaces the Gemini draft in `risk/SPEC-IMPROVED-MODEL.md`, which is unchanged. Section 12
lists what differs and why. Numbers marked *measured* were run against this repo on
December 30, 2026. Numbers marked *proposed* are targets to agree on, not results.

## 1. Goal

Make Policy put the right guide passage **first**, with its tables readable, using components
that can pass Fannie Mae's INFOSEC, APPSEC, Legal and AI risk reviews. Then expose it as an MCP
server for the reference implementation.

"Better" means more accurate. Speed is a limit to stay within, not the goal.

**This build** (Section 10, steps 1-5) produces a working, improved Policy service and MCP server on the home
machine, then a clean copy to move into the Fannie Mae sandbox and connect to the larger proof of concept.
Formal review by Legal, INFOSEC, APPSEC and AI risk comes at least a month later. It does not hold up any step.
The component rules in Section 3 still apply now, because swapping parts out later would mean rebuilding.

**In scope:** table extraction, evaluation set, reranker, embedding model, MCP server, review package.
**Out of scope:** generating answers with an LLM (Policy returns passages; the calling agent
writes), Regulation B, HMDA and HUD/FHA rules, and production hosting at Fannie Mae.

**Fixed constraints** (decided December 30, 2026):

- All training, indexing and model comparison happen on the home RTX 5090. Fannie Mae hardware only **runs** the result.
- What ships must therefore run on a CPU. No GPU is required at Fannie Mae.
- The only source documents are the public guide PDFs. Internal source files are confidential
  and never leave Fannie Mae. Nothing internal goes into the index, training data or evaluation set.

## 2. Where we are

*Measured* with the current index and models, counted by guide and topic. `eval/tune.jsonl` has 73 answerable
questions (the original 45 plus batch 1). `eval/check.jsonl` has 29 (batch 2). Reproduce this table in step 1.

| Set | Search mode | 1st | Top 5 | Top 10 | Top 30 | MRR@10 |
|---|---|---|---|---|---|---|
| tune (73) | Keyword (BM25) | 33 | 54 | 62 | 70 | 0.58 |
| tune (73) | Embeddings (`bge-small-en-v1.5`) | 50 | 65 | 66 | 72 | 0.76 |
| tune (73) | **Hybrid (today)** | **42** | **68** | **71** | **73** | **0.73** |
| check (29) | Keyword (BM25) | 14 | 21 | 22 | 25 | 0.60 |
| check (29) | Embeddings (`bge-small-en-v1.5`) | 19 | 24 | 25 | 27 | 0.74 |
| check (29) | **Hybrid (today)** | **21** | **24** | **27** | **28** | **0.78** |

What this says:

- The right topic is nearly always in hybrid's top 30, but often not first. That is **ordering**, a reranker's job.
- One question (`q039`, when to start calling a borrower who missed a payment) is not in the top 30 at all.
  A reranker can't fix that, so the embedding model matters too.
- These sets are small, and the glossary was written with the original 30 in view. Treat small differences as ties.

Other facts the design depends on (*measured*):

| Fact | Consequence |
|---|---|
| 728 topics, 3,907 passages, roughly 900,000 tokens | Small. Exact in-memory search is enough |
| 16 topic IDs exist in **both** guides (`A2-1-01`, `D2-1-01`, ...) | The key is (guide, topic ID), never topic ID alone |
| Servicing Guide IDs often have no digit after the letter (`B-8.1-04`, `F-1-02`) | Take IDs from the PDF bookmarks, not a text pattern |
| Passages refer to 466 distinct topics; one (`B3-3.1-09`, in `B3-3.5-01`) doesn't exist. It looks like a guide typo for `B3-3.1-03` | Links between topics are worth returning; dangling ones must not break anything |
| Tables are flattened: in `B7-1-02`, coverage percentages lose their LTV columns | No model can fix this. Extraction has to |

## 3. Component rules

These apply to everything shipped to Fannie Mae, including transitive dependencies.

1. **No component on the exclusion list:**

   | Excluded | Why | Replacement |
   |---|---|---|
   | `PyMuPDF` / `fitz` | AGPL or paid license; quarantined in Fannie's Nexus | `pypdfium2` (already used) + `pdfplumber` |
   | BAAI models (`bge-*`) | BAAI is on the Commerce Department's Entity List | Section 6 candidates |
   | Alibaba models (`Qwen*`) | Alibaba was added to the Section 1260H list in June 2026 | Section 6 candidates |
   | Pickle files (`.pkl`, `.pt`, `.bin` weights) | Loading them can run code | JSONL, `.npy` with `allow_pickle=False`, `safetensors` |
   | ChromaDB | Not needed at this size; one more server component to review | NumPy, as today |

   The Entity List and 1260H listings don't necessarily prohibit using a downloaded model.
   That is for Legal to say. This spec avoids the question.
2. **No code from model repositories.** Load with `trust_remote_code=False`. A model that won't
   load that way is out unless APPSEC reviews and pins its code.
3. **Pin everything.** Models by commit and SHA-256; Python packages in a hash-locked
   `requirements.txt`. No network at run time, as today.
4. **Record provenance** for each model: maker, base model, license, and what the card says
   about training data (Section 9).
5. **`bge-small` stays in the working copy as the baseline** through step 3, and as long as useful at home. It must
   not be in the sandbox copy (step 5): no bge model files, no default to it, and no `vectors.npy` built with it.

## 4. Extraction and passages

Keep the current approach (`policyrag/extract.py`): topics come from PDF bookmarks, headings and
boilerplate are dropped, and passages never cross topics. Changes:

**4.1 Tables.** Extract ruled tables with `pdfplumber` and store them as tables. On
`B7-1-02` (PDF pages 864-865) it recovered the full mortgage insurance grid with correct
columns (*measured*).

- Remove the table's area from the page text, so its content isn't indexed twice.
- Fill merged row labels downward. In `B7-1-02`, the second line of each row (the standard
  coverage, marked `^`) has an empty label cell.
- Join a table that continues on the next page when the column count matches, and repeat its header.
- Discard one-row "tables" (topic heading boxes) and the closing announcements tables.
- Store each table as Markdown for display, plus one text line per row for search, for example:
  `Fixed-rate, term > 20 years; LTV 90.01-95.00%: 16%* + MI LLPA (minimum) or 30%^ (standard)`.
- Keep a table whole if it fits in 1,600 characters. Otherwise split between rows and repeat the header.
- Where no grid is found, keep today's text and set `table_quality: "text"`.

**4.2 Passage header.** Embed and rerank each passage with a header line:
`[Selling Guide | B3-6-02 | Debt-to-Income Ratios | 2025-04-02]`.
The date is the topic's own date, not the guide's.

**4.3 Passage size.** Keep about 1,200 characters as the searched unit, since it is also what
gets cited. Return the parent topic on request (`get_topic`). Test 2,400 characters as an
experiment; do not assume that longer is better.

**4.4 Passage record.** Today's fields plus:
`edition` (guide publication date), `kind` (`text` or `table`), `table_quality`, `related` (topic IDs it refers to),
`page_breaks` (4.5) and `page_label`. Give every new field a default, so the existing tests can still build passages
without them. Raise `INDEX_FORMAT` to 2; `load()` refuses older indexes, as it does today.

**4.5 Page numbers.** Today `page` is where a passage *starts*, not where the quoted text is, so a
citation can point too early. At least 985 of 3,370 passages checked (29%) run onto a later page. One of the
nine `/cite` rules is affected now: `hardship_options` reports page 339, and its text is on page 340 (*measured*).

- Keep the page of every line through extraction. Paragraphs joined across a page break need this too:
  record where in the passage text each new page begins (`page_breaks`: character offset and page).
- `/cite` and `/search` return the page where the **excerpt** starts, and `page_end` where it ends.
- Find that page from the excerpt's position in the passage, not by searching the PDF at query time.
  When the passage repeats a phrase, use the position of the excerpt actually chosen.
- Also return `page_label`, the number printed on the page. It differs from the PDF page: PDF page 246 of the
  Selling Guide is printed as 228. Say which one is meant wherever a page is shown.

**Done when:**
- All 728 topics are present, each with at least one passage. The build fails if any bookmark topic is missing.
- An automated test covers these tables: `B7-1-02` (p. 864-865), `F-2-02` (p. 714-715), `B-6-01` (p. 204), `B2-2-03`
  (p. 246), `B3-4.1-02` (p. 437), `F-2-01` (p. 712-713).
- `eval/results/tables-to-check.md` lists 25 more tables across both guides, each with its page and extracted Markdown.
  **A person compares these with the PDF.** Write the list, then stop and ask.
- For all nine `/cite` rules and the best passage for each evaluation question, the excerpt's first words are on the
  reported PDF page. A test checks this against the PDFs. It is opt-in, like `RUN_POLICY_INDEX=1`.
- Rebuilding from the same PDFs gives a byte-identical `chunks.jsonl.gz`.

## 5. Evaluation set

**For this build,** use the two files already in `eval/`. Every topic is marked with its guide.

| File | Questions | Use |
|---|---|---|
| `tune.jsonl` | 75 (2 with no answer) | Choosing settings: fusion weights, pool size, threshold |
| `check.jsonl` | 30 (1 with no answer) | Run once per finalist. Never used to pick a setting |

- Fields: `id`, `q`, `type`, `expect` (`guide`, `topic_id`, `grade`: 2 = answers it, 1 = helpful), `answer`, `pdf_page`,
  `author`, `status`, `split`. A hit means a grade 2 topic, matched on guide *and* topic ID.
- `status`: `original` (from Loan Counselor), `preliminary` (batch 1, approved by the project owner), `draft` (batch 2,
  not yet reviewed). Results are provisional until reviewers finish.
- `gold.jsonl` and `holdout.jsonl` are superseded by `tune.jsonl`. Remove them once `evaluate.py` reads the new files.

**Later:** grow to 150 questions (90 tune, 60 held out) with reviewed wording: 35% lender or servicer, 15% partner
system, 15% borrower, 15% table lookup, 10% several topics, 5% topic ID or form, 5% no answer.

- Customer-facing Fannie Mae staff review drafts based on the public guides. **They must not add** real customer
  questions, partner names, loan or borrower details, or unpublished guidance, because the set is used at home.
- Two people review at least 30 of the same questions. Where they disagree, fix the question or accept both topics.

**Metrics:** hit@1, hit@5, MRR@10, NDCG@10, all per topic, with a breakdown by type; "no answer"
accuracy; median and 95th percentile latency.

**Comparing two setups:** same questions, paired bootstrap (10,000 resamples), report the
difference with a 95% interval. If the interval includes zero, call it a tie and pick the simpler setup.

## 6. Models

Compare candidates by test, not by leaderboard. None of these has been run on the guides yet.

**Rerankers**

| Candidate | Maker | Size | License | Note |
|---|---|---|---|---|
| R1 `ibm-granite/granite-embedding-reranker-english-r2` | IBM | 149M | Apache 2.0 | Small enough to try on CPU |
| R2 `nvidia/Nemotron-3.5-Rerank-8B-BF16` | NVIDIA | 8.38B, 15.6 GiB | OpenMDW-1.1 | Needs a GPU. Card publishes no text-only benchmark |

**Embedding models**

| Candidate | Maker | Size | License | Note |
|---|---|---|---|---|
| E1 `ibm-granite/granite-embedding-english-r2` | IBM | 149M, 768-dim | Apache 2.0 | 8,192-token limit; try on CPU |
| E2 `nvidia/Nemotron-3.5-Embed-1B-BF16` | NVIDIA | 1.55B, 2,048-dim | OpenMDW-1.1 | Prefixes `query:` / `passage:`; mean pooling |
| E3 `nvidia/Nemotron-3.5-Embed-8B-BF16` | NVIDIA | 8B | OpenMDW-1.1 | Accuracy ceiling. A GPU is needed for every query |
| E4 E1 fine-tuned on the guides | ours | 149M | Apache 2.0 base | Step 6, optional |

**Two points to know** (the first goes in the later review package):

- NVIDIA's cards say some training data was generated by **Qwen** models. The weights are
  NVIDIA's (built on Mistral AI's Ministral), but this must be disclosed. The Granite cards
  say IBM generated synthetic data without naming the models used, so ask.
- The R2 card's quick-start passes `trust_remote_code=True`; its detailed Sentence Transformers
  and vLLM examples do not. Confirm that it loads without it (rule 2) before spending time on it.

`Nemotron-3.5-Parse` is not in the plan. `pdfplumber` handles the tables tested, and every
example on the Parse card runs repository code.

**GPU memory (32 GB):** E2 + R2 is about 19 GB of weights and fits. E3 + R2 is about 31 GiB
of weights, leaving no working room: run them one after the other or quantize one.

**Environment:** Transformers 5.20.0 (the version NVIDIA's cards test) in its own conda
environment on the Omen under WSL2, with a PyTorch build that supports the RTX 5090. Load all candidates through
`sentence-transformers` from `safetensors`. The service itself needs only CPU PyTorch.

**What runs where**

| Step | When | Where | GPU? |
|---|---|---|---|
| Extract, embed the guides, build the index | Once per guide edition | Home | Yes, for speed |
| Compare models, fine-tune | During development | Home | Yes |
| `/cite` rules | Every call | Fannie | No model used |
| Keyword search | Every query | Fannie | No |
| Embed the **query** | Every query | Fannie | Not for a small model |
| Rerank the candidates | Every query | Fannie | Not for a small model, to be confirmed by timing |

The model that embeds the guides must also embed every query, and a reranker works only at query
time. Choosing an 8B model would therefore require a GPU at Fannie.

**What ships** is the `cpu` profile: Granite-size models, or a fine-tuned version of them. E2 can
ship only if it meets the latency target on a CPU; its card lists only NVIDIA GPUs.
**What stays home** is the `gpu` profile: E3 and R2 show how much accuracy the small models give up,
and can act as teachers in step 6.

Time the `cpu` profile with the GPU hidden (`CUDA_VISIBLE_DEVICES=""`) and limited to 4 cores, not at
the desktop's full speed. If reranking is too slow, reduce the candidates before changing the model.

## 7. Search pipeline

1. **Exact topic ID** in the query: that topic goes first, as today. If the ID is in both
   guides and the caller named neither, return both.
2. **Filter** by guide and edition, only when the caller asks for it.
3. **Two rankings:** embeddings (exact cosine in NumPy) and BM25. Keep today's tokenizer,
   stemming and glossary. Splitting `debt-to-income` into words is what lets "debt to income" match.
4. **Fuse** by reciprocal rank (k = 60). Retune the weights on the tuning set for each embedding model.
5. **Rerank** the best two passages from each of the top 30 topics, using the user's original
   words without glossary additions. If a topic has one passage, use one.
6. **Return** the top 5 topics by default, best passage for each, with `related` topic IDs.
7. **Say when nothing fits.** Below a score threshold set on the tuning set, return
   `confident: false`. Never hide the results or invent one.

**If a model is missing or fails**, drop that stage, carry on, and report it. `/health` and each
search response give the `mode`: `hybrid+rerank`, `hybrid` or `bm25`.

**Storage:** `chunks.jsonl.gz`, `vectors.npy` and `manifest.json`, as today. BM25 is rebuilt at
load. Move to a vector database only for hundreds of thousands of passages, live updates, or
access rules on individual passages; `store.py` is where it would plug in.

## 8. Interfaces

### 8.1 HTTP (existing, port 8002)

- `POST /cite`: request and existing response fields unchanged, except that `page` becomes the excerpt's page
  (4.5). `page_end` and `page_label` are added. The orchestrator depends on them.
  It stays rule-based; the reranker is not involved. Existing tests must pass untouched.
- `POST /search`: add `edition`, `related`, `kind`, `confident` and `mode`. Today it returns a bare
  list, so put the new shape at `POST /v2/search`. Leave `/search` alone, apart from the page fix (4.5).
- `GET /topics/{guide}/{topic_id}`: new. Full topic text, tables and page.
- `GET /health`: add reranker, profile, and model commits and hashes.

`/cite` rule explanations are written for borrowers ("Your down payment is under 20%..."). Add an
optional `audience` field (`borrower`, the default, or `lender`) with a second set of explanations.

### 8.2 MCP server (new, `policy/mcp_server/server.py`)

A thin adapter over HTTP, like `risk/mcp_server/server.py`. No retrieval logic in it.

| Tool | Input | Returns |
|---|---|---|
| `search_guides` | `query`, `guide?`, `k?` (1-10) | Ranked passages with citations, `confident`, `mode` |
| `get_topic` | `guide`, `topic_id` | Full topic, tables, related topics |
| `cite_for_loan` | The `/cite` loan facts, `audience?` | Passages that apply, and why |
| `check_policy_service_health` | none | Mode, editions, build date |

- All tools are read-only and marked so in their MCP annotations.
- Every passage carries guide, topic ID, title, topic date, guide edition and page.
- Tool descriptions state the limits: conventional loans only, which editions, and that passages
  are excerpts, not an eligibility decision.
- Limits: query 500 characters, `k` 10, a request timeout, and errors without stack traces.
- **SDK:** `mcp==1.27.0`, as in `risk/` and `lender_match/`.
- **Transport:** stdio for local use; streamable HTTP for the Fannie reference implementation.
- **Authorization:** the HTTP transport must refuse unauthenticated calls. Put two checks behind
  one small interface: is this token valid, and may this client list or call this tool. Ship a
  local test version; the PingSSO and PlainID versions belong in Fannie's code base, not this repo.
  - `verify_token(token) -> client`: a signed JWT. Check signature, issuer, audience and expiry.
  - `is_allowed(client, action, tool) -> bool`: `action` is `list` or `call`. `tools/list` returns only allowed tools.
  - Local version: `examples/test_issuer.py` issues short-lived RS256 tokens for the client-credentials grant, with keys
    generated at startup and never saved. `mcp_server/local_policy.toml` says which client may use which tool.
  - Default is to refuse. Issuer, audience and key URL come from environment variables.
- **Logging:** client ID, tool, topic IDs returned, mode and latency. Not loan facts or query text
  by default, since a caller could put borrower details in them.

### 8.3 Example partner client (new, `policy/examples/partner_client.py`)

A small fictional lender's agent that gets a token with the client-credentials grant, lists the
tools, asks a guide question and cites the result. It must also show two failures: a missing
token, and a tool the client isn't allowed to call.

## 9. Review package (later, not part of this build)

Produce these before the formal review; `scripts/make_review_package.py` gathers them into one folder.

- **Software bill of materials** with licenses. The build fails on AGPL, GPL or unknown licenses.
- **Vulnerability scan** results and the hash-locked `requirements.txt`.
- **Model sheet** per model: maker, base model, commit, SHA-256, license text, training-data
  disclosures (including the Qwen note above), and what was tested.
- **Data sheet:** guide editions, hashes, and confirmation that everything came from the public PDFs, with no
  borrower, loan or internal data.
- **Training record** if step 6 is used: base model, teacher, data, settings and seed, so the model can be explained.
- **Evaluation report:** held-out results by question type, known failures, limits of use.
- **Threat notes:** untrusted queries, text in passages being treated as instructions by a
  calling agent, unauthenticated access, oversized requests.
- **Clean tree:** export without git history, virtual environments, logs, `.env`, or the bge
  model and vectors.

## 10. Build steps

Do one step per session, in order, each on its own commits. At the end of each: run the tests, write results to
`eval/results/`, summarize, and **stop for a decision**.

| Step | Work | Stop and show |
|---|---|---|
| 1 | `evaluate.py` reads the new files: guide-aware matching, metrics by type, intervals, latency, `--split` | The baseline table in Section 2, reproduced |
| 2 | Tables, passage header, page numbers, new fields (Section 4). Rebuild with bge, re-measure | Gain from extraction alone; the 25-table list |
| 3 | Models. First check that each loads with `trust_remote_code=False`. Then R1 and R2 on the bge index; then E1-E3 with the better reranker; retune fusion on `tune` | One comparison table, CPU timings, and a recommended `cpu` setup |
| 4 | `/v2/search`, `/topics`, MCP server, local authorization, test issuer, partner client (Section 8) | The client answering a question, and both refusals |
| 5 | Sandbox copy (below) | It runs from a fresh folder with networking disabled |
| 6 | *Optional:* fine-tune E1 or R1 | Keep only if it beats the untuned model on `check` |

- Step 4 needs only the HTTP API. It can run before or alongside step 3, in its own branch or worktree.
- If time runs short, limit step 3 to R1 and E1. That is enough to ship; R2, E2 and E3 are comparisons.
- In step 4, add the `lender` explanations for `/cite` as drafts marked for the owner to check.

**Step 5, sandbox copy.** `scripts/make_sandbox_copy.py` writes a new folder holding: the code, the index built with
the chosen model, the chosen models as `safetensors`, the two PDFs, the tests, a hash-locked `requirements.txt`, and a
one-page `RUN.md`. It leaves out git history, virtual environments, logs, `.env`, bge, GPU-only models, and test keys.
It fails if a dependency has an AGPL, GPL or unknown license, or if anything on the exclusion list is present.

**Step 6, the RTX 5090's best job here.** Draft several thousand question-passage pairs with a local LLM that isn't on
the exclusion list, use highly ranked wrong passages as hard negatives, and fine-tune the small model. Optionally, have
R2 score the pairs and train R1 to match (distillation). Split by **topic**: no topic expected by a question in `check`
may appear in the training pairs. Otherwise the score measures memorization.

## 11. Acceptance

**This build:** compared with today's hybrid search.

- On `tune`: MRR@10 higher, with a 95% interval above zero.
- On `check`: MRR@10 at least 0.78 and top 5 at least 24 of 29, today's levels. Higher is the goal, but 29 questions can't
  prove a small gain.
- Table questions: none lost from the top 5.
- 95th percentile latency under 2 s on 4 CPU cores with the GPU hidden (*proposed*).
- All existing tests pass. `/cite` output is unchanged for the test cases, except where a table or page number was corrected.
- The sandbox copy starts and answers with networking disabled.

**Later,** on 60 reviewed held-out questions (*proposed*): MRR@10 interval above zero, 1st at least 0.75, top 5 at least
0.92, table lookups in the top 5 at least 0.85, and exact topic ID always first.

## 12. What changed from the Gemini draft

| Gemini draft | This spec | Why |
|---|---|---|
| Topic IDs found by text pattern | PDF bookmarks | The pattern misses 233 of 728 topics (*measured*) |
| "100% of chunks tagged" | Every bookmark topic must be present | The first can pass with a third of the topics missing |
| Tokens kept whole (`debt-to-income`), no glossary | Current tokenizer and glossary | Keyword top-5 hits fell from 35 to 27 of 45 (*measured*) |
| `Qwen3-Embedding-8B` | Candidates tested in order of size | Review risk; needs a GPU per query; ordering is the bigger problem |
| `bge-reranker-v2-m3` | Granite or Nemotron reranker | Review risk; scored below a small embedding model in Qwen's own tests |
| ChromaDB, vectors cut to 2,048 | NumPy, exact search | 3,907 passages |
| PyMuPDF | `pypdfium2` + `pdfplumber` | License; quarantined in Nexus |
| `bm25_index.pkl` | Rebuilt at load | Pickle can run code |
| 1,500-token chunks | About 1,200 characters, parent topic on request | Citations need to be short and exact |
| Compared with dense-only bge | Compared with today's hybrid | That is the system being replaced |
| New `fnma-rag/` project | Changes inside `policy/` | Keeps `/cite`, tests and the orchestrator working |
| No MCP, authorization or review package | Sections 8 and 9 | The reason for the work |

Kept from the draft: reranking, reciprocal rank fusion, passage headers, a larger evaluation set,
MRR and NDCG, and a latency target.

## 13. File changes

```text
policy/
├── policyrag/
│   ├── extract.py        tables, header, edition, related
│   ├── tables.py         NEW  pdfplumber extraction and clean-up
│   ├── embed.py          model from configuration (bge allowed only as the home baseline)
│   ├── rerank.py         NEW  reranker, with "not available" handled
│   ├── store.py          search pipeline, mode reporting
│   └── situations.py     audience-specific explanations
├── CLAUDE.md             working rules for Claude Code
├── config.toml           NEW  profiles, model commits and hashes, weights, thresholds
├── main.py               /v2/search, /topics, /health
├── mcp_server/           NEW  server.py, auth.py, local_policy.toml
├── examples/             NEW  partner_client.py, test_issuer.py
├── eval/                 tune.jsonl, check.jsonl, results/
├── scripts/              NEW  make_sandbox_copy.py (make_review_package.py later)
└── requirements.txt      NEW  hash-locked
```

## 14. Open questions

None of these blocks steps 1-4.

**Before moving to the sandbox (step 5):**
1. Which Python version does the sandbox have, and are PyTorch, `sentence-transformers`, `mcp`, `pdfplumber` and
   `pdfminer.six` in Nexus? The last two are needed only to rebuild the index.
2. How many CPU cores and how much memory will it get?

**Before the formal review:**
3. Does Legal accept OpenMDW-1.1, and is Qwen-generated training data a concern, including for a teacher model?
4. May reviewers' comments on evaluation questions leave Fannie Mae systems?
5. Must it answer "what did the guide say on this date"? If so, keep several editions indexed.

**Settled December 30, 2026:** no GPU at Fannie Mae; public PDFs only; customer-facing Fannie Mae staff review the evaluation questions.

## 15. Sources

Model cards were read from copies retrieved December 6-12, 2026. Recheck them when pinning a commit.

- [Nemotron-3.5-Embed-1B-BF16](https://huggingface.co/nvidia/Nemotron-3.5-Embed-1B-BF16) ·
  [Embed-8B](https://huggingface.co/nvidia/Nemotron-3.5-Embed-8B-BF16) ·
  [Rerank-8B](https://huggingface.co/nvidia/Nemotron-3.5-Rerank-8B-BF16) ·
  [Parse](https://huggingface.co/nvidia/Nemotron-3.5-Parse)
- [granite-embedding-english-r2](https://huggingface.co/ibm-granite/granite-embedding-english-r2) ·
  [granite-embedding-reranker-english-r2](https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2)
- [Entity List additions, March 2025 (BAAI)](https://www.govinfo.gov/content/pkg/FR-2025-03-28/html/2025-05427.htm)
- [Section 1260H list update, June 2026 (Alibaba)](https://www.hklaw.com/en/insights/publications/2026/07/department-of-war-updates-section-1260h)
- [Qwen3 reranker comparison](https://qwenlm.github.io/blog/qwen3-embedding)
- [Artifex licensing (PyMuPDF)](https://artifex.com/licensing)
