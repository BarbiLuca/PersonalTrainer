import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.models import Category, CatalogueProduct
from personal_trainer.easycoop.nutrition import NutritionFacts
from personal_trainer.easycoop.repository import CatalogueRepository

DAIRY = Category("MTkyMDI=", "Latte, Latticini, Uova")
SPORT = Category("MjgyMTY=", "Sport & Proteico")
SYNCED_AT = datetime(2026, 9, 26, 10, 30, tzinfo=timezone(timedelta(hours=2)))


def product(sku="7207113", **overrides):
    base = CatalogueProduct(
        sku=sku,
        name="Zymil Yogurt Alla Greca Zero Grassi 150 G",
        stock_status="IN_STOCK",
        regular_price=1.29,
        final_price=0.99,
        special_price=0.99,
        special_from=date(2026, 9, 24),
        special_to=date(2026, 10, 7),
        unit="KG",
        unit_size=0.15,
        price_per_unit=8.6,
        special_price_per_unit=6.6,
        variable_weight=False,
        ean="8000000000001",
        manufacturer="Parmalat",
        brand_line="ZYMIL",
        ingredients="Latte scremato",
        allergens=None,
        organic=False,
        vegan=None,
        gluten_free=True,
        nutrition_raw='{"per 100 g":[{"Proteine":"10 g"}]}',
        nutrition=NutritionFacts(kcal=None, protein_g=10.0),
        categories=(DAIRY, SPORT),
    )
    return replace(base, **overrides)


def test_replace_all_then_list_roundtrips_products_with_all_their_categories(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "db" / "personal_trainer.db")
    stored = [product(), product(sku="3061837", special_price=None, special_from=None, special_to=None, categories=(DAIRY,))]

    repo.replace_all(stored, SYNCED_AT)

    assert repo.list_products() == sorted(stored, key=lambda p: p.sku)


def test_list_returns_no_nutrition_for_a_product_without_a_label(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product(nutrition_raw=None, nutrition=None)], SYNCED_AT)

    [stored] = repo.list_products()
    assert (stored.nutrition_raw, stored.nutrition) == (None, None)


def test_nutrition_columns_are_queryable_per_100_g(tmp_path: Path):
    path = tmp_path / "personal_trainer.db"
    facts = NutritionFacts(kcal=57, protein_g=10, carbs_g=4, sugars_g=4, fat_g=0, saturated_fat_g=0, fibre_g=0, salt_g=0.1)
    CatalogueRepository(path).replace_all([product(nutrition=facts)], SYNCED_AT)

    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT kcal, protein_g, carbs_g, sugars_g, fat_g, saturated_fat_g, fibre_g, salt_g FROM catalogue_products"
        ).fetchone()
    assert row == (57, 10, 4, 4, 0, 0, 0, 0.1)


def test_update_nutrition_rewrites_only_the_parsed_columns(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product(), product(sku="3061837", nutrition_raw=None, nutrition=None)], SYNCED_AT)
    assert repo.nutrition_labels() == [("7207113", '{"per 100 g":[{"Proteine":"10 g"}]}')]

    repo.update_nutrition({"7207113": NutritionFacts(kcal=57, protein_g=10)})

    stored = {p.sku: p for p in repo.list_products()}
    assert stored["7207113"] == product(nutrition=NutritionFacts(kcal=57, protein_g=10))
    assert stored["3061837"].nutrition is None
    assert repo.last_full_sync() == SYNCED_AT


def test_replace_all_drops_products_missing_from_the_new_sync(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product(), product(sku="3061837")], SYNCED_AT)

    repo.replace_all([product(sku="3061837", categories=(DAIRY,))], SYNCED_AT + timedelta(days=30))

    assert [(p.sku, p.categories) for p in repo.list_products()] == [("3061837", (DAIRY,))]


def test_replace_all_records_the_full_sync_time(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    assert repo.last_full_sync() is None

    repo.replace_all([product()], SYNCED_AT)

    assert repo.last_full_sync() == SYNCED_AT


def test_replace_all_keeps_the_previous_copy_when_writing_fails_midway(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product()], SYNCED_AT)

    # A value SQLite cannot bind makes the insert fail after the old rows were deleted.
    broken = product(sku="3061837", name=object())
    with pytest.raises(sqlite3.Error):
        repo.replace_all([product(sku="1111111"), broken], SYNCED_AT + timedelta(days=30))

    assert [p.sku for p in repo.list_products()] == ["7207113"]
    assert repo.last_full_sync() == SYNCED_AT


def test_repository_shares_the_database_file_with_measurements(tmp_path: Path):
    from personal_trainer.measurements.models import Measurement
    from personal_trainer.measurements.repository import MeasurementRepository

    path = tmp_path / "personal_trainer.db"
    MeasurementRepository(path).save([Measurement(date(2026, 9, 21), "waist", 90)])

    CatalogueRepository(path).replace_all([product()], SYNCED_AT)

    assert len(MeasurementRepository(path).list()) == 1


def test_replace_all_roundtrips_the_attributes_missing_flag(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    failed = product(sku="4430218", attributes_missing=True, nutrition_raw=None, nutrition=None, ean=None)

    repo.replace_all([failed, product()], SYNCED_AT)

    assert {p.sku: p.attributes_missing for p in repo.list_products()} == {"4430218": True, "7207113": False}
    with sqlite3.connect(tmp_path / "personal_trainer.db") as conn:
        assert conn.execute("SELECT sku FROM catalogue_products WHERE attributes_missing = 1").fetchall() == [("4430218",)]


PRICES_SYNCED_AT = SYNCED_AT + timedelta(days=13)
NEW_PRICES = dict(
    regular_price=1.39, final_price=1.39, special_price=None, special_from=None, special_to=None,
    price_per_unit=9.27, special_price_per_unit=None,
)


def test_update_prices_rewrites_only_the_price_columns_and_records_the_prices_sync_time(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product(), product(sku="3061837")], SYNCED_AT)
    assert repo.last_prices_sync() is None

    # Every other field differs too, to show the update ignores them.
    changed = product(name="Renamed", ingredients=None, nutrition_raw=None, nutrition=None, categories=(), **NEW_PRICES)
    repo.update_prices([changed], PRICES_SYNCED_AT)

    stored = {p.sku: p for p in repo.list_products()}
    assert stored["7207113"] == product(**NEW_PRICES)
    assert stored["3061837"] == product(sku="3061837")
    assert (repo.last_full_sync(), repo.last_prices_sync()) == (SYNCED_AT, PRICES_SYNCED_AT)


def test_update_prices_ignores_skus_that_are_not_stored(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product()], SYNCED_AT)

    repo.update_prices([product(sku="9999999", **NEW_PRICES)], PRICES_SYNCED_AT)

    assert repo.list_products() == [product()]


def test_update_prices_changes_nothing_when_writing_fails_midway(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    repo.replace_all([product(), product(sku="3061837")], SYNCED_AT)

    # A value SQLite cannot bind makes the second update fail after the first one ran.
    with pytest.raises(sqlite3.Error):
        repo.update_prices([product(**NEW_PRICES), product(sku="3061837", regular_price=object())], PRICES_SYNCED_AT)

    assert repo.list_products() == [product(sku="3061837"), product()]
    assert repo.last_prices_sync() is None
