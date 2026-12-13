"""Safe edits of Hevy routines: GET, change only the named fields, back up, PUT the whole routine.

``PUT /v1/routines/{id}`` replaces the entire routine, so a payload that forgets a field
(a note, ``superset_id``, ``rep_range``, ``rest_seconds``) deletes it. Every write here
therefore starts from the routine as Hevy holds it, copies every field the PUT accepts,
and refuses to write when the GET holds a field this module does not know: copying it
blindly would make the PUT fail, dropping it would lose it.

Since 2026-12 the GET gives each exercise ``pinned_notes``, the routine note as the app shows
it. Hevy rebuilds it from ``notes`` at every PUT (its ``created_at`` is the time of pt's last
write), so it is read-only here. A write is refused when it no longer matches ``notes``: the
note was changed in the app, and the PUT would put the old one back. The write goes ahead
when it removes that exercise or gives it a new note.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Callable

from personal_trainer.hevy.backups import RoutineBackupRepository
from personal_trainer.hevy.client import HevyClient
from personal_trainer.hevy.service import HevyService

# Fields of the GET objects, split by what the PUT does with them (Hevy OpenAPI,
# PutRoutinesRequestBody/Exercise/Set). Writable fields are copied when present;
# read-only ones are dropped, since the PUT rejects them.
ROUTINE_WRITABLE = ("title", "folder_id", "notes", "exercises")
ROUTINE_READ_ONLY = frozenset({"id", "created_at", "updated_at"})
EXERCISE_WRITABLE = ("exercise_template_id", "superset_id", "rest_seconds", "notes", "sets")
EXERCISE_READ_ONLY = frozenset({"index", "title", "pinned_notes"})
SET_WRITABLE = ("type", "weight_kg", "reps", "distance_meters", "duration_seconds", "custom_metric", "rep_range")
SET_READ_ONLY = frozenset({"index"})

# The set values each exercise template type takes; "reps" stands for the count and the
# range. Types left out (floors_duration, steps_duration: they use custom_metric) are refused
# by --template rather than guessed.
SET_VALUES_BY_TYPE: dict[str, frozenset[str]] = {
    "weight_reps": frozenset({"weight_kg", "reps"}),
    "reps_only": frozenset({"reps"}),
    "bodyweight_weighted": frozenset({"weight_kg", "reps"}),
    "bodyweight_assisted": frozenset({"weight_kg", "reps"}),
    "duration": frozenset({"duration_seconds"}),
    "distance_duration": frozenset({"distance_meters", "duration_seconds"}),
    "short_distance_weight": frozenset({"weight_kg", "distance_meters"}),
}
_SET_VALUE_FIELDS = ("weight_kg", "reps", "distance_meters", "duration_seconds", "custom_metric")

# Sets that --weight and --reps leave alone: a warm-up is lighter than the working sets,
# and so is a drop set by definition.
UNTOUCHED_SET_TYPES = frozenset({"warmup", "dropset"})


class RoutineEditError(ValueError):
    """A routine edit cannot be made as asked; nothing was written."""


class RoutineNotFoundError(RoutineEditError):
    """No routine, or more than one, has the requested title."""


class ExerciseNotFoundError(RoutineEditError):
    """No exercise, or more than one, matches the requested name."""


class UnknownRoutineFieldError(RoutineEditError):
    """The GET holds a field this module does not know, so the PUT could lose it."""


class PinnedNotesMismatchError(RoutineEditError):
    """An exercise's pinned note differs from its note, so the PUT would overwrite a change made in the app."""


class TemplateNotFoundError(RoutineEditError):
    """No exercise template of the Hevy catalogue, or more than one, matches the requested name."""


@dataclass(frozen=True)
class ExerciseChange:
    """What to change in one exercise; ``None`` leaves a field as it is.

    Loads, repetitions, distance and duration apply to the working sets only: warm-up and drop
    sets keep theirs. ``template`` (id or title in the Hevy catalogue) replaces the exercise
    with another one: position, rest, superset and sets stay, the set values the new type does
    not take are cleared, and so is the old note unless ``notes`` gives a new one.
    """

    weight_kg: float | None = None
    reps: int | None = None
    rep_range: tuple[int, int] | None = None
    notes: str | None = None
    template: str | None = None
    distance_meters: int | None = None
    duration_seconds: int | None = None

    def __post_init__(self) -> None:
        if self.reps is not None and self.rep_range is not None:
            raise RoutineEditError("give either a rep count or a rep range, not both")

    @property
    def is_empty(self) -> bool:
        """Whether no field is set.

        @return: True when the change would leave the exercise as it is.
        """
        return self == ExerciseChange()


