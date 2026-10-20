from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from personal_trainer.easycoop.models import Category
from personal_trainer.easycoop.nutrition import NutritionFacts
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.service import CatalogueService, SearchQuery
from tests.test_easycoop_repository import DAIRY, SPORT, product
from tests.test_easycoop_service import FakeClient

SYNCED_AT = datetime(2026, 9, 25, 21, 0, tzinfo=timezone(timedelta(hours=2)))
NOW = datetime(2026, 9, 26, 10, 30, tzinfo=timezone(timedelta(hours=2)))
LABEL = '{"Per 100 g":[]}'  # the raw text is not read by search, only its presence


def food(sku, name, protein=None, fat=None, kcal=None, categories=(DAIRY,), **overrides):
    """A catalogue product with no promo, priced 2.00 EUR for 0.2 kg (10 EUR/kg), in stock."""
    fields = dict(
        name=name,
        regular_price=2.0,
        final_price=2.0,
        special_price=None,
        special_from=None,
        special_to=None,
        unit="KG",
        unit_size=0.2,
        price_per_unit=10.0,
        special_price_per_unit=None,
        nutrition_raw=LABEL,
        nutrition=NutritionFacts(kcal=kcal, protein_g=protein, fat_g=fat),
        categories=categories,
    )
    return product(sku=sku, **{**fields, **overrides})


# Real products of the acceptance criterion (catalogue spec, 2026-09-26).
ZYMIL = product(sku="7207113", nutrition=NutritionFacts(kcal=57, protein_g=10, fat_g=0), categories=(DAIRY,))
MEGVAL = food("7039583", "Megval Extra 2% Crema Di Yogurt Greco 150 G", protein=9.2, fat=2.0, kcal=74)


def make_service(tmp_path: Path, products, synced=True):
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    if synced:
        repo.replace_all(products, SYNCED_AT)
    offline = FakeClient({})  # any request raises KeyError
    return CatalogueService(offline, repo, page_size=2, prices_page_size=3, categories=(DAIRY,), clock=lambda: NOW), offline


def skus(result):
    return [row.sku for row in result.rows]


def test_search_by_category_and_nutrient_thresholds_includes_zymil_and_excludes_megval(tmp_path):
    whey = food("7777777", "Whey Protein Vaniglia 500 G", protein=80, fat=2, categories=(SPORT,))
    service, offline = make_service(tmp_path, [ZYMIL, MEGVAL, whey])

    result = service.search(SearchQuery(category=DAIRY, minimums={"protein_g": 10}, maximums={"fat_g": 3}))

    assert skus(result) == ["7207113"]
    assert offline.calls == []


def test_search_counts_products_excluded_for_missing_nutrition_values(tmp_path):
    loose = food("7560341", "Ricotta Fresca Sfusa", nutrition_raw=None, nutrition=None)
    no_fat_row = food("1000001", "Skyr Bianco 450 G", protein=11)
    low_protein_no_fat_row = food("1000002", "Latte Intero 1 L", protein=3.2)
    service, _ = make_service(tmp_path, [ZYMIL, MEGVAL, loose, no_fat_row, low_protein_no_fat_row])

    result = service.search(SearchQuery(category=DAIRY, minimums={"protein_g": 10}, maximums={"fat_g": 3}))

    # The skyr could match but its fat is unknown; the milk fails on protein whatever its fat.
    assert skus(result) == ["7207113"]
    assert result.excluded_without_nutrition == 2


def test_search_without_nutrient_filters_keeps_products_without_nutrition_and_counts_nothing(tmp_path):
    loose = food("7560341", "Petto Di Pollo 500 G Ca", nutrition_raw=None, nutrition=None)
    service, _ = make_service(tmp_path, [loose])

    result = service.search(SearchQuery(text="petto di pollo"))

    assert skus(result) == ["7560341"]
    assert result.excluded_without_nutrition is None


def test_search_matches_every_word_of_the_text_in_any_case_and_order(tmp_path):
    service, _ = make_service(tmp_path, [ZYMIL, MEGVAL])

    assert skus(service.search(SearchQuery(text="GRECA yogurt"))) == ["7207113"]
    assert skus(service.search(SearchQuery(text="greca megval"))) == []


def test_search_text_matches_percent_and_underscore_literally(tmp_path):
    service, _ = make_service(tmp_path, [MEGVAL, food("1000021", "Latte 2X Magro")])

    assert skus(service.search(SearchQuery(text="2%"))) == ["7039583"]
    assert skus(service.search(SearchQuery(text="2_"))) == []


