from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from contract_intelligence.cli import main
from contract_intelligence.client import history_url
from .helpers import OCID, URL, Response, client_with, http_error, package, release


class CLITests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / 'raw'

    def run_cli(self, argv, client):
        stdout, stderr = StringIO(), StringIO()
        with patch('contract_intelligence.cli.FindATenderClient', return_value=client), redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(argv + ['--output', str(self.output)])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_success_output(self):
        code, stdout, stderr = self.run_cli(['collect', '--updated-to', '2026-11-28T22:00:00'], client_with(Response()))
        self.assertEqual(code, 0)
        self.assertIn('1 unique release(s)', stdout)
        self.assertIn('Status: complete', stdout)
        self.assertEqual(stderr, '')

    def test_limited_output_does_not_claim_completion(self):
        client = client_with(Response(package(next_url=URL + '&cursor=A')))
        code, stdout, _ = self.run_cli(['collect', '--updated-to', '2026-11-28T22:00:00', '--max-pages', '1'], client)
        self.assertEqual(code, 0)
        self.assertIn('Status: limited', stdout)
        self.assertNotIn('Status: complete', stdout)

    def test_failed_command_has_nonzero_exit_and_partial_manifest(self):
        code, stdout, stderr = self.run_cli(['collect', '--updated-to', '2026-11-28T22:00:00'],
                                            client_with(http_error(404), max_retries=0))
        self.assertEqual(code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('partial manifest:', stderr)
        self.assertNotIn('Traceback', stderr)

    def test_history_command(self):
        url = history_url(OCID)
        data = {'uri': url, 'version': '1.1', 'records': [{'ocid': OCID, 'releases': [release()]}]}
        code, stdout, _ = self.run_cli(['history', OCID], client_with(Response(data, url=url)))
        self.assertEqual(code, 0)
        self.assertIn('1 unique release(s)', stdout)

    def test_bad_arguments_exit_two(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            main(['collect', '--limit', '0'])
        self.assertEqual(error.exception.code, 2)

    def test_history_release_format(self):
        url = history_url(OCID, records=False)
        code, stdout, _ = self.run_cli(['history', OCID, '--format', 'releases'],
                                       client_with(Response(package([release(), release(2)]), url=url)))
        self.assertEqual(code, 0)
        self.assertIn('2 unique release(s)', stdout)
