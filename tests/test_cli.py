import json
from dataclasses import replace
from datetime import date, timedelta

import pytest

from personal_trainer.cli import build_parser, render_table, resolve_range
from personal_trainer.config import YazioSearchSettings
from personal_trainer.garmin.models import WeighIn
from personal_trainer.yazio.models import DailyGoals, ProductCandidate


def test_resolve_range_defaults_to_last_seven_days():
    assert resolve_range(None, None, date(2026, 9, 21)) == (date(2026, 9, 15), date(2026, 9, 21))


def test_resolve_range_keeps_explicit_bounds():
    assert resolve_range(date(2026, 9, 1), date(2026, 9, 3), date(2026, 9, 21)) == (date(2026, 9, 1), date(2026, 9, 3))


def test_parser_reads_iso_dates():
    args = build_parser().parse_args(["weight", "--from", "2026-09-01", "--to", "2026-09-02", "--json"])
    assert (args.command, args.start, args.end, args.json) == ("weight", date(2026, 9, 1), date(2026, 9, 2), True)


def test_render_table_aligns_columns_and_shows_dash_for_none():
    text = render_table([WeighIn(date(2026, 9, 20), 81.25, None, 18.5)])
    lines = text.splitlines()
    assert lines[0].split() == ["day", "weight_kg", "bmi", "body_fat_pct"]
    assert lines[2].split() == ["2026-09-20", "81.25", "-", "18.5"]


def test_render_table_handles_empty():
    assert render_table([]) == "(no data)"


def test_parser_reads_measure_add_tokens():
    args = build_parser().parse_args(["measure", "add", "waist=90", "hips=100", "--date", "2026-09-21"])
    assert (args.command, args.measure_command, args.readings, args.day) == (
        "measure", "add", ["waist=90", "hips=100"], date(2026, 9, 21)
    )


def test_run_measure_add_then_list(tmp_path, capsys):
    from personal_trainer.cli import run_measure
    from personal_trainer.measurements.repository import MeasurementRepository

    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    parser = build_parser()
    assert run_measure(parser.parse_args(["measure", "add", "waist=90", "--date", "2026-09-21"]), repo) == 0
    assert run_measure(parser.parse_args(["measure", "list"]), repo) == 0
    out = capsys.readouterr().out
    assert "Saved 1 reading(s) for 2026-09-21." in out
    assert "2026-09-21  waist  90.0" in out


def test_run_measure_add_rejects_unknown_site(tmp_path, capsys):
    from personal_trainer.cli import run_measure
    from personal_trainer.measurements.repository import MeasurementRepository

    repo = MeasurementRepository(tmp_path / "personal_trainer.db")
    assert run_measure(build_parser().parse_args(["measure", "add", "ankle=20"]), repo) == 2
    assert "unknown site" in capsys.readouterr().err
    assert repo.list() == []


def test_render_workouts_lists_sets_per_exercise():
    from datetime import datetime
    from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession

    s = WorkoutSession(datetime(2026, 9, 21, 18, 30), "Seduta 2", "P", 30, 150, [
        Exercise("Panca", "Manubri", "StrengthLoad", 14, [WorkSet(8, 17.5, None), WorkSet(8, 17.5, None)]),
        Exercise("Band", "Power band", "StrengthNoLoad", 4, [WorkSet(None, None, 30)]),
    ])
    from personal_trainer.cli import render_workouts
    lines = render_workouts([s]).splitlines()
    assert lines[0] == "2026-09-21 18:30  Seduta 2  30 min  150 kcal  volume 280 kg"
    assert lines[1] == "    Panca [Manubri]: 8x17.5kg, 8x17.5kg"
    assert lines[2] == "    Band [Power band]: 30s"


def test_render_workouts_shows_utc_start_in_local_time():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from personal_trainer.cli import render_workouts
    from personal_trainer.technogym.models import WorkoutSession

    # Hevy reports UTC: 12:04 UTC on a summer day is 14:04 in Italy (CEST, UTC+2).
    s = WorkoutSession(datetime(2026, 9, 23, 12, 4, tzinfo=timezone.utc), "Seduta A", "Hevy", 47, None, [])
    first = render_workouts([s], tz=ZoneInfo("Europe/Rome")).splitlines()[0]
    assert first.startswith("2026-09-23 14:04  Seduta A")


def test_parser_reads_log_command():
    args = build_parser().parse_args(["log", "--date", "2026-09-05", "--meal", "dinner", "--name", "Cena stimata", "--kcal", "900", "--protein", "60"])
    assert (args.command, args.day, args.meal, args.name, args.kcal, args.protein, args.carb) == (
        "log", date(2026, 9, 5), "dinner", "Cena stimata", 900.0, 60.0, None
    )


def test_parser_workouts_source_defaults_to_hevy():
    args = build_parser().parse_args(["workouts"])
    assert args.source == "hevy"


def test_parser_workouts_source_can_select_technogym():
    args = build_parser().parse_args(["workouts", "--source", "technogym"])
    assert args.source == "technogym"


def test_parser_rejects_unknown_workouts_source():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["workouts", "--source", "garmin"])


def test_main_routes_workouts_to_hevy_by_default(monkeypatch):
    import personal_trainer.cli as cli_module

    calls = []
    monkeypatch.setattr(cli_module, "_run_hevy", lambda start, end: calls.append(("hevy", start, end)) or [])
    monkeypatch.setattr(
        cli_module,
        "_run_technogym",
        lambda start, end: (_ for _ in ()).throw(AssertionError("technogym should not be called")),
    )
    assert cli_module.main(["workouts", "--from", "2026-09-01", "--to", "2026-09-02"]) == 0
    assert calls == [("hevy", date(2026, 9, 1), date(2026, 9, 2))]


def test_main_routes_workouts_to_technogym_when_source_flag_set(monkeypatch):
    import personal_trainer.cli as cli_module

    calls = []
    monkeypatch.setattr(
        cli_module,
        "_run_hevy",
        lambda start, end: (_ for _ in ()).throw(AssertionError("hevy should not be called")),
    )
    monkeypatch.setattr(cli_module, "_run_technogym", lambda start, end: calls.append(("technogym", start, end)) or [])
    assert cli_module.main(["workouts", "--source", "technogym", "--from", "2026-09-01", "--to", "2026-09-02"]) == 0
    assert calls == [("technogym", date(2026, 9, 1), date(2026, 9, 2))]


