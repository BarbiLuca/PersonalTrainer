from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.client import EasyCoopApiError, EasyCoopClient
from personal_trainer.easycoop.models import Category, CatalogueProduct
from personal_trainer.easycoop.nutrition import NutritionFacts
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.service import (
    CatalogueIncompleteError,
    CatalogueNotSyncedError,
    CatalogueService,
    NutritionCoverage,
    PriceSyncReport,
    SearchQuery,
)
from tests.test_easycoop_client import SETTINGS, FakeHttp, FakeResponse

DAIRY = Category("MTkyMDI=", "Latte, Latticini, Uova")
SPORT = Category("MjgyMTY=", "Sport & Proteico")
NOW = datetime(2026, 9, 26, 10, 30, tzinfo=timezone(timedelta(hours=2)))


SALAME_LABEL = '{"Per 100 g":[{"Energia":"1461 kJ / 352 kcal"},{"Grassi":"28 g"},{"Proteine":"25 g"}]}'
WATER_LABEL = '{"Valore":[{"Residuo fisso a 180°C:":"729 mg/L"},{"Calcio":"171"}]}'


def item(sku, name=None, stock="IN_STOCK", nutrition=None):
    attributes = [] if nutrition is None else [{"code": "valori_nutrizionali", "value": nutrition}]
    return {
        "sku": sku,
        "name": name or f"Product {sku}",
        "stock_status": stock,
        "special_price": None,
        "special_to_date": None,
        "price_range": {"minimum_price": {"regular_price": {"value": 1.5}, "final_price": {"value": 1.5}}},
        "custom_attributesV2": {"items": attributes},
    }


def replace_attributes(raw, attributes):
    return {**raw, "custom_attributesV2": attributes}


def page(total, *skus):
    return {"total_count": total, "items": [item(s) for s in skus]}


class FakeClient:
    """Answers both page queries from ``(uid, page) -> products | exception`` scripts.

    ``calls`` records ``(uid, page, page_size)`` for product pages and
    ``("prices", uid, page, page_size)`` for price pages.
    """

    def __init__(self, script, prices=None):
        self.script = script
        self.prices = prices or {}
        self.calls = []

    def get_category_products(self, category_uid, page, page_size):
        self.calls.append((category_uid, page, page_size))
        return self._answer(self.script[(category_uid, page)])

    def get_category_prices(self, category_uid, page, page_size):
        self.calls.append(("prices", category_uid, page, page_size))
        return self._answer(self.prices[(category_uid, page)])

    @staticmethod
    def _answer(answer):
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_service(tmp_path: Path, script, categories=(DAIRY, SPORT), page_size=2, prices=None):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    client = FakeClient(script, prices)
    service = CatalogueService(
        client, repo, page_size=page_size, prices_page_size=3, categories=categories, clock=lambda: NOW
    )
    return service, client, repo


def seed_previous_copy(repo):
    from personal_trainer.easycoop.models import CatalogueProduct

    old = CatalogueProduct.from_api(item("OLD"))
    repo.replace_all([old], NOW - timedelta(days=30))
    return old


def test_sync_stores_each_product_once_with_every_category_it_is_listed_in(tmp_path):
    script = {
        (DAIRY.uid, 1): page(3, "A", "B"),
        (DAIRY.uid, 2): page(3, "C"),
        (SPORT.uid, 1): page(2, "B", "D"),
    }
    service, client, repo = make_service(tmp_path, script)

    report = service.sync()

    stored = {p.sku: p.categories for p in repo.list_products()}
    assert stored == {"A": (DAIRY,), "B": (DAIRY, SPORT), "C": (DAIRY,), "D": (SPORT,)}
    assert (report.products, report.listings, report.synced_at) == (4, 5, NOW)
    assert repo.last_full_sync() == NOW
    assert client.calls == [(DAIRY.uid, 1, 2), (DAIRY.uid, 2, 2), (SPORT.uid, 1, 2)]


