from datetime import date

import pytest

from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES, CatalogueProduct
from personal_trainer.easycoop.nutrition import NutritionFacts


def value(code, raw):
    return {"code": code, "value": raw}


def option(code, label):
    return {"code": code, "selected_options": [{"label": label, "value": "1"}]}


def api_item(sku="7488927", attributes=None, **overrides):
    """A product as returned by ``products.items[]``, trimmed from a real 2026-09-26 response."""
    item = {
        "sku": sku,
        "name": "Semi Di Canapa Decorticati Biologici 150 G",
        "stock_status": "IN_STOCK",
        "special_price": 2.61,
        "special_from_date": "2026-09-24 00:00:00",
        "special_to_date": "2026-10-07 23:59:59",
        "price_range": {"minimum_price": {"regular_price": {"value": 3.48}, "final_price": {"value": 2.61}}},
        "custom_attributesV2": {
            "items": attributes
            if attributes is not None
            else [
                value("bio", "1"),
                value("ean", "8001120965370"),
                value("ingredienti", "Semi di canapa decorticati biologici"),
                option("linea", "VIVI VERDE"),
                option("manufacturer", "Coop"),
                value("misura_prezzo_chiaro", "0.150"),
                value("peso_variabile", "0"),
                value("senza_glutine", "0"),
                value("special_from_date", "2026-09-24 00:00:00"),
                option("tipo_misura", "KG"),
                value("transparent_price", "1740.000000"),
                value("valori_nutrizionali", '{"per 100 g":[{"Energia":"2463 kJ / 594 kcal"},{"Proteine":"33 g"}]}'),
                value("vegan", "1"),
            ]
        },
    }
    item.update(overrides)
    return item


def test_from_api_maps_prices_promo_and_attributes():
    product = CatalogueProduct.from_api(api_item())

    assert product.sku == "7488927"
    assert product.name == "Semi Di Canapa Decorticati Biologici 150 G"
    assert product.stock_status == "IN_STOCK"
    assert (product.regular_price, product.final_price) == (3.48, 2.61)
    assert (product.special_price, product.special_from, product.special_to) == (
        2.61, date(2026, 9, 24), date(2026, 10, 7)
    )
    assert (product.unit, product.unit_size) == ("KG", 0.15)
    assert (product.manufacturer, product.brand_line, product.ean) == ("Coop", "VIVI VERDE", "8001120965370")
    assert product.ingredients == "Semi di canapa decorticati biologici"
    assert product.allergens is None
    assert (product.organic, product.vegan, product.gluten_free, product.variable_weight) == (True, True, False, False)
    assert product.nutrition_raw is not None and product.nutrition_raw.startswith('{"per 100 g"')
    assert product.categories == ()


def test_from_api_derives_per_unit_prices_matching_the_shop_transparent_price():
    product = CatalogueProduct.from_api(api_item())

    # The shop's own transparent_price is the final price per kg in cents: 1740 -> 17.40 EUR/kg.
    assert product.special_price_per_unit == 17.40
    assert product.price_per_unit == 23.20


def speck_item(package_weight: str | None = "0.200"):
    """A variable-weight product, trimmed from the real 2026-10-11 response for sku 7724597."""
    attributes = [
        value("misura_prezzo_chiaro", "1.000"),
        value("peso_variabile", "1"),
        option("tipo_misura", "KG"),
        value("transparent_price", "2690.000000"),
    ]
    if package_weight is not None:
        attributes.append(value("package_weight", package_weight))
    return api_item(
        sku="7724597",
        name="Speck Di Filetto Da Suini 100% Italiani 200 G Ca",
        attributes=attributes,
        special_price=None,
        special_from_date=None,
        special_to_date=None,
        price_range={"minimum_price": {"regular_price": {"value": 5.38}, "final_price": {"value": 5.38}}},
    )


def test_from_api_prices_a_variable_weight_product_per_kg_of_its_estimated_package():
    product = CatalogueProduct.from_api(speck_item())

    # 5.38 EUR is the price of the ~200 g package; the shop's transparent_price gives 26.90 EUR/kg.
    assert (product.variable_weight, product.regular_price) == (True, 5.38)
    assert (product.unit, product.unit_size) == ("KG", 0.2)
    assert product.price_per_unit == 26.90


@pytest.mark.parametrize("package_weight", [None, "0.000"])
def test_from_api_gives_no_per_kg_price_to_a_variable_weight_product_without_package_weight(package_weight):
    # misura_prezzo_chiaro (1.000) would turn the 5.38 EUR package price into 5.38 EUR/kg.
    product = CatalogueProduct.from_api(speck_item(package_weight=package_weight))

    assert (product.unit_size, product.price_per_unit) == (None, None)


def test_from_api_without_promo_or_package_size_leaves_those_fields_empty():
    item = api_item(
        sku="7560341",
        attributes=[option("tipo_misura", "PZ"), value("misura_prezzo_chiaro", "0.000")],
        special_price=None,
        special_from_date=None,
        special_to_date=None,
        price_range={"minimum_price": {"regular_price": {"value": 4.99}, "final_price": {"value": 4.99}}},
        stock_status="OUT_OF_STOCK",
    )

    product = CatalogueProduct.from_api(item)

    assert product.stock_status == "OUT_OF_STOCK"
    assert (product.special_price, product.special_from, product.special_to) == (None, None, None)
    assert (product.unit, product.unit_size, product.price_per_unit, product.special_price_per_unit) == (
        "PZ", None, None, None
    )
    assert (product.nutrition_raw, product.nutrition) == (None, None)
    assert product.organic is None


def test_from_api_parses_the_nutrition_label_per_100_g():
    product = CatalogueProduct.from_api(api_item())

    assert product.nutrition == NutritionFacts(kcal=594, protein_g=33)


def test_catalogue_scope_is_the_eleven_food_categories_of_the_spec():
    assert len(CATALOGUE_CATEGORIES) == 11
    assert CATALOGUE_CATEGORIES[0].uid == "MTkxNTc=" and CATALOGUE_CATEGORIES[0].name == "Frutta e Verdura"
    assert CATALOGUE_CATEGORIES[-1].uid == "MjgyMTY=" and CATALOGUE_CATEGORIES[-1].name == "Sport & Proteico"


def test_from_api_keeps_name_and_prices_of_a_product_whose_attributes_failed():
    product = CatalogueProduct.from_api(api_item(custom_attributesV2=None))

    assert product.attributes_missing is True
    assert (product.name, product.regular_price, product.special_from, product.special_to) == (
        "Semi Di Canapa Decorticati Biologici 150 G", 3.48, date(2026, 9, 24), date(2026, 10, 7)
    )
    assert (product.nutrition_raw, product.nutrition, product.unit) == (None, None, None)


def test_from_api_does_not_flag_a_product_that_simply_has_no_attributes():
    assert CatalogueProduct.from_api(api_item(attributes=[])).attributes_missing is False
    assert CatalogueProduct.from_api(api_item()).attributes_missing is False
