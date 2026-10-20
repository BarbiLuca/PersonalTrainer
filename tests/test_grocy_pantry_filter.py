from datetime import date

from personal_trainer.grocy.models import PantryProduct
from personal_trainer.grocy.service import PantryFilter


def pantry_product(product_id, name, always_home=False, grams=None, description=None):
    return PantryProduct(
        product_id, name, always_home, grams, None, None, None, "Dispensa", date(2026, 10, 13), description
    )


SYRUP = pantry_product(7, "Sciroppo Zero", grams=683, description="<p>355 g a bottiglia (P4, report 2026-10-12)</p>")
SKYR = pantry_product(8, "Skyr", always_home=True)
PECANS = pantry_product(9, "Noci Pecan", grams=0)
ALMONDS = pantry_product(10, "Mandorle Tostate Salate", grams=120, description="Colazione fissa")
PANTRY = [SYRUP, SKYR, PECANS, ALMONDS]


def test_an_empty_filter_keeps_every_product():
    assert PantryFilter().apply(PANTRY) == PANTRY


def test_at_home_keeps_always_home_products_and_those_with_grams():
    assert PantryFilter(at_home=True).apply(PANTRY) == [SYRUP, SKYR, ALMONDS]


def test_search_matches_the_name_in_any_case():
    assert PantryFilter(search="MANDORLE").apply(PANTRY) == [ALMONDS]


def test_search_matches_text_inside_an_html_description():
    assert PantryFilter(search="p4, report").apply(PANTRY) == [SYRUP]


def test_product_id_keeps_that_product_only():
    assert PantryFilter(product_id=9).apply(PANTRY) == [PECANS]


def test_criteria_combine_so_a_product_must_meet_all_of_them():
    assert PantryFilter(at_home=True, search="noci").apply(PANTRY) == []
    assert PantryFilter(at_home=True, product_id=8).apply(PANTRY) == [SKYR]


def test_search_reads_a_description_edited_in_the_grocy_ui_as_its_text():
    edited = pantry_product(11, "Fiocchi d'avena", grams=500, description="<p>Colazione&nbsp;<b>fissa</b> &amp; spuntino</p>")

    assert PantryFilter(search="colazione fissa & spuntino").apply([edited]) == [edited]
