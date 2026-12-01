# Local evaluation

The committed `evaluation/local-results.json` contains measured summaries, dataset fingerprint, hardware, model revision and label provenance. Detailed per-query outputs stay under ignored `data/evaluations/`. Labels were selected before inspecting retrieval benchmark results and have not been changed to improve scores.

```bash
.venv/bin/python -m contract_intelligence evaluate \
  --collection data/raw/ci003-500/collection-REPLACE_ME \
  --json-report data/evaluations/new-run.json
```

The command refuses to compare retrieval methods if labelled document IDs are absent. Restore the same collected sample or create a separately reviewed label set; changing labels after seeing outcomes would invalidate comparison. The original API cutoff does not guarantee that a future download reproduces identical bytes.

## Actual measurements

The application database contained 501 genuine releases, 472 processes and 962 document versions. All 962 versions had embeddings. The source is a bounded, non-random collection, not UK-wide coverage or a production-scale benchmark.

Fresh-schema ingestion of 500 genuine releases: **500 inserted, no conflicts or failures, 5.62 s**. Repeated import: **zero inserted, 500 skipped, 2.06 s**, with all table counts unchanged. The disposable PostgreSQL schema was removed afterwards; public application records were untouched. The genuine correction retained both releases and changed gross value from £45,816,132 to £45,816.13; reconstruction contained one current contract.

Thirty known-item queries were reviewed by the implementation agent against actual stored titles and description excerpts. They are **not independently human-validated** and do not contain exhaustive relevance judgements. Recall measures recovery of the labelled positives only. MRR is evaluated within the first 20 results. Warm-query latency excludes model loading.

| Method | Known-positive recall@5 | MRR@20 | Median latency | p95 latency |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 0.9667 | 0.9278 | 2.29 ms | 4.86 ms |
| Semantic | 0.9667 | 0.9278 | 167.64 ms | 275.17 ms |
| Hybrid | 1.0000 | 1.0000 | 173.30 ms | 243.25 ms |

This small, title-oriented known-item exercise favours easily described procurement records. It supports only these local observations; it does not establish general hybrid superiority. A held-out, independently reviewed query set with difficult negatives is still needed. Sentence Transformers ran on CPU with four threads and the pinned MiniLM revision.

Supplier evaluation uses **100 constructed synthetic pairs**, not 100 manually verified real companies. Automatic source-number associations achieved precision 1.0 and recall 0.5 on those constructions, with 25% automatic coverage, 25 review candidates, 50 abstentions and zero false positives. These figures test conservative rules and cannot be reported as real-world legal entity matching accuracy. No externally verified real-company labels are available.

No LLM was configured. Generation quality and citation entailment remain unevaluated. Retrieval-only mode was verified against genuine records; malformed output, citation-reference rejection and provider failures were tested with mocked model responses.

## Data-quality context

The unchanged 500-release sample profiles to 472 OCIDs and 21 multi-release processes, with no duplicate identities. Supplier identifiers are missing/unusable in 36/609 supplier observations; net/gross contract values with currency in 7/247 contract observations; end dates in 60/247. These denominators are historical observations, not latest companies/contracts. The extra earlier correction release explains why the application contains 501 releases. The profiler definitions remain in the README and its JSON output.

Review exercise: add a new held-out query set before running comparisons. Explain why unlabelled relevant documents and title-derived queries limit the current recall figures.
