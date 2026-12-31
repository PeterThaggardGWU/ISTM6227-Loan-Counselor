# SPEC.md — High-Precision RAG Pipeline for Fannie Mae Selling & Servicing Guides

## 1. Project Overview & Goals
Build a local, high-precision Retrieval-Augmented Generation (RAG) system in Python for the **Fannie Mae Selling Guide** and **Fannie Mae Servicing Guide**. This system replaces a baseline `bge-small-en-v1.5` pipeline with a high-context dense embedding model, hybrid lexical/semantic retrieval, section-aware chunking, cross-encoder reranking, and automated retrieval evaluation.

### Target Environment
* **OS / Runtime:** WSL2 (Ubuntu Linux) on Windows 11
* **Hardware:** NVIDIA GeForce RTX 5090 (32 GB VRAM, Blackwell `sm_120` architecture)
* **Language:** Python 3.11+
* **Vector Database:** ChromaDB (persistent local storage)

---

## 2. Core Technical Stack & Dependencies
Ensure CUDA 12.8+ compatible PyTorch wheels are installed to support the RTX 5090 (`sm_120`) architecture without kernel fallback warnings.

* **Deep Learning / Inference:** `torch` (CUDA 12.8+), `transformers`, `sentence-transformers`, `accelerate`
* **Vector Store:** `chromadb` (persistent client)
* **Lexical / Hybrid Search:** `rank-bm25` (for exact section code, form number, and acronym matching alongside Chroma dense search)
* **Document Parsing:** `pymupdf` (`fitz`) or `beautifulsoup4` / `lxml` (depending on whether source Guides are PDF or HTML/XML exports)
* **Evaluation:** `ranx` or custom metrics module computing `Recall@k`, `MRR`, and `NDCG@k`

---

## 3. Model Selection & VRAM Budget (32 GB RTX 5090)
Run models in `bfloat16` (`torch.bfloat16`) to maximize throughput and keep total VRAM usage comfortably within 32 GB.

1. **Primary Embedding Model:** `Qwen/Qwen3-Embedding-8B`
   * **Precision:** `bfloat16` (~15.5 GB VRAM)
   * **Context Window:** Up to 32,768 tokens (config capped at `4096` tokens per chunk for optimal speed/granularity)
   * **Output Dimension:** `2048` (using Matryoshka Representation Learning truncation from 4096 to balance Chroma disk/memory efficiency with semantic fidelity; L2-normalized)
   * **Instruction Formatting:**
     * *Documents/Chunks:* Raw text prefixed with hierarchical breadcrumb (no instruction prefix).
     * *Queries:* Prefix with task instruction: `"Instruct: Given a mortgage underwriting or loan servicing question, retrieve relevant sections from the Fannie Mae Selling and Servicing Guides.\nQuery: {query}"`
2. **Cross-Encoder Reranker:** `BAAI/bge-reranker-v2-m3`
   * **Precision:** `bfloat16` (~1.1 GB VRAM)
   * **Max Input Length:** 8,192 tokens
   * **Role:** Scores `(raw_query, chunk_text)` pairs for the top 30 hybrid candidates and returns the top 5–8 chunks.
   * *(Optional Alternative: `Qwen/Qwen3-Reranker-8B` if indexing and querying are run in separate processes or sequentially unloaded from VRAM).*

---

## 4. Data Ingestion & Section-Aware Chunking Strategy
Fannie Mae Guides are structured hierarchically (`Guide -> Part -> Subpart -> Chapter -> Section -> Topic ID`, e.g., `Selling Guide > Part B > Subpart B3 > Chapter B3-5 > Section B3-5.1 > B3-5.1-01`). Standard fixed-character chunking breaks tables, exceptions, and topic boundaries.

### Chunking Rules
1. **Boundary Detection:** Parse documents by **Topic ID** (`[A-Z]\d-\d+(?:\.\d+)?-\d+`, e.g., `B3-5.1-01`, `D2-3.2-06`) and section headers. Never merge content across different Topic IDs.
2. **Sub-Chunking Long Topics:** If a single Topic exceeds `1,500` tokens, split on paragraph or sub-heading boundaries with a `150`-token overlap, preserving any Markdown-formatted tables intact within a single chunk whenever possible.
3. **Contextual Header Injection:** Prepend a standardized metadata header to every chunk text *before* generating embeddings:
   ```text
   [Guide: Selling Guide | Topic: B3-5.1-01 | Title: General Requirements for Credit Scores | Effective: YYYY-MM-DD]
   <chunk body text>
   ```
4. **Chroma Metadata Schema:** Store the following metadata fields on every Chroma record to enable pre-filtering:
   * `guide`: `"selling"` | `"servicing"`
   * `part`: e.g., `"B"`
   * `chapter`: e.g., `"B3-5"`
   * `topic_id`: e.g., `"B3-5.1-01"`
   * `topic_title`: string
   * `effective_date`: string (ISO format if available)
   * `source_file`: string
   * `chunk_index`: int

---

## 5. Hybrid Retrieval & Reranking Architecture
Dense embeddings excel at semantic intent, while lexical search ensures exact hits on alphanumeric codes (`Form 1003`, `DU`, `LPA`, `B3-5.1-01`, `HELOC`).

