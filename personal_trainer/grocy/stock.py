"""Stock of the Grocy pantry: a purchase (``grocy stock add``), a recount (``grocy stock set``)
and the diary sync (``grocy sync``)."""

from __future__ import annotations

import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Protocol

from personal_trainer.grocy.client import GrocyClient
from personal_trainer.grocy.models import ConsumedEntry, Consumption, OpenedPackage, PantryProduct, StockChange
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.yazio.models import MealEntry

# Grocy's convention for "never expires": without a date Grocy would use today,
# and the product would show as expired at once.
NEVER_EXPIRES = date(2999, 12, 31)
PURCHASE = "purchase"
CONSUME = "consume"


class StockRecordError(RuntimeError):
    """Grocy holds the recounted grams, but the diary entries they account for could not be recorded."""


class SyncRecordError(RuntimeError):
    """Grocy took a diary entry off the stock, but the entry could not be recorded as counted."""


class DiaryReader(Protocol):
    """The part of the YAZIO diary the stock needs; ``YazioService`` provides it."""

    def meal_entries(self, start: date, end: date) -> list[MealEntry]:
        """Every food logged in the range.

        @param start: First day.
        @param end: Last day.
        @return: Entries of the range, products, recipes and quick entries alike.
        @throws YazioError: If the diary cannot be read.
        """
        ...