def test_search_shows_every_nutrient_that_can_be_bounded(tmp_path):
    facts = NutritionFacts(kcal=57, protein_g=10, carbs_g=4, sugars_g=4, fat_g=0, saturated_fat_g=0.1, fibre_g=0.5, salt_g=0.12)
    service, _ = make_service(tmp_path, [food("1000022", "Label", nutrition=facts)])

    [row] = service.search(SearchQuery()).rows

    assert (row.kcal, row.protein_g, row.carbs_g, row.sugars_g, row.fat_g, row.saturated_fat_g, row.fibre_g, row.salt_g) == (
        57, 10, 4, 4, 0, 0.1, 0.5, 0.12
    )


def test_search_hides_out_of_stock_products_unless_asked(tmp_path):
    sold_out = food("1000003", "Yogurt Greco Proteico", protein=10, fat=0, stock_status="OUT_OF_STOCK")
    service, _ = make_service(tmp_path, [ZYMIL, sold_out])

    assert skus(service.search(SearchQuery())) == ["7207113"]
    shown = service.search(SearchQuery(include_out_of_stock=True))
    assert sorted(skus(shown)) == ["1000003", "7207113"]
    assert {row.sku: row.stock_status for row in shown.rows}["1000003"] == "OUT_OF_STOCK"


def test_search_shows_the_promo_price_only_until_its_end_date(tmp_path):
    def promo(sku, until):
        return food(sku, f"Promo {sku}", special_price=1.5, special_price_per_unit=7.5, special_to=until)

    service, _ = make_service(tmp_path, [
        promo("1000004", date(2026, 9, 25)),  # ended yesterday
        promo("1000005", date(2026, 9, 26)),  # ends today
        promo("1000006", date(2026, 10, 7)),
        promo("1000007", None),  # no end date: not provably running today
    ])

    rows = {row.sku: row for row in service.search(SearchQuery()).rows}

    assert {sku: row.promo_price for sku, row in rows.items()} == {
        "1000004": None, "1000005": 1.5, "1000006": 1.5, "1000007": None,
    }
    assert (rows["1000005"].promo_price_per_unit, rows["1000005"].promo_to) == (7.5, date(2026, 9, 26))
    assert (rows["1000004"].promo_price_per_unit, rows["1000004"].promo_to) == (None, None)


def test_search_hides_a_promo_that_has_not_started_yet(tmp_path):
    def promo(sku, start):
        return food(sku, f"Promo {sku}", special_price=1.5, special_from=start, special_to=date(2026, 10, 7))

    service, _ = make_service(tmp_path, [promo("1000019", date(2026, 9, 27)), promo("1000020", date(2026, 9, 26))])

    rows = {row.sku: row.promo_price for row in service.search(SearchQuery()).rows}

    assert rows == {"1000019": None, "1000020": 1.5}


def test_search_sorts_by_regular_price_per_kg_even_when_a_promo_is_cheaper(tmp_path):
    promo = food("1000008", "In Promo", price_per_unit=12.0, special_price=1.0, special_price_per_unit=5.0,
                 special_to=date(2026, 10, 7))
    cheap = food("1000009", "Cheap", price_per_unit=9.0)
    per_piece = food("1000010", "Uova Fresche 6 Pz", unit="PZ", unit_size=6, price_per_unit=0.4)
    unpriced = food("1000011", "No Price", price_per_unit=None)
    service, _ = make_service(tmp_path, [promo, per_piece, unpriced, cheap])

    result = service.search(SearchQuery(sort="price"))

    # A price per piece is not comparable with a price per kg: it sorts last, with the unpriced.
    assert skus(result) == ["1000009", "1000008", "1000010", "1000011"]


def test_search_sorts_by_protein_per_100_g_highest_first(tmp_path):
    service, _ = make_service(tmp_path, [
        food("1000012", "Low", protein=3),
        food("1000013", "Unknown", nutrition=None, nutrition_raw=None),
        food("1000014", "High", protein=25),
    ])

    assert skus(service.search(SearchQuery(sort="protein"))) == ["1000014", "1000012", "1000013"]


def test_search_sorts_by_protein_per_euro_on_the_regular_price(tmp_path):
    # 10 g/100 g at 8.60 EUR/kg = 11.6 g per euro; 20 g/100 g at 25 EUR/kg = 8 g per euro.
    pricey = food("1000015", "Bresaola", protein=20, price_per_unit=25.0)
    per_piece = food("1000016", "Uova Fresche 6 Pz", protein=12.5, unit="PZ", price_per_unit=0.4)
    service, _ = make_service(tmp_path, [pricey, per_piece, ZYMIL])

    result = service.search(SearchQuery(sort="protein-per-euro"))

    assert skus(result) == ["7207113", "1000015", "1000016"]
    assert [row.protein_per_euro for row in result.rows] == [11.6, 8.0, None]


