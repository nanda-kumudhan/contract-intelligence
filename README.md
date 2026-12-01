# Contract Intelligence

A Python collector and offline profiler for the UK government's Find a Tender OCDS API, with optional PostgreSQL storage and idempotent ingestion. It collects every procurement stage, retrieves published process histories and profiles downloaded release/record packages. It does not resolve suppliers, reconstruct records independently or provide a web application.

## Run from a checkout

Python 3.11 or newer is required. Development is verified on native Fedora using Python 3.15.2. The collector and profiler use only the standard library. Database commands need the separately installed dependencies below; collecting and profiling still work without them. Run these commands from the repository root:

```bash
python3 -m venv --without-pip .venv
.venv/bin/python -m contract_intelligence --help
.venv/bin/python -m unittest discover -v
```

`pyproject.toml` declares project metadata, optional database dependencies and the CLI entry point. Run directly from the checkout; building and distributing an installable package is not configured or tested.

## Collect a bounded sample

```bash
.venv/bin/python -m contract_intelligence collect \
  --limit 5 --max-pages 2 \
  --updated-from 2026-11-27T00:00:00 \
  --updated-to 2026-11-28T22:00:00 \
  --output data/raw/ci002-smoke
```

`--limit` is releases per page, from 1 to 100. The default is five releases per page and at most two pages. Date filters refer to the API's **last-updated** time, not the dates a contract starts or ends. The documented filter format has no timezone; server timezone and inclusive boundary semantics remain unconfirmed. With no `--updated-to`, the client freezes a cutoff from UTC before requesting page one and records its URL. Exact contents can change when the publisher updates its data.

There is intentionally no stage option: CI-001 found that `stages=award` did not behave like filtering the release tags. Pagination follows the returned cursor URL without decoding or inventing cursor values. Repeated cursors, changed requested filters and unexpected API URLs fail explicitly. Redirects are refused.

## Retrieve process history

```bash
.venv/bin/python -m contract_intelligence history ocds-h6vhtk-066ba6 \
  --output data/raw/ci002-history

.venv/bin/python -m contract_intelligence history ocds-h6vhtk-066ba6 \
  --format releases --output data/raw/ci002-history-releases
```

The default uses the verified `ocdsRecordPackages/{ocid}` endpoint, preserving the publisher's releases, compiled view and versioned view when present. `--format releases` uses `ocdsReleasePackages/{ocid}`. Records and their constituent releases are different things: a single process record can contain several historical releases.

## Limits, errors and saved evidence

Both commands accept:

| Option | Default | Meaning |
| --- | --- | --- |
| `--max-pages` | 2 | Maximum valid packages collected |
| `--timeout` | 30 | Timeout for blocking HTTP operations, seconds |
| `--max-retries` | 2 | Retries after the first attempt, maximum 10 |
| `--backoff` | 1 | Initial exponential backoff delay, seconds |
| `--max-retry-wait` | 30 | Longest retry wait allowed; longer instructions stop the run |
| `--max-seconds` | 120 | Run budget checked between network/read operations and retries |
| `--max-response-bytes` | 10485760 | Maximum body size per HTTP attempt |

The run budget is not a hard cancellation timer: a blocking I/O operation can finish after it. Requests use the smaller of the remaining budget and configured timeout; the budget is checked during body reads. Do not increase limits to work around a service's rate limiting.

429/503 responses honour `Retry-After`; other transient server/network failures use bounded exponential backoff. A wait exceeding the configured wait or remaining run budget stops the run without an early retry. 400/404 and malformed responses are not retried blindly. Successful responses require JSON package structure and release identities; optional procurement fields can be missing. This is not full OCDS schema validation.

Each invocation creates a new private `collection-*` directory under its output root, containing:

- Unmodified response bytes as `response-*.json`; HTTP-error or truncated bodies use `.body`. A malformed success body is retained but never counted as a valid package.
- `manifest.json`, written atomically, with request/source URLs, UTC retrieval timestamps, HTTP status, selected headers, byte lengths, SHA-256 hashes, attempt errors and collection totals.

