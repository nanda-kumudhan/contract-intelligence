# Retrieval baseline

`search.documents` builds separate contract documents from reconstructed process states. Processes without contracts use separate awards, or a tender when there are no awards. No award value is substituted for an absent contract value. Tender amounts remain estimated values. Gross values remain in source payloads; numeric search filters currently use net `value.amount` only.

Document versions use publication-time intervals `[valid_from, valid_to)`. Default searches select current versions; `as_of` selects one state per document at the requested timestamp. This avoids summing repeated appearances across releases. It does not resolve missing earlier coverage, shared lots or unknown extension merging. Publication filters refer to the reconstructed document version, not a contract-effective date.

PostgreSQL generates English full-text vectors with a GIN index. Keyword queries use `websearch_to_tsquery`; structured filters are parameterised SQLAlchemy expressions. Value ranges require an explicit currency. Sorting uses rank, publication date and stable document ID. Buyer/supplier/category substring filters escape wildcard characters. Date filters require timezone-aware values.

```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m contract_intelligence index
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest tests.test_search -v
```

The genuine database of 501 releases / 472 processes produced 962 document versions. Observed current keyword matches: `cloud` 13, `software` 59, `technology` 128. These are query result counts, not relevance judgements or coverage claims. Rebuilding the derived index preserves document IDs; source snapshots remain immutable.

Review exercise: trace why a contract without `value.amount` cannot pass a minimum-value filter even if an award or gross value is present.

## Semantic and hybrid search

`retrieval.embed_documents` generates normalised 384-dimensional CPU embeddings in bounded batches. The pinned [all-MiniLM-L6-v2 model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) is Apache-2.0 licensed; revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` was verified from the model API. Model metadata and content hashes prevent stale vectors being used. A repeated embedding invocation did no work after all 962 genuine document versions were embedded. Long descriptions are truncated by the model's 256-word-piece limit; this is a retrieval limitation, not complete document coverage.

pgvector 0.8.7 stores vectors alongside document metadata. Exact cosine scans suit this small local dataset; no approximate index is justified yet. Structured and publication-time filters apply to both search methods. Reciprocal rank fusion uses `sum(1 / (60 + rank))`, with stable ID tie-breaking. Semantic ranking is bounded to 1,000 candidates and keyword fusion to 100; reported hybrid totals are candidate counts. A vector match is relevance evidence, not factual entailment.

```bash
.venv/bin/python -m contract_intelligence embed --max-documents 1000
```

API query serving loads only locally cached model files. The embedding command explicitly permits the initial model download. Use `HF_HOME` to choose the cache location (default `.cache/huggingface`). CPU PyTorch is installed from its dedicated wheel index to avoid CUDA dependencies.

The pgvector container remains PostgreSQL 18.7, bound to localhost, with the existing persistent volume. The initial Bookworm image had an incompatible collation version; the chosen pinned Trixie image matches the existing volume. The original container remains stopped for rollback, and an ignored private `pg_dump` backup was created. Never run the old and new containers against the volume simultaneously.
