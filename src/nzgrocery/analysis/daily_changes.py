"""Compare two saved days: what changed between them?

Works on any two days in processed/daily_prices (yesterday vs today, or a week apart).
Everything is matched on the same store + same product, so a price "change" always means
the same item in the same store now costs something different.

Prices used (whole cents):
    regular   original_price_cent, the everyday shelf price
    special   sale_price_cent, only when it's below the regular price
    member    club_price_cent (Club+ / Everyday Rewards style prices)
    shelf     special if there is one, else regular: what a non-member pays
Values of 0 or less, or over $1,000, are treated as missing (same rule as pricing/basket.py).

Wording rule: report neutral facts ("regular price went up 50c"), never judgements about a sale.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import pandas as pd

from ..config import Settings
from ..discovery.report import to_markdown
from ..sources import grocer

MAX_SANE_CENTS = 100_000

# What every column in the comparison tables means. Shown at the end of each report, saved as glossary.csv,
# and kept in step with docs/data_dictionary.md. "Day A" is the earlier day, "day B" the later one.
# A "listing" is one product in one store.
GLOSSARY: dict[str, list[tuple[str, str]]] = {
    "coverage": [
        ("vendor", "The chain, e.g. New World. 'unknown store' = a store id missing from the store list."),
        ("stores <day>", "How many stores had at least one price that day."),
        ("listings <day>", "How many product-in-a-store prices that day."),
        ("products <day B>", "How many different products were on sale anywhere in the chain on day B."),
    ],
    "listings": [
        ("vendor", "The chain."),
        ("in_both", "Listings found on both days: the ones whose prices can be compared."),
        ("new_on_day_b", "Listings on day B that weren't there on day A: new products, back in stock, or not collected on day A."),
        ("gone_by_day_b", "Listings on day A missing by day B: out of stock, delisted, or not collected on day B."),
        ("new_pct", "new_on_day_b as a % of all day B listings."),
        ("gone_pct", "gone_by_day_b as a % of all day A listings."),
    ],
    "moves": [
        ("vendor", "The chain."),
        ("listings_compared", "Listings on both days, so their prices can be compared."),
        ("regular_up", "Listings whose regular (everyday) price went up."),
        ("regular_down", "Listings whose regular price went down."),
        ("median_change_pct", "Typical size of a regular-price change, among listings that changed: the middle one, "
                              "as a % of day A's price. Negative = most changes were cuts."),
        ("shelf_up", "Listings whose shelf price went up. Shelf price = the special if there is one, otherwise "
                     "the regular price: what someone without a loyalty card pays."),
        ("shelf_down", "Listings whose shelf price went down. Includes new specials, so it can be much bigger "
                       "than regular_down."),
        ("specials_started", "Listings with no special on day A and a special on day B."),
        ("specials_ended", "Listings with a special on day A and none on day B."),
        ("member_prices_started", "Listings with no member (loyalty card) price on day A and one on day B."),
        ("member_prices_ended", "Listings with a member price on day A and none on day B."),
        ("refreshed_pct", "% of listings that grocer.nz updated between the two days. Low = much of day B is "
                          "carried over, so changes may be undercounted."),
    ],
    "widest_rises": [
        ("vendor", "The chain."),
        ("name, size", "The product."),
        ("stores_changed", "In how many of the chain's stores its regular price went up. Sorted by this: "
                           "the most widespread rises first."),
        ("was, now", "The typical (median) regular price across those stores, in dollars, on day A and day B."),
        ("change_pct", "Typical change, as a % of day A's price."),
    ],
    "widest_drops": [
        ("vendor, name, size", "As for widest_rises."),
        ("stores_changed", "In how many of the chain's stores its regular price went down."),
        ("was, now, change_pct", "As for widest_rises."),
    ],
}


def glossary(table: str | None = None) -> pd.DataFrame:
    """The glossary as a table: one table's columns, or every table's."""
    rows = [{"table": t, "column": c, "meaning": m} for t, cols in GLOSSARY.items() for c, m in cols
            if table in (None, t)]
    if not rows:
        raise KeyError(f"No glossary for {table!r}. Tables: {', '.join(GLOSSARY)}")
    return pd.DataFrame(rows)


def saved_days(s: Settings) -> list[str]:
    """Days that have a processed price file, oldest first."""
    root = s.root / "processed" / "daily_prices"
    if not root.exists():
        return []
    return sorted(p.name.split("=", 1)[1] for p in root.glob("snapshot_date=*") if (p / "prices.parquet").exists())


def latest_two_days(s: Settings) -> tuple[str, str]:
    days = saved_days(s)
    if len(days) < 2:
        raise ValueError(f"Need at least two saved days to compare; found {days or 'none'}.")
    return days[-2], days[-1]


def _clean_day(path: Path) -> str:
    """One row per store + product (latest update wins), with the price columns tidied."""
    ok = lambda c: f"case when {c} > 0 and {c} <= {MAX_SANE_CENTS} then {c} end"
    return f"""(
        with d as (
            select store_id, product_id, updated_at,
                   {ok('original_price_cent')} as regular,
                   {ok('sale_price_cent')} as sale_raw,
                   {ok('club_price_cent')} as member
            from read_parquet('{path.as_posix()}')
            qualify row_number() over (partition by store_id, product_id order by updated_at desc nulls last) = 1)
        select store_id, product_id, updated_at, regular, member,
               case when sale_raw is not null and (regular is null or sale_raw < regular) then sale_raw end as special,
               coalesce(case when sale_raw is not null and (regular is null or sale_raw < regular) then sale_raw end, regular) as shelf
        from d)"""


@dataclass
class DayComparison:
    day_a: str
    day_b: str
    coverage: pd.DataFrame          # stores, listings and products per retailer, each day
    listings: pd.DataFrame          # listings in both days, new on day B, gone by day B
    moves: pd.DataFrame             # per retailer: regular/shelf up and down, specials and member prices started/ended
    widest_rises: pd.DataFrame      # regular-price rises seen in the most stores
    widest_drops: pd.DataFrame      # regular-price drops seen in the most stores
    notes: list = field(default_factory=list)

    def to_markdown(self) -> str:
        parts = [f"# Price changes: {self.day_a} → {self.day_b}\n",
                 "Same product, same store, two days. Prices in dollars. Source: grocer.nz public data, used with permission.\n"]
        parts += [f"- {n}" for n in self.notes]
        for title, df, text in [
            ("1. Coverage each day", self.coverage, "How much data each day has. Big differences here mean a collection problem, not a price change."),
            ("2. Listings that appeared or disappeared", self.listings, "A listing is one product in one store."),
            ("3. What moved, by retailer", self.moves, "Counts of store + product listings. 'Median change' is across listings whose regular price changed."),
            ("4. Regular-price rises seen in the most stores", self.widest_rises, None),
            ("5. Regular-price drops seen in the most stores", self.widest_drops, None),
        ]:
            parts.append(f"\n## {title}\n")
            if text:
                parts.append(text + "\n")
            parts.append(to_markdown(df, n=25) + "\n")
        parts.append("\n## Glossary\n")
        parts.append("What each column means. Day A = " + self.day_a + ", day B = " + self.day_b +
                     ". A listing is one product in one store. Regular = everyday price; special = sale price "
                     "below regular; member = loyalty card price; shelf = special if any, else regular.\n")
        parts.append(to_markdown(glossary(), n=200) + "\n")
        return "\n".join(parts)

    def save(self, s: Settings) -> Path:
        out = s.root / "analysis" / "day_compare" / f"{self.day_a}_vs_{self.day_b}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(self.to_markdown(), encoding="utf-8")
        for name in ["coverage", "listings", "moves", "widest_rises", "widest_drops"]:
            getattr(self, name).to_csv(out / f"{name}.csv", index=False)
        glossary().to_csv(out / "glossary.csv", index=False)
        return out


def _lookup_tables(s: Settings, day_a: str, day_b: str, con: duckdb.DuckDBPyConnection) -> None:
    """Store → retailer and product names, taken from the later day's base file (earlier day as fallback)."""
    for day in (day_b, day_a):
        base = s.raw_day(day) / grocer.BASE_FILE
        if base.exists():
            bcon = grocer.open_base(base, s, name=f"compare_{day}")
            stores = grocer.stores(bcon, enabled_only=False)[["store_id", "vendor"]]
            products = bcon.execute("select id as product_id, name, brand, size from public_products").df()
            bcon.close()
            con.register("store_vendor", stores)
            con.register("product_names", products)
            return
    raise FileNotFoundError(f"No base file saved for {day_a} or {day_b}, so I can't name retailers or products.")


