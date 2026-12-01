"""Opt-in real PostgreSQL tests; each test owns only a fresh random schema."""

import importlib.util
import os
from unittest import TestCase
from uuid import uuid4

DATABASE_TESTS = os.environ.get("CI_RUN_DB_TESTS") == "1"


class PostgreSQLCase(TestCase):
    def setUp(self):
        from contract_intelligence.database import database_url, make_engine, migrate
        self.schema = 'ci_test_' + uuid4().hex
        self.admin = make_engine(database_url())
        with self.admin.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA {self.schema}')
        self.addCleanup(self.cleanup_schema)
        self.engine = make_engine(database_url(), schema=self.schema)
        self.addCleanup(self.engine.dispose)
        migrate(self.engine)

    def cleanup_schema(self):
        # Only the UUID schema created above; never truncate or drop public data.
        with self.admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA {self.schema} CASCADE')
        self.admin.dispose()
