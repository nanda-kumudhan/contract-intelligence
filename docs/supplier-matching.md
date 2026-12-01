# Supplier identity

Immutable parties are release-scoped observations. `supplier_entity` groups only unambiguous source-declared GB-COH company numbers; `supplier_alias` links observations without altering their original names. These associations remain **unverified** until corroborated externally. Other identifier schemes are not treated as Companies House numbers. Conflicting identifiers and absent evidence remain unresolved.

`matching.match_pair` reports exact identifier associations, review candidates or abstentions. Normalised names require matching postcodes even to become candidates. RapidFuzz similarity ≥94 plus the same postcode is a review candidate, not an automatic merge or a calibrated probability. Different company numbers override similar names. No fuzzy candidates are automatically assigned to canonical entities.

The genuine local dataset produced 610 supplier observations: 402 associated by source-declared company number and 208 abstentions. These are observations across historical releases, not counts of legal companies or measured matching accuracy. No live Companies House verification has been performed.

`CompaniesHouseClient.profile` is optional: configure `COMPANIES_HOUSE_API_KEY` outside Git. It uses the [company profile endpoint](https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/company-profile/company-profile), caches profiles privately for 24 hours, checks response identity and records hashes/source URLs. Serial requests are spaced 0.6 seconds apart; 429 stops rather than bypassing the [600 requests per five minutes limit](https://developer.company-information.service.gov.uk/developer-guidelines/). Multiple concurrent client instances are not supported for bulk verification. Procurement source numbers remain explicitly unverified; fetching a profile alone does not establish that a procurement alias represents that company.

```bash
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m contract_intelligence resolve-suppliers
CI_RUN_DB_TESTS=1 .venv/bin/python -m unittest tests.test_matching -v
```

Tests use explicitly synthetic identities and do not establish real-world precision or recall. Review exercise: construct a case where two subsidiaries share a postcode and similar names. Explain why a review candidate must not be silently merged.
