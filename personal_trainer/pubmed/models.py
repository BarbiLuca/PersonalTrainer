"""Typed views over the PubMed responses we care about."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Area:
    """One of the six fixed research areas of the Nutritionist's feed, with its PubMed query."""

    key: str
    description: str
    query: str


@dataclass(frozen=True)
class Paper:
    """One article of the feed: what the skill needs to pick it, no abstract.

    ``published`` is PubMed's own text, not a date: it may be a full day
    ("2026 Sep 15"), a month ("2026 Sep-Oct") or a year ("2026").
    """

    pmid: str
    published: str
    journal: str
    areas: tuple[str, ...]
    title: str
