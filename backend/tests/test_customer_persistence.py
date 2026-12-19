import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from portal.domain.customer import Customer, CustomerEmail, CustomerName
from portal.infrastructure.customer_store import create_customer_store


@pytest.fixture
def isolated_database_url() -> Iterator[str]:
    """A URL whose connections use a throwaway schema, leaving `public` untouched."""
    url = make_url(os.environ["TEST_DATABASE_URL"])
    schema = f"test_{uuid4().hex}"
    admin_engine = create_engine(url)
    with admin_engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        yield url.update_query_dict(
            {"options": f"-csearch_path={schema}"}
        ).render_as_string(hide_password=False)
    finally:
        with admin_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin_engine.dispose()


def test_customer_name_cannot_be_blank() -> None:
    with pytest.raises(ValueError):
        CustomerName("")


@pytest.mark.integration
def test_customer_round_trips_through_hike_postgresql(
    isolated_database_url: str,
) -> None:
    store = create_customer_store(isolated_database_url)
    store.create_schema()
    email = f"{uuid4()}@example.com"
    customer = Customer(name=CustomerName("Jane Smith"), email=CustomerEmail(email))

    with store.unit_of_work(store.repository):
        store.repository.save(customer)
        store.unit_of_work.commit()

    with store.unit_of_work(store.repository):
        loaded = store.repository.get_one(customer.get_id())
        assert loaded.name.value == "Jane Smith"
        assert loaded.email.value == email
    store.engine.dispose()


@pytest.mark.integration
def test_multiple_stores_can_be_created_in_one_process() -> None:
    database_url = os.environ["TEST_DATABASE_URL"]
    first = create_customer_store(database_url)
    second = create_customer_store(database_url)
    first.engine.dispose()
    second.engine.dispose()
