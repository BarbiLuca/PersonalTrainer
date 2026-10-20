"""Full and price-only syncs of the EasyCoop catalogue into the local SQLite copy, offline re-parsing of its nutrition labels, and search."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Callable, Iterable, Mapping, Protocol, Sequence

from personal_trainer.easycoop.client import EasyCoopError
from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES, Category, CatalogueProduct, ProductPrices
from personal_trainer.easycoop.nutrition import NUTRITION_FIELDS, NutritionFacts, parse_nutrition
from personal_trainer.easycoop.repository import CatalogueRepository

# A single query never returns more than 10,000 results: later pages come back
# empty with no error. Every in-scope category is well below it (Dispensa,
# the largest, had 3,376 products on 2026-09-26).
API_RESULT_CAP = 10_000

OnCategory = Callable[[Category, int], None]
# One page of a category: (category uid, 1-based page, page size) -> raw ``products`` object.
FetchPage = Callable[[str, int, int], dict[str, Any]]

SORT_BY_PRICE = "price"
SORT_BY_PROTEIN = "protein"
SORT_BY_PROTEIN_PER_EURO = "protein-per-euro"
# Price units whose price per unit counts as a price per kg: a litre counts as
# a kilogram, as 1 ml counts as 1 g in the nutrition parser.
PER_KG_UNITS = ("KG", "LT")


class CatalogueIncompleteError(EasyCoopError):
    """A category returned fewer products than it declared, or an empty page before its last one."""


class CatalogueNotSyncedError(RuntimeError):
    """The local catalogue has never been fully synced, so there are no products to refresh."""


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

    def get_category_prices(self, category_uid: str, page: int, page_size: int) -> dict[str, Any]:
        """One page of a category's prices and promo dates; see ``EasyCoopClient.get_category_prices``.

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


@dataclass(frozen=True)
class PriceSyncReport:
    """Outcome of a price-only sync.

    ``updated`` counts the stored products whose prices were rewritten.
    ``not_listed`` counts stored products the shop no longer lists in the
    in-scope categories: their prices are left as they were. ``not_stored``
    counts products the shop lists that the local copy lacks: they arrive with
    the next full sync.
    """

    updated: int
    not_listed: int
    not_stored: int
    synced_at: datetime


@dataclass(frozen=True)
class SearchQuery:
    """What ``CatalogueService.search`` looks for; every filter left empty keeps all products.

    ``minimums`` and ``maximums`` map a per-100 g column of ``NUTRITION_FIELDS``
    (e.g. ``protein_g``) to an inclusive bound.
    """

    text: str | None = None
    category: Category | None = None
    ingredient: str | None = None  # a phrase of the ingredient list, case ignored
    manufacturer: str | None = None  # part of the manufacturer's name, case ignored
    minimums: Mapping[str, float] = field(default_factory=dict)
    maximums: Mapping[str, float] = field(default_factory=dict)
    sort: str = SORT_BY_PRICE
    include_out_of_stock: bool = False

    def __post_init__(self) -> None:
        """
        @throws ValueError: On a sort key outside ``SORT_KEYS`` or a bound on an unknown nutrient.
        """
        if self.sort not in _SORT_KEYS:
            raise ValueError(f"unknown sort {self.sort!r}, expected one of {', '.join(SORT_KEYS)}")
        for nutrient in (*self.minimums, *self.maximums):
            if nutrient not in NUTRITION_FIELDS:
                raise ValueError(f"unknown nutrient {nutrient!r}, expected one of {', '.join(NUTRITION_FIELDS)}")


