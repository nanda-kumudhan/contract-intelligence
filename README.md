# Contract Intelligence

A local research workspace for UK public procurement. Search collected Find a Tender
records, inspect supplier associations and follow contract changes back to source evidence.

![Search and filters over genuine procurement records](docs/screenshots/search.png)

- Keyword, semantic and hybrid search with buyer, supplier, value and date filters.
- Publication history, exact published amounts and inspectable government sources.
- Conservative supplier matching: uncertain identities stay separate.
- Evidence-backed questions, with an explicit retrieval-only mode when no local model is configured.

![Contract detail and supporting evidence](docs/screenshots/evidence.png)

Python, FastAPI, PostgreSQL/pgvector, SQLAlchemy, Sentence Transformers, React,
TypeScript and Tailwind CSS. Optional generation uses an explicitly configured local model.

## Run locally

Requires rootless Podman, a Compose provider, Python 3 and curl. First build needs
network access. The setup preserves existing credentials and database records.

```bash
python3 scripts/init_db_env.py
bash scripts/local.sh up
# http://127.0.0.1:8080
```

A fresh database is empty. Collect and import a bounded sample:

```bash
bash scripts/local.sh exec python -m contract_intelligence collect \
  --limit 100 --max-pages 5 --max-seconds 180 --output data/raw/demo
# Use the collection directory printed above:
COLLECTION=data/raw/demo/collection-REPLACE_ME
bash scripts/local.sh exec python -m contract_intelligence ingest "$COLLECTION"
bash scripts/local.sh exec python -m contract_intelligence resolve-suppliers
bash scripts/local.sh exec python -m contract_intelligence index
```

Search `cloud` with keyword search, open a result and inspect its sources and history.
Filters and views remain in the URL. `bash scripts/local.sh down` stops services and
retains data. [Setup](docs/setup.md) covers source development, optional embeddings
and browser dependencies; [collection](docs/collection.md) explains import completion states.

## Verify

After native setup, with PostgreSQL available:

```bash
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -v
npm run typecheck --prefix frontend
npm run lint --prefix frontend
npm run build --prefix frontend
CI_BROWSER_URL=http://127.0.0.1:8080 npm run test:e2e --prefix frontend
```

Database tests own isolated schemas. Browser tests require populated records.
Recorded Recall@5 was **1.0000 for hybrid search on 30 agent-reviewed known-item
queries**; labels were not independently reviewed. [Evaluation evidence](docs/evaluation.md)
contains conditions, raw results and reproduction commands.

Coverage is incomplete. Published end dates do not predict future tenders, supplier
identifiers are not legal verification, and citations alone do not prove factual support.
Keep this unauthenticated application local. See [architecture](docs/architecture.md)
and [API](docs/api.md). Code: [MIT](LICENSE); source data: [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
