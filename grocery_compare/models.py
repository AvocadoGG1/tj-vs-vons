from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(slots=True)
class ProductListing:
    store: str
    name: str
    price: Decimal | None
    unit_price: str | None
    url: str


@dataclass(slots=True)
class StoreSearchResult:
    store: str
    query: str
    listings: list[ProductListing]
    search_url: str
    error: str | None = None


@dataclass(slots=True)
class ComparisonRow:
    trader_joes: ProductListing | None
    vons: ProductListing | None
    cheaper_store: str | None
