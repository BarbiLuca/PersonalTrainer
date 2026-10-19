import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import grocy as grocy_cli
from personal_trainer.cli import yazio as yazio_cli
from personal_trainer.config import YazioSearchSettings
from personal_trainer.yazio.models import DailyGoals, ProductCandidate
from tests.test_cli import _subparsers


def test_parser_reads_log_command():
    args = build_parser().parse_args(["log", "--date", "2026-09-05", "--meal", "dinner", "--name", "Cena stimata", "--kcal", "900", "--protein", "60"])
    assert (args.command, args.day, args.meal, args.name, args.kcal, args.protein, args.carb) == (
        "log", date(2026, 9, 5), "dinner", "Cena stimata", 900.0, 60.0, None
    )


def test_parser_accepts_meals_command():
    args = build_parser().parse_args(["meals", "--from", "2026-09-23"])
    assert (args.command, args.start) == ("meals", date(2026, 9, 23))


def test_render_meals_prints_one_subtotal_line_per_meal():
    from personal_trainer.cli.yazio import render_meals
    from personal_trainer.yazio.models import MealEntry

    day = date(2026, 9, 23)
    text = render_meals([
        MealEntry(day, "lunch", "Albume d'uovo", 250, "g", 125, 25, 2, 0, None, None, None, None, "e-1", "p-albume", "product"),
        MealEntry(day, "lunch", "Gnocchi di patate fresche", 200, "g", 332, 8, 70, 1, 3.2, 1.0, 0.2, 1.6, "e-2", "p-gnocchi", "product"),
        MealEntry(day, "dinner", "Petto di pollo crudo", 450, "g", 450, 105, 0, 4, None, None, None, None, "e-3", "p-pollo", "product"),
    ])
    assert text.splitlines() == [
        "2026-09-23 lunch  457 kcal  P 33  C 72  F 1",
        "    Albume d'uovo 250 g: 125 kcal  P 25  C 2  F 0",
        "    Gnocchi di patate fresche 200 g: 332 kcal  P 8  C 70  F 1",
        "2026-09-23 dinner  450 kcal  P 105  C 0  F 4",
        "    Petto di pollo crudo 450 g: 450 kcal  P 105  C 0  F 4",
    ]


def test_render_meals_handles_empty():
    from personal_trainer.cli.yazio import render_meals

    assert render_meals([]) == "(no data)"


