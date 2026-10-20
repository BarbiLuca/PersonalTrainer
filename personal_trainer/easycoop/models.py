"""Typed views over EasyCoop catalogue products."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any

from personal_trainer.easycoop.nutrition import NutritionFacts, parse_nutrition


@dataclass(frozen=True)
class Category:
    """One EasyCoop category, identified by its GraphQL ``uid``."""

    uid: str
    name: str


# The in-scope catalogue (decision D1 of the catalogue spec): the food
# categories under "Catalogo" plus "Integratori e benessere > Sport & Proteico".
# Enoteca and non-food categories are out on purpose.
CATALOGUE_CATEGORIES: tuple[Category, ...] = (
    Category("MTkxNTc=", "Frutta e Verdura"),
    Category("MTkyNDc=", "Pane e Pasticceria"),
    Category("MTkyNjY=", "Pasta fresca e piatti pronti"),
    Category("MTg4NjM=", "Carne e Pesce"),
    Category("MTkyNzk=", "Salumi e Formaggi"),
    Category("MTkyMDI=", "Latte, Latticini, Uova"),
    Category("MTkwMDI=", "Dispensa"),
    Category("MTkzMTM=", "Surgelati e Gelati"),
    Category("MTg4MTI=", "Acqua e Bevande"),
    Category("MTg5ODA=", "Diete speciali"),
    Category("MjgyMTY=", "Sport & Proteico"),
)


@dataclass(frozen=True)
class CatalogueProduct:
    """One product of the catalogue, with the in-scope categories it was listed in.

    Prices are in EUR. ``unit`` is the shop's price unit (``KG``, ``LT`` or
    ``PZ`` for pieces) and ``unit_size`` the package size in that unit, so
    ``price_per_unit`` is EUR per kg, per litre or per piece. For a
    ``variable_weight`` product the prices are for one package of about
    ``unit_size`` kg (the charge follows the weighed package). Attribute fields
    are ``None`` when the shop does not provide them. ``nutrition`` is the
    per-100 g reading of ``nutrition_raw``, ``None`` when the product has no label.
    ``attributes_missing`` is set when the shop's server failed on the product's
    attributes: every attribute field is then ``None`` because it is unknown, not
    because the shop lacks it (name, prices, stock and categories are still read).
    """

    sku: str
    name: str
    stock_status: str
    regular_price: float | None
    final_price: float | None
    special_price: float | None
    special_from: date | None
    special_to: date | None
    unit: str | None
    unit_size: float | None
    price_per_unit: float | None
    special_price_per_unit: float | None
    variable_weight: bool | None
    ean: str | None
    manufacturer: str | None
    brand_line: str | None
    ingredients: str | None
    allergens: str | None
    organic: bool | None
    vegan: bool | None
    gluten_free: bool | None
    nutrition_raw: str | None
    nutrition: NutritionFacts | None = None
    attributes_missing: bool = False
    categories: tuple[Category, ...] = ()

    @classmethod
    def from_api(cls, item: dict[str, Any]) -> "CatalogueProduct":
        """Map one ``products.items[]`` entry; categories are left empty for the caller to fill.

        Per-unit prices are derived from the package size in the ``tipo_misura``
        unit: ``misura_prezzo_chiaro`` for products of fixed weight, ``package_weight``
        for variable-weight ones (``peso_variabile``), whose price is for one package
        of about that weight while ``misura_prezzo_chiaro`` is always 1.000. Without
        ``package_weight`` such a product gets no per-unit price rather than a wrong
        one. The result matches the shop's own ``transparent_price`` (final price per
        unit, in cents). Variable-weight products are assumed priced in ``KG``, as all
        of them are; why ``price_per_kg`` and the weight in the name are not used:
        README, "Variable-weight products".

        ``custom_attributesV2: null`` means the shop's server failed on this
        product's attributes (see ``EasyCoopClient.get_category_products``); an
        empty ``items`` list means the product simply has none.

        @param item: Raw product with ``price_range``, the top-level promo fields and ``custom_attributesV2``.
        @return: Parsed product.
        @throws KeyError: If the item has no ``sku`` or an attribute has no ``code``.
        @throws ValueError: If a promo date is not ``YYYY-MM-DD...``.
        """
        raw_attributes = item.get("custom_attributesV2")
        attributes = _attributes(raw_attributes)
        nutrition_raw = attributes.get("valori_nutrizionali")
        variable_weight = _flag(attributes.get("peso_variabile"))
        # No fallback to misura_prezzo_chiaro: for variable weight it is 1.000, a wrong size.
        package_size = attributes.get("package_weight" if variable_weight else "misura_prezzo_chiaro")
        # Prices and promo dates are left empty here and set by with_prices, so
        # the full and the price-only sync read them the same way.
        without_prices = cls(
            sku=str(item["sku"]),
            name=str(item.get("name") or ""),
            stock_status=str(item.get("stock_status") or ""),
            regular_price=None,
            final_price=None,
            special_price=None,
            special_from=None,
            special_to=None,
            unit=attributes.get("tipo_misura"),
            unit_size=_positive_float(package_size),
            price_per_unit=None,
            special_price_per_unit=None,
            variable_weight=variable_weight,
            ean=attributes.get("ean"),
            manufacturer=attributes.get("manufacturer"),
            brand_line=attributes.get("linea"),
            ingredients=attributes.get("ingredienti"),
            allergens=attributes.get("allergeni_intolleranze"),
            organic=_flag(attributes.get("bio")),
            vegan=_flag(attributes.get("vegan")),
            gluten_free=_flag(attributes.get("senza_glutine")),
            nutrition_raw=nutrition_raw,
            nutrition=None if nutrition_raw is None else parse_nutrition(nutrition_raw),
            attributes_missing=raw_attributes is None,
        )
        return without_prices.with_prices(ProductPrices.from_api(item))

    def promo_runs_on(self, day: date) -> bool:
        """Whether the promo price applies on a day: its last day is that day or later, and its
        first day, when known, that day or earlier. ``special_price`` stays set outside those
        dates, and a promo without a last day is not provably running.

        @param day: The day to check, usually today.
        @return: True while the promo runs.
        """
        return (
            self.special_price is not None
            and self.special_to is not None
            and self.special_to >= day
            and (self.special_from is None or self.special_from <= day)
        )

    def with_prices(self, prices: "ProductPrices") -> "CatalogueProduct":
        """This product with the prices and promo dates of a price-only sync.

        The per-unit prices are recomputed from the stored package size, which
        the price-only sync does not download; everything else is kept.

        @param prices: Fresh prices of this product.
        @return: The updated product.
        """
        return replace(
            self,
            regular_price=prices.regular_price,
            final_price=prices.final_price,
            special_price=prices.special_price,
            special_from=prices.special_from,
            special_to=prices.special_to,
            price_per_unit=_per_unit(prices.regular_price, self.unit_size),
            special_price_per_unit=_per_unit(prices.special_price, self.unit_size),
        )


@dataclass(frozen=True)
class ProductPrices:
    """Prices and promo dates of one product, as read by the price-only sync (EUR)."""

    sku: str
    regular_price: float | None
    final_price: float | None
    special_price: float | None
    special_from: date | None
    special_to: date | None

    @classmethod
    def from_api(cls, item: dict[str, Any]) -> "ProductPrices":
        """Map one item of ``EasyCoopClient.get_category_prices``.

        @param item: Raw product with ``sku``, ``price_range`` and the top-level promo fields.
        @return: Parsed prices.
        @throws KeyError: If the item has no ``sku``.
        @throws ValueError: If a promo date is not ``YYYY-MM-DD...``.
        """
        prices = (item.get("price_range") or {}).get("minimum_price") or {}
        return cls(
            sku=str(item["sku"]),
            regular_price=_price(prices.get("regular_price")),
            final_price=_price(prices.get("final_price")),
            special_price=item.get("special_price"),
            # Both top-level dates are store-local: midnight of the first day, 23:59:59 of the last.
            # The special_to_date attribute holds the next midnight instead, so the attributes
            # are not used for promo dates; the top-level fields are also set for products
            # whose attributes the shop fails on.
            special_from=_day(item.get("special_from_date")),
            special_to=_day(item.get("special_to_date")),
        )


def _attributes(raw: dict[str, Any] | None) -> dict[str, str]:
    """Flatten ``custom_attributesV2`` to ``code -> text``; select attributes give their first label."""
    flat: dict[str, str] = {}
    for attribute in (raw or {}).get("items") or []:
        options = attribute.get("selected_options")
        text = options[0].get("label") if options else attribute.get("value")
        if text not in (None, ""):
            flat[attribute["code"]] = str(text)
    return flat


def _price(amount: dict[str, Any] | None) -> float | None:
    return None if not amount or amount.get("value") is None else float(amount["value"])


def _positive_float(text: str | None) -> float | None:
    if text is None:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if number > 0 else None


def _per_unit(price: float | None, unit_size: float | None) -> float | None:
    return None if price is None or unit_size is None else round(price / unit_size, 2)


def _flag(text: str | None) -> bool | None:
    return None if text is None else text == "1"


def _day(text: str | None) -> date | None:
    return None if not text else datetime.strptime(text[:10], "%Y-%m-%d").date()
