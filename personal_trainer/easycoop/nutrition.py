"""Parse the shop's ``valori_nutrizionali`` label into values per 100 g.

The attribute is a JSON object ``{section header: [{label: value}, ...]}``
typed by hand for each product, so headers, labels and number formats vary
(see the variants listed in the catalogue spec). Rules, from decision D5:

- the per-100 g (or per-100 ml) section is used; percent-of-reference-intake
  sections (``VNR``, ``AR``, ``%``) are ignored;
- a section for one portion is scaled to 100 g only when its size in g or ml
  is unambiguous (1 ml = 1 g); otherwise the values stay unknown;
- kcal come from the kcal figure when present, else from kJ / 4.184;
- anything that cannot be read stays ``None``: the raw JSON is kept in the
  database, so a better parser can be re-run on it without downloading again.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields, replace
from typing import Any, Iterable

KJ_PER_KCAL = 4.184

# Upper bounds per 100 g: pure fat is ~900 kcal and no nutrient exceeds 100 g.
# A figure above them is a typo or a misread number, not a value to store.
MAX_KCAL = 900.0
MAX_GRAMS = 100.0

# Headers of percent-of-reference-intake columns: "VNR*", "%AR* per 100 g",
# "NRV**", "% A.R.*", "RI* per porzione (25 g)", "VRN***" (sic).
_REFERENCE_INTAKE = re.compile(r"%|\b(?:vnr|vrn|nrv|ri|ar|a\.r)\b", re.IGNORECASE)
# A standalone 100 in a header marks a per-100 section, whatever unit is
# written around it: "Per 100 g", "100g", "per g 100", "per 100 grammi", "per 100".
_PER_100 = re.compile(r"(?<![\d.,])100(?![\d.,])")
# A quantity in a header: "250 ml", "30 g", "62,5 g", "30 gr".
_QUANTITY = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:gr|g|ml)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_GRAMS = re.compile(r"(\d+(?:[.,]\d+)?)\s*(mg|µg|mcg|g)?", re.IGNORECASE)
_ENERGY = re.compile(r"(\d[\d.,]*)\s*(kcal|kj)", re.IGNORECASE)
# "kJ/kcal 598/146": the units come first, then the numbers in the same order.
_ENERGY_UNITS_FIRST = re.compile(r"kj\s*/\s*kcal\s+(\d[\d.,]*)\s*/\s*(\d[\d.,]*)", re.IGNORECASE)
# "kcal 110": one unit before its number.
_ENERGY_UNIT_BEFORE = re.compile(r"\b(kcal|kj)\s*(\d[\d.,]*)", re.IGNORECASE)
# Italian thousands separator in energy: "1.046 kJ". Gram values never reach
# 1000, so there a dot is always a decimal point ("20.5 g").
_THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")

_FIELD_BY_LABEL = {
    "proteine": "protein_g",
    "carboidrati": "carbs_g",
    "carbidrati": "carbs_g",
    "carbodirati": "carbs_g",
    "zuccheri": "sugars_g",
    "zucchero": "sugars_g",
    "grassi": "fat_g",
    "grassi totali": "fat_g",
    "lipidi": "fat_g",
    "saturi": "saturated_fat_g",
    "grassi saturi": "saturated_fat_g",
    "acidi grassi saturi": "saturated_fat_g",
    "ac. grassi saturi": "saturated_fat_g",
    "acidi saturi": "saturated_fat_g",
    "fibre": "fibre_g",
    "fibra": "fibre_g",
    "fibre alimentari": "fibre_g",
    "sale": "salt_g",
}
_ENERGY_LABEL_PREFIXES = ("energ", "valore energ", "val. energ", "calori")
# Coop own-brand produce states the portion size in a row with this label.
_PORTION_ROW_LABEL = "header"


@dataclass(frozen=True)
class NutritionFacts:
    """Nutrition per 100 g (or 100 ml); a field is ``None`` when the label does not give it."""

    kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    sugars_g: float | None = None
    fat_g: float | None = None
    saturated_fat_g: float | None = None
    fibre_g: float | None = None
    salt_g: float | None = None

    @property
    def has_kcal_and_protein(self) -> bool:
        """The parse-success rule: a label counts as parsed when both kcal and protein were read."""
        return self.kcal is not None and self.protein_g is not None

    @property
    def is_empty(self) -> bool:
        """True when no field was read."""
        return all(getattr(self, f.name) is None for f in fields(self))


NUTRITION_FIELDS: tuple[str, ...] = tuple(f.name for f in fields(NutritionFacts))


def parse_nutrition(raw: str) -> NutritionFacts:
    """Read the per-100 g values out of one ``valori_nutrizionali`` string.

    Among the usable sections (per-100 first, then portions scaled to 100 g),
    the first that gives both kcal and protein wins; failing that, the first
    that gives anything.

    @param raw: The attribute as stored, a JSON object of sections.
    @return: The values found; all ``None`` when the JSON is malformed or no
        section has a known basis (e.g. a mineral-water analysis).
    """
    try:
        sections = json.loads(raw)
    except ValueError:
        return NutritionFacts()
    if not isinstance(sections, dict):
        return NutritionFacts()

    per_100: list[NutritionFacts] = []
    portions: list[NutritionFacts] = []
    for header, rows in sections.items():
        if not isinstance(rows, list) or _REFERENCE_INTAKE.search(str(header)):
            continue
        pairs = [(str(k), str(v)) for row in rows if isinstance(row, dict) for k, v in row.items()]
        size = _basis(str(header), pairs)
        if size == 100:
            per_100.append(_read_section(pairs))
        elif size is not None:
            portions.append(_scale(_read_section(pairs), 100 / size))

    candidates = [_within_bounds(c) for c in per_100 + portions]
    for candidate in candidates:
        if candidate.has_kcal_and_protein:
            return candidate
    return next((c for c in candidates if not c.is_empty), NutritionFacts())


def _basis(header: str, pairs: list[tuple[str, str]]) -> float | None:
    """Grams (or ml) the section refers to: 100 for per-100 sections, the portion size, or ``None`` if unknown.

    A header with several different quantities ("per kit (17 g + 20 g) 37 g",
    "13,5g in 200ml di latte") is ambiguous unless one of them is 100.
    """
    texts = [header]
    if not _QUANTITY.search(header) and not _PER_100.search(header):
        texts = [value for label, value in pairs if label.strip().lower() == _PORTION_ROW_LABEL]
    if any(_PER_100.search(text) for text in texts):
        return 100
    quantities = {_to_float(q) for text in texts for q in _QUANTITY.findall(text)}
    if len(quantities) == 1:
        size = quantities.pop()
        return size if size > 0 else None
    return None


def _read_section(pairs: Iterable[tuple[str, str]]) -> NutritionFacts:
    """Map a section's rows to nutrients; the first row for a nutrient wins."""
    values: dict[str, float] = {}
    kcal: float | None = None
    kj: float | None = None
    for label, value in pairs:
        name = _normalise_label(label)
        if not name or name.startswith(_ENERGY_LABEL_PREFIXES):
            row_kj, row_kcal = _read_energy(label, value)
            kj = kj if kj is not None else row_kj
            kcal = kcal if kcal is not None else row_kcal
            continue
        field = _FIELD_BY_LABEL.get(name)
        if field is not None and field not in values:
            grams = _read_grams(value)
            if grams is not None:
                values[field] = grams
    if kcal is not None and kj is not None and kj < kcal:
        # "149 kJ/448 kcal": the units are swapped, since kJ is always 4.184 times kcal.
        kcal = kj
    elif kcal is None and kj is not None:
        kcal = round(kj / KJ_PER_KCAL, 1)
    return NutritionFacts(kcal=kcal, **values)