Network failures without a body still have attempt metadata. Saved byte counts and hashes refer to bytes actually captured, not an inferred complete response. Oversized or interrupted bodies are labelled truncated. Existing samples are never overwritten. Unique release counts deduplicate `(ocid, release.id)` within a run; raw occurrences remain preserved. Separate runs are separate evidence captures, not a persistent deduplicated database, and differing versions are not reconciled.

A manifest's `complete: true` means only that the API supplied no next link for that request. Reaching `max-pages` prints `Status: limited`, leaves `complete: false` and preserves `next_url`. Both are successful bounded invocations (exit 0); automated consumers must inspect `complete` if they require exhaustion. Collection failures exit 1 and identify the partial manifest; invalid arguments exit 2. There is no automatic resume or collection checkpoint yet.

Raw data, `.venv`, bytecode, `.env` files and common credential files are ignored by Git. No API key is needed for these public read endpoints. Keep secrets out of command-line URLs, and do not commit downloaded datasets. Source data retains its declared Open Government Licence; this repository's code is MIT-licensed.

## Verify downloaded files

Set `COLLECTION_RUN` to the printed run directory, then verify every captured body and the release counts:

```bash
COLLECTION_RUN=data/raw/ci002-smoke/collection-REPLACE_ME \
  .venv/bin/python - <<'PY'
import hashlib
import json
import os
from pathlib import Path

run = Path(os.environ["COLLECTION_RUN"])
manifest = json.loads((run / "manifest.json").read_text())
for attempt in manifest["attempts"]:
    if "file" in attempt:
        body = (run / attempt["file"]).read_bytes()
        assert len(body) == attempt["bytes"]
        assert hashlib.sha256(body).hexdigest() == attempt["sha256"]
identities = set()
occurrences = 0
for page in manifest["pages"]:
    package = json.loads((run / page["file"]).read_bytes())
    releases = package.get("releases", [])
    for record in package.get("records", []):
        releases.extend(record["releases"])
    occurrences += len(releases)
    identities.update((release["ocid"], release["id"]) for release in releases)
assert occurrences == manifest["release_occurrences"]
assert len(identities) == manifest["unique_releases"]
print(f"Verified {len(manifest['pages'])} page(s), {occurrences} release occurrence(s), "
      f"{len(identities)} unique release(s); status={manifest['status']}")
PY
```

## Profile saved data offline

Select one collection directory, a parent containing several collections, or a single JSON package:

```bash
.venv/bin/python -m contract_intelligence profile data/raw/sample.json
.venv/bin/python -m contract_intelligence profile data/raw/ci002-recheck

# Select a new filename; existing reports and input files are never overwritten.
.venv/bin/python -m contract_intelligence profile data/raw/ci002-recheck \
  --json-report data/profiles/my-profile.json
```

This command makes no HTTP requests. It recursively reads `.json` files, fingerprints each with SHA-256, recognises collector manifests as metadata and ignores `.body` captures. Reports default to a fresh file in ignored `data/profiles/`. Keep reports outside the input directory so later scans do not mistake them for packages. All original downloaded bytes remain unchanged.

The terminal summary shows totals, release tags, missingness fractions and examples of processes with multiple historical releases. The JSON report includes full metric definitions, input hashes, all multi-release process IDs, differing payload identities, source collection states and issues with file/JSON locations.

### Counting rules

