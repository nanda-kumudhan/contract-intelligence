# Database decisions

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
