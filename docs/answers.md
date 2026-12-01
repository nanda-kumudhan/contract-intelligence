# Evidence-grounded answers

`answers.answer_question` retrieves at most eight documents and bounds each excerpt to 2,400 characters. It returns source response hashes, API URLs and government notice links. With no model configured, output is explicitly `retrieval_only`; no generated answer is implied. No matching evidence produces an abstention.

An optional local OpenAI-compatible endpoint can be configured using `CI_LLM_URL` and `CI_LLM_MODEL`. Only loopback endpoints are permitted. No remote paid provider is enabled and no model is automatically pulled or trained. Provider output must match the Pydantic schema; all claim citations must refer to retrieved document IDs. Malformed output, unsupported references and provider failures fall back to evidence without exposing exception text. The model has no tools, SQL or shell access. Source descriptions are untrusted prompt data.

Citation validation checks reference existence, **not factual entailment**. Generated claims remain labelled for review. Questions requesting totals, counts or averages bypass generation and point to deterministic structured aggregation. Natural-language filter extraction is not implemented; use explicit filters. Published end dates are not predictions of future tenders.

Verified on genuine data: a `cloud` question returned eight evidence items in retrieval-only mode. Model tests use explicitly mocked outputs. No live generation or generated-answer quality evaluation is claimed because no local LLM is configured.
