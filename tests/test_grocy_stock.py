from datetime import date
from pathlib import Path

import pytest

from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.grocy.stock import GrocyStockService, StockRecordError
from personal_trainer.yazio.models import MealEntry
from tests.test_grocy_service import MAPPED, pantry

TODAY = date(2026, 10, 15)
SYRUP_STOCK = [{"product_id": 7, "amount": 328, "best_before_date": "2027-03-01"}]


def meal(entry_id, day, food_id, grams, kind="product", meal_slot="breakfast"):
    """A diary entry; only the fields the stock reads matter, the nutrients are zero."""
    return MealEntry(
        day=day, meal=meal_slot, name=f"food {food_id}", amount=grams, unit="g", kcal=0, protein_g=0, carb_g=0,
        fat_g=0, fibre_g=None, sugars_g=None, saturated_fat_g=None, salt_g=None, entry_id=entry_id,
        food_id=food_id, kind=kind,
    )


class FakeDiary:
    """YAZIO diary of fixed entries; counts how many times the service asked for it."""

    def __init__(self, entries=()):
        self.entries = list(entries)
        self.reads = []

    def meal_entries(self, start, end):
        self.reads.append((start, end))
        return [e for e in self.entries if start <= e.day <= end]


def stock_service(client, tmp_path: Path, diary=None):
    diary = diary or FakeDiary()
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    return GrocyStockService(client, GrocyService(client), consumed, lambda: diary), consumed


def test_add_stock_without_a_date_passes_the_grocy_never_expires_date(tmp_path):
    client = pantry(userfields=MAPPED, stock=[{"product_id": 7, "amount": 328, "best_before_date": "2027-03-01"}])
    service, _ = stock_service(client, tmp_path)
    change = service.add_stock(7, 355)
    assert client.writes == [
        ("add_stock", 7, {"amount": 355, "best_before_date": "2999-12-31", "transaction_type": "purchase"})
    ]
    assert (change.name, change.grams, change.marked) == ("Sciroppo Zero", 683, 0)


def test_add_stock_marks_no_diary_entry(tmp_path):
    # A purchase is not the package today's breakfast came from.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    service, consumed = stock_service(pantry(userfields=MAPPED), tmp_path, diary)
    service.add_stock(7, 355)
    assert diary.reads == []
    assert consumed.entry_ids() == set()


def test_add_stock_passes_the_printed_date_and_starts_an_empty_product_from_zero(tmp_path):
    client = pantry(userfields=MAPPED)
    service, _ = stock_service(client, tmp_path)
    change = service.add_stock(9, 400, best_before=date(2027, 5, 31))
    assert client.writes == [
        ("add_stock", 9, {"amount": 400, "best_before_date": "2027-05-31", "transaction_type": "purchase"})
    ]
    assert change.grams == 400


@pytest.mark.parametrize(
    "product_id, grams, problem",
    [
        (7, 0, "grams must be above 0, got 0"),
        (7, -5, "grams must be above 0, got -5"),
        (7, float("nan"), "grams must be above 0, got nan"),
        (99, 100, "no product with id 99"),
        # Skyr is always at home: it keeps no quantity.
        (8, 100, "product 8 'Skyr' is always at home and keeps no quantity"),
    ],
)
def test_add_stock_rejects_invalid_input_without_writing(tmp_path, product_id, grams, problem):
    client = pantry(userfields=MAPPED)
    service, _ = stock_service(client, tmp_path)
    with pytest.raises(InvalidProductError) as error:
        service.add_stock(product_id, grams)
    assert error.value.problems == [problem]
    assert client.writes == []


def test_set_stock_to_zero_grams_empties_the_product(tmp_path):
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    service, _ = stock_service(client, tmp_path)
    change = service.set_stock(7, 0, TODAY)
    assert client.writes == [("inventory_stock", 7, {"new_amount": 0, "best_before_date": "2999-12-31"})]
    assert change.grams == 0
    assert GrocyService(client).list_products()[1].grams == 0


def test_set_stock_marks_only_todays_diary_entries_of_that_product(tmp_path):
    # Recount at noon after a 9 g breakfast: the evening sync must not take those 9 g off again.
    diary = FakeDiary(
        [
            meal("e-1", TODAY, "a1", 9),
            meal("e-2", TODAY, "a1", 5, meal_slot="snack"),
            meal("e-0", date(2026, 10, 14), "a1", 9),  # yesterday: the recount does not cover it
            meal("e-3", TODAY, "b2", 150),  # another product
            meal("e-4", TODAY, "a1", 1, kind="recipe"),  # recipes are never taken off the stock
            meal("e-5", TODAY, None, 0, kind="quick"),
        ]
    )
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    change = service.set_stock(7, 300, TODAY, best_before=date(2027, 4, 30))
    assert client.writes == [("inventory_stock", 7, {"new_amount": 300, "best_before_date": "2027-04-30"})]
    assert diary.reads == [(TODAY, TODAY)]
    assert consumed.entry_ids() == {"e-1", "e-2"}
    assert (change.grams, change.marked) == (300, 2)


def test_set_stock_to_the_grams_already_there_still_marks_the_entries(tmp_path):
    # A recount that confirms the number is the usual case; Grocy needs no change.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    change = service.set_stock(7, 328, TODAY)
    assert client.writes == []
    assert consumed.entry_ids() == {"e-1"}
    assert (change.grams, change.marked) == (328, 1)


def test_set_stock_twice_marks_each_entry_once(tmp_path):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    service, _ = stock_service(pantry(userfields=MAPPED, stock=SYRUP_STOCK), tmp_path, diary)
    service.set_stock(7, 300, TODAY)
    assert service.set_stock(7, 300, TODAY).marked == 0


def test_set_stock_of_a_product_without_yazio_id_does_not_read_the_diary(tmp_path):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED)
    service, consumed = stock_service(client, tmp_path, diary)
    assert service.set_stock(9, 800, TODAY).marked == 0
    assert diary.reads == []
    assert client.writes == [("inventory_stock", 9, {"new_amount": 800, "best_before_date": "2999-12-31"})]


@pytest.mark.parametrize(
    "product_id, grams, problem",
    [
        (7, -1, "grams must be 0 or above, got -1"),
        (7, float("inf"), "grams must be 0 or above, got inf"),
        (99, 100, "no product with id 99"),
        (8, 100, "product 8 'Skyr' is always at home and keeps no quantity"),
    ],
)
def test_set_stock_rejects_invalid_input_without_writing(tmp_path, product_id, grams, problem):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    with pytest.raises(InvalidProductError) as error:
        service.set_stock(product_id, grams, TODAY)
    assert error.value.problems == [problem]
    assert client.writes == []
    assert consumed.entry_ids() == set()


def test_set_stock_names_the_command_to_rerun_when_the_entries_cannot_be_recorded(tmp_path):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    # A directory where the database file should be: SQLite cannot open it.
    service = GrocyStockService(client, GrocyService(client), ConsumedRepository(tmp_path), lambda: diary)
    with pytest.raises(StockRecordError, match="pt grocy stock set 7 300 --best-before 2027-04-30"):
        service.set_stock(7, 300, TODAY, best_before=date(2027, 4, 30))
    assert GrocyService(client).list_products()[1].grams == 300
