import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from personal_trainer.grocy.models import ConsumedEntry
from personal_trainer.grocy.repository import ConsumedRepository

SYNCED_AT = datetime(2026, 10, 15, 12, 30, tzinfo=timezone.utc)
SYRUP_BREAKFAST = ConsumedEntry("e-1", date(2026, 10, 15), 7, 9, SYNCED_AT)
SKYR_SNACK = ConsumedEntry("e-2", date(2026, 10, 15), 8, 150, SYNCED_AT)


def test_record_on_a_new_database_creates_the_table_and_stores_the_entries(tmp_path: Path):
    repo = ConsumedRepository(tmp_path / "db" / "personal_trainer.db")
    assert repo.entry_ids() == set()
    assert repo.record([SYRUP_BREAKFAST, SKYR_SNACK]) == 2
    assert repo.entry_ids() == {"e-1", "e-2"}


def test_record_ignores_an_entry_already_there(tmp_path: Path):
    repo = ConsumedRepository(tmp_path / "personal_trainer.db")
    repo.record([SYRUP_BREAKFAST])
    again = ConsumedEntry("e-1", date(2026, 10, 15), 7, 12, datetime(2026, 10, 16, tzinfo=timezone.utc))
    assert repo.record([again, SKYR_SNACK]) == 1
    assert repo.entry_ids() == {"e-1", "e-2"}


def test_product_ids_of_a_database_without_the_table_is_empty_and_creates_nothing(tmp_path):
    # A clone with tape measures but never a sync: the file exists, grocy_consumed does not.
    db = tmp_path / "personal_trainer.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE measurements (day TEXT)")
    assert ConsumedRepository(db).product_ids() == set()
    with closing(sqlite3.connect(db)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"measurements"}