def test_main_maps_hevy_auth_error_to_exit_code_3(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.hevy.client import HevyAuthError

    def raise_auth_error(start, end):
        raise HevyAuthError("bad key")

    monkeypatch.setattr(cli_module, "_run_hevy", raise_auth_error)
    assert cli_module.main(["workouts"]) == 3
    assert "Authentication failed" in capsys.readouterr().err


def test_main_maps_hevy_api_error_to_exit_code_5(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.hevy.client import HevyApiError

    def raise_api_error(start, end):
        raise HevyApiError("Pro required (HTTP 403)")

    monkeypatch.setattr(cli_module, "_run_hevy", raise_api_error)
    assert cli_module.main(["workouts"]) == 5
    assert "Remote service error" in capsys.readouterr().err


def test_parser_accepts_meals_command():
    args = build_parser().parse_args(["meals", "--from", "2026-09-23"])
    assert (args.command, args.start) == ("meals", date(2026, 9, 23))


def test_render_meals_prints_one_subtotal_line_per_meal():
    from personal_trainer.cli import render_meals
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
    from personal_trainer.cli import render_meals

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
    monkeypatch.setattr(cli_module, "_run_yazio", lambda command, start, end: entries)
    assert cli_module.main(["meals", "--from", "2026-09-23", "--to", "2026-09-23", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(e["entry_id"], e["food_id"], e["kind"]) for e in data] == [("e-1", "p-pollo", "product"), ("e-2", None, "quick")]
    detail = ("fibre_g", "sugars_g", "saturated_fat_g", "salt_g")
    assert [tuple(e[key] for key in detail) for e in data] == [(None, 0.0, 1.4, 0.5), (None, None, None, None)]


def _subparsers(parser):
    import argparse

    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                yield name, sub
                yield from _subparsers(sub)


def test_every_command_has_description_example_and_option_help():
    import argparse

    for name, sub in _subparsers(build_parser()):
        assert sub.description, f"{name}: no description"
        if not any(isinstance(a, argparse._SubParsersAction) for a in sub._actions):
            assert sub.epilog and "example" in sub.epilog.lower(), f"{name}: no example"
        for action in sub._actions:
            assert action.help, f"{name} {action.option_strings or action.dest}: no help"


def test_help_states_default_date_range():
    import argparse

    meals = dict(_subparsers(build_parser()))["meals"]
    helps = {a.dest: a.help for a in meals._actions}
    assert "today" in helps["end"] and "7 days" in helps["start"]


def test_parser_reads_catalog_sync():
    args = build_parser().parse_args(["catalog", "sync"])
    assert (args.command, args.catalog_command) == ("catalog", "sync")


def test_parser_reads_catalog_sync_prices_only_and_defaults_to_the_full_sync():
    assert build_parser().parse_args(["catalog", "sync", "--prices-only"]).prices_only is True
    assert build_parser().parse_args(["catalog", "sync"]).prices_only is False


def test_parser_reads_catalog_reparse():
    args = build_parser().parse_args(["catalog", "reparse"])
    assert (args.command, args.catalog_command) == ("catalog", "reparse")


class FakeCatalogueService:
    def __init__(self, error=None):
        self.error = error

    def sync(self, on_category=None):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES
        from personal_trainer.easycoop.service import NutritionCoverage, SyncReport

        if self.error:
            raise self.error
        on_category(CATALOGUE_CATEGORIES[0], 623)
        return SyncReport(
            products=7950,
            listings=9565,
            synced_at=datetime(2026, 9, 26, 10, 30, tzinfo=timezone.utc),
            nutrition=NutritionCoverage(with_label=5800, parse_failures=120),
            attributes_missing=85,
        )

    def sync_prices(self, on_category=None):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES
        from personal_trainer.easycoop.service import PriceSyncReport

        if self.error:
            raise self.error
        on_category(CATALOGUE_CATEGORIES[6], 3423)
        return PriceSyncReport(
            updated=7900, not_listed=50, not_stored=12, synced_at=datetime(2026, 10, 9, 10, 15, tzinfo=timezone.utc)
        )

    def reparse_nutrition(self):
        from personal_trainer.easycoop.service import NutritionCoverage

        return NutritionCoverage(with_label=5800, parse_failures=120)


def test_run_catalog_sync_prints_progress_and_report(capsys):
    from personal_trainer.cli import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "sync"]), FakeCatalogueService()) == 0
    captured = capsys.readouterr()
    assert "Frutta e Verdura: 623 products" in captured.err
    assert "Catalogue synced: 7950 products read (9565 listings)" in captured.out
    assert "85 without attributes (the shop's server fails on them)" in captured.out
    assert "5800 with a nutrition label, 120 parse failures (kcal or protein missing)" in captured.out


def test_run_catalog_reparse_prints_the_nutrition_coverage(capsys):
    from personal_trainer.cli import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "reparse"]), FakeCatalogueService()) == 0
    out = capsys.readouterr().out
    assert "5800 products with a nutrition label, 120 parse failures (kcal or protein missing)" in out


def test_run_catalog_sync_reports_an_incomplete_sync_and_keeps_the_old_copy(capsys):
    from personal_trainer.cli import run_catalog
    from personal_trainer.easycoop.service import CatalogueIncompleteError

    service = FakeCatalogueService(CatalogueIncompleteError("Dispensa: read 3375 of 3376 products declared by the API"))
    assert run_catalog(build_parser().parse_args(["catalog", "sync"]), service) == 5
    err = capsys.readouterr().err
    assert "Dispensa: read 3375 of 3376" in err
    assert "previous copy is unchanged" in err


def test_run_catalog_sync_prices_only_prints_progress_and_report(capsys):
    from personal_trainer.cli import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), FakeCatalogueService()) == 0
    captured = capsys.readouterr()
    assert "Dispensa: 3423 products" in captured.err
    assert "Prices refreshed: 7900 products updated" in captured.out
    assert "50 no longer listed by the shop (old prices kept)" in captured.out
    assert "12 new on the shop (added by the next full sync)" in captured.out
    assert "at 2026-10-09 10:15." in captured.out


def test_run_catalog_sync_prices_only_reports_an_incomplete_sync_and_keeps_the_old_prices(capsys):
    from personal_trainer.cli import run_catalog
    from personal_trainer.easycoop.service import CatalogueIncompleteError

    service = FakeCatalogueService(CatalogueIncompleteError("Dispensa: read 3422 of 3423 products declared by the API"))
    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), service) == 5
    err = capsys.readouterr().err
    assert "Price sync aborted, the previous prices are unchanged. Dispensa: read 3422 of 3423" in err


def test_run_catalog_sync_prices_only_asks_for_a_full_sync_first(capsys):
    from personal_trainer.cli import run_catalog
    from personal_trainer.easycoop.service import CatalogueNotSyncedError

    service = FakeCatalogueService(CatalogueNotSyncedError("The local catalogue is empty: run 'catalog sync' first."))
    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), service) == 1
    assert "run 'catalog sync' first" in capsys.readouterr().err


