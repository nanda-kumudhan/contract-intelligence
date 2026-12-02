# Design notes

Source snapshots are immutable; supplier associations, reconstructed documents and embeddings can be rebuilt.

## Storage

```mermaid
erDiagram
    procurement_process ||--o{ procurement_release : ocid
    procurement_release ||--o{ release_source : evidence
    source_response ||--o{ release_source : capture
    procurement_release ||--o{ party : observations
    party ||--o{ party_identifier : identifiers
    party ||--o| buyer : buyer_reference
    procurement_release ||--o| tender : estimate
    procurement_release ||--o{ award : observations
    award ||--o{ award_supplier : suppliers
    party ||--o{ award_supplier : supplier_reference
    award ||--o{ contract : award_reference
    procurement_release ||--o{ contract : observations
    procurement_release ||--o{ release_conflict : conflicting_capture
    source_response ||--o{ release_conflict : provenance
    party ||--o| supplier_alias : derived_association
    supplier_entity ||--o{ supplier_alias : aliases
    procurement_process ||--o{ search_document : reconstructed_versions
    search_document ||--o| document_embedding : pinned_model
```

PostgreSQL provides transactions, scoped foreign keys, exact `NUMERIC`, immutable JSONB snapshots, full-text search and pgvector in one local service. There are 16 application tables plus Alembic's ledger. Migrations are frozen and incremental; schema drift checks compare the actual PostgreSQL schema.

`(ocid, release_id)` uniquely identifies a published release. Party IDs are scoped to releases; award and contract IDs are likewise scoped, with string/numeric IDs kept distinct. This preserves independent observations across history. Award–supplier and contract–award foreign keys include release scope. Absent referenced awards can have explicitly marked reference-only rows, with no fabricated value or status. Original document references remain in release and reconstructed record JSONB rather than a speculative separate document store.

Twelve source/provenance tables use triggers rejecting updates/deletes. A release transaction either inserts all related rows or rolls back; repeated identities with equivalent canonical payloads are skipped. Root `extensions` metadata is excluded only from identity-content hashing because endpoints add it differently. Different financial precision remains a conflict. Original response-byte hashes and release canonical hashes serve different purposes. Raw paths and JSON locations retain traceability; JSONB is not byte-preserving storage.

Net/gross amounts and currencies are separate, exact and nullable. Tender estimates, awards and contracts are distinct; no fallback inflates missing contract values. Contract periods and publication timestamps remain distinct. Negative amounts are retained where published. Missing optional source fields remain null; no expiry is inferred from durations or lot periods.

Four derived tables are rebuildable: supplier entities, aliases, search documents and document embeddings. Reconstructed publication intervals prevent double-counting releases in current/as-of queries. Search document keys identify one scoped contract/award/tender state. Full-text GIN, expiry, publication and currency/amount indexes support the implemented filters. Supplier number lookups, source hashes and release dates have separate indexes. Embeddings use exact cosine scans at this scale, with model revision/content hashes to exclude stale vectors.

The database is not an administrator-proof archive. Conflicting raw captures require review, incomplete collections cannot establish complete process history, and derived associations are not legal identity verification.

## History

`history.reconstruct` orders releases by publication timestamp and merges objects rather than replacing a process with its newest partial release. Explicit nulls withdraw values; absent fields retain earlier evidence. Core identifier arrays merge by typed local ID, while whole-list fields replace. Empty identifier arrays do not delete earlier objects. Equal publication timestamps use release-ID order with an uncertainty warning. Contract dates are source values, not publication timestamps.