class GrocyStockService:
    """Changes the grams in stock of pantry products and records the diary entries they already account for."""

    def __init__(
        self,
        client: GrocyClient,
        pantry: GrocyService,
        consumed: ConsumedRepository,
        diary: Callable[[], DiaryReader],
        sync_lookback_days: int,
    ) -> None:
        """
        @param client: Grocy client.
        @param pantry: Reads the products with their userfields and grams.
        @param consumed: Record of the diary entries already counted in Grocy.
        @param diary: Builds the diary reader; called only when a recount or a sync needs
            it, because building it logs in to YAZIO.
        @param sync_lookback_days: How many days before today the sync reads the diary from.
        """
        self._client = client
        self._pantry = pantry
        self._consumed = consumed
        self._diary = diary
        self._sync_lookback_days = sync_lookback_days

    def add_stock(self, product_id: int, grams: float, best_before: date | None = None) -> StockChange:
        """Add a purchase to a product's stock.

        @param product_id: Id of the product.
        @param grams: Grams bought, above 0.
        @param best_before: Printed date; ``None`` means the product never expires.
        @return: The product with its grams after the purchase.
        @throws InvalidProductError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or the write.
        """
        problems: list[str] = []
        if not (math.isfinite(grams) and grams > 0):
            problems.append(f"grams must be above 0, got {grams:g}")
        product = self._counted_product(product_id, problems)
        self._client.add_stock(
            product_id,
            {"amount": grams, "best_before_date": best_before_text(best_before), "transaction_type": PURCHASE},
        )
        return StockChange(product_id, product.name, (product.grams or 0) + grams, marked=0)

    def set_stock(self, product_id: int, grams: float, today: date, best_before: date | None = None) -> StockChange:
        """Bring a product to the grams counted at home, and record its diary entries up to today as already counted.

        The count is taken after eating, so every entry of the product that ``grocy sync``
        counts (``_window_entries``) is already out of the package, the days since the last
        sync included. Recording them keeps the sync from taking them off again. A count
        equal to the grams in Grocy changes nothing there but still records the entries.
        An ``always_home`` product is counted only while it has an open package, and only
        that package: 0 closes it, e.g. when it was thrown away.

        @param product_id: Id of the product.
        @param grams: Grams counted, 0 or above; for an ``always_home`` product, not above its open package.
        @param today: Day of the count, the last diary day recorded.
        @param best_before: Printed date of any grams the count adds; ``None`` means never expires.
        @return: The product with the counted grams and the number of entries newly recorded.
        @throws InvalidProductError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or the write.
        @throws YazioError: If the diary cannot be read; Grocy is not changed then.
        @throws StockRecordError: If Grocy was changed but the entries could not be recorded;
            the message names the command to run again.
        """
        problems: list[str] = []
        if not (math.isfinite(grams) and grams >= 0):
            problems.append(f"grams must be 0 or above, got {grams:g}")
        product = self._product(product_id, problems)
        if product.always_home:
            self._check_open_package_count(product, grams, problems)
        if problems:
            raise InvalidProductError(problems)
        # Read the diary before writing to Grocy: a failed YAZIO login then changes nothing.
        eaten: list[ConsumedEntry] = []
        if product.yazio_id:
            matched = self._window_entries({product.yazio_id: product}, today)
            eaten = [consumed_entry(entry, product.id) for entry, _ in matched]
        if tracked_grams(product) != grams:
            self._client.inventory_stock(product_id, {"new_amount": grams, "best_before_date": best_before_text(best_before)})
        try:
            marked = self._consumed.record(eaten)
        except sqlite3.Error as exc:
            date_option = f" --best-before {best_before.isoformat()}" if best_before else ""
            raise StockRecordError(
                f"product {product_id} is at {grams:g} g in Grocy, but its diary entries up to today could not be "
                f"recorded ({exc}): run 'pt grocy stock set {product_id} {grams:g}{date_option}' again"
            ) from exc
        return StockChange(product_id, product.name, grams, marked)

    def open_stock(
        self, product_id: int, grams: float, days_after_open: int | None = None, best_before: date | None = None
    ) -> OpenedPackage:
        """Mark grams of a product as an opened package.

        Grocy brings the due date of the opened grams to today plus the days the product
        keeps once opened, unless the printed date is nearer, and later consumptions,
        ``grocy sync`` included, take off the opened grams first. The days are a property
        of the food: given here, they are stored on the product before opening, so the next
        package opens without them.

        A product that keeps a quantity opens grams of its closed stock. An ``always_home``
        product keeps no closed stock: its package enters Grocy here, with its printed date,
        and is opened at once. Grams such a product holds closed are a package added by an
        opening that failed after the addition: they are opened instead of adding more, so a
        rerun completes it.

        @param product_id: Id of the product.
        @param grams: Grams opened, above 0; for a product that keeps a quantity, not above its closed grams.
        @param days_after_open: Days the label gives once opened, 1 or more; ``None`` uses
            the days stored on the product.
        @param best_before: Printed date of the package of an ``always_home`` product; ``None``
            means it never expires. A product that keeps a quantity got it with its purchase.
        @return: The opening, with every opened gram of the product and their nearest due date after it.
        @throws InvalidProductError: If a check fails, or no days are given nor stored; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write; days written before a refused
            opening stay on the product, and grams added for it are opened by a rerun.
        """
        problems: list[str] = []
        if not (math.isfinite(grams) and grams > 0):
            problems.append(f"grams must be above 0, got {grams:g}")
        if days_after_open is not None and days_after_open < 1:
            problems.append(f"days after opening must be 1 or more, got {days_after_open}")
        product = self._product(product_id, problems)
        stored_days = self._pantry.days_after_open(product_id)
        in_stock = self._grams_in_grocy(product)
        closed = in_stock - product.opened_grams
        if not product.always_home and best_before is not None:
            problems.append(
                f"product {product_id} '{product.name}' keeps a quantity: its printed date goes with "
                "'grocy stock add', not with the opening"
            )
        if not product.always_home and grams > closed:
            problems.append(
                f"product {product_id} '{product.name}' has {closed:g} g closed in Grocy ({in_stock:g} g in stock, "
                f"{product.opened_grams:g} g already open), not {grams:g}"
            )
        days = days_after_open or stored_days
        if not days:
            # Grocy would keep the printed date: an opened package would never get its shorter one.
            problems.append(
                f"product {product_id} '{product.name}' has no days after opening in Grocy: "
                "pass --days-after-open N, the days the label gives"
            )
        if problems:
            raise InvalidProductError(problems)
        if days != stored_days:
            self._pantry.set_days_after_open(product_id, days)
        if product.always_home and grams > closed:
            self._client.add_stock(
                product_id,
                {"amount": grams - closed, "best_before_date": best_before_text(best_before), "transaction_type": PURCHASE},
            )
        self._client.open_stock(product_id, {"amount": grams})
        after = self._product(product_id, [])
        return OpenedPackage(product_id, product.name, grams, days, after.opened_grams, after.opened_best_before_date)

    def _check_open_package_count(self, product: PantryProduct, grams: float, problems: list[str]) -> None:
        """Add the problems of a count of an ``always_home`` product: only its open package can be counted."""
        if product.opened_grams <= 0:
            problems.append(f"product {product.id} '{product.name}' is always at home and has no open package to count")
            return
        closed = self._grams_in_grocy(product) - product.opened_grams
        if closed > 0:
            # A count would take them off too, after the open package.
            problems.append(
                f"product {product.id} '{product.name}' holds {closed:g} g closed, left by an opening that failed: "
                f"run 'pt grocy stock open {product.id} {closed:g}' first"
            )
        if grams > product.opened_grams:
            problems.append(
                f"product {product.id} '{product.name}' is always at home: a count takes only its open package, "
                f"{product.opened_grams:g} g, not {grams:g}"
            )

    def _grams_in_grocy(self, product: PantryProduct) -> float:
        """Every gram Grocy holds of a product, opened or closed; ``grams`` leaves out those of an ``always_home`` one."""
        if not product.always_home:
            return product.grams or 0
        row = next((row for row in self._client.get_stock() if int(row["product_id"]) == product.id), None)
        return float(row["amount"]) if row else 0

    def sync(self, today: date, dry_run: bool = False) -> list[Consumption]:
        """Take off the Grocy stock the diary entries of pantry products not counted yet.

        An entry counts when it is a product (recipes and quick entries are never taken
        off), its ``food_id`` is the ``yazio_id`` of a product that keeps a quantity or of
        an ``always_home`` one with an open package, its day is not before the first day
        Grocy tracks (``_window_entries``), and it is not in ``grocy_consumed``. When the
        stock runs short the grams left are taken off and the entry is recorded anyway: the
        gap tells that the product needs a recount, or that the open package of an
        ``always_home`` product is finished.

        @param today: Last diary day read, the first being ``sync_lookback_days`` before it:
            a plan written ahead for a later day waits for its day.
        @param dry_run: Compute the same consumptions without writing to Grocy or to ``grocy_consumed``.
        @return: The consumptions, in diary order (day, then meal).
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a consumption; the entries taken
            off before it are recorded, so a new sync goes on from there.
        @throws YazioError: If the diary cannot be read; nothing is written then.
        @throws SyncRecordError: If an entry was taken off in Grocy but could not be recorded.
        """
        products = {p.yazio_id: p for p in self._pantry.list_products() if p.yazio_id and is_tracked(p)}
        if not products:
            # Nothing can match: skip the YAZIO login.
            return []
        already_taken = self._consumed.entry_ids()
        grams_left = {p.id: tracked_grams(p) for p in products.values()}
        consumptions: list[Consumption] = []
        for entry, product in self._window_entries(products, today):
            if entry.entry_id in already_taken:
                continue
            consumed = consumed_entry(entry, product.id)
            taken = min(consumed.grams, grams_left[product.id])
            if not dry_run:
                self._consume(product, consumed, taken)
            grams_left[product.id] -= taken
            consumptions.append(
                Consumption(
                    day=entry.day, entry_id=entry.entry_id, product_id=product.id, name=product.name,
                    grams=consumed.grams, taken=taken, left=grams_left[product.id], open_package=product.always_home,
                )
            )
        return consumptions

    def _consume(self, product: PantryProduct, entry: ConsumedEntry, taken: float) -> None:
        """Take the grams off Grocy, then record the entry at once: a consumption cannot be repeated safely."""
        if taken > 0:
            # Grocy refuses an amount above the one in stock, and 0 changes nothing.
            self._client.consume_stock(product.id, {"amount": taken, "transaction_type": CONSUME, "spoiled": False})
        try:
            self._consumed.record([entry])
        except sqlite3.Error as exc:
            raise SyncRecordError(
                f"{taken:g} g of product {product.id} '{product.name}' were taken off in Grocy for the diary entry "
                f"{entry.entry_id} of {entry.day}, but the entry could not be recorded ({exc}): the next sync will take "
                f"them off again, so recount the product after it with 'pt grocy stock set {product.id} <grams at home>'"
            ) from exc

    def _window_entries(
        self, products: dict[str, PantryProduct], today: date
    ) -> list[tuple[MealEntry, PantryProduct]]:
        """The diary entries of the sync window that belong to the products, each with its product.

        The one rule of what the stock counts, shared by the sync and the recount so the two
        cannot diverge: the diary from ``sync_lookback_days`` before today to today, product
        entries only, of a day not before the first day Grocy tracks the product (``first_tracked_day``).

        @param products: The products to match, by ``yazio_id``.
        @param today: Last diary day read.
        @return: The matching entries with their product, in diary order.
        @throws YazioError: If the diary cannot be read.
        """
        start = today - timedelta(days=self._sync_lookback_days)
        matched: list[tuple[MealEntry, PantryProduct]] = []
        for entry in self._diary().meal_entries(start, today):
            product = products.get(entry.food_id or "")
            # A plan written ahead for a later day waits for its day.
            if product is not None and is_entry_of(entry, product.yazio_id) and first_tracked_day(product) <= entry.day <= today:
                matched.append((entry, product))
        return matched

    def _counted_product(self, product_id: int, problems: list[str]) -> PantryProduct:
        """The product with this id, if it keeps a quantity; raises with every problem found so far otherwise."""
        product = self._lookup_product(product_id, problems)
        if product is not None and product.always_home:
            problems.append(f"product {product_id} '{product.name}' is always at home and keeps no quantity")
        if problems or product is None:
            raise InvalidProductError(problems)
        return product

    def _product(self, product_id: int, problems: list[str]) -> PantryProduct:
        """The product with this id, of either kind; raises with every problem found so far otherwise."""
        product = self._lookup_product(product_id, problems)
        if problems or product is None:
            raise InvalidProductError(problems)
        return product

    def _lookup_product(self, product_id: int, problems: list[str]) -> PantryProduct | None:
        """The product with this id, or ``None`` with the problem added to ``problems``."""
        product = next((p for p in self._pantry.list_products() if p.id == product_id), None)
        if product is None:
            problems.append(f"no product with id {product_id}")
        return product


