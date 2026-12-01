"""Real PostgreSQL integration tests. All API fixtures are explicitly synthetic.

The correction regression uses amounts and dates observed in CI-001; it is not
presented as a full genuine API response. Live imports are tested separately.
"""

from contextlib import redirect_stdout
from copy import deepcopy
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from contract_intelligence.collector import collect
from contract_intelligence.database import exact_json
from .helpers import OCID, URL, Response, client_with, package, release
from .postgres_case import DATABASE_TESTS, PostgreSQLCase


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1 for real PostgreSQL ingestion tests')
class IngestionTests(PostgreSQLCase):
    def setUp(self):
        super().setUp()
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def capture(self, releases):
        payload = package(releases)
        client = client_with(Response(raw=exact_json(payload).encode()))
        run, _ = collect(client, URL, output=self.root / 'raw')
        return run

    def ingest(self, run):
        from contract_intelligence.ingest import ingest_collection
        return ingest_collection(self.engine, run)

    def counts(self):
        from contract_intelligence.ingest import database_counts
        return database_counts(self.engine)

    def rich(self):
        return {**release(), 'buyer': {'id': 'buyer'}, 'parties': [
            {'id':'buyer','name':'Synthetic buyer','roles':['buyer']},
            {'id':'supplier','name':'Synthetic supplier','roles':['supplier'],
             'identifier':{'scheme':'GB-COH','id':'00000001'}}],
            'tender':{'value':{'amount':1000,'currency':'GBP'}},
            'awards':[{'id':'1','value':{'amount':500,'currency':'GBP'},'suppliers':[{'id':'supplier'}]},
                      {'id':'2','suppliers':[{'id':'supplier'}]}],
            'contracts':[{'id':'1','awardID':'1','value':{'amount':Decimal('450.01'),'currency':'GBP'},
                          'period':{'startDate':'2026-01-01T00:00:00Z','endDate':'2027-01-01T00:00:00Z'}},
                         {'id':'2','awardID':'2'}]}

    def test_first_import_repeat_and_provenance_are_idempotent(self):
        run = self.capture([self.rich()])
        before = {path:path.read_bytes() for path in run.iterdir()}
        first = self.ingest(run)
        self.assertEqual((first['inserted'],first['failed'],first['conflicting']),(1,0,0))
        first_counts = self.counts()
        repeated = self.ingest(run)
        self.assertEqual((repeated['inserted'],repeated['skipped'],repeated['failed']),(0,1,0))
        self.assertEqual(self.counts(), first_counts)
        self.assertEqual(first_counts['award'],2)
        self.assertEqual(first_counts['contract'],2)
        self.assertEqual(first_counts['award_supplier'],2)
        self.assertEqual(first_counts['source_response'],1)
        self.assertEqual(first_counts['release_source'],1)
        self.assertEqual(before,{path:path.read_bytes() for path in run.iterdir()})

    def test_conflicting_identity_does_not_overwrite(self):
        from sqlalchemy import select
        from contract_intelligence.models import Release
        original = self.rich()
        self.ingest(self.capture([original]))
        changed = deepcopy(original)
        changed['contracts'][0]['value']['amount'] = Decimal('999.99')
        conflicting_run = self.capture([changed])
        report = self.ingest(conflicting_run)
        self.assertEqual(report['conflicting'],1)
        self.assertEqual(report['inserted'],0)
        with self.engine.connect() as c:
            stored = c.scalar(select(Release.payload))
        self.assertEqual(stored['contracts'][0]['value']['amount'],Decimal('450.01'))
        self.assertEqual(self.counts()['release_conflict'],1)
        counts = self.counts()
        self.ingest(conflicting_run)
        self.assertEqual(self.counts(),counts)

    def test_historical_correction_both_versions_remain_exact(self):
        from sqlalchemy import select
        from contract_intelligence.models import Contract, Release
        original, corrected = self.rich(), self.rich()
        original.update(id='023791-2026',date='2026-03-17T08:07:30Z')
        corrected.update(id='112825-2026',date='2026-11-28T00:31:43Z')
        original['contracts'][0]['value']['amountGross'] = 45816132
        corrected['contracts'][0]['value']['amountGross'] = Decimal('45816.13')
        report = self.ingest(self.capture([original,corrected]))
        self.assertEqual((report['inserted'],report['failed']),(2,0))
        with self.engine.connect() as c:
            values = c.execute(select(Release.release_id,Contract.amount_gross)
                .join(Contract,Contract.release_pk==Release.id).where(Contract.local_id=='"1"')
                .order_by(Release.published_at)).all()
        self.assertEqual(values,[('023791-2026',Decimal('45816132')),('112825-2026',Decimal('45816.13'))])

    def test_actual_constraint_failure_rolls_back_every_related_row(self):
        broken = self.rich()
        broken['contracts'].append(deepcopy(broken['contracts'][0]))  # Duplicate composite PK.
        report = self.ingest(self.capture([broken]))
        self.assertEqual((report['failed'],report['inserted']),(1,0))
        self.assertIn('23505',report['errors'][0]['error'])
        self.assertTrue(all(count==0 for count in self.counts().values()))

    def test_bad_release_does_not_prevent_following_valid_release(self):
        broken = self.rich()
        broken['contracts'][0]['value']['currency'] = 'bad'
        good = {**release(2)}
        report = self.ingest(self.capture([broken,good]))
        self.assertEqual((report['failed'],report['inserted']),(1,1))
        self.assertEqual(self.counts()['procurement_release'],1)
        self.assertEqual(self.counts()['contract'],0)

    def test_missing_optional_fields_stay_nullable(self):
        report = self.ingest(self.capture([{**release(),'awards':[{'id':'1'}],
                                          'contracts':[{'id':'1','awardID':'1'}]}]))
        self.assertEqual(report['inserted'],1)
        self.assertEqual(report['failed'],0)
        from sqlalchemy import select
        from contract_intelligence.models import Contract
        with self.engine.connect() as c:
            row = c.execute(select(Contract.amount,Contract.end_date,Contract.currency)).one()
        self.assertEqual(tuple(row),(None,None,None))

    def test_missing_award_and_party_details_are_marked_reference_only(self):
        r = {**release(),'buyer':{'id':'buyer','name':'Reference only'},
             'contracts':[{'id':'1','awardID':'missing'}]}
        report = self.ingest(self.capture([r]))
        self.assertEqual((report['inserted'],report['failed']),(1,0))
        from sqlalchemy import select
        from contract_intelligence.models import Award, Party
        with self.engine.connect() as c:
            self.assertTrue(c.scalar(select(Award.reference_only)))
            self.assertTrue(c.scalar(select(Party.reference_only)))

    def test_same_local_ids_in_different_processes_do_not_collide(self):
        first,second=self.rich(),self.rich()
        second['ocid']='ocds-h6vhtk-000002'
        report=self.ingest(self.capture([first,second]))
        self.assertEqual((report['inserted'],report['failed']),(2,0))
        self.assertEqual(self.counts()['party'],4)
        self.assertEqual(self.counts()['award'],4)
        self.assertEqual(self.counts()['contract'],4)

    def test_string_and_integer_award_ids_remain_distinct(self):
        r={**release(),'awards':[{'id':1},{'id':'1'}],
           'contracts':[{'id':1,'awardID':1},{'id':'1','awardID':'1'}]}
        report=self.ingest(self.capture([r]))
        self.assertEqual((report['inserted'],report['failed']),(1,0))
        self.assertEqual(self.counts()['award'],2)
        self.assertEqual(self.counts()['contract'],2)

    def test_manifest_hash_mismatch_is_rejected(self):
        run=self.capture([release()])
        next(run.glob('response-*.json')).write_bytes(b'changed bytes')
        report=self.ingest(run)
        self.assertEqual(report['failed_inputs'],1)
        self.assertEqual(report['inserted'],0)
        self.assertTrue(all(count==0 for count in self.counts().values()))

    def test_no_manifest_means_no_fabricated_provenance(self):
        from contract_intelligence.client import CollectorError
        with self.assertRaisesRegex(CollectorError,'No collector manifest'):
            self.ingest(self.root)

    def test_manifest_path_traversal_is_rejected(self):
        run=self.capture([release()])
        path=run/'manifest.json';manifest=json.loads(path.read_text())
        manifest['pages'][0]['file']='../outside.json'
        path.write_text(json.dumps(manifest))
        report=self.ingest(run)
        self.assertEqual(report['failed_inputs'],1)
        self.assertEqual(self.counts()['procurement_release'],0)

    def test_extensions_metadata_is_not_a_business_conflict(self):
        self.ingest(self.capture([release()]))
        report=self.ingest(self.capture([{**release(),'extensions':['synthetic-metadata']}]))
        self.assertEqual((report['skipped'],report['conflicting']),(1,0))
        self.assertEqual(self.counts()['release_source'],2)

    def test_record_views_are_not_ingested(self):
        from contract_intelligence.client import history_url
        url=history_url(OCID)
        data={'uri':url,'version':'1.1','records':[{'ocid':OCID,'releases':[release(),release(2)],
              'compiledRelease':release(3),'versionedRelease':{'releases':[release(4)]}}]}
        run,_=collect(client_with(Response(raw=exact_json(data).encode(),url=url)),url,
                      output=self.root/'raw',records=True,expected_ocid=OCID)
        report=self.ingest(run)
        self.assertEqual((report['inserted'],report['failed']),(2,0))

    def test_cli_uses_real_database_engine(self):
        from contract_intelligence.cli import main
        run=self.capture([release()]);output=StringIO()
        with patch('contract_intelligence.database.make_engine',return_value=self.engine),redirect_stdout(output):
            code=main(['ingest',str(run)])
        self.assertEqual(code,0)
        self.assertEqual(json.loads(output.getvalue())['inserted'],1)

    def test_existing_report_is_rejected_before_database_writes(self):
        from contextlib import redirect_stderr
        from contract_intelligence.cli import main
        run=self.capture([release()])
        destination=self.root/'existing.json'
        destination.write_bytes(b'original report')
        with patch('contract_intelligence.database.make_engine',return_value=self.engine) as factory, redirect_stderr(StringIO()):
            code=main(['ingest',str(run),'--json-report',str(destination)])
        self.assertEqual(code,1)
        self.assertEqual(destination.read_bytes(),b'original report')
        self.assertEqual(self.counts()['procurement_release'],0)
        factory.assert_not_called()