def test_parser_reads_catalog_search_filters_and_sort():
    args = build_parser().parse_args([
        "catalog", "search", "yogurt greco", "--category", "Latte, Latticini, Uova",
        "--min-protein", "10", "--max-fat", "3", "--max-sugars", "5", "--sort", "protein-per-euro",
        "--include-out-of-stock", "--json",
    ])
    assert (args.catalog_command, args.text, args.category, args.sort, args.include_out_of_stock, args.json) == (
        "search", "yogurt greco", "Latte, Latticini, Uova", "protein-per-euro", True, True
    )
    assert (args.min_protein_g, args.max_fat_g, args.max_sugars_g, args.max_kcal) == (10, 3, 5, None)


class FakeSearchService:
    def __init__(self, synced=True):
        self.synced = synced
        self.queries = []

    def search(self, query):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.service import SearchResult, SearchRow

        self.queries.append(query)
        row = SearchRow(
            sku="7207113", name="Zymil Yogurt Alla Greca Zero Grassi 150 G", price=1.29, price_per_unit=8.6,
            unit="KG", promo_price=0.99, promo_price_per_unit=6.6, promo_to=date(2026, 10, 7), kcal=57.0,
            protein_g=10.0, carbs_g=4.0, sugars_g=4.0, fat_g=0.0, saturated_fat_g=0.0, fibre_g=0.0, salt_g=0.1,
            protein_per_euro=11.6, stock_status="IN_STOCK",
        )
        synced_at = datetime(2026, 9, 25, 21, 0, tzinfo=timezone.utc) if self.synced else None
        prices_synced_at = datetime(2026, 10, 9, 10, 15, tzinfo=timezone.utc) if self.synced else None
        excluded = 12 if query.minimums or query.maximums else None
        return SearchResult(
            rows=[row] if self.synced else [],
            excluded_without_nutrition=excluded,
            synced_at=synced_at,
            prices_synced_at=prices_synced_at,
        )


def _search(argv, service):
    from personal_trainer.cli import run_catalog

    return run_catalog(build_parser().parse_args(["catalog", "search", *argv]), service)


def test_run_catalog_search_builds_the_query_from_the_options(capsys):
    from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES

    service = FakeSearchService()
    assert _search(["greco", "--category", "latte, latticini, uova", "--min-protein", "10", "--max-fat", "3"], service) == 0

    [query] = service.queries
    assert query.text == "greco"
    assert query.category == next(c for c in CATALOGUE_CATEGORIES if c.name == "Latte, Latticini, Uova")
    assert (dict(query.minimums), dict(query.maximums)) == ({"protein_g": 10}, {"fat_g": 3})
    assert (query.sort, query.include_out_of_stock) == ("price", False)


def test_run_catalog_search_prints_the_sync_date_the_table_and_the_excluded_count(capsys):
    assert _search(["--min-protein", "10"], FakeSearchService()) == 0

    out = capsys.readouterr().out
    assert "Catalogue of the last full sync, 2026-09-25 21:00; prices as of 2026-10-09 10:15." in out
    assert "Zymil Yogurt Alla Greca Zero Grassi 150 G" in out
    assert "2026-10-07" in out
    assert "1 products found; 12 excluded because a filtered nutrient value is missing." in out


def test_run_catalog_search_without_nutrient_filters_does_not_mention_exclusions(capsys):
    assert _search([], FakeSearchService()) == 0

    out = capsys.readouterr().out
    assert "1 products found." in out
    assert "excluded" not in out


def test_run_catalog_search_prints_json_with_the_sync_date_and_the_excluded_count(capsys):
    import json

    assert _search(["--max-kcal", "100", "--json"], FakeSearchService()) == 0

    data = json.loads(capsys.readouterr().out)
    assert data["synced_at"] == "2026-09-25T21:00:00+00:00"
    assert data["prices_synced_at"] == "2026-10-09T10:15:00+00:00"
    assert data["excluded_without_nutrition"] == 12
    assert data["products"][0]["sku"] == "7207113"
    assert data["products"][0]["promo_to"] == "2026-10-07"


def test_run_catalog_search_rejects_an_unknown_category(capsys):
    service = FakeSearchService()
    assert _search(["--category", "Enoteca e birreria"], service) == 2

    err = capsys.readouterr().err
    assert "Unknown category 'Enoteca e birreria'" in err
    assert "Sport & Proteico" in err
    assert service.queries == []


def test_run_catalog_search_asks_for_a_sync_when_the_catalogue_is_empty(capsys):
    assert _search([], FakeSearchService(synced=False)) == 1

    assert "catalog sync" in capsys.readouterr().err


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
    from personal_trainer.cli import run_goals

    service = FakeGoalsService()
    assert run_goals(build_parser().parse_args(["goals", "--date", "2026-10-09"]), service) == 0
    assert service.days == [date(2026, 10, 9)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["day", "kcal", "protein_g", "carb_g", "fat_g"]
    assert lines[2].split() == ["2026-10-09", "1850", "170", "166", "55"]


def test_run_goals_prints_json_as_one_object(capsys):
    import json

    from personal_trainer.cli import run_goals

    assert run_goals(build_parser().parse_args(["goals", "--date", "2026-10-09", "--json"]), FakeGoalsService()) == 0
    assert json.loads(capsys.readouterr().out) == {
        "day": "2026-10-09", "kcal": 1850, "protein_g": 170, "carb_g": 166, "fat_g": 55,
    }


def test_main_routes_goals_to_the_yazio_service(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakeGoalsService()
    monkeypatch.setattr(cli_module, "_yazio_service", lambda: service)
    assert cli_module.main(["goals", "--date", "2026-10-09"]) == 0
    assert service.days == [date(2026, 10, 9)]


def test_main_maps_yazio_auth_error_on_goals_to_exit_code_3(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.yazio.client import YazioAuthError

    def raise_auth_error():
        raise YazioAuthError("bad password")

    monkeypatch.setattr(cli_module, "_yazio_service", raise_auth_error)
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
    from personal_trainer.cli import run_yazio_search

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
    from personal_trainer.cli import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "zucchine", "--json"])
    assert run_yazio_search(args, FakeProductSearchService(), SEARCH_SETTINGS) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "name": "Zucchine crude", "brand": None, "product_id": "9d64035c-becf-11e6-920c-e0071b8a8723", "language": "it",
        "verified": True, "base_unit": "g", "kcal": 17, "protein_g": 1.2, "carb_g": 3.1, "fat_g": 0.3,
    }]


