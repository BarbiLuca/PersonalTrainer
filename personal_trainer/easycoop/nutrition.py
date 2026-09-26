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
from dataclasses import dataclass, fields
from typing import Iterable

KJ_PER_KCAL = 4.184
# Labels round both energy figures, so a true swap of the units gives a
# kcal/kJ ratio near 4.184 but rarely exactly it.
SWAPPED_RATIO_TOLERANCE = 0.1

# Upper bounds per 100 g: no nutrient exceeds 100 g, and pure fat is ~900 kcal,
# with some margin because oils labelled in kJ only convert to just over 900
# (3767 kJ = 900.3 kcal). A figure above them is a typo, not a value to store.
MAX_KCAL = 950.0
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
        """The parse-success rule: a label counts as parsed when both kcal and protein were read.

        @return: True when neither ``kcal`` nor ``protein_g`` is ``None``.
        """
        return self.kcal is not None and self.protein_g is not None

    @property
    def is_empty(self) -> bool:
        """Whether the label gave nothing usable.

        @return: True when every field is ``None``.
        """
        return all(getattr(self, f.name) is None for f in fields(self))


NUTRITION_FIELDS: tuple[str, ...] = tuple(f.name for f in fields(NutritionFacts))


def parse_nutrition(raw: str) -> NutritionFacts:
    """Read the per-100 g values out of one ``valori_nutrizionali`` string.

    Portion sections, scaled to 100 g, are used only when no per-100 section
    gives any value. Among the sections of the kind used, the first that gives
    both kcal and protein wins; failing that, the first that gives anything.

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

    usable = _non_empty(per_100) or _non_empty(portions)
    return next((c for c in usable if c.has_kcal_and_protein), usable[0] if usable else NutritionFacts())


def _non_empty(sections: list[NutritionFacts]) -> list[NutritionFacts]:
    return [facts for facts in map(_within_bounds, sections) if not facts.is_empty]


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
    energy: dict[str, float] = {}
    for label, value in pairs:
        name = _normalise_label(label)
        if not name or name.startswith(_ENERGY_LABEL_PREFIXES):
            for unit, figure in _read_energy(label, value).items():
                energy.setdefault(unit, figure)
            continue
        field = _FIELD_BY_LABEL.get(name)
        if field is not None and field not in values:
            grams = _read_grams(value)
            if grams is not None:
                values[field] = grams
    return NutritionFacts(kcal=_kcal(energy.get("kj"), energy.get("kcal")), **values)


def _kcal(kj: float | None, kcal: float | None) -> float | None:
    """kcal from the label's figures: the kcal one, else kJ / 4.184; ``None`` if they contradict each other."""
    if kcal is None:
        return None if kj is None else kj / KJ_PER_KCAL
    if kj is None or kj >= kcal:
        return kcal
    # kJ below kcal is impossible as labelled. "168 kJ / 704 kcal" keeps the
    # 4.184 ratio, so the units were swapped; "149 kJ / 448 kcal" fits neither way.
    swapped = kj > 0 and abs(kcal / kj - KJ_PER_KCAL) <= SWAPPED_RATIO_TOLERANCE * KJ_PER_KCAL
    return kj if swapped else None


def _normalise_label(label: str) -> str:
    """Lowercase and strip decorations: "- di cui Zuccheri:" -> "zuccheri", "Grassi di cui:" -> "grassi"."""
    text = re.sub(r"\(.*?\)", " ", label.lower())
    text = re.sub(r"[*:¹²³°]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -,")
    text = re.sub(r"^di cui\b", "", text).strip(" -,")
    text = re.sub(r",?\s*di cui$", "", text)
    return text.strip()


def _read_energy(label: str, value: str) -> dict[str, float]:
    """The energy figures of one row, keyed ``"kj"`` / ``"kcal"``; a unit is absent when unreadable."""
    figures: dict[str, float] = {}
    for unit, number in _energy_pairs(label, value):
        figure = _energy_number(number)
        if figure is not None:
            figures.setdefault(unit, figure)
    return figures


def _energy_pairs(label: str, value: str) -> list[tuple[str, str]]:
    """``(unit, number text)`` pairs of one energy row, in the order the label gives them."""
    units_first = _ENERGY_UNITS_FIRST.search(value)
    if units_first:
        return [("kj", units_first.group(1)), ("kcal", units_first.group(2))]
    numbers = _NUMBER.findall(value)
    if re.search(r"kj\s*/\s*kcal", label, re.IGNORECASE) and len(numbers) == 2:
        # "Energia (kj/kcal)": "1248 / 302"
        return [("kj", numbers[0]), ("kcal", numbers[1])]
    unit_before = [(u.lower(), n) for u, n in _ENERGY_UNIT_BEFORE.findall(value)]
    # "Kcal 435  Kj 1828": when the value opens with a unit, every unit precedes its number.
    if re.match(r"\s*(kcal|kj)", value, re.IGNORECASE):
        return unit_before
    pairs = [(u.lower(), n) for n, u in _ENERGY.findall(value)] or unit_before
    unit_in_label = re.search(r"\((kcal|kj)\)", label, re.IGNORECASE)
    if not pairs and unit_in_label and numbers and "%" not in value:
        # "Energia (Kcal)": "92 g" -- the unit is in the label, the value's "g" is a typo.
        return [(unit_in_label.group(1).lower(), numbers[0])]
    return pairs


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


def _energy_number(text: str) -> float | None:
    """A number as labels write energy ("1.046", "314,5"); ``None`` for shapes like "1,046.5" or "1.2.3"."""
    if _THOUSANDS.fullmatch(text):
        text = text.replace(".", "")
    try:
        return _to_float(text.rstrip(".,"))
    except ValueError:
        return None


def _to_float(text: str) -> float:
    return float(text.replace(",", "."))


def _scale(facts: NutritionFacts, factor: float) -> NutritionFacts:
    return NutritionFacts(**{
        name: None if value is None else value * factor
        for name, value in ((n, getattr(facts, n)) for n in NUTRITION_FIELDS)
    })


def _within_bounds(facts: NutritionFacts) -> NutritionFacts:
    """Round, and drop values impossible per 100 g."""
    cleaned: dict[str, float] = {}
    for name in NUTRITION_FIELDS:
        value = getattr(facts, name)
        limit, digits = (MAX_KCAL, 1) if name == "kcal" else (MAX_GRAMS, 2)
        if value is not None and value <= limit:
            cleaned[name] = round(value, digits)
    return NutritionFacts(**cleaned)
