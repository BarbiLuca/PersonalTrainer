"""YAZIO diary commands: ``intake``, ``meals``, ``meals slots``, ``goals``, ``log``, ``diary write|delete``, ``foods usual``."""

from __future__ import annotations

import argparse
import functools
import sys
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path
from typing import Callable, Sequence, TextIO

from personal_trainer.cli import goals as goals_cli
from personal_trainer.cli import yazio
from personal_trainer.cli.common import (
    PROG,
    add_command,
    add_range_options,
    dump_json,
    positive_int,
    read_json_object,
    remote_errors_to_exit_codes,
    render_table,
    resolve_range,
    to_json,
)
from personal_trainer.plan_inputs import PLAN_INPUTS_PATH, InvalidPlanInputsError, read_supplement_ids
from personal_trainer.yazio.models import COMPLETE_DAY_MIN_KCAL, MealEntry, PlanFoodKind, PlanPreview
from personal_trainer.yazio.service import (
    MEAL_TIMES,
    InvalidEntryIdsError,
    InvalidPlanError,
    PlanWriteError,
    YazioService,
    invalid_id_problem,
    is_yazio_id,
    select_entries,
    sum_entries,
)

# The window of a usual food and of a slot median (GLOSSARY.md): the diary of the last 28 days.
USUAL_FOOD_DAYS = 28
SLOT_MEDIAN_DAYS = 28
FOOD_KINDS: tuple[PlanFoodKind, ...] = ("product", "recipe")

AfterDiaryWrite = Callable[[YazioService, date, TextIO | None], None]
"""Run after a diary write that succeeded: the diary service, today, the stream of its report (``None`` is stdout)."""


