from unittest import skipUnless
from fastapi.testclient import TestClient
from contract_intelligence.api import create_app
from .postgres_case import PostgreSQLCase, DATABASE_TESTS
from .test_search import seed_search


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1')
class ApiTests(PostgreSQLCase):
    def setUp(self):
        super().setUp()
        seed_search(self)
        self.client = TestClient(create_app(self.engine))

    def test_health_search_detail_and_history_real_database(self):
        self.assertEqual(self.client.get('/api/health').json()['status'], 'ok')
        result = self.client.get('/api/search', params={'q': 'hosting'}).json()
        self.assertEqual(result['total'], 2)
        document = next(d for d in result['results'] if d['local_id'] == '"1"')
        self.assertEqual(document['amount'], '200.5')
        self.assertEqual(self.client.get('/api/documents/' + document['id']).status_code, 200)
        history = self.client.get('/api/processes/' + document['ocid'] + '/history').json()
        self.assertEqual(len(history['release_ids']), 2)
        self.assertEqual(self.client.get('/api/documents/missing').status_code, 404)

    def test_validation_and_safe_errors(self):
        for params in ({'limit': 101}, {'min_value': '1'}, {'currency': 'bad'}, {'as_of': '2026-01-01'},
                       {'offset': -1}, {'min_value': 'NaN'}, {'unexpected': 'x'}):
            self.assertEqual(self.client.get('/api/search', params=params).status_code, 422, params)
        self.assertEqual(self.client.get('/api/expiry').status_code, 422)

    def test_aggregate_uses_one_current_or_historical_value(self):
        result = self.client.get('/api/aggregate', params={'currency': 'GBP'}).json()
        self.assertEqual(result['groups'][0]['net_amount_total'], '200.5')
        historical = self.client.get('/api/aggregate', params={'currency': 'GBP', 'as_of': '2026-01-15T00:00:00Z'}).json()
        self.assertEqual(historical['groups'][0]['net_amount_total'], '100.25')

    def test_retrieval_only_and_expiry_and_cors(self):
        answer = self.client.post('/api/ask', json={'question': 'hosting'}).json()
        self.assertEqual(answer['mode'], 'retrieval_only')
        expiry = self.client.get('/api/expiry', params={'end_from': '2026-01-01T00:00:00Z', 'end_to': '2028-01-01T00:00:00Z'})
        self.assertEqual(expiry.json()['total'], 1)
        self.assertEqual(self.client.get('/api/suppliers').json()['results'], [])
        self.assertEqual(self.client.get('/api/suppliers/999').status_code, 404)
        result = self.client.get('/api/health', headers={'Origin': 'https://untrusted.example'})
        self.assertNotIn('access-control-allow-origin', result.headers)

    def test_openapi_describes_validated_response_contracts(self):
        schema = self.client.get('/openapi.json').json()
        for path, method in [('/api/documents/{document_id}', 'get'), ('/api/processes/{ocid}/history', 'get'),
                             ('/api/suppliers/{entity_id}', 'get'), ('/api/ask', 'post'), ('/api/aggregate', 'get')]:
            response = schema['paths'][path][method]['responses']['200']['content']['application/json']['schema']
            self.assertIn('$ref', response, path)
        history = schema['components']['schemas']['HistoryResponse']
        self.assertIn('coverage_complete', history['required'])

    def test_monetary_json_preserves_precision_in_fields_and_payload(self):
        from decimal import Decimal
        from sqlalchemy import update
        from contract_intelligence.models import SearchDocument
        amount = Decimal('12345678901234567890123456789.01234567890123456789')
        with self.engine.begin() as c:
            c.execute(update(SearchDocument).where(SearchDocument.local_id == '"1"').values(
                amount=amount, payload={'record': {'value': {'amount': amount}}}))
        records = self.client.get('/api/search').json()['results']
        record = next(item for item in records if item['local_id'] == '"1"')
        self.assertEqual(record['amount'], str(amount))
        detail = self.client.get('/api/documents/' + record['id']).json()
        self.assertEqual(detail['payload']['record']['value']['amount'], str(amount))
