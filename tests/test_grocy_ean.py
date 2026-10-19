from dataclasses import replace
from datetime import date

import pytest

from personal_trainer.config import YazioSearchSettings
from personal_trainer.easycoop.models import CatalogueProduct
from personal_trainer.grocy.ean import EanProductService
from personal_trainer.grocy.models import EanOutcome, EanProduct, NewProduct, PantryProduct
from personal_trainer.grocy.service import InvalidProductError
from personal_trainer.yazio.models import ProductCandidate

CHICKPEAS_EAN = "8001120722416"
SETTINGS = YazioSearchSettings(sex="male", countries="IT", locales=None)
TODAY = date(2026, 10, 18)
# What the live YAZIO search for that EAN returned on 2026-10-17.
YAZIO_CHICKPEAS = ProductCandidate(
    name="ceci", brand="Coop", product_id="c9119336-c651-42ef-8b01-1ca31e103341", language="it", verified=False,
    base_unit="g", kcal=119, protein_g=6.8, carb_g=16.1, fat_g=2.1,
)
# The catalogue row of that EAN (sku 3149172), trimmed to what the lookup reads.
CATALOGUE_CHICKPEAS = CatalogueProduct(
    sku="3149172", name="Ceci 100% Italiani 500 G", stock_status="IN_STOCK", regular_price=None, final_price=None,
    special_price=None, special_from=None, special_to=None, unit=None, unit_size=None, price_per_unit=None,
    special_price_per_unit=None, variable_weight=None, ean=CHICKPEAS_EAN, manufacturer=None, brand_line=None,
    ingredients=None, allergens=None, organic=None, vegan=None, gluten_free=None, nutrition_raw=None,
)
SKYR = PantryProduct(8, "Skyr", False, 0, None, "Skyr (Milbona)", "b2", "Fridge", date(2026, 10, 13), None)


class FakePantry:
    """In-memory Grocy products; ``writes`` records every write, ``locations`` the known ones."""

    def __init__(self, products=(), locations=("Dispensa", "Fridge")):
        self.products = list(products)
        self.locations = locations
        self.writes = []

    def product_setup_problems(self, location):
        return [] if location in self.locations else [f"location '{location}' not found in Grocy"]

    def list_products(self):
        return list(self.products)

    def find_product_by_barcode(self, barcode):
        return next((p for p in self.products if barcode in p.barcodes), None)

    def add_barcode(self, product_id, barcode):
        self.writes.append(("add_barcode", product_id, barcode))
        self.products = [replace(p, barcodes=(*p.barcodes, barcode)) if p.id == product_id else p for p in self.products]

    def add_product(self, product):
        self.writes.append(("add_product", product))
        new_id = max((p.id for p in self.products), default=0) + 1
        self.products.append(PantryProduct(
            new_id, product.name, product.always_home, None if product.always_home else 0, None, product.yazio,
            product.yazio_id, product.location, TODAY, product.note, (product.barcode,),
        ))
        return new_id


class FakeYazio:
    def __init__(self, found=None):
        self.found, self.calls = found, []

    def find_product_by_ean(self, ean, settings):
        self.calls.append((ean, settings))
        return self.found


class FakeCatalogue:
    def __init__(self, products=()):
        self.products, self.calls = list(products), []

    def find_by_ean(self, ean):
        self.calls.append(ean)
        return [p for p in self.products if p.ean == ean]


class Lookup:
    """The EAN service wired to fakes; ``logins`` counts how often the YAZIO service was built."""

    def __init__(self, pantry=None, yazio=None, catalogue=None):
        self.pantry = pantry or FakePantry()
        self.yazio = yazio or FakeYazio()
        self.catalogue = catalogue or FakeCatalogue()
        self.logins = 0

        def build_yazio():
            self.logins += 1
            return self.yazio

        self.service = EanProductService(self.pantry, self.catalogue, build_yazio, SETTINGS)

    def add(self, ean=CHICKPEAS_EAN, location="Dispensa", **options):
        return self.service.find_or_add_product(ean, location, **options)


def test_find_or_add_product_with_a_known_barcode_returns_it_without_writing_or_asking_yazio():
    chickpeas = PantryProduct(9, "Ceci", False, 500, None, None, None, "Dispensa", date(2026, 10, 13), None, (CHICKPEAS_EAN,))
    lookup = Lookup(pantry=FakePantry([SKYR, chickpeas]))
    assert lookup.add() == EanProduct(EanOutcome.EXISTING, chickpeas)
    assert lookup.pantry.writes == []
    assert lookup.logins == 0