def test_run_yazio_search_prints_no_data_when_nothing_matches(capsys):
    from personal_trainer.cli import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "xyzzy"])
    assert run_yazio_search(args, FakeProductSearchService(candidates=[]), SEARCH_SETTINGS) == 0
    assert capsys.readouterr().out.strip() == "(no data)"


def test_main_exits_2_on_a_blank_query_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    logins = []
    monkeypatch.setattr(cli_module, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(cli_module, "_yazio_service", lambda: logins.append(1))
    with pytest.raises(SystemExit) as exit_info:
        cli_module.main(["yazio", "search", "  "])
    assert exit_info.value.code == 2
    assert logins == []
    assert "query is empty" in capsys.readouterr().err


def test_main_routes_yazio_search_with_the_search_settings(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakeProductSearchService()
    monkeypatch.setattr(cli_module, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(cli_module, "_yazio_service", lambda: service)
    assert cli_module.main(["yazio", "search", "zucchine"]) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS)]


def test_main_exits_2_on_missing_search_settings_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError

    def missing_settings():
        raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")

    logins = []
    monkeypatch.setattr(cli_module, "load_yazio_search_settings", missing_settings)
    monkeypatch.setattr(cli_module, "_yazio_service", lambda: logins.append(1))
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
    from personal_trainer.cli import run_diary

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

    monkeypatch.setattr(cli_module, "_yazio_service", lambda: diary_service)
    monkeypatch.setattr(cli_module, "_grocy_stock_service", stock_service)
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


class FakePubMedService:
    def __init__(self, papers=(), error=None):
        from personal_trainer.pubmed.models import Paper

        self.papers = list(papers) or [
            Paper("42765482", "2026 Sep 21", "J Int Soc Sports Nutr", ("supplements",), "Creatine and resistance training."),
            Paper(
                "42744290",
                "2026 Sep 15",
                "Int J Sport Nutr Exerc Metab",
                ("carbs-cycling", "supplements"),
                "UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
            ),
        ]
        self.error = error
        self.calls = []

    def new_papers(self, since, until):
        self.calls.append((since, until))
        if self.error:
            raise self.error
        return self.papers


def test_parser_reads_research_new_with_since_required():
    args = build_parser().parse_args(["research", "new", "--since", "2026-09-01", "--json"])
    assert (args.command, args.research_command, args.since, args.until, args.json) == (
        "research",
        "new",
        date(2026, 9, 1),
        None,
        True,
    )
    with pytest.raises(SystemExit):
        build_parser().parse_args(["research", "new"])


def test_run_research_prints_one_header_line_and_the_title_per_article(capsys):
    from personal_trainer.cli import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-09-01", "--until", "2026-09-30"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert service.calls == [(date(2026, 9, 1), date(2026, 9, 30))]
    assert capsys.readouterr().out.splitlines() == [
        "42765482  2026 Sep 21  J Int Soc Sports Nutr  [supplements]",
        "    Creatine and resistance training.",
        "42744290  2026 Sep 15  Int J Sport Nutr Exerc Metab  [carbs-cycling, supplements]",
        "    UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
        "2 articles entered PubMed from 2026-09-01 to 2026-09-30.",
    ]


def test_run_research_until_defaults_to_today_and_json_lists_the_fields(capsys):
    import json

    from personal_trainer.cli import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01", "--json"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert service.calls == [(date(2026, 10, 1), date(2026, 10, 12))]
    assert json.loads(capsys.readouterr().out)[1] == {
        "pmid": "42744290",
        "published": "2026 Sep 15",
        "journal": "Int J Sport Nutr Exerc Metab",
        "areas": ["carbs-cycling", "supplements"],
        "title": "UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
    }


def test_run_research_without_articles_says_so(capsys):
    from personal_trainer.cli import run_research

    service = FakePubMedService()
    service.papers = []
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01", "--until", "2026-10-02"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert capsys.readouterr().out.splitlines() == ["0 articles entered PubMed from 2026-10-01 to 2026-10-02."]


def test_run_research_rejects_since_after_until_with_exit_code_2(capsys):
    from personal_trainer.cli import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-05", "--until", "2026-10-01"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 2
    assert service.calls == []
    assert "2026-10-05" in capsys.readouterr().err


@pytest.mark.parametrize("error_name", ["api", "too_many", "network"])
def test_run_research_maps_remote_failures_to_exit_code_5(error_name, capsys):
    import requests

    from personal_trainer.cli import run_research
    from personal_trainer.pubmed.client import PubMedApiError, PubMedError

    error = {
        "api": PubMedApiError("PubMed API error on esearch.fcgi (HTTP 502)"),
        "too_many": PubMedError("Area supplements matches 12000 articles"),
        "network": requests.ConnectionError("no route"),
    }[error_name]
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01"])

    assert run_research(args, FakePubMedService(error=error), today=date(2026, 10, 12)) == 5
    assert str(error) in capsys.readouterr().err


def test_main_routes_research_to_the_pubmed_service(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakePubMedService()
    monkeypatch.setattr(cli_module, "_pubmed_service", lambda: service)

    assert cli_module.main(["research", "new", "--since", "2026-09-01", "--until", "2026-09-30"]) == 0
    assert service.calls == [(date(2026, 9, 1), date(2026, 9, 30))]


class FakeGrocyService:
    """Records the product and recipe calls; ``error`` is raised by every method."""

    def __init__(self, result=None, error=None, products=(), recipes=()):
        self._result, self._error = result, error
        self._products = list(products)
        self._recipes = list(recipes)
        self.calls = []

    def setup(self):
        if self._error:
            raise self._error
        return self._result

    def list_products(self):
        return self._call("list", None) or self._products

    def add_product(self, product):
        return self._call("add", product) or 10

    def update_product(self, product_id, changes):
        self._call("update", product_id, changes)

    def delete_product(self, product_id):
        return self._call("delete", product_id) or "Skyr"

    def add_recipe(self, recipe):
        return self._call("add_recipe", recipe) or 2

    def list_recipes(self):
        return self._call("list_recipes") or self._recipes

    def _call(self, *call):
        self.calls.append(call)
        if self._error:
            raise self._error
        return None


def test_main_grocy_setup_lists_what_it_created_and_what_existed(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.models import SetupResult

    result = SetupResult(created=["userfield always_home"], existing=["unit g", "userfield yazio", "userfield yazio_id"])
    monkeypatch.setattr(cli_module, "_grocy_service", lambda: FakeGrocyService(result))
    assert cli_module.main(["grocy", "setup"]) == 0
    out = capsys.readouterr().out
    assert "Created: userfield always_home" in out
    assert "Already present: unit g, userfield yazio, userfield yazio_id" in out


def test_main_grocy_setup_says_nothing_was_created_on_a_configured_instance(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.models import SetupResult

    result = SetupResult(created=[], existing=["unit g", "userfield yazio"])
    monkeypatch.setattr(cli_module, "_grocy_service", lambda: FakeGrocyService(result))
    assert cli_module.main(["grocy", "setup"]) == 0
    assert "Nothing to create" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("error", "code", "message"),
    [
        ("config", 2, "Configuration error"),
        ("auth", 3, "Authentication failed"),
        ("api", 5, "Remote service error"),
    ],
)
def test_main_grocy_maps_errors_to_exit_codes(monkeypatch, capsys, error, code, message):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError
    from personal_trainer.grocy.client import GrocyApiError, GrocyAuthError

    errors = {
        "config": ConfigError("GROCY_URL and GROCY_API_KEY must be set in .env"),
        "auth": GrocyAuthError("Grocy rejected the API key (HTTP 401)"),
        "api": GrocyApiError("Grocy API error (HTTP 400): bad"),
    }

    def factory():
        if error == "config":
            raise errors[error]
        return FakeGrocyService(error=errors[error])

    monkeypatch.setattr(cli_module, "_grocy_service", factory)
    assert cli_module.main(["grocy", "setup"]) == code
    assert message in capsys.readouterr().err


def grocy_products():
    from personal_trainer.grocy.models import PantryProduct

    return [
        PantryProduct(
            7, "Sciroppo Zero", False, 683, date(2027, 3, 1), "Sciroppo Zero (Prozis)", "a1", "Dispensa", date(2026, 10, 13),
            "<p>355 g a bottiglia</p>", ("8001120722416",),
        ),
        PantryProduct(8, "Skyr", True, None, None, "Skyr (Milbona)", "b2", "Fridge", date(2026, 10, 13), None),
    ]


def run_grocy_cli(monkeypatch, argv, service):
    import personal_trainer.cli as cli_module

    monkeypatch.setattr(cli_module, "_grocy_service", lambda: service)
    return cli_module.main(argv)


def test_main_grocy_list_prints_one_row_per_product_without_the_description(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list"], FakeGrocyService(products=grocy_products())) == 0
    header, _, syrup, skyr = capsys.readouterr().out.splitlines()
    assert header.split() == ["id", "name", "always_home", "grams", "best_before_date", "yazio", "yazio_id", "location", "created_on"]
    assert syrup.split() == ["7", "Sciroppo", "Zero", "False", "683", "2027-03-01", "Sciroppo", "Zero", "(Prozis)", "a1", "Dispensa", "2026-10-13"]
    assert skyr.split() == ["8", "Skyr", "True", "-", "-", "Skyr", "(Milbona)", "b2", "Fridge", "2026-10-13"]


def test_main_grocy_list_json_has_the_table_fields_the_description_and_the_barcodes(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--json"], FakeGrocyService(products=grocy_products())) == 0
    assert json.loads(capsys.readouterr().out) == [
        {
            "id": 7,
            "name": "Sciroppo Zero",
            "always_home": False,
            "grams": 683,
            "best_before_date": "2027-03-01",
            "yazio": "Sciroppo Zero (Prozis)",
            "yazio_id": "a1",
            "location": "Dispensa",
            "created_on": "2026-10-13",
            "description": "<p>355 g a bottiglia</p>",
            "barcodes": ["8001120722416"],
        },
        {
            "id": 8,
            "name": "Skyr",
            "always_home": True,
            "grams": None,
            "best_before_date": None,
            "yazio": "Skyr (Milbona)",
            "yazio_id": "b2",
            "location": "Fridge",
            "created_on": "2026-10-13",
            "description": None,
            "barcodes": [],
        },
    ]


def test_main_grocy_product_add_passes_every_flag_and_prints_the_new_id(monkeypatch, capsys):
    from personal_trainer.grocy.models import NewProduct

    service = FakeGrocyService()
    argv = ["grocy", "product", "add", "Olio EVO", "--location", "Dispensa", "--yazio", "Olio (Coop)",
            "--yazio-id", "o1", "--always-home", "--note", "(P2, report 2026-10-12)"]
    assert run_grocy_cli(monkeypatch, argv, service) == 0
    assert service.calls == [
        ("add", NewProduct("Olio EVO", "Dispensa", "Olio (Coop)", "o1", True, "(P2, report 2026-10-12)"))
    ]
    assert "Created product 10 'Olio EVO'" in capsys.readouterr().out


def test_main_grocy_product_add_defaults_to_a_counted_product_without_mapping(monkeypatch):
    from personal_trainer.grocy.models import NewProduct

    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "product", "add", "Ceci", "--location", "Dispensa"], service) == 0
    assert service.calls == [("add", NewProduct("Ceci", "Dispensa"))]


def test_main_grocy_product_update_passes_only_the_given_fields(monkeypatch, capsys):
    from personal_trainer.grocy.models import ProductChanges

    service = FakeGrocyService()
    argv = ["grocy", "product", "update", "8", "--note", "", "--no-always-home"]
    assert run_grocy_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("update", 8, ProductChanges(note="", always_home=False))]
    assert "Updated product 8" in capsys.readouterr().out


def test_main_grocy_product_delete_prints_the_deleted_name(monkeypatch, capsys):
    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "product", "delete", "8"], service) == 0
    assert service.calls == [("delete", 8)]
    assert "Deleted product 8 'Skyr'" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "Ceci", "--location", "Cantina"],
        ["grocy", "product", "update", "99", "--note", "x"],
        ["grocy", "product", "delete", "99"],
    ],
)
def test_main_grocy_product_invalid_input_exits_2_with_the_problems(monkeypatch, capsys, argv):
    from personal_trainer.grocy.service import InvalidProductError

    error = InvalidProductError(["location 'Cantina' not found in Grocy; existing: Dispensa"])
    assert run_grocy_cli(monkeypatch, argv, FakeGrocyService(error=error)) == 2
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert "location 'Cantina' not found" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "Ceci"],
        ["grocy", "product", "delete", "skyr"],
        ["grocy", "product", "update", "eight", "--note", "x"],
    ],
)
def test_main_grocy_product_malformed_arguments_exit_2_before_calling_grocy(monkeypatch, argv):
    service = FakeGrocyService()
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_cli(monkeypatch, argv, service)
    assert exit_info.value.code == 2
    assert service.calls == []