def add_commands(sub: argparse._SubParsersAction, after_write: AfterDiaryWrite) -> None:
    """Register the diary commands.

    @param sub: Subparsers of the root parser.
    @param after_write: Run after ``log`` and ``diary write`` succeed; ``main`` passes the Grocy sync.
    """
    intake = add_command(
        sub, "intake", "Daily calories and macros logged in the food diary (YAZIO).", "pt intake --from 2026-09-16 --to 2026-09-22"
    )
    add_range_options(intake)
    intake.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    intake.set_defaults(handler=remote_errors_to_exit_codes(_handle_intake))

    meals = add_command(
        sub,
        "meals",
        "Every food logged, grouped by day and meal with per-meal totals (YAZIO); each food line ends with "
        "its kind (product, recipe, quick), food_id and entry_id, as in --json. --food and --meal keep only "
        "the matching entries; --sum prints their totals instead of the entries. Subcommands: slots.",
        "pt meals --from 2026-09-23 --to 2026-09-23\n"
        '  pt meals --from 2026-10-13 --food "mandorle" --sum\n'
        "  pt meals slots --exclude <food_id of a fixed food>",
    )
    add_range_options(meals)
    meals.add_argument(
        "--food",
        metavar="ID|TEXT",
        help="Only the entries of this food: a YAZIO id matches food_id exactly, any other text the name, case ignored.",
    )
    meals.add_argument("--meal", choices=list(MEAL_TIMES), help="Only the entries of this meal slot.")
    meals.add_argument(
        "--sum",
        action="store_true",
        help="Print the totals of the entries instead: count, amount and unit (when they all share one "
        "unit), kcal and macros.",
    )
    meals.add_argument("--json", action="store_true", help="Print JSON instead of a table (with --sum one object).")
    meals.set_defaults(handler=remote_errors_to_exit_codes(_handle_meals))
    meals_sub = meals.add_subparsers(
        dest="meals_command", metavar="<subcommand>", help="Run 'pt meals slots --help' for its options."
    )
    slots = add_command(
        meals_sub,
        "slots",
        "The slot medians: for each meal slot, the median of its daily kcal, protein, carbs and fat over the "
        "complete days (1000 kcal or more, every entry counted) of the last --days days up to yesterday "
        "(today's diary is still open). A complete day with the slot empty counts 0. Quick entries stay in; "
        "the entries of the --exclude ids and of the supplements of plan_inputs.yaml (their yazio_id; "
        "without the file nothing is left out, with a warning) are left out of every slot, after the "
        "complete days are picked. The incomplete days are listed under the table.",
        "pt meals slots --exclude 0b6f2c1e-5d3a-4e8b-9c7d-1a2b3c4d5e6f --json",
    )
    slots.add_argument(
        "--days",
        type=positive_int,
        default=SLOT_MEDIAN_DAYS,
        help=f"Days of diary up to yesterday. Default: {SLOT_MEDIAN_DAYS}.",
    )
    slots.add_argument(
        "--exclude",
        nargs="+",
        default=[],
        type=yazio_id,
        metavar="FOOD_ID",
        help="food_id of the fixed foods to leave out (as 'meals --json' or 'foods usual' give them).",
    )
    slots.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of a table: one object with start, end, complete_days, incomplete_days, excluded, slots.",
    )
    slots.set_defaults(handler=remote_errors_to_exit_codes(_handle_meals_slots))

    goals = add_command(
        sub,
        "goals",
        "Daily kcal, protein, carb and fat goals set in the YAZIO app for one day. Subcommands: estimate, set.",
        "pt goals --date 2026-10-09 --json",
    )
    goals.add_argument("--date", dest="day", type=date.fromisoformat, help="Day to read the goals of (before 'set': the first day to write), YYYY-MM-DD. Default: today.")
    goals.add_argument("--json", action="store_true", help="Print a JSON object instead of a table.")
    goals.set_defaults(handler=remote_errors_to_exit_codes(_handle_goals))
    # Each subcommand registers here with its own handler, so none has to change the read above,
    # which still runs when no subcommand is given.
    goals_sub = goals.add_subparsers(
        dest="goals_command", metavar="<subcommand>", help="Optional. Without one, 'goals' reads the goals of --date."
    )
    goals_cli.add_commands(goals_sub)

    log = add_command(
        sub,
        "log",
        "Add an estimated meal to the YAZIO diary as a quick entry, then run 'grocy sync' (a sync failure "
        "prints what to run next and leaves the exit code at 0).",
        'pt log --date 2026-09-22 --meal dinner --name "Cena fuori (stima)" --kcal 900 --protein 50',
    )
    log.add_argument("--date", dest="day", type=date.fromisoformat, help="Day of the meal, YYYY-MM-DD. Default: today.")
    log.add_argument("--meal", choices=list(MEAL_TIMES), default="dinner", help="Diary slot. Default: dinner.")
    log.add_argument("--name", required=True, help="Label shown in the diary. Required.")
    log.add_argument("--kcal", type=float, required=True, help="Estimated energy in kcal. Required.")
    log.add_argument("--protein", type=float, help="Estimated protein in grams. Optional.")
    log.add_argument("--carb", type=float, help="Estimated carbohydrates in grams. Optional.")
    log.add_argument("--fat", type=float, help="Estimated fat in grams. Optional.")
    log.set_defaults(handler=remote_errors_to_exit_codes(functools.partial(_handle_log, after_write=after_write)))

    diary = add_command(sub, "diary", "Write a meal plan to the YAZIO diary, or delete entries. Subcommands: write, delete.")
    diary_sub = diary.add_subparsers(
        dest="diary_command", required=True, metavar="<subcommand>", help="Run 'pt diary <subcommand> --help' for its options."
    )
    diary_handler = remote_errors_to_exit_codes(functools.partial(_handle_diary, after_write=after_write))
    write = add_command(
        diary_sub,
        "write",
        "Write a day's plan of food-database products and recipes, all entries or none. Every entry is "
        "checked first (meal slot, date not in the past, grams or portions above 0, product or recipe id "
        "known to YAZIO, slot still empty); if a write fails halfway, the entries already written are deleted. "
        "After a successful write it runs 'grocy sync' (up to today, so a plan for a later day waits for its "
        "day); a sync failure prints what to run next and leaves the exit code of the write as it is. "
        "With --dry-run it runs the same checks, then prints the day's kcal and macros with the plan, per "
        "meal slot (rows 'diary' for the entries already there, 'plan' for the plan's), for the day, the "
        "YAZIO goals of the day and what they leave (negative: over the goal), and writes nothing.",
        "pt diary write plan.json [--dry-run]\n"
        '  with plan.json: {"date": "2026-10-08", "entries": [\n'
        '    {"meal": "lunch", "product": "<YAZIO product id>", "grams": 80},\n'
        '    {"meal": "snack", "recipe": "<YAZIO recipe id>", "grams": 120}]}',
    )
    write.add_argument(
        "plan",
        type=read_plan_file,
        metavar="PLAN",
        help=f"JSON file with 'date' (YYYY-MM-DD) and 'entries': each with 'meal' ({', '.join(MEAL_TIMES)}), "
        "'product' or 'recipe' (YAZIO id, as in the diary), and 'grams' or 'portions'. Products take grams; "
        "recipes logged with the cooked-weight method take cooked grams; recipes with real portions take portions.",
    )
    write.add_argument("--allow-filled", action="store_true", help="Also add to meal slots that already have entries that day.")
    write.add_argument(
        "--dry-run",
        action="store_true",
        help="Check the plan and print the day's totals with it against the YAZIO goals; write nothing, no Grocy sync.",
    )
    write.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of a table (with --dry-run one object: date, meals, day, goals, left); the sync report goes to stderr.",
    )
    write.set_defaults(handler=diary_handler)
    delete = add_command(
        diary_sub,
        "delete",
        "Delete diary entries by id, e.g. the ones 'diary write' printed.",
        "pt diary delete 5f0c2a9e-1b7d-4c3e-9a51-0d2e7f6b8c41",
    )
    delete.add_argument("entry_ids", nargs="+", metavar="ID", help="One or more entry ids.")
    delete.set_defaults(handler=diary_handler)

    foods = add_command(sub, "foods", "Foods of the YAZIO diary, summed up over a period. Subcommands: usual.")
    foods_sub = foods.add_subparsers(
        dest="foods_command", required=True, metavar="<subcommand>", help="Run 'pt foods usual --help' for its options."
    )
    usual = add_command(
        foods_sub,
        "usual",
        "The usual foods: every product and recipe of the diary of the last --days days up to today, one row "
        "each. Quick entries are left out, and so is every food whose id is the yazio_id of a supplement in "
        "plan_inputs.yaml (without the file nothing is left out, with a warning). Per food: times logged, "
        "typical_amount (the median amount, in unit), kcal and macros per 'per' (100 g, 100 ml or 1 portion) "
        "from its entry with the largest amount (per-entry values are rounded), the meal slots it was logged "
        "in, the last day, kcal_share (percent of the kcal of every entry of the period, quick entries "
        "included) and food_id, the id 'diary write' takes. Most logged first.",
        'pt foods usual\n  pt foods usual --match "pollo" --kind product --json',
    )
    usual.add_argument(
        "--days", type=positive_int, default=USUAL_FOOD_DAYS, help=f"Days of diary up to today. Default: {USUAL_FOOD_DAYS}."
    )
    usual.add_argument("--match", help="Only foods whose name contains this text, case ignored.")
    usual.add_argument("--kind", choices=FOOD_KINDS, help="Only products or only recipes.")
    usual.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    usual.set_defaults(handler=remote_errors_to_exit_codes(_handle_foods_usual))


