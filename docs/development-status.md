# Development status

Verified on native Fedora 45, Python 3.15.2, rootless Podman, PostgreSQL 18.7.

- Milestones 1–3: implemented before this session. Baseline: 109 tests passed with real PostgreSQL enabled; Alembic reported no drift. Existing bounded sample: 500 releases / 472 processes. Public database: 501 historical releases, including the earlier version of the correction.
- Milestone 4: core OCDS historical reconstruction implemented. 117 tests passed (including real PostgreSQL). Genuine OCID `ocds-h6vhtk-066ba6` retains gross values 45816132 and 45816.13. Publication-time views, partial releases, explicit nulls, identifier arrays and field evidence are supported. Unknown extension arrays produce warnings; this is not a complete extension-aware OCDS compiler. Coverage is always qualified.
- Milestone 5: conservative source-number associations and reviewable name/postcode candidates implemented. 126 tests passed with real PostgreSQL. Genuine data: 610 supplier observations, 402 source-number associations, 208 abstentions. Companies House API key absent; no external legal identity verification claimed. Optional cached profile client tested with synthetic HTTP responses. Fixed a cache-write defect caught by tests (`Path.open` has no `opener` argument).
- Milestone 6: versioned reconstructed documents, PostgreSQL FTS and structured filters implemented. 131 tests passed with real PostgreSQL; no migration drift. Live index: 962 document versions from 472 processes. Queries returned actual results.
- Next: CPU embeddings and hybrid retrieval, followed by evidence-grounded answers and the application interface.
- Environment: no Node.js/npm installed. Check isolated runtime compatibility before frontend work. No LLM credentials assumed; retrieval-only mode must work.

Reproduce checks:

```bash
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -q
.venv/bin/python -m alembic check
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6
```

No new work has been pushed. Raw data and credentials remain ignored.
