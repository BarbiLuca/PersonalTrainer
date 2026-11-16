"""Stand-in for ``python -m personal_trainer.cli`` inside an eval run.

It runs the real CLI of the exported commit (argparse, help texts, tables, error
handling) with every external service replaced by fixture data, so a run can never
reach YAZIO, Garmin, Grocy, Hevy or the network. Writes to those services fail the way
an unreachable service does (exit code 5). Invoked as
``fake_cli.py REPO_ROOT RESPONSES_JSON [CLI ARGS...]`` by the run's ``.venv/bin/python``.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import sys
from datetime import date, datetime
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Sequence


class FakeYazioService:
    """Read side of ``YazioService`` served from fixtures; any other call fails like YAZIO being down."""

    def __init__(self, data: dict[str, Any], error: type[Exception]) -> None:
        """@param data: Fixture responses. @param error: The ``YazioError`` class to raise."""
        self._data = data
        self._error = error

    def daily_intake(self, start: date, end: date) -> list[Any]:
        """@return: Fixture intake rows between ``start`` and ``end``, both included."""
        from personal_trainer.yazio.models import DailyIntake

        return [DailyIntake(**{**row, "day": date.fromisoformat(row["day"])}) for row in in_range(self._data["intake"], start, end)]

    def trainings(self, start: date, end: date) -> list[Any]:
        """@return: Fixture workouts between ``start`` and ``end``, both included."""
        from personal_trainer.yazio.models import Training

        return [
            Training(**{**row, "started_at": datetime.fromisoformat(row["started_at"])})
            for row in in_range(self._data["trainings"], start, end, key="started_at")
        ]

    def meal_entries(self, start: date, end: date) -> list[Any]:
        """@return: No food entries: the scenarios answer from ``intake``."""
        return []

    def usual_foods(self, start: date, end: date, excluded_food_ids: Any) -> list[Any]:
        """@return: No usual foods, as ``meal_entries`` has no entries."""
        return []

    def daily_goals(self, day: date) -> Any:
        """@return: The fixture goals, for any day."""
        from personal_trainer.yazio.models import DailyGoals

        return DailyGoals(day=day, **self._data["goals"])

    def __getattr__(self, name: str) -> Any:
        raise self._error(f"YAZIO is not reachable in this eval ({name})")


def in_range(rows: Sequence[dict[str, Any]], start: date, end: date, key: str = "day") -> list[dict[str, Any]]:
    """Keep the fixture rows whose date falls between ``start`` and ``end``, both included.

    @param rows: Fixture rows with an ISO date or datetime under ``key``.
    @param start: First day.
    @param end: Last day.
    @param key: Field holding the date.
    @return: The rows in range, in their order.
    """
    return [row for row in rows if start <= date.fromisoformat(row[key][:10]) <= end]


class FakeGarminService:
    """The ``GarminService`` methods ``trend`` reads, served from fixtures."""

    def __init__(self, data: dict[str, Any]) -> None:
        """@param data: Fixture responses."""
        self._data = data

    def user_profile(self) -> Any:
        """@return: The fixture profile."""
        from personal_trainer.garmin.models import UserProfile

        profile = self._data["profile"]
        return UserProfile(**{**profile, "birth_date": date.fromisoformat(profile["birth_date"])})

    def weigh_ins(self, start: date, end: date) -> list[Any]:
        """@return: Fixture weigh-ins between ``start`` and ``end``, both included."""
        from personal_trainer.garmin.models import WeighIn

        return [WeighIn(**{**row, "day": date.fromisoformat(row["day"])}) for row in in_range(self._data["weight"], start, end)]

    def activities(self, start: date, end: date) -> list[Any]:
        """@return: Fixture activities between ``start`` and ``end``, both included."""
        from personal_trainer.garmin.models import Activity

        return [
            Activity(**{**row, "started_at": datetime.fromisoformat(row["started_at"])})
            for row in in_range(self._data["activities"], start, end, key="started_at")
        ]


def _garmin_rows(data: dict[str, Any], command: str, start: date, end: date) -> list[Any]:
    garmin = FakeGarminService(data)
    if command == "weight":
        return garmin.weigh_ins(start, end)
    if command == "activities":
        return garmin.activities(start, end)
    if command == "login":
        print("Logged in.")
    return []


def cli_modules(cli: ModuleType) -> list[ModuleType]:
    """The modules of the exported CLI: one module up to LB-75, then a package with one module per data source.

    @param cli: The imported ``personal_trainer.cli``.
    @return: ``cli`` itself, plus every submodule but ``__main__`` (importing it would run the CLI).
    """
    if not hasattr(cli, "__path__"):
        return [cli]
    names = [info.name for info in pkgutil.iter_modules(cli.__path__) if not info.name.startswith("__")]
    return [cli, *(importlib.import_module(f"{cli.__name__}.{name}") for name in names)]


def install_fakes(cli: ModuleType, data: dict[str, Any], repo_root: Path, patch: Callable[[Any, str, Any], None] = setattr) -> None:
    """Replace every factory of an external service in the CLI modules with a fixture-backed fake.

    Each name is replaced in every module that holds it, so the fake is the one looked up at call time.

    @param cli: The imported ``personal_trainer.cli``.
    @param data: Fixture responses.
    @param repo_root: Root of the run's checkout, where the throwaway SQLite file goes.
    @param patch: How to set each attribute; tests pass ``monkeypatch.setattr`` to undo it.
    """
    from personal_trainer.config import ConfigError, YazioCardioSettings
    from personal_trainer.grocy.client import GrocyError
    from personal_trainer.yazio.client import YazioError

    def unreachable(service: str, error: type[Exception]) -> Any:
        def factory(*_args: Any, **_kwargs: Any) -> Any:
            raise error(f"{service} is not reachable in this eval")

        return factory

    fakes = {
        "_yazio_service": lambda: FakeYazioService(data, YazioError),
        "_run_garmin": lambda command, start, end: _garmin_rows(data, command, start, end),
        "_garmin_service": lambda: FakeGarminService(data),
        "_run_hevy": lambda start, end: [],
        "_run_technogym": lambda start, end: [],
        "_grocy_service": unreachable("Grocy", GrocyError),
        "_grocy_stock_service": unreachable("Grocy", GrocyError),
        "_grocy_importer": unreachable("Grocy", GrocyError),
        "load_easycoop_settings": unreachable("EasyCoop", ConfigError),
        # The default cardio types, not the YAZIO_CARDIO_TRAININGS of the machine running the eval.
        "load_yazio_cardio_settings": lambda: YazioCardioSettings.from_env({}),
        "load_database_path": lambda: repo_root / "personal_trainer.db",
        "run_research": lambda args, service, today: print("No new articles.") or 0,
        "_pubmed_service": lambda: None,
    }
    modules = cli_modules(cli)
    for name, fake in fakes.items():
        for module in modules:
            if hasattr(module, name):
                patch(module, name, fake)


def main(argv: Sequence[str]) -> int:
    """Run the exported commit's CLI on fixture data.

    @param argv: ``REPO_ROOT RESPONSES_JSON`` followed by the CLI arguments.
    @return: The CLI's exit code.
    @throws SystemExit: If the imported CLI is not the exported commit's.
    """
    repo_root, responses = Path(argv[0]).resolve(), Path(argv[1])
    # The shared .venv holds an editable install of the main clone: put the export first.
    sys.path.insert(0, str(repo_root))
    from personal_trainer import cli

    if not Path(cli.__file__).resolve().is_relative_to(repo_root):
        raise SystemExit(f"fake_cli: imported {cli.__file__}, not the CLI under {repo_root}")
    install_fakes(cli, json.loads(responses.read_text(encoding="utf-8")), repo_root)
    return cli.main(argv[2:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