class FakeEanService:
    """Records ``find_or_add_product`` calls and answers with ``result``, or raises ``error``."""

    def __init__(self, result=None, error=None):
        self._result, self._error = result, error
        self.calls = []

    def find_or_add_product(self, ean, location, name=None, always_home=False, note=None):
        self.calls.append((ean, location, name, always_home, note))
        if self._error:
            raise self._error
        return self._result


def run_ean_cli(monkeypatch, argv, service):
    import personal_trainer.cli as cli_module

    monkeypatch.setattr(cli_module, "_grocy_ean_service", lambda: service)
    monkeypatch.setattr(cli_module, "_grocy_service", lambda: pytest.fail("the EAN path must not use the plain Grocy service"))
    return cli_module.main(argv)


def chickpeas(yazio="ceci (Coop)", yazio_id="c9119336"):
    from personal_trainer.grocy.models import PantryProduct

    return PantryProduct(12, "ceci", False, 0, None, yazio, yazio_id, "Dispensa", date(2026, 10, 18), None, ("8001120722416",))


def test_main_grocy_product_add_ean_without_a_name_prints_the_created_product(monkeypatch, capsys):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome.CREATED, chickpeas()))
    argv = ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"]
    assert run_ean_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("8001120722416", "Dispensa", None, False, None)]
    message, header, _, row = capsys.readouterr().out.splitlines()
    assert message == "Created product 12 'ceci' with barcode 8001120722416, mapped to YAZIO 'ceci (Coop)'."
    assert header.split()[:2] == ["id", "name"]
    assert row.split() == ["12", "ceci", "False", "0", "-", "ceci", "(Coop)", "c9119336", "Dispensa", "2026-10-18"]


