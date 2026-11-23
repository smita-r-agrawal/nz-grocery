"""Plain data shapes for pricing. No UI, no database: easy to send as JSON to a web or mobile app.

All money is in whole cents (ints) to avoid rounding errors.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Offer:
    """One product's prices at one store on one day."""
    store_id: int
    product_id: int
    regular_cents: int | None
    sale_cents: int | None = None
    member_cents: int | None = None            # needs the retailer group's loyalty card
    multibuy_qty: int | None = None            # e.g. 3 for ...
    multibuy_cents: int | None = None          # ... $10.00 -> 1000
    member_multibuy_qty: int | None = None
    member_multibuy_cents: int | None = None
    retailer_group: str | None = None          # e.g. "Foodstuffs", "Woolworths NZ"


@dataclass(frozen=True)
class BasketItem:
    product_id: int
    quantity: int = 1


@dataclass
class LineQuote:
    product_id: int
    quantity: int
    total_cents: int
    regular_total_cents: int | None
    rule: str                  # which price was used: regular, sale, member, multibuy, member multibuy
    note: str = ""

    @property
    def saving_cents(self) -> int:
        return max(0, (self.regular_total_cents or self.total_cents) - self.total_cents)


@dataclass
class StoreQuote:
    store_id: int
    total_cents: int
    lines: list[LineQuote] = field(default_factory=list)
    missing: list[int] = field(default_factory=list)      # product_ids this store doesn't have (or has a bad price for)

    @property
    def found(self) -> int:
        return len(self.lines)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["found"] = self.found
        return d
