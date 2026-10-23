import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import diary as diary_cli
from personal_trainer.cli import grocy as grocy_cli
from personal_trainer.cli import yazio as yazio_cli
from personal_trainer.yazio.models import DailyGoals
from tests.test_cli import _subparsers


def test_parser_reads_log_command():
    args = build_parser().parse_args(["log", "--date", "2026-09-05", "--meal", "dinner", "--name", "Cena stimata", "--kcal", "900", "--protein", "60"])
    assert (args.command, args.day, args.meal, args.name, args.kcal, args.protein, args.carb) == (
        "log", date(2026, 9, 5), "dinner", "Cena stimata", 900.0, 60.0, None
    )



def test_parser_accepts_meals_command():
    args = build_parser().parse_args(["meals", "--from", "2026-09-23"])
    assert (args.command, args.start, args.meals_command) == ("meals", date(2026, 9, 23), None)
    assert (args.food, args.meal, args.sum) == (None, None, False)


def test_parser_reads_meals_filters():
    args = build_parser().parse_args(["meals", "--food", "pollo", "--meal", "lunch", "--sum", "--json"])
    assert (args.food, args.meal, args.sum, args.json) == ("pollo", "lunch", True, True)


APPLE_ID = "0b6f2c1e-5d3a-4e8b-9c7d-1a2b3c4d5e6f"
ALMOND_ID = "c08be6af-1111-4222-8333-944455556666"


def test_parser_reads_meals_slots_with_its_defaults():
    args = build_parser().parse_args(["meals", "slots"])
    assert (args.command, args.meals_command, args.days, args.exclude, args.json) == ("meals", "slots", 28, [], False)


def test_parser_reads_meals_slots_options():
    args = build_parser().parse_args(["meals", "slots", "--days", "14", "--exclude", APPLE_ID, ALMOND_ID, "--json"])
    assert (args.days, args.exclude, args.json) == (14, [APPLE_ID, ALMOND_ID], True)


def test_parser_rejects_a_meals_slots_exclude_that_is_not_a_yazio_id(capsys):
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(["meals", "slots", "--exclude", "mela"])
    assert raised.value.code == 2
    assert "'mela' is not a YAZIO id" in capsys.readouterr().err



def test_render_meals_prints_one_subtotal_line_per_meal():
    from personal_trainer.cli.diary import render_meals
    from personal_trainer.yazio.models import MealEntry

    day = date(2026, 9, 23)
    text = render_meals([
        MealEntry(day, "lunch", "Albume d'uovo", 250, "g", 125, 25, 2, 0, None, None, None, None, "e-1", "p-albume", "product"),
        MealEntry(day, "lunch", "Gnocchi di patate fresche", 200, "g", 332, 8, 70, 1, 3.2, 1.0, 0.2, 1.6, "e-2", "p-gnocchi", "product"),
        MealEntry(day, "dinner", "Petto di pollo crudo", 450, "g", 450, 105, 0, 4, None, None, None, None, "e-3", "p-pollo", "product"),
    ])
    assert text.splitlines() == [
        "2026-09-23 lunch  457 kcal  P 33  C 72  F 1",
        "    Albume d'uovo 250 g: 125 kcal  P 25  C 2  F 0  [product food_id p-albume entry_id e-1]",
        "    Gnocchi di patate fresche 200 g: 332 kcal  P 8  C 70  F 1  [product food_id p-gnocchi entry_id e-2]",
        "2026-09-23 dinner  450 kcal  P 105  C 0  F 4",
        "    Petto di pollo crudo 450 g: 450 kcal  P 105  C 0  F 4  [product food_id p-pollo entry_id e-3]",
    ]


def test_render_meals_marks_a_quick_entry_without_food_id():
    from personal_trainer.cli.diary import render_meals
    from personal_trainer.yazio.models import MealEntry

    quick = MealEntry(date(2026, 9, 23), "dinner", "Pasto non registrato (stima)", None, None, 650, 60, 0, 0, None, None, None, None, "e-9", None, "quick")
    assert render_meals([quick]).splitlines()[1] == "    Pasto non registrato (stima): 650 kcal  P 60  C 0  F 0  [quick food_id - entry_id e-9]"