- **Release occurrences** count all identifiable entries in `releases[]` and `records[].releases[]`. `(ocid, release.id)` identifies a unique release; copies of that identity are duplicate occurrences. Distinct release IDs under the same OCID are legitimate historical versions. Empty records contribute their OCID, even without releases.
- **Compiled and versioned views** are never traversed or counted. Record-level metadata is not a release. Root-level release `extensions` metadata is ignored when comparing repeated identities, because CI-001 observed it being added by the record endpoint.
- **Differing payloads under one identity** are flagged and excluded from entity/tag/missingness statistics instead of choosing one payload. Identity and history totals still include them. Comparison preserves decimal precision; differing payloads are not automatically interpreted as business changes.
- **Buyer, supplier, award and contract observations** use deduplicated, unambiguous releases. Repeated appearances across historical releases remain separate observations, not distinct companies or latest contract states. JSON also reports distinct local references scoped by OCID; award/contract numeric and string IDs remain distinct.
- **Supplier observations** combine role=`supplier` parties and award supplier references, once per local party ID per analysed release. Each reference or role supplier lacking a usable local ID is an additional observation. Unresolved references remain in the denominator. A `removedSupplier` role alone does not count as an awarded supplier.
- **Tag counts** count each tag at most once per analysed unique release; releases can have several tags, so tag totals can exceed the release count.

| Missing/unusable metric | Numerator condition | Denominator |
| --- | --- | --- |
| Supplier identifiers | Neither a primary nor additional identifier has non-empty string `scheme` and `id`; a display ID alone does not qualify | Supplier observations, including unresolved references |
| Contract values | No finite numeric `value.amount` or `value.amountGross` together with a non-empty currency string | Contract objects across analysed unique releases |
| Contract expiry dates | No valid timezone-aware date-time at `contracts[].period.endDate` | The same contract observations |

Zero and negative monetary amounts are valid observations; booleans and numeric strings are unusable. A structured identifier is not necessarily a Companies House number or externally verified identity. Award/lot periods, durations and extension limits do not substitute for a contract end date. A reported end date does not predict an upcoming tender.

Missing/null optional arrays contribute zero observations. Therefore the report also counts releases without contract observations; missingness among published contract objects does not measure coverage among all procurement notices. A zero denominator produces JSON `null` and terminal `N/A`, rather than a misleading 0%.

Malformed files, unidentifiable releases and invalid optional containers are reported; valid neighbouring files/entries remain usable. Symlinks and files over 32 MiB are not loaded. Profiling status `partial` exits 1 while still writing a JSON report; `complete` exits 0 and means only that the selected local files were processed without flagged issues or differing identities. A source collector run may still be limited or failed, which is shown separately. A missing input or an existing report destination exits 1 without overwriting files. This is not full OCDS validation or independent historical reconstruction.

### Larger sample and observed results

The following bounded collection was executed for CI-003; use the run directory printed by the collector for profiling:

```bash
.venv/bin/python -m contract_intelligence collect \
  --limit 100 --max-pages 5 --updated-to 2026-11-28T22:00:00 \
  --max-seconds 180 --output data/raw/ci003-500

.venv/bin/python -m contract_intelligence profile \
  data/raw/ci003-500/collection-REPLACE_ME
```

The actual five-page sample contained **500 unique releases, 472 OCIDs and 21 processes with multiple release IDs**. It had no duplicate identities, no differing same-identity payloads and no profiling issues. Across those unique releases:

| Observed measure | Result |
| --- | --- |
| Buyer / supplier observations | 488 / 609 |
| Award / contract observations | 581 / 247 |
| Supplier identifiers missing/unusable | 36/609 (5.91%) |
| Contract values missing/unusable | 7/247 (2.83%) |
| Contract end dates missing/unusable | 60/247 (24.29%); all 60 absent/empty, none malformed non-empty |
| Releases without contract observations | 274/500 |

An independent calculation checked those statistics, all five response hashes and manifest counts. The collector reached its page limit, so this is a bounded, non-random sample, not a population estimate or complete history.

The previously downloaded five-release sample produced five unique releases, 19 award observations and one contract observation. The earlier two-release record package correctly produced one multi-release process, without counting its compiled/versioned views. Profiling the overlapping CI-002 list and history captures produced 12 occurrences, 11 identities and one duplicate. That duplicate has slightly different decimal representations across endpoints (`38180.11` versus `38180.110000000001`, for example); it is explicitly flagged and excluded from field-quality rates, without rounding away the evidence.

## CI-004: local PostgreSQL foundation

