# Development status

Verified on native Fedora 45, Python 3.15.2, rootless Podman, PostgreSQL 18.7.

- Milestones 1–3: implemented before this session. Baseline: 109 tests passed with real PostgreSQL enabled; Alembic reported no drift. Existing bounded sample: 500 releases / 472 processes. Public database: 501 historical releases, including the earlier version of the correction.
- Milestone 4: core OCDS historical reconstruction implemented. 117 tests passed (including real PostgreSQL). Genuine OCID `ocds-h6vhtk-066ba6` retains gross values 45816132 and 45816.13. Publication-time views, partial releases, explicit nulls, identifier arrays and field evidence are supported. Unknown extension arrays produce warnings; this is not a complete extension-aware OCDS compiler. Coverage is always qualified.
- Milestone 5: conservative source-number associations and reviewable name/postcode candidates implemented. 126 tests passed with real PostgreSQL. Genuine data: 610 supplier observations, 402 source-number associations, 208 abstentions. Companies House API key absent; no external legal identity verification claimed. Optional cached profile client tested with synthetic HTTP responses. Fixed a cache-write defect caught by tests (`Path.open` has no `opener` argument).
- Milestone 6: versioned reconstructed documents, PostgreSQL FTS and structured filters implemented. 131 tests passed with real PostgreSQL; no migration drift. Live index: 962 document versions from 472 processes. Queries returned actual results.
- Milestone 7: CPU embeddings and hybrid retrieval implemented. All 962 genuine document versions embedded with the pinned Apache-2.0 MiniLM model (384 dimensions); repeated embedding inserted zero. PostgreSQL 18.7 / pgvector 0.8.7 running against preserved volume. Keyword, semantic and hybrid searches executed on genuine data. Deterministic PostgreSQL vector tests use synthetic vectors; model relevance evaluation remains separate.
- Milestone 8: bounded evidence, structured model output/citation validation, abstention and retrieval-only fallback implemented. 139 tests passed. Genuine `cloud` question returned eight evidence items without a model. Local generation remains unverified: no LLM configured.
- Milestone 9: FastAPI routes, Pydantic validation, exact decimal strings, source links and deterministic aggregation implemented. 143 tests passed with real PostgreSQL. Running loopback API verified using real HTTP requests against genuine data.
- Milestone 10: React/Vite/Tailwind search and evidence/history views implemented. TypeScript, ESLint and production build passed; two Chromium end-to-end tests passed against the real local API and genuine dataset. Node 24.23.0 is isolated under ignored `.tools/`; browser binaries under ignored `.cache/`.
- Supplier, expiry and assistant views completed. Six Chromium end-to-end tests passed against genuine local data, including mobile layout. Production build and lint passed; actual screenshot inspected.
- Milestone 11: reproducible matching/retrieval/ingestion/history evaluation implemented. 145 tests passed. Genuine 500-release first/repeat import verified in a fresh PostgreSQL schema, unchanged counts. Thirty agent-reviewed known-item queries and 100 constructed synthetic supplier cases evaluated; limitations and actual metrics recorded in `docs/evaluation.md` and `evaluation/local-results.json`. No real-company accuracy or live generation-quality claims.
- Next: Compose-based local release, CI and final verification.
- Environment: isolated Node.js 24.23.0 and CPU-only PyTorch 2.15.0 are working; system Python is unchanged. No LLM configured; retrieval-only mode verified.

Reproduce checks:

```bash
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -q
.venv/bin/python -m alembic check
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6
```

No new work has been pushed. Raw data and credentials remain ignored.
