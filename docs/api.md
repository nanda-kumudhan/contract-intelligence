# Local HTTP API

```bash
.venv/bin/python -m uvicorn contract_intelligence.server:app --host 127.0.0.1 --port 8000
curl --fail 'http://127.0.0.1:8000/api/search?q=cloud&limit=5'
```

OpenAPI and interactive documentation: `http://127.0.0.1:8000/docs`.

- `/api/health`: database connectivity and model configuration status.
- `/api/search`: keyword, semantic or hybrid retrieval, stable pagination and structured filters.
- `/api/documents/{id}`: one evidence-backed document version, exact source payload and source references.
- `/api/processes/{ocid}/history`: publication-time reconstruction, changes and evidence; optional `as_of` timestamp.
- `/api/suppliers` and `/api/suppliers/{id}`: source-number entities, original aliases, evidence and verification status.
- `/api/expiry`: contract-only research requiring an explicit published end-date window.
- `/api/aggregate`: deterministic net-value sums and counts, separated by currency and document kind.
- `POST /api/ask`: question, optional search settings/filters; generated output only when a local provider is explicitly configured.

Search query parameters are defined by the Pydantic `SearchParams` model. Monetary ranges require a currency; dates require timezones. Amounts are exact decimal strings, with no fixed display scale. Nested source values retain exact precision. Publication ranges select reconstructed version dates, not contract-effective dates. Gross amounts remain available in source evidence but are not substituted into net-value filters or totals.

The single-user local service has no authentication and must remain bound to loopback. CORS permits only the local Vite origins. Errors do not expose SQL parameters, credentials or internal stack traces. Model calls use bounded contexts and timeouts; no arbitrary SQL, shell or model tools are exposed. Exact aggregation applies explicit filters rather than interpreting natural-language financial questions.

API tests run actual shared components against isolated PostgreSQL schemas. Live HTTP smoke checks additionally verified genuine search results, source links, the two-release correction history, supplier profile status and retrieval-only questions.