def test_main_grocy_product_add_ean_passes_the_name_and_the_options(monkeypatch):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome.CREATED, chickpeas()))
    argv = ["grocy", "product", "add", "Ceci", "--ean", "8001120722416", "--location", "Dispensa", "--always-home", "--note", "x"]
    assert run_ean_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("8001120722416", "Dispensa", "Ceci", True, "x")]


@pytest.mark.parametrize(
    "outcome, product, message",
    [
        ("created", chickpeas(None, None), "Created product 12 'ceci' with barcode 8001120722416, not found in YAZIO: "
         "map it with 'pt grocy product update 12 --yazio ... --yazio-id ...' once it is in the diary."),
        # The name is printed as Grocy stores it, capitals included.
        ("existing", replace(chickpeas(), name="Ceci Coop"), "Product 12 'Ceci Coop' already has barcode 8001120722416: nothing changed."),
        ("barcode_added", replace(chickpeas(), name="Ceci Coop"), "Product 12 'Ceci Coop' already has the YAZIO product of barcode "
         "8001120722416: added the barcode."),
    ],
)
def test_main_grocy_product_add_ean_says_what_it_did(monkeypatch, capsys, outcome, product, message):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome(outcome), product))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"], service) == 0
    assert capsys.readouterr().out.splitlines()[0] == message


def test_main_grocy_product_add_ean_invalid_input_exits_2_with_the_problems(monkeypatch, capsys):
    from personal_trainer.grocy.service import InvalidProductError

    service = FakeEanService(error=InvalidProductError(["EAN 8009999999999 is neither in YAZIO nor in the EasyCoop catalogue"]))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8009999999999", "--location", "Dispensa"], service) == 2
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert "neither in YAZIO nor in the EasyCoop catalogue" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "--ean", "8001120722416"],
        ["grocy", "product", "add", "--location", "Dispensa"],
        ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa", "--yazio", "ceci (Coop)"],
        ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa", "--yazio-id", "c9119336"],
    ],
)
def test_main_grocy_product_add_malformed_ean_arguments_exit_2_before_calling_any_service(monkeypatch, argv):
    service = FakeEanService()
    with pytest.raises(SystemExit) as exit_info:
        run_ean_cli(monkeypatch, argv, service)
    assert exit_info.value.code == 2
    assert service.calls == []



def test_main_grocy_product_add_ean_exits_5_when_the_catalogue_copy_cannot_be_read(monkeypatch, capsys):
    import sqlite3

    service = FakeEanService(error=sqlite3.OperationalError("database is locked"))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"], service) == 5
    assert "Nothing changed, the EasyCoop catalogue copy could not be read: database is locked" in capsys.readouterr().err


def test_main_grocy_product_add_ean_exits_2_on_missing_search_settings_before_grocy_or_yazio(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError

    def missing_settings():
        raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")

    calls = []
    monkeypatch.setattr(cli_module, "load_yazio_search_settings", missing_settings)
    monkeypatch.setattr(cli_module, "_grocy_service", lambda: calls.append("grocy"))
    monkeypatch.setattr(cli_module, "_yazio_service", lambda: calls.append("yazio"))
    assert cli_module.main(["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"]) == 2
    assert calls == []
    assert "YAZIO_SEARCH_SEX" in capsys.readouterr().err

RECIPE_FILE = {
    "name": "Piselli allo skyr",
    "base_servings": 2,
    "date": "2026-10-18",
    "source_url": None,
    "steps": ["Scalda i piselli.", "Unisci lo skyr."],
    "per_serving": {"kcal": 210, "protein_g": 18.5, "carbs_g": 20, "fat_g": 3},
    "ingredients": [{"product_id": 9, "grams": 280}, {"product_id": 8, "grams": 150.5}],
}


def test_main_grocy_recipe_add_passes_the_file_and_prints_the_new_id(monkeypatch, capsys, tmp_path):
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(RECIPE_FILE), encoding="utf-8")
    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service) == 0
    assert service.calls == [("add_recipe", RECIPE_FILE)]
    assert capsys.readouterr().out.strip() == "Created Grocy recipe 2 'Piselli allo skyr'."


def test_main_grocy_recipe_add_invalid_recipe_exits_2_with_the_problems(monkeypatch, capsys, tmp_path):
    from personal_trainer.grocy.service import InvalidRecipeError

    path = tmp_path / "recipe.json"
    path.write_text(json.dumps({**RECIPE_FILE, "ingredients": []}), encoding="utf-8")
    service = FakeGrocyService(error=InvalidRecipeError(["the recipe has no ingredients"]))
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Nothing written, invalid input:\n  the recipe has no ingredients" in captured.err


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "cannot read"), ("{not json", "is not valid JSON"), ("[1, 2]", "must be a JSON object")],
)
def test_main_grocy_recipe_add_unreadable_file_exits_2_before_calling_grocy(monkeypatch, capsys, tmp_path, content, message):
    path = tmp_path / "recipe.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    service = FakeGrocyService()
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service)
    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
    assert service.calls == []


def grocy_recipes():
    from personal_trainer.grocy.models import GrocyRecipe, RecipeLine

    return [
        GrocyRecipe(
            1,
            "Noodles di konjac",
            1,
            [RecipeLine(36, "Noodles di konjac Prozis", 400), RecipeLine(26, "Olio EVO", 3), RecipeLine(42, None, 1.5)],
            "Ricetta del 2026-10-17, per 1 porzione.\nATTENZIONE: non usare 'Consuma' su questa ricetta.",
        ),
        GrocyRecipe(2, "Piselli allo skyr", 2, [RecipeLine(9, "Piselli", 280)], None),
    ]


