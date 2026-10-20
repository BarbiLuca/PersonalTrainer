"""Plain data returned by ``GrocyService``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


@dataclass(frozen=True)
class UserfieldSpec:
    """A userfield of Grocy products that the pantry code reads and writes."""

    name: str
    caption: str
    type: str


@dataclass(frozen=True)
class SetupResult:
    """What ``grocy setup`` found on the instance, as labels such as ``unit g`` or ``userfield yazio``."""

    created: list[str]
    existing: list[str]


@dataclass(frozen=True)
class PantryProduct:
    """One product of the Grocy pantry, as ``grocy list`` shows it.

    ``grams`` and ``best_before_date`` are ``None`` for an ``always_home`` product, which
    keeps no quantity. Any other product out of stock has 0 g and no date.
    ``created_on`` is the local day the product was created in Grocy: ``grocy sync``
    takes off no diary entry of an earlier day. ``description`` is the note as Grocy
    stores it: plain text when written by the CLI, HTML once edited in the Grocy UI.
    ``barcodes`` are the product's barcodes (EANs), in the order they were added.
    ``opened_grams`` are the grams of the opened packages (``grocy stock open``), part of
    ``grams`` for a product that keeps a quantity; an ``always_home`` product keeps no
    closed stock, only its open package. ``opened_best_before_date`` is the nearest due date
    among them and ``opened_on`` the first day one was opened: 0 g and no dates when nothing
    is open.
    """

    id: int
    name: str
    always_home: bool
    grams: float | None
    best_before_date: date | None  # nearest due date among the stock entries
    yazio: str | None
    yazio_id: str | None
    location: str | None
    created_on: date
    description: str | None
    barcodes: tuple[str, ...] = ()
    opened_grams: float = 0
    opened_best_before_date: date | None = None
    opened_on: date | None = None


@dataclass(frozen=True)
class NewProduct:
    """A product to create with ``grocy product add``; it starts with no quantity."""

    name: str
    location: str  # name of an existing Grocy location
    yazio: str | None = None
    yazio_id: str | None = None
    always_home: bool = False
    note: str | None = None  # stored as the product description
    barcode: str | None = None  # EAN stored in the product's barcodes


@dataclass(frozen=True)
class ProductChanges:
    """The fields ``grocy product update`` changes: ``None`` keeps a field as it is.

    An empty ``yazio``, ``yazio_id`` or ``note`` clears that field.
    """

    name: str | None = None
    location: str | None = None
    yazio: str | None = None
    yazio_id: str | None = None
    always_home: bool | None = None
    note: str | None = None


@dataclass(frozen=True)
class ConsumedEntry:
    """A YAZIO diary entry already taken off the Grocy stock, one row of ``grocy_consumed``."""

    entry_id: str  # YAZIO diary entry id, the ``entry_id`` of ``meals --json``
    day: date  # day of the diary entry
    product_id: int  # Grocy product
    grams: float
    synced_at: datetime  # when it was recorded, with UTC offset


@dataclass(frozen=True)
class StockChange:
    """Outcome of ``grocy stock add`` or ``grocy stock set``."""

    product_id: int
    name: str
    grams: float  # grams in stock after the change
    marked: int  # diary entries of the sync window newly recorded as already counted (``stock set`` only)


@dataclass(frozen=True)
class OpenedPackage:
    """Outcome of ``grocy stock open``."""

    product_id: int
    name: str
    grams: float  # grams opened now
    days_after_open: int  # days the product keeps once opened, as stored on it in Grocy
    opened_grams: float  # every opened gram of the product after the opening
    opened_best_before_date: date | None  # nearest due date among the opened grams


@dataclass(frozen=True)
class Consumption:
    """A diary entry taken off the Grocy stock by ``grocy sync``, or that a dry run would take off."""

    day: date  # day of the diary entry
    entry_id: str  # YAZIO diary entry id
    product_id: int
    name: str  # Grocy product name
    grams: float  # amount of the diary entry
    taken: float  # grams taken off Grocy: below ``grams`` when the stock ran short
    left: float  # grams in stock after it
    # Taken off the open package of an always_home product: a shortfall means the package
    # is finished and the rest came from the next one, not that the product needs a recount.
    open_package: bool = False

    @property
    def missing(self) -> float:
        """Grams of the entry Grocy did not hold: above 0 means the product needs a recount, unless ``open_package``."""
        return self.grams - self.taken


class ImportOutcome(StrEnum):
    """What ``grocy import`` did with a pantry entry of ``plan_inputs.yaml``, or would do in a dry run."""

    CREATED = "created"  # new product, with its grams when the entry has a stock
    STOCKED = "stocked"  # product left with no grams by an import stopped halfway: it got them now
    EXISTING = "existing"  # a product with this name is already in Grocy: skipped
    EMPTY = "empty"  # its stock has 0 g or less left: not imported


@dataclass(frozen=True)
class ImportedEntry:
    """One pantry entry as ``grocy import`` handled it."""

    name: str
    outcome: ImportOutcome
    product_id: int | None  # ``None`` for an entry not imported, or one a dry run would create
    always_home: bool  # entry without a stock block
    grams: float | None  # grams left by the count, loaded unless EMPTY; ``None`` for always at home or EXISTING
    best_before: date | None  # ``use_by`` of the stock; ``None`` loads the never-expires date
    recorded: int  # diary entries recorded in ``grocy_consumed`` (that a dry run would record)


@dataclass(frozen=True)
class ServingValues:
    """Energy and macros of one portion of a Recipe, as the Chef computed them."""

    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float


@dataclass(frozen=True)
class RecipeIngredient:
    """One ingredient of a Recipe: a pantry product and its grams for all the portions."""

    product_id: int
    grams: float


@dataclass(frozen=True)
class NewRecipe:
    """An approved Recipe to store as a Grocy recipe with ``grocy recipe add``, checked already."""

    name: str
    base_servings: int
    day: date  # the day the Recipe was approved
    source_url: str | None
    steps: list[str]
    per_serving: ServingValues
    ingredients: list[RecipeIngredient]


@dataclass(frozen=True)
class RecipeLine:
    """One ingredient row of a Grocy recipe, as ``grocy recipe list`` shows it."""

    product_id: int
    product: str | None  # ``None`` when the product was deleted after the recipe was written
    grams: float


@dataclass(frozen=True)
class GrocyRecipe:
    """A Grocy recipe, as ``grocy recipe list`` shows it."""

    id: int
    name: str
    base_servings: float  # Grocy stores a decimal number; a whole one reads as an int
    ingredients: list[RecipeLine]
    description: str | None  # plain text when written by the CLI, HTML once edited in the Grocy UI


class EanOutcome(StrEnum):
    """What ``grocy product add --ean`` did."""

    CREATED = "created"  # new product at 0 g, with the EAN as its barcode
    EXISTING = "existing"  # a product already had the EAN among its barcodes: nothing written
    BARCODE_ADDED = "barcode_added"  # a product already had the YAZIO id of the EAN: it got the barcode


@dataclass(frozen=True)
class EanProduct:
    """The product ``grocy product add --ean`` created or found, as ``grocy list`` shows it."""

    outcome: EanOutcome
    product: PantryProduct
