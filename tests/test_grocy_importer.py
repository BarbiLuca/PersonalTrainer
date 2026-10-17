import sqlite3
from datetime import date, datetime, timezone

import pytest

from personal_trainer.grocy.client import GrocyApiError
from personal_trainer.grocy.importer import ImportRecordError, PantryImporter
from personal_trainer.grocy.models import ConsumedEntry, ImportedEntry, ImportOutcome
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.grocy.stock import GrocyStockService
from personal_trainer.plan_inputs import read_pantry
from tests.test_grocy_service import CREATED, pantry
from tests.test_grocy_stock import FakeDiary, meal

# Products created by the import get the creation stamp of 2026-10-15 (FakeClient).
TODAY = date(2026, 10, 15)

OIL = """
  - name: Olio EVO
    yazio: "OLIO EVO (Olio Extravergine D'oliva)"
    yazio_id: o1
    note: Il prodotto più registrato del diario (P2, report 2026-10-12)
"""

SYRUP = """
  - name: Sciroppo Zero Prozis
    yazio: "Zero Choco Caramel Syrup (Prozis)"
    yazio_id: s1
    stock:
      packages: 2
      package_g: 355
      counted: 2026-10-13
      use_by: 2027-03-01
"""
# The 9 g breakfasts of 13-15 October: 2 x 355 - 3 x 9 = 683 g left on the 15th.
BREAKFASTS = [meal(f"e-{day}", date(2026, 10, day), "s1", 9) for day in (13, 14, 15)]

PEAS = """
  - name: Piselli Bonduelle
    yazio: "Piselli finissimi (Bonduelle)"
    yazio_id: p1
    stock:
      packages: 1.1
      package_g: 400
      counted: 2026-10-10
"""


def pantry_file(tmp_path, *entries):
    path = tmp_path / "plan_inputs.yaml"
    path.write_text("pantry:\n" + "".join(entries), encoding="utf-8")
    return read_pantry(path)


def importer(client, tmp_path, diary=None):
    diary = diary or FakeDiary()
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    return PantryImporter(client, GrocyService(client), consumed, lambda: diary), consumed


def test_import_creates_an_entry_without_stock_as_always_at_home_with_no_quantity(tmp_path):
    client = pantry(products=())
    diary = FakeDiary()
    service, consumed = importer(client, tmp_path, diary)
    result = service.import_pantry(pantry_file(tmp_path, OIL), "Dispensa", TODAY)
    assert client.writes == [
        (
            "create_object",
            "products",
            {
                "name": "Olio EVO", "location_id": 5, "qu_id_stock": 4, "qu_id_purchase": 4,
                "description": "Il prodotto più registrato del diario (P2, report 2026-10-12)",
            },
        ),
        (
            "set_userfields",
            "products",
            1,
            {"yazio": "OLIO EVO (Olio Extravergine D'oliva)", "yazio_id": "o1", "always_home": "1"},
        ),
    ]
    assert result == [
        ImportedEntry(
            name="Olio EVO", outcome=ImportOutcome.CREATED, product_id=1, always_home=True, grams=None,
            best_before=None, recorded=0,
        )
    ]
    # Nothing to count: no YAZIO login.
    assert diary.reads == []
    assert consumed.entry_ids() == set()


def test_import_loads_the_grams_left_by_the_count_with_the_use_by_date_and_records_the_entries_taken_off(tmp_path):
    client = pantry(products=())
    diary = FakeDiary(
        [
            meal("e-12", date(2026, 10, 12), "s1", 9),  # before the count: already left out of it
            *BREAKFASTS,
            meal("e-16", date(2026, 10, 16), "s1", 9),  # a plan written ahead: not eaten yet
            meal("e-r", date(2026, 10, 14), "s1", 30, kind="recipe"),  # recipes are never taken off
            meal("e-x", TODAY, "x9", 150),  # another product
        ]
    )
    service, consumed = importer(client, tmp_path, diary)
    result = service.import_pantry(pantry_file(tmp_path, SYRUP), "Dispensa", TODAY)
    assert client.writes[1:] == [
        (
            "set_userfields",
            "products",
            1,
            {"yazio": "Zero Choco Caramel Syrup (Prozis)", "yazio_id": "s1", "always_home": "0"},
        ),
        ("add_stock", 1, {"amount": 683, "best_before_date": "2027-03-01", "transaction_type": "purchase"}),
    ]
    assert result == [
        ImportedEntry(
            name="Sciroppo Zero Prozis", outcome=ImportOutcome.CREATED, product_id=1, always_home=False, grams=683,
            best_before=date(2027, 3, 1), recorded=3,
        )
    ]
    assert diary.reads == [(date(2026, 10, 13), TODAY)]
    assert consumed.entry_ids() == {"e-13", "e-14", "e-15"}


