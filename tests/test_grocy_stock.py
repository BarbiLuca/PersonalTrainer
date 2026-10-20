import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from personal_trainer.grocy.models import ConsumedEntry, Consumption, OpenedPackage
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.grocy.stock import GrocyStockService, StockRecordError, SyncRecordError
from personal_trainer.yazio.models import MealEntry
from tests.test_grocy_service import MAPPED, PEAS, SKYR, SYRUP, pantry

TODAY = date(2026, 10, 15)
LOOKBACK_DAYS = 7  # the default of GROCY_SYNC_LOOKBACK_DAYS
WEEK_AGO = date(2026, 10, 8)  # TODAY minus LOOKBACK_DAYS: the first diary day the sync reads
MAPPED_PEAS = {**MAPPED, 9: {"yazio": "Piselli (Coop)", "yazio_id": "c3", "always_home": "0"}}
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


class UnboundedDiary(FakeDiary):
    """A diary that returns every entry whatever the range asked for."""

    def meal_entries(self, start, end):
        self.reads.append((start, end))
        return list(self.entries)


def stock_service(client, tmp_path: Path, diary=None):
    diary = diary or FakeDiary()
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    return GrocyStockService(client, GrocyService(client), consumed, lambda: diary, LOOKBACK_DAYS), consumed


def test_add_stock_without_a_date_passes_the_grocy_never_expires_date(tmp_path):
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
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


def test_set_stock_marks_the_diary_entries_of_that_product_in_the_sync_window(tmp_path):
    # Recount at noon after a 9 g breakfast, no sync since yesterday: the evening sync
    # must take off neither today's 9 g nor yesterday's.
    diary = FakeDiary(
        [
            meal("e-1", TODAY, "a1", 9),
            meal("e-2", TODAY, "a1", 5, meal_slot="snack"),
            meal("e-0", date(2026, 10, 14), "a1", 9),
            meal("e-3", TODAY, "b2", 150),  # another product
            meal("e-4", TODAY, "a1", 1, kind="recipe"),  # recipes are never taken off the stock
            meal("e-5", TODAY, None, 0, kind="quick"),
        ]
    )
    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    change = service.set_stock(7, 300, TODAY, best_before=date(2027, 4, 30))
    assert client.writes == [("inventory_stock", 7, {"new_amount": 300, "best_before_date": "2027-04-30"})]
    assert diary.reads == [(WEEK_AGO, TODAY)]
    assert consumed.entry_ids() == {"e-0", "e-1", "e-2"}
    assert (change.grams, change.marked) == (300, 3)


def test_set_stock_leaves_out_the_entries_the_sync_would_leave_out(tmp_path):
    # Same rule as the sync: no day before the product was created, none before the
    # window, none after today (a plan written ahead waits for its day).
    diary = UnboundedDiary(
        [
            meal("e-12", date(2026, 10, 12), "a1", 9),  # the syrup was created in Grocy on the 13th
            meal("e-13", date(2026, 10, 13), "a1", 9),
            meal("e-16", date(2026, 10, 16), "a1", 9),
        ]
    )
    service, consumed = stock_service(pantry(userfields=MAPPED, stock=SYRUP_STOCK), tmp_path, diary)
    assert service.set_stock(7, 300, TODAY).marked == 1
    assert consumed.entry_ids() == {"e-13"}


def test_set_stock_leaves_out_the_entries_before_the_sync_window(tmp_path):
    # Peas created long ago: only the window, not the creation day, limits the entries.
    old_peas = {**PEAS, "row_created_timestamp": "2026-09-01 08:00:00"}
    client = pantry(products=(SYRUP, SKYR, old_peas), userfields=MAPPED_PEAS)
    diary = FakeDiary([meal("e-7", date(2026, 10, 7), "c3", 50), meal("e-8", WEEK_AGO, "c3", 50)])
    service, consumed = stock_service(client, tmp_path, diary)
    assert service.set_stock(9, 300, TODAY).marked == 1
    assert consumed.entry_ids() == {"e-8"}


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
        (8, 0, "product 8 'Skyr' is always at home and has no open package to count"),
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
    service = GrocyStockService(client, GrocyService(client), ConsumedRepository(tmp_path), lambda: diary, LOOKBACK_DAYS)
    with pytest.raises(StockRecordError, match="pt grocy stock set 7 300 --best-before 2027-04-30"):
        service.set_stock(7, 300, TODAY, best_before=date(2027, 4, 30))
    assert GrocyService(client).list_products()[1].grams == 300