def test_render_meals_handles_empty():
    from personal_trainer.cli.diary import render_meals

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
    service = FakeMealsService()
    service.entries = entries
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)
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
    from personal_trainer.cli.diary import run_goals

    service = FakeGoalsService()
    assert run_goals(build_parser().parse_args(["goals", "--date", "2026-10-09"]), service) == 0
    assert service.days == [date(2026, 10, 9)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["day", "kcal", "protein_g", "carb_g", "fat_g"]
    assert lines[2].split() == ["2026-10-09", "1850", "170", "166", "55"]



def test_run_goals_prints_json_as_one_object(capsys):
    import json

    from personal_trainer.cli.diary import run_goals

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



def test_goals_without_a_subcommand_reads_the_goals_of_today(monkeypatch, capsys):
    service = FakeGoalsService()
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)
    args = build_parser().parse_args(["goals"])
    assert args.goals_command is None
    assert args.handler(args) == 0
    assert service.days == [date.today()]



def test_a_goals_subcommand_gets_its_own_handler_and_leaves_the_read_as_it_is():
    import argparse

    parser = build_parser()
    goals = dict(_subparsers(parser))["goals"]
    goals_sub = next(a for a in goals._actions if isinstance(a, argparse._SubParsersAction))
    read_handler = parser.parse_args(["goals"]).handler

    def probe(args):
        return 0

    goals_sub.add_parser("probe").set_defaults(handler=probe)
    args = parser.parse_args(["goals", "probe"])
    assert (args.goals_command, args.handler) == ("probe", probe)
    args = parser.parse_args(["goals", "--date", "2026-10-09", "--json"])
    assert (args.goals_command, args.handler, args.day, args.json) == (None, read_handler, date(2026, 10, 9), True)



def test_goals_help_still_shows_its_example():
    goals = dict(_subparsers(build_parser()))["goals"]
    assert goals.format_help().rstrip().endswith("example:\n  pt goals --date 2026-10-09 --json")