def read_plan_file(path: str) -> dict[str, object]:
    """Load a ``diary write`` plan file; used as an argparse ``type``, so errors exit with code 2.

    @param path: Path of the JSON file.
    @return: The parsed top-level object.
    @throws argparse.ArgumentTypeError: Unreadable file, invalid JSON, or not a JSON object.
    """
    return read_json_object(path, "'date' and 'entries'")


def yazio_id(value: str) -> str:
    """Accept a YAZIO id; used as an argparse ``type``, so errors exit with code 2.

    @param value: The id as typed.
    @return: The id.
    @throws argparse.ArgumentTypeError: Not a UUID, the shape of every YAZIO id.
    """
    if not is_yazio_id(value):
        raise argparse.ArgumentTypeError(invalid_id_problem(value))
    return value


def _handle_intake(args: argparse.Namespace) -> int:
    start, end = resolve_range(args.start, args.end, date.today())
    rows = yazio._yazio_service().daily_intake(start, end)
    print(to_json(rows) if args.json else render_table(rows))
    return 0


def _handle_meals(args: argparse.Namespace) -> int:
    return run_meals(args, yazio._yazio_service(), date.today())


def _handle_meals_slots(args: argparse.Namespace) -> int:
    return run_meals_slots(args, yazio._yazio_service(), date.today(), PLAN_INPUTS_PATH)


