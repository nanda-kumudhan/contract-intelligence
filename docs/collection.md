# Collection and profiling contracts

The collector and profiler remain standard-library commands; database/web dependencies are loaded only for commands that need them. `python3 -m contract_intelligence --help` lists commands.

The verified API endpoints are `https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages` and the release/record package endpoints for a specific OCID. List parameters support `limit` (1–100), `updatedFrom`, `updatedTo` and returned cursor links. Stage filtering is deliberately omitted because of the observed inconsistency documented in CI-001. Cursor links must retain fixed filters, use the expected HTTPS API origin/path and not repeat. Redirects are refused.

Collection defaults to five releases per page, two pages, a 30-second blocking operation timeout, two retries, and a 120-second run budget checked between I/O operations. `--max-seconds` is not a hard cancellation timer. `--max-retry-wait` bounds Retry-After/backoff waits; it does not retry before a server's requested delay. 429/500/502/503/504 and transient network failures have bounded retries. Ordinary 400/404 and malformed JSON are not blindly retried. Attempt bodies are capped by `--max-response-bytes` (10 MiB default).

Each invocation creates a private `collection-*` directory. Atomic manifests record successful pages, failed attempts, exact source URLs, UTC retrieval timestamps, HTTP status, selected headers, saved byte counts and SHA-256 hashes. Successful original bodies use `response-*.json`; failed/truncated bodies use `.body`. Malformed success bodies remain preserved but never become valid pages. Missing bodies still have attempt metadata. Existing raw captures are never overwritten.

A `complete` run means the API returned no next link **for that request**, not complete historical coverage. A cap produces `limited` with `complete: false` and a next URL. Both are successful bounded CLI invocations; ingestion/profile reports disclose source state. Failures exit non-zero. There is no automatic resume or daemon.

## Offline profile definitions

The profiler reads release packages and `records[].releases[]`; it never counts compiled or versioned record views. `(ocid, id)` is a release identity. Repeated occurrences are duplicates; multiple different IDs under an OCID are historical versions. Repeated identities with different payloads are reported and excluded from field-quality statistics, rather than arbitrarily picking one. Only root `extensions` metadata is excluded from equality because endpoints add it differently. Exact decimal differences remain conflicts.

Buyer, award, contract and supplier statistics count deduplicated unambiguous **release observations**, not current business entities. Supplier observations union supplier-role parties and award supplier references within a release. Unresolved references remain in the denominator; a removedSupplier role alone does not count. Distinct local references are separately scoped by OCID. Tags count once per analysed release per tag.

| Metric | Missing/unusable condition | Denominator |
| --- | --- | --- |
| Supplier identifier | Neither primary nor additional identifiers contain non-empty string scheme and ID | Supplier observations, including unresolved references |
| Contract value | Neither finite numeric amount nor amountGross together with non-empty currency | Contract objects in analysed unique releases |
| Contract end date | No usable timezone-aware `contracts[].period.endDate` | The same contract observations |

Zero/negative values are retained; booleans and numeric strings are not valid numeric observations. A structured identifier need not be a Companies House number or externally verified. Contract dates are not inferred from awards, lots, duration or extension limits. Releases without any contract objects are counted separately. Zero denominators produce null/N/A rather than 0%.

Malformed files and invalid optional structures produce issues while valid neighbours remain usable. Symlinks and files over 32 MiB are refused. Reports contain fingerprints, source states, definitions and full issue locations. `profile --json-report` writes a new file exclusively; it cannot overwrite source data. Put reports outside the scanned input directory. A partial profile exits 1 while still preserving its report.

## Integrity and provenance

For a selected collection, inspect `manifest.json` and recompute each attempt's byte count and SHA-256 before trusting it. Ingestion does this automatically and rejects mismatches, unsafe paths, unsupported source URLs, symlinks or absent provenance. Standalone historic `sample.json` has no manifest and is suitable for profiling, not fabricated-provenance ingestion.

Original raw bytes are the integrity evidence. JSONB preserves parsed values, not whitespace or key order. Keep raw data/private contact details, reports, credentials and caches ignored. The source-data Open Government Licence remains separate from the project's MIT code licence.
