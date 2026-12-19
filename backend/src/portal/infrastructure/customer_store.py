"""Hike/PostgreSQL persistence wiring for the customer aggregate."""

from dataclasses import dataclass

from hike import UnitOfWork
from hike.persistence.providers.sqlalchemy import (
    DictAutoSQLAlchemyMapper,
    SQLAlchemyDBContext,
    SQLAlchemyRepository,
)
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from portal.domain.customer import Customer


class Base(DeclarativeBase):
    pass


customer_mapper = DictAutoSQLAlchemyMapper(Customer, base=Base)


@dataclass
class CustomerStore:
    engine: Engine
    repository: SQLAlchemyRepository
    unit_of_work: UnitOfWork

    def create_schema(self) -> None:
        """Create the proof-of-concept schema in a disposable database."""
        Base.metadata.create_all(self.engine)


def create_customer_store(database_url: str) -> CustomerStore:
    engine = create_engine(database_url)
    repository = SQLAlchemyRepository(Customer, customer_mapper)
    context = SQLAlchemyDBContext(sessionmaker(bind=engine))
    return CustomerStore(engine, repository, UnitOfWork(context))