def test_find_or_add_product_with_the_yazio_id_of_the_ean_adds_only_the_barcode():
    chickpeas = PantryProduct(9, "Ceci Coop", False, 500, None, "ceci (Coop)", YAZIO_CHICKPEAS.product_id, "Dispensa", date(2026, 10, 13), None)
    lookup = Lookup(pantry=FakePantry([SKYR, chickpeas]), yazio=FakeYazio(YAZIO_CHICKPEAS))
    assert lookup.add() == EanProduct(EanOutcome.BARCODE_ADDED, replace(chickpeas, barcodes=(CHICKPEAS_EAN,)))
    assert lookup.pantry.writes == [("add_barcode", 9, CHICKPEAS_EAN)]
    assert lookup.yazio.calls == [(CHICKPEAS_EAN, SETTINGS)]


def test_find_or_add_product_found_in_yazio_creates_it_at_0_g_with_the_barcode_and_the_yazio_mapping():
    lookup = Lookup(pantry=FakePantry([SKYR]), yazio=FakeYazio(YAZIO_CHICKPEAS), catalogue=FakeCatalogue([CATALOGUE_CHICKPEAS]))
    result = lookup.add()
    assert lookup.pantry.writes == [
        ("add_product", NewProduct("ceci", "Dispensa", "ceci (Coop)", YAZIO_CHICKPEAS.product_id, barcode=CHICKPEAS_EAN))
    ]
    assert result == EanProduct(
        EanOutcome.CREATED,
        PantryProduct(9, "ceci", False, 0, None, "ceci (Coop)", YAZIO_CHICKPEAS.product_id, "Dispensa", TODAY, None, (CHICKPEAS_EAN,)),
    )


def test_find_or_add_product_not_in_yazio_creates_it_with_the_catalogue_name_and_no_yazio_mapping():
    twin = replace(CATALOGUE_CHICKPEAS, sku="9999999", name="Ceci Bio 500 G")
    lookup = Lookup(pantry=FakePantry([SKYR]), catalogue=FakeCatalogue([CATALOGUE_CHICKPEAS, twin]))
    result = lookup.add()
    # Several skus can share one EAN: the first by sku names the product.
    assert lookup.pantry.writes == [("add_product", NewProduct("Ceci 100% Italiani 500 G", "Dispensa", barcode=CHICKPEAS_EAN))]
    assert result.outcome == EanOutcome.CREATED
    assert (result.product.name, result.product.yazio_id, result.product.barcodes) == ("Ceci 100% Italiani 500 G", None, (CHICKPEAS_EAN,))


def test_find_or_add_product_of_an_ean_in_neither_yazio_nor_the_catalogue_raises_without_writing():
    lookup = Lookup(pantry=FakePantry([SKYR]))
    with pytest.raises(InvalidProductError) as error:
        lookup.add(name="Ceci")
    assert error.value.problems == [f"EAN {CHICKPEAS_EAN} is neither in YAZIO nor in the EasyCoop catalogue"]
    assert lookup.pantry.writes == []


@pytest.mark.parametrize(
    "ean, location, problems",
    [
        ("8001120-722416", "Dispensa", ["'8001120-722416' is not an EAN: digits only"]),
        ("   ", "Dispensa", ["'' is not an EAN: digits only"]),
        (CHICKPEAS_EAN, "Cantina", ["location 'Cantina' not found in Grocy"]),
        ("a4494593", "Cantina", ["'a4494593' is not an EAN: digits only", "location 'Cantina' not found in Grocy"]),
    ],
)
def test_find_or_add_product_rejects_invalid_input_before_any_lookup(ean, location, problems):
    lookup = Lookup(pantry=FakePantry([SKYR]), yazio=FakeYazio(YAZIO_CHICKPEAS), catalogue=FakeCatalogue([CATALOGUE_CHICKPEAS]))
    with pytest.raises(InvalidProductError) as error:
        lookup.add(ean=ean, location=location)
    assert error.value.problems == problems
    assert (lookup.pantry.writes, lookup.logins, lookup.catalogue.calls) == ([], 0, [])


def test_find_or_add_product_passes_the_name_always_home_note_and_a_yazio_name_without_brand():
    unbranded = replace(YAZIO_CHICKPEAS, brand=None)
    lookup = Lookup(pantry=FakePantry([SKYR]), yazio=FakeYazio(unbranded))
    lookup.add(name=" Ceci in scatola ", always_home=True, note="500 g a confezione")
    assert lookup.pantry.writes == [
        ("add_product", NewProduct(" Ceci in scatola ", "Dispensa", "ceci", unbranded.product_id, True, "500 g a confezione", CHICKPEAS_EAN))
    ]