def test_main_grocy_recipe_list_prints_each_recipe_with_its_ingredients_and_description(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list"], FakeGrocyService(recipes=grocy_recipes())) == 0
    assert capsys.readouterr().out == (
        "1  Noodles di konjac  (1 serving)\n"
        "    400 g  Noodles di konjac Prozis (product 36)\n"
        "      3 g  Olio EVO (product 26)\n"
        "    1.5 g  deleted product (product 42)\n"
        "  Ricetta del 2026-10-17, per 1 porzione.\n"
        "  ATTENZIONE: non usare 'Consuma' su questa ricetta.\n"
        "\n"
        "2  Piselli allo skyr  (2 servings)\n"
        "    280 g  Piselli (product 9)\n"
    )


def test_main_grocy_recipe_list_json_has_the_same_fields(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list", "--json"], FakeGrocyService(recipes=grocy_recipes())) == 0
    assert json.loads(capsys.readouterr().out)[1] == {
        "id": 2,
        "name": "Piselli allo skyr",
        "base_servings": 2,
        "ingredients": [{"product_id": 9, "product": "Piselli", "grams": 280}],
        "description": None,
    }


def test_main_grocy_recipe_list_says_when_there_are_none(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list"], FakeGrocyService()) == 0
    assert capsys.readouterr().out.strip() == "No Grocy recipes."


def run_grocy_stock_cli(monkeypatch, tmp_path, argv, diary_entries=()):
    """Run ``grocy stock`` on the real stock service over the in-memory Grocy of the service tests."""
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.repository import ConsumedRepository
    from personal_trainer.grocy.service import GrocyService
    from personal_trainer.grocy.stock import GrocyStockService
    from tests.test_grocy_service import MAPPED, pantry
    from tests.test_grocy_stock import FakeDiary, SYRUP_STOCK

    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    service = GrocyStockService(client, GrocyService(client), consumed, lambda: FakeDiary(diary_entries), 7)
    monkeypatch.setattr(cli_module, "_grocy_stock_service", lambda: service)
    return cli_module.main(argv), client, consumed


def test_main_grocy_stock_add_prints_the_grams_now_in_stock(monkeypatch, capsys, tmp_path):
    argv = ["grocy", "stock", "add", "7", "355", "--best-before", "2027-04-30"]
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == [
        ("add_stock", 7, {"amount": 355, "best_before_date": "2027-04-30", "transaction_type": "purchase"})
    ]
    assert "Added 355 g to product 7 'Sciroppo Zero': 683 g in stock." in capsys.readouterr().out


def test_main_grocy_stock_set_prints_the_grams_and_the_entries_recorded(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    # Yesterday's breakfast was never synced: the count left it out too.
    entries = [meal("e-0", date.today() - timedelta(days=1), "a1", 9), meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "stock", "set", "7", "319"], entries)
    assert code == 0
    assert client.writes == [("inventory_stock", 7, {"new_amount": 319, "best_before_date": "2999-12-31"})]
    assert consumed.entry_ids() == {"e-0", "e-1"}
    out = capsys.readouterr().out
    assert "Product 7 'Sciroppo Zero' set to 319 g." in out
    assert f"2 diary entries up to {date.today()} recorded as already counted" in out


@pytest.mark.parametrize(
    "argv, problem",
    [
        (["grocy", "stock", "add", "7", "-5"], "grams must be above 0, got -5"),
        (["grocy", "stock", "set", "7", "-5"], "grams must be 0 or above, got -5"),
        (["grocy", "stock", "add", "99", "100"], "no product with id 99"),
        (["grocy", "stock", "set", "99", "100"], "no product with id 99"),
    ],
)
def test_main_grocy_stock_invalid_input_exits_2_without_writing(monkeypatch, capsys, tmp_path, argv, problem):
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert problem in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "stock", "add", "7", "100", "--best-before", "2027-02-30"],
        ["grocy", "stock", "set", "7", "100", "--best-before", "31/12/2027"],
        ["grocy", "stock", "add", "7", "tanti"],
        ["grocy", "stock", "set", "sciroppo", "100"],
    ],
)
def test_main_grocy_stock_malformed_arguments_exit_2_before_calling_grocy(monkeypatch, tmp_path, argv):
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert exit_info.value.code == 2


def test_main_grocy_stock_set_names_the_rerun_command_when_recording_fails(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.stock import StockRecordError

    class FailingStock:
        def set_stock(self, product_id, grams, today, best_before=None):
            raise StockRecordError("could not be recorded: run 'pt grocy stock set 7 319' again")

    monkeypatch.setattr(cli_module, "_grocy_stock_service", lambda: FailingStock())
    assert cli_module.main(["grocy", "stock", "set", "7", "319"]) == 5
    assert "pt grocy stock set 7 319" in capsys.readouterr().err


def test_main_grocy_sync_prints_one_line_per_consumption(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync"], entries)
    assert code == 0
    assert client.writes == [("consume_stock", 7, {"amount": 9, "transaction_type": "consume", "spoiled": False})]
    assert consumed.entry_ids() == {"e-1"}
    assert capsys.readouterr().out.splitlines() == [
        "Taken off Grocy:",
        f"{date.today()}  product 7 'Sciroppo Zero': 9 g, 319 g left",
    ]


def test_main_grocy_sync_flags_the_grams_missing_from_grocy(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 300), meal("e-2", date.today(), "a1", 40, meal_slot="snack")]
    code, _, _ = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync"], entries)
    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        f"{date.today()}  product 7 'Sciroppo Zero': 300 g, 28 g left",
        f"{date.today()}  product 7 'Sciroppo Zero': 40 g, 0 g left; only 28 g in Grocy, 12 g missing: recount it",
    ]


