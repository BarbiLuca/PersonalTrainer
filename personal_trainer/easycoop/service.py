"""Full sync of the EasyCoop catalogue into the local SQLite copy, and offline re-parsing of its nutrition labels."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Callable, Iterable, Protocol, Sequence

from personal_trainer.easycoop.client import EasyCoopError
from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES, Category, CatalogueProduct
from personal_trainer.easycoop.nutrition import NutritionFacts, parse_nutrition
from personal_trainer.easycoop.repository import CatalogueRepository

# A single query never returns more than 10,000 results: later pages come back
# empty with no error. Every in-scope category is well below it (Dispensa,
# the largest, had 3,376 products on 2026-09-26).
API_RESULT_CAP = 10_000

OnCategory = Callable[[Category, int], None]


class CatalogueIncompleteError(EasyCoopError):
    """A category returned fewer products than it declared, or an empty page before its last one."""


class CategoryProductsSource(Protocol):
    """The part of ``EasyCoopClient`` the service needs; lets tests script the pages."""

    def get_category_products(self, category_uid: str, page: int, page_size: int) -> dict[str, Any]:
        """One page of a category's products; see ``EasyCoopClient.get_category_products``.

        @param category_uid: Category ``uid``.
        @param page: 1-based page number.
        @param page_size: Items per page.
        @return: Raw ``products`` object with ``total_count`` and ``items``.
        @throws EasyCoopApiError: If the API answers with an error.
        """
        ...


@dataclass(frozen=True)
class NutritionCoverage:
    """How many products have a nutrition label, and how many of those the parser could not read.

    A parse failure is a label from which kcal or protein could not be read
    (see ``NutritionFacts.has_kcal_and_protein``); mineral waters, whose label
    is a chemical analysis, always count as failures.
    """

    with_label: int
    parse_failures: int

    @classmethod
    def of(cls, labels: Iterable[NutritionFacts | None]) -> "NutritionCoverage":
        """Count over the parsed labels of a set of products; ``None`` means the product has no label.

        @param labels: One entry per product.
        @return: The counts.
        """
        parsed = [facts for facts in labels if facts is not None]
        return cls(with_label=len(parsed), parse_failures=sum(not f.has_kcal_and_protein for f in parsed))


@dataclass(frozen=True)
class SyncReport:
    """Outcome of a full sync.

    ``products`` counts distinct skus; ``listings`` counts (category, product)
    pairs, so a product listed in two categories counts once and twice.
    ``attributes_missing`` counts the products stored without attributes because
    the shop's server failed on them (see ``CatalogueProduct.attributes_missing``).
    """

    products: int
    listings: int
    synced_at: datetime
    nutrition: NutritionCoverage
    attributes_missing: int


class CatalogueService:
    """Downloads the in-scope categories page by page and swaps the local copy only when all of them are complete."""

    def __init__(
        self,
        client: CategoryProductsSource,
        repository: CatalogueRepository,
        page_size: int,
        categories: Sequence[Category] = CATALOGUE_CATEGORIES,
        clock: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    ) -> None:
        """
        @param client: EasyCoop client (or a scripted stand-in).
        @param repository: Where the catalogue is stored.
        @param page_size: Products per request, 1-500 (validated by the settings and the client).
        @param categories: Categories to crawl; defaults to the in-scope catalogue.
        @param clock: Returns the sync timestamp; injected so tests are deterministic.
        """
        self._client = client
        self._repository = repository
        self._page_size = page_size
        self._categories = categories
        self._clock = clock

    def sync(self, on_category: OnCategory | None = None) -> SyncReport:
        """Download every category and replace the local catalogue.

        Everything is read into memory first; the database is written only
        after every category passed the completeness check, in one transaction,
        so a failure at any point leaves the previous copy as it was.

        Products whose attributes the shop's server fails on are stored without
        them and count as read for the completeness check.

        @param on_category: Called after each complete category with its product count (progress output).
        @return: Counts and timestamp of the stored catalogue.
        @throws CatalogueIncompleteError: If a category is incomplete (see ``_crawl_category``).
        @throws EasyCoopApiError: If the API answers with an error other than a
            failure on single products' attributes.
        @throws requests.RequestException: Network failure.
        @throws sqlite3.Error: If the database cannot be written.
        @throws KeyError: If a product in the response has no ``sku`` (malformed API data).
        """
        products: dict[str, CatalogueProduct] = {}
        listings = 0
        for category in self._categories:
            items = self._crawl_category(category)
            for item in items:
                sku = str(item["sku"])
                product = products.get(sku) or CatalogueProduct.from_api(item)
                products[sku] = replace(product, categories=(*product.categories, category))
            listings += len(items)
            if on_category is not None:
                on_category(category, len(items))

        synced_at = self._clock()
        self._repository.replace_all(list(products.values()), synced_at)
        return SyncReport(
            products=len(products),
            listings=listings,
            synced_at=synced_at,
            nutrition=NutritionCoverage.of(p.nutrition for p in products.values()),
            attributes_missing=sum(p.attributes_missing for p in products.values()),
        )

    def reparse_nutrition(self) -> NutritionCoverage:
        """Parse the stored raw nutrition labels again and overwrite the per-100 g columns.

        Reads only the local database: no request is made, so a parser fix can
        be applied without downloading the catalogue again.

        @return: Counts over the stored products that have a label.
        @throws sqlite3.Error: If the database cannot be read or written.
        """
        facts_by_sku = {sku: parse_nutrition(raw) for sku, raw in self._repository.nutrition_labels()}
        self._repository.update_nutrition(facts_by_sku)
        return NutritionCoverage.of(facts_by_sku.values())

    def _crawl_category(self, category: Category) -> list[dict[str, Any]]:
        """Read all pages of one category and check them against its declared ``total_count``.

        The check counts distinct skus, not rows: without a stable sort, pages
        can shift and return one product twice and another never, which a row
        count would not notice.

        @return: The category's items, one per sku (first occurrence kept), so a
            product repeated across pages is not listed in the category twice.
        @throws CatalogueIncompleteError: On zero or over-cap totals, an empty page
            before the last expected one, or fewer distinct products than declared.
        """
        first = self._client.get_category_products(category.uid, page=1, page_size=self._page_size)
        total = int(first.get("total_count") or 0)
        if total <= 0:
            raise CatalogueIncompleteError(f"{category.name}: the API declares no products (category moved or renamed?)")
        if total > API_RESULT_CAP:
            raise CatalogueIncompleteError(
                f"{category.name}: {total} products exceed the API cap of {API_RESULT_CAP} results per query"
            )

        expected_pages = math.ceil(total / self._page_size)
        items: list[dict[str, Any]] = []
        for page in range(1, expected_pages + 1):
            body = first if page == 1 else self._client.get_category_products(category.uid, page, self._page_size)
            page_items = body.get("items") or []
            if not page_items:
                raise CatalogueIncompleteError(f"{category.name}: page {page} of {expected_pages} is empty")
            items.extend(page_items)

        unique: dict[str, dict[str, Any]] = {}
        for item in items:
            unique.setdefault(str(item["sku"]), item)
        if len(unique) != total:
            raise CatalogueIncompleteError(f"{category.name}: read {len(unique)} of {total} products declared by the API")
        return list(unique.values())
