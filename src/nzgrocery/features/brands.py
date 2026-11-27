"""Retailer groups and store brands."""
from __future__ import annotations

import pandas as pd

# Which company each chain belongs to. Check against the vendor list in the data.
RETAILER_GROUP = {
    "woolworths": "Woolworths NZ", "countdown": "Woolworths NZ", "fresh choice": "Woolworths NZ",
    "supervalue": "Woolworths NZ", "super value": "Woolworths NZ",   # the data spells it "Super Value"
    "new world": "Foodstuffs", "pak'nsave": "Foodstuffs", "paknsave": "Foodstuffs", "four square": "Foodstuffs",
    "warehouse": "The Warehouse",
}

# Starting list of well-known store brands. VERIFY each against the data before relying on it.
# Seen in the 2026-11-23 data (sold only by that group): pams, pams value, pams finest, value, macro, macro organic.
KNOWN_STORE_BRANDS = {
    "pams": "Foodstuffs", "pams finest": "Foodstuffs", "pams value": "Foodstuffs", "value": "Foodstuffs",
    "woolworths": "Woolworths NZ", "macro": "Woolworths NZ", "macro organic": "Woolworths NZ",
    "essentials": "Woolworths NZ",
}

# The Warehouse sells many brands no supermarket in this data carries (Revlon, Rimmel, Technic...).
# They look "exclusive" but aren't store brands, so store-brand candidates leave this group out.
NOT_A_SUPERMARKET = {"The Warehouse"}


def group_of(vendor: str) -> str:
    v = (vendor or "").lower()
    return next((g for k, g in RETAILER_GROUP.items() if k in v), vendor)


def store_brand_candidates(brand_vendor_counts: pd.DataFrame, min_products: int = 20,
                           min_share: float = 0.95, skip_groups=frozenset(NOT_A_SUPERMARKET)) -> pd.DataFrame:
    """Brands sold almost only by one retailer group.

    Input columns: brand, vendor, products. Output: brand, only_sold_by, products, share.
    These are candidates to confirm by hand, not answers.
    """
    df = brand_vendor_counts.copy()
    df["group"] = df.vendor.map(group_of)
    g = df.groupby(["brand", "group"]).products.sum().reset_index()
    tot = g.groupby("brand").products.sum().rename("total")
    top = g.sort_values("products", ascending=False).drop_duplicates("brand").set_index("brand")
    out = top.join(tot)
    out["share"] = out.products / out.total
    out = out[(out.total >= min_products) & (out.share >= min_share) & ~out.group.isin(skip_groups)]
    return (out.reset_index().rename(columns={"group": "only_sold_by"})
            [["brand", "only_sold_by", "total", "share"]].sort_values("total", ascending=False))


def is_store_brand(brand: str | None, confirmed: dict[str, str] | None = None) -> bool:
    return (brand or "").strip().lower() in (confirmed or KNOWN_STORE_BRANDS)
