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