def compare_days(s: Settings, day_a: str | None = None, day_b: str | None = None, top_n: int = 20,
                 min_stores: int = 3) -> DayComparison:
    """Compare day_a (earlier) with day_b (later). Defaults to the two most recent saved days."""
    if not day_a or not day_b:
        day_a, day_b = latest_two_days(s)
    if day_a >= day_b:
        raise ValueError(f"day_a ({day_a}) should be earlier than day_b ({day_b}).")
    for d in (day_a, day_b):
        if not (s.processed_prices(d) / "prices.parquet").exists():
            raise FileNotFoundError(f"No processed prices for {d}. Saved days: {saved_days(s)}")

    con = duckdb.connect()
    _lookup_tables(s, day_a, day_b, con)
    con.execute(f"create temp table a as select * from {_clean_day(s.processed_prices(day_a) / 'prices.parquet')}")
    con.execute(f"create temp table b as select * from {_clean_day(s.processed_prices(day_b) / 'prices.parquet')}")
    con.execute("""
        create temp table j as
        select coalesce(a.store_id, b.store_id) as store_id, coalesce(a.product_id, b.product_id) as product_id,
               coalesce(v.vendor, 'unknown store') as vendor,
               a.store_id is not null as in_a, b.store_id is not null as in_b,
               a.regular as reg_a, b.regular as reg_b, a.shelf as shelf_a, b.shelf as shelf_b,
               a.special as sp_a, b.special as sp_b, a.member as mem_a, b.member as mem_b,
               a.updated_at as upd_a, b.updated_at as upd_b
        from a full outer join b using (store_id, product_id)
        left join store_vendor v on v.store_id = coalesce(a.store_id, b.store_id)""")

    coverage = con.execute(f"""
        select vendor,
               count(distinct store_id) filter (where in_a) as "stores {day_a}",
               count(distinct store_id) filter (where in_b) as "stores {day_b}",
               count(*) filter (where in_a) as "listings {day_a}",
               count(*) filter (where in_b) as "listings {day_b}",
               count(distinct product_id) filter (where in_b) as "products {day_b}"
        from j group by vendor order by "listings {day_b}" desc""").df()

    listings = con.execute("""
        select vendor,
               count(*) filter (where in_a and in_b) as in_both,
               count(*) filter (where in_b and not in_a) as new_on_day_b,
               count(*) filter (where in_a and not in_b) as gone_by_day_b,
               round(100.0 * count(*) filter (where in_b and not in_a) / nullif(count(*) filter (where in_b), 0), 2) as new_pct,
               round(100.0 * count(*) filter (where in_a and not in_b) / nullif(count(*) filter (where in_a), 0), 2) as gone_pct
        from j group by vendor order by in_both desc""").df()

    moves = con.execute("""
        select vendor,
               count(*) as listings_compared,
               count(*) filter (where reg_b > reg_a) as regular_up,
               count(*) filter (where reg_b < reg_a) as regular_down,
               round(median(100.0 * (reg_b - reg_a) / reg_a) filter (where reg_b <> reg_a), 1) as median_change_pct,
               count(*) filter (where shelf_b > shelf_a) as shelf_up,
               count(*) filter (where shelf_b < shelf_a) as shelf_down,
               count(*) filter (where sp_a is null and sp_b is not null) as specials_started,
               count(*) filter (where sp_a is not null and sp_b is null) as specials_ended,
               count(*) filter (where mem_a is null and mem_b is not null) as member_prices_started,
               count(*) filter (where mem_a is not null and mem_b is null) as member_prices_ended,
               round(100.0 * count(*) filter (where upd_b > upd_a) / count(*), 1) as refreshed_pct
        from j where in_a and in_b group by vendor order by listings_compared desc""").df()

    def widest(direction: str) -> pd.DataFrame:
        cmp = ">" if direction == "up" else "<"
        return con.execute(f"""
            select j.vendor, p.name, p.size,
                   count(*) as stores_changed,
                   round(median(reg_a) / 100.0, 2) as was,
                   round(median(reg_b) / 100.0, 2) as now,
                   round(median(100.0 * (reg_b - reg_a) / reg_a), 1) as change_pct
            from j left join product_names p using (product_id)
            where in_a and in_b and reg_b {cmp} reg_a
            group by j.vendor, j.product_id, p.name, p.size
            having count(*) >= {min_stores}
            order by stores_changed desc, abs(change_pct) desc
            limit {top_n}""").df()

    widest_rises, widest_drops = widest("up"), widest("down")

    notes = []
    gap = (pd.Timestamp(day_b) - pd.Timestamp(day_a)).days
    if gap > 1:
        notes.append(f"These days are {gap} days apart, so changes may have happened at any point in between.")
    total_listings = con.execute("select count(*) filter (where in_a), count(*) filter (where in_b) from j").fetchone()
    if min(total_listings) and abs(total_listings[0] - total_listings[1]) / max(total_listings) > 0.05:
        notes.append(f"Listing counts differ by more than 5% ({total_listings[0]:,} vs {total_listings[1]:,}). "
                     "Check both days collected every store before reading too much into new or gone listings.")
    con.close()
    return DayComparison(day_a, day_b, coverage, listings, moves, widest_rises, widest_drops, notes)
