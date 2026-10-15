"""Stock of the Grocy pantry: a purchase (``grocy stock add``) and a recount (``grocy stock set``)."""

from __future__ import annotations

import math
import sqlite3
from datetime import date, datetime, timezone
from typing import Callable, Protocol

from personal_trainer.grocy.client import GrocyClient
from personal_trainer.grocy.models import ConsumedEntry, PantryProduct, StockChange
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidProductError
from personal_trainer.yazio.models import MealEntry

# Grocy's convention for "never expires": without a date Grocy would use today,
# and the product would show as expired at once.
NEVER_EXPIRES = date(2999, 12, 31)
PURCHASE = "purchase"


class StockRecordError(RuntimeError):
    """Grocy holds the recounted grams, but the diary entries they account for could not be recorded."""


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
    ) -> None:
        """
        @param client: Grocy client.
        @param pantry: Reads the products with their userfields and grams.
        @param consumed: Record of the diary entries already counted in Grocy.
        @param diary: Builds the diary reader; called only when a recount needs it,
            because building it logs in to YAZIO.
        """
        self._client = client
        self._pantry = pantry
        self._consumed = consumed
        self._diary = diary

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
            {"amount": grams, "best_before_date": _best_before(best_before), "transaction_type": PURCHASE},
        )
        return StockChange(product_id, product.name, (product.grams or 0) + grams, marked=0)

    def set_stock(self, product_id: int, grams: float, today: date, best_before: date | None = None) -> StockChange:
        """Bring a product to the grams counted at home, and record today's diary entries of it as already counted.

        The count is taken after eating, so today's entries of the product (``kind``
        ``product``, ``food_id`` equal to its ``yazio_id``) are already out of the
        package: recording them keeps ``grocy sync`` from taking them off again. A count
        equal to the grams in Grocy changes nothing there but still records the entries.

        @param product_id: Id of the product.
        @param grams: Grams counted, 0 or above.
        @param today: Day of the count; only its diary entries are recorded.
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
        product = self._counted_product(product_id, problems)
        # Read the diary before writing to Grocy: a failed YAZIO login then changes nothing.
        eaten = self._diary_entries(product, today) if product.yazio_id else []
        if product.grams != grams:
            self._client.inventory_stock(product_id, {"new_amount": grams, "best_before_date": _best_before(best_before)})
        try:
            marked = self._consumed.record(eaten)
        except sqlite3.Error as exc:
            date_option = f" --best-before {best_before.isoformat()}" if best_before else ""
            raise StockRecordError(
                f"product {product_id} is at {grams:g} g in Grocy, but today's diary entries of it could not be "
                f"recorded ({exc}): run 'pt grocy stock set {product_id} {grams:g}{date_option}' again"
            ) from exc
        return StockChange(product_id, product.name, grams, marked)

    def _diary_entries(self, product: PantryProduct, day: date) -> list[ConsumedEntry]:
        """The day's diary entries of the product, as rows of ``grocy_consumed``."""
        now = datetime.now(timezone.utc)
        return [
            ConsumedEntry(entry.entry_id, entry.day, product.id, entry.amount or 0, now)
            for entry in self._diary().meal_entries(day, day)
            # Recipes are never taken off the stock: their ingredients are not counted.
            if entry.kind == "product" and entry.food_id == product.yazio_id
        ]

    def _counted_product(self, product_id: int, problems: list[str]) -> PantryProduct:
        """The product with this id, if it keeps a quantity; raises with every problem found so far otherwise."""
        product = next((p for p in self._pantry.list_products() if p.id == product_id), None)
        if product is None:
            problems.append(f"no product with id {product_id}")
        elif product.always_home:
            problems.append(f"product {product_id} '{product.name}' is always at home and keeps no quantity")
        if problems or product is None:
            raise InvalidProductError(problems)
        return product


def _best_before(day: date | None) -> str:
    return (day or NEVER_EXPIRES).isoformat()