def run_meals(args: argparse.Namespace, service: YazioService, today: date) -> int:
    """Handle ``meals``: print the diary entries of the range, filtered by ``--food`` and ``--meal``, or their ``--sum``.

    @param args: Parsed CLI arguments for the ``meals`` command.
    @param service: YAZIO service with a logged-in client.
    @param today: Reference day for the default range.
    @return: Process exit code.
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    start, end = resolve_range(args.start, args.end, today)
    entries = select_entries(service.meal_entries(start, end), food=args.food, meal=args.meal)
    if args.sum:
        total = sum_entries(entries)
        print(dump_json(asdict(total)) if args.json else render_table([total]))
    else:
        print(to_json(entries) if args.json else render_meals(entries))
    return 0


def run_meals_slots(args: argparse.Namespace, service: YazioService, today: date, plan_inputs: Path) -> int:
    """Handle ``meals slots``: print the slot medians of the last ``--days`` days up to yesterday.

    Yesterday, not today: today's diary is still open, and the meal being planned today is
    counted apart from the medians.

    @param args: Parsed CLI arguments for the ``meals slots`` command.
    @param service: YAZIO service with a logged-in client.
    @param today: The day the command runs; the period ends the day before.
    @param plan_inputs: The ``plan_inputs.yaml`` whose supplements are left out; a missing
        file leaves out only ``--exclude`` and prints a warning on stderr.
    @return: Process exit code: 0 on success, 2 on an invalid ``plan_inputs.yaml`` (the diary is not read).
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    supplements = _supplement_ids(plan_inputs, "slot medians")
    if supplements is None:
        return 2
    excluded = supplements | frozenset(args.exclude)
    end = today - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)
    medians = service.slot_medians(start, end, excluded)
    if args.json:
        print(dump_json({"start": start, "end": end, **asdict(medians), "excluded": sorted(excluded)}))
        return 0
    print(render_table(medians.slots))
    print()
    print(
        f"- Medians over {len(medians.complete_days)} complete days from {start} to {end} "
        f"({COMPLETE_DAY_MIN_KCAL} kcal or more); incomplete logs left out: "
        f"{', '.join(map(str, medians.incomplete_days)) or 'none'}. Days with nothing logged are left out too."
    )
    print(f"- Left out of every slot (--exclude and supplements): {', '.join(sorted(excluded)) or 'nothing'}.")
    return 0


