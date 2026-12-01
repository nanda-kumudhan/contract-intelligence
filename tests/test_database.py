from datetime import datetime, timezone
from decimal import Decimal
import json
from unittest import TestCase, skipUnless

from contract_intelligence.database import exact_json
from .postgres_case import DATABASE_TESTS, PostgreSQLCase


class ExactJSONTests(TestCase):
    def test_exact_decimal_serialisation(self):
        number = Decimal('12345678901234567890123456789.01234567890123456789')
        encoded = exact_json({'value': number, 'zero': Decimal('-0.00'), 'text': '001', 'bool': True})
        decoded = json.loads(encoded, parse_float=Decimal)
        self.assertEqual(decoded['value'], number)
        self.assertEqual(decoded['text'], '001')
        self.assertIs(decoded['bool'], True)
        self.assertEqual(decoded['zero'], 0)

    def test_canonical_equivalent_numbers(self):
        self.assertEqual(exact_json({'x': Decimal('1.000')}), exact_json({'x': 1}))
        with self.assertRaises(ValueError):
            exact_json({'x': float('nan')})


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1 for real PostgreSQL integration tests')
class DatabaseTests(PostgreSQLCase):
    def seed(self, ocid='ocds-h6vhtk-000001', release_id='synthetic-1'):
        from sqlalchemy import insert
        from contract_intelligence.models import Process, Release
        with self.engine.begin() as c:
            c.execute(insert(Process).values(ocid=ocid))
            return c.scalar(insert(Release).values(ocid=ocid, release_id=release_id,
                published_at=datetime(2026, 1, 1, tzinfo=timezone.utc), tags=['tender'],
                payload={'original': Decimal('0.12345678901234567890123456789')}, payload_sha256='a'*64).returning(Release.id))

    def test_migration_is_real_postgres_and_idempotent(self):
        from sqlalchemy import inspect
        from contract_intelligence.database import migrate
        migrate(self.engine)
        tables = inspect(self.engine).get_table_names(schema=self.schema)
        self.assertEqual(len(tables), 15)  # Fourteen model tables and Alembic's version.
        with self.engine.connect() as c:
            self.assertEqual(c.exec_driver_sql('SELECT current_schema()').scalar_one(), self.schema)
            self.assertGreaterEqual(int(c.exec_driver_sql('SHOW server_version_num').scalar_one()), 180000)
            self.assertEqual(c.exec_driver_sql('SELECT version_num FROM alembic_version').scalar_one(), '0002')

    def test_release_uniqueness_and_scoping(self):
        from sqlalchemy import insert
        from sqlalchemy.exc import IntegrityError
        from contract_intelligence.models import Release
        first = self.seed()
        second = self.seed('ocds-h6vhtk-000002')
        self.assertNotEqual(first, second)
        with self.assertRaises(IntegrityError), self.engine.begin() as c:
            c.execute(insert(Release).values(ocid='ocds-h6vhtk-000001', release_id='synthetic-1',
                published_at=datetime.now(timezone.utc), tags=[], payload={}, payload_sha256='b'*64))

    def test_jsonb_and_numeric_are_exact_and_fields_nullable(self):
        from sqlalchemy import insert, select
        from contract_intelligence.models import Award, Contract, Release
        pk = self.seed()
        number = Decimal('45816.13000000000000000001')
        with self.engine.begin() as c:
            c.execute(insert(Award).values(release_pk=pk,local_id='"1"',payload={}))
            c.execute(insert(Contract).values(release_pk=pk,local_id='"1"',award_id='"1"',
                                             amount_gross=number,payload={}))
        with self.engine.connect() as c:
            self.assertEqual(c.scalar(select(Contract.amount_gross)), number)
            self.assertIsNone(c.scalar(select(Contract.end_date)))
            self.assertEqual(c.scalar(select(Release.payload))['original'], Decimal('0.12345678901234567890123456789'))

    def test_foreign_key_cannot_link_across_release_snapshots(self):
        from sqlalchemy import insert
        from sqlalchemy.exc import IntegrityError
        from contract_intelligence.models import Award, Contract
        first = self.seed()
        second = self.seed('ocds-h6vhtk-000002')
        with self.engine.begin() as c:
            c.execute(insert(Award).values(release_pk=first,local_id='"1"',payload={}))
        with self.assertRaises(IntegrityError), self.engine.begin() as c:
            c.execute(insert(Contract).values(release_pk=second,local_id='"1"',award_id='"1"',payload={}))

    def test_database_enforces_immutability(self):
        from sqlalchemy import update, delete
        from sqlalchemy.exc import DBAPIError
        from contract_intelligence.models import Release
        pk = self.seed()
        for statement in (update(Release).where(Release.id==pk).values(payload={}),
                          delete(Release).where(Release.id==pk)):
            with self.assertRaises(DBAPIError), self.engine.begin() as c:
                c.execute(statement)

    def test_currency_constraint_is_real(self):
        from sqlalchemy import insert
        from sqlalchemy.exc import IntegrityError
        from contract_intelligence.models import Award
        pk = self.seed()
        with self.assertRaises(IntegrityError), self.engine.begin() as c:
            c.execute(insert(Award).values(release_pk=pk,local_id='"1"',currency='bad',payload={}))

    def test_schema_check_ignores_only_ledger_and_detects_business_drift(self):
        from pathlib import Path
        from alembic import command
        from alembic.config import Config
        from alembic.util.exc import AutogenerateDiffsDetected
        config=Config(str(Path(__file__).resolve().parent.parent/'alembic.ini'))
        with self.engine.begin() as c:
            config.attributes['connection']=c
            command.check(config)
        with self.engine.begin() as c:
            c.exec_driver_sql('ALTER TABLE procurement_release ADD COLUMN synthetic_drift TEXT')
        with self.assertRaises(AutogenerateDiffsDetected), self.engine.begin() as c:
            config.attributes['connection']=c
            command.check(config)
