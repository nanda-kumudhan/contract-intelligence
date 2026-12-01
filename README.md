# Contract Intelligence

A local procurement research application for exploring UK Find a Tender publications, supplier records and contract history. It preserves source evidence, reconstructs collected publication history, and combines keyword, semantic and structured search. It is an AI-assisted personal engineering project, not a complete register of UK contracts.

![Running procurement search with genuine Find a Tender records](docs/screenshots/search.png)

Implemented:

- Bounded API collection, cursor pagination, retries and byte-for-byte response preservation with SHA-256 manifests.
- Offline release/record profiling and transactional, idempotent PostgreSQL ingestion with conflict detection.
- Publication-time contract reconstruction, partial updates, field evidence and before/after changes.
- Conservative supplier company-number associations, reviewable name/postcode matching and explicit abstention.
- PostgreSQL full-text search, CPU MiniLM embeddings, pgvector cosine search and reciprocal rank fusion.
- Currency-aware value filters, buyer/supplier/category/date filters, source links and recorded-expiry research.
- FastAPI backend and React interface for search, details/history, suppliers, expiry and research questions.
- Retrieval-only answers by default; structured, citation-checked generation with an explicitly configured local model.

No paid services, GPU, account registration or external credentials are required for the default application. **Published end dates are not confirmed future tender opportunities.**

## Architecture

```mermaid
flowchart LR
    F[Find a Tender API] --> C[Python collector]
    C --> R[Raw bytes + provenance manifests]
    R --> P[Offline profiler]
    R --> I[Transactional ingestion]
    I --> DB[(PostgreSQL JSONB + immutable releases)]
    DB --> H[Publication-time reconstruction]
    DB --> S[Supplier associations]
    H --> D[Versioned search documents]
    D --> K[PostgreSQL full-text search]
    D --> V[CPU embeddings + pgvector]
    K --> RR[Filtered retrieval + rank fusion]
    V --> RR
    RR --> A[Evidence + optional local model]
    H --> API[FastAPI]
    S --> API
    RR --> API
    A --> API
    API --> UI[React + TypeScript + Tailwind]
```

Source snapshots are immutable. Reconstructed documents, supplier associations and embeddings are rebuildable derived data. Monetary values use exact `NUMERIC`/`Decimal`; HTTP responses represent amounts as decimal strings. Estimated, award and contract values remain separate. See [collection and profiling definitions](docs/collection.md), [schema decisions](docs/schema.md), [history](docs/history.md), [matching](docs/supplier-matching.md), [retrieval](docs/search.md) and [answer validation](docs/answers.md).

## Start locally with Podman

Verified environment: native Fedora 45, rootless Podman 6.2, Docker Compose provider 5.7.1, Python 3.15.2. The image builds the frontend with Node 24.23.0 and installs pinned Python dependencies in a container virtual environment. No host package changes are required. Podman, a Compose provider, Python 3, curl and network access for public images/packages are prerequisites.

```bash
python3 scripts/init_db_env.py
bash scripts/local.sh up
# Open http://127.0.0.1:8080
bash scripts/local.sh status
bash scripts/local.sh down
```

`init_db_env.py` creates a private, ignored `.env.db` with a random local password; existing configuration is preserved. The wrapper starts a private rootless Podman API process for Compose without changing system services or socket permissions. It passes the inherited OOM adjustment explicitly to avoid the verified Podman 6.2/crun 1.31 exec/health-check incompatibility; host settings are unchanged. It builds before stopping an existing standalone project database, then reuses `contract-intelligence-pgdata`. Do not start two PostgreSQL containers against that volume. `down` preserves data and model caches; it does not delete the volume. Database and application ports bind only to loopback (55432 and 8080).

The first build downloads CPU PyTorch and other dependencies. The application starts with an empty dataset on a fresh volume; populate it using the CLI. Existing project data remains available when reusing the volume.

## Collect, inspect and import genuine data

```bash
bash scripts/local.sh exec python -m contract_intelligence collect \
  --limit 100 --max-pages 5 --max-seconds 180 --output data/raw/demo

# Replace with the collection directory printed above.
COLLECTION=data/raw/demo/collection-REPLACE_ME
bash scripts/local.sh exec python -m contract_intelligence profile "$COLLECTION"
bash scripts/local.sh exec python -m contract_intelligence ingest "$COLLECTION"
bash scripts/local.sh exec python -m contract_intelligence resolve-suppliers
bash scripts/local.sh exec python -m contract_intelligence index

# Optional semantic search: downloads the pinned public CPU model on first use.
bash scripts/local.sh exec python -m contract_intelligence embed --max-documents 1000
```

Collection includes all stages: CI-001 observed an unreliable award-stage filter. API date filters are **last-updated** filters; server timezone and boundary semantics remain unconfirmed. Caps produce `limited`, not complete coverage. Collector manifests preserve exact URLs, UTC retrieval timestamps, attempt status, byte counts and SHA-256 hashes. Original JSON is never reserialised or committed. The profiler ignores compiled/versioned record views and distinguishes duplicate `(ocid, id)` occurrences from genuine historical versions. Conflicting payloads are recorded rather than silently overwritten.

