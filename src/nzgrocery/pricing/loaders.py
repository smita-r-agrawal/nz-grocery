"""Turn saved price rows into Offers for the pricing core."""
from __future__ import annotations

import math

import duckdb
import pandas as pd

from ..config import Settings
from ..features.brands import group_of
from .models import Offer


def _int(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v) else int(v)


def load_day(s: Settings, day: str, store_ids: list[int] | None = None) -> pd.DataFrame:
    """Price rows saved by the daily snapshot for one day (optionally only some stores)."""
    path = s.processed_prices(day) / "prices.parquet"
    where = f"where store_id in ({','.join(str(int(i)) for i in store_ids)})" if store_ids else ""
    return duckdb.execute(f"select * from read_parquet('{path}') {where}").df()


def offers_by_store(prices: pd.DataFrame, store_vendor: dict[int, str]) -> dict[int, dict[int, Offer]]:
    """{store_id: {product_id: Offer}}. store_vendor maps store_id -> vendor name (for member-price rules)."""
    get = lambda r, c: _int(r.get(c)) if c in r else None
    out: dict[int, dict[int, Offer]] = {}
    for r in prices.to_dict("records"):
        sid, pid = int(r["store_id"]), int(r["product_id"])
        out.setdefault(sid, {})[pid] = Offer(
            store_id=sid, product_id=pid,
            regular_cents=get(r, "original_price_cent"), sale_cents=get(r, "sale_price_cent"),
            member_cents=get(r, "club_price_cent"),
            multibuy_qty=get(r, "multibuy_quantity"), multibuy_cents=get(r, "multibuy_price_cent"),
            member_multibuy_qty=get(r, "club_multibuy_quantity"), member_multibuy_cents=get(r, "club_multibuy_price_cent"),
            retailer_group=group_of(store_vendor.get(sid, "")))
    return out
