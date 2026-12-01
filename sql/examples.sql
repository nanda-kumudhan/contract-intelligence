-- Historical releases per process, not a compiled latest state.
SELECT ocid, count(*) AS releases, min(published_at) AS first_publication,
       max(published_at) AS last_publication
FROM procurement_release
GROUP BY ocid ORDER BY releases DESC, ocid LIMIT 5;

-- Party references are release-scoped. Identifiers are candidates, not entity resolution.
SELECT r.ocid, r.release_id, a.local_id AS award_key, p.name AS supplier,
       i.scheme, i.identifier
FROM award_supplier s
JOIN procurement_release r ON r.id = s.release_pk
JOIN award a ON (a.release_pk, a.local_id) = (s.release_pk, s.award_id)
JOIN party p ON (p.release_pk, p.local_id) = (s.release_pk, s.party_id)
LEFT JOIN party_identifier i ON (i.release_pk, i.party_id) = (p.release_pk, p.local_id)
ORDER BY r.id, a.local_id, p.local_id, i.scheme LIMIT 5;

-- Estimated, award and contract amounts remain separate.
SELECT r.ocid, r.release_id, t.amount AS estimated_value,
       a.amount AS award_value, c.amount AS contract_value,
       c.currency, c.start_date, c.end_date
FROM contract c
JOIN procurement_release r ON r.id = c.release_pk
LEFT JOIN award a ON (a.release_pk, a.local_id) = (c.release_pk, c.award_id)
LEFT JOIN tender t ON t.release_pk = r.id
ORDER BY r.id, c.local_id LIMIT 5;

-- The real correction retained as two distinct release identities.
SELECT r.ocid, r.release_id, r.published_at, c.amount_gross, c.currency
FROM procurement_release r JOIN contract c ON c.release_pk = r.id
WHERE r.ocid = 'ocds-h6vhtk-066ba6'
ORDER BY r.published_at, c.local_id;

-- Trace a stored release to the captured response and its byte hash.
SELECT r.ocid, r.release_id, s.source_url, s.retrieved_at,
       s.body_sha256, s.raw_file, link.location
FROM release_source link
JOIN procurement_release r ON r.id = link.release_pk
JOIN source_response s ON s.id = link.response_id
ORDER BY r.id, s.id LIMIT 3;