```bash
bash scripts/local.sh exec python -m contract_intelligence history ocds-h6vhtk-066ba6 \
  --output data/raw/correction
bash scripts/local.sh exec python -m contract_intelligence ingest data/raw/correction
bash scripts/local.sh exec python -m contract_intelligence index
bash scripts/local.sh exec python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6 \
  --as-of 2026-04-01T00:00:00Z
```

A later history capture may reveal a same-identity precision conflict across API endpoints. Ingestion exits non-zero for conflicts, preserves both captures and retains its first immutable payload. Inspect the report; do not round discrepancies away. Re-run `index` after new ingestion, then `embed` for changed documents. These operations are explicit, not background jobs.

## Native development and verification

Use an isolated Python 3.15 environment and Node 24.23.0. Database-free collector/profiler commands still use only the standard library; the complete application uses the pinned requirements below.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-app.txt
.venv/bin/python -m pip install --only-binary=:all: -r requirements-semantic.txt
python3 scripts/init_db_env.py
bash scripts/postgres.sh start  # use only when Compose is stopped
.venv/bin/python -m alembic upgrade head
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -v
.venv/bin/python -m alembic check

npm ci --prefix frontend
npm run lint --prefix frontend
npm run typecheck --prefix frontend
npm run build --prefix frontend

# Backend: serves built UI at http://127.0.0.1:8000, OpenAPI at /docs.
.venv/bin/python -m uvicorn contract_intelligence.server:app --host 127.0.0.1 --port 8000
# Alternatively, run Vite in another terminal (proxies /api to port 8000).
npm run dev --prefix frontend
```

For browser verification against populated genuine data:

```bash
frontend/node_modules/.bin/playwright install chromium
CI_BROWSER_URL=http://127.0.0.1:8080 npm run test:e2e --prefix frontend
```

Use `PLAYWRIGHT_BROWSERS_PATH` if choosing an isolated browser cache. Locally verified binaries are under `.cache/ms-playwright`; Node is under `.tools/node-v24.23.0-linux-x64/bin`. Neither is committed. GitHub Actions installs base application dependencies, runs real PostgreSQL tests and migrations, checks the frontend and uses **explicitly fictional** CI browser fixtures with keyword retrieval. Deterministic CI does not require live API access, model downloads or credentials. Remote workflow execution is unverified until these commits are pushed with permission.

## Evaluation and demonstrations

See [measured evaluation results and caveats](docs/evaluation.md), [API routes](docs/api.md) and [development status](docs/development-status.md).

Final verification passed 147 backend tests with real PostgreSQL, seven Chromium browser workflows, frontend lint/type checks/build and real migrations. The genuine local database contains 501 releases / 472 processes and 962 document versions. The 500-release source sample had missing supplier identifiers in 36/609 observations and absent contract end dates in 60/247 contract observations. Fresh import inserted 500 releases in 5.62 s; repeat import skipped all 500 in 2.06 s with unchanged counts.

Thirty agent-reviewed known-item queries produced recall@5 of 0.9667 keyword, 0.9667 semantic and 1.0 hybrid. These limited, non-exhaustive labels are not an independent relevance benchmark. The 100 supplier evaluation pairs are constructed synthetic cases, not verified real companies. No real-world matching-accuracy or generated-answer-quality claim is made.

```bash
.venv/bin/python -m contract_intelligence evaluate \
  --collection "$COLLECTION" --json-report data/evaluations/new-run.json
```

Retrieval labels require the matching dataset fingerprint/IDs. For a new collection, create separately reviewed labels before measuring; do not change labels to improve scores.

Demonstrate: search `cloud` or `software`; inspect source links and the history timeline; compare keyword/semantic/hybrid results; inspect an unverified supplier's aliases; choose an explicit expiry window; ask a question and inspect the labelled retrieval-only evidence. The observed `ocds-h6vhtk-066ba6` correction preserves both £45,816,132 and £45,816.13 as historical gross values, without counting two current contracts.

## Limitations and data attribution

- Collected coverage is incomplete and non-random. Core OCDS merging is supported; unknown extension arrays produce warnings. As-of views are publication-based, not complete legal/effective history.
- Supplier company numbers are source-declared and unverified. Companies House verification needs a key; optional profile caching exists, but no live verification has been performed. Fuzzy candidates require review and are never automatically merged.
- Long descriptions exceed the embedding model's 256-word-piece limit. Exact cosine scans and bounded candidate rankings suit this small local corpus; production scale is untested.
- Citation validation establishes reference existence, not entailment. No local LLM is configured. Optional generation accepts only explicitly configured loopback endpoints (`CI_LLM_URL`, `CI_LLM_MODEL`) and has not been live-evaluated. Configure a host-local model with the native backend; container loopback does not reach a model running on the host.
- No authentication or public hosting is configured. Keep this single-user application local. No paid resources or remote deployment were created.

Find a Tender data is published by the UK government under its declared [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Code is MIT-licensed; source-data terms remain separate. Raw records can contain personal contact information: keep raw captures private and ignored. Preserve originals for integrity checks. See [CI-001 source investigation](docs/data-investigation.md) for official API/OCDS links and observed source inconsistencies.
