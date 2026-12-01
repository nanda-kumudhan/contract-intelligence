from alembic import context
from contract_intelligence.database import make_engine
from contract_intelligence.models import Base


def run(connection):
    schema = connection.exec_driver_sql("SELECT current_schema()").scalar_one()
    # With an explicit version-table schema, reflection can report the same
    # internal table under schema=None. Never propose dropping Alembic's ledger.
    def include_object(obj, name, kind, reflected, compare_to):
        return not (kind == "table" and name == "alembic_version")
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True,
                      version_table_schema=schema, include_object=include_object)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    engine = make_engine()
    try:
        with engine.begin() as connection:
            run(connection)
    finally:
        engine.dispose()
