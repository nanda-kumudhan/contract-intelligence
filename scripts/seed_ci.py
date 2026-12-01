"""Explicitly fictional CI records. Never used for genuine demonstrations."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

if os.getenv('CI_ALLOW_SYNTHETIC_SEED') != '1':
    raise SystemExit('This fictional CI seed requires CI_ALLOW_SYNTHETIC_SEED=1')

from contract_intelligence.collector import collect
from contract_intelligence.database import make_engine, exact_json, migrate
from contract_intelligence.ingest import ingest_collection
from contract_intelligence.search import build_index
from contract_intelligence.matching import resolve_suppliers
from contract_intelligence.retrieval import embed_documents
from tests.helpers import client_with, Response, URL, package, release
from tests.test_retrieval import SyntheticEncoder

engine = make_engine(schema=os.getenv("CI_TEST_SCHEMA"))
migrate(engine)
record = {**release(), 'id': 'synthetic-ci-only', 'tender': {
    'title': 'Fictional CI cloud hosting contract', 'description': 'Synthetic browser test fixture, not genuine procurement.'},
    'buyer': {'id': 'buyer', 'name': 'Fictional CI council'},
    'parties': [{'id': 'supplier', 'name': 'Fictional CI supplier Ltd', 'roles': ['supplier'],
                 'identifier': {'scheme': 'GB-COH', 'id': '00000001'}}],
    'awards': [{'id': 'award', 'suppliers': [{'id': 'supplier'}]}],
    'contracts': [{'id': 'contract', 'awardID': 'award', 'value': {'amount': 1000, 'currency': 'GBP'},
                   'period': {'endDate': '2027-01-01T00:00:00Z'}}]}
with TemporaryDirectory() as directory:
    run, _ = collect(client_with(Response(raw=exact_json(package([record])).encode())), URL, output=Path(directory))
    result = ingest_collection(engine, run)
    if result['failed'] or result['conflicting']:
        raise SystemExit('Synthetic CI seed failed')
resolve_suppliers(engine)
build_index(engine)
embed_documents(engine, embedder=SyntheticEncoder())
print('Seeded explicitly fictional CI data and synthetic vectors; no live API requests or model download.')
engine.dispose()
