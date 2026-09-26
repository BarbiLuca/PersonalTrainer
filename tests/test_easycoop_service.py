from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.client import EasyCoopApiError, EasyCoopClient
from personal_trainer.easycoop.models import Category, CatalogueProduct
from personal_trainer.easycoop.nutrition import NutritionFacts
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.service import CatalogueIncompleteError, CatalogueService, NutritionCoverage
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
    """Answers ``get_category_products`` from a ``(uid, page) -> products | exception`` script."""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def get_category_products(self, category_uid, page, page_size):
        self.calls.append((category_uid, page, page_size))
        answer = self.script[(category_uid, page)]
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_service(tmp_path: Path, script, categories=(DAIRY, SPORT), page_size=2):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    client = FakeClient(script)
    service = CatalogueService(client, repo, page_size=page_size, categories=categories, clock=lambda: NOW)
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
    service = CatalogueService(offline, repo, page_size=2, categories=(DAIRY,), clock=lambda: NOW)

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
    service = CatalogueService(client, repo, page_size=3, categories=(DAIRY,), clock=lambda: NOW)

    report = service.sync()

    assert (report.products, report.attributes_missing) == (3, 2)
    assert {p.sku: p.attributes_missing for p in repo.list_products()} == {"A": False, "B": True, "C": True}
