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
