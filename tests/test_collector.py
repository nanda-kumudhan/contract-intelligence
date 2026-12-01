from decimal import Decimal
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.error import URLError

from contract_intelligence.client import CollectorError, history_url
from contract_intelligence.collector import collect, validate_package
from .helpers import OCID, URL, Response, client_with, encode, http_error, package, release


class CollectorTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / 'raw'

    def failed_manifest(self):
        paths = list(self.output.glob('collection-*/manifest.json'))
        self.assertEqual(len(paths), 1)
        return paths[0], json.loads(paths[0].read_text())

    def test_two_pages_preserve_exact_bodies_and_provenance(self):
        next_url = URL + '&cursor=synthetic-A'
        bodies = [encode(package(next_url=next_url)), encode(package([release(2)]))]
        client = client_with(Response(raw=bodies[0]), Response(raw=bodies[1], url=next_url))
        run, manifest = collect(client, URL, output=self.output)
        self.assertTrue(manifest['complete'])
        self.assertEqual(manifest['unique_releases'], 2)
        self.assertEqual(manifest['release_occurrences'], 2)
        self.assertEqual(manifest['processes'], 1)
        self.assertEqual(len(manifest['pages']), 2)
        for attempt, body in zip(manifest['attempts'], bodies):
            self.assertEqual((run / attempt['file']).read_bytes(), body)
            self.assertEqual(attempt['sha256'], hashlib.sha256(body).hexdigest())
            self.assertEqual(attempt['bytes'], len(body))
            self.assertEqual(attempt['source_url'], attempt['request_url'])
            self.assertIn('retrieved_at', attempt)
        self.assertEqual(json.loads((run / 'manifest.json').read_text()), manifest)

    def test_page_limit_is_explicitly_incomplete(self):
        next_url = URL + '&cursor=synthetic-A'
        client = client_with(Response(package(next_url=next_url)))
        _, manifest = collect(client, URL, output=self.output, max_pages=1)
        self.assertFalse(manifest['complete'])
        self.assertEqual(manifest['status'], 'limited')
        self.assertEqual(manifest['next_url'], next_url)
        self.assertEqual(client.opener.open.call_count, 1)

    def test_repeated_cursor_is_detected_even_with_changed_encoding(self):
        first = URL + '&cursor=synthetic%2BA'
        repeated = URL + '&cursor=synthetic%2bA'
        client = client_with(Response(package(next_url=first)),
                             Response(package([release(2)], next_url=repeated), url=first))
        with self.assertRaisesRegex(CollectorError, 'Repeated pagination cursor'):
            collect(client, URL, output=self.output)
        _, manifest = self.failed_manifest()
        self.assertEqual(manifest['status'], 'failed')
        self.assertEqual(manifest['unique_releases'], 2)

    def test_empty_page_with_next_link_is_followed(self):
        next_url = URL + '&cursor=synthetic-A'
        client = client_with(Response(package([], next_url=next_url)), Response(url=next_url))
        _, manifest = collect(client, URL, output=self.output)
        self.assertEqual(len(manifest['pages']), 2)
        self.assertEqual(manifest['unique_releases'], 1)
        self.assertTrue(manifest['complete'])

    def test_empty_final_package_is_complete(self):
        _, manifest = collect(client_with(Response(package([]))), URL, output=self.output)
        self.assertTrue(manifest['complete'])
        self.assertEqual(manifest['unique_releases'], 0)

    def test_duplicate_release_occurrences_do_not_inflate_unique_count(self):
        _, manifest = collect(client_with(Response(package([release(), release()]))), URL, output=self.output)
        self.assertEqual(manifest['release_occurrences'], 2)
        self.assertEqual(manifest['unique_releases'], 1)

    def test_malformed_json_is_preserved_but_run_fails(self):
        client = client_with(Response(raw=b'{not json'))
        with self.assertRaisesRegex(CollectorError, 'Malformed JSON'):
            collect(client, URL, output=self.output)
        path, manifest = self.failed_manifest()
        self.assertEqual(manifest['status'], 'failed')
        self.assertEqual(manifest['pages'], [])
        self.assertEqual((path.parent / manifest['attempts'][0]['file']).read_bytes(), b'{not json')

    def test_partial_progress_survives_later_http_failure(self):
        next_url = URL + '&cursor=synthetic-A'
        client = client_with(Response(package(next_url=next_url)), http_error(400, url=next_url), max_retries=0)
        with self.assertRaisesRegex(CollectorError, 'HTTP 400'):
            collect(client, URL, output=self.output)
        path, manifest = self.failed_manifest()
        self.assertEqual(len(manifest['pages']), 1)
        self.assertEqual(manifest['unique_releases'], 1)
        self.assertFalse(manifest['complete'])
        self.assertEqual((path.parent / manifest['attempts'][1]['file']).read_bytes(), b'synthetic error body')

    def test_network_failure_still_has_attempt_and_failed_manifest(self):
        client = client_with(URLError('synthetic offline'), max_retries=0)
        with self.assertRaises(CollectorError):
            collect(client, URL, output=self.output)
        _, manifest = self.failed_manifest()
        self.assertIsNone(manifest['attempts'][0]['status'])
        self.assertNotIn('file', manifest['attempts'][0])
        self.assertIn('offline', manifest['error'])
        self.assertIsNotNone(manifest['finished_at'])

    def test_no_existing_dataset_is_overwritten(self):
        self.output.mkdir()
        sample = self.output / 'sample.json'
        sample.write_bytes(b'original synthetic dataset')
        first, _ = collect(client_with(Response()), URL, output=self.output)
        second, _ = collect(client_with(Response()), URL, output=self.output)
        self.assertNotEqual(first, second)
        self.assertEqual(sample.read_bytes(), b'original synthetic dataset')

    def test_process_record_history(self):
        url = history_url(OCID)
        data = {'uri': url, 'version': '1.1', 'records': [
            {'ocid': OCID, 'releases': [release(), release(2)], 'compiledRelease': {}, 'versionedRelease': {}}]}
        _, manifest = collect(client_with(Response(data, url=url)), url, output=self.output,
                              records=True, expected_ocid=OCID)
        self.assertEqual(manifest['unique_releases'], 2)
        self.assertEqual(manifest['pages'][0]['records'], 1)
        self.assertTrue(manifest['complete'])

    def test_empty_record_history_still_counts_its_process(self):
        url = history_url(OCID)
        data = {'uri': url, 'version': '1.1', 'records': [{'ocid': OCID, 'releases': []}]}
        _, manifest = collect(client_with(Response(data, url=url)), url, output=self.output,
                              records=True, expected_ocid=OCID)
        self.assertEqual(manifest['processes'], 1)
        self.assertEqual(manifest['unique_releases'], 0)

    def test_process_mismatch_is_rejected(self):
        with self.assertRaisesRegex(CollectorError, 'does not match'):
            validate_package(encode(package()), expected_ocid='ocds-h6vhtk-000002')

    def test_optional_fields_can_be_missing_and_extensions_preserved(self):
        data = package()
        data['unknownExtension'] = {'anything': [None, 1]}
        parsed, releases = validate_package(encode(data))
        self.assertEqual(parsed['unknownExtension'], data['unknownExtension'])
        self.assertNotIn('awards', releases[0])
        self.assertNotIn('contracts', releases[0])

    def test_invalid_essential_structure(self):
        invalid = [[], {}, {'uri': URL, 'version': '1.1', 'releases': {}},
                   package([None]), package([{'ocid': OCID, 'id': 'synthetic'}]),
                   {**package(), 'links': []}, {**package(), 'links': {'next': 1}}]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(CollectorError):
                validate_package(encode(data))

    def test_nonstandard_json_and_invalid_encoding_are_rejected(self):
        for raw in (b'{"value": NaN}', b'\xff\xfe\xff', b'null'):
            with self.subTest(raw=raw), self.assertRaises(CollectorError):
                validate_package(raw)

    def test_json_numbers_do_not_lose_decimal_precision(self):
        raw = encode(package()).replace(b'"tag":', b'"value": {"amount": 0.1234567890123456789}, "tag":')
        _, releases = validate_package(raw)
        self.assertEqual(releases[0]['value']['amount'], Decimal('0.1234567890123456789'))

    def test_unsafe_or_changed_pagination_is_rejected_before_request(self):
        bad_urls = [URL.replace('www.find-tender.service.gov.uk', 'example.com') + '&cursor=A',
                    URL + '&stages=award&cursor=A', URL,
                    URL.replace('limit=5', 'limit=100') + '&cursor=A',
                    URL.replace('ocdsReleasePackages', 'ocdsRecordPackages') + '&cursor=A']
        for next_url in bad_urls:
            with self.subTest(next_url=next_url):
                client = client_with(Response(package(next_url=next_url)))
                with self.assertRaises(CollectorError):
                    collect(client, URL, output=self.output)
                self.assertEqual(client.opener.open.call_count, 1)

    def test_invalid_collection_limits(self):
        for options in ({'max_pages': 0}, {'max_pages': True}, {'max_seconds': 0}, {'max_seconds': float('nan')}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                collect(client_with(), URL, output=self.output, **options)

    def test_truncated_response_is_preserved_and_marked_failed(self):
        client = client_with(Response(raw=b'abcdefgh'), max_response_bytes=3, max_retries=0)
        with self.assertRaisesRegex(CollectorError, 'max_response_bytes'):
            collect(client, URL, output=self.output)
        path, manifest = self.failed_manifest()
        self.assertEqual(manifest['status'], 'failed')
        self.assertTrue(manifest['attempts'][0]['truncated'])
        self.assertEqual((path.parent / manifest['attempts'][0]['file']).read_bytes(), b'abcd')

    def test_incomplete_http_response_leaves_failed_manifest(self):
        client = client_with(Response(raw=b'{}', headers={'Content-Length': '99'}), max_retries=0)
        with self.assertRaisesRegex(CollectorError, 'Content-Length'):
            collect(client, URL, output=self.output)
        _, manifest = self.failed_manifest()
        self.assertEqual(manifest['status'], 'failed')
        self.assertTrue(manifest['attempts'][0]['truncated'])

    def test_record_structure_and_identity_validation(self):
        for record in (None, {'ocid': OCID}, {'ocid': OCID, 'releases': [], 'compiledRelease': []},
                       {'ocid': 'ocds-h6vhtk-000002', 'releases': [release()]}):
            data = {'uri': URL, 'version': '1.1', 'records': [record]}
            with self.subTest(record=record), self.assertRaises(CollectorError):
                validate_package(encode(data), records=True, expected_ocid=OCID)
