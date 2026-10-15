"""Plain data returned by ``GrocyService``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class UserfieldSpec:
    """A userfield of Grocy products that the pantry code reads and writes."""

    name: str
    caption: str
    type: str


@dataclass(frozen=True)
class SetupResult:
    """What ``grocy setup`` found on the instance, as labels such as ``unit g`` or ``userfield yazio``."""

    created: list[str]
    existing: list[str]


@dataclass(frozen=True)
class PantryProduct:
    """One product of the Grocy pantry, as ``grocy list`` shows it.

    ``grams`` and ``best_before_date`` are ``None`` for an ``always_home`` product, which
    keeps no quantity. Any other product out of stock has 0 g and no date.
    """

    id: int
    name: str
    always_home: bool
    grams: float | None
    best_before_date: date | None  # nearest due date among the stock entries
    yazio: str | None
    yazio_id: str | None
    location: str | None


@dataclass(frozen=True)
class NewProduct:
    """A product to create with ``grocy product add``; it starts with no quantity."""

    name: str
    location: str  # name of an existing Grocy location
    yazio: str | None = None
    yazio_id: str | None = None
    always_home: bool = False
    note: str | None = None  # stored as the product description


@dataclass(frozen=True)
class ProductChanges:
    """The fields ``grocy product update`` changes: ``None`` keeps a field as it is.

    An empty ``yazio``, ``yazio_id`` or ``note`` clears that field.
    """

    name: str | None = None
    location: str | None = None
    yazio: str | None = None
    yazio_id: str | None = None
    always_home: bool | None = None
    note: str | None = None
