# Source data investigation

Observed on 28–29 November 2026. These source observations informed the collector; later implementation is documented in [collection.md](collection.md).

## Conclusion

**Collecting genuine Find a Tender JSON is feasible with the existing Python environment.** The inspected data supports exact supplier identifiers in some cases, contract periods and real amendment history. It does not support treating every notice as a complete contract, assuming every supplier has a company number, or promising comprehensive expiry predictions.

Evidence labels used below: **observed** means inspected locally or returned by a live request; **documented** means stated by the linked official documentation; **proposed** means a design recommendation, not implemented behaviour. These small, deliberately selected checks do not establish population-wide data quality or completeness.

## API contract and limitations

**Documented:** the [developer overview](https://www.find-tender.service.gov.uk/Developer/Documentation) offers OCDS JSON, mapped to 1.1.5 with extensions, and daily XML downloads. The saved JSON declares version `1.1`, the package's major/minor version, and ten extensions. Read-only data access is separate from eSender submission services.

The [release-package API](https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsReleasePackages) documents:

| Request element | Supported meaning |
| --- | --- |
| `GET /api/1.0/ocdsReleasePackages` | Retrieve release packages; no request body |
| `limit` | Integer 1–100; default 100 |
| `cursor` | Continuation token; maximum length 300 |
| `updatedFrom`, `updatedTo` | Earliest/latest **last-updated** time, formatted `YYYY-MM-DDTHH:MM:SS` |
| `stages` | Documented values: `planning`, `tender`, `award` |
| Path suffix `/112825-2026` | Filter by notice ID |
| Path suffix `/ocds-h6vhtk-066ba6` | Filter by procurement process |
| Errors | Unknown parameter names: 400. For 429/503, wait for the documented `Retry-After` seconds before another request |

**Observed:** the sample includes `links.next`, containing a cursor and a fixed `updatedTo=2026-11-28T22:10:48`. Following that complete URL returned another five releases. This matches the [OCDS pagination extension](https://extensions.open-contracting.org/en/extensions/pagination/master/). Treat the cursor as opaque; follow `links.next` rather than constructing page numbers. No next link was present in the inspected two-release process response.

**Documented separately:** [record packages](https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsRecordPackages) accept an OCID path suffix, document no query parameters, and return records; an unknown process is documented as 404. Do not assume release-list pagination parameters work on this endpoint.

**Unverified:** timestamp timezone and boundary inclusivity, default ordering guarantees, cursor lifetime/snapshot consistency, sustainable request rate, historical coverage, and deletion/backfill behaviour. The reviewed documentation states no numerical rate quota or completeness guarantee. Do not interpret API update times as contract effective dates. No deliberate rate-limit, failure or load test was performed.

### Bounded live checks

Seven unauthenticated GET requests were made for this ticket; all returned HTTP 200. Times below are UTC. Additional payloads and request metadata were retained only temporarily under `/tmp/ci001-live`, not added to the repository.

All relative URLs in this table use `https://www.find-tender.service.gov.uk/api/1.0/`. Window `W` means exactly `updatedFrom=2026-11-28T00:00:00&updatedTo=2026-11-28T22:00:00`.

| Request | Requested at | Observed result |
| --- | --- | --- |
| Saved sample's full `links.next` | 28 Nov 22:23:00 | 5 releases, 66,104 bytes; IDs `112823-2026` through `112819-2026`; another next link |
| `ocdsReleasePackages/ocds-h6vhtk-066ba6` | 28 Nov 22:23:03 | 2 releases, 15,143 bytes; no next link |
| `ocdsRecordPackages/ocds-h6vhtk-066ba6` | 28 Nov 22:23:03 | 1 record, 77,829 bytes; two releases, `compiledRelease` and `versionedRelease` |
| `ocdsReleasePackages?limit=1&W&stages=award` | 28 Nov 22:23:04 | Empty releases array, 1,676 bytes |
| `ocdsReleasePackages?limit=1&W` | 29 Nov 18:15:41 | Release `112828-2026`, with `award` and `contract` tags; next link |
| `ocdsReleasePackages?limit=1&stages=award` | 29 Nov 18:15:41 | Release `112818-2026`, dated 27 Nov, with `award` and `contract` tags; next link |
| Repeat `ocdsReleasePackages?limit=1&W&stages=award` | 29 Nov 18:19:41 | Still empty; identical payload hash to the first filtered request |

**Finding:** the award-stage filter did not behave like a simple membership check against `release.tag` in these observations. Its underlying classification remains unknown; this is not proof of an API defect. The collector omits stage filtering because these observations remain unreconciled.

## Saved sample: actual findings

`data/raw/sample.json` is 45,205 bytes. SHA-256:

```text
1bf3495820956e7779c6ab04deb38138dc9ddc6d7c0fae0f87eec1abef1609a4
```

It contains five releases for five distinct OCIDs, eight parties, 19 award entries and one contract entry. There are no duplicate `(ocid, release.id)` pairs. All buyer references, supplied award-supplier references and the single contract-to-award reference resolve within their respective releases. This is structural inspection, not full schema validation.

| Release ID | Observed contents / issue |
| --- | --- |
| `112828-2026` | UK6 award notice; one pending award with a supplier, value and period; `contract` tag but no `contracts` array |
| `112827-2026` | UK4 tender update; amendments and lot-level period, renewal and option information; no awards or contracts |
| `112826-2026` | UK4 tender; tender value is GBP 30,000 while its sole lot reports AED 30,000; unresolved currency discrepancy |
| `112825-2026` | UK7 update; one active award and one active contract; supplier lacks a structured registration identifier; value correction described in an amendment |
| `112824-2026` | UK15 dynamic-market modification; 17 award entries with amendments but no `suppliers` or `value` fields; one party has role `removedSupplier` |

Only two sample award entries include supplier references and only one includes an award value. These are counts of entries in these releases, not counts of unique awarded contracts. Empty `buyerID` arrays occur twice and that field is absent three times; use `buyer.id` and party references instead. A tender ID includes trailing whitespace; preserve it as published and do not use it as the process identity.

### A real historical correction

**Observed:** process `ocds-h6vhtk-066ba6` returns the following history for contract `1`, linked by `awardID: "1"`:

| Release / publication time | `contracts[0].value.amountGross` | `value.amount` / currency |
| --- | --- | --- |
| `023791-2026`, 17 Mar 2026 08:07:30Z | 45,816,132 | 38,180.11 GBP |
| `112825-2026`, 28 Nov 2026 00:31:43Z | 45,816.13 | 38,180.11 GBP |

The later amendment explains that the gross value's decimal point was missing. The compiled record contains the corrected value; the versioned record attributes both gross values to their source releases. This demonstrates reconstruction for **one process**, not the completeness of every process history. The [live process record](https://www.find-tender.service.gov.uk/api/1.0/ocdsRecordPackages/ocds-h6vhtk-066ba6) can change as further notices are published.

The release-package response orders these two releases newest first; the record's history orders them oldest first. The record also adds release-level `extensions` metadata. Do not rely on array position or treat representation-only differences between endpoints as business amendments.

## Relationships and useful fields

**Documented:** an OCID identifies a process; multiple releases describe its evolution. A record aggregates its releases, with compiled/versioned views. See the [OCDS primer](https://standard.open-contracting.org/latest/en/primer/releases_and_records/) and [record reference](https://standard.open-contracting.org/latest/en/schema/records_reference/).

| Relationship / purpose | Fields and interpretation |
| --- | --- |
| Process and release | Group by `ocid`; identify a release by `(ocid, id)`. [Identifier scopes](https://standard.open-contracting.org/latest/en/schema/identifiers/) also make award/contract IDs process-local. |
| Buyers and suppliers | Resolve `buyer.id` and `awards[].suppliers[].id` against `parties[].id` in the release. Party references are not automatically company-registration identifiers. |
| Contract to supplier | Follow `contracts[].awardID` to `awards[].id`, then award supplier references to parties. Do not assume one supplier, award or contract per process. |
| Supplier matching | Inspect `parties[].identifier.scheme/id`, `additionalIdentifiers`, `name` and `address`. Preserve identifier strings, including leading zeros. |
| History and evidence | Retain `date`, `tag`, entity IDs, amendments, document URLs, package metadata and every original response. Publication date and retrieval time are separate facts. |
| Values | Keep tender estimates, lot values, award values and contract values separate, with currency and source path. Do not sum repeated releases or add award and contract values together. |
| Periods | Prefer `contracts[].period.endDate` as a reported contract end date; separately label `awards[].contractPeriod` and `tender.lots[].contractPeriod` as award/planned periods. |

The [release reference](https://standard.open-contracting.org/latest/en/schema/reference/) defines the award/contract links and period meanings. A `maxExtentDate` is an extension limit, not evidence that an extension occurred; `tenderPeriod.endDate` is a bid deadline, not contract expiry. The [UK extension](https://raw.githubusercontent.com/cabinetoffice/ocds_uk_extension/main/release-schema.json) defines `amountGross` as including taxes and `noticeType` as a finer classification than document type. Use decimal arithmetic for money and retain the original currency/tax fields.

**Observed matching evidence:** supplier `GB-COH-10685266` has primary scheme `GB-COH`, ID `10685266`, and an additional GB-PPON identifier. This supports an exact-identifier candidate, not an externally verified Companies House match. Supplier `GB-FTS-177398` has a name/address but no `identifier` object; it must not be assigned a company number from its display ID. The removed supplier has a GB-PPON identifier but is not evidence of a new award. No fuzzy matching or Companies House calls were performed.

**Observed date evidence:** contract `1` reports signing on 13 March 2026, publication on 17 March, a start on 1 April, and an end of `2027-03-31T23:59:59+01:00`; its correction was published in November. Another award reports an end in December 2029 and a maximum extent in December 2030, without a contract object. Preserve these distinctions and timezone offsets; none establishes a future re-tender date.

## Limits of the investigation

- **Coverage:** two five-release pages, targeted one-release probes and one process history cannot establish UK-wide completeness, historical retention, pre-/post-format coverage or supplier-identifier availability rates. Broader stratified sampling is a later task.
- **Filtering:** reconcile the observed stage discrepancy; confirm timestamp timezone, update semantics, boundary overlap and late/backfilled notices before incremental collection is trusted.
- **Quality:** currency discrepancies, gross-value corrections, missing identifiers, amendment-only releases and removed suppliers require explicit flags. Do not silently repair or infer missing facts.
- **History:** full extension-aware schema validation and independent reconstruction remain untested. Missing fields and explicit nulls have different roles in OCDS merging. Retain raw evidence before any normalisation.
- **Expiry:** a published period is evidence of a stated end date, not proof of actual completion, renewal or an upcoming tender. Missing end dates stay unknown; duration-only periods need explicit assumptions before deriving dates.
- **Licensing and handling:** the sample declares Open Government Licence v3.0. Preserve attribution and source links; the repository's MIT licence does not replace source-data terms. Public notices can include personal contact information; no contact details are reproduced here. Raw datasets and credentials must remain outside commits.
- **Reproducibility:** the existing sample has no retrieval manifest. Its URI cutoff and package publication date do not establish the exact download time. Temporary probe captures are not durable fixtures; the report records observations, not a replayable archive.