### Retrieval Pipeline (4 Stages)
1. **Metadata Filter Extraction (Optional/Lightweight):** Detect explicit mentions of `"Selling Guide"`, `"Servicing Guide"`, or specific Topic IDs in the user query to apply optional Chroma `where` filters or exact ID boosts.
2. **Dual Retrieval (Top-30 Candidates Each):**
   * **Dense Search (Chroma):** Embed query with `Qwen3-Embedding-8B` (with instruction prefix) and query Chroma (`cosine` distance) for top `k=30` chunks.
   * **Sparse Lexical Search (BM25):** Query a persisted `BM25Okapi` index built over the exact same chunk corpus (tokenized to preserve hyphenated codes like `B3-5.1-01`) for top `k=30` chunks.
3. **Reciprocal Rank Fusion (RRF):** Merge the dense and sparse ranked lists using RRF ($k_{rrf} = 60$):
   $$\text{RRF\_Score}(d) = \frac{w_{\text{dense}}}{60 + \text{rank}_{\text{dense}}(d)} + \frac{w_{\text{sparse}}}{60 + \text{rank}_{\text{sparse}}(d)}$$
   *(Default weights: $w_{\text{dense}} = 0.7$, $w_{\text{sparse}} = 0.3$)*
   Select the top `30` unique fused candidates.
4. **Cross-Encoder Reranking:** Pass `(raw_query, chunk_text)` pairs for the top `30` fused candidates through `BAAI/bge-reranker-v2-m3` in batches on GPU. Sort by reranker logit score and output the top `5` chunks (plus adjacent sibling chunks if a multi-chunk topic was split).

---

## 6. Directory Structure
```text
fnma-rag/
├── config.yaml                 # Model names, batch sizes, Matryoshka dims, RRF weights, paths
├── pyproject.toml              # Dependencies & Python 3.11+ environment spec
├── data/
│   ├── raw/                    # Raw FNMA Selling & Servicing Guide files (PDF/HTML)
│   ├── processed/              # Parsed JSONL chunks with Topic IDs & metadata
│   ├── chroma_db/              # Persistent ChromaDB directory
│   └── bm25_index.pkl          # Serialized BM25 index & chunk ID mapping
├── eval/
│   ├── golden_dataset.jsonl    # Evaluation queries + expected Topic IDs + reference answers
│   └── results/                # Benchmark JSON/Markdown reports comparing runs
├── src/
│   ├── __init__.py
│   ├── config.py               # Pydantic settings loader
│   ├── ingest/
│   │   ├── parser.py           # Extract text & tables from FNMA PDF/HTML
│   │   └── chunker.py          # Topic-ID boundary chunking + header injection
│   ├── models/
│   │   ├── embedder.py         # Qwen3-Embedding-8B wrapper (BF16, Matryoshka, instructions)
│   │   └── reranker.py         # bge-reranker-v2-m3 cross-encoder wrapper
│   ├── store/
│   │   ├── chroma_store.py     # ChromaDB collection setup, batch upsert, metadata filtering
│   │   └── bm25_store.py       # Custom tokenizer (preserves topic codes) + BM25 persistence
│   ├── retrieval/
│   │   └── pipeline.py         # Hybrid search + RRF fusion + cross-encoder reranking
│   └── evaluation/
│       └── benchmark.py        # Computes Recall@1, Recall@5, Recall@10, MRR, NDCG@10
└── scripts/
    ├── build_index.py          # CLI: parse -> chunk -> embed -> populate Chroma & BM25
    ├── query.py                # CLI: interactive or single-query retrieval inspection
    └── run_eval.py             # CLI: run evaluation suite against golden_dataset.jsonl
```

---

## 7. Evaluation & Acceptance Criteria
"Better performance" is measured objectively by comparing this pipeline against the legacy `bge-small-en-v1.5` baseline on a shared evaluation dataset of at least 50–100 realistic underwriting and servicing queries (including exact Topic ID lookups, multi-condition eligibility rules, and numeric threshold questions).

### Required Metrics
* **Topic-Level Recall@5 & Recall@10:** Percentage of queries where the ground-truth Fannie Mae Topic ID appears in the top 5 / top 10 final reranked results.
* **Mean Reciprocal Rank (MRR@10):** Measures how high the first relevant Topic ID ranks.
* **NDCG@10:** Evaluates graded relevance when a question spans multiple Guide topics.
* **Latency Benchmark:** Measure median query latency (embedding + hybrid retrieval + reranking) on the RTX 5090 (target: `< 350 ms` per query).

### Acceptance Targets
1. Ingestion completes cleanly with 100% of chunks tagged with valid `guide` and `topic_id` metadata.
2. Hybrid + Reranked pipeline demonstrates a statistically measurable improvement in **Recall@5** and **MRR@10** over dense-only `bge-small-en-v1.5`.
3. Zero out-of-memory (OOM) errors on the 32 GB RTX 5090 during batch indexing (`batch_size=32` or `64` with dynamic sequence length padding) and query inference.

---

## 8. Implementation Guidelines for Coding Agent
* **Batched GPU Inference:** Sort chunks by token length prior to batch embedding during indexing to minimize padding overhead and speed up `Qwen3-Embedding-8B` encoding.
* **Tokenization for BM25:** Use a regex tokenizer (`r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*"`) so codes like `B3-5.1-01` and `1003` remain single intact tokens rather than splitting on hyphens or periods.
* **Chroma Collection Settings:** Configure Chroma HNSW space as `"cosine"` (`metadata={"hnsw:space": "cosine"}`) and ensure all vectors from `Qwen3-Embedding-8B` are sliced to `2048` dimensions and L2-normalized prior to insertion.