def _supplement_ids(plan_inputs: Path, purpose: str) -> frozenset[str] | None:
    """The YAZIO ids of the supplements of ``plan_inputs.yaml``, left out of ``purpose``.

    @param plan_inputs: Path of ``plan_inputs.yaml``.
    @param purpose: What the supplements are left out of, for the messages, e.g. "usual foods".
    @return: The ids; empty, with a warning on stderr, when the file is missing; ``None``,
        with the problems on stderr, when it is invalid.
    """
    if not plan_inputs.exists():
        print(f"{plan_inputs.name} not found: supplements are not left out of the {purpose}.", file=sys.stderr)
        return frozenset()
    try:
        return read_supplement_ids(plan_inputs)
    except InvalidPlanInputsError as exc:
        print(f"Cannot leave out the supplements, {exc}", file=sys.stderr)
        return None


def _handle_goals(args: argparse.Namespace) -> int:
    return run_goals(args, yazio._yazio_service())


def _handle_log(args: argparse.Namespace, after_write: AfterDiaryWrite) -> int:
    service = yazio._yazio_service()
    code = run_log(args, service)
    if code == 0:
        after_write(service, date.today(), None)
    return code


def _handle_diary(args: argparse.Namespace, after_write: AfterDiaryWrite) -> int:
    service = yazio._yazio_service()
    code = run_diary(args, service, date.today())
    if code == 0 and args.diary_command == "write" and not args.dry_run:
        # JSON on stdout must stay parseable: the sync report goes to stderr then.
        after_write(service, date.today(), sys.stderr if args.json else None)
    return code


def _handle_foods_usual(args: argparse.Namespace) -> int:
    return run_foods_usual(args, yazio._yazio_service(), date.today(), PLAN_INPUTS_PATH)


def run_foods_usual(args: argparse.Namespace, service: YazioService, today: date, plan_inputs: Path) -> int:
    """Handle ``foods usual``: print the usual foods of the last ``--days`` days as a table or JSON.

    ``--match`` and ``--kind`` filter after the sum, so ``kcal_share`` stays the share of
    the whole period.

    @param args: Parsed CLI arguments for the ``foods usual`` command.
    @param service: YAZIO service with a logged-in client.
    @param today: Last day of the period.
    @param plan_inputs: The ``plan_inputs.yaml`` whose supplements are left out; a missing
        file leaves nothing out and prints a warning on stderr.
    @return: Process exit code: 0 on success, 2 on an invalid ``plan_inputs.yaml`` (the diary is not read).
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    excluded = _supplement_ids(plan_inputs, "usual foods")
    if excluded is None:
        return 2
    foods = service.usual_foods(today - timedelta(days=args.days - 1), today, excluded)
    match = args.match.casefold() if args.match else None
    foods = [f for f in foods if (match is None or match in f.name.casefold()) and args.kind in (None, f.kind)]
    print(to_json(foods) if args.json else render_table(foods))
    return 0


def run_goals(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``goals``: print the day's kcal and macro goals as a one-row table or a JSON object.

    @param args: Parsed CLI arguments for the ``goals`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code.
    """
    goals = service.daily_goals(args.day or date.today())
    print(dump_json(asdict(goals)) if args.json else render_table([goals]))
    return 0


