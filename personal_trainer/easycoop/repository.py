"""SQLite persistence for the EasyCoop catalogue.

The tables live in the same file as the body measurements
(``PERSONAL_TRAINER_DB``). The advisor also reads them with plain SQL, so the
column comments below are the schema documentation.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from personal_trainer.easycoop.models import Category, CatalogueProduct
from personal_trainer.easycoop.nutrition import NUTRITION_FIELDS, NutritionFacts

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS catalogue_products (
        sku                    TEXT PRIMARY KEY,  -- EasyCoop sku
        name                   TEXT NOT NULL,
        stock_status           TEXT NOT NULL,     -- IN_STOCK or OUT_OF_STOCK (online warehouse, not the store shelf)
        regular_price          REAL,              -- EUR, full price
        final_price            REAL,              -- EUR, price charged today (promo or bundle discount applied)
        special_price          REAL,              -- EUR, promo price, NULL without a promo
        special_from           TEXT,              -- ISO date, first day of the promo
        special_to             TEXT,              -- ISO date, last day of the promo
        unit                   TEXT,              -- price unit: KG, LT or PZ (piece)
        unit_size              REAL,              -- package size in `unit`, e.g. 0.15 for a 150 g pot; the
                                                  -- estimated weight when variable_weight = 1
        price_per_unit         REAL,              -- EUR per kg / litre / piece, from regular_price
        special_price_per_unit REAL,              -- EUR per kg / litre / piece, from special_price
        variable_weight        INTEGER,           -- 1 if sold by actual weight (loose fresh items): regular,
                                                  -- final and special price are for one package of about
                                                  -- unit_size kg, not per kg; price_per_unit is the EUR/kg
        ean                    TEXT,
        manufacturer           TEXT,
        brand_line             TEXT,              -- product line, e.g. FIOR FIORE, VIVI VERDE
        ingredients            TEXT,
        allergens              TEXT,
        organic                INTEGER,           -- 0/1, NULL when unknown
        vegan                  INTEGER,           -- 0/1, NULL when unknown
        gluten_free            INTEGER,           -- 0/1, NULL when unknown
        nutrition_raw          TEXT,              -- `valori_nutrizionali` JSON string as sent by the shop, unparsed
        attributes_missing     INTEGER NOT NULL,  -- 1 if the shop's server failed on this product's attributes: every
                                                  -- column from unit to nutrition_raw is then NULL as unknown, not absent
        -- Parsed from nutrition_raw, per 100 g (or 100 ml). NULL when the label does not give
        -- the value or cannot be read; all NULL when nutrition_raw is NULL. `catalog reparse`
        -- recomputes them from nutrition_raw without the network.
        kcal                   REAL,
        protein_g              REAL,
        carbs_g                REAL,
        sugars_g               REAL,
        fat_g                  REAL,
        saturated_fat_g        REAL,
        fibre_g                REAL,
        salt_g                 REAL               -- a "<0,5 g" label is stored as its bound, 0.5
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS catalogue_product_categories (
        sku           TEXT NOT NULL REFERENCES catalogue_products (sku),
        category_uid  TEXT NOT NULL,  -- in-scope top-level category the product is listed in
        category_name TEXT NOT NULL,
        PRIMARY KEY (sku, category_uid)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS catalogue_syncs (
        kind      TEXT PRIMARY KEY,  -- 'full' (whole catalogue) or 'prices' (`catalog sync --prices-only`)
        synced_at TEXT NOT NULL      -- ISO timestamp with UTC offset of the last successful sync of that kind
    )
    """,
)

_PRODUCT_COLUMNS = (
    "sku", "name", "stock_status", "regular_price", "final_price", "special_price", "special_from", "special_to",
    "unit", "unit_size", "price_per_unit", "special_price_per_unit", "variable_weight", "ean", "manufacturer",
    "brand_line", "ingredients", "allergens", "organic", "vegan", "gluten_free", "nutrition_raw", "attributes_missing",
)
# Every stored column: the product fields, then the parsed nutrition per 100 g.
_COLUMNS = (*_PRODUCT_COLUMNS, *NUTRITION_FIELDS)
# What the price-only sync rewrites; everything else stays as the last full sync left it.
_PRICE_COLUMNS = (
    "regular_price", "final_price", "special_price", "special_from", "special_to", "price_per_unit",
    "special_price_per_unit",
)
_DATE_COLUMNS = {"special_from", "special_to"}
_FLAG_COLUMNS = {"variable_weight", "organic", "vegan", "gluten_free", "attributes_missing"}
FULL_SYNC = "full"
PRICES_SYNC = "prices"
OUT_OF_STOCK = "OUT_OF_STOCK"


