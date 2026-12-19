"""Run schema migrations using the configured database connection."""

import os

from alembic import context
from sqlalchemy import create_engine, pool

from portal.audit import AuditEvent
from portal.auth.models import AuthBase
from portal.customers.models import CustomerAccount
from portal.infrastructure.customer_store import Base as CustomerBase
from portal.notifications.models import OutboxMessage
from portal.workflows.models import Task

config = context.config
assert (
    CustomerAccount.metadata
    is OutboxMessage.metadata
    is Task.metadata
    is AuditEvent.metadata
    is AuthBase.metadata
)
target_metadata = [AuthBase.metadata, CustomerBase.metadata]


def run_with_connection(connection) -> None:
    schema_map = connection.get_execution_options().get("schema_translate_map") or {}
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=schema_map.get(None),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    existing_connection = config.attributes.get("connection")
    if existing_connection is not None:
        run_with_connection(existing_connection)
        return

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be configured before running migrations.")
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        run_with_connection(connection)
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not configured.")
else:
    run_migrations_online()