def test_import_of_a_stock_without_use_by_loads_the_never_expires_date(tmp_path):
    client = pantry(products=())
    service, _ = importer(client, tmp_path)
    result = service.import_pantry(pantry_file(tmp_path, PEAS), "Dispensa", TODAY)
    # 1.1 x 400 g, no float noise.
    assert client.writes[-1] == (
        "add_stock", 1, {"amount": 440, "best_before_date": "2999-12-31", "transaction_type": "purchase"}
    )
    assert (result[0].grams, result[0].best_before, result[0].recorded) == (440, None, 0)


@pytest.mark.parametrize("eaten, left", [(140, 0), (150, -10)])
def test_import_leaves_out_a_stock_with_no_grams_left(tmp_path, eaten, left):
    client = pantry(products=())
    diary = FakeDiary([meal("e-1", date(2026, 10, 12), "p1", eaten)])
    service, consumed = importer(client, tmp_path, diary)
    entries = pantry_file(tmp_path, PEAS.replace("1.1", "0.35"), OIL)
    result = service.import_pantry(entries, "Dispensa", TODAY)
    assert result[0] == ImportedEntry(
        name="Piselli Bonduelle", outcome=ImportOutcome.EMPTY, product_id=None, always_home=False, grams=left,
        best_before=None, recorded=0,
    )
    assert [write[2]["name"] for write in client.writes if write[0] == "create_object"] == ["Olio EVO"]
    assert consumed.entry_ids() == set()


def test_import_skips_a_product_already_in_grocy_whatever_the_case_of_its_name(tmp_path):
    client = pantry(
        products=[{"id": 3, "name": "OLIO evo", "description": None, "location_id": 5, "row_created_timestamp": CREATED}],
        userfields={3: {"always_home": "1"}},
    )
    diary = FakeDiary(BREAKFASTS)
    service, _ = importer(client, tmp_path, diary)
    result = service.import_pantry(pantry_file(tmp_path, OIL, SYRUP), "Dispensa", TODAY)
    assert result[0] == ImportedEntry(
        name="Olio EVO", outcome=ImportOutcome.EXISTING, product_id=3, always_home=True, grams=None,
        best_before=None, recorded=0,
    )
    assert [write[2]["name"] for write in client.writes if write[0] == "create_object"] == ["Sciroppo Zero Prozis"]


def test_import_run_again_after_a_failure_halfway_loads_the_product_created_without_grams(tmp_path):
    # The first run created the syrup, then Grocy refused the stock addition.
    client = pantry(products=(), fail_on={"add_stock"})
    diary = FakeDiary(BREAKFASTS)
    service, consumed = importer(client, tmp_path, diary)
    entries = pantry_file(tmp_path, SYRUP)
    with pytest.raises(GrocyApiError):
        service.import_pantry(entries, "Dispensa", TODAY)
    client.fail_on.clear()
    client.writes.clear()

    result = service.import_pantry(entries, "Dispensa", TODAY)
    assert client.writes == [
        ("add_stock", 1, {"amount": 683, "best_before_date": "2027-03-01", "transaction_type": "purchase"})
    ]
    assert result == [
        ImportedEntry(
            name="Sciroppo Zero Prozis", outcome=ImportOutcome.STOCKED, product_id=1, always_home=False, grams=683,
            best_before=date(2027, 3, 1), recorded=3,
        )
    ]
    assert consumed.entry_ids() == {"e-13", "e-14", "e-15"}


@pytest.mark.parametrize("stock, recorded", [([{"product_id": 1, "amount": 20}], set()), ([], {"e-0"})])
def test_import_run_again_leaves_a_product_with_grams_or_with_entries_taken_off(tmp_path, stock, recorded):
    # A product with grams, or one the sync already took entries off (now at 0 g), was
    # imported in full: its count is no longer the one in the file.
    client = pantry(
        products=[{"id": 1, "name": "Sciroppo Zero Prozis", "description": None, "location_id": 5, "row_created_timestamp": CREATED}],
        userfields={1: {"yazio": "Zero Choco Caramel Syrup (Prozis)", "yazio_id": "s1", "always_home": "0"}},
        stock=stock,
    )
    diary = FakeDiary(BREAKFASTS)
    service, consumed = importer(client, tmp_path, diary)
    consumed.record([ConsumedEntry(entry_id, TODAY, 1, 9, datetime.now(timezone.utc)) for entry_id in recorded])
    result = service.import_pantry(pantry_file(tmp_path, SYRUP), "Dispensa", TODAY)
    assert client.writes == []
    assert result[0].outcome == ImportOutcome.EXISTING
    assert diary.reads == []


