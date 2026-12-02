# Contract Intelligence

A local application for researching UK public procurement. It collects Find a Tender publications, preserves their source evidence, and lets you search contracts, inspect changes and review supplier associations.

## Features

- Bounded collection and idempotent PostgreSQL ingestion with response hashes and conflict reports.
- Publication-time history with field evidence and before/after changes.
- Conservative supplier matching, with review candidates and abstention for uncertain identities.
- Keyword, semantic and hybrid search with structured filters and source links.
- Evidence-backed questions: retrieval-only by default, with optional local model generation.

## Demo

Search over genuine Find a Tender records:

![Procurement search results](docs/screenshots/search.png)

## Tech stack

Python, FastAPI, PostgreSQL/pgvector, SQLAlchemy, Alembic, RapidFuzz, Sentence Transformers, React, TypeScript and Tailwind CSS.

## Getting started

Requires rootless Podman, a Compose provider, Python 3 and curl. The container build installs the pinned application dependencies and builds the frontend; first use needs network access for images and packages.

```bash
python3 scripts/init_db_env.py
bash scripts/local.sh up
# Open http://127.0.0.1:8080
bash scripts/local.sh status
bash scripts/local.sh down
```

The setup creates private, ignored database credentials and preserves existing configuration. `down` keeps the database volume and model cache. A fresh database is empty; import data below. Do not run the standalone PostgreSQL container against the same volume while Compose is running.

No external credentials are needed by default. Optional Companies House profile lookup requires `COMPANIES_HOUSE_API_KEY`; optional local generation requires `CI_LLM_URL` and `CI_LLM_MODEL`. Neither has been live-evaluated. See [native setup and configuration](docs/setup.md).

## Usage

Collect a bounded sample, then use the collection directory printed by the command:

```bash
bash scripts/local.sh exec python -m contract_intelligence collect \
  --limit 100 --max-pages 5 --max-seconds 180 --output data/raw/demo
COLLECTION=data/raw/demo/collection-REPLACE_ME
bash scripts/local.sh exec python -m contract_intelligence profile "$COLLECTION"
bash scripts/local.sh exec python -m contract_intelligence ingest "$COLLECTION"
bash scripts/local.sh exec python -m contract_intelligence resolve-suppliers
bash scripts/local.sh exec python -m contract_intelligence index
# Optional: download the pinned CPU model and embed collected documents.
bash scripts/local.sh exec python -m contract_intelligence embed --max-documents 1000
```

Open the UI, search `cloud` using keyword search, and follow a result to its source and history. Re-run `index` after ingestion and `embed` for changed documents. These are explicit commands, not background jobs. [Collection details](docs/collection.md) explain completion states and conflicts.

## Testing

After [native dependency setup](docs/setup.md), with PostgreSQL available:

```bash
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -v
.venv/bin/python -m alembic check
npm run lint --prefix frontend
npm run typecheck --prefix frontend
npm run build --prefix frontend
CI_BROWSER_URL=http://127.0.0.1:8080 npm run test:e2e --prefix frontend
```

Database tests use isolated schemas. Browser tests need the running populated application and Playwright Chromium; setup is documented in the native guide.

## Results

| Recorded local measurement | Result |
| --- | --- |
| Import 500 genuine releases | 5.62 s; repeat import skipped all 500 in 2.06 s |
| Recall@5 on 30 agent-reviewed known-item queries | Keyword 0.9667; semantic 0.9667; hybrid 1.0000 |

The query labels are limited and not independently reviewed. Supplier tests use synthetic pairs; no real-company matching accuracy or generated-answer quality is claimed. [Evaluation evidence and reproduction](docs/evaluation.md) contain the conditions and dataset fingerprint.

## Limitations

Coverage is incomplete and non-random. History follows collected publication dates; unknown extension arrays remain uncertain. Supplier numbers are source-declared, not legal verification. Published end dates do not predict future tenders. Embeddings truncate long descriptions; scale beyond the small local corpus is untested. Citation checks validate references, not factual support. Keep the unauthenticated application local.

See [design and retrieval details](docs/architecture.md) and [API routes](docs/api.md). Code is MIT-licensed; Find a Tender data retains its [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Keep raw captures private and ignored.
