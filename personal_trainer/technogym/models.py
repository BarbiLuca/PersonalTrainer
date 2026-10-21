"""Typed views over gym sessions: built from Technogym here, from Hevy by ``personal_trainer.hevy.service``."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

GARMIN_IMPORT_TYPE = "Activity"
GYM_SESSION_TYPE = "WorkoutSession"


@dataclass(frozen=True)
class WorkSet:
    """One set of one exercise. Fields are ``None`` when the exercise has no such target, or the source no such value."""

    reps: int | None
    weight_kg: float | None
    duration_s: int | None
    set_type: str | None = None
    """Hevy only: ``warmup``, ``normal``, ``failure`` or ``dropset``."""
    rpe: float | None = None
    """Hevy only: rate of perceived exertion, e.g. 8.5."""

    @classmethod
    def from_api(cls, step: dict[str, Any]) -> "WorkSet":
        """Map one ``steps[]`` entry of a performed activity.

        @param step: Raw step with a ``data`` list of physical properties.
        @return: Parsed set.
        """
        values = {p["physicalProperty"]: p.get("value") for p in step.get("data") or []}
        reps = values.get("IsoReps")
        duration = values.get("Duration")
        return cls(
            reps=None if reps is None else int(reps),
            weight_kg=values.get("IsoWeight"),
            duration_s=None if duration is None else int(duration),
        )


@dataclass(frozen=True)
class Exercise:
    """One exercise of a session with its performed sets."""

    name: str
    equipment: str
    kind: str
    kcal: int | None
    sets: list[WorkSet] = field(default_factory=list)
    notes: str | None = None
    """Hevy only: the note written on the exercise during the session."""

    @property
    def volume_kg(self) -> float:
        """Total load lifted: sum of reps × weight over sets that have both."""
        return sum(s.reps * s.weight_kg for s in self.sets if s.reps and s.weight_kg)

    @classmethod
    def from_api(cls, activity: dict[str, Any]) -> "Exercise":
        """Map one ``physicalActivities[]`` entry.

        @param activity: Raw activity with its ``performedPhysicalActivity``.
        @return: Parsed exercise; sets are empty when nothing was recorded.
        """
        performed = activity.get("performedPhysicalActivity") or {}
        steps = (performed.get("data") or {}).get("steps") or []
        return cls(
            name=activity.get("physicalActivityShortName") or activity.get("physicalActivityName") or "?",
            equipment=activity.get("equipmentName") or "",
            kind=activity.get("physicalActivityType") or "",
            kcal=_kcal(activity.get("displayCaloriesDoneShort")),
            sets=[WorkSet.from_api(s) for s in steps],
        )


@dataclass(frozen=True)
class WorkoutSession:
    """A gym session recorded in the Technogym or Hevy app."""

    started_at: datetime
    name: str
    program: str | None
    duration_min: int | None
    kcal: int | None
    exercises: list[Exercise] = field(default_factory=list)
    description: str | None = None
    """Hevy only: the description written on the session."""

    @property
    def volume_kg(self) -> float:
        """Total load lifted across all exercises."""
        return sum(e.volume_kg for e in self.exercises)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "WorkoutSession":
        """Map a ``GetPerformedWorkoutSessionByIdCr`` ``data`` object.

        @param data: Raw session with ``startedOn`` as ``YYYY-MM-DD HH:MM:SS +HH:MM``.
        @return: Parsed session.
        @throws KeyError: If ``startedOn`` is missing.
        """
        summary = {p["physicalProperty"]: p.get("value") for p in data.get("doneSummary") or []}
        kcal = summary.get("Calories")
        return cls(
            started_at=datetime.strptime(data["startedOn"], "%Y-%m-%d %H:%M:%S %z"),
            name=data.get("displayName") or data.get("name") or "?",
            program=data.get("tpName"),
            duration_min=_leading_int(data.get("displayDurationDoneShort")),
            kcal=None if kcal is None else round(kcal),
            exercises=[Exercise.from_api(a) for a in data.get("physicalActivities") or []],
        )


def _kcal(text: str | None) -> int | None:
    return _leading_int(text)


def _leading_int(text: str | None) -> int | None:
    """Parse the number at the start of a display string such as ``"29 min"``."""
    if not text:
        return None
    digits = text.strip().split(" ")[0]
    return int(digits) if digits.isdigit() else None