def run_log(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``log``: write one quick entry and print its id.

    @param args: Parsed CLI arguments for the ``log`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code.
    """
    day = args.day or date.today()
    entry_id = service.log_quick_entry(day, args.meal, args.name, args.kcal, args.protein, args.carb, args.fat)
    print(f"Logged '{args.name}' ({args.kcal:g} kcal) on {day} as {args.meal}. Entry id: {entry_id}")
    return 0


def run_diary(args: argparse.Namespace, service: YazioService, today: date) -> int:
    """Handle ``diary write`` and ``diary delete``.

    @param args: Parsed CLI arguments for the ``diary`` command.
    @param service: YAZIO service with a logged-in client.
    @param today: Reference day; plans for earlier days are rejected.
    @return: Process exit code: 0 on success, 2 on an invalid plan (nothing written) or an
        invalid entry id (nothing deleted), 5 if a write failed (the entries still in the
        diary, if any, are printed). ``write --dry-run`` prints the plan preview and writes nothing.
    @throws YazioError: A read or a deletion failed; ``main`` maps it to exit code 5.
    """
    if args.diary_command == "delete":
        try:
            service.delete_entries(args.entry_ids)
        except InvalidEntryIdsError as exc:
            print(f"Nothing deleted, {exc}", file=sys.stderr)
            return 2
        # YAZIO answers 204 to unknown ids too, so a typo in an id goes unnoticed.
        print(f"Deleted {len(args.entry_ids)} entries (YAZIO does not report ids that were not in the diary).")
        return 0
    if args.dry_run:
        try:
            preview = service.preview_plan(args.plan, today, allow_filled=args.allow_filled)
        except InvalidPlanError as exc:
            print(f"Nothing written, {exc}", file=sys.stderr)
            return 2
        print(dump_json(asdict(preview)) if args.json else render_plan_preview(preview))
        return 0
    try:
        written = service.write_plan(args.plan, today, allow_filled=args.allow_filled)
    except InvalidPlanError as exc:
        print(f"Nothing written, {exc}", file=sys.stderr)
        return 2
    except PlanWriteError as exc:
        print(f"Plan not written: {exc}", file=sys.stderr)
        if exc.leftover_ids:
            print(f"Delete them by hand: {PROG} diary delete {' '.join(exc.leftover_ids)}", file=sys.stderr)
        return 5
    if args.json:
        print(to_json(written))
    else:
        print(render_table(written))
        print(f"Wrote {len(written)} entries for {args.plan['date']}.")
    return 0


@dataclass(frozen=True)
class _PreviewLine:
    """One line of the ``diary write --dry-run`` table."""

    meal: str
    source: str | None
    kcal: int | None
    protein_g: int | None
    carb_g: int | None
    fat_g: int | None


def render_plan_preview(preview: PlanPreview) -> str:
    """Format a plan preview as a table: one line per meal slot and source, then day, goals and left.

    @param preview: The preview ``YazioService.preview_plan`` returned.
    @return: A heading line and the table.
    """
    lines = [_PreviewLine(m.meal, m.source, m.kcal, m.protein_g, m.carb_g, m.fat_g) for m in preview.meals]
    for label, macros in (("day", preview.day), ("goals", preview.goals), ("left", preview.left)):
        lines.append(_PreviewLine(label, None, macros.kcal, macros.protein_g, macros.carb_g, macros.fat_g))
    return f"Dry run for {preview.date}, nothing written:\n{render_table(lines)}"


def render_meals(entries: Sequence[MealEntry]) -> str:
    """Format food entries as a subtotal line per day and meal plus one line per food.

    Subtotals add up the rounded values shown below them, so the lines always sum. Each
    food line ends with its kind, ``food_id`` (``-`` for a quick entry) and ``entry_id``,
    the ids ``diary write`` and ``diary delete`` take.

    @param entries: ``MealEntry`` instances, already ordered by day and meal.
    @return: Text, or a placeholder line when there are no entries.
    """
    if not entries:
        return "(no data)"
    out: list[str] = []
    for (day, meal), group in groupby(entries, key=lambda e: (e.day, e.meal)):
        items = list(group)
        total = lambda attr: sum(getattr(e, attr) for e in items)  # noqa: E731
        out.append(f"{day} {meal}  {_macros(total('kcal'), total('protein_g'), total('carb_g'), total('fat_g'))}")
        for e in items:
            amount = "" if e.amount is None else f" {e.amount:g} {e.unit or ''}".rstrip()
            ids = f"[{e.kind} food_id {e.food_id or '-'} entry_id {e.entry_id}]"
            out.append(f"    {e.name}{amount}: {_macros(e.kcal, e.protein_g, e.carb_g, e.fat_g)}  {ids}")
    return "\n".join(out)


def _macros(kcal: int, protein_g: int, carb_g: int, fat_g: int) -> str:
    return f"{kcal} kcal  P {protein_g}  C {carb_g}  F {fat_g}"
