import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.models import Category, CatalogueProduct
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
        categories=(DAIRY, SPORT),
    )
    return replace(base, **overrides)


def test_replace_all_then_list_roundtrips_products_with_all_their_categories(tmp_path: Path):
    repo = CatalogueRepository(tmp_path / "db" / "personal_trainer.db")
    stored = [product(), product(sku="3061837", special_price=None, special_from=None, special_to=None, categories=(DAIRY,))]

    repo.replace_all(stored, SYNCED_AT)

    assert repo.list_products() == sorted(stored, key=lambda p: p.sku)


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
