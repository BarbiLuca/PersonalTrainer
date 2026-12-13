"""Hevy commands: ``workouts``, which also reads the older Technogym history with ``--source technogym``,
and ``hevy routine show|set|remove|backups|restore``."""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, tzinfo
from typing import Any, Sequence

from personal_trainer.cli import technogym
from personal_trainer.cli.common import (
    add_command,
    add_range_options,
    UsageError,
    cell,
    dump_json,
    remote_errors_to_exit_codes,
    render_grid,
    resolve_range,
    to_json,
)
from personal_trainer.config import load_database_path, load_hevy_settings
from personal_trainer.hevy.backups import BackupNotFoundError, RoutineBackup, RoutineBackupRepository
from personal_trainer.hevy.client import HevyClient
from personal_trainer.hevy.routines import ExerciseChange, RoutineEdit, RoutineEditError, RoutineEditor, set_target
from personal_trainer.hevy.service import HevyService
from personal_trainer.technogym.models import WorkoutSession, WorkSet

WORKOUT_SOURCES = ("hevy", "technogym")
TIME_FORMAT = "%Y-%m-%d %H:%M"


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``workouts`` and ``hevy``.

    @param sub: Subparsers of the root parser.
    """
    cmd = add_command(
        sub,
        "workouts",
        "Gym sessions with exercises, sets and loads (Hevy by default; --source technogym for the old history).",
        "pt workouts --from 2026-09-22\n  pt workouts --source technogym --from 2026-08-01",
    )
    add_range_options(cmd)
    cmd.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    cmd.add_argument(
        "--source",
        choices=WORKOUT_SOURCES,
        default="hevy",
        help="Workout tracker to read from: hevy (default, from 2026-09-22) or technogym (older history).",
    )
    cmd.set_defaults(handler=remote_errors_to_exit_codes(_handle_workouts))
    _add_hevy_commands(sub)


def _add_hevy_commands(sub: argparse._SubParsersAction) -> None:
    hevy = add_command(sub, "hevy", "Hevy routines (the gym programme). Subcommands: routine.")
    hevy_sub = hevy.add_subparsers(
        dest="hevy_command", required=True, metavar="<subcommand>", help="Run 'pt hevy <subcommand> --help' for its options."
    )
    routine = add_command(
        hevy_sub,
        "routine",
        "Show and change Hevy routines. Every write backs up the whole routine first in personal_trainer.db "
        "(the main clone's, from a worktree too: run with the sandbox disabled there). Subcommands: show, set, remove, backups, restore.",
    )
    routine_sub = routine.add_subparsers(
        dest="routine_command",
        required=True,
        metavar="<subcommand>",
        help="Run 'pt hevy routine <subcommand> --help' for its options.",
    )

    show = add_command(
        routine_sub,
        "show",
        "Show a routine as Hevy holds it: per exercise, in order, its position, rest and superset, then its sets "
        "('warmup' marks a warm-up set; load per set, reps as a range 6-8 or a count) and its note. "
        "--json prints the routine object of the Hevy API, every field included.",
        'pt hevy routine show "Seduta B"\n  pt hevy routine show "Seduta B" --json',
    )
    show.add_argument("routine", metavar="ROUTINE", help="Routine title, ignoring case.")
    show.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    show.set_defaults(handler=remote_errors_to_exit_codes(_handle_routine_show))

    change = add_command(
        routine_sub,
        "set",
        "Change one exercise of a routine and leave everything else as it is: read the routine from Hevy, change only "
        "the options given, back the routine up as it was, write the whole routine back (Hevy replaces it all), "
        "print what changed and the backup id. --weight, --reps, --distance and --duration apply to the working sets, never to "
        "warm-up or drop sets. --template replaces the exercise with another of the Hevy catalogue: position, rest, superset "
        "and sets stay, the set values its type does not take are cleared (e.g. reps for a carry, which takes load and "
        "distance), and so is the old note unless --note gives one; an option its type cannot hold, or a type pt does not "
        "handle, exits with code 2. "
        "Writes by default; --dry-run prints the same changes and writes nothing. A routine or exercise that does not "
        "match (or matches twice), or a field of the routine pt does not know (it could be lost), exits with code 2 "
        "and writes nothing.",
        'pt hevy routine set "Seduta B" --exercise "incline bench" --weight 25 --dry-run\n'
        '  pt hevy routine set "Seduta B" --exercise 3 --reps 8-10 --note "Uno scatto a 3x10."\n'
        '  pt hevy routine set "Seduta C - Corpo libero" --exercise "side plank" --template "suitcase carry" --distance 25 --dry-run',
    )
    change.add_argument("routine", metavar="ROUTINE", help="Routine title, ignoring case.")
    change.add_argument(
        "--exercise",
        required=True,
        help="Part of the exercise title as Hevy names it (English, e.g. 'incline bench'), ignoring case, "
        "or its position as 'show' prints it.",
    )
    change.add_argument("--weight", type=weight_kg, help="Load in kg of every working set, e.g. 25 or 22.5.")
    change.add_argument(
        "--reps", type=reps_target, help="Repetitions of every working set: a range START-END (e.g. 6-8) or a count (e.g. 12)."
    )
    change.add_argument(
        "--distance", type=positive_int, help="Distance in metres of every working set, for a carry or a walk, e.g. 25."
    )
    change.add_argument("--duration", type=positive_int, help="Duration in seconds of every working set, e.g. 40.")
    change.add_argument("--note", help="New note of the exercise, replacing the old one ('' removes it).")
    change.add_argument(
        "--template",
        help="Replace the exercise with this one of the Hevy catalogue: its id, its title (ignoring case) or part of it, "
        "e.g. 'Dumbbell Row'. A name that picks no template, or several, exits with code 2 and lists them.",
    )
    change.add_argument("--dry-run", action="store_true", help="Print the changes, write nothing.")
    change.set_defaults(handler=remote_errors_to_exit_codes(_handle_routine_set))

    remove = add_command(
        routine_sub,
        "remove",
        "Remove one exercise from a routine and leave the rest as it is: read the routine from Hevy, back it up as it "
        "was, write it back without that exercise, print what changed and the backup id. Writes by default; --dry-run "
        "prints the same changes and writes nothing. A routine or exercise that does not match (or matches twice), the "
        "routine's only exercise, or a field of the routine pt does not know (it could be lost) exits with code 2 and "
        "writes nothing.",
        'pt hevy routine remove "Seduta B" --exercise "smith machine" --dry-run',
    )
    remove.add_argument("routine", metavar="ROUTINE", help="Routine title, ignoring case.")
    remove.add_argument(
        "--exercise",
        required=True,
        help="Part of the exercise title as Hevy names it (English, e.g. 'incline bench'), ignoring case, or its "
        "position as 'show' prints it.",
    )
    remove.add_argument("--dry-run", action="store_true", help="Print the changes, write nothing.")
    remove.set_defaults(handler=remote_errors_to_exit_codes(_handle_routine_remove))

    backups = add_command(
        routine_sub,
        "backups",
        "List the routine backups taken before each write, newest first: id, time (local), routine title and id, "
        "exercise count. --json adds the whole routine of each backup.",
        'pt hevy routine backups "Seduta B"',
    )
    backups.add_argument("routine", nargs="?", metavar="ROUTINE", help="Only this routine's backups (title, ignoring case).")
    backups.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    backups.set_defaults(handler=_handle_routine_backups)

    restore = add_command(
        routine_sub,
        "restore",
        "Put a routine back as a backup holds it. The routine as it is now is backed up first, so a restore can be "
        "undone with the new backup id it prints. --dry-run prints the changes and writes nothing; an unknown id "
        "exits with code 2.",
        "pt hevy routine restore 3 --dry-run",
    )
    restore.add_argument("backup_id", type=int, metavar="ID", help="Backup id, from 'pt hevy routine backups'.")
    restore.add_argument("--dry-run", action="store_true", help="Print the changes, write nothing.")
    restore.set_defaults(handler=remote_errors_to_exit_codes(_handle_routine_restore))


def weight_kg(value: str) -> float:
    """Check a ``--weight``; used as an argparse ``type``, so a bad one exits with code 2 before any call.

    @param value: The load as typed, ``.`` or ``,`` as decimal separator.
    @return: The load in kg.
    @throws argparse.ArgumentTypeError: Not a number, or below 0.
    """
    try:
        kg = float(value.replace(",", "."))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a load in kg") from exc
    if kg < 0:
        raise argparse.ArgumentTypeError(f"{value!r} is below 0 kg")
    return kg


def positive_int(value: str) -> int:
    """Check a ``--distance`` or ``--duration``; used as an argparse ``type``, so a bad one exits with code 2.

    @param value: A whole number as typed.
    @return: The number.
    @throws argparse.ArgumentTypeError: Not a whole number above 0.
    """
    if not value.strip().isdigit() or int(value) == 0:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number above 0")
    return int(value)


def reps_target(value: str) -> int | tuple[int, int]:
    """Check a ``--reps``; used as an argparse ``type``, so a bad one exits with code 2 before any call.

    @param value: ``START-END`` or a count.
    @return: The count, or ``(start, end)``.
    @throws argparse.ArgumentTypeError: Not a positive count nor a range with start <= end.
    """
    start, sep, end = value.partition("-")
    bounds = (start, end) if sep else (start,)
    if not all(b.strip().isdigit() and int(b) > 0 for b in bounds):
        raise argparse.ArgumentTypeError(f"{value!r} is neither a count (12) nor a range (6-8)")
    if not sep:
        return int(start)
    if int(start) > int(end):
        raise argparse.ArgumentTypeError(f"{value!r}: the range starts above its end")
    return int(start), int(end)


def _handle_workouts(args: argparse.Namespace) -> int:
    start, end = resolve_range(args.start, args.end, date.today())
    sessions = _run_hevy(start, end) if args.source == "hevy" else technogym._run_technogym(start, end)
    print(to_json(sessions) if args.json else render_workouts(sessions))
    return 0


def _run_hevy(start: date, end: date) -> list[WorkoutSession]:
    client = HevyClient(load_hevy_settings())
    return HevyService(client).workout_sessions(start, end)


def _editor() -> RoutineEditor:
    return RoutineEditor(HevyClient(load_hevy_settings()), RoutineBackupRepository(load_database_path()))


def _handle_routine_show(args: argparse.Namespace) -> int:
    return run_routine_show(args, _editor())


def _handle_routine_set(args: argparse.Namespace) -> int:
    exercise_change(args)  # first: a usage error exits 2 before the settings are read
    return run_routine_set(args, _editor())


def _handle_routine_remove(args: argparse.Namespace) -> int:
    return run_routine_remove(args, _editor())


def _handle_routine_backups(args: argparse.Namespace) -> int:
    return run_routine_backups(args, RoutineBackupRepository(load_database_path()))


def _handle_routine_restore(args: argparse.Namespace) -> int:
    return run_routine_restore(args, _editor())


def run_routine_show(args: argparse.Namespace, editor: RoutineEditor, tz: tzinfo | None = None) -> int:
    """Handle ``hevy routine show``: print a routine as text or as the API's JSON.

    @param args: Parsed CLI arguments for the ``hevy routine show`` command.
    @param editor: Routine editor.
    @param tz: Zone of the update time; ``None`` means the system's local zone.
    @return: Process exit code: 0, or 2 when no routine has the title.
    @throws HevyError: A read failed; ``main`` maps it to exit code 3 or 5.
    """
    try:
        routine = editor.routine(args.routine)
    except RoutineEditError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(dump_json(routine) if args.json else render_routine(routine, tz))
    return 0


def run_routine_set(args: argparse.Namespace, editor: RoutineEditor) -> int:
    """Handle ``hevy routine set``: change one exercise, print the changes and the backup id.

    @param args: Parsed CLI arguments for the ``hevy routine set`` command.
    @param editor: Routine editor.
    @return: Process exit code: 0, or 2 when the routine, exercise or template does not match, a field is unknown,
        or the new template cannot hold a value asked.
    @throws UsageError: No change option given.
    @throws HevyError: A read or the write failed; ``main`` maps it to exit code 3 or 5.
    @throws sqlite3.Error: The backup could not be written.
    """
    try:
        edit = editor.set(args.routine, args.exercise, exercise_change(args), dry_run=args.dry_run)
    except RoutineEditError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(render_edit(edit, args.dry_run))
    return 0


def exercise_change(args: argparse.Namespace) -> ExerciseChange:
    """The change asked by the options of ``hevy routine set``.

    @param args: Parsed CLI arguments for the ``hevy routine set`` command.
    @return: The change.
    @throws UsageError: No change option given.
    """
    reps = args.reps if isinstance(args.reps, int) else None
    rep_range = args.reps if isinstance(args.reps, tuple) else None
    change = ExerciseChange(
        weight_kg=args.weight,
        reps=reps,
        rep_range=rep_range,
        notes=args.note,
        template=args.template,
        distance_meters=args.distance,
        duration_seconds=args.duration,
    )
    if change.is_empty:
        raise UsageError("give at least one of --weight, --reps, --distance, --duration, --note, --template")
    return change


def run_routine_remove(args: argparse.Namespace, editor: RoutineEditor) -> int:
    """Handle ``hevy routine remove``: remove one exercise, print the changes and the backup id.

    @param args: Parsed CLI arguments for the ``hevy routine remove`` command.
    @param editor: Routine editor.
    @return: Process exit code: 0, or 2 when the routine or exercise does not match, it is the only exercise,
        a field is unknown or a pinned note was changed in the app.
    @throws HevyError: A read or the write failed; ``main`` maps it to exit code 3 or 5.
    @throws sqlite3.Error: The backup could not be written.
    """
    try:
        edit = editor.remove(args.routine, args.exercise, dry_run=args.dry_run)
    except RoutineEditError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(render_edit(edit, args.dry_run))
    return 0


def run_routine_backups(args: argparse.Namespace, backups: RoutineBackupRepository, tz: tzinfo | None = None) -> int:
    """Handle ``hevy routine backups``: list the backups, newest first.

    @param args: Parsed CLI arguments for the ``hevy routine backups`` command.
    @param backups: Backup storage.
    @param tz: Zone of the backup times in the table; ``None`` means the system's local zone.
    @return: Process exit code 0.
    @throws sqlite3.Error: The database could not be read.
    """
    rows = backups.list(args.routine)
    print(to_json(rows) if args.json else render_backups(rows, tz))
    return 0


def run_routine_restore(args: argparse.Namespace, editor: RoutineEditor) -> int:
    """Handle ``hevy routine restore``: put a backup back, print the changes and the new backup id.

    @param args: Parsed CLI arguments for the ``hevy routine restore`` command.
    @param editor: Routine editor.
    @return: Process exit code: 0, or 2 when the backup does not exist or holds an unknown field.
    @throws HevyError: A read or the write failed; ``main`` maps it to exit code 3 or 5.
    @throws sqlite3.Error: The database could not be read or the new backup written.
    """
    try:
        edit = editor.restore(args.backup_id, dry_run=args.dry_run)
    except (BackupNotFoundError, RoutineEditError) as exc:
        print(exc, file=sys.stderr)
        return 2
    print(render_edit(edit, args.dry_run))
    return 0


def render_edit(edit: RoutineEdit, dry_run: bool) -> str:
    """Format the outcome of a routine write: the changes, then the backup to undo it with.

    @param edit: Outcome of ``set`` or ``restore``.
    @param dry_run: Whether nothing was written on purpose.
    @return: Text.
    """
    if not edit.changes and edit.backup_id is None:
        return f"{edit.title}: nothing to change, nothing written."
    if dry_run:
        head = f"{edit.title}, dry run (nothing written):"
    elif not edit.changes:
        head = f"{edit.title}, written to Hevy, but its answer shows no change:"
    else:
        head = f"{edit.title}, written to Hevy:"
    lines = [head, *(f"  {c}" for c in edit.changes)]
    if edit.backup_id is not None:
        lines.append(f"Backup {edit.backup_id} holds the routine as it was: pt hevy routine restore {edit.backup_id}")
    return "\n".join(lines)


def render_routine(routine: dict[str, Any], tz: tzinfo | None = None) -> str:
    """Format a routine: a header, then per exercise its position, rest, superset, sets and note.

    @param routine: Routine object of the Hevy API.
    @param tz: Zone of the update time; ``None`` means the system's local zone.
    @return: Text.
    """
    updated = routine.get("updated_at")
    when = f", updated {datetime.fromisoformat(updated).astimezone(tz):{TIME_FORMAT}}" if updated else ""
    out = [f"{routine.get('title')} ({routine.get('id')}){when}"]
    for i, e in enumerate(routine.get("exercises") or []):
        head = f"{i + 1}. {e.get('title')}"
        if e.get("rest_seconds") is not None:
            head += f"  rest {e['rest_seconds']} s"
        if e.get("superset_id") is not None:
            head += f"  superset {e['superset_id']}"
        out.append(head)
        out.append("   " + (" | ".join(_routine_set(s) for s in e.get("sets") or []) or "(no sets)"))
        if e.get("notes"):
            out.append(f"   note: {e['notes']}")
    return "\n".join(out)


def _routine_set(s: dict[str, Any]) -> str:
    parts = [] if s.get("type") == "normal" else [str(s.get("type"))]
    target = set_target(s)
    if s.get("weight_kg") is not None:
        parts.append(f"{s['weight_kg']:g} kg × {target}")
    elif target != "-":
        parts.append(target)
    if s.get("duration_seconds") is not None:
        parts.append(f"{s['duration_seconds']} s")
    if s.get("distance_meters") is not None:
        parts.append(f"{s['distance_meters']} m")
    return " ".join(parts) or "-"


def render_backups(rows: Sequence[RoutineBackup], tz: tzinfo | None = None) -> str:
    """Format routine backups as a table, one row each, the routine itself left out.

    @param rows: Backups.
    @param tz: Zone of the backup times; ``None`` means the system's local zone.
    @return: Table text, or a placeholder line when there are none.
    """
    if not rows:
        return "(no data)"
    names = ["backup_id", "saved_at", "title", "routine_id", "exercises"]
    cells = [
        [str(b.backup_id), f"{b.saved_at.astimezone(tz):{TIME_FORMAT}}", b.title, b.routine_id, str(len(b.routine.get("exercises") or []))]
        for b in rows
    ]
    return render_grid(names, cells)


def render_workouts(sessions: Sequence[WorkoutSession], tz: tzinfo | None = None) -> str:
    """Format gym sessions as a header line per session plus one line per exercise.

    Hevy sessions add the description under the header, the set type (when not ``normal``) and
    RPE on each set, and the exercise note under its line.

    Start times are shown in local time: Hevy reports UTC, so printing the raw
    value put a 14:00 session at 12:00. Naive datetimes are taken as already local.

    @param sessions: ``WorkoutSession`` instances.
    @param tz: Zone to show start times in; ``None`` means the system's local zone.
    @return: Text, or a placeholder line when there are no sessions.
    """
    if not sessions:
        return "(no data)"
    out: list[str] = []
    for s in sessions:
        out.append(
            f"{s.started_at.astimezone(tz):{TIME_FORMAT}}  {s.name}  {cell(s.duration_min)} min  "
            f"{cell(s.kcal)} kcal  volume {s.volume_kg:.0f} kg"
        )
        if s.description:
            out.append(f"    description: {s.description}")
        for e in s.exercises:
            sets = ", ".join(_format_set(w) for w in e.sets) or "-"
            out.append(f"    {e.name} [{e.equipment}]: {sets}")
            if e.notes:
                out.append(f"        note: {e.notes}")
    return "\n".join(out)


def _format_set(w: WorkSet) -> str:
    # Hevy's set type is shown only when it is not a plain working set, its RPE when logged.
    kind = f"{w.set_type} " if w.set_type and w.set_type != "normal" else ""
    rpe = f" @{w.rpe:g}" if w.rpe is not None else ""
    return f"{kind}{_format_amount(w)}{rpe}"


def _format_amount(w: WorkSet) -> str:
    if w.reps is not None and w.weight_kg is not None:
        return f"{w.reps}x{w.weight_kg:g}kg"
    if w.reps is not None:
        return f"{w.reps} reps"
    if w.duration_s is not None:
        return f"{w.duration_s}s"
    return "?"
