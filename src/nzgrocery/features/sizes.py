"""Pack sizes and unit prices.

Everything is converted to grams, millilitres or items, so products can be compared fairly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

UNIT = {"g": ("g", 1.0), "gm": ("g", 1.0), "kg": ("g", 1000.0), "mg": ("g", 0.001),
        "ml": ("ml", 1.0), "l": ("ml", 1000.0), "ltr": ("ml", 1000.0), "litre": ("ml", 1000.0)}
_U = r"(kg|gm|mg|g|ml|ltr|litre|l)\b"


@dataclass(frozen=True)
class PackSize:
    qty: float | None          # total quantity in g, ml or items
    unit: str | None           # "g", "ml", "each" or None if unreadable
    pack_count: int = 1        # e.g. 6 for "6 x 330ml"
    approx: bool = False       # "approx 1.2kg"
    sold_by_weight: bool = False  # "per kg" items priced by weight

    @property
    def parsed(self) -> bool:
        return self.unit is not None


def parse_size(text: str | None) -> PackSize:
    s = (text or "").lower().replace(",", ".")
    m = re.search(r"(\d+)\s*x\s*(\d+(?:\.\d+)?)\s*" + _U, s)
    if m:
        base, mult = UNIT[m.group(3)]
        return PackSize(int(m.group(1)) * float(m.group(2)) * mult, base, int(m.group(1)))
    if re.search(r"per\s*kg|/\s*kg", s):
        return PackSize(1000.0, "g", 1, False, True)
    m = re.search(r"(approx\.?\s*)?(\d+(?:\.\d+)?)\s*" + _U, s)
    if m:
        base, mult = UNIT[m.group(3)]
        return PackSize(float(m.group(2)) * mult, base, 1, bool(m.group(1)))
    m = re.search(r"(\d+)\s*(pk|pack|ea|each|pce|pc|s)\b", s)
    if m:
        return PackSize(float(m.group(1)), "each", int(m.group(1)))
    if re.search(r"\beach\b|\bea\b", s):
        return PackSize(1.0, "each")
    if re.search(r"\bkg\b", s):
        return PackSize(1000.0, "g", 1, False, True)
    return PackSize(None, None)


def unit_price_cents(price_cents: int | None, size: PackSize) -> tuple[float | None, str | None]:
    """Price per 1 kg, per 1 L or per item, in cents (the same units NZ supermarkets display)."""
    if price_cents is None or price_cents <= 0 or not size.parsed or not size.qty:
        return None, None
    if size.unit == "g":
        return price_cents / size.qty * 1000, "per kg"
    if size.unit == "ml":
        return price_cents / size.qty * 1000, "per L"
    return price_cents / size.qty, "per item"