The rules in `merge_rules.json` were extracted from the [OCDS 1.1.5 release schema](https://standard.open-contracting.org/schema/1__1__5/release-schema.json); its URL and SHA-256 are recorded there. See the [official merge routine](https://standard.open-contracting.org/latest/en/schema/merging/). This implementation reconstructs a working core state, not a standards-compliant compiled/versioned package. Unknown extension arrays use whole-list replacement and produce explicit warnings. Extension-aware compilation is a remaining limitation.

Evidence paths use JSON Pointer escaping for object fields and `@<JSON-encoded ID>` segments for array identities. They remain stable when array order changes; they are not ordinary positional JSON Pointers. Each leaf records the supporting release ID. Changes retain before/after values and publication timestamps, including explicit withdrawals. Source URLs, response hashes and original response locations accompany database history results. Conflicting captures produce an additional warning; the first immutable imported release remains authoritative locally.

Missing historical coverage is always disclosed. An as-of view means “known from collected publications at this timestamp”, not a claim about the complete legal or effective state. Neither current nor historical contract end dates predict future tenders.

```bash
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6 \
  --as-of 2026-04-01T00:00:00Z
```

## Supplier matching

Immutable parties are release-scoped observations. `supplier_entity` groups only unambiguous source-declared GB-COH company numbers; `supplier_alias` links observations without altering their original names. These associations remain **unverified** until corroborated externally. Other identifier schemes are not treated as Companies House numbers. Conflicting identifiers and absent evidence remain unresolved.

`matching.match_pair` reports exact identifier associations, review candidates or abstentions. Normalised names require matching postcodes even to become candidates. RapidFuzz similarity ≥94 plus the same postcode is a review candidate, not an automatic merge or a calibrated probability. Different company numbers override similar names. No fuzzy candidates are automatically assigned to canonical entities.

The genuine local dataset produced 610 supplier observations: 402 associated by source-declared company number and 208 abstentions. These are observations across historical releases, not counts of legal companies or measured matching accuracy. No live Companies House verification has been performed.

`CompaniesHouseClient.profile` is optional: configure `COMPANIES_HOUSE_API_KEY` outside Git. It uses the [company profile endpoint](https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/company-profile/company-profile), caches profiles privately for 24 hours, checks response identity and records hashes/source URLs. Serial requests are spaced 0.6 seconds apart; 429 stops rather than bypassing the [600 requests per five minutes limit](https://developer.company-information.service.gov.uk/developer-guidelines/). Multiple concurrent client instances are not supported for bulk verification. Procurement source numbers remain explicitly unverified; fetching a profile alone does not establish that a procurement alias represents that company.

```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m contract_intelligence resolve-suppliers
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest tests.test_matching -v
```

Tests use explicitly synthetic identities and do not establish real-world precision or recall.

## Search

`search.documents` builds separate contract documents from reconstructed process states. Processes without contracts use separate awards, or a tender when there are no awards. No award value is substituted for an absent contract value. Tender amounts remain estimated values. Gross values remain in source payloads; numeric search filters currently use net `value.amount` only.

Document versions use publication-time intervals `[valid_from, valid_to)`. Default searches select current versions; `as_of` selects one state per document at the requested timestamp. This avoids summing repeated appearances across releases. It does not resolve missing earlier coverage, shared lots or unknown extension merging. Publication filters refer to the reconstructed document version, not a contract-effective date.

PostgreSQL generates English full-text vectors with a GIN index. Keyword queries use `websearch_to_tsquery`; structured filters are parameterised SQLAlchemy expressions. Value ranges require an explicit currency. Sorting uses rank, publication date and stable document ID. Buyer/supplier/category substring filters escape wildcard characters. Date filters require timezone-aware values.

```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m contract_intelligence index
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest tests.test_search -v
```

The genuine database of 501 releases / 472 processes produced 962 document versions. Observed current keyword matches: `cloud` 13, `software` 59, `technology` 128. These are query result counts, not relevance judgements or coverage claims. Rebuilding the derived index preserves document IDs; source snapshots remain immutable.

### Semantic and hybrid search

`retrieval.embed_documents` generates normalised 384-dimensional CPU embeddings in bounded batches. The pinned [all-MiniLM-L6-v2 model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) is Apache-2.0 licensed; revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` was verified from the model API. Model metadata and content hashes prevent stale vectors being used. A repeated embedding invocation did no work after all 962 genuine document versions were embedded. Long descriptions are truncated by the model's 256-word-piece limit; this is a retrieval limitation, not complete document coverage.

pgvector 0.8.7 stores vectors alongside document metadata. Exact cosine scans suit this small local dataset; no approximate index is justified yet. Structured and publication-time filters apply to both search methods. Reciprocal rank fusion uses `sum(1 / (60 + rank))`, with stable ID tie-breaking. Semantic ranking is bounded to 1,000 candidates and keyword fusion to 100; reported hybrid totals are candidate counts. A vector match is relevance evidence, not factual entailment.

```bash
.venv/bin/python -m contract_intelligence embed --max-documents 1000
```

API query serving loads only locally cached model files. The embedding command explicitly permits the initial model download. Use `HF_HOME` to choose the cache location (default `.cache/huggingface`). CPU PyTorch is installed from its dedicated wheel index to avoid CUDA dependencies.

## Answers

`answers.answer_question` retrieves at most eight documents and bounds each excerpt to 2,400 characters. It returns source response hashes, API URLs and government notice links. With no model configured, output is explicitly `retrieval_only`; no generated answer is implied. No matching evidence produces an abstention.

An optional local OpenAI-compatible endpoint can be configured using `CI_LLM_URL` and `CI_LLM_MODEL`. Only loopback endpoints are permitted. No remote paid provider is enabled and no model is automatically pulled or trained. Provider output must match the Pydantic schema; all claim citations must refer to retrieved document IDs. Malformed output, unsupported references and provider failures fall back to evidence without exposing exception text. The model has no tools, SQL or shell access. Source descriptions are untrusted prompt data.

Citation validation checks reference existence, **not factual entailment**. Generated claims remain labelled for review. Questions requesting totals, counts or averages bypass generation and point to deterministic structured aggregation. Natural-language filter extraction is not implemented; use explicit filters. Published end dates are not predictions of future tenders.

Verified on genuine data: a `cloud` question returned eight evidence items in retrieval-only mode. Model tests use explicitly mocked outputs. No live generation or generated-answer quality evaluation is claimed because no local LLM is configured.