def test_sync_keeps_out_of_stock_products_and_products_without_nutrition(tmp_path):
    script = {(DAIRY.uid, 1): {"total_count": 1, "items": [item("A", stock="OUT_OF_STOCK")]}}
    service, _, repo = make_service(tmp_path, script, categories=(DAIRY,))

    service.sync()

    [stored] = repo.list_products()
    assert (stored.stock_status, stored.nutrition_raw) == ("OUT_OF_STOCK", None)


def test_sync_reports_progress_per_category(tmp_path):
    script = {(DAIRY.uid, 1): page(1, "A"), (SPORT.uid, 1): page(2, "B", "C")}
    service, _, _ = make_service(tmp_path, script)
    seen = []

    service.sync(on_category=lambda category, count: seen.append((category.name, count)))

    assert seen == [(DAIRY.name, 1), (SPORT.name, 2)]


def test_sync_fails_when_a_category_returns_fewer_products_than_its_total_count(tmp_path):
    script = {(DAIRY.uid, 1): page(4, "A", "B"), (DAIRY.uid, 2): page(4, "C")}
    service, _, repo = make_service(tmp_path, script, categories=(DAIRY,))
    old = seed_previous_copy(repo)

    with pytest.raises(CatalogueIncompleteError, match=r"Latte, Latticini, Uova: read 3 of 4 products"):
        service.sync()

    assert repo.list_products() == [old]
    assert repo.last_full_sync() == NOW - timedelta(days=30)


def test_sync_fails_on_an_empty_page_before_the_expected_last_one(tmp_path):
    script = {(DAIRY.uid, 1): page(5, "A", "B"), (DAIRY.uid, 2): page(5), (DAIRY.uid, 3): page(5, "E")}
    service, client, repo = make_service(tmp_path, script, categories=(DAIRY,))
    old = seed_previous_copy(repo)

    with pytest.raises(CatalogueIncompleteError, match=r"Latte, Latticini, Uova: page 2 of 3 is empty"):
        service.sync()

    assert repo.list_products() == [old]
    assert len(client.calls) == 2


def test_sync_fails_when_pages_repeat_a_product_instead_of_listing_all_of_them(tmp_path):
    # Unstable pagination: the listing count matches total_count, but one product came twice and one never.
    script = {(DAIRY.uid, 1): page(4, "A", "B"), (DAIRY.uid, 2): page(4, "B", "C")}
    service, _, _ = make_service(tmp_path, script, categories=(DAIRY,))

    with pytest.raises(CatalogueIncompleteError, match="read 3 of 4 products"):
        service.sync()


def test_sync_fails_when_a_category_declares_no_products(tmp_path):
    service, _, _ = make_service(tmp_path, {(DAIRY.uid, 1): page(0)}, categories=(DAIRY,))

    with pytest.raises(CatalogueIncompleteError, match="declares no products"):
        service.sync()


def test_sync_fails_when_a_category_exceeds_the_api_result_cap(tmp_path):
    service, _, _ = make_service(tmp_path, {(DAIRY.uid, 1): page(10_001, "A", "B")}, categories=(DAIRY,))

    with pytest.raises(CatalogueIncompleteError, match="10000"):
        service.sync()


def test_sync_leaves_the_previous_copy_untouched_when_the_api_fails(tmp_path):
    script = {
        (DAIRY.uid, 1): page(1, "A"),
        (SPORT.uid, 1): EasyCoopApiError("EasyCoop GraphQL error: Internal server error at products.items.3"),
    }
    service, _, repo = make_service(tmp_path, script)
    old = seed_previous_copy(repo)

    with pytest.raises(EasyCoopApiError):
        service.sync()

    assert repo.list_products() == [old]


def test_sync_adds_a_category_once_when_its_pages_repeat_a_product(tmp_path):
    # total_count changed during the crawl: a sku repeats on the next page, yet the distinct count still matches.
    script = {(DAIRY.uid, 1): page(3, "A", "B"), (DAIRY.uid, 2): page(3, "B", "C")}
    service, _, repo = make_service(tmp_path, script, categories=(DAIRY,))

    service.sync()

    assert {p.sku: p.categories for p in repo.list_products()} == {"A": (DAIRY,), "B": (DAIRY,), "C": (DAIRY,)}


