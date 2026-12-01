# Development status

Local MVP implemented and verified on native Fedora 45: Python 3.15.2, isolated Node 24.23.0, rootless Podman 6.2 / Compose provider 5.7.1, PostgreSQL 18.7, pgvector 0.8.7 and CPU-only PyTorch 2.15.0.

- Milestones 1–3: existing collector, profiler and ingestion retained and reverified. Genuine sample: 500 releases / 472 processes. A fresh live five-release smoke collection also succeeded. All 12 preserved response bodies passed byte-count/SHA-256 checks; the original sample is unchanged.
- Milestone 4: core OCDS partial-release reconstruction, as-of publication views, material changes and field evidence. Both genuine correction values are visible in the running interface. Unknown extension arrays warn; full extension-aware compilation and complete historical coverage remain unavailable.
- Milestone 5: original aliases, source-number entities and conservative explainable matching/review/abstention. 610 supplier observations: 402 source-number associations, 208 abstentions, 380 unverified source-number entities. Companies House key absent; no external legal verification claimed.
- Milestones 6–7: structured/keyword/vector/hybrid retrieval, exact values, version intervals, CPU MiniLM and content/model-aware embedding reuse. 962 document versions / 962 embeddings; repeated embedding inserted zero.
- Milestone 8: bounded evidence, structured output and citation-reference validation, provider failure fallback and retrieval-only mode. No local LLM configured; live generation and entailment evaluation remain unverified.
- Milestones 9–10: typed FastAPI endpoints and React search, details/history, supplier, expiry and research views. Actual screenshot inspected. Search context is preserved when returning from evidence.
- Milestone 11: measured first/repeated ingestion, genuine history checks, 30 agent-reviewed known-item queries and 100 constructed synthetic supplier pairs. See `docs/evaluation.md`; these are not independent real-world accuracy benchmarks.
- Milestone 12: pinned multi-stage container, persistent local-only PostgreSQL, health checks, Compose start/stop/restart and CI configuration verified locally. GitHub Actions remote execution remains unverified; nothing was pushed.

Final checks: **147 backend tests passed with real PostgreSQL and no skips**, both in the main environment and a fresh base-only virtual environment. Alembic reports no drift. Frontend TypeScript, ESLint and production build pass. **Seven Chromium end-to-end tests pass against the built Compose application and against isolated fictional CI fixtures.** The fictional schema was removed without touching genuine records.

Actual public database: 501 releases, 472 processes, 592 award observations (including reference-only rows), 248 contract observations, 1,265 party observations, 610 supplier aliases and one preserved same-identity precision conflict. Current queries use reconstructed document versions, not sums of historical observations.

Local application: `http://127.0.0.1:8080`. `bash scripts/local.sh up|status|down` manages the stack and preserves the volume. The wrapper handles inherited OOM adjustment for the observed Podman/crun exec incompatibility without privileged changes. It verifies private API-socket readiness and keeps machine-readable command output clean.

Next concrete work, requiring independent review/configuration: expand extension-aware merging, obtain reviewed real-company labels, review held-out retrieval queries, or configure a local LLM and evaluate claim support. No further feature work was started automatically. Raw data, credentials, caches and environments remain ignored. All new implementation commits are local.
