"""Optional PostgreSQL configuration. Collector/profiler remain dependency-free."""

from decimal import Decimal
import json
import os
from pathlib import Path
import re


def exact_json(value) -> str:
    """Encode JSON numbers as numbers, preserving Decimal precision exactly."""
    if value is None or isinstance(value, (str, bool, int)):
        return json.dumps(value, ensure_ascii=True)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite JSON number")
        if value == 0:
            return "0"
        number = format(value, "f")
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        return number
    if isinstance(value, list):
        return "[" + ",".join(exact_json(item) for item in value) + "]"
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return "{" + ",".join(json.dumps(key) + ":" + exact_json(value[key]) for key in sorted(value)) + "}"
    raise ValueError("Expected parsed JSON values with exact numeric types")


def database_url(variable: str = "DATABASE_URL") -> str:
    value = os.environ.get(variable)
    if value is None and variable == "DATABASE_URL":
        path = Path(".env.db")
        if path.exists():
            for line in path.read_text().splitlines():
                key, separator, candidate = line.partition("=")
                if separator and key == variable:
                    value = candidate.strip()
    if not value or not value.startswith("postgresql+psycopg://"):
        raise ValueError(f"Set {variable} to a PostgreSQL Psycopg SQLAlchemy URL")
    return value


def make_engine(url: str | None = None, *, schema: str | None = None):
    from sqlalchemy import create_engine
    if url is None:
        url = database_url()
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Only PostgreSQL with Psycopg is supported")
    options = {"connect_timeout": 5}
    if schema is not None:
        if not re.fullmatch(r"ci_test_[a-f0-9]+", schema):
            raise ValueError("Invalid isolated test schema name")
        options["options"] = f"-csearch_path={schema},public"
    return create_engine(url, connect_args=options, json_serializer=exact_json,
                         json_deserializer=lambda value: json.loads(value, parse_float=Decimal),
                         hide_parameters=True, pool_pre_ping=True)


def migrate(engine) -> None:
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