def _normalise_label(label: str) -> str:
    """Lowercase and strip decorations: "- di cui Zuccheri:" -> "zuccheri", "Grassi di cui:" -> "grassi"."""
    text = re.sub(r"\(.*?\)", " ", label.lower())
    text = re.sub(r"[*:¹²³°]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -,")
    text = re.sub(r"^di cui\b", "", text).strip(" -,")
    text = re.sub(r",?\s*di cui$", "", text)
    return text.strip()


def _read_energy(label: str, value: str) -> tuple[float | None, float | None]:
    """Return ``(kJ, kcal)`` from one energy row; either may be ``None``."""
    units_first = _ENERGY_UNITS_FIRST.search(value)
    if units_first:
        return _energy_number(units_first.group(1)), _energy_number(units_first.group(2))
    numbers = _NUMBER.findall(value)
    if re.search(r"kj\s*/\s*kcal", label, re.IGNORECASE) and len(numbers) == 2:
        # "Energia (kj/kcal)": "1248 / 302"
        return _energy_number(numbers[0]), _energy_number(numbers[1])
    kj: float | None = None
    kcal: float | None = None
    unit_before = [(n, u) for u, n in _ENERGY_UNIT_BEFORE.findall(value)]
    # "Kcal 435  Kj 1828": when the value opens with a unit, every unit precedes its number.
    pairs = unit_before if re.match(r"\s*(kcal|kj)", value, re.IGNORECASE) else _ENERGY.findall(value) or unit_before
    for number, unit in pairs:
        if unit.lower() == "kcal":
            kcal = kcal if kcal is not None else _energy_number(number)
        else:
            kj = kj if kj is not None else _energy_number(number)
    if kj is None and kcal is None and "%" not in value:
        # "Energia (Kcal)": "92 g" -- the unit is in the label, the value's "g" is a typo.
        unit_in_label = re.search(r"\((kcal|kj)\)", label, re.IGNORECASE)
        number = _NUMBER.search(value)
        if unit_in_label and number:
            if unit_in_label.group(1).lower() == "kcal":
                kcal = _energy_number(number.group())
            else:
                kj = _energy_number(number.group())
    return kj, kcal


def _read_grams(value: str) -> float | None:
    """Grams from "9,2 g", "9.2g", "g 14,5", "<0,5 g" (the bound, 0.5) or "300 mg"; ``None`` for "-", "22%"."""
    if "%" in value:
        return None
    match = _GRAMS.search(value)
    if match is None:
        return None
    grams = _to_float(match.group(1))
    unit = (match.group(2) or "g").lower()
    if unit == "mg":
        return grams / 1000
    if unit in ("µg", "mcg"):
        return grams / 1_000_000
    return grams


def _energy_number(text: str) -> float:
    if _THOUSANDS.fullmatch(text):
        text = text.replace(".", "")
    return _to_float(text.rstrip(".,"))


def _to_float(text: str) -> float:
    return float(text.replace(",", "."))


def _scale(facts: NutritionFacts, factor: float) -> NutritionFacts:
    return NutritionFacts(**{
        name: None if value is None else value * factor
        for name, value in ((n, getattr(facts, n)) for n in NUTRITION_FIELDS)
    })


def _within_bounds(facts: NutritionFacts) -> NutritionFacts:
    """Round, and drop values impossible per 100 g."""
    cleaned: dict[str, Any] = {}
    for name in NUTRITION_FIELDS:
        value = getattr(facts, name)
        if value is None:
            continue
        limit, digits = (MAX_KCAL, 1) if name == "kcal" else (MAX_GRAMS, 2)
        cleaned[name] = round(value, digits) if value <= limit else None
    return replace(NutritionFacts(), **cleaned)
