from datetime import date

from personal_trainer.cli import build_parser
from personal_trainer.cli.common import render_table, resolve_range
from personal_trainer.garmin.models import WeighIn


def test_resolve_range_defaults_to_last_seven_days():
    assert resolve_range(None, None, date(2026, 9, 21)) == (date(2026, 9, 15), date(2026, 9, 21))


def test_resolve_range_keeps_explicit_bounds():
    assert resolve_range(date(2026, 9, 1), date(2026, 9, 3), date(2026, 9, 21)) == (date(2026, 9, 1), date(2026, 9, 3))


def test_render_table_aligns_columns_and_shows_dash_for_none():
    text = render_table([WeighIn(date(2026, 9, 20), 81.25, None, 18.5)])
    lines = text.splitlines()
    assert lines[0].split() == ["day", "weight_kg", "bmi", "body_fat_pct"]
    assert lines[2].split() == ["2026-09-20", "81.25", "-", "18.5"]


def test_render_table_handles_empty():
    assert render_table([]) == "(no data)"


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