def test_main_meals_json_carries_entry_ids_food_ids_kind_and_detail_nutrients(monkeypatch, capsys):
    import json

    import personal_trainer.cli as cli_module
    from personal_trainer.yazio.models import MealEntry

    day = date(2026, 9, 23)
    entries = [
        MealEntry(day, "lunch", "Petto di pollo crudo", 450, "g", 450, 105, 0, 4, None, 0.0, 1.4, 0.5, "e-1", "p-pollo", "product"),
        MealEntry(day, "dinner", "Pasto non registrato (stima)", None, None, 650, 60, 0, 0, None, None, None, None, "e-2", None, "quick"),
    ]
    monkeypatch.setattr(yazio_cli, "_run_yazio", lambda command, start, end: entries)
    assert cli_module.main(["meals", "--from", "2026-09-23", "--to", "2026-09-23", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(e["entry_id"], e["food_id"], e["kind"]) for e in data] == [("e-1", "p-pollo", "product"), ("e-2", None, "quick")]
    detail = ("fibre_g", "sugars_g", "saturated_fat_g", "salt_g")
    assert [tuple(e[key] for key in detail) for e in data] == [(None, 0.0, 1.4, 0.5), (None, None, None, None)]


def test_parser_reads_goals_command():
    args = build_parser().parse_args(["goals", "--date", "2026-10-09", "--json"])
    assert (args.command, args.day, args.json) == ("goals", date(2026, 10, 9), True)


def test_parser_goals_date_defaults_to_none():
    args = build_parser().parse_args(["goals"])
    assert (args.day, args.json) == (None, False)


class FakeGoalsService:
    def __init__(self):
        self.days = []

    def daily_goals(self, day):
        self.days.append(day)
        return DailyGoals(day, 1850, 170, 166, 55)


def test_run_goals_prints_the_four_goals_of_the_day(capsys):
    from personal_trainer.cli.yazio import run_goals

    service = FakeGoalsService()
    assert run_goals(build_parser().parse_args(["goals", "--date", "2026-10-09"]), service) == 0
    assert service.days == [date(2026, 10, 9)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["day", "kcal", "protein_g", "carb_g", "fat_g"]
    assert lines[2].split() == ["2026-10-09", "1850", "170", "166", "55"]


def test_run_goals_prints_json_as_one_object(capsys):
    import json

    from personal_trainer.cli.yazio import run_goals

    assert run_goals(build_parser().parse_args(["goals", "--date", "2026-10-09", "--json"]), FakeGoalsService()) == 0
    assert json.loads(capsys.readouterr().out) == {
        "day": "2026-10-09", "kcal": 1850, "protein_g": 170, "carb_g": 166, "fat_g": 55,
    }


def test_main_routes_goals_to_the_yazio_service(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakeGoalsService()
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)
    assert cli_module.main(["goals", "--date", "2026-10-09"]) == 0
    assert service.days == [date(2026, 10, 9)]


def test_main_maps_yazio_auth_error_on_goals_to_exit_code_3(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.yazio.client import YazioAuthError

    def raise_auth_error():
        raise YazioAuthError("bad password")

    monkeypatch.setattr(yazio_cli, "_yazio_service", raise_auth_error)
    assert cli_module.main(["goals"]) == 3
    assert "Authentication failed" in capsys.readouterr().err


SEARCH_SETTINGS = YazioSearchSettings(sex="male", countries="IT", locales="it_IT")


ZUCCHINE = ProductCandidate(
    name="Zucchine crude", brand=None, product_id="9d64035c-becf-11e6-920c-e0071b8a8723", language="it",
    verified=True, base_unit="g", kcal=17, protein_g=1.2, carb_g=3.1, fat_g=0.3,
)


class FakeProductSearchService:
    def __init__(self, candidates=(ZUCCHINE,)):
        self.candidates, self.calls = list(candidates), []

    def search_products(self, query, settings):
        self.calls.append((query, settings))
        return self.candidates


def test_yazio_search_help_shows_its_own_example():
    yazio = dict(_subparsers(build_parser()))["yazio"]
    search = dict(_subparsers(yazio))["search"]
    assert 'pt yazio search "zucchine"' in search.epilog


def test_run_yazio_search_prints_one_row_per_candidate(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    service = FakeProductSearchService()
    assert run_yazio_search(build_parser().parse_args(["yazio", "search", "zucchine"]), service, SEARCH_SETTINGS) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == [
        "name", "brand", "product_id", "language", "verified", "base_unit", "kcal", "protein_g", "carb_g", "fat_g",
    ]
    assert lines[2].split() == [
        "Zucchine", "crude", "-", "9d64035c-becf-11e6-920c-e0071b8a8723", "it", "True", "g", "17", "1.2", "3.1", "0.3",
    ]


def test_run_yazio_search_prints_json(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "zucchine", "--json"])
    assert run_yazio_search(args, FakeProductSearchService(), SEARCH_SETTINGS) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "name": "Zucchine crude", "brand": None, "product_id": "9d64035c-becf-11e6-920c-e0071b8a8723", "language": "it",
        "verified": True, "base_unit": "g", "kcal": 17, "protein_g": 1.2, "carb_g": 3.1, "fat_g": 0.3,
    }]


def test_run_yazio_search_prints_no_data_when_nothing_matches(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "xyzzy"])
    assert run_yazio_search(args, FakeProductSearchService(candidates=[]), SEARCH_SETTINGS) == 0
    assert capsys.readouterr().out.strip() == "(no data)"


