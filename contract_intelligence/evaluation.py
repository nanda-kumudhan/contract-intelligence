"""Reproducible measurements; label provenance and scope travel with results."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import platform
from statistics import mean, median
from time import perf_counter

from sqlalchemy import select, func
from .database import exact_json
from .models import Release, SearchDocument, DocumentEmbedding
from .matching import match_pair
from .retrieval import retrieve, local_embedder, MODEL, REVISION


def retrieval_metrics(ranked, relevant, k=5):
    if not relevant:
        raise ValueError('Evaluation needs at least one labelled positive per query')
    relevant = set(relevant)
    recall = len(set(ranked[:k]) & relevant) / len(relevant)
    reciprocal = next((1 / rank for rank, identity in enumerate(ranked, 1) if identity in relevant), 0)
    return recall, reciprocal


def synthetic_supplier_cases():
    cases = []
    def party(name, number=None, post='AB1 2CD'):
        value = {'name': name, 'address': {'postalCode': post}}
        if number:
            value['identifier'] = {'scheme': 'GB-COH', 'id': number}
        return value
    for index in range(25):
        number = str(index + 1).zfill(8)
        name = f'Fictional Technology {index} Ltd'
        cases.extend([
            {'left': party(name, number), 'right': party(f'Alias {index}', number), 'same_entity': True, 'case': 'exact source number'},
            {'left': party(name), 'right': party(f'FICTIONAL TECHNOLOGY {index} LIMITED'), 'same_entity': True, 'case': 'same fictional company, missing numbers'},
            {'left': party(name, number), 'right': party(name, str(index + 101).zfill(8)), 'same_entity': False, 'case': 'conflicting numbers'},
            {'left': party(name), 'right': party(name, post='XY1 9ZZ'), 'same_entity': False, 'case': 'fictional unrelated namesakes'}])
    return cases


def evaluate_suppliers():
    tp = fp = fn = candidates = abstained = 0
    errors = []
    for index, case in enumerate(synthetic_supplier_cases()):
        decision = match_pair(case['left'], case['right'])
        positive = decision['decision'] == 'match'
        tp += int(positive and case['same_entity'])
        fp += int(positive and not case['same_entity'])
        fn += int(not positive and case['same_entity'])
        candidates += int(decision['decision'] == 'candidate')
        abstained += int(decision['decision'] == 'abstain')
        if positive and not case['same_entity']:
            errors.append({'case': index, 'reason': decision['reason']})
    return {'cases': 100, 'label_provenance': 'Deterministically constructed synthetic company pairs; not manually verified real companies.',
        'precision': tp / (tp + fp) if tp + fp else None, 'recall': tp / (tp + fn) if tp + fn else None,
        'automatic_association_coverage': (tp + fp) / 100, 'review_candidates': candidates,
        'abstained': abstained, 'false_positives': errors,
        'limitation': 'Measures controlled rule behaviour only. Real-world legal identity accuracy remains unevaluated.'}


def evaluate_retrieval(engine, labels_path=Path('evaluation/retrieval-cases.json')):
    labels = json.loads(Path(labels_path).read_text())
    with engine.connect() as connection:
        present = set(connection.execute(select(SearchDocument.id)).scalars())
        release_hashes = connection.execute(select(Release.ocid, Release.release_id, Release.payload_sha256)
            .order_by(Release.ocid, Release.release_id)).all()
        vector_count = connection.scalar(select(func.count()).select_from(DocumentEmbedding))
    missing = {identity for case in labels['cases'] for identity in case['relevant_ids']} - present
    if missing:
        raise ValueError(f'Labelled dataset unavailable: {len(missing)} document IDs absent; collect/restore the matching sample or create separately reviewed labels')
    if not vector_count:
        raise ValueError('No embeddings available; run the embedding command before comparing retrieval methods')
    load_start = perf_counter()
    encoder = local_embedder()
    encoder.encode(['warmup'])
    load_seconds = perf_counter() - load_start
    methods = {}
    for mode in ('keyword', 'semantic', 'hybrid'):
        observations = []
        for case in labels['cases']:
            start = perf_counter()
            result = retrieve(engine, case['query'], mode=mode, limit=20, embedder=encoder)
            elapsed = perf_counter() - start
            ranked = [row['id'] for row in result['results']]
            recall, mrr = retrieval_metrics(ranked, case['relevant_ids'])
            observations.append({'query': case['query'], 'recall_at_5': recall, 'reciprocal_rank_at_20': mrr,
                'seconds': elapsed, 'top_ids': ranked[:5]})
        durations = sorted(row['seconds'] for row in observations)
        methods[mode] = {'mean_recall_at_5': mean(row['recall_at_5'] for row in observations),
            'mrr_at_20': mean(row['reciprocal_rank_at_20'] for row in observations),
            'median_seconds': median(durations), 'p95_seconds': durations[min(len(durations)-1, int(len(durations)*.95))],
            'queries': observations}
    fingerprint = hashlib.sha256(exact_json([list(row) for row in release_hashes]).encode()).hexdigest()
    return {'query_count': len(labels['cases']), 'label_provenance': labels['provenance'], 'scope': labels['scope'],
            'dataset_sha256': fingerprint, 'releases': len(release_hashes), 'document_versions': len(present),
            'embedding_rows': vector_count, 'model': MODEL, 'revision': REVISION,
            'model_load_and_warmup_seconds': load_seconds, 'methods': methods}


def evaluate(engine, *, retrieval=True):
    return {'created_at': datetime.now(timezone.utc).isoformat(),
            'environment': {'python': platform.python_version(), 'platform': platform.platform(),
                            'machine': platform.machine(), 'processor': platform.processor()},
            'supplier_matching': evaluate_suppliers(),
            'retrieval': evaluate_retrieval(engine) if retrieval else None,
            'generation': {'evaluated': False, 'reason': 'No configured local model; retrieval-only behaviour and mocked output validation are tested separately.'}}


def benchmark_ingestion(engine, path):
    """Fresh isolated PostgreSQL schema; public application records are untouched."""
    from uuid import uuid4
    from .database import make_engine, migrate
    from .ingest import ingest_collection, database_counts
    schema = 'ci_test_' + uuid4().hex
    with engine.begin() as c:
        c.exec_driver_sql(f'CREATE SCHEMA {schema}')
    isolated = make_engine(engine.url.render_as_string(hide_password=False), schema=schema)
    try:
        migrate(isolated)
        first_start = perf_counter()
        first = ingest_collection(isolated, Path(path))
        first_seconds = perf_counter() - first_start
        counts = database_counts(isolated)
        repeat_start = perf_counter()
        repeat = ingest_collection(isolated, Path(path))
        repeat_seconds = perf_counter() - repeat_start
        repeated_counts = database_counts(isolated)
        return {'first': first, 'first_seconds': first_seconds, 'repeat': repeat,
                'repeat_seconds': repeat_seconds, 'first_counts': counts, 'repeated_counts': repeated_counts,
                'all_counts_unchanged': counts == repeated_counts,
                'scope': 'Fresh isolated PostgreSQL schema, deleted afterwards; genuine preserved manifests and responses.'}
    finally:
        isolated.dispose()
        with engine.begin() as c:
            c.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')


def historical_checks(engine):
    from .history import process_history
    result = process_history(engine, 'ocds-h6vhtk-066ba6')
    changes = [c for c in result['changes'] if c['path'].endswith('/value/amountGross')]
    actual = [(str(c['before']), str(c['after'])) for c in changes]
    correct = any(c['before'] == Decimal('45816132') and c['after'] == Decimal('45816.13') for c in changes)
    return {'source': 'Genuine collected correction, not synthetic test fixture', 'ocid': result['ocid'],
            'release_ids': result['release_ids'], 'gross_changes': actual, 'correction_preserved': correct,
            'current_contracts': len(result['state'].get('contracts') or []), 'warnings': result['warnings']}
