"""A pantry product from the barcode on its package (``grocy product add --ean``).

The path EAN -> Grocy barcodes -> YAZIO -> EasyCoop catalogue -> new Grocy product lives
here, so ``GrocyService`` knows neither YAZIO nor the catalogue.
"""

from __future__ import annotations

from typing import Callable, Protocol

from personal_trainer.config import YazioSearchSettings
from personal_trainer.easycoop.models import CatalogueProduct
from personal_trainer.grocy.client import GrocyApiError
from personal_trainer.grocy.models import EanOutcome, EanProduct, NewProduct, PantryProduct
from personal_trainer.grocy.service import InvalidProductError
from personal_trainer.yazio.models import ProductCandidate


class PantryProducts(Protocol):
    """The part of the Grocy pantry the EAN path needs; ``GrocyService`` provides it."""

    def product_setup_problems(self, location: str) -> list[str]:
        """What keeps products from being created at a location.

        @param location: Name of the Grocy location.
        @return: One line per problem (missing location or gram unit); empty when there is none.
        @throws GrocyError: If Grocy refuses a read.
        """
        ...

    def find_product_by_barcode(self, barcode: str) -> PantryProduct | None:
        """The product with this barcode among its barcodes.

        @param barcode: The barcode.
        @return: The product, or ``None`` when no product has it.
        @throws GrocyError: If Grocy refuses a read.
        """
        ...

    def list_products(self) -> list[PantryProduct]:
        """Every product of the pantry.

        @return: The products, with their ``yazio_id`` and barcodes.
        @throws GrocyError: If Grocy refuses a read.
        """
        ...

    def add_barcode(self, product_id: int, barcode: str) -> None:
        """Add a barcode to a product.

        @param product_id: Id of the product.
        @param barcode: The barcode.
        @throws InvalidProductError: If no product has this id; nothing is written.
        @throws GrocyError: If Grocy refuses the write.
        """
        ...

    def add_product(self, product: NewProduct) -> int:
        """Create a product with no quantity, its userfields and its barcode.

        @param product: The product to create.
        @return: Id of the created product.
        @throws InvalidProductError: If a check fails, e.g. the name is taken; nothing is written.
        @throws GrocyError: If Grocy refuses a write; the product is deleted again.
        """
        ...


class YazioProducts(Protocol):
    """The YAZIO lookup the EAN path needs; ``YazioService`` provides it."""

    def find_product_by_ean(self, ean: str, settings: YazioSearchSettings) -> ProductCandidate | None:
        """The YAZIO product carrying a barcode.

        @param ean: Barcode digits.
        @param settings: Parameters of the YAZIO search.
        @return: The product, or ``None`` when YAZIO has none with this EAN.
        @throws YazioError: If the search or a detail read fails.
        """
        ...


class CatalogueByEan(Protocol):
    """The catalogue lookup the EAN path needs; ``CatalogueService`` provides it."""

    def find_by_ean(self, ean: str) -> list[CatalogueProduct]:
        """Catalogue products with a barcode.

        @param ean: Barcode digits.
        @return: The products ordered by sku; empty when none has it.
        @throws sqlite3.Error: If the catalogue cannot be read.
        """
        ...


class EanProductService:
    """Finds a pantry product by EAN, or creates it already mapped to its YAZIO product."""

    def __init__(
        self,
        pantry: PantryProducts,
        catalogue: CatalogueByEan,
        yazio: Callable[[], YazioProducts],
        search_settings: YazioSearchSettings,
    ) -> None:
        """
        @param pantry: Reads and writes the Grocy products.
        @param catalogue: Reads the local EasyCoop catalogue.
        @param yazio: Builds the YAZIO product finder; called only when the EAN is not
            among the Grocy barcodes, because building it logs in to YAZIO.
        @param search_settings: ``sex``, ``countries`` and ``locales`` of the YAZIO search.
        """
        self._pantry = pantry
        self._catalogue = catalogue
        self._yazio = yazio
        self._search_settings = search_settings

    def find_or_add_product(
        self, ean: str, location: str, name: str | None = None, always_home: bool = False, note: str | None = None
    ) -> EanProduct:
        """The pantry product with this EAN: found among the Grocy barcodes or by its YAZIO id, or created.

        Checked in order, each step only when the previous one finds nothing: a product with
        the EAN among its barcodes is returned as it is; a product with the ``yazio_id`` of
        the YAZIO product carrying the EAN gets the EAN as a barcode; otherwise a product is
        created at 0 g with the EAN as its barcode, mapped to the YAZIO product when YAZIO
        has one, else named after the catalogue product with that EAN.

        @param ean: Barcode digits, as printed on the package.
        @param location: Name of the Grocy location of a new product; checked even when the
            product exists, like every other input.
        @param name: Name of a new product; ``None`` takes the YAZIO name, else the catalogue's.
        @param always_home: A new product is always at home (no quantity kept).
        @param note: Description of a new product.
        @return: The product as ``grocy list`` shows it, and what was done.
        @throws InvalidProductError: If the EAN is not digits, the location or the gram unit is
            missing, a new product's name is taken, or neither YAZIO nor the catalogue has the
            EAN; nothing is written.
        @throws GrocyError: If Grocy refuses a read or a write (see ``GrocyService.add_product``).
        @throws YazioError: If the YAZIO search fails; nothing is written.
        @throws sqlite3.Error: If the catalogue cannot be read; nothing is written.
        """
        code = ean.strip()
        problems = [] if code.isdecimal() and code.isascii() else [f"{code!r} is not an EAN: digits only"]
        problems += self._pantry.product_setup_problems(location)
        if problems:
            raise InvalidProductError(problems)

        existing = self._pantry.find_product_by_barcode(code)
        if existing is not None:
            return EanProduct(EanOutcome.EXISTING, existing)
        found = self._yazio().find_product_by_ean(code, self._search_settings)
        if found is not None:
            mapped = next((p for p in self._pantry.list_products() if p.yazio_id == found.product_id), None)
            if mapped is not None:
                self._pantry.add_barcode(mapped.id, code)
                return EanProduct(EanOutcome.BARCODE_ADDED, self._read_back(code))
            new = NewProduct(name or found.name, location, found.diary_name, found.product_id, always_home, note, code)
        else:
            catalogue_matches = self._catalogue.find_by_ean(code)
            if not catalogue_matches:
                raise InvalidProductError([f"EAN {code} is neither in YAZIO nor in the EasyCoop catalogue"])
            new = NewProduct(name or catalogue_matches[0].name, location, always_home=always_home, note=note, barcode=code)
        self._pantry.add_product(new)
        return EanProduct(EanOutcome.CREATED, self._read_back(code))

    def _read_back(self, ean: str) -> PantryProduct:
        """The product just given this barcode, read again from Grocy."""
        product = self._pantry.find_product_by_barcode(ean)
        if product is None:
            raise GrocyApiError(f"Grocy accepted barcode {ean} but lists no product with it")
        return product