EXAMPLE_STOCK = [{"product_id": 7, "amount": 683, "best_before_date": "2027-03-01"}]
CONSUME_9 = ("consume_stock", 7, {"amount": 9, "transaction_type": "consume", "spoiled": False})


def test_sync_takes_a_breakfast_off_the_stock(tmp_path):
    # The example of LB-47: the Prozis syrup at 683 g, then a breakfast with 9 g.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    assert service.sync(TODAY) == [Consumption(TODAY, "e-1", 7, "Sciroppo Zero", grams=9, taken=9, left=674)]
    assert client.writes == [CONSUME_9]
    assert diary.reads == [(WEEK_AGO, TODAY)]
    assert consumed.entry_ids() == {"e-1"}
    assert GrocyService(client).list_products()[1].grams == 674


def test_sync_run_twice_takes_nothing_off_the_second_time(tmp_path):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, _ = stock_service(client, tmp_path, diary)
    service.sync(TODAY)
    assert service.sync(TODAY) == []
    assert client.writes == [CONSUME_9]


def test_sync_skips_an_entry_already_recorded(tmp_path):
    diary = FakeDiary([meal("e-0", date(2026, 10, 14), "a1", 9), meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    consumed.record([ConsumedEntry("e-0", date(2026, 10, 14), 7, 9, datetime(2026, 10, 14, 20, tzinfo=timezone.utc))])
    assert [c.entry_id for c in service.sync(TODAY)] == ["e-1"]
    assert client.writes == [CONSUME_9]


def test_sync_never_takes_off_an_entry_after_today(tmp_path):
    # Tomorrow's plan is already in the diary, written ahead with 'diary write'.
    diary = UnboundedDiary([meal("e-1", TODAY, "a1", 9), meal("e-2", date(2026, 10, 16), "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    assert [c.entry_id for c in service.sync(TODAY)] == ["e-1"]
    assert diary.reads == [(WEEK_AGO, TODAY)]
    assert consumed.entry_ids() == {"e-1"}


def test_sync_skips_entries_of_days_before_the_product_was_created(tmp_path):
    # The syrup was created in Grocy on 2026-10-13: the 12th's breakfast came from a package already counted out.
    diary = FakeDiary([meal("e-0", date(2026, 10, 12), "a1", 9), meal("e-1", date(2026, 10, 13), "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    assert [c.entry_id for c in service.sync(TODAY)] == ["e-1"]
    assert consumed.entry_ids() == {"e-1"}


def test_sync_ignores_always_home_products_recipes_and_quick_entries(tmp_path):
    diary = FakeDiary(
        [
            meal("e-1", TODAY, "b2", 150),  # Skyr, always at home
            meal("e-2", TODAY, "a1", 120, kind="recipe"),  # a recipe's ingredients are not taken off
            meal("e-3", TODAY, None, None, kind="quick"),
            meal("e-4", TODAY, "z9", 80),  # a food not in the pantry
        ]
    )
    client = pantry(userfields=MAPPED, stock=[*EXAMPLE_STOCK, {"product_id": 8, "amount": 400, "best_before_date": None}])
    service, consumed = stock_service(client, tmp_path, diary)
    assert service.sync(TODAY) == []
    assert client.writes == []
    assert consumed.entry_ids() == set()


def test_sync_takes_off_what_is_left_when_the_stock_runs_short_and_records_every_entry(tmp_path):
    # 20 g left, three 9 g breakfasts: 9, 9, then the last 2 g; 7 g are missing, the cue to recount.
    diary = FakeDiary([meal(f"e-{day}", date(2026, 10, day), "a1", 9) for day in (13, 14, 15)])
    client = pantry(userfields=MAPPED, stock=[{"product_id": 7, "amount": 20, "best_before_date": None}])
    service, consumed = stock_service(client, tmp_path, diary)
    assert [(c.grams, c.taken, c.left) for c in service.sync(TODAY)] == [(9, 9, 11), (9, 9, 2), (9, 2, 0)]
    assert [write[2]["amount"] for write in client.writes] == [9, 9, 2]
    assert consumed.entry_ids() == {"e-13", "e-14", "e-15"}


def test_sync_of_a_product_out_of_stock_records_the_entry_without_calling_grocy(tmp_path):
    # Grocy refuses to consume from an empty stock.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED)
    service, consumed = stock_service(client, tmp_path, diary)
    assert service.sync(TODAY) == [Consumption(TODAY, "e-1", 7, "Sciroppo Zero", grams=9, taken=0, left=0)]
    assert client.writes == []
    assert consumed.entry_ids() == {"e-1"}


def test_sync_dry_run_writes_nothing_and_shows_the_same_consumptions(tmp_path):
    entries = [meal(f"e-{day}", date(2026, 10, day), "a1", 9) for day in (13, 14, 15)]
    short = [{"product_id": 7, "amount": 20, "best_before_date": None}]
    client = pantry(userfields=MAPPED, stock=short)
    service, consumed = stock_service(client, tmp_path, FakeDiary(entries))
    preview = service.sync(TODAY, dry_run=True)
    assert client.writes == []
    assert consumed.entry_ids() == set()
    real, _ = stock_service(pantry(userfields=MAPPED, stock=short), tmp_path / "real", FakeDiary(entries))
    assert preview == real.sync(TODAY)


def test_sync_after_a_recount_the_same_day_takes_nothing_off_for_that_product(tmp_path):
    # Recount at noon after a 9 g breakfast, then the evening sync.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9), meal("e-2", TODAY, "c3", 50)])
    client = pantry(userfields=MAPPED_PEAS)
    client.stock = [*EXAMPLE_STOCK, {"product_id": 9, "amount": 400, "best_before_date": None}]
    service, _ = stock_service(client, tmp_path, diary)
    service.set_stock(7, 674, TODAY)
    assert [c.product_id for c in service.sync(TODAY)] == [9]
    assert GrocyService(client).list_products()[1].grams == 674


def test_sync_after_a_recount_takes_nothing_off_from_the_days_before_it_not_synced_yet(tmp_path):
    # The example of LB-56: last sync on the 13th left 683 g; no sync on the 14th nor the 15th;
    # at noon on the 15th Luca counts 665 g (683 - 9 - 9), then the evening sync.
    diary = FakeDiary(
        [meal("e-13", date(2026, 10, 13), "a1", 9), meal("e-14", date(2026, 10, 14), "a1", 9), meal("e-15", TODAY, "a1", 9)]
    )
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)
    service, consumed = stock_service(client, tmp_path, diary)
    consumed.record([ConsumedEntry("e-13", date(2026, 10, 13), 7, 9, datetime(2026, 10, 13, 20, tzinfo=timezone.utc))])
    assert service.set_stock(7, 665, TODAY).marked == 2
    assert service.sync(TODAY) == []
    assert client.writes == [("inventory_stock", 7, {"new_amount": 665, "best_before_date": "2999-12-31"})]
    assert GrocyService(client).list_products()[1].grams == 665


def test_sync_without_mapped_products_does_not_read_the_diary(tmp_path):
    # Reading the diary logs in to YAZIO: no product to match, no login.
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    service, _ = stock_service(pantry(userfields={8: MAPPED[8]}), tmp_path, diary)
    assert service.sync(TODAY) == []
    assert diary.reads == []


def test_sync_names_the_recount_when_a_consumed_entry_cannot_be_recorded(tmp_path):
    diary = FakeDiary([meal("e-1", TODAY, "a1", 9)])
    client = pantry(userfields=MAPPED, stock=EXAMPLE_STOCK)

    class ReadOnlyRepository(ConsumedRepository):
        def record(self, entries):
            raise sqlite3.OperationalError("attempt to write a readonly database")

    repository = ReadOnlyRepository(tmp_path / "personal_trainer.db")
    service = GrocyStockService(client, GrocyService(client), repository, lambda: diary, LOOKBACK_DAYS)
    with pytest.raises(SyncRecordError, match="9 g of product 7 .* next sync will take them off again.*pt grocy stock set 7"):
        service.sync(TODAY)
    assert client.writes == [CONSUME_9]


PEAS_STOCK = [{"product_id": 9, "amount": 400, "amount_opened": 0, "best_before_date": "2026-10-25"}]
DAYS_AFTER_OPEN = "default_best_before_days_after_open"


def peas_pantry(days_after_open=0, stock=PEAS_STOCK):
    return pantry(products=(SYRUP, SKYR, {**PEAS, DAYS_AFTER_OPEN: days_after_open}), userfields=MAPPED_PEAS, stock=stock)


def test_open_stock_with_days_after_open_stores_them_on_the_product_then_opens(tmp_path):
    # The simulation of LB-80: a 400 g package, 2 days after opening on the label.
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(9, 400, days_after_open=2)
    assert client.writes == [
        ("update_object", "products", 9, {DAYS_AFTER_OPEN: 2}),
        ("open_stock", 9, {"amount": 400}),
    ]
    # Grocy's today is 2026-10-15: the opened grams are due two days later, before the printed 2026-10-25.
    assert opened == OpenedPackage(9, "Piselli", grams=400, days_after_open=2, opened_grams=400, opened_best_before_date=date(2026, 10, 17))


def test_open_stock_without_days_after_open_uses_the_days_stored_on_the_product(tmp_path):
    client = peas_pantry(days_after_open=3)
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(9, 150)
    assert client.writes == [("open_stock", 9, {"amount": 150})]
    assert (opened.days_after_open, opened.opened_grams, opened.opened_best_before_date) == (3, 150, date(2026, 10, 18))


def test_open_stock_with_the_days_already_stored_does_not_write_them_again(tmp_path):
    client = peas_pantry(days_after_open=2)
    service, _ = stock_service(client, tmp_path)
    service.open_stock(9, 400, days_after_open=2)
    assert client.writes == [("open_stock", 9, {"amount": 400})]


def test_open_stock_keeps_the_printed_date_when_it_is_nearer(tmp_path):
    client = peas_pantry(stock=[{**PEAS_STOCK[0], "best_before_date": "2026-10-16"}])
    service, _ = stock_service(client, tmp_path)
    assert service.open_stock(9, 400, days_after_open=2).opened_best_before_date == date(2026, 10, 16)


def test_open_stock_without_days_anywhere_writes_nothing_and_asks_for_them(tmp_path):
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    with pytest.raises(InvalidProductError) as error:
        service.open_stock(9, 400)
    assert error.value.problems == [
        "product 9 'Piselli' has no days after opening in Grocy: pass --days-after-open N, the days the label gives"
    ]
    assert client.writes == []


@pytest.mark.parametrize(
    "product_id, grams, days, problem",
    [
        (9, 0, 2, "grams must be above 0, got 0"),
        (9, float("nan"), 2, "grams must be above 0, got nan"),
        (9, 100, 0, "days after opening must be 1 or more, got 0"),
        (9, 300, 2, "product 9 'Piselli' has 200 g closed in Grocy (400 g in stock, 200 g already open), not 300"),
        (99, 100, 2, "no product with id 99"),
    ],
)
def test_open_stock_rejects_invalid_input_without_writing(tmp_path, product_id, grams, days, problem):
    client = peas_pantry(stock=[{**PEAS_STOCK[0], "amount_opened": 200}])
    service, _ = stock_service(client, tmp_path)
    with pytest.raises(InvalidProductError) as error:
        service.open_stock(product_id, grams, days_after_open=days)
    assert error.value.problems == [problem]
    assert client.writes == []


def test_open_stock_rejects_a_printed_date_for_a_product_that_keeps_a_quantity(tmp_path):
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    with pytest.raises(InvalidProductError) as error:
        service.open_stock(9, 400, days_after_open=2, best_before=date(2026, 10, 25))
    assert error.value.problems == [
        "product 9 'Piselli' keeps a quantity: its printed date goes with 'grocy stock add', not with the opening"
    ]
    assert client.writes == []


def test_open_stock_of_an_always_home_product_adds_the_package_then_opens_it(tmp_path):
    # Skyr is always at home: Grocy holds no grams of it until a package is opened.
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(8, 400, days_after_open=2, best_before=date(2026, 10, 16))
    assert client.writes == [
        ("update_object", "products", 8, {DAYS_AFTER_OPEN: 2}),
        ("add_stock", 8, {"amount": 400, "best_before_date": "2026-10-16", "transaction_type": "purchase"}),
        ("open_stock", 8, {"amount": 400}),
    ]
    # The printed date is nearer than two days after the opening.
    assert (opened.opened_grams, opened.opened_best_before_date) == (400, date(2026, 10, 16))
    skyr = next(p for p in GrocyService(client).list_products() if p.id == 8)
    assert (skyr.grams, skyr.opened_grams, skyr.opened_on) == (None, 400, date(2026, 10, 15))


def test_open_stock_of_an_always_home_product_without_a_printed_date_keeps_the_days_after_opening(tmp_path):
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(8, 400, days_after_open=2)
    assert client.writes[1] == ("add_stock", 8, {"amount": 400, "best_before_date": "2999-12-31", "transaction_type": "purchase"})
    assert opened.opened_best_before_date == date(2026, 10, 17)


def test_open_stock_of_an_always_home_product_run_again_opens_the_grams_a_failed_opening_left_closed(tmp_path):
    # A first run added 400 g and failed before opening them: the rerun adds nothing more.
    client = peas_pantry(stock=[{"product_id": 8, "amount": 400, "amount_opened": 0, "best_before_date": "2999-12-31"}])
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(8, 400, days_after_open=2)
    assert client.writes[1:] == [("open_stock", 8, {"amount": 400})]
    assert opened.opened_grams == 400


def test_open_stock_of_an_always_home_product_with_a_package_open_adds_the_new_one(tmp_path):
    client = peas_pantry(stock=[{"product_id": 8, "amount": 250, "amount_opened": 250, "best_before_date": "2026-10-16"}])
    service, _ = stock_service(client, tmp_path)
    opened = service.open_stock(8, 400, days_after_open=2)
    assert client.writes[1:] == [
        ("add_stock", 8, {"amount": 400, "best_before_date": "2999-12-31", "transaction_type": "purchase"}),
        ("open_stock", 8, {"amount": 400}),
    ]
    assert opened.opened_grams == 650


def test_sync_after_an_opening_takes_the_diary_grams_off_the_opened_grams(tmp_path):
    # Opened 400 g, then a lunch of 150 g: the opened package has 250 g left, nothing closed is touched.
    diary = FakeDiary([meal("e-1", TODAY, "c3", 150, meal_slot="lunch")])
    client = peas_pantry(stock=[{**PEAS_STOCK[0], "amount": 800}])
    service, _ = stock_service(client, tmp_path, diary)
    service.open_stock(9, 400, days_after_open=2)
    service.sync(TODAY)
    assert client.writes[-1] == ("consume_stock", 9, {"amount": 150, "transaction_type": "consume", "spoiled": False})
    peas = next(p for p in GrocyService(client).list_products() if p.id == 9)
    assert (peas.grams, peas.opened_grams, peas.opened_best_before_date) == (650, 250, date(2026, 10, 17))


def test_sync_takes_off_the_open_package_of_an_always_home_product_from_its_opening_day(tmp_path):
    # Skyr opened on 2026-10-15: the 100 g of the day before came from an earlier, untracked package.
    diary = FakeDiary([meal("e-1", date(2026, 10, 14), "b2", 100), meal("e-2", TODAY, "b2", 150, meal_slot="lunch")])
    client = peas_pantry()
    service, consumed = stock_service(client, tmp_path, diary)
    service.open_stock(8, 400, days_after_open=2)
    assert service.sync(TODAY) == [
        Consumption(TODAY, "e-2", 8, "Skyr", grams=150, taken=150, left=250, open_package=True)
    ]
    assert consumed.entry_ids() == {"e-2"}
    skyr = next(p for p in GrocyService(client).list_products() if p.id == 8)
    assert (skyr.grams, skyr.opened_grams) == (None, 250)


def test_sync_of_an_always_home_package_finished_records_the_rest_as_eaten_from_the_next_one(tmp_path):
    # 400 g opened, 450 g logged: the package is finished and the last 50 g came from a new, untracked one.
    diary = FakeDiary([meal("e-1", TODAY, "b2", 300), meal("e-2", TODAY, "b2", 150, meal_slot="dinner")])
    client = peas_pantry()
    service, consumed = stock_service(client, tmp_path, diary)
    service.open_stock(8, 400, days_after_open=2)
    consumptions = service.sync(TODAY)
    assert [(c.taken, c.left, c.missing, c.open_package) for c in consumptions] == [(300, 100, 0, True), (100, 0, 50, True)]
    assert consumed.entry_ids() == {"e-1", "e-2"}
    assert next(p for p in GrocyService(client).list_products() if p.id == 8).opened_grams == 0


def test_set_stock_of_an_always_home_open_package_counts_it_and_records_its_entries(tmp_path):
    # Skyr opened today: the lunch is out of the package, the 100 g of the day before came from an earlier one.
    diary = FakeDiary([meal("e-1", date(2026, 10, 14), "b2", 100), meal("e-2", TODAY, "b2", 150, meal_slot="lunch")])
    client = peas_pantry()
    service, consumed = stock_service(client, tmp_path, diary)
    service.open_stock(8, 400, days_after_open=2)
    change = service.set_stock(8, 200, TODAY)
    assert client.writes[-1] == ("inventory_stock", 8, {"new_amount": 200, "best_before_date": "2999-12-31"})
    assert (change.grams, change.marked) == (200, 1)
    assert consumed.entry_ids() == {"e-2"}
    assert next(p for p in GrocyService(client).list_products() if p.id == 8).opened_grams == 200


def test_set_stock_to_zero_closes_the_open_package_of_an_always_home_product(tmp_path):
    # Thrown away: Grocy holds no grams of Skyr again, and the sync leaves it out.
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    service.open_stock(8, 400, days_after_open=2)
    service.set_stock(8, 0, TODAY)
    skyr = next(p for p in GrocyService(client).list_products() if p.id == 8)
    assert (skyr.opened_grams, skyr.opened_on) == (0, None)


def test_set_stock_of_an_always_home_product_rejects_more_than_its_open_package(tmp_path):
    client = peas_pantry()
    service, _ = stock_service(client, tmp_path)
    service.open_stock(8, 400, days_after_open=2)
    writes = list(client.writes)
    with pytest.raises(InvalidProductError) as error:
        service.set_stock(8, 500, TODAY)
    assert error.value.problems == [
        "product 8 'Skyr' is always at home: a count takes only its open package, 400 g, not 500"
    ]
    assert client.writes == writes


def test_set_stock_of_an_always_home_product_with_grams_left_closed_asks_to_open_them_first(tmp_path):
    client = peas_pantry(stock=[{"product_id": 8, "amount": 650, "amount_opened": 250, "best_before_date": "2026-10-16"}])
    service, _ = stock_service(client, tmp_path)
    with pytest.raises(InvalidProductError) as error:
        service.set_stock(8, 100, TODAY)
    assert error.value.problems == [
        "product 8 'Skyr' holds 400 g closed, left by an opening that failed: run 'pt grocy stock open 8 400' first"
    ]
    assert client.writes == []