def test_main_grocy_sync_dry_run_writes_nothing_and_says_so(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync", "--dry-run"], entries)
    assert code == 0
    assert client.writes == []
    assert consumed.entry_ids() == set()
    assert capsys.readouterr().out.splitlines() == [
        "Dry run, nothing written. The sync would take off:",
        f"{date.today()}  product 7 'Sciroppo Zero': 9 g, 319 g left",
    ]


@pytest.mark.parametrize(
    "argv, message",
    [
        (["grocy", "sync"], "Nothing to take off: no new diary entry of a counted pantry product."),
        (["grocy", "sync", "--dry-run"], "Dry run, nothing written. Nothing to take off: no new diary entry of a counted pantry product."),
    ],
)
def test_main_grocy_sync_says_when_there_is_nothing_to_take_off(monkeypatch, capsys, tmp_path, argv, message):
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == []
    assert capsys.readouterr().out.strip() == message


def test_main_grocy_sync_exits_5_naming_the_recount_when_an_entry_cannot_be_recorded(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.stock import SyncRecordError

    class FailingSync:
        def sync(self, today, dry_run=False):
            raise SyncRecordError("the next sync will take them off again: 'pt grocy stock set 7 <grams at home>'")

    monkeypatch.setattr(cli_module, "_grocy_stock_service", lambda: FailingSync())
    assert cli_module.main(["grocy", "sync"]) == 5
    assert "pt grocy stock set 7" in capsys.readouterr().err


GROCY_IMPORT_PANTRY = """
pantry:
  - name: Olio EVO
    yazio: "OLIO EVO (Olio)"
    yazio_id: o1
  - name: Sciroppo Zero Prozis
    yazio: "Zero Choco Caramel Syrup (Prozis)"
    yazio_id: s1
    stock:
      packages: 2
      package_g: 355
      counted: 2026-10-13
      use_by: 2027-03-01
  - name: Piselli
    yazio: "Piselli (Bonduelle)"
    yazio_id: p1
    stock:
      packages: 1
      package_g: 140
      counted: 2026-10-13
  - name: skyr
"""


def run_grocy_import_cli(monkeypatch, tmp_path, argv, pantry_text=GROCY_IMPORT_PANTRY):
    """Run ``grocy import`` on the real importer over the in-memory Grocy of the service tests,
    a plan_inputs.yaml in ``tmp_path`` and the 13-15 October breakfasts of today's diary."""
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.importer import PantryImporter
    from personal_trainer.grocy.repository import ConsumedRepository
    from personal_trainer.grocy.service import GrocyService
    from tests.test_grocy_service import SKYR, pantry
    from tests.test_grocy_stock import FakeDiary, meal

    today = date.today()
    entries = [meal(f"e-{n}", today - timedelta(days=n), "s1", 9) for n in range(3)]
    entries.append(meal("e-p", today, "p1", 140))
    path = tmp_path / "plan_inputs.yaml"
    path.write_text(pantry_text.replace("2026-10-13", (today - timedelta(days=2)).isoformat()), encoding="utf-8")
    client = pantry(products=[SKYR], userfields={8: {"always_home": "1"}})
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    importer = PantryImporter(client, GrocyService(client), consumed, lambda: FakeDiary(entries))
    monkeypatch.setattr(cli_module, "_grocy_importer", lambda: importer)
    monkeypatch.setattr(cli_module, "PLAN_INPUTS_PATH", path)
    return cli_module.main(argv), client, consumed


def test_main_grocy_import_prints_one_line_per_entry_and_a_count(monkeypatch, capsys, tmp_path):
    code, client, consumed = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Dispensa"])
    assert code == 0
    assert [write[0] for write in client.writes].count("add_stock") == 1
    assert consumed.entry_ids() == {"e-0", "e-1", "e-2"}
    assert capsys.readouterr().out.splitlines() == [
        "Imported to Grocy, location 'Dispensa':",
        "created   product 9 'Olio EVO': always at home",
        "created   product 10 'Sciroppo Zero Prozis': 683 g, best before 2027-03-01, 3 diary entries recorded as counted",
        "empty     'Piselli': 0 g left, not imported",
        "existing  product 8 'skyr': already in Grocy, skipped",
        "4 pantry entries: 2 created, 0 stocked, 1 already in Grocy, 1 not imported (no grams left).",
    ]


def test_main_grocy_import_dry_run_writes_nothing_and_says_so(monkeypatch, capsys, tmp_path):
    argv = ["grocy", "import", "--dry-run", "--location", "Dispensa"]
    code, client, consumed = run_grocy_import_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == []
    assert consumed.entry_ids() == set()
    assert capsys.readouterr().out.splitlines()[:3] == [
        "Dry run, nothing written. The import would do, location 'Dispensa':",
        "created   'Olio EVO': always at home",
        "created   'Sciroppo Zero Prozis': 683 g, best before 2027-03-01, 3 diary entries recorded as counted",
    ]


def test_main_grocy_import_with_an_unknown_location_exits_2_without_writing(monkeypatch, capsys, tmp_path):
    code, client, _ = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Cantina"])
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing imported" in err
    assert "location 'Cantina' not found in Grocy; existing: Dispensa, Fridge" in err


def test_main_grocy_import_with_an_invalid_pantry_exits_2_without_writing(monkeypatch, capsys, tmp_path):
    text = "pantry:\n  - name: Ceci\n    yazio: Ceci (Coop)\n"
    code, client, _ = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Dispensa"], text)
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing imported" in err
    assert "pantry entry 1 'Ceci': yazio and yazio_id go together" in err


def test_main_grocy_import_requires_a_location(monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--dry-run"])
    assert exit_info.value.code == 2


def test_main_grocy_import_exits_5_naming_the_recount_when_the_entries_cannot_be_recorded(monkeypatch, capsys, tmp_path):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.importer import ImportRecordError

    class FailingImporter:
        def import_pantry(self, entries, location, today, dry_run=False):
            raise ImportRecordError("could not be recorded: run 'pt grocy stock set 10 683', then the import again")

    path = tmp_path / "plan_inputs.yaml"
    path.write_text(GROCY_IMPORT_PANTRY, encoding="utf-8")
    monkeypatch.setattr(cli_module, "_grocy_importer", lambda: FailingImporter())
    monkeypatch.setattr(cli_module, "PLAN_INPUTS_PATH", path)
    assert cli_module.main(["grocy", "import", "--location", "Dispensa"]) == 5
    assert "pt grocy stock set 10 683" in capsys.readouterr().err


def test_main_grocy_import_exits_5_when_grocy_consumed_cannot_be_read(monkeypatch, capsys, tmp_path):
    import sqlite3

    import personal_trainer.cli as cli_module

    class UnreadableImporter:
        def import_pantry(self, entries, location, today, dry_run=False):
            raise sqlite3.DatabaseError("file is not a database")

    path = tmp_path / "plan_inputs.yaml"
    path.write_text(GROCY_IMPORT_PANTRY, encoding="utf-8")
    monkeypatch.setattr(cli_module, "_grocy_importer", lambda: UnreadableImporter())
    monkeypatch.setattr(cli_module, "PLAN_INPUTS_PATH", path)
    assert cli_module.main(["grocy", "import", "--dry-run", "--location", "Dispensa"]) == 5
    assert "Nothing imported, grocy_consumed could not be read: file is not a database" in capsys.readouterr().err