Python 3.15.2 was checked before installation: public PyPI provides compatible wheels for SQLAlchemy 2.1.9, Psycopg/Psycopg Binary 3.3.9 and Alembic 1.20.1. They were installed only in `.venv`, without replacing system Python or installing host PostgreSQL packages. `requirements-db.txt` pins the verified direct and transitive dependencies; database support is optional in `pyproject.toml`.

```bash
.venv/bin/python -m ensurepip --upgrade
.venv/bin/python -m pip install --only-binary=:all: \
  --index-url https://pypi.org/simple -r requirements-db.txt
.venv/bin/python scripts/init_db_env.py
bash scripts/postgres.sh start
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -m alembic check
```

`init_db_env.py` creates a random password and a mode-0600, ignored `.env.db`; an existing file is preserved. `.env.example` contains placeholders only. Database settings come from `DATABASE_URL` or, for local convenience, the `DATABASE_URL` line in `.env.db`. Do not print or commit this file. Keep the URL password consistent with the container's initial credentials; changing an environment file does not change a password in an existing database volume.

`postgres.sh` uses **rootless Podman**, a named project volume and an official PostgreSQL image pinned by digest. The actual server reports PostgreSQL **18.7**. It exposes only `127.0.0.1:55432`, waits for readiness, reuses this project's existing container and does not alter host packages, services, SELinux or firewall settings. `bash scripts/postgres.sh status` shows its listener; `stop` stops it without deleting the volume. There is no automatic volume deletion or credential reset. A shell script is sufficient configuration for this single-container milestone; no Compose provider or Docker daemon is required.

### Schema and important decisions

```mermaid
erDiagram
    procurement_process ||--o{ procurement_release : history
    procurement_release ||--o{ party : snapshots
    party ||--o{ party_identifier : identifies
    party ||--o| buyer : referenced_by
    procurement_release ||--o| tender : estimates
    procurement_release ||--o{ award : awards
    award ||--o{ award_supplier : suppliers
    party ||--o{ award_supplier : referenced_by
    award |o--o{ contract : relates_to
    procurement_release ||--o{ contract : contracts
    procurement_release ||--o{ release_source : provenance
    source_response ||--o{ release_source : captures
    procurement_release ||--o{ release_conflict : conflicts
    source_response ||--o{ release_conflict : evidence
```

- A process is identified by OCID. `(ocid, release_id)` has a database uniqueness constraint. Each release stores its publication date, tags, original structured JSONB payload and canonical payload hash. JSONB preserves values, not original whitespace/key order; original response bytes remain on disk with their separate SHA-256.
- Party, award and contract rows are **release snapshots**. Composite foreign keys include `release_pk`, so local IDs cannot link unrelated processes or historical versions. Award/contract keys use JSON scalar encoding internally: string `"1"` and integer `1` remain distinct. The original identifier remains in the payload.
- `buyer` points to a party snapshot. `award_supplier` links an award and its party snapshots. `contract.award_id` links within the same release. Missing optional values and dates remain SQL NULL.
- The real sample has ten contract references to awards not embedded in that release. Such awards are marked `reference_only=true`, with no fabricated status, value or supplier. Missing party details behind explicit references likewise create marked reference-only rows. A reference is not evidence of a fully published award or entity match.
- Tender estimates, award values and contract values have separate columns/tables. Net and gross amounts use unconstrained PostgreSQL `NUMERIC`, preserving exact decimals without a fixed scale or rounding. Currency stays separate; invalid non-empty currency codes fail constraints. Negative concession values are permitted.
- Contract start/end/signing dates use `TIMESTAMPTZ`. Offsets normalise to UTC in queries; original strings remain in JSONB. No end dates are inferred from durations, tender deadlines or maximum extension dates.
- `source_response` records URL, UTC retrieval time, byte count, hash and original path. `release_source` adds a JSON pointer into that response. A separate conflict row traces an alternative payload without updating the accepted release.
- Append-only PostgreSQL triggers reject UPDATE/DELETE on snapshots, provenance and conflicts. Foreign keys, local uniqueness, non-empty identifiers, hash checks and currency checks run in the database. Indexes cover process/publication date, contract end date, identifier scheme/number and source hash. No full-text/vector index or compiled latest-state model is introduced.