@dataclass(frozen=True)
class RoutineEdit:
    """The outcome of ``set`` or ``restore``."""

    title: str
    changes: list[str]
    backup_id: int | None
    """The backup of the routine before the write; ``None`` on a dry run or when nothing changed."""


class RoutineEditor:
    """Reads, changes and restores Hevy routines, backing each one up before a write."""

    def __init__(
        self,
        client: HevyClient,
        backups: RoutineBackupRepository,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        """
        @param client: Hevy client.
        @param backups: Where routines are copied before a write.
        @param now: Clock for the backup time; injected so tests are repeatable.
        """
        self._client = client
        self._backups = backups
        self._now = now

    def routine(self, title: str) -> dict[str, Any]:
        """A routine by title, as Hevy holds it now.

        @param title: Routine title, matched ignoring case.
        @return: The routine object of ``GET /v1/routines/{id}``.
        @throws RoutineNotFoundError: If no routine, or more than one, has that title.
        @throws HevyError: If a Hevy read fails.
        """
        wanted = title.strip().casefold()
        routines = HevyService(self._client).routines()
        matches = [r for r in routines if (r.get("title") or "").strip().casefold() == wanted]
        if len(matches) > 1:
            raise RoutineNotFoundError(f"{len(matches)} routines are titled {title!r}: rename one in Hevy")
        if not matches:
            names = ", ".join(repr(r.get("title")) for r in routines) or "none"
            raise RoutineNotFoundError(f"no routine titled {title!r}; routines: {names}")
        return self._client.get_routine(matches[0]["id"])["routine"]

    def set(self, title: str, exercise: str, change: ExerciseChange, dry_run: bool = False) -> RoutineEdit:
        """Change one exercise of a routine and write the whole routine back.

        @param title: Routine title, matched ignoring case.
        @param exercise: Part of the exercise title (ignoring case), or its position as ``show`` prints it (1, 2, ...).
        @param change: The fields to change.
        @param dry_run: Compute and return the changes without backing up or writing.
        @return: The changes (from Hevy's answer after a write) and the backup id.
        @throws RoutineNotFoundError: If no routine, or more than one, has that title.
        @throws ExerciseNotFoundError: If no exercise, or more than one, matches.
        @throws UnknownRoutineFieldError: If the routine holds a field this module does not know.
        @throws PinnedNotesMismatchError: If a pinned note was changed in the app.
        @throws TemplateNotFoundError: If ``change.template`` matches no template, or more than one.
        @throws RoutineEditError: If the new template's type is not handled, or cannot hold a value of ``change``.
        @throws HevyError: If a Hevy read or the write fails.
        @throws sqlite3.Error: If the backup cannot be written.
        """
        before = self.routine(title)
        after = copy.deepcopy(before)
        target = _find_exercise(after, exercise)
        if change.template is not None:
            # Read only when needed: the catalogue is several pages (451 templates on 2026-11-07).
            templates = HevyService(self._client).all_exercise_templates()
            _replace(target, find_template(templates, change.template), change)
        _apply(target, change)
        return self._write(before, after, dry_run)

    def remove(self, title: str, exercise: str, dry_run: bool = False) -> RoutineEdit:
        """Remove one exercise from a routine and write the whole routine back.

        @param title: Routine title, matched ignoring case.
        @param exercise: Part of the exercise title (ignoring case), or its position as ``show`` prints it (1, 2, ...).
        @param dry_run: Compute and return the changes without backing up or writing.
        @return: The changes (from Hevy's answer after a write) and the backup id.
        @throws RoutineNotFoundError: If no routine, or more than one, has that title.
        @throws ExerciseNotFoundError: If no exercise, or more than one, matches.
        @throws RoutineEditError: If it is the routine's only exercise.
        @throws UnknownRoutineFieldError: If the routine holds a field this module does not know.
        @throws PinnedNotesMismatchError: If a pinned note was changed in the app.
        @throws HevyError: If a Hevy read or the write fails.
        @throws sqlite3.Error: If the backup cannot be written.
        """
        before = self.routine(title)
        after = copy.deepcopy(before)
        target = _find_exercise(after, exercise)
        if len(after["exercises"]) == 1:
            raise RoutineEditError(f"{target.get('title')} is the only exercise of {before['title']}: nothing written")
        after["exercises"] = [e for e in after["exercises"] if e is not target]
        return self._write(before, after, dry_run)

    def restore(self, backup_id: int, dry_run: bool = False) -> RoutineEdit:
        """Put a routine back as a backup saved it; the routine as it is now is backed up first.

        @param backup_id: The backup's id.
        @param dry_run: Compute and return the changes without backing up or writing.
        @return: The changes (from Hevy's answer after a write) and the id of the new backup.
        @throws BackupNotFoundError: If no backup has that id.
        @throws UnknownRoutineFieldError: If the backup holds a field this module does not know.
        @throws PinnedNotesMismatchError: If a pinned note of the current routine was changed in the app.
        @throws HevyError: If a Hevy read or the write fails.
        @throws sqlite3.Error: If the database cannot be read or the backup written.
        """
        saved = self._backups.get(backup_id)
        current = self._client.get_routine(saved.routine_id)["routine"]
        return self._write(current, saved.routine, dry_run)

    def _write(self, before: dict[str, Any], after: dict[str, Any], dry_run: bool) -> RoutineEdit:
        payload = put_payload(after)  # first: an unknown field stops everything, dry run included
        _check_pinned_notes(before, after)
        planned = routine_diff(before, after)
        if dry_run or not planned:
            return RoutineEdit(before["title"], planned, None)
        backup_id = self._backups.save(before, self._now())
        answer = self._client.update_routine(before["id"], payload)
        written = _answered_routine(answer) or self._client.get_routine(before["id"])["routine"]
        return RoutineEdit(before["title"], routine_diff(before, written), backup_id)


def put_payload(routine: dict[str, Any]) -> dict[str, Any]:
    """The body of ``PUT /v1/routines/{id}`` that leaves the routine as the GET returned it.

    @param routine: The routine object of a GET (or of a backup).
    @return: ``{"routine": {...}}`` with every writable field present in the GET.
    @throws UnknownRoutineFieldError: If any object holds a field neither writable nor known read-only.
    """
    body = _writable(routine, ROUTINE_WRITABLE, ROUTINE_READ_ONLY, "routine")
    exercises = []
    for i, exercise in enumerate(routine.get("exercises") or []):
        where = f"exercise {i + 1}"
        out = _writable(exercise, EXERCISE_WRITABLE, EXERCISE_READ_ONLY, where)
        out["sets"] = [
            _writable(s, SET_WRITABLE, SET_READ_ONLY, f"{where}, set {j + 1}")
            for j, s in enumerate(exercise.get("sets") or [])
        ]
        exercises.append(out)
    body["exercises"] = exercises
    return {"routine": body}


def _check_pinned_notes(before: dict[str, Any], after: dict[str, Any]) -> None:
    # Checked on Hevy's state (before). An exercise the write removes, or whose note it
    # rewrites, is skipped: there the person chose the note, so the app's one is not lost
    # by mistake. Exercises pair up by Hevy's read-only "index", which the edited copy keeps.
    written = {e.get("index"): e.get("notes") for e in after.get("exercises") or []}
    for i, exercise in enumerate(before.get("exercises") or []):
        index = exercise.get("index")
        if "pinned_notes" not in exercise or index not in written or written[index] != exercise.get("notes"):
            continue
        contents = [p.get("content") for p in exercise.get("pinned_notes") or []]
        expected = [exercise["notes"]] if exercise.get("notes") else []
        if contents != expected:
            raise PinnedNotesMismatchError(
                f"exercise {i + 1} ({exercise.get('title')}) has a pinned note that differs from its note "
                "(changed in the Hevy app?): a write would put the old note back, nothing written"
            )


def _writable(raw: dict[str, Any], writable: tuple[str, ...], read_only: frozenset[str], where: str) -> dict[str, Any]:
    unknown = sorted(set(raw) - set(writable) - read_only)
    if unknown:
        raise UnknownRoutineFieldError(
            f"{where} holds field(s) {', '.join(unknown)} unknown to pt: a PUT could lose them, nothing written"
        )
    # The PUT rejects "rep_range": null (seen on warm-up sets), so a null range is left out.
    return {k: raw[k] for k in writable if k in raw and not (k == "rep_range" and raw[k] is None)}


def _find_exercise(routine: dict[str, Any], name: str) -> dict[str, Any]:
    exercises = routine.get("exercises") or []
    listing = "; ".join(f"{i + 1}. {e.get('title')}" for i, e in enumerate(exercises))
    if name.strip().isdigit():
        position = int(name)
        if not 1 <= position <= len(exercises):
            raise ExerciseNotFoundError(f"no exercise at position {position}; exercises: {listing}")
        return exercises[position - 1]
    wanted = name.strip().casefold()
    titles = [(e.get("title") or "").casefold() for e in exercises]
    exact = [e for e, t in zip(exercises, titles) if t == wanted]
    matches = exact or [e for e, t in zip(exercises, titles) if wanted in t]
    if len(matches) != 1:
        problem = "no exercise matches" if not matches else "more than one exercise matches"
        raise ExerciseNotFoundError(f"{problem} {name!r} (give its position instead); exercises: {listing}")
    return matches[0]


def find_template(templates: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """The one exercise template a name picks: its id, else its whole title, else part of it.

    @param templates: The Hevy catalogue (``HevyService.all_exercise_templates``).
    @param name: Template id or title, ignoring case.
    @return: The template object.
    @throws TemplateNotFoundError: If no template, or more than one, matches.
    """
    wanted = name.strip().casefold()
    by_id = [t for t in templates if (t.get("id") or "").casefold() == wanted]
    exact = [t for t in templates if (t.get("title") or "").casefold() == wanted]
    matches = by_id or exact or [t for t in templates if wanted in (t.get("title") or "").casefold()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise TemplateNotFoundError(f"no exercise template matches {name!r}: give its title as Hevy shows it, or its id")
    titles = sorted(str(t.get("title")) for t in matches)
    shown = "; ".join(titles[:10]) + ("; ..." if len(titles) > 10 else "")
    raise TemplateNotFoundError(f"more than one exercise template matches {name!r}: {shown}")


def _replace(exercise: dict[str, Any], template: dict[str, Any], change: ExerciseChange) -> None:
    title, kind = template.get("title"), template.get("type")
    takes = SET_VALUES_BY_TYPE.get(str(kind))
    if takes is None:
        raise RoutineEditError(f"type {kind} of {title} is not handled by pt: replace it in the Hevy app")
    asked = (
        ("weight_kg", "weight", change.weight_kg),
        ("reps", "reps", change.reps if change.reps is not None else change.rep_range),
        ("distance_meters", "distance", change.distance_meters),
        ("duration_seconds", "duration", change.duration_seconds),
    )
    for field, label, value in asked:
        if value is not None and field not in takes:
            raise RoutineEditError(f"{title} ({kind}) takes no {label}: nothing written")
    exercise["exercise_template_id"] = template["id"]
    exercise["title"] = title  # read-only in the PUT, set for the diff
    exercise["notes"] = None  # the old note is about the old exercise; _apply sets a new one
    for s in exercise.get("sets") or []:
        for field in _SET_VALUE_FIELDS:
            if field not in takes:
                s[field] = None
        if "reps" not in takes:
            s.pop("rep_range", None)


def _apply(exercise: dict[str, Any], change: ExerciseChange) -> None:
    if change.notes is not None:
        exercise["notes"] = change.notes or None
    for s in exercise.get("sets") or []:
        if s.get("type") in UNTOUCHED_SET_TYPES:
            continue
        if change.weight_kg is not None:
            s["weight_kg"] = change.weight_kg
        if change.reps is not None:
            s["reps"] = change.reps
            s.pop("rep_range", None)
        if change.rep_range is not None:
            s["reps"] = None
            s["rep_range"] = {"start": change.rep_range[0], "end": change.rep_range[1]}
        if change.distance_meters is not None:
            s["distance_meters"] = change.distance_meters
        if change.duration_seconds is not None:
            s["duration_seconds"] = change.duration_seconds


def _answered_routine(answer: Any) -> dict[str, Any] | None:
    # The PUT answers {"routine": [routine]} although its OpenAPI says {"routine": routine}.
    # Any other shape gives None, and the caller reads the routine again: the write has
    # happened, so failing here would hide the backup id the person needs.
    routine = answer.get("routine") if isinstance(answer, dict) else None
    if isinstance(routine, list):
        routine = routine[0] if routine else None
    return routine if isinstance(routine, dict) else None


def routine_diff(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """What differs between two versions of a routine, one line per exercise field.

    Exercises are matched by template, in order; set values read set by set, e.g.
    ``Incline Bench Press (Dumbbell): weight 24/24/22 → 25/25/25 kg``. A replaced exercise
    (another template) gets a ``3. Old → New`` line, then the lines of its sets and note; a
    removed one ``3. Old → (none)``, an added one ``3. (none) → New``.

    @param before: Routine object before.
    @param after: Routine object after.
    @return: Lines of text; empty when the PUT fields are the same.
    """
    lines: list[str] = []
    if before.get("title") != after.get("title"):
        lines.append(f"title: {before.get('title')!r} → {after.get('title')!r}")
    old_list = before.get("exercises") or []
    new_list = after.get("exercises") or []
    # Aligned by exercise template, so a removed (or restored) exercise gives one line, not
    # one per exercise after it. Blocks of the same length pair up by position: replaced ones.
    ids = SequenceMatcher(
        None,
        [e.get("exercise_template_id") for e in old_list],
        [e.get("exercise_template_id") for e in new_list],
        autojunk=False,
    )
    for tag, i1, i2, j1, j2 in ids.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                lines.extend(_paired_diff(j1 + k + 1, old_list[i1 + k], new_list[j1 + k]))
            continue
        lines.extend(f"{i + 1}. {_title(old_list[i])} → (none)" for i in range(i1, i2))
        lines.extend(f"{j + 1}. (none) → {_title(new_list[j])}" for j in range(j1, j2))
    return lines


def _paired_diff(position: int, old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    lines = []
    if old.get("exercise_template_id") != new.get("exercise_template_id"):
        # A replaced exercise: its title line, then how its sets and note read now.
        lines.append(f"{position}. {_title(old)} → {_title(new)}")
    lines.extend(f"{new.get('title')}: {line}" for line in _exercise_diff(old, new))
    return lines


def _title(exercise: dict[str, Any] | None) -> str:
    return "(none)" if exercise is None else str(exercise.get("title"))


def _exercise_diff(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    lines = []
    for label, show, unit in _SET_VIEWS:
        a = "/".join(show(s) for s in old.get("sets") or [])
        b = "/".join(show(s) for s in new.get("sets") or [])
        if a != b:
            lines.append(f"{label} {a} → {b}{unit}")
    for key, label, show_value in _EXERCISE_VIEWS:
        if old.get(key) != new.get(key):
            lines.append(f"{label} {show_value(old.get(key))} → {show_value(new.get(key))}")
    # Never raises on an unknown field: this also reads Hevy's answer after a write.
    if not lines and _set_values(old) != _set_values(new):
        lines.append("other set values changed")
    return lines


def _set_values(exercise: dict[str, Any]) -> list[dict[str, Any]]:
    return [{k: s.get(k) for k in SET_WRITABLE} for s in exercise.get("sets") or []]


def _number(value: Any) -> str:
    return "-" if value is None else f"{value:g}"


def set_target(s: dict[str, Any]) -> str:
    """The repetitions a set asks for: a range ``6-8``, a count ``20``, or ``-``.

    @param s: One set of a routine exercise.
    @return: Text.
    """
    rep_range = s.get("rep_range")
    if rep_range:
        return f"{_number(rep_range.get('start'))}-{_number(rep_range.get('end'))}"
    return _number(s.get("reps"))


# Diff lines: label, how one set (or field) reads, unit after the values.
_SET_VIEWS: tuple[tuple[str, Callable[[dict[str, Any]], str], str], ...] = (
    ("sets", lambda s: str(s.get("type")), ""),
    ("weight", lambda s: _number(s.get("weight_kg")), " kg"),
    ("reps", set_target, ""),
    ("distance", lambda s: _number(s.get("distance_meters")), " m"),
    ("duration", lambda s: _number(s.get("duration_seconds")), " s"),
)
_EXERCISE_VIEWS: tuple[tuple[str, str, Callable[[Any], str]], ...] = (
    ("rest_seconds", "rest", str),
    ("superset_id", "superset", str),
    ("notes", "note", repr),
)