def is_tracked(product: PantryProduct) -> bool:
    """Whether Grocy holds grams of a product that the diary takes off: it keeps a quantity, or it
    is ``always_home`` with an open package.

    @param product: A pantry product.
    @return: True when its diary entries are taken off the stock.
    """
    return not product.always_home or product.opened_grams > 0


def tracked_grams(product: PantryProduct) -> float:
    """The grams of a product that the diary takes off: its stock, or the open package of an ``always_home`` one.

    @param product: A pantry product.
    @return: The grams; an ``always_home`` product keeps no closed stock.
    """
    return product.opened_grams if product.always_home else product.grams or 0


def first_tracked_day(product: PantryProduct) -> date:
    """The first diary day whose entries come out of the grams Grocy holds of a product.

    @param product: A pantry product.
    @return: The day the product was created in Grocy: entries of days before came out of
        grams its first count already left out. For an ``always_home`` product, the day its
        open package was opened, if later: entries before came from an earlier, untracked package.
    """
    if product.always_home and product.opened_on is not None:
        return max(product.created_on, product.opened_on)
    return product.created_on


def is_entry_of(entry: MealEntry, yazio_id: str | None) -> bool:
    """Whether a diary entry is of the YAZIO product with this id, as the stock counts it.

    @param entry: The diary entry.
    @param yazio_id: YAZIO product id of a pantry product; ``None`` matches nothing.
    @return: True for a product entry (not a recipe nor a quick entry) of that id.
    """
    # Recipes are never taken off the stock: their ingredients are not counted.
    return yazio_id is not None and entry.kind == "product" and entry.food_id == yazio_id


def consumed_entry(entry: MealEntry, product_id: int) -> ConsumedEntry:
    """A diary entry as a row of ``grocy_consumed``, recorded now.

    @param entry: The diary entry.
    @param product_id: Grocy product its grams belong to.
    @return: The row, with the entry's amount as grams.
    """
    return ConsumedEntry(entry.entry_id, entry.day, product_id, entry.amount or 0, datetime.now(timezone.utc))


def best_before_text(day: date | None) -> str:
    """The ``best_before_date`` Grocy takes for stock added with this printed date.

    @param day: Printed date; ``None`` means the food never expires.
    @return: ISO date, ``NEVER_EXPIRES`` when no date is given.
    """
    return (day or NEVER_EXPIRES).isoformat()