def test_main_exits_2_on_a_blank_query_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    logins = []
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: logins.append(1))
    with pytest.raises(SystemExit) as exit_info:
        cli_module.main(["yazio", "search", "  "])
    assert exit_info.value.code == 2
    assert logins == []
    assert "query is empty" in capsys.readouterr().err


def test_main_routes_yazio_search_with_the_search_settings(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakeProductSearchService()
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)
    assert cli_module.main(["yazio", "search", "zucchine"]) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS)]


def test_main_exits_2_on_missing_search_settings_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError

    def missing_settings():
        raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")

    logins = []
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", missing_settings)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: logins.append(1))
    assert cli_module.main(["yazio", "search", "zucchine"]) == 2
    assert logins == []
    assert "YAZIO_SEARCH_SEX" in capsys.readouterr().err


def test_parser_reads_diary_write_plan_file_and_flags(tmp_path):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text('{"date": "2026-10-08", "entries": [{"meal": "lunch", "product": "p", "grams": 80}]}')
    args = build_parser().parse_args(["diary", "write", str(plan_file), "--allow-filled", "--json"])
    assert (args.command, args.diary_command, args.allow_filled, args.json) == ("diary", "write", True, True)
    assert args.plan == {"date": "2026-10-08", "entries": [{"meal": "lunch", "product": "p", "grams": 80}]}


def test_parser_diary_write_flags_default_to_off(tmp_path):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text('{"date": "2026-10-08", "entries": []}')
    args = build_parser().parse_args(["diary", "write", str(plan_file)])
    assert (args.allow_filled, args.json) == (False, False)


@pytest.mark.parametrize("content, message", [(None, "cannot read"), ("{not json", "not valid JSON"), ("[1, 2]", "must be a JSON object")])
def test_parser_rejects_an_unreadable_plan_file_with_exit_code_2(tmp_path, capsys, content, message):
    plan_file = tmp_path / "plan.json"
    if content is not None:
        plan_file.write_text(content)
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(["diary", "write", str(plan_file)])
    assert raised.value.code == 2
    assert message in capsys.readouterr().err


def test_parser_reads_diary_delete_ids():
    args = build_parser().parse_args(["diary", "delete", "id-1", "id-2"])
    assert (args.command, args.diary_command, args.entry_ids) == ("diary", "delete", ["id-1", "id-2"])


def test_parser_diary_delete_needs_at_least_one_id():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["diary", "delete"])


class FakeDiaryService:
    def __init__(self, error=None):
        from personal_trainer.yazio.models import WrittenEntry

        self.error, self.deleted = error, []
        self.written = [WrittenEntry("lunch", "Riso basmati", 80, None, "entry-1"), WrittenEntry("snack", "Humus di ceci", None, 1.5, "entry-2")]

    def write_plan(self, plan, today, allow_filled=False):
        if self.error:
            raise self.error
        return self.written

    def delete_entries(self, entry_ids):
        if self.error:
            raise self.error
        self.deleted.append(list(entry_ids))


def _with_plan_file(argv, tmp_path):
    """Replace the ``PLAN`` placeholder of ``argv`` with a plan file for 2026-10-08."""
    plan_file = tmp_path / "plan.json"
    plan_file.write_text('{"date": "2026-10-08", "entries": []}')
    return [str(plan_file) if a == "PLAN" else a for a in argv]


def _diary(argv, service, tmp_path):
    from personal_trainer.cli.yazio import run_diary

    return run_diary(build_parser().parse_args(["diary", *_with_plan_file(argv, tmp_path)]), service, date(2026, 10, 7))


def test_run_diary_write_prints_one_line_per_created_entry(tmp_path, capsys):
    assert _diary(["write", "PLAN"], FakeDiaryService(), tmp_path) == 0
    out = capsys.readouterr().out
    assert "lunch  Riso basmati   80     -         entry-1" in out
    assert "snack  Humus di ceci  -      1.5       entry-2" in out
    assert "Wrote 2 entries for 2026-10-08." in out