class CatalogueRepository:
    """Replace and read the local catalogue copy. One row per sku; categories in a side table."""

    def __init__(self, db_path: Path) -> None:
        """
        @param db_path: SQLite file, shared with the other local data.
        """
        self._path = db_path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        for statement in _SCHEMA:
            conn.execute(statement)
        return conn

    def replace_all(self, products: Sequence[CatalogueProduct], synced_at: datetime) -> None:
        """Swap the whole catalogue for ``products`` and record the full-sync time, in one transaction.

        If any write fails the transaction rolls back and the previous copy stays as it was.

        @param products: The complete catalogue, one entry per sku.
        @param synced_at: When the sync finished.
        @throws sqlite3.Error: If the database cannot be written; nothing is changed then.
        """
        placeholders = ", ".join("?" for _ in _COLUMNS)
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM catalogue_product_categories")
            conn.execute("DELETE FROM catalogue_products")
            for product in products:
                conn.execute(
                    f"INSERT INTO catalogue_products ({', '.join(_COLUMNS)}) VALUES ({placeholders})",
                    [_to_column(c, getattr(product, c)) for c in _PRODUCT_COLUMNS] + _nutrition_values(product.nutrition),
                )
                conn.executemany(
                    "INSERT INTO catalogue_product_categories (sku, category_uid, category_name) VALUES (?, ?, ?)",
                    [(product.sku, c.uid, c.name) for c in product.categories],
                )
            _record_sync(conn, FULL_SYNC, synced_at)

    def update_prices(self, products: Sequence[CatalogueProduct], synced_at: datetime) -> None:
        """Overwrite the price and promo columns of the given products and record the price-only sync time.

        One transaction: if any write fails nothing is changed. Every other column,
        the categories and the full-sync time are left as they are.

        @param products: Products carrying the new prices; skus not stored are ignored.
        @param synced_at: When the price-only sync finished.
        @throws sqlite3.Error: If the database cannot be written; nothing is changed then.
        """
        assignments = ", ".join(f"{c} = ?" for c in _PRICE_COLUMNS)
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                f"UPDATE catalogue_products SET {assignments} WHERE sku = ?",
                [[*(_to_column(c, getattr(p, c)) for c in _PRICE_COLUMNS), p.sku] for p in products],
            )
            _record_sync(conn, PRICES_SYNC, synced_at)

    def list_products(self) -> list[CatalogueProduct]:
        """Every stored product with its categories, ordered by sku.

        @return: The local catalogue.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._select_products("", [])

    def search_products(
        self,
        words: Sequence[str] = (),
        category_uid: str | None = None,
        ingredient: str | None = None,
        manufacturer: str | None = None,
        include_out_of_stock: bool = False,
    ) -> list[CatalogueProduct]:
        """Stored products matching the text, category, ingredient, manufacturer and stock filters, ordered by sku.

        @param words: Every word must appear in the name, in any case (ASCII letters) and order.
        @param category_uid: Keep only products listed in this category; ``None`` for all.
        @param ingredient: Text that must appear in the ingredient list, as one phrase, in any case
            (ASCII letters); ``None`` for all. Products without an ingredient list never match.
        @param manufacturer: Text that must appear in the manufacturer's name, in any case (ASCII
            letters); ``None`` for all.
        @param include_out_of_stock: Keep products the online warehouse has run out of.
        @return: The matching products, with all their categories.
        @throws sqlite3.Error: If the database cannot be read.
        """
        conditions: list[str] = []
        params: list[Any] = []
        contains = [("name", word) for word in words]
        contains += [(column, text) for column, text in (("ingredients", ingredient), ("manufacturer", manufacturer)) if text]
        for column, text in contains:
            conditions.append(f"{column} LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(text)}%")
        if category_uid is not None:
            conditions.append("sku IN (SELECT sku FROM catalogue_product_categories WHERE category_uid = ?)")
            params.append(category_uid)
        if not include_out_of_stock:
            conditions.append("stock_status != ?")
            params.append(OUT_OF_STOCK)
        return self._select_products(" AND ".join(conditions), params)

    def find_by_ean(self, ean: str) -> list[CatalogueProduct]:
        """Stored products with this barcode, out of stock included, ordered by sku.

        @param ean: Barcode, compared as stored text.
        @return: The products; several skus can share one EAN, none when it is not stored.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._select_products("ean = ?", [ean])

    def find_by_skus(self, skus: Iterable[str]) -> list[CatalogueProduct]:
        """Stored products with these skus, out of stock included, ordered by sku.

        @param skus: EasyCoop skus; those not stored are left out.
        @return: The products found.
        @throws sqlite3.Error: If the database cannot be read.
        """
        wanted = sorted(set(skus))
        if not wanted:
            return []
        return self._select_products(f"sku IN ({', '.join('?' for _ in wanted)})", wanted)

    def _select_products(self, where: str, params: Sequence[Any]) -> list[CatalogueProduct]:
        """Products matching an SQL condition on ``catalogue_products`` (empty for all), ordered by sku."""
        where_clause = f"WHERE {where}" if where else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"SELECT {', '.join(_COLUMNS)} FROM catalogue_products {where_clause} ORDER BY sku", params
            ).fetchall()
            categories: dict[str, list[Category]] = {}
            for sku, uid, name in conn.execute(
                "SELECT sku, category_uid, category_name FROM catalogue_product_categories ORDER BY sku, rowid"
            ):
                categories.setdefault(sku, []).append(Category(uid, name))
        products = []
        for row in rows:
            fields = {c: _from_column(c, v) for c, v in zip(_PRODUCT_COLUMNS, row)}
            nutrition = NutritionFacts(**dict(zip(NUTRITION_FIELDS, row[len(_PRODUCT_COLUMNS):])))
            products.append(CatalogueProduct(
                **fields,
                nutrition=None if fields["nutrition_raw"] is None else nutrition,
                categories=tuple(categories.get(fields["sku"], ())),
            ))
        return products

    def nutrition_labels(self) -> list[tuple[str, str]]:
        """The stored raw nutrition labels, for re-parsing without the network.

        @return: ``(sku, nutrition_raw)`` of every product that has a label, ordered by sku.
        @throws sqlite3.Error: If the database cannot be read.
        """
        with closing(self._connect()) as conn:
            return conn.execute(
                "SELECT sku, nutrition_raw FROM catalogue_products WHERE nutrition_raw IS NOT NULL ORDER BY sku"
            ).fetchall()

    def update_nutrition(self, facts_by_sku: Mapping[str, NutritionFacts]) -> None:
        """Overwrite the parsed nutrition columns of the given products, in one transaction.

        Everything else, including the raw label and the sync times, is left as it is.

        @param facts_by_sku: New per-100 g values keyed by sku; unknown skus are ignored.
        @throws sqlite3.Error: If the database cannot be written; nothing is changed then.
        """
        assignments = ", ".join(f"{c} = ?" for c in NUTRITION_FIELDS)
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                f"UPDATE catalogue_products SET {assignments} WHERE sku = ?",
                [[*_nutrition_values(facts), sku] for sku, facts in facts_by_sku.items()],
            )

    def last_full_sync(self) -> datetime | None:
        """When the last successful full sync finished.

        @return: The timestamp, or ``None`` if the catalogue was never synced.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._last_sync(FULL_SYNC)

    def last_prices_sync(self) -> datetime | None:
        """When the last successful price-only sync finished; a full sync does not change it.

        @return: The timestamp, or ``None`` if prices were never refreshed on their own.
        @throws sqlite3.Error: If the database cannot be read.
        """
        return self._last_sync(PRICES_SYNC)

    def _last_sync(self, kind: str) -> datetime | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT synced_at FROM catalogue_syncs WHERE kind = ?", (kind,)).fetchone()
        return None if row is None else datetime.fromisoformat(row[0])


def _record_sync(conn: sqlite3.Connection, kind: str, synced_at: datetime) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO catalogue_syncs (kind, synced_at) VALUES (?, ?)",
        (kind, synced_at.isoformat(timespec="seconds")),
    )


def _escape_like(word: str) -> str:
    """Make ``%`` and ``_`` in user text match themselves in a LIKE pattern."""
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _nutrition_values(facts: NutritionFacts | None) -> list[float | None]:
    return [None if facts is None else getattr(facts, c) for c in NUTRITION_FIELDS]


def _to_column(column: str, value: Any) -> Any:
    if value is None:
        return None
    if column in _DATE_COLUMNS:
        return value.isoformat()
    if column in _FLAG_COLUMNS:
        return int(value)
    return value


def _from_column(column: str, value: Any) -> Any:
    if value is None:
        return None
    if column in _DATE_COLUMNS:
        return date.fromisoformat(value)
    if column in _FLAG_COLUMNS:
        return bool(value)
    return value
