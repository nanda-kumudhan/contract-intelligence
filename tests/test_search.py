from decimal import Decimal
from unittest import TestCase, skipUnless
from contract_intelligence.search import documents, search, build_index
from .test_history import versions
from .postgres_case import PostgreSQLCase, DATABASE_TESTS


class DocumentTests(TestCase):
    def test_partial_contracts_are_separate_and_historical_values_not_summed(self):
        docs = documents(list(versions()))
        self.assertEqual(len(docs), 4)
        current = [d for d in docs if d['valid_to'] is None]
        self.assertEqual(len(current), 2)
        self.assertEqual(len({d['local_id'] for d in current}), 2)
        self.assertTrue(all(d['payload']['value_kind'] == 'contract' for d in current))
        self.assertEqual(docs, documents(list(reversed(versions()))))

    def test_empty_documents(self):
        self.assertEqual(documents([]), [])


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1')
class SearchTests(PostgreSQLCase):
    def setUp(self):
        super().setUp()
        from sqlalchemy import insert
        from contract_intelligence.models import Process, Release
        from contract_intelligence.history import timestamp
        first, second = versions()
        first['tender'] = {'title': 'Cloud migration', 'description': '<b>Secure hosting services</b>'}
        first['buyer'] = {'id': 'buyer', 'name': 'Example council'}
        first['contracts'][0]['value']['amount'] = Decimal('100.25')
        second['contracts'][0]['value']['amount'] = Decimal('200.50')
        with self.engine.begin() as c:
            c.execute(insert(Process).values(ocid=first['ocid']))
            for r in (second, first):
                c.execute(insert(Release).values(ocid=r['ocid'], release_id=r['id'],
                    published_at=timestamp(r['date']), tags=r['tag'], payload=r, payload_sha256='a'*64))
        self.assertEqual(build_index(self.engine)['document_versions'], 4)

    def test_fts_and_current_and_as_of(self):
        current = search(self.engine, 'hosting')
        self.assertEqual(current['total'], 2)
        self.assertEqual(next(r for r in current['results'] if r['local_id'] == '"1"')['amount'], Decimal('200.50'))
        historical = search(self.engine, 'hosting', as_of='2026-01-15T00:00:00Z')
        self.assertEqual(next(r for r in historical['results'] if r['local_id'] == '"1"')['amount'], Decimal('100.25'))
        self.assertEqual(search(self.engine, 'nonexistent')['total'], 0)

    def test_currency_filters_pagination_and_injection(self):
        self.assertEqual(search(self.engine, '', currency='GBP', min_value=150)['total'], 1)
        with self.assertRaises(ValueError):
            search(self.engine, min_value=1)
        self.assertEqual(search(self.engine, "'); DROP TABLE procurement_release;--")['total'], 0)
        self.assertEqual(search(self.engine, buyer='%')['total'], 0)
        self.assertNotEqual(search(self.engine, limit=1)['results'][0]['id'], search(self.engine, limit=1, offset=1)['results'][0]['id'])

    def test_index_rebuild_repeatability_and_dates(self):
        before = search(self.engine)
        build_index(self.engine)
        self.assertEqual(before, search(self.engine))
        self.assertEqual(search(self.engine, end_from='2026-01-01T00:00:00Z', end_to='2028-01-01T00:00:00Z')['total'], 1)
        self.assertEqual(search(self.engine, as_of='2025-01-01T00:00:00Z')['total'], 0)