def test_run_diary_write_json_reports_the_entry_ids(tmp_path, capsys):
    import json

    assert _diary(["write", "PLAN", "--json"], FakeDiaryService(), tmp_path) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"meal": "lunch", "name": "Riso basmati", "grams": 80, "portions": None, "entry_id": "entry-1"},
        {"meal": "snack", "name": "Humus di ceci", "grams": None, "portions": 1.5, "entry_id": "entry-2"},
    ]


def test_run_diary_write_exits_2_listing_every_problem_of_an_invalid_plan(tmp_path, capsys):
    from personal_trainer.yazio.service import InvalidPlanError

    service = FakeDiaryService(InvalidPlanError(["entry 1: unknown meal 'brunch'", "entry 2: grams must be a number above 0"]))
    assert _diary(["write", "PLAN"], service, tmp_path) == 2
    err = capsys.readouterr().err
    assert "Nothing written" in err and "entry 1: unknown meal 'brunch'" in err and "entry 2: grams" in err


def test_run_diary_write_exits_5_and_prints_the_delete_command_for_leftover_ids(tmp_path, capsys):
    from personal_trainer.yazio.service import PlanWriteError

    assert _diary(["write", "PLAN"], FakeDiaryService(PlanWriteError("writing entry 3 failed", ["entry-1", "entry-2"])), tmp_path) == 5
    assert "Delete them by hand: pt diary delete entry-1 entry-2" in capsys.readouterr().err


def test_run_diary_delete_removes_every_given_id(tmp_path, capsys):
    service = FakeDiaryService()
    assert _diary(["delete", "entry-1", "entry-2"], service, tmp_path) == 0
    assert service.deleted == [["entry-1", "entry-2"]]
    assert "Deleted 2 entries (YAZIO does not report ids that were not in the diary)." in capsys.readouterr().out


def test_run_diary_delete_exits_2_listing_every_invalid_id(tmp_path, capsys):
    from personal_trainer.yazio.service import InvalidEntryIdsError

    service = FakeDiaryService(InvalidEntryIdsError(["'entry-1' is not a YAZIO id", "'abc' is not a YAZIO id"]))
    assert _diary(["delete", "entry-1", "abc"], service, tmp_path) == 2
    err = capsys.readouterr().err
    assert service.deleted == []
    assert "Nothing deleted" in err and "'entry-1' is not a YAZIO id" in err and "'abc' is not a YAZIO id" in err


class FakeSync:
    """Stands in for ``GrocyStockService`` after a diary write; ``diary`` is the reader it was built with."""

    def __init__(self, consumptions=(), error=None):
        self.consumptions, self.error = list(consumptions), error
        self.calls, self.diary = [], None

    def sync(self, today, dry_run=False):
        self.calls.append((today, dry_run))
        if self.error:
            raise self.error
        return self.consumptions


def run_writing_cli(monkeypatch, tmp_path, argv, diary_service, sync):
    """Run ``diary write`` or ``log`` through ``main`` with fake YAZIO and Grocy services.

    ``sync`` is a ``FakeSync``, or an exception the Grocy service factory raises.
    """
    import personal_trainer.cli as cli_module

    def stock_service(diary=None):
        if isinstance(sync, Exception):
            raise sync
        sync.diary = diary
        return sync

    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: diary_service)
    monkeypatch.setattr(grocy_cli, "_grocy_stock_service", stock_service)
    return cli_module.main(_with_plan_file(argv, tmp_path))


def test_main_diary_write_runs_the_grocy_sync_on_the_logged_in_diary(monkeypatch, capsys, tmp_path):
    from personal_trainer.grocy.models import Consumption

    diary = FakeDiaryService()
    sync = FakeSync([Consumption(date.today(), "e-1", 7, "Sciroppo Zero", 9, 9, 319)])
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN"], diary, sync) == 0
    assert sync.calls == [(date.today(), False)]
    # The sync reads the diary through the session that wrote it: no second YAZIO login.
    assert sync.diary() is diary
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "Wrote 2 entries for 2026-10-08.",
        "Taken off Grocy:",
        f"{date.today()}  product 7 'Sciroppo Zero': 9 g, 319 g left",
    ]


