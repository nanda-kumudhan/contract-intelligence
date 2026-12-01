"""Offline profiling tests using explicitly synthetic OCDS inputs."""

from contextlib import chdir, redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from contract_intelligence.cli import main
from contract_intelligence.client import CollectorError
from contract_intelligence.profiler import profile_collection, terminal_summary, write_report
from .helpers import OCID, URL, package, release


class ProfilerTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.source = self.root / 'raw'
        self.source.mkdir()

    def save(self, data, name='sample.json'):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    def test_duplicates_and_history_are_different(self):
        self.save(package([release(), release(), release(2)]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['total_release_occurrences'], 3)
        self.assertEqual(report['counts']['unique_releases'], 2)
        self.assertEqual(report['counts']['duplicate_occurrences'], 1)
        self.assertEqual(report['counts']['unique_ocids'], 1)
        self.assertEqual(report['release_tags'], {'tender': 2})
        self.assertEqual(report['multi_release_processes'], [
            {'ocid': OCID, 'release_count': 2, 'release_ids': ['synthetic-1', 'synthetic-2']}])

    def test_duplicate_copies_do_not_create_history(self):
        self.save(package([release(), release(), release()]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['duplicate_occurrences'], 2)
        self.assertEqual(report['multi_release_processes'], [])

    def test_release_id_is_scoped_by_ocid(self):
        self.save(package([release(), release(ocid='ocds-h6vhtk-000002')]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 2)
        self.assertEqual(report['counts']['unique_ocids'], 2)
        self.assertEqual(report['counts']['duplicate_occurrences'], 0)

    def test_record_views_and_root_extensions_are_not_double_counted(self):
        self.save(package([release()]), 'first.json')
        repeated = {**release(), 'extensions': ['synthetic-extension']}
        self.save({'uri': URL, 'version': '1.1', 'records': [
            {'ocid': OCID, 'releases': [repeated, release(2)],
             'compiledRelease': release(999), 'versionedRelease': {'releases': [release(1000)]}}]}, 'second.json')
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['total_release_occurrences'], 3)
        self.assertEqual(report['counts']['unique_releases'], 2)
        self.assertEqual(report['counts']['analysed_unique_releases'], 2)
        self.assertEqual(report['differing_payload_identities'], [])

    def test_conflicting_identity_is_flagged_and_excluded_not_merged(self):
        changed = {**release(), 'tag': ['award']}
        self.save(package([release(), changed, release(2)]))
        report = profile_collection(self.source)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['counts']['unique_releases'], 2)
        self.assertEqual(report['counts']['analysed_unique_releases'], 1)
        self.assertEqual(report['counts']['duplicate_occurrences'], 1)
        self.assertEqual(report['release_tags'], {'tender': 1})
        self.assertEqual(report['differing_payload_identities'], [{'ocid': OCID, 'id': 'synthetic-1'}])

    def test_numeric_representation_changes_are_compared_exactly(self):
        raw = json.dumps(package([release(), release()])).replace(
            '"tag": ["tender"]', '"tag": ["tender"], "value": 0.10', 1)
        raw = raw.replace('"tag": ["tender"]}', '"tag": ["tender"], "value": 0.10000000000000001}')
        (self.source / 'precision.json').write_text(raw)
        report = profile_collection(self.source)
        self.assertEqual(len(report['differing_payload_identities']), 1)

    def test_empty_dataset_has_undefined_percentages(self):
        report = profile_collection(self.source)
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(report['counts']['unique_releases'], 0)
        self.assertEqual(report['release_tags'], {})
        for metric in report['missingness'].values():
            self.assertEqual(metric['denominator'], 0)
            self.assertEqual(metric['missing_or_unusable'], 0)
            self.assertIsNone(metric['percent'])
        self.assertIn('(N/A)', terminal_summary(report))

    def test_empty_record_still_has_an_ocid(self):
        self.save({'records': [{'ocid': OCID, 'releases': []}]})
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_ocids'], 1)
        self.assertEqual(report['counts']['unique_releases'], 0)

    def test_missing_optional_fields_are_not_errors(self):
        self.save(package([{**release(), 'parties': None, 'awards': None, 'contracts': None}]))
        report = profile_collection(self.source)
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(report['counts']['supplier_observations'], 0)
        self.assertEqual(report['counts']['releases_without_contracts'], 1)

    def test_supplier_denominator_unions_roles_and_award_references(self):
        r = release()
        r['buyer'] = {'id': 'buyer-1'}
        r['parties'] = [
            {'id': 'a', 'roles': ['supplier'], 'identifier': {'scheme': 'GB-COH', 'id': '00000001'}},
            {'id': 'b', 'roles': ['supplier']},
            {'id': 'removed', 'roles': ['removedSupplier']},
        ]
        r['awards'] = [{'id': 'award-1', 'suppliers': [{'id': 'a'}, {'id': 'a'}, {'id': 'unresolved'}]}]
        self.save(package([r, deepcopy(r)]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['buyer_observations'], 1)
        self.assertEqual(report['counts']['supplier_observations'], 3)
        self.assertEqual(report['counts']['unresolved_supplier_references'], 1)
        self.assertEqual(report['counts']['award_observations'], 1)
        metric = report['missingness']['supplier_identifiers']
        self.assertEqual((metric['missing_or_unusable'], metric['denominator'], metric['percent']), (2, 3, 66.67))

    def test_additional_identifiers_count_but_display_ids_do_not(self):
        r = release()
        r['parties'] = [
            {'id': 'GB-COH-display-only', 'roles': ['supplier']},
            {'id': 's2', 'roles': ['supplier'], 'identifier': {'scheme': 'GB-COH', 'id': ''},
             'additionalIdentifiers': [{'scheme': 'GB-PPON', 'id': 'synthetic'}]},
        ]
        self.save(package([r]))
        metric = profile_collection(self.source)['missingness']['supplier_identifiers']
        self.assertEqual((metric['missing_or_unusable'], metric['denominator']), (1, 2))

    def test_anonymous_and_embedded_supplier_references(self):
        r = release()
        r['awards'] = [{'suppliers': [{'name': 'Synthetic anonymous supplier'},
                                     {'id': 'legacy', 'identifier': {'scheme': 'GB-COH', 'id': '00000001'}}]}]
        self.save(package([r]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['supplier_observations'], 2)
        self.assertEqual(report['missingness']['supplier_identifiers']['missing_or_unusable'], 1)

    def test_contract_values_accept_zero_negative_and_gross_only(self):
        r = release()
        r['contracts'] = [
            {'id': 'a', 'value': {'amount': 0, 'currency': 'GBP'}},
            {'id': 'b', 'value': {'amount': -5, 'currency': 'GBP'}},
            {'id': 'c', 'value': {'amountGross': 10, 'currency': 'GBP'}},
            {'id': 'd', 'value': {'amount': True, 'currency': 'GBP'}},
            {'id': 'e', 'value': {'amount': '10', 'currency': 'GBP'}},
            {'id': 'f', 'value': {'amount': 10}}, {},
        ]
        self.save(package([r]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['contract_observations'], 7)
        self.assertEqual(report['counts']['distinct_contract_references'], 6)
        metric = report['missingness']['contract_values']
        self.assertEqual((metric['missing_or_unusable'], metric['denominator'], metric['percent']), (4, 7, 57.14))

    def test_expiry_uses_only_explicit_valid_contract_period_end(self):
        r = release()
        r['awards'] = [{'contractPeriod': {'endDate': '2027-01-01T00:00:00Z'}}]
        r['contracts'] = [
            {'period': {'endDate': '2027-01-01T00:00:00Z'}},
            {'period': {'endDate': '2027-01-01T00:00:00.123+01:00'}},
            {'period': {'endDate': '2027-01-01'}},
            {'period': {'endDate': '2027-01-01T00:00:00'}},
            {'period': {'endDate': '2027-02-30T00:00:00Z'}},
            {'period': {'maxExtentDate': '2027-01-01T00:00:00Z'}}, {},
        ]
        self.save(package([r]))
        metric = profile_collection(self.source)['missingness']['contract_expiry_dates']
        self.assertEqual((metric['missing_or_unusable'], metric['denominator']), (5, 7))

    def test_historical_contract_observations_are_not_distinct_contracts(self):
        first, second = release(), release(2)
        for r in (first, second):
            r['buyer'] = {'id': 'b'}
            r['awards'] = [{'id': '1'}]
            r['contracts'] = [{'id': '1'}]
        self.save(package([first, second]))
        counts = profile_collection(self.source)['counts']
        self.assertEqual(counts['buyer_observations'], 2)
        self.assertEqual(counts['distinct_buyer_references'], 1)
        self.assertEqual(counts['award_observations'], 2)
        self.assertEqual(counts['distinct_award_references'], 1)
        self.assertEqual(counts['contract_observations'], 2)
        self.assertEqual(counts['distinct_contract_references'], 1)

    def test_tags_count_once_per_unique_release(self):
        self.save(package([{**release(), 'tag': ['award', 'contract', 'award', {'invalid': 1}]}]))
        report = profile_collection(self.source)
        self.assertEqual(report['release_tags'], {'award': 1, 'contract': 1})
        self.assertEqual(len(report['issues']), 1)

    def test_malformed_json_does_not_hide_valid_siblings(self):
        self.save(package())
        (self.source / 'bad.json').write_text('{malformed')
        report = profile_collection(self.source)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['counts']['unique_releases'], 1)
        self.assertEqual(len(report['issues']), 1)
        self.assertIn('Malformed JSON', report['issues'][0]['message'])

    def test_malformed_release_entries_do_not_hide_valid_siblings(self):
        self.save(package([release(), None, {}, {'id': 'only-id'}]))
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['total_release_occurrences'], 1)
        self.assertEqual(len(report['issues']), 3)

    def test_malformed_optional_containers_and_entries_do_not_crash(self):
        r = {**release(), 'buyer': [], 'parties': 'not-an-array',
             'awards': [None, {'id': 1}], 'contracts': [4, {}]}
        self.save(package([r]))
        report = profile_collection(self.source)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['counts']['award_observations'], 1)
        self.assertEqual(report['counts']['contract_observations'], 1)
        self.assertEqual(len(report['issues']), 4)

    def test_malformed_record_and_mismatched_ocid_are_reported(self):
        self.save({'records': [None, {'ocid': OCID}, {'ocid': OCID, 'releases': [
            release(ocid='ocds-h6vhtk-000002'), release()]}]})
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 1)
        self.assertEqual(len(report['issues']), 3)

    def test_ambiguous_or_wrong_package_structure_is_reported(self):
        for index, data in enumerate(([], {}, {'releases': {}}, {'records': [], 'releases': []})):
            self.save(data, f'{index}.json')
        report = profile_collection(self.source)
        self.assertEqual(len(report['issues']), 4)
        self.assertEqual(report['counts']['total_release_occurrences'], 0)

    def test_collector_manifest_and_error_body_are_not_packages(self):
        self.save(package())
        self.save({'format_version': 1, 'attempts': [], 'pages': [], 'status': 'limited', 'complete': False}, 'manifest.json')
        (self.source / 'response-0000.body').write_bytes(b'error response')
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 1)
        self.assertEqual(report['collection_runs'][0]['status'], 'limited')
        self.assertEqual(report['status'], 'complete')

    def test_bad_manifest_does_not_hide_packages(self):
        self.save(package())
        (self.source / 'manifest.json').write_text('{invalid')
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 1)
        self.assertEqual(report['status'], 'partial')

    def test_all_original_files_and_hashes_are_unchanged(self):
        self.save(package())
        before = {path: path.read_bytes() for path in self.source.iterdir()}
        report = profile_collection(self.source)
        write_report(report, self.root / 'reports' / 'result.json')
        self.assertEqual(before, {path: path.read_bytes() for path in self.source.iterdir()})
        self.assertEqual(report['input_files'][0]['sha256'], hashlib.sha256(next(iter(before.values()))).hexdigest())

    def test_report_cannot_overwrite_input(self):
        source = self.save(package())
        before = source.read_bytes()
        with self.assertRaises(FileExistsError):
            write_report(profile_collection(source), source)
        self.assertEqual(source.read_bytes(), before)

    def test_single_file_selection_and_nested_directories(self):
        first = self.save(package(), 'nested/a.json')
        self.save(package([release(2)]), 'b.json')
        self.assertEqual(profile_collection(first)['counts']['unique_releases'], 1)
        self.assertEqual(profile_collection(self.source)['counts']['unique_releases'], 2)

    def test_missing_input_reports_clear_error(self):
        with self.assertRaisesRegex(CollectorError, 'Input does not exist'):
            profile_collection(self.source / 'absent')

    def test_symlink_input_is_not_followed(self):
        outside = self.root / 'outside.json'
        outside.write_text(json.dumps(package()))
        (self.source / 'linked.json').symlink_to(outside)
        report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 0)
        self.assertIn('Symlink', report['issues'][0]['message'])

    def test_large_file_is_reported_not_loaded(self):
        self.save(package())
        with patch('contract_intelligence.profiler.MAX_FILE_BYTES', 1):
            report = profile_collection(self.source)
        self.assertEqual(report['counts']['unique_releases'], 0)
        self.assertIn('exceeds', report['issues'][0]['message'])

    def test_cli_profiles_offline_and_writes_json(self):
        self.save(package([release(), release(), release(2)]))
        destination = self.root / 'result.json'
        output = StringIO()
        with patch('contract_intelligence.cli.FindATenderClient') as client, redirect_stdout(output):
            code = main(['profile', str(self.source), '--json-report', str(destination)])
        client.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn('3 occurrences; 2 unique; 1 duplicates', output.getvalue())
        self.assertEqual(json.loads(destination.read_text())['counts']['duplicate_occurrences'], 1)

    def test_cli_partial_input_has_report_and_nonzero_exit(self):
        (self.source / 'bad.json').write_text('{bad')
        destination = self.root / 'result.json'
        with redirect_stdout(StringIO()):
            code = main(['profile', str(self.source), '--json-report', str(destination)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(destination.read_text())['status'], 'partial')

    def test_cli_refuses_existing_report_without_traceback(self):
        destination = self.root / 'existing.json'
        destination.write_bytes(b'preserve this file')
        error = StringIO()
        with redirect_stderr(error):
            code = main(['profile', str(self.source), '--json-report', str(destination)])
        self.assertEqual(code, 1)
        self.assertEqual(destination.read_bytes(), b'preserve this file')
        self.assertIn('Profiling failed:', error.getvalue())

    def test_cli_default_report_is_created_outside_input(self):
        self.save(package())
        with chdir(self.root), redirect_stdout(StringIO()):
            code = main(['profile', str(self.source)])
        self.assertEqual(code, 0)
        reports = list((self.root / 'data/profiles').glob('profile-*.json'))
        self.assertEqual(len(reports), 1)
        self.assertEqual(json.loads(reports[0].read_text())['counts']['unique_releases'], 1)

    def test_malformed_manifest_metadata_cannot_break_json_report(self):
        self.save(package())
        self.save({'format_version': 1, 'attempts': [], 'pages': [],
                   'status': 1.5, 'complete': 'not-a-boolean'}, 'manifest.json')
        destination = self.root / 'report.json'
        with redirect_stdout(StringIO()):
            code = main(['profile', str(self.source), '--json-report', str(destination)])
        self.assertEqual(code, 1)
        report = json.loads(destination.read_text())
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['counts']['unique_releases'], 1)
        self.assertTrue(report['issues'])
