"""One-off migration of the ``pantry`` of ``plan_inputs.yaml`` to Grocy (``grocy import``)."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Callable

from personal_trainer.grocy.client import GrocyClient
from personal_trainer.grocy.models import ImportedEntry, ImportOutcome, NewProduct, PantryProduct
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.grocy.stock import PURCHASE, DiaryReader, best_before_text, consumed_entry, is_entry_of
from personal_trainer.plan_inputs import PantryEntry, PantryStock
from personal_trainer.yazio.models import MealEntry


class ImportRecordError(RuntimeError):
    """Grocy holds the imported grams, but the diary entries they leave out could not be recorded."""


class PantryImporter:
    """Creates a Grocy product for each pantry entry, with the grams its stock has left."""

    def __init__(
        self,
        client: GrocyClient,
        pantry: GrocyService,
        consumed: ConsumedRepository,
        diary: Callable[[], DiaryReader],
    ) -> None:
        """
        @param client: Grocy client.
        @param pantry: Reads and creates the products.
        @param consumed: Record of the diary entries already counted in Grocy.
        @param diary: Builds the diary reader; called only when an entry with a stock is
            imported, because building it logs in to YAZIO.
        """
        self._client = client
        self._pantry = pantry
        self._consumed = consumed
        self._diary = diary

    def import_pantry(
        self, entries: list[PantryEntry], location: str, today: date, dry_run: bool = False
    ) -> list[ImportedEntry]:
        """Create the products of the pantry entries not yet in Grocy.

        @param entries: The ``pantry`` entries, as ``read_pantry`` gives them.
        @param location: Name of the existing Grocy location every product goes to.
        @param today: Last diary day taken off the counted grams.
        @param dry_run: Compute the same outcome without writing to Grocy or to ``grocy_consumed``.
        @return: One row per entry, in file order.
        @throws InvalidProductError: If the location or the gram unit is missing; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write; the entries done before
            it stay, and running the import again goes on from there.
        @throws YazioError: If the diary cannot be read; nothing is written then.
        @throws ImportRecordError: If a product got its grams but its diary entries could not
            be recorded; the message names the recount to run.
        """
        problems = self._pantry.product_setup_problems(location)
        if problems:
            raise InvalidProductError(problems)
        existing = {product.name.casefold(): product for product in self._pantry.list_products()}
        unloaded = self._unloaded_products(entries, existing)

        def gets_grams(entry: PantryEntry) -> bool:
            key = entry.name.casefold()
            return entry.stock is not None and (key not in existing or key in unloaded)

        diary = self._diary_entries([entry for entry in entries if gets_grams(entry)], today)
        results: list[ImportedEntry] = []
        for entry in entries:
            product = existing.get(entry.name.casefold())
            if entry.stock is not None and gets_grams(entry):
                results.append(self._import_stock(entry, entry.stock, product, diary, location, today, dry_run))
            elif product is not None:
                results.append(_imported(entry, ImportOutcome.EXISTING, product.id))
            else:
                product_id = None if dry_run else self._create(entry, location)
                results.append(_imported(entry, ImportOutcome.CREATED, product_id))
        return results

    def _unloaded_products(
        self, entries: list[PantryEntry], existing: dict[str, PantryProduct]
    ) -> dict[str, PantryProduct]:
        """Products of entries with a stock left with no grams by an import stopped halfway, by folded name.

        Such a product keeps a quantity, has none, and no diary entry was ever taken off it.
        One that the sync emptied has entries recorded, so it is not loaded again.
        """
        candidates = {
            key: product
            for entry in entries
            if entry.stock is not None
            and (product := existing.get(key := entry.name.casefold())) is not None
            and not product.always_home
            and not product.grams
        }
        if not candidates:
            # Nothing to resume: leave the database alone.
            return {}
        counted = self._consumed.product_ids()
        return {key: product for key, product in candidates.items() if product.id not in counted}

    def _import_stock(
        self,
        entry: PantryEntry,
        stock: PantryStock,
        product: PantryProduct | None,
        diary: list[MealEntry],
        location: str,
        today: date,
        dry_run: bool,
    ) -> ImportedEntry:
        """Load the grams the count of an entry has left, creating its product unless ``product`` is given."""
        # The count left out every entry of its product from `counted` on. A count taken
        # after eating has `counted` tomorrow: today's entries are not taken off, but they
        # are recorded all the same, or the first sync would take them off the count.
        first_day = min(stock.counted, today)
        matched = [meal for meal in diary if is_entry_of(meal, entry.yazio_id) and first_day <= meal.day <= today]
        eaten = sum(meal.amount or 0 for meal in matched if meal.day >= stock.counted)
        # Round off the float noise of a fractional count: 1.1 x 400 is 440.00000000000006.
        grams = round(stock.counted_grams - eaten, 2)
        if grams <= 0:
            return _imported(entry, ImportOutcome.EMPTY, product.id if product else None, grams)
        outcome = ImportOutcome.CREATED if product is None else ImportOutcome.STOCKED
        product_id = product.id if product is not None else None
        if not dry_run:
            if product_id is None:
                product_id = self._create(entry, location)
            self._load(product_id, grams, stock.use_by, matched)
        return _imported(entry, outcome, product_id, grams, recorded=len(matched))

    def _load(self, product_id: int, grams: float, use_by: date | None, matched: list[MealEntry]) -> None:
        """Add the grams to the product, then record the diary entries the count already left out."""
        self._client.add_stock(
            product_id, {"amount": grams, "best_before_date": best_before_text(use_by), "transaction_type": PURCHASE}
        )
        try:
            self._consumed.record([consumed_entry(meal, product_id) for meal in matched])
        except sqlite3.Error as exc:
            # Running the import again would skip this product, which now has stock: a recount
            # records the entries without changing the grams.
            raise ImportRecordError(
                f"product {product_id} is at {grams:g} g in Grocy, but its diary entries up to today could not be "
                f"recorded ({exc}): run 'pt grocy stock set {product_id} {grams:g}', then the import again"
            ) from exc

    def _diary_entries(self, entries: list[PantryEntry], today: date) -> list[MealEntry]:
        """The diary from the earliest count of the entries to today, read once; no YAZIO login when nothing is counted."""
        counted = [entry.stock.counted for entry in entries if entry.stock and entry.yazio_id]
        if not counted:
            return []
        return self._diary().meal_entries(min(*counted, today), today)

    def _create(self, entry: PantryEntry, location: str) -> int:
        return self._pantry.add_product(
            NewProduct(
                name=entry.name, location=location, yazio=entry.yazio, yazio_id=entry.yazio_id,
                always_home=entry.stock is None, note=entry.note,
            )
        )


def _imported(
    entry: PantryEntry, outcome: ImportOutcome, product_id: int | None, grams: float | None = None, recorded: int = 0
) -> ImportedEntry:
    return ImportedEntry(
        name=entry.name, outcome=outcome, product_id=product_id, always_home=entry.stock is None, grams=grams,
        best_before=entry.stock.use_by if entry.stock else None, recorded=recorded,
    )
