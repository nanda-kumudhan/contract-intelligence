"""Synthetic core OCDS merge cases, including the observed correction amounts."""

from copy import deepcopy
from decimal import Decimal
from unittest import TestCase, skipUnless

from contract_intelligence.history import reconstruct, process_history
from .helpers import release
from .postgres_case import DATABASE_TESTS
from .postgres_case import PostgreSQLCase
from .helpers import URL, Response, client_with, package
from contract_intelligence.collector import collect
from contract_intelligence.database import exact_json
from contract_intelligence.ingest import ingest_collection
from tempfile import TemporaryDirectory
from pathlib import Path


def versions():
    first = {**release(), 'date': '2026-01-01T00:00:00Z', 'contracts': [
        {'id': '1', 'title': 'Cloud migration', 'value': {'amountGross': 45816132, 'currency': 'GBP'},
         'period': {'endDate': '2027-01-01T00:00:00Z'}}, {'id': '2', 'status': 'active'}]}
    second = {**release(2), 'ocid': first['ocid'], 'date': '2026-02-01T00:00:00Z',
              'contracts': [{'id': '1', 'value': {'amountGross': Decimal('45816.13')}}]}
    return first, second


class HistoryTests(TestCase):
    def test_partial_correction_keeps_fields_and_other_contracts(self):
        first, second = versions()
        result = reconstruct([second, first])
        contracts = result['state']['contracts']
        self.assertEqual(len(contracts), 2)
        self.assertEqual(contracts[0]['title'], 'Cloud migration')
        self.assertEqual(contracts[0]['value'], {'amountGross': Decimal('45816.13'), 'currency': 'GBP'})
        self.assertEqual(result['evidence']['/contracts/@"1"/title'], first['id'])
        self.assertEqual(result['evidence']['/contracts/@"1"/value/amountGross'], second['id'])
        change = [c for c in result['changes'] if c['path'].endswith('/amountGross')][-1]
        self.assertEqual((change['before'], change['after']), (45816132, Decimal('45816.13')))

    def test_as_of_and_repeated_ingestion(self):
        first, second = versions()
        result = reconstruct([second, first, deepcopy(first)], '2026-01-15T00:00:00Z')
        self.assertEqual(result['release_ids'], [first['id']])
        self.assertEqual(result['state']['contracts'][0]['value']['amountGross'], 45816132)
        self.assertFalse(result['coverage_complete'])

    def test_null_withdraws_but_missing_and_empty_identifier_arrays_preserve(self):
        first, second = versions()
        second['contracts'] = [{'id': '1', 'value': None}]
        result = reconstruct([first, second])
        self.assertNotIn('value', result['state']['contracts'][0])
        second['contracts'] = []
        self.assertEqual(len(reconstruct([first, second])['state']['contracts']), 2)

    def test_whole_lists_replace_including_empty(self):
        first, second = versions()
        first['parties'] = [{'id': 'p', 'roles': ['supplier', 'buyer']}]
        second['parties'] = [{'id': 'p', 'roles': []}]
        self.assertEqual(reconstruct([first, second])['state']['parties'][0]['roles'], [])

    def test_conflicts_mixed_processes_and_malformed_id_arrays_rejected(self):
        first, second = versions()
        for broken in ({**first, 'tag': ['award']}, {**second, 'ocid': 'other'},
                       {**second, 'contracts': [{'title': 'No ID'}]}):
            with self.assertRaises(ValueError):
                reconstruct([first, broken])

    def test_unknown_extension_and_equal_timestamps_warn(self):
        first, second = versions()
        second['date'] = first['date']
        second['extensionThings'] = [{'name': 'unknown'}]
        warnings = reconstruct([first, second])['warnings']
        self.assertTrue(any('Unknown extension' in item for item in warnings))
        self.assertTrue(any('Equal publication' in item for item in warnings))

    def test_inputs_preserved_and_empty_and_bad_cutoff(self):
        inputs = list(versions())
        before = deepcopy(inputs)
        reconstruct(inputs)
        self.assertEqual(inputs, before)
        self.assertEqual(reconstruct([])['state'], {})
        with self.assertRaises(ValueError):
            reconstruct([], '2026-01-01')


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1')
class HistoricalDatabaseTests(PostgreSQLCase):
    def test_real_ingestion_history_as_of_and_provenance(self):
        first, second = versions()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        client = client_with(Response(raw=exact_json(package([second, first])).encode()))
        run, _ = collect(client, URL, output=Path(directory.name))
        self.assertEqual(ingest_collection(self.engine, run)['inserted'], 2)
        result = process_history(self.engine, first['ocid'])
        self.assertEqual(len(result['sources']), 2)
        self.assertEqual(result['state']['contracts'][0]['value']['amountGross'], Decimal('45816.13'))
        self.assertEqual(len(result['state']['contracts']), 2)
        self.assertEqual(ingest_collection(self.engine, run)['skipped'], 2)
        self.assertEqual(process_history(self.engine, first['ocid']), result)
