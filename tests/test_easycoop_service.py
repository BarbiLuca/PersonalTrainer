from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.client import EasyCoopApiError
from personal_trainer.easycoop.models import Category
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.service import CatalogueIncompleteError, CatalogueService

DAIRY = Category("MTkyMDI=", "Latte, Latticini, Uova")
SPORT = Category("MjgyMTY=", "Sport & Proteico")
NOW = datetime(2026, 9, 26, 10, 30, tzinfo=timezone(timedelta(hours=2)))


def item(sku, name=None, stock="IN_STOCK"):
    return {
        "sku": sku,
        "name": name or f"Product {sku}",
        "stock_status": stock,
        "special_price": None,
        "special_to_date": None,
        "price_range": {"minimum_price": {"regular_price": {"value": 1.5}, "final_price": {"value": 1.5}}},
        "custom_attributesV2": {"items": []},
    }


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