def test_sync_right_after_the_import_takes_nothing_off(tmp_path):
    # The 15 October breakfast falls in the sync window and on the products' creation day:
    # only its grocy_consumed row keeps the sync from taking it off a second time.
    client = pantry(products=())
    diary = FakeDiary(BREAKFASTS)
    service, consumed = importer(client, tmp_path, diary)
    service.import_pantry(pantry_file(tmp_path, SYRUP, PEAS), "Dispensa", TODAY)
    sync = GrocyStockService(client, GrocyService(client), consumed, lambda: diary, 7)
    assert sync.sync(TODAY) == []


def test_import_of_a_count_taken_after_eating_records_the_entries_of_today_without_taking_them_off(tmp_path):
    # Counted on the 15th after breakfast, so the count leaves out the 15th: counted is the 16th.
    client = pantry(products=())
    diary = FakeDiary(BREAKFASTS)
    service, consumed = importer(client, tmp_path, diary)
    entries = pantry_file(tmp_path, SYRUP.replace("counted: 2026-10-13", "counted: 2026-10-16"))
    result = service.import_pantry(entries, "Dispensa", TODAY)
    assert (result[0].grams, result[0].recorded) == (710, 1)
    assert consumed.entry_ids() == {"e-15"}
    assert GrocyStockService(client, GrocyService(client), consumed, lambda: diary, 7).sync(TODAY) == []


def test_import_dry_run_computes_the_same_outcome_without_writing(tmp_path):
    client = pantry(products=())
    diary = FakeDiary(BREAKFASTS)
    service, consumed = importer(client, tmp_path, diary)
    result = service.import_pantry(pantry_file(tmp_path, OIL, SYRUP, PEAS), "Dispensa", TODAY, dry_run=True)
    assert client.writes == []
    assert consumed.entry_ids() == set()
    assert [(r.name, r.outcome, r.product_id, r.always_home, r.grams, r.best_before, r.recorded) for r in result] == [
        ("Olio EVO", ImportOutcome.CREATED, None, True, None, None, 0),
        ("Sciroppo Zero Prozis", ImportOutcome.CREATED, None, False, 683, date(2027, 3, 1), 3),
        ("Piselli Bonduelle", ImportOutcome.CREATED, None, False, 440, None, 0),
    ]


@pytest.mark.parametrize(
    "location, units, problem",
    [
        ("Cantina", None, "location 'Cantina' not found in Grocy; existing: Dispensa, Fridge"),
        ("Dispensa", [{"id": 2, "name": "Pezzo"}], "unit 'g' not found in Grocy: run 'pt grocy setup' first"),
    ],
)
def test_import_without_the_location_or_the_gram_unit_writes_nothing(tmp_path, location, units, problem):
    client = pantry(products=())
    if units is not None:
        client.objects["quantity_units"] = units
    diary = FakeDiary(BREAKFASTS)
    service, _ = importer(client, tmp_path, diary)
    with pytest.raises(InvalidProductError) as error:
        service.import_pantry(pantry_file(tmp_path, OIL, SYRUP), location, TODAY)
    assert error.value.problems == [problem]
    assert client.writes == []
    assert diary.reads == []


def test_import_names_the_recount_when_the_entries_cannot_be_recorded(tmp_path):
    class ReadOnlyRepository(ConsumedRepository):
        def record(self, entries):
            raise sqlite3.OperationalError("attempt to write a readonly database")

    client = pantry(products=())
    diary = FakeDiary(BREAKFASTS)
    service = PantryImporter(client, GrocyService(client), ReadOnlyRepository(tmp_path / "db"), lambda: diary)
    with pytest.raises(ImportRecordError) as error:
        service.import_pantry(pantry_file(tmp_path, SYRUP), "Dispensa", TODAY)
    assert "run 'pt grocy stock set 1 683', then the import again" in str(error.value)



def test_import_dry_run_of_a_run_stopped_halfway_leaves_the_database_untouched(tmp_path):
    # Telling a product created without grams from one the sync emptied reads
    # grocy_consumed: in a dry run that read must not create the file or its table.
    client = pantry(
        products=[{"id": 1, "name": "Sciroppo Zero Prozis", "description": None, "location_id": 5, "row_created_timestamp": CREATED}],
        userfields={1: {"yazio": "Zero Choco Caramel Syrup (Prozis)", "yazio_id": "s1", "always_home": "0"}},
    )
    db = tmp_path / "personal_trainer.db"
    service = PantryImporter(client, GrocyService(client), ConsumedRepository(db), lambda: FakeDiary(BREAKFASTS))
    result = service.import_pantry(pantry_file(tmp_path, SYRUP), "Dispensa", TODAY, dry_run=True)
    assert (result[0].outcome, result[0].product_id, result[0].grams) == (ImportOutcome.STOCKED, 1, 683)
    assert client.writes == []
    assert not db.exists()