@dataclass(frozen=True)
class SearchRow:
    """One product found by a search, flattened for a table or JSON.

    ``brand`` is the manufacturer, followed by the product line in brackets when
    the shop gives one (``Coop (FIOR FIORE)``): Coop's own products differ only by line.
    ``price`` and ``price_per_unit`` are the regular (full) price; ``unit`` says
    whether the latter is per kg, litre or piece. The promo fields are set only
    while the promo runs: its last day is today or later, and its first day (when
    known) today or earlier. ``protein_per_euro``
    is grams of protein bought with one euro at the regular price, only for
    products priced per kg or litre.
    """

    sku: str
    name: str
    brand: str | None
    price: float | None
    price_per_unit: float | None
    unit: str | None
    promo_price: float | None
    promo_price_per_unit: float | None
    promo_to: date | None
    kcal: float | None
    protein_g: float | None
    carbs_g: float | None
    sugars_g: float | None
    fat_g: float | None
    saturated_fat_g: float | None
    fibre_g: float | None
    salt_g: float | None
    protein_per_euro: float | None
    stock_status: str


@dataclass(frozen=True)
class SearchResult:
    """Outcome of a search.

    ``excluded_without_nutrition`` counts the products that passed the text,
    category and stock filters but were dropped because a nutrient with a
    bound is unknown while none of the known ones broke its bound; ``None``
    when the query has no nutrient bound. ``synced_at`` is the last full sync,
    ``None`` if the catalogue was never synced. ``prices_synced_at`` dates the
    prices: the newer of the last full and the last price-only sync.
    """

    rows: list[SearchRow]
    excluded_without_nutrition: int | None
    synced_at: datetime | None
    prices_synced_at: datetime | None


