# Local setup

The container path in the README builds the complete application. The first build downloads CPU PyTorch and other pinned packages. Ports bind to loopback: application 8080, PostgreSQL 55432.

`scripts/local.sh` starts a private rootless Podman API process for Compose. It passes the inherited OOM adjustment to avoid the observed Podman 6.2/crun 1.31 exec/health-check incompatibility without changing host settings. It builds before stopping an existing standalone project database, then reuses `contract-intelligence-pgdata`. Never run two PostgreSQL containers against that volume. Stopping the stack preserves data and model caches.

## Native development

The full dependency set was verified with Python 3.15.2 and Node 24.23.0 on Fedora 45. Use the pinned requirements; collector/profiler commands alone need only the standard library. Stop Compose before starting the standalone database.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-app.txt
.venv/bin/python -m pip install --only-binary=:all: -r requirements-semantic.txt
python3 scripts/init_db_env.py
bash scripts/postgres.sh start
.venv/bin/python -m alembic upgrade head
npm ci --prefix frontend
npm run build --prefix frontend
.venv/bin/python -m uvicorn contract_intelligence.server:app --host 127.0.0.1 --port 8000
```

The backend serves the built UI at `http://127.0.0.1:8000` and OpenAPI at `/docs`. Alternatively, run `npm run dev --prefix frontend` in another terminal; Vite proxies `/api` to port 8000. `.env.db` is read locally when `DATABASE_URL` is absent; the configuration script preserves existing credentials.

Python wheel packaging is not configured: automatic package discovery currently rejects the flat repository layout. Use the source or container workflow above.

## Optional services

- `COMPANIES_HOUSE_API_KEY`: enables the optional cached company-profile client. A profile alone does not verify a procurement alias. See [supplier matching](architecture.md#supplier-matching).
- `CI_LLM_URL`, `CI_LLM_MODEL`: explicitly configure a local OpenAI-compatible model. Only loopback endpoints are accepted. No model is automatically downloaded for generation. Use the native backend for a host-local model: container loopback cannot reach the host. Generation has not been live-evaluated.
- `HF_HOME`: optional model-cache location, default `.cache/huggingface`. `embed` permits the initial download; API queries use cached model files only.

## Verification

```bash
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -v
.venv/bin/python -m alembic check
npm run lint --prefix frontend
npm run typecheck --prefix frontend
npm run build --prefix frontend
frontend/node_modules/.bin/playwright install chromium
CI_BROWSER_URL=http://127.0.0.1:8000 npm run test:e2e --prefix frontend
```

Browser tests need populated records; use the import workflow in the README for genuine data. `PLAYWRIGHT_BROWSERS_PATH` can select an isolated browser cache. CI instead seeds explicitly fictional records using `scripts/seed_ci.py` in its own database. Do not seed fictional data into the genuine development database. CI requires neither live API access nor model downloads. Remote CI execution is separate from local verification.
