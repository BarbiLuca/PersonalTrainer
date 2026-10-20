"""Read the hand-filled ``plan_inputs.yaml`` (template: ``plan_inputs.example.yaml``).

Two sections are read: ``pantry``, for the one-off ``grocy import``, and the YAZIO ids of
``supplements``, which ``foods usual`` leaves out of the usual foods.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from personal_trainer.config import PROJECT_ROOT

# The file lives next to .env in the clone, git-ignored like it.
PLAN_INPUTS_PATH = PROJECT_ROOT / "plan_inputs.yaml"


class InvalidPlanInputsError(ValueError):
    """The file could not be read or holds invalid entries; ``problems`` lists every failed check."""

    def __init__(self, problems: list[str]) -> None:
        """
        @param problems: One line per failed check.
        """
        super().__init__("invalid plan_inputs.yaml:\n" + "\n".join(f"  {p}" for p in problems))
        self.problems = problems


@dataclass(frozen=True)
class PantryStock:
    """The counted packages of a pantry entry that runs out (its ``stock`` block)."""

    packages: float  # packages at home on ``counted``, an opened one as a fraction
    package_g: float  # grams per package, drained for cans
    counted: date  # first day whose diary the count leaves out
    use_by: date | None = None  # earliest printed date, for perishables

    @property
    def counted_grams(self) -> float:
        """Grams at home on ``counted``, before any diary entry is taken off."""
        return self.packages * self.package_g


@dataclass(frozen=True)
class PantryEntry:
    """One food at home, as written under ``pantry``; no ``stock`` means always at home."""

    name: str
    yazio: str | None = None  # the product as the YAZIO diary shows it, "Name (Brand)"
    yazio_id: str | None = None  # YAZIO product id
    note: str | None = None
    stock: PantryStock | None = None


def read_pantry(path: Path = PLAN_INPUTS_PATH) -> list[PantryEntry]:
    """The ``pantry`` entries of the file, checked all together.

    @param path: The YAML file.
    @return: Entries in file order; an empty list when the section is missing or empty.
    @throws InvalidPlanInputsError: If the file cannot be read or parsed, or any entry
        fails a check; the error lists every problem found.
    """
    raw_entries = _section(path, "pantry")

    problems: list[str] = []
    entries: list[PantryEntry] = []
    seen: dict[str, tuple[int, str]] = {}
    for number, raw in enumerate(raw_entries, start=1):
        entry = _entry(number, raw, problems)
        if entry is None:
            continue
        # Grocy product names compare ignoring case: two such entries would be one product.
        key = entry.name.casefold()
        if key in seen:
            first_number, first_name = seen[key]
            problems.append(f"{_label(number, entry.name)}: the name repeats entry {first_number} '{first_name}'")
        else:
            seen[key] = (number, entry.name)
        entries.append(entry)
    if problems:
        raise InvalidPlanInputsError(problems)
    return entries


def read_supplement_ids(path: Path = PLAN_INPUTS_PATH) -> frozenset[str]:
    """The YAZIO product ids of the ``supplements`` entries.

    A supplement not logged in YAZIO yet has no ``yazio_id`` and adds nothing.

    @param path: The YAML file.
    @return: The ids; an empty set when the section is missing or empty.
    @throws InvalidPlanInputsError: If the file cannot be read or parsed, or an entry is
        not a mapping; the error lists every problem found.
    """
    problems: list[str] = []
    ids: set[str] = set()
    for number, raw in enumerate(_section(path, "supplements"), start=1):
        if not isinstance(raw, dict):
            problems.append(f"supplement entry {number}: must be a mapping with at least a name")
            continue
        yazio_id = _text(raw.get("yazio_id"))
        if yazio_id:
            ids.add(yazio_id)
    if problems:
        raise InvalidPlanInputsError(problems)
    return frozenset(ids)


def _section(path: Path, name: str) -> list[Any]:
    """The entries of one top-level section; an empty list when the file has none."""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidPlanInputsError([f"cannot read {path}: {exc}"]) from exc
    except (yaml.YAMLError, ValueError) as exc:
        # PyYAML turns an unquoted 2026-13-01 into a date and fails with a plain ValueError.
        raise InvalidPlanInputsError([f"the file is not valid YAML: {exc}"]) from exc
    if document is None:
        return []
    if not isinstance(document, dict):
        raise InvalidPlanInputsError(["the file must be a mapping of sections (pantry, supplements, ...)"])
    raw_entries = document.get(name) or []
    if not isinstance(raw_entries, list):
        raise InvalidPlanInputsError([f"{name} must be a list of entries"])
    return raw_entries


def _entry(number: int, raw: Any, problems: list[str]) -> PantryEntry | None:
    """One entry, adding a line to ``problems`` for each failed check; ``None`` when it has no usable name."""
    if not isinstance(raw, dict):
        problems.append(f"pantry entry {number}: must be a mapping with at least a name")
        return None
    name = _text(raw.get("name"))
    if not name:
        problems.append(f"pantry entry {number}: the name is empty")
        return None
    label = _label(number, name)
    yazio, yazio_id = _text(raw.get("yazio")), _text(raw.get("yazio_id"))
    if bool(yazio) != bool(yazio_id):
        problems.append(f"{label}: yazio and yazio_id go together: give both or neither")
    stock = None
    if raw.get("stock") is not None:
        stock = _stock(label, raw["stock"], problems)
    return PantryEntry(name=name, yazio=yazio, yazio_id=yazio_id, note=_text(raw.get("note")), stock=stock)


def _stock(label: str, raw: Any, problems: list[str]) -> PantryStock | None:
    if not isinstance(raw, dict):
        problems.append(f"{label}: stock must be a mapping (packages, package_g, counted, use_by)")
        return None
    found = len(problems)
    packages = _positive(label, "packages", raw.get("packages"), problems)
    package_g = _positive(label, "package_g", raw.get("package_g"), problems)
    counted = _day(label, "counted", raw.get("counted"), problems)
    use_by = _day(label, "use_by", raw["use_by"], problems) if raw.get("use_by") is not None else None
    if len(problems) > found or counted is None:
        return None
    return PantryStock(packages=packages, package_g=package_g, counted=counted, use_by=use_by)


def _positive(label: str, field: str, value: Any, problems: list[str]) -> float:
    # bool is an int in Python: "packages: yes" is not a count.
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return value
    problems.append(f"{label}: stock {field} must be a number above 0, got {value!r}")
    return 0


def _day(label: str, field: str, value: Any, problems: list[str]) -> date | None:
    # YAML gives an unquoted 2026-10-10 as a date and a quoted one as text.
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    problems.append(f"{label}: stock {field} must be a date YYYY-MM-DD, got {value!r}")
    return None


def _text(value: Any) -> str | None:
    """Text stripped of surrounding spaces; blank or missing counts as not given."""
    if value is None:
        return None
    return str(value).strip() or None


def _label(number: int, name: str) -> str:
    return f"pantry entry {number} '{name}'"