def test_main_diary_write_json_keeps_stdout_parseable_and_reports_the_sync_on_stderr(monkeypatch, capsys, tmp_path):
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN", "--json"], FakeDiaryService(), FakeSync()) == 0
    captured = capsys.readouterr()
    assert [e["entry_id"] for e in json.loads(captured.out)] == ["entry-1", "entry-2"]
    assert "Nothing to take off" in captured.err


@pytest.mark.parametrize(
    "error, code",
    [("invalid", 2), ("write", 5)],
)
def test_main_diary_write_that_fails_does_not_run_the_grocy_sync(monkeypatch, tmp_path, error, code):
    from personal_trainer.yazio.service import InvalidPlanError, PlanWriteError

    errors = {"invalid": InvalidPlanError(["entry 1: unknown meal 'brunch'"]), "write": PlanWriteError("entry 2 failed", [])}
    sync = FakeSync()
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN"], FakeDiaryService(errors[error]), sync) == code
    assert sync.calls == []


def test_main_diary_delete_does_not_run_the_grocy_sync(monkeypatch, tmp_path):
    sync = FakeSync()
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "delete", "entry-1"], FakeDiaryService(), sync) == 0
    assert sync.calls == []


def test_main_log_runs_the_grocy_sync(monkeypatch, capsys, tmp_path):
    class FakeLog:
        def log_quick_entry(self, day, meal, name, kcal, protein, carb, fat):
            return "entry-9"

    sync = FakeSync()
    argv = ["log", "--meal", "dinner", "--name", "Cena fuori (stima)", "--kcal", "900"]
    assert run_writing_cli(monkeypatch, tmp_path, argv, FakeLog(), sync) == 0
    assert sync.calls == [(date.today(), False)]
    assert capsys.readouterr().out.splitlines()[-1] == "Nothing to take off: no new diary entry of a counted pantry product."


@pytest.mark.parametrize(
    "failure",
    [
        "settings",
        "auth",
        "api",
        "network",
        "diary",
        "database",
    ],
)
def test_main_diary_write_keeps_exit_0_and_names_the_sync_command_when_the_grocy_sync_fails(monkeypatch, capsys, tmp_path, failure):
    import sqlite3

    import requests
    from personal_trainer.config import ConfigError
    from personal_trainer.grocy.client import GrocyApiError, GrocyAuthError
    from personal_trainer.yazio.client import YazioError

    sync = {
        "settings": ConfigError("GROCY_URL and GROCY_API_KEY must be set in .env"),
        "auth": FakeSync(error=GrocyAuthError("Grocy rejected the API key (HTTP 401)")),
        "api": FakeSync(error=GrocyApiError("Grocy API error (HTTP 500): boom")),
        "network": FakeSync(error=requests.ConnectionError("connection refused")),
        "diary": FakeSync(error=YazioError("diary read failed (HTTP 500)")),
        "database": FakeSync(error=sqlite3.OperationalError("database is locked")),
    }[failure]
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN"], FakeDiaryService(), sync) == 0
    captured = capsys.readouterr()
    assert "Wrote 2 entries for 2026-10-08." in captured.out
    assert "Diary written, but the Grocy sync failed" in captured.err
    assert "pt grocy sync" in captured.err


def test_main_diary_write_keeps_exit_0_and_names_the_recount_when_the_sync_cannot_record_an_entry(monkeypatch, capsys, tmp_path):
    from personal_trainer.grocy.stock import SyncRecordError

    sync = FakeSync(error=SyncRecordError("the next sync will take them off again, so recount it with 'pt grocy stock set 7 <grams at home>'"))
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN"], FakeDiaryService(), sync) == 0
    err = capsys.readouterr().err
    assert "pt grocy stock set 7" in err
    # Running the sync again would take the entry off twice.
    assert "Run 'pt grocy sync'" not in err
