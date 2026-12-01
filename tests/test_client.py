from datetime import datetime, timezone
from http.client import IncompleteRead
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from contract_intelligence.client import (
    BASE_URL, CollectorError, FindATenderClient, NoRedirects,
    history_url, release_url, validate_url,
)
from .helpers import OCID, URL, Response, client_with, http_error


class ClientTests(TestCase):
    def test_success_preserves_bytes_timeout_and_metadata(self):
        raw = b'{ "synthetic": "untouched" }\n'
        client = client_with(Response(raw=raw), timeout=7)
        attempts = []
        result = client.fetch(URL, on_attempt=attempts.append)
        self.assertEqual(result.body, raw)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.request_url, URL)
        self.assertEqual(result.source_url, URL)
        self.assertIsNotNone(datetime.fromisoformat(result.retrieved_at).tzinfo)
        self.assertEqual(attempts, [result])
        self.assertEqual(client.opener.open.call_args.kwargs['timeout'], 7)

    def test_release_url_has_frozen_window_and_no_stages(self):
        url = release_url(limit=3, updated_from="2026-01-01T00:00:00", updated_to="2026-01-02T00:00:00")
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query, {"limit": ["3"], "updatedFrom": ["2026-01-01T00:00:00"],
                                 "updatedTo": ["2026-01-02T00:00:00"]})
        self.assertIn("updatedTo", parse_qs(urlsplit(release_url()).query))

    def test_invalid_windows_and_limits(self):
        for options in ({"limit": 0}, {"limit": 101}, {"limit": True},
                        {"updated_to": "2026-02-30T00:00:00"},
                        {"updated_to": "2026-01-01"},
                        {"updated_from": "2027-01-01T00:00:00", "updated_to": "2026-01-01T00:00:00"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                release_url(**options)

    def test_history_endpoints_and_invalid_ocid(self):
        self.assertEqual(history_url(OCID), BASE_URL + "ocdsRecordPackages/" + OCID)
        self.assertEqual(history_url(OCID, records=False), BASE_URL + "ocdsReleasePackages/" + OCID)
        with self.assertRaises(ValueError):
            history_url("../not-a-process")

    def test_url_restrictions(self):
        for url in ("http://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages",
                    URL.replace("www.find-tender.service.gov.uk", "example.com"),
                    URL.replace("www.", "user:secret@www."),
                    URL + "&stages=award", URL + "&cursor=a&cursor=b", URL + "#fragment",
                    URL.replace("ocdsReleasePackages", "../private"), URL + "\n"):
            with self.subTest(url=url), self.assertRaises(CollectorError):
                validate_url(url)

    def test_redirect_is_refused(self):
        with self.assertRaisesRegex(CollectorError, "redirect refused"):
            NoRedirects().redirect_request(None, None, 302, "", {}, "https://example.com")

    def test_unexpected_response_url_is_refused(self):
        client = client_with(Response(url=URL + "&cursor=unexpected"))
        with self.assertRaisesRegex(CollectorError, "Unexpected response URL"):
            client.fetch(URL)

    def test_404_is_not_retried_and_error_body_is_observable(self):
        client = client_with(http_error(404))
        attempts = []
        with self.assertRaisesRegex(CollectorError, "HTTP 404"):
            client.fetch(URL, on_attempt=attempts.append)
        self.assertEqual(client.opener.open.call_count, 1)
        self.assertEqual(attempts[0].body, b'synthetic error body')

    @patch('contract_intelligence.client.time.sleep')
    def test_server_error_then_success(self, sleep):
        client = client_with(http_error(500), Response())
        self.assertEqual(client.fetch(URL).status, 200)
        sleep.assert_called_once_with(1)
        self.assertEqual(client.opener.open.call_count, 2)

    @patch('contract_intelligence.client.time.sleep')
    def test_retry_after_seconds_is_respected(self, sleep):
        for status in (429, 503):
            with self.subTest(status=status):
                sleep.reset_mock()
                client = client_with(http_error(status, headers={"Retry-After": "7"}), Response())
                client.fetch(URL)
                sleep.assert_called_once_with(7)

    @patch('contract_intelligence.client.time.sleep')
    @patch('contract_intelligence.client.datetime')
    def test_retry_after_http_date(self, clock, sleep):
        clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        client = client_with(http_error(503, headers={"Retry-After": "Thu, 01 Jan 2026 00:00:09 GMT"}), Response())
        client.fetch(URL)
        sleep.assert_called_once_with(9)

    @patch('contract_intelligence.client.time.sleep')
    def test_retry_after_above_limit_is_not_shortened(self, sleep):
        client = client_with(http_error(429, headers={"Retry-After": "99"}), max_retry_wait=10)
        with self.assertRaisesRegex(CollectorError, "exceeds max_retry_wait"):
            client.fetch(URL)
        sleep.assert_not_called()
        self.assertEqual(client.opener.open.call_count, 1)

    @patch('contract_intelligence.client.time.sleep')
    def test_bad_retry_after_does_not_retry(self, sleep):
        client = client_with(http_error(503, headers={"Retry-After": "tomorrow"}))
        with self.assertRaisesRegex(CollectorError, "Invalid Retry-After"):
            client.fetch(URL)
        sleep.assert_not_called()

    @patch('contract_intelligence.client.time.sleep')
    def test_retry_budget_is_bounded(self, sleep):
        client = client_with(http_error(503), http_error(503), http_error(503), max_retries=2)
        with self.assertRaisesRegex(CollectorError, "after 3 attempt"):
            client.fetch(URL)
        self.assertEqual(client.opener.open.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])

    @patch('contract_intelligence.client.time.sleep')
    def test_timeout_then_success(self, sleep):
        client = client_with(TimeoutError("synthetic timeout"), Response())
        attempts = []
        self.assertEqual(client.fetch(URL, on_attempt=attempts.append).status, 200)
        self.assertIsNone(attempts[0].body)
        self.assertIn("timeout", attempts[0].error)
        self.assertEqual(len(attempts), 2)

    def test_network_error_with_no_retries(self):
        client = client_with(URLError("synthetic DNS failure"), max_retries=0)
        with self.assertRaisesRegex(CollectorError, "DNS failure"):
            client.fetch(URL)
        self.assertEqual(client.opener.open.call_count, 1)

    def test_expired_budget_prevents_request(self):
        client = client_with()
        with self.assertRaisesRegex(CollectorError, "budget exhausted"):
            client.fetch(URL, deadline=0)
        client.opener.open.assert_not_called()

    @patch('contract_intelligence.client.time.sleep')
    def test_retry_delay_over_remaining_budget(self, sleep):
        with patch('contract_intelligence.client.time.monotonic', return_value=10):
            client = client_with(http_error(503, headers={"Retry-After": "20"}))
            with self.assertRaisesRegex(CollectorError, "remaining collection time"):
                client.fetch(URL, deadline=15)
        sleep.assert_not_called()

    def test_response_size_limit_marks_partial_body(self):
        client = client_with(Response(raw=b'abcdef'), max_response_bytes=3)
        attempts = []
        with self.assertRaisesRegex(CollectorError, "max_response_bytes"):
            client.fetch(URL, on_attempt=attempts.append)
        self.assertTrue(attempts[0].truncated)
        self.assertEqual(attempts[0].body, b'abcd')

    def test_incomplete_http_body_becomes_collection_failure(self):
        response = Response()
        response.read1 = lambda size: (_ for _ in ()).throw(IncompleteRead(b'partial', 4))
        client = client_with(response, max_retries=0)
        attempts = []
        with self.assertRaisesRegex(CollectorError, "IncompleteRead"):
            client.fetch(URL, on_attempt=attempts.append)
        self.assertTrue(attempts[0].truncated)
        self.assertEqual(attempts[0].body, b'partial')

    def test_content_length_mismatch_is_not_success(self):
        client = client_with(Response(raw=b'{}', headers={"Content-Length": "99"}), max_retries=0)
        with self.assertRaisesRegex(CollectorError, "Content-Length"):
            client.fetch(URL)

    def test_configuration_rejects_unbounded_numbers(self):
        for options in ({"timeout": 0}, {"timeout": float('nan')}, {"backoff": -1},
                        {"max_retries": -1}, {"max_retries": 11},
                        {"max_response_bytes": 0}, {"max_retry_wait": float('inf')}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                FindATenderClient(**options)