def test_sync_parses_nutrition_and_reports_labels_and_parse_failures(tmp_path):
    items = [item("A", nutrition=SALAME_LABEL), item("B", nutrition=WATER_LABEL), item("C")]
    service, _, repo = make_service(tmp_path, {(DAIRY.uid, 1): {"total_count": 3, "items": items}}, categories=(DAIRY,), page_size=3)

    report = service.sync()

    assert report.nutrition == NutritionCoverage(with_label=2, parse_failures=1)
    stored = {p.sku: p.nutrition for p in repo.list_products()}
    assert stored["A"] == NutritionFacts(kcal=352, protein_g=25, fat_g=28)
    assert stored["B"] == NutritionFacts()
    assert stored["C"] is None


def test_reparse_nutrition_rewrites_the_columns_from_the_stored_json_without_the_network(tmp_path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    stale = replace(CatalogueProduct.from_api(item("A", nutrition=SALAME_LABEL)), nutrition=NutritionFacts())
    water = CatalogueProduct.from_api(item("B", nutrition=WATER_LABEL))
    repo.replace_all([stale, water, CatalogueProduct.from_api(item("C"))], NOW)
    offline = FakeClient({})  # any request raises KeyError
    service = CatalogueService(offline, repo, page_size=2, prices_page_size=3, categories=(DAIRY,), clock=lambda: NOW)

    coverage = service.reparse_nutrition()

    assert coverage == NutritionCoverage(with_label=2, parse_failures=1)
    assert offline.calls == []
    assert {p.sku: p.nutrition for p in repo.list_products()}["A"] == NutritionFacts(kcal=352, protein_g=25, fat_g=28)


def test_sync_stores_a_product_whose_attributes_failed_without_them_and_passes_the_completeness_check(tmp_path):
    broken = replace_attributes(item("B", name="Mandorle Sgusciate 250 G"), None)
    items = [item("A", nutrition=SALAME_LABEL), broken, item("C", nutrition=SALAME_LABEL)]
    service, client, repo = make_service(tmp_path, {(DAIRY.uid, 1): {"total_count": 3, "items": items}}, categories=(DAIRY,), page_size=3)

    report = service.sync()

    stored = {p.sku: p for p in repo.list_products()}
    assert [sku for sku, p in stored.items() if p.nutrition is not None] == ["A", "C"]
    assert (stored["B"].name, stored["B"].regular_price, stored["B"].categories) == ("Mandorle Sgusciate 250 G", 1.5, (DAIRY,))
    assert (stored["B"].attributes_missing, stored["B"].nutrition_raw) == (True, None)
    assert (report.products, report.attributes_missing) == (3, 1)
    assert len(client.calls) == 1


def test_sync_does_not_count_products_without_a_label_as_missing_attributes(tmp_path):
    service, _, _ = make_service(tmp_path, {(DAIRY.uid, 1): page(1, "A")}, categories=(DAIRY,))

    assert service.sync().attributes_missing == 0



def test_sync_through_the_real_client_keeps_a_page_whose_error_names_one_failing_product(tmp_path):
    # The live API shape: `errors` names only the first failing product (index 1), the second (index 2) is null too.
    items = [item("A", nutrition=SALAME_LABEL), replace_attributes(item("B"), None), replace_attributes(item("C"), None)]
    body = {
        "errors": [{"message": "Internal server error", "path": ["products", "items", 1, "custom_attributesV2"]}],
        "data": {"products": {"total_count": 3, "items": items}},
    }
    client = EasyCoopClient(SETTINGS, http_factory=lambda: FakeHttp(FakeResponse(body)), sleep=lambda s: None)
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    service = CatalogueService(client, repo, page_size=3, prices_page_size=3, categories=(DAIRY,), clock=lambda: NOW)

    report = service.sync()

    assert (report.products, report.attributes_missing) == (3, 2)
    assert {p.sku: p.attributes_missing for p in repo.list_products()} == {"A": False, "B": True, "C": True}


FULL_SYNCED_AT = NOW - timedelta(days=13)


def stored_product(sku, **overrides):
    """A product as the last full sync stored it: 2.00 EUR for 0.2 kg, promo 1.60 until 2026-10-07, with a label."""
    base = replace(
        CatalogueProduct.from_api(item(sku, nutrition=SALAME_LABEL)),
        regular_price=2.0, final_price=1.6, special_price=1.6,
        special_from=date(2026, 9, 24), special_to=date(2026, 10, 7),
        unit="KG", unit_size=0.2, price_per_unit=10.0, special_price_per_unit=8.0, categories=(DAIRY,),
    )
    return replace(base, **overrides)


def price_item(sku, regular, final, special=None, special_from=None, special_to=None):
    """One item of a price page, in the API's shapes: promo dates as local date-times."""
    return {
        "sku": sku,
        "special_price": special,
        "special_from_date": None if special_from is None else f"{special_from} 00:00:00",
        "special_to_date": None if special_to is None else f"{special_to} 23:59:59",
        "price_range": {"minimum_price": {"regular_price": {"value": regular}, "final_price": {"value": final}}},
    }


def price_page(total, *items):
    return {"total_count": total, "items": list(items)}


def prices_service(tmp_path: Path, prices, stored, categories=(DAIRY,)):
    service, client, repo = make_service(tmp_path, {}, categories=categories, prices=prices)
    repo.replace_all(stored, FULL_SYNCED_AT)
    return service, client, repo


def test_sync_prices_moving_a_promo_end_into_the_past_hides_the_promo_from_search(tmp_path):
    # NOW is 2026-09-26: the stored promo runs until 2026-10-07, the shop now says it ended on 2026-09-25.
    prices = {(DAIRY.uid, 1): price_page(1, price_item("A", 2.0, 2.0, special=1.6, special_from="2026-09-10", special_to="2026-09-25"))}
    service, _, _ = prices_service(tmp_path, prices, [stored_product("A")])
    assert service.search(SearchQuery()).rows[0].promo_price == 1.6

    service.sync_prices()

    [row] = service.search(SearchQuery()).rows
    assert (row.price, row.promo_price, row.promo_to) == (2.0, None, None)


def test_sync_prices_refreshes_prices_and_promo_dates_and_keeps_everything_else(tmp_path):
    prices = {(DAIRY.uid, 1): price_page(1, price_item("A", 2.5, 1.5, special=1.5, special_from="2026-09-26", special_to="2026-10-09"))}
    service, _, repo = prices_service(tmp_path, prices, [stored_product("A")])

    report = service.sync_prices()

    [stored] = repo.list_products()
    assert stored == stored_product(
        "A", regular_price=2.5, final_price=1.5, special_price=1.5,
        special_from=date(2026, 9, 26), special_to=date(2026, 10, 9),
        # Per kg from the stored package size (0.2 kg), which the price-only sync does not download.
        price_per_unit=12.5, special_price_per_unit=7.5,
    )
    assert stored.nutrition == NutritionFacts(kcal=352, protein_g=25, fat_g=28)
    assert (repo.last_full_sync(), repo.last_prices_sync()) == (FULL_SYNCED_AT, NOW)
    assert report == PriceSyncReport(updated=1, not_listed=0, not_stored=0, synced_at=NOW)


def test_sync_prices_clears_a_promo_the_shop_no_longer_lists(tmp_path):
    prices = {(DAIRY.uid, 1): price_page(1, price_item("A", 2.0, 2.0))}
    service, _, repo = prices_service(tmp_path, prices, [stored_product("A")])

    service.sync_prices()

    [stored] = repo.list_products()
    assert (stored.special_price, stored.special_from, stored.special_to, stored.special_price_per_unit) == (None, None, None, None)
    assert (stored.final_price, stored.price_per_unit) == (2.0, 10.0)


def test_sync_prices_keeps_per_unit_prices_unknown_without_a_stored_package_size(tmp_path):
    prices = {(DAIRY.uid, 1): price_page(1, price_item("A", 3.0, 2.0, special=2.0, special_to="2026-10-01"))}
    stored = stored_product("A", unit=None, unit_size=None, price_per_unit=None, special_price_per_unit=None)
    service, _, repo = prices_service(tmp_path, prices, [stored])

    service.sync_prices()

    [after] = repo.list_products()
    assert (after.regular_price, after.price_per_unit, after.special_price_per_unit) == (3.0, None, None)


def test_sync_prices_skips_new_shop_products_and_leaves_unlisted_ones_unchanged(tmp_path):
    # "NEW" is not in the local copy (it arrives with the next full sync); "GONE" is no longer listed.
    prices = {
        (DAIRY.uid, 1): price_page(3, price_item("A", 2.2, 2.2), price_item("NEW", 5.0, 5.0), price_item("B", 2.4, 2.4)),
        (SPORT.uid, 1): price_page(1, price_item("B", 2.4, 2.4)),
    }
    service, client, repo = prices_service(
        tmp_path, prices, [stored_product("A"), stored_product("B"), stored_product("GONE")], categories=(DAIRY, SPORT)
    )

    report = service.sync_prices()

    stored = {p.sku: p for p in repo.list_products()}
    assert set(stored) == {"A", "B", "GONE"}
    assert (stored["A"].regular_price, stored["B"].regular_price) == (2.2, 2.4)
    assert stored["GONE"] == stored_product("GONE")
    assert (report.updated, report.not_listed, report.not_stored) == (2, 1, 1)
    assert client.calls == [("prices", DAIRY.uid, 1, 3), ("prices", SPORT.uid, 1, 3)]


def test_sync_prices_changes_nothing_when_a_category_comes_back_incomplete(tmp_path):
    prices = {
        (DAIRY.uid, 1): price_page(1, price_item("A", 9.9, 9.9)),
        (SPORT.uid, 1): price_page(2, price_item("B", 9.9, 9.9)),
    }
    before = [stored_product("A"), stored_product("B")]
    service, _, repo = prices_service(tmp_path, prices, before, categories=(DAIRY, SPORT))

    with pytest.raises(CatalogueIncompleteError, match="Sport & Proteico: read 1 of 2 products"):
        service.sync_prices()

    assert repo.list_products() == before
    assert repo.last_prices_sync() is None


def test_sync_prices_refuses_a_catalogue_never_synced_without_calling_the_shop(tmp_path):
    service, client, _ = make_service(tmp_path, {}, categories=(DAIRY,), prices={})

    with pytest.raises(CatalogueNotSyncedError, match="catalog sync"):
        service.sync_prices()

    assert client.calls == []


def test_sync_prices_reports_progress_per_category(tmp_path):
    prices = {(DAIRY.uid, 1): price_page(1, price_item("A", 2.0, 2.0)), (SPORT.uid, 1): price_page(1, price_item("B", 2.0, 2.0))}
    service, _, _ = prices_service(tmp_path, prices, [stored_product("A")], categories=(DAIRY, SPORT))
    seen = []

    service.sync_prices(on_category=lambda category, count: seen.append((category.name, count)))

    assert seen == [(DAIRY.name, 1), (SPORT.name, 1)]


def test_find_by_ean_returns_every_product_with_that_ean_by_sku_out_of_stock_included(tmp_path):
    # In the real catalogue of 2026-10-18 one EAN can sit on two or three skus.
    service, client, repo = make_service(tmp_path, {})
    chickpeas = replace(stored_product("3149172"), name="Ceci 100% Italiani 500 G", ean="8001120722416")
    twin = replace(stored_product("1000001"), name="Ceci Bio 500 G", ean="8001120722416", stock_status="OUT_OF_STOCK")
    repo.replace_all([chickpeas, twin, replace(stored_product("2000002"), ean="8000000000001")], NOW)

    assert [p.sku for p in service.find_by_ean("8001120722416")] == ["1000001", "3149172"]
    assert service.find_by_ean("8009999999999") == []
    assert client.calls == []
