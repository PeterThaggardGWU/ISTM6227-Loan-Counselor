"""policyrag: hybrid retrieval over guideline documents (Fannie Mae Selling and Servicing Guides).

Build time (build_index.py):  PDF -> topics (from the PDF's bookmarks) -> chunks -> BM25 + embeddings,
                               written as plain files to policy/index/ (see store.py for the format).
Query time (main.py):         load the index, search it (BM25 + embeddings, fused by rank), and turn a
                               borrower's situation into cited passages (situations.py).

Everything a query needs lives in policy/index/ and policy/models/, located relative to this folder,
so the service runs the same on any machine.
"""

INDEX_FORMAT = 1   # bump when the files in policy/index/ change shape; load() refuses other formats