class CatalogueService:
    """Downloads the in-scope categories page by page and swaps the local copy only when all of them are complete."""

    def __init__(
        self,
        client: CategoryProductsSource,
        repository: CatalogueRepository,
        page_size: int,
        prices_page_size: int,
        categories: Sequence[Category] = CATALOGUE_CATEGORIES,
        clock: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    ) -> None:
        """
        @param client: EasyCoop client (or a scripted stand-in).
        @param repository: Where the catalogue is stored.
        @param page_size: Products per request of the full sync, 1-500 (validated by the settings and the client).
        @param prices_page_size: Products per request of the price-only sync, 1-500.
        @param categories: Categories to crawl; defaults to the in-scope catalogue.
        @param clock: Returns the sync timestamp; injected so tests are deterministic.
        """
        self._client = client
        self._repository = repository
        self._page_size = page_size
        self._prices_page_size = prices_page_size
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
            items = self._crawl_category(category, self._client.get_category_products, self._page_size)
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

    def sync_prices(self, on_category: OnCategory | None = None) -> PriceSyncReport:
        """Refresh prices and promo dates of the stored products, without their attributes or nutrition.

        Every category goes through the same completeness check as the full
        sync, and the database is written only after all of them passed, in one
        transaction: a failure leaves every price as it was.

        @param on_category: Called after each complete category with its product count (progress output).
        @return: Counts and timestamp of the refresh.
        @throws CatalogueNotSyncedError: If no full sync ever ran; no request is made then.
        @throws CatalogueIncompleteError: If a category is incomplete (see ``_crawl_category``).
        @throws EasyCoopApiError: If the API answers with any error.
        @throws requests.RequestException: Network failure.
        @throws sqlite3.Error: If the database cannot be read or written.
        @throws KeyError: If a product in the response has no ``sku`` (malformed API data).
        """
        if self._repository.last_full_sync() is None:
            raise CatalogueNotSyncedError("The local catalogue is empty: run 'catalog sync' first.")
        stored = {product.sku: product for product in self._repository.list_products()}

        prices: dict[str, ProductPrices] = {}
        for category in self._categories:
            items = self._crawl_category(category, self._client.get_category_prices, self._prices_page_size)
            for item in items:
                prices.setdefault(str(item["sku"]), ProductPrices.from_api(item))
            if on_category is not None:
                on_category(category, len(items))

        updated = [stored[sku].with_prices(fresh) for sku, fresh in prices.items() if sku in stored]
        synced_at = self._clock()
        self._repository.update_prices(updated, synced_at)
        return PriceSyncReport(
            updated=len(updated),
            not_listed=len(stored.keys() - prices.keys()),
            not_stored=len(prices.keys() - stored.keys()),
            synced_at=synced_at,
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

    def search(self, query: SearchQuery) -> SearchResult:
        """Filter and sort the local catalogue; reads only the database.

        Sorting uses the regular price even when a promo is cheaper (decision
        D6 of the catalogue spec): a promo lasts days, the plan built on it
        longer. Products without the sort value (unknown price or protein, or a
        price per piece for the per-kg sorts) come last, then by sku.

        @param query: Filters and sort key.
        @return: The matching products and the context needed to read them.
        @throws sqlite3.Error: If the database cannot be read.
        """
        today = self._clock().date()
        candidates = self._repository.search_products(
            words=(query.text or "").split(),
            category_uid=None if query.category is None else query.category.uid,
            ingredient=query.ingredient,
            manufacturer=query.manufacturer,
            include_out_of_stock=query.include_out_of_stock,
        )
        has_bounds = bool(query.minimums or query.maximums)
        rows: list[SearchRow] = []
        without_nutrition = 0
        for product in candidates:
            verdict = _check_bounds(product.nutrition or NutritionFacts(), query)
            if verdict is None:
                without_nutrition += 1
            elif verdict:
                rows.append(_search_row(product, today))
        rows.sort(key=_SORT_KEYS[query.sort])
        synced_at, prices_synced_at = self.sync_times()
        return SearchResult(
            rows=rows,
            excluded_without_nutrition=without_nutrition if has_bounds else None,
            synced_at=synced_at,
            prices_synced_at=prices_synced_at,
        )

    def sync_times(self) -> tuple[datetime | None, datetime | None]:
        """When the local copy was last synced in full, and how old its prices are.

        @return: ``(synced_at, prices_synced_at)``: the last full sync, and the newer of the last full and
            the last price-only sync; both ``None`` if the catalogue was never synced.
        @throws sqlite3.Error: If the database cannot be read.
        """
        full_sync = self._repository.last_full_sync()
        prices_sync = self._repository.last_prices_sync()
        # A full sync downloads prices too, so the newer of the two dates them.
        return full_sync, max((d for d in (full_sync, prices_sync) if d is not None), default=None)

    def find_by_ean(self, ean: str) -> list[CatalogueProduct]:
        """Products of the local catalogue with this barcode; reads only the database.

        @param ean: Barcode, as printed on the package.
        @return: The products ordered by sku, out of stock included; empty when none has it.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._repository.find_by_ean(ean)

    def find_by_skus(self, skus: Iterable[str]) -> list[CatalogueProduct]:
        """Products of the local catalogue with these skus; reads only the database.

        @param skus: EasyCoop skus.
        @return: The stored ones ordered by sku, out of stock included; a sku not stored is left out.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._repository.find_by_skus(skus)

    def promo_running(self, product: CatalogueProduct) -> bool:
        """Whether the product's promo price applies today (see ``CatalogueProduct.promo_runs_on``).

        @param product: A product of the local catalogue.
        @return: True while its promo runs.
        """
        return product.promo_runs_on(self._clock().date())

    def _crawl_category(self, category: Category, fetch: FetchPage, page_size: int) -> list[dict[str, Any]]:
        """Read all pages of one category and check them against its declared ``total_count``.

        The check counts distinct skus, not rows: without a stable sort, pages
        can shift and return one product twice and another never, which a row
        count would not notice.

        @param category: The category to read.
        @param fetch: Client method returning one page (full products or prices only).
        @param page_size: Products per request.
        @return: The category's items, one per sku (first occurrence kept), so a
            product repeated across pages is not listed in the category twice.
        @throws CatalogueIncompleteError: On zero or over-cap totals, an empty page
            before the last expected one, or fewer distinct products than declared.
        """
        first = fetch(category.uid, 1, page_size)
        total = int(first.get("total_count") or 0)
        if total <= 0:
            raise CatalogueIncompleteError(f"{category.name}: the API declares no products (category moved or renamed?)")
        if total > API_RESULT_CAP:
            raise CatalogueIncompleteError(
                f"{category.name}: {total} products exceed the API cap of {API_RESULT_CAP} results per query"
            )

        expected_pages = math.ceil(total / page_size)
        items: list[dict[str, Any]] = []
        for page in range(1, expected_pages + 1):
            body = first if page == 1 else fetch(category.uid, page, page_size)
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


def _check_bounds(facts: NutritionFacts, query: SearchQuery) -> bool | None:
    """Whether the per-100 g values meet every bound of the query.

    @return: False if a known value breaks a bound, else None if a bounded value
        is unknown (the product cannot be judged), else True.
    """
    bounds = [(n, v, True) for n, v in query.minimums.items()] + [(n, v, False) for n, v in query.maximums.items()]
    unknown = False
    for nutrient, bound, is_minimum in bounds:
        value = getattr(facts, nutrient)
        if value is None:
            unknown = True
        elif (value < bound) if is_minimum else (value > bound):
            return False
    return None if unknown else True


def _search_row(product: CatalogueProduct, today: date) -> SearchRow:
    facts = product.nutrition or NutritionFacts()
    promo_running = product.promo_runs_on(today)
    return SearchRow(
        sku=product.sku,
        name=product.name,
        brand=_brand(product.manufacturer, product.brand_line),
        price=product.regular_price,
        price_per_unit=product.price_per_unit,
        unit=product.unit,
        promo_price=product.special_price if promo_running else None,
        promo_price_per_unit=product.special_price_per_unit if promo_running else None,
        promo_to=product.special_to if promo_running else None,
        kcal=facts.kcal,
        protein_g=facts.protein_g,
        carbs_g=facts.carbs_g,
        sugars_g=facts.sugars_g,
        fat_g=facts.fat_g,
        saturated_fat_g=facts.saturated_fat_g,
        fibre_g=facts.fibre_g,
        salt_g=facts.salt_g,
        protein_per_euro=_protein_per_euro(facts.protein_g, _price_per_kg(product.unit, product.price_per_unit)),
        stock_status=product.stock_status,
    )


def _brand(manufacturer: str | None, line: str | None) -> str | None:
    if manufacturer is None:
        return line
    if line is None or line.casefold() == manufacturer.casefold():
        return manufacturer
    return f"{manufacturer} ({line})"


def _price_per_kg(unit: str | None, price_per_unit: float | None) -> float | None:
    return price_per_unit if unit in PER_KG_UNITS else None


def _protein_per_euro(protein_g: float | None, price_per_kg: float | None) -> float | None:
    """Grams of protein per euro: protein per kg (10 x per 100 g) over the price of a kg."""
    if protein_g is None or not price_per_kg:
        return None
    return round(protein_g * 10 / price_per_kg, 1)


def _last_when_missing(value: float | None, sku: str) -> tuple[bool, float, str]:
    """Sort key putting unknown values after known ones, ascending, then by sku."""
    return (value is None, 0.0 if value is None else value, sku)


_SORT_KEYS: dict[str, Callable[[SearchRow], tuple[bool, float, str]]] = {
    SORT_BY_PRICE: lambda r: _last_when_missing(_price_per_kg(r.unit, r.price_per_unit), r.sku),
    SORT_BY_PROTEIN: lambda r: _last_when_missing(None if r.protein_g is None else -r.protein_g, r.sku),
    SORT_BY_PROTEIN_PER_EURO: lambda r: _last_when_missing(
        None if r.protein_per_euro is None else -r.protein_per_euro, r.sku
    ),
}
SORT_KEYS: tuple[str, ...] = tuple(_SORT_KEYS)
