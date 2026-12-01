# Reconstructing collected history

`history.reconstruct` orders releases by publication timestamp and merges objects rather than replacing a process with its newest partial release. Explicit nulls withdraw values; absent fields retain earlier evidence. Core identifier arrays merge by typed local ID, while whole-list fields replace. Empty identifier arrays do not delete earlier objects. Equal publication timestamps use release-ID order with an uncertainty warning. Contract dates are source values, not publication timestamps.

The rules in `merge_rules.json` were extracted from the [OCDS 1.1.5 release schema](https://standard.open-contracting.org/schema/1__1__5/release-schema.json); its URL and SHA-256 are recorded there. See the [official merge routine](https://standard.open-contracting.org/latest/en/schema/merging/). This implementation reconstructs a working core state, not a standards-compliant compiled/versioned package. Unknown extension arrays use whole-list replacement and produce explicit warnings. Extension-aware compilation is a remaining limitation.

Evidence paths use JSON Pointer escaping for object fields and `@<JSON-encoded ID>` segments for array identities. They remain stable when array order changes; they are not ordinary positional JSON Pointers. Each leaf records the supporting release ID. Changes retain before/after values and publication timestamps, including explicit withdrawals. Source URLs, response hashes and original response locations accompany database history results. Conflicting captures produce an additional warning; the first immutable imported release remains authoritative locally.

Missing historical coverage is always disclosed. An as-of view means “known from collected publications at this timestamp”, not a claim about the complete legal or effective state. Neither current nor historical contract end dates predict future tenders.

```bash
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6
.venv/bin/python -m contract_intelligence reconstruct ocds-h6vhtk-066ba6 \
  --as-of 2026-04-01T00:00:00Z
```

Learning exercise: remove `value` from a later synthetic release, then set it to null. Explain why these produce different results.
