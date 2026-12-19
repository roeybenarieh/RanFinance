import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.schema import CreateSchema, DropSchema


@pytest.mark.integration
def test_auth_migration_can_upgrade_and_downgrade() -> None:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    schema = f"test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
        with engine.begin() as connection:
            isolated = connection.execution_options(schema_translate_map={None: schema})
            config.attributes["connection"] = isolated
            command.upgrade(config, "head")
            tables = set(inspect(connection).get_table_names(schema=schema))
            assert {
                "admin_accounts",
                "admin_sessions",
                "login_attempt_windows",
                "customers",
                "customer_accounts",
                "customer_invitations",
                "customer_sessions",
                "outbox_messages",
            } <= tables
            command.downgrade(config, "base")
            tables = set(inspect(connection).get_table_names(schema=schema))
            assert "admin_accounts" not in tables
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()
