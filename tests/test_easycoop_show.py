from datetime import date

from tests.test_easycoop_search import ZYMIL, food, make_service


def test_find_by_skus_returns_the_stored_products_by_sku_out_of_stock_included(tmp_path):
    sold_out = food("1000051", "Yogurt Greco Proteico", stock_status="OUT_OF_STOCK")
    service, offline = make_service(tmp_path, [ZYMIL, sold_out, food("1000052", "Skyr")])

    found = service.find_by_skus(["7207113", "1000051", "9999999"])

    assert [p.sku for p in found] == ["1000051", "7207113"]
    assert found[1] == ZYMIL
    assert offline.calls == []


def test_promo_running_only_between_its_first_and_last_day(tmp_path):
    def promo(start, end):
        return food("1000053", "Promo", special_price=1.5, special_from=start, special_to=end)

    service, _ = make_service(tmp_path, [])  # the clock says 2026-09-26

    assert service.promo_running(promo(date(2026, 9, 20), date(2026, 9, 26))) is True
    assert service.promo_running(promo(None, date(2026, 10, 7))) is True
    assert service.promo_running(promo(date(2026, 9, 20), date(2026, 9, 25))) is False  # ended yesterday
    assert service.promo_running(promo(date(2026, 9, 27), date(2026, 10, 7))) is False  # starts tomorrow
    assert service.promo_running(promo(date(2026, 9, 20), None)) is False  # no end date
    assert service.promo_running(food("1000054", "No promo", special_to=date(2026, 10, 7))) is False


def test_sync_times_give_the_full_sync_and_the_newer_date_of_the_prices(tmp_path):
    from datetime import timedelta

    from personal_trainer.easycoop.repository import CatalogueRepository
    from tests.test_easycoop_search import SYNCED_AT

    service, _ = make_service(tmp_path, [ZYMIL])
    CatalogueRepository(tmp_path / "personal_trainer.db").update_prices([ZYMIL], SYNCED_AT + timedelta(hours=10))

    assert service.sync_times() == (SYNCED_AT, SYNCED_AT + timedelta(hours=10))


def test_sync_times_of_a_catalogue_never_synced_are_empty(tmp_path):
    service, _ = make_service(tmp_path, [], synced=False)

    assert service.sync_times() == (None, None)
