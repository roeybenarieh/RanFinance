"""Customer domain model built with Hike."""

from collections.abc import Callable
from typing import ClassVar

from hike import Field, UuidAggregate, ValueObject, max_length, non_empty


class CustomerName(ValueObject[str]):
    __validators__: ClassVar[list[Callable[[str], None]]] = [non_empty, max_length(200)]


class CustomerEmail(ValueObject[str]):
    __validators__: ClassVar[list[Callable[[str], None]]] = [non_empty, max_length(254)]


class Customer(UuidAggregate):
    name: Field[CustomerName]
    email: Field[CustomerEmail]
