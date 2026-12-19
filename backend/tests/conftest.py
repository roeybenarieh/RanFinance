import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from helpers import ADMIN_PASSWORD, ORIGIN
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from portal.auth.service import provision_admin
from portal.main import create_app


@pytest.fixture
def environment() -> Iterator[tuple[TestClient, sessionmaker]]:
    """A migrated, isolated schema with one admin and an app wired to it."""
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    schema = f"test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
    with isolated.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    factory = sessionmaker(bind=isolated)
    provision_admin(factory, "admin@example.com", ADMIN_PASSWORD)
    app = create_app(db_factory=factory, allowed_origin=ORIGIN, secure_cookie=True)
    app.state.document_scanner = lambda content: True
    try:
        with TestClient(app, base_url=ORIGIN) as client:
            yield client, factory
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()