def test_main_maps_yazio_auth_error_on_goals_to_exit_code_3(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.yazio.client import YazioAuthError

    def raise_auth_error():
        raise YazioAuthError("bad password")

    monkeypatch.setattr(yazio_cli, "_yazio_service", raise_auth_error)
    assert cli_module.main(["goals"]) == 3
    assert "Authentication failed" in capsys.readouterr().err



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

        self.error, self.deleted, self.previewed = error, [], []
        self.written = [WrittenEntry("lunch", "Riso basmati", 80, None, "entry-1"), WrittenEntry("snack", "Humus di ceci", None, 1.5, "entry-2")]

    def write_plan(self, plan, today, allow_filled=False):
        if self.error:
            raise self.error
        return self.written

    def preview_plan(self, plan, today, allow_filled=False):
        from personal_trainer.yazio.models import Macros, PlanPreview, SlotTotals

        if self.error:
            raise self.error
        self.previewed.append(allow_filled)
        return PlanPreview(
            date(2026, 10, 8),
            [SlotTotals("breakfast", "diary", 480, 32, 45, 18), SlotTotals("lunch", "plan", 620, 48, 60, 17)],
            day=Macros(1100, 80, 105, 35),
            goals=Macros(2100, 160, 210, None),
            left=Macros(1000, 80, 105, None),
        )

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
    from personal_trainer.cli.diary import run_diary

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



def test_parser_reads_foods_usual_with_its_defaults():
    args = build_parser().parse_args(["foods", "usual"])
    assert (args.command, args.foods_command, args.days, args.match, args.kind, args.json) == ("foods", "usual", 28, None, None, False)


@pytest.mark.parametrize("days", ["0", "-3", "tre"])
def test_parser_rejects_foods_usual_days_below_one(days, capsys):
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(["foods", "usual", "--days", days])
    assert raised.value.code == 2


def usual_food(name, kind, food_id, kcal_share):
    from personal_trainer.yazio.models import UsualFood

    return UsualFood(name, kind, 3, 150, "g", "100 g", 110.0, 23.1, 0.0, 1.3, ("lunch", "dinner"), date(2026, 10, 19), kcal_share, food_id)


class FakeUsualService:
    def __init__(self):
        self.calls = []
        self.foods = [usual_food("Petto di pollo", "product", "p-pollo", 20.0), usual_food("Torta di mele", "recipe", "r-torta", 9.5), usual_food("Pollo al curry", "recipe", "r-curry", 4.0)]

    def usual_foods(self, start, end, excluded_food_ids):
        self.calls.append((start, end, excluded_food_ids))
        return self.foods


SUPPLEMENTS_YAML = """
supplements:
  - name: Creatina monoidrato
    yazio_id: c014be63-dc1a-4f97-a31f-6c01b9145ff5
"""


def foods_usual_args(*extra):
    return build_parser().parse_args(["foods", "usual", *extra])


def test_run_foods_usual_reads_the_days_up_to_today_without_the_supplements(tmp_path, capsys):
    path = tmp_path / "plan_inputs.yaml"
    path.write_text(SUPPLEMENTS_YAML, encoding="utf-8")
    service = FakeUsualService()
    assert diary_cli.run_foods_usual(foods_usual_args(), service, date(2026, 10, 20), path) == 0
    assert service.calls == [(date(2026, 9, 23), date(2026, 10, 20), frozenset({"c014be63-dc1a-4f97-a31f-6c01b9145ff5"}))]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["name", "kind", "times", "typical_amount", "unit", "per", "kcal", "protein_g", "carb_g", "fat_g", "meals", "last_day", "kcal_share", "food_id"]
    assert "lunch, dinner" in lines[2]


def test_run_foods_usual_filters_by_text_and_kind_after_summing_up_the_period(tmp_path, capsys):
    path = tmp_path / "plan_inputs.yaml"
    path.write_text(SUPPLEMENTS_YAML, encoding="utf-8")
    service = FakeUsualService()
    assert diary_cli.run_foods_usual(foods_usual_args("--days", "7", "--match", "POLLO", "--kind", "recipe", "--json"), service, date(2026, 10, 20), path) == 0
    assert service.calls[0][:2] == (date(2026, 10, 14), date(2026, 10, 20))
    # The share stays the one of the whole period, not of the filtered foods.
    assert [(f["food_id"], f["kcal_share"], f["meals"]) for f in json.loads(capsys.readouterr().out)] == [("r-curry", 4.0, ["lunch", "dinner"])]


def test_run_foods_usual_without_plan_inputs_warns_and_leaves_nothing_out(tmp_path, capsys):
    service = FakeUsualService()
    assert diary_cli.run_foods_usual(foods_usual_args("--json"), service, date(2026, 10, 20), tmp_path / "plan_inputs.yaml") == 0
    assert service.calls[0][2] == frozenset()
    out, err = capsys.readouterr()
    assert len(json.loads(out)) == 3
    assert "plan_inputs.yaml not found" in err and "supplements are not left out" in err


def test_run_foods_usual_exits_2_on_an_invalid_plan_inputs_without_reading_the_diary(tmp_path, capsys):
    path = tmp_path / "plan_inputs.yaml"
    path.write_text("supplements: Creatina\n", encoding="utf-8")
    service = FakeUsualService()
    assert diary_cli.run_foods_usual(foods_usual_args(), service, date(2026, 10, 20), path) == 2
    assert service.calls == []
    assert "supplements must be a list of entries" in capsys.readouterr().err


def test_parser_reads_diary_write_dry_run(tmp_path):
    assert build_parser().parse_args(["diary", "write", *_with_plan_file(["PLAN", "--dry-run"], tmp_path)]).dry_run is True
    assert build_parser().parse_args(["diary", "write", *_with_plan_file(["PLAN"], tmp_path)]).dry_run is False


def test_run_diary_write_dry_run_prints_the_totals_and_writes_nothing(tmp_path, capsys):
    service = FakeDiaryService()
    assert _diary(["write", "PLAN", "--dry-run", "--allow-filled"], service, tmp_path) == 0
    assert service.previewed == [True]
    assert capsys.readouterr().out.splitlines() == [
        "Dry run for 2026-10-08, nothing written:",
        "meal       source  kcal  protein_g  carb_g  fat_g",
        "---------  ------  ----  ---------  ------  -----",
        "breakfast  diary   480   32         45      18   ",
        "lunch      plan    620   48         60      17   ",
        "day        -       1100  80         105     35   ",
        "goals      -       2100  160        210     -    ",
        "left       -       1000  80         105     -    ",
    ]


def test_run_diary_write_dry_run_json_is_one_object(tmp_path, capsys):
    assert _diary(["write", "PLAN", "--dry-run", "--json"], FakeDiaryService(), tmp_path) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["date"] == "2026-10-08"
    assert data["meals"][1] == {"meal": "lunch", "source": "plan", "kcal": 620, "protein_g": 48, "carb_g": 60, "fat_g": 17}
    assert (data["day"]["kcal"], data["goals"]["fat_g"], data["left"]) == (1100, None, {"kcal": 1000, "protein_g": 80, "carb_g": 105, "fat_g": None})


def test_run_diary_write_dry_run_exits_2_on_an_invalid_plan(tmp_path, capsys):
    from personal_trainer.yazio.service import InvalidPlanError

    service = FakeDiaryService(InvalidPlanError(["entry 1: lunch of 2026-10-08 already has entries; pass --allow-filled to add to it"]))
    assert _diary(["write", "PLAN", "--dry-run"], service, tmp_path) == 2
    assert "Nothing written" in capsys.readouterr().err


def test_main_diary_write_dry_run_does_not_run_the_grocy_sync(monkeypatch, tmp_path, capsys):
    sync = FakeSync()
    assert run_writing_cli(monkeypatch, tmp_path, ["diary", "write", "PLAN", "--dry-run"], FakeDiaryService(), sync) == 0
    assert sync.calls == []
    assert "Taken off Grocy" not in capsys.readouterr().out


def meal_entry(day, meal, name, amount, unit, kcal, food_id, kind="product"):
    from personal_trainer.yazio.models import MealEntry

    return MealEntry(date(2026, 10, day), meal, name, amount, unit, kcal, 10, 5, 2, None, None, None, None, f"e-{day}-{meal}", food_id, kind)


class FakeMealsService:
    def __init__(self):
        self.calls = []
        self.entries = [
            meal_entry(13, "breakfast", "Mandorle tostate salate", 20, "g", 122, ALMOND_ID),
            meal_entry(13, "lunch", "Petto di pollo", 200, "g", 220, APPLE_ID),
            meal_entry(14, "breakfast", "Mandorle tostate salate", 25, "g", 153, ALMOND_ID),
            meal_entry(14, "dinner", "Biscotti alle mandorle", 1, "portion", 210, "r-biscotti", kind="recipe"),
        ]

    def meal_entries(self, start, end):
        self.calls.append((start, end))
        return self.entries


def run_meals(*argv):
    service = FakeMealsService()
    assert diary_cli.run_meals(build_parser().parse_args(["meals", *argv]), service, date(2026, 10, 21)) == 0
    return service


def test_run_meals_keeps_the_entries_of_the_food_and_meal_given(capsys):
    service = run_meals("--from", "2026-10-13", "--food", "mandorle", "--meal", "breakfast", "--json")
    assert service.calls == [(date(2026, 10, 13), date(2026, 10, 21))]
    assert [(e["day"], e["entry_id"]) for e in json.loads(capsys.readouterr().out)] == [("2026-10-13", "e-13-breakfast"), ("2026-10-14", "e-14-breakfast")]


def test_run_meals_matches_a_yazio_id_on_food_id(capsys):
    run_meals("--food", ALMOND_ID)
    out = capsys.readouterr().out
    assert "Mandorle tostate salate 20 g" in out and "Biscotti" not in out and "pollo" not in out


def test_run_meals_sum_prints_the_totals_of_the_filtered_entries(capsys):
    run_meals("--from", "2026-10-13", "--food", ALMOND_ID, "--sum")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["count", "amount", "unit", "kcal", "protein_g", "carb_g", "fat_g"]
    assert lines[2].split() == ["2", "45", "g", "275", "20", "10", "4"]


def test_run_meals_sum_json_is_one_object(capsys):
    run_meals("--food", "mandorle", "--sum", "--json")
    assert json.loads(capsys.readouterr().out) == {"count": 3, "amount": None, "unit": None, "kcal": 485, "protein_g": 30, "carb_g": 15, "fat_g": 6}


class FakeSlotsService:
    def __init__(self):
        from personal_trainer.yazio.models import SlotMedian, SlotMedians

        self.calls = []
        self.medians = SlotMedians(
            complete_days=[date(2026, 10, 18), date(2026, 10, 20)],
            incomplete_days=[date(2026, 10, 19)],
            slots=[SlotMedian("breakfast", 420, 25, 50, 12, 0), SlotMedian("lunch", 610, 45, 60, 18, 0), SlotMedian("snack", 150, 15, 10, 5, 1), SlotMedian("dinner", 700, 55, 50, 22, 0)],
        )

    def slot_medians(self, start, end, excluded_food_ids):
        self.calls.append((start, end, excluded_food_ids))
        return self.medians


CREATINE_ID = "c014be63-dc1a-4f97-a31f-6c01b9145ff5"


def run_slots(tmp_path, *argv, plan_inputs=SUPPLEMENTS_YAML):
    path = tmp_path / "plan_inputs.yaml"
    if plan_inputs is not None:
        path.write_text(plan_inputs, encoding="utf-8")
    service = FakeSlotsService()
    code = diary_cli.run_meals_slots(build_parser().parse_args(["meals", "slots", *argv]), service, date(2026, 10, 21), path)
    return code, service


def test_run_meals_slots_reads_the_days_up_to_yesterday_without_the_excluded_foods_and_supplements(tmp_path, capsys):
    code, service = run_slots(tmp_path, "--exclude", APPLE_ID, ALMOND_ID)
    assert code == 0
    assert service.calls == [(date(2026, 9, 23), date(2026, 10, 20), frozenset({APPLE_ID, ALMOND_ID, CREATINE_ID}))]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["meal", "kcal", "protein_g", "carb_g", "fat_g", "empty_days"]
    assert lines[2].split() == ["breakfast", "420", "25", "50", "12", "0"]
    notes = "\n".join(lines[6:])
    assert "2 complete days from 2026-09-23 to 2026-10-20" in notes
    assert "incomplete logs left out: 2026-10-19" in notes
    assert APPLE_ID in notes and CREATINE_ID in notes


def test_run_meals_slots_json_is_one_object_with_the_days_and_the_excluded_ids(tmp_path, capsys):
    code, service = run_slots(tmp_path, "--days", "7", "--exclude", APPLE_ID, "--json")
    assert code == 0
    assert service.calls[0][:2] == (date(2026, 10, 14), date(2026, 10, 20))
    data = json.loads(capsys.readouterr().out)
    assert (data["start"], data["end"], data["complete_days"], data["incomplete_days"]) == ("2026-10-14", "2026-10-20", ["2026-10-18", "2026-10-20"], ["2026-10-19"])
    assert data["excluded"] == sorted([APPLE_ID, CREATINE_ID])
    assert data["slots"][2] == {"meal": "snack", "kcal": 150, "protein_g": 15, "carb_g": 10, "fat_g": 5, "empty_days": 1}


def test_run_meals_slots_without_plan_inputs_warns_and_leaves_out_only_the_excluded_ids(tmp_path, capsys):
    code, service = run_slots(tmp_path, "--exclude", APPLE_ID, plan_inputs=None)
    assert code == 0
    assert service.calls[0][2] == frozenset({APPLE_ID})
    assert "plan_inputs.yaml not found: supplements are not left out of the slot medians" in capsys.readouterr().err


def test_run_meals_slots_exits_2_on_an_invalid_plan_inputs_without_reading_the_diary(tmp_path, capsys):
    code, service = run_slots(tmp_path, plan_inputs="supplements: Creatina\n")
    assert (code, service.calls) == (2, [])
    assert "supplements must be a list of entries" in capsys.readouterr().err
