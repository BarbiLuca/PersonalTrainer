"""Plain data returned by ``GrocyService``."""

from __future__ import annotations

from dataclasses import dataclass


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