`models.py` contains the SQLAlchemy models. `migrations/versions/0001_initial.py` contains a frozen schema migration, not a call to whatever ORM metadata happens to exist later. Alembic's version ledger is explicitly excluded from application-schema comparison; business-table drift remains tested. The database has twelve application tables plus Alembic's ledger. Normal application writes are append-only; this is not a tamper-proof archive against a database administrator.

## CI-005: transactional, idempotent ingestion

Ingestion requires a collector directory with provenance manifests, rather than inventing URLs or retrieval timestamps for standalone JSON files. It uses only validated manifest pages, verifies byte lengths and SHA-256 before reading releases, rejects external file paths/symlinks and never traverses compiled/versioned record views.

```bash
.venv/bin/python -m contract_intelligence ingest \
  data/raw/ci003-500/collection-ty05k119

# Repeating the exact same capture skips existing business records.
.venv/bin/python -m contract_intelligence ingest \
  data/raw/ci003-500/collection-ty05k119

.venv/bin/python -m contract_intelligence ingest \
  data/raw/ci002-recheck/history/collection-im8mgsl2
```

Replace these paths with collection directories available on your machine. `--json-report NEW_PATH` optionally saves the same summary printed to the terminal; existing paths are rejected before database writes. Use a new destination on each invocation.

Each release and all its related rows use one `engine.begin()` transaction. A failed insert rolls back source/process rows newly created in that transaction, parties, identifiers, relationships and monetary records. Other valid releases can still be imported. Parameterised PostgreSQL inserts use `ON CONFLICT DO NOTHING` and the unique release identity; identical release hashes produce `skipped` without duplicating business rows. New captures may add provenance for an existing release; repeating the same capture does not add even provenance rows.

Canonical hashing uses exact decimal values and deterministic object-key ordering. It excludes only release-level `extensions`, an observed record-endpoint metadata difference. A changed payload under the same identity produces `conflicting`, with incoming JSONB/hash and source provenance stored separately. No accepted payload or historical child rows are overwritten or rounded. Different release IDs under the same OCID are inserted as history.

The report distinguishes `inserted`, `skipped`, `conflicting`, `failed` releases, and `failed_inputs` for files/manifests that could not be enumerated safely. Exit 0 means no ingestion failure or conflict; conflicts and failed inputs/records exit 1. Source collection completeness is reported separately: a limited collection can be imported successfully without claiming a full backfill. Missing optional arrays/fields are allowed; malformed non-empty values, invalid required IDs and broken inputs fail explicitly. Unusable optional supplier identifiers are not manufactured.

### Actual execution results

The genuine 500-release sample and its saved history were imported into the running PostgreSQL database:

| Import | Inserted | Skipped | Conflicting | Failed |
| --- | --- | --- | --- | --- |
| First 500-release import | 500 | 0 | 0 | 0 |
| Same directory again | 0 | 500 | 0 | 0 |
| Saved two-release process history | 1 | 0 | 1 | 0 |

Every application table count was unchanged by the repeat import, including provenance and conflict tables. The history response contained the previously observed same-identity decimal representation difference, so that occurrence was flagged without replacement; the earlier historical release was added.

| Final table | Actual rows |
| --- | --- |
| Processes / releases | 472 / 501 |
| Parties / party identifiers / buyers | 1,265 / 1,533 / 489 |
| Tenders / awards / contracts | 501 / 592 / 248 |
| Award–supplier links | 819 |
| Source responses / release-source links / conflicts | 6 / 501 / 1 |

The award count includes **ten reference-only rows**, so it differs from the profiler's count of published award observations. Snapshot counts are not counts of distinct companies, current contracts or actual spend.

The executed historical query returned:

