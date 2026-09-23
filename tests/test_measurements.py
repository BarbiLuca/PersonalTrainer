from datetime import date
from pathlib import Path

import pytest

from personal_trainer.measurements.models import InvalidMeasurementError, Measurement, parse_assignment
from personal_trainer.measurements.repository import MeasurementRepository

DAY = date(2026, 9, 21)


def test_parse_assignment_accepts_comma_decimal_and_uppercase_site():
    assert parse_assignment("waist=90,5", DAY) == Measurement(DAY, "waist", 90.5)


@pytest.mark.parametrize("token", ["waist", "waist=", "=98", "waist=abc", "ankle=20", "waist=5", "waist=300"])
def test_parse_assignment_rejects_bad_tokens(token):
    with pytest.raises(InvalidMeasurementError):
        parse_assignment(token, DAY)


def test_save_then_list_roundtrips_sorted(tmp_path: Path):
    repo = MeasurementRepository(tmp_path / "db" / "personal_trainer.db")
    repo.save([Measurement(DAY, "waist", 90), Measurement(DAY, "hips", 100), Measurement(date(2026, 9, 1), "waist", 100)])
    assert repo.list() == [
        Measurement(date(2026, 9, 1), "waist", 100),
        Measurement(DAY, "hips", 100),
        Measurement(DAY, "waist", 90),
    ]


def test_save_same_day_and_site_overwrites(tmp_path: Path):
    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    repo.save([Measurement(DAY, "waist", 90)])
    repo.save([Measurement(DAY, "waist", 89.5)])
    assert repo.list() == [Measurement(DAY, "waist", 89.5)]


def test_list_filters_by_date_range(tmp_path: Path):
    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    repo.save([Measurement(date(2026, 9, d), "waist", 100 - d) for d in (1, 10, 20)])
    assert [m.day for m in repo.list(start=date(2026, 9, 5), end=date(2026, 9, 15))] == [date(2026, 9, 10)]