def test_search_reports_the_time_of_the_last_full_sync(tmp_path):
    service, _ = make_service(tmp_path, [ZYMIL])

    assert service.search(SearchQuery()).synced_at == SYNCED_AT


def test_search_dates_the_prices_by_the_newer_of_the_full_and_the_price_only_sync(tmp_path):
    service, _ = make_service(tmp_path, [ZYMIL])
    repo = CatalogueRepository(tmp_path / "personal_trainer.db")
    assert service.search(SearchQuery()).prices_synced_at == SYNCED_AT

    repo.update_prices([ZYMIL], SYNCED_AT + timedelta(hours=10))
    result = service.search(SearchQuery())
    assert (result.synced_at, result.prices_synced_at) == (SYNCED_AT, SYNCED_AT + timedelta(hours=10))

    # A later full sync downloads prices too, so it dates them.
    repo.replace_all([ZYMIL], SYNCED_AT + timedelta(days=1))
    assert service.search(SearchQuery()).prices_synced_at == SYNCED_AT + timedelta(days=1)


def test_search_on_a_catalogue_never_synced_returns_no_sync_time(tmp_path):
    service, _ = make_service(tmp_path, [], synced=False)

    result = service.search(SearchQuery())

    assert (result.rows, result.synced_at, result.prices_synced_at) == ([], None, None)


def test_search_query_rejects_unknown_sorts_and_nutrients():
    with pytest.raises(ValueError, match="sort"):
        SearchQuery(sort="name")
    with pytest.raises(ValueError, match="protein"):
        SearchQuery(minimums={"protein": 10})


def test_search_filters_on_a_category_the_product_shares_with_another(tmp_path):
    both = food("1000017", "Yogurt Proteico", protein=10, categories=(DAIRY, SPORT))
    service, _ = make_service(tmp_path, [both, food("1000018", "Solo Latticini")])

    assert skus(service.search(SearchQuery(category=SPORT))) == ["1000017"]
    assert sorted(skus(service.search(SearchQuery(category=Category(DAIRY.uid, DAIRY.name))))) == ["1000017", "1000018"]


def test_search_by_ingredient_matches_a_phrase_of_the_ingredient_list_in_any_case(tmp_path):
    palm = food("1000031", "Biscotti Frollini 350 G", ingredients="Farina di frumento, olio di palma, zucchero")
    sunflower = food("1000032", "Crackers 500 G", ingredients="Farina di frumento, olio di semi di girasole")
    unknown = food("1000033", "Grissini 250 G", ingredients=None)
    service, _ = make_service(tmp_path, [palm, sunflower, unknown])

    assert skus(service.search(SearchQuery(ingredient="Olio di Palma"))) == ["1000031"]
    assert skus(service.search(SearchQuery(ingredient="frumento"))) == ["1000031", "1000032"]


def test_search_by_manufacturer_matches_part_of_the_name_in_any_case(tmp_path):
    coop = food("1000041", "Yogurt Greco Magro 0% Grassi Bianco 150 G", manufacturer="Coop", brand_line="FIOR FIORE")
    mevgal = food("1000042", "Mevgal Yogurt Greco 0% Grassi 150 G", manufacturer="MEVGAL", brand_line=None)
    service, _ = make_service(tmp_path, [ZYMIL, coop, mevgal])

    assert skus(service.search(SearchQuery(manufacturer="mevgal"))) == ["1000042"]
    assert skus(service.search(SearchQuery(manufacturer="parma"))) == ["7207113"]


def test_search_rows_carry_the_brand_with_its_line_when_the_shop_gives_one(tmp_path):
    coop = food("1000041", "Yogurt Greco Magro 0% Grassi Bianco 150 G", manufacturer="Coop", brand_line="FIOR FIORE")
    mevgal = food("1000042", "Mevgal Yogurt Greco 0% Grassi 150 G", manufacturer="MEVGAL", brand_line=None)
    unknown = food("1000043", "Yogurt Sfuso", manufacturer=None, brand_line=None)
    wafer = food("1000044", "Stecchi Di Wafer 110 G", manufacturer="Coop", brand_line="COOP")
    service, _ = make_service(tmp_path, [coop, mevgal, unknown, wafer])

    brands = {row.sku: row.brand for row in service.search(SearchQuery()).rows}

    assert brands == {"1000041": "Coop (FIOR FIORE)", "1000042": "MEVGAL", "1000043": None, "1000044": "Coop"}