```text
release_id    published_at (UTC)       amount_gross GBP
023791-2026   2026-03-17 08:07:30       45816132
112825-2026   2026-11-28 00:31:43       45816.13
```

`sql/examples.sql` contains the read-only queries actually executed for process histories, suppliers/identifiers, separate value types, the correction and source traceability:

```bash
podman exec -i contract-intelligence-postgres \
  psql --username contract_intelligence --dbname contract_intelligence \
  -v ON_ERROR_STOP=1 < sql/examples.sql
```

Local execution evidence is saved under ignored `data/profiles/ci005-first.json`, `ci005-repeat.json`, `ci005-idempotence.json`, `ci005-history.json` and `ci005-verification.json`. Original downloaded files remain unchanged.

### Database tests and limitations

```bash
# Database-free checks; PostgreSQL cases are explicitly skipped.
.venv/bin/python -m unittest discover -v

# Entire suite, including real PostgreSQL integration tests. No SQLite substitute.
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest discover -v
.venv/bin/python -m alembic check
```

The final verified run passed **109 tests: 86 database-free tests and 23 real PostgreSQL integration tests**, with no skipped tests when `CI_RUN_DB_TESTS=1`. Alembic reported no schema drift. Integration tests create and migrate a fresh `ci_test_<uuid>` schema per test and remove only that schema. They test uniqueness, scoped relationships, immutability, exact JSONB/NUMERIC, repeated imports, conflicts, hash mismatch, missing optional fields, multiple awards/contracts, real constraint-failure rollback, CLI behaviour and the observed gross-value correction. Synthetic fixtures are labelled; genuine imports and SQL queries are separate verification. Schema-drift tests must still detect business-table changes.

The database test URL uses the same private local configuration, but the tests never truncate or delete the public application tables. Host-network restrictions can require outside-sandbox execution for both PostgreSQL and public API checks. This is an execution boundary, not a need to expose the database publicly.

Remaining limitations: no automatic migration/ingestion daemon, cross-process global entity resolution, full extension-aware schema validation, latest-state reconstruction or automatic conflict resolution. Sparse releases remain sparse snapshots. Lot-level fields and other unnormalised extensions remain in JSONB. Raw files must be retained for byte-for-byte provenance; no external archive is provided. Password rotation, backups and deployment are outside these local milestones.

## Code and tests

`client.py` builds API URLs and handles HTTP, timeouts and retries. `collector.py` validates essential structure, follows pagination and preserves evidence. `profiler.py` reads saved JSON, deduplicates release identities, computes observations and writes reports. The collector and profiler share decimal-preserving JSON parsing. `cli.py` dispatches commands; profiling does not construct an HTTP client. `python -m contract_intelligence` calls that CLI.

`database.py` loads private environment configuration and configures exact JSON serialization; `models.py` defines immutable release snapshots and relationships. `ingest.py` verifies saved provenance, validates each release, inserts a transaction and reports its outcome. Database imports are lazy in the CLI so the original collector/profiler remain usable without database dependencies.

All automated HTTP responses in `tests/` are explicitly synthetic and mocked; the test suite does not use the live API. Tests cover byte preservation, provenance, bounded pagination, repeated cursors, incomplete runs, process history, malformed JSON, optional fields, HTTP failures, timeouts and retry rules. Live smoke checks are separate commands above.

Profiler tests cover duplicates versus history, record views, conflicting identities, missingness denominators, malformed inputs/metadata, empty datasets, read-only input preservation and terminal/JSON output. Run the entire suite with `.venv/bin/python -m unittest discover -v`.

See [CI-001](docs/data-investigation.md) for observed field limitations and official sources: [release API](https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsReleasePackages), [record API](https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsRecordPackages), and [OCDS](https://standard.open-contracting.org/latest/en/primer/releases_and_records/).

Learning exercise: explain why two copies of one release produce one duplicate, while two different release IDs for the same OCID produce history. Then explain why 60 missing end dates out of 247 contract observations does not mean 60 out of 500 procurements lack an end date.
