"""The price changes table ("price spells"): one row per stretch of days a price stayed the same.

Raw history has one row per store, product and day, and 91% of rows just repeat yesterday's price.
A spell squeezes each unchanged run into one row: price, valid_from, valid_to. From spells you can
rebuild the price on any day, find every drop and rise, and measure how long each lasted.
Full column definitions: docs/data_dictionary.md.

Rules:
  - Days are New Zealand dates. If a store + product has two records on one day, the later one wins.
  - Prices of $0 or less, or over $1,000, are dropped as faulty.
  - A gap of more than `max_gap_days` with no record (out of stock, delisted, or not collected)
    starts a new spell even if the price is the same, and gap_before_days says how long the gap was.
  - A "temporary drop" is a spell priced below the one before AND the one after, lasting at most
    `temporary_max_days`. That's the price pattern of a special; it says nothing about why.

Built in batches of products so it fits in Colab's memory, written as parts under
processed/price_spells/<name>/part-NNN.parquet.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import duckdb
import pandas as pd

from ..config import Settings
from ..features.brands import group_of
from ..sources import grocer
from .daily_changes import MAX_SANE_CENTS


# History can include stores that are no longer in grocer.nz's store list (most likely closed).
# Their prices are kept, under this label, and left out of per-chain results (decision log, 28 Nov 2026).
UNLISTED = "closed or unlisted store"

# A chain's history is used only if it matches the shelf well enough on the check day (decision log, 28 Nov 2026).
# Not a fixed list of chains: the data decides, every run.
MIN_MATCH_PCT = 90.0
MAX_NONE_PCT = 10.0
MIN_COMPARED = 500        # too few comparisons (e.g. one store) can't show a chain's history is reliable


def spells_dir(s: Settings, name: str) -> Path:
    return s.root / "processed" / "price_spells" / name


def spells_relation(s: Settings, name: str) -> str:
    """SQL snippet that reads a whole spells table."""
    return f"read_parquet('{(spells_dir(s, name) / '*.parquet').as_posix()}')"


def _spells_sql(files: list[Path], latest_day: str, max_gap_days: int, temporary_max_days: int) -> str:
    file_list = ", ".join(f"'{f.as_posix()}'" for f in files)
    return f"""
    with h as (
        select regexp_extract(filename, 'price_history_(\\d+)', 1)::int as product_id, store_id,
               timezone('Pacific/Auckland', updated_at)::date as day, price_cent, updated_at
        from read_parquet([{file_list}], filename=true, union_by_name=true)
        where price_cent > 0 and price_cent <= {MAX_SANE_CENTS}
        qualify row_number() over (partition by product_id, store_id, day order by updated_at desc) = 1
    ), g as (
        select *, lag(price_cent) over w as prev_price, date_diff('day', lag(day) over w, day) as gap
        from h window w as (partition by product_id, store_id order by day)
    ), k as (
        select *, sum(case when prev_price is null or price_cent <> prev_price or gap > {max_gap_days}
                           then 1 else 0 end) over (partition by product_id, store_id order by day
                                                    rows unbounded preceding) as spell_no
        from g
    ), sp as (
        select product_id, store_id, spell_no, any_value(price_cent) as price_cent,
               min(day) as valid_from, max(day) as valid_to, count(*) as days_seen,
               arg_min(gap, day) as gap_before_days
        from k group by 1, 2, 3
    ), n as (
        select *, lag(price_cent) over w as prev_price_cent, lead(price_cent) over w as next_price_cent,
               date_diff('day', valid_from, valid_to) + 1 as days_long
        from sp window w as (partition by product_id, store_id order by spell_no)
    )
    select product_id, store_id, spell_no, price_cent, valid_from, valid_to, days_long, days_seen,
           prev_price_cent, next_price_cent,
           price_cent - prev_price_cent as change_cents,
           round(100.0 * (price_cent - prev_price_cent) / prev_price_cent, 1) as change_pct,
           gap_before_days,
           case when prev_price_cent is null then 'first seen'
                when price_cent > prev_price_cent then 'up'
                when price_cent < prev_price_cent then 'down'
                else 'same after gap' end as move,
           case when price_cent < prev_price_cent and valid_to = DATE '{latest_day}' and days_long <= {temporary_max_days}
                     then 'drop still on'
                when price_cent < prev_price_cent and price_cent < next_price_cent and days_long <= {temporary_max_days}
                     then 'temporary drop'
                when price_cent < prev_price_cent then 'lasting cut' end as drop_kind,
           case when price_cent < prev_price_cent
                then round(100.0 * (prev_price_cent - price_cent) / prev_price_cent, 1) end as drop_depth_pct,
           valid_to = DATE '{latest_day}' as is_current
    from n"""


def build_spells(s: Settings, history_folder: Path, name: str, products: pd.DataFrame | None = None,
                 max_gap_days: int = 7, temporary_max_days: int = 42, batch_size: int = 25,
                 base_day: str | None = None) -> dict:
    """Turn the history files in `history_folder` into a spells table called `name`.

    products: optional table with product_id plus any of name, brand, size, staple_group, aisle
              (e.g. the staples list), joined on so the table is readable on its own. When given, ONLY
              those products are used, even if the folder holds files for others (e.g. from an earlier list).
    base_day: a saved day whose base file names the stores (default: the newest one saved).
    Rebuilds from scratch each time: raw files are the source of truth.
    """
    files = sorted(Path(history_folder).glob("price_history_*.parquet"))
    if products is not None and "product_id" in products.columns:
        # only the products on the list: the folder can also hold files from earlier lists
        wanted = {int(p) for p in products.product_id}
        found = {int(f.stem.rsplit("_", 1)[1]) for f in files}
        files = [f for f in files if int(f.stem.rsplit("_", 1)[1]) in wanted]
        missing = wanted - found
        print(f"Using {len(files)} of the history files for the {len(wanted)} products on the list"
              + (f" ({len(missing)} not downloaded yet: run the download step again)" if missing else ""))
    if not files:
        raise FileNotFoundError(f"No history files in {history_folder}")
    out = spells_dir(s, name)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    con = duckdb.connect()
    con.execute(f"set temp_directory = '{Path(s.temp_dir).as_posix()}/duckdb_spill'").fetchall()
    file_list = ", ".join(f"'{f.as_posix()}'" for f in files)
    latest = con.execute(f"""select max(timezone('Pacific/Auckland', updated_at)::date)::varchar
        from read_parquet([{file_list}])""").fetchall()[0][0]

    # labels: stores from a base file, products from the list given
    base_days = sorted(p.parent.name for p in (s.root / "raw").glob(f"*/{grocer.BASE_FILE}"))
    day = base_day or (base_days[-1] if base_days else None)
    if day:
        b = grocer.open_base(s.raw_day(day) / grocer.BASE_FILE, s, name=f"spells_{day}")
        stores = grocer.stores(b, enabled_only=False)[["store_id", "store_name", "vendor"]]
        if products is None:
            products = b.execute("select id as product_id, name, brand, size from public_products").df()
        b.close()
        stores["retailer_group"] = stores.vendor.map(group_of)
    else:
        stores = pd.DataFrame(columns=["store_id", "store_name", "vendor", "retailer_group"])
    con.register("store_info", stores)
    keep = [c for c in ["product_id", "name", "brand", "size", "staple_group", "aisle"]
            if products is not None and c in products.columns]
    prod = (products[keep].drop_duplicates("product_id").rename(columns={"name": "product_name"})
            if products is not None else pd.DataFrame({"product_id": pd.Series(dtype="int")}))
    con.register("product_info", prod)
    pcols = ", ".join(f"p.{c}" for c in prod.columns if c != "product_id")

    for i in range(0, len(files), batch_size):
        part = out / f"part-{i // batch_size:03d}.parquet"
        con.execute(f"""
            copy (select sp.*, {pcols + ', ' if pcols else ''}
                         coalesce(st.store_name, 'store ' || sp.store_id::varchar) as store_name,
                         coalesce(st.vendor, '{UNLISTED}') as vendor,
                         coalesce(st.retailer_group, '{UNLISTED}') as retailer_group
                  from ({_spells_sql(files[i:i + batch_size], latest, max_gap_days, temporary_max_days)}) sp
                  left join product_info p using (product_id)
                  left join store_info st using (store_id)
                  order by product_id, store_id, spell_no)
            to '{part.as_posix()}' (format parquet)""").fetchall()
        print(f"  {min(i + batch_size, len(files))}/{len(files)} products")

    summary = con.execute(f"""
        select count(*) as spells, count(distinct product_id) as products, count(distinct store_id) as stores,
               min(valid_from)::varchar as first_day, max(valid_to)::varchar as latest_day,
               sum(days_seen)::bigint as daily_records_squeezed,
               round(sum(days_seen) * 1.0 / count(*), 1) as days_per_spell,
               count(*) filter (where drop_kind = 'temporary drop') as temporary_drops
        from {spells_relation(s, name)}""").df().iloc[0].to_dict()
    con.close()
    summary = {k: (v.item() if hasattr(v, "item") else v) for k, v in summary.items()}
    print(f"{summary['spells']:,} spells from {summary['daily_records_squeezed']:,} daily records "
          f"({summary['days_per_spell']} days per spell), {summary['first_day']} to {summary['latest_day']}")
    return summary


def check_against_snapshot(s: Settings, name: str, day: str, carry_current: bool = True) -> pd.DataFrame:
    """Which of a day's price fields does the history price match?

    Compares each store + product's history price on `day` with that day's snapshot:
    regular (original), special (sale), member (club), shelf (special if any, else regular), lowest of all.
    History runs about a week behind my snapshots. With carry_current=True, a spell still running at the
    end of the history counts as the price on `day` too. Prices that changed in that last week then show
    as mismatches, so read this as "mostly matches", not 100%.
    """
    snap = (s.processed_prices(day) / "prices.parquet").as_posix()
    carry = f"or (is_current and DATE '{day}' > valid_to)" if carry_current else ""
    return duckdb.execute(f"""
        with h as (select product_id, store_id, vendor, price_cent from {spells_relation(s, name)}
                   where DATE '{day}' between valid_from and valid_to {carry}),
        p as (select store_id, product_id, original_price_cent o, sale_price_cent sa, club_price_cent c,
                     least(original_price_cent, coalesce(sale_price_cent, original_price_cent)) as shelf,
                     least(original_price_cent, coalesce(sale_price_cent, original_price_cent),
                           coalesce(club_price_cent, original_price_cent)) as lowest
              from read_parquet('{snap}'))
        select vendor, count(*) as compared,
               round(100 * avg(case when h.price_cent = o then 1 else 0 end), 1) as matches_regular_pct,
               round(100 * avg(case when h.price_cent = sa then 1 else 0 end), 1) as matches_special_pct,
               round(100 * avg(case when h.price_cent = c then 1 else 0 end), 1) as matches_member_pct,
               round(100 * avg(case when h.price_cent = shelf then 1 else 0 end), 1) as matches_shelf_pct,
               round(100 * avg(case when h.price_cent = lowest then 1 else 0 end), 1) as matches_lowest_pct,
               round(100 * avg(case when h.price_cent not in (o, coalesce(sa, -1), coalesce(c, -1))
                                    then 1 else 0 end), 1) as matches_none_pct
        from h join p using (store_id, product_id)
        group by vendor order by compared desc""").df()


def chain_reliability(check: pd.DataFrame, min_match: float = MIN_MATCH_PCT,
                      max_none: float = MAX_NONE_PCT, min_compared: int = MIN_COMPARED) -> pd.DataFrame:
    """Which chains' history can be trusted, decided by the data in `check` (from check_against_snapshot).

    A chain is reliable when its history matches one of the shelf prices at least `min_match` % of the time
    and matches none of them at most `max_none` % of the time, over at least `min_compared` comparisons.
    Stores no longer listed are never a chain.
    """
    cols = ["matches_regular_pct", "matches_special_pct", "matches_member_pct", "matches_shelf_pct",
            "matches_lowest_pct"]
    rows = []
    for _, r in check.iterrows():
        best = max(cols, key=lambda c: r[c])
        enough = r["compared"] >= min_compared
        ok = r["vendor"] != UNLISTED and enough and r[best] >= min_match and r["matches_none_pct"] <= max_none
        if ok:
            why = f"history matches the {best.replace('matches_', '').replace('_pct', '')} price {r[best]:g}% of the time"
        elif not enough:
            why = f"only {int(r['compared'])} comparisons (needs {min_compared})"
        else:
            why = (f"best match {r[best]:g}% (needs {min_match:g}%), no match {r['matches_none_pct']:g}% "
                   f"(allowed {max_none:g}%)")
        rows.append({"vendor": r["vendor"], "compared": r["compared"], "best_match": best.replace("matches_", "")
                     .replace("_pct", ""), "best_match_pct": r[best], "none_pct": r["matches_none_pct"],
                     "use_history": bool(ok), "why": why})
    return pd.DataFrame(rows)


def log_reliability(rel: pd.DataFrame, s: Settings, name: str, check_day: str) -> Path:
    """Add this run's chain decisions to a running log, so we can see when a chain's history becomes usable."""
    from datetime import datetime
    from ..config import NZ_TZ
    out = s.root / "analysis" / "history_reliability_log.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    row = rel.assign(table=name, check_day=check_day, logged_at_nz=datetime.now(NZ_TZ).strftime("%Y-%m-%d %H:%M"))
    row.to_csv(out, mode="a", header=not out.exists(), index=False)
    return out


def monthly_chain_prices(s: Settings, name: str, product_id: int, start: str | None = None,
                         vendors=None, smooth_months: int = 3) -> pd.DataFrame:
    """For clean charts: per chain and month, the typical price (median) and the usual range (25th-75th
    percentile) across stores and days, in dollars. One row per chain and month.

    smooth_months: a rolling median over this many months (the month and the ones before it), so specials
    coming and going don't make the line jump. 1 = no smoothing.
    """
    d = daily_prices(s, name, [product_id], start=start)
    if vendors is not None:
        d = d[d.vendor.isin(list(vendors))]
    d = d[d.vendor != UNLISTED]
    if d.empty:
        return pd.DataFrame(columns=["month", "vendor", "typical", "low", "high"])
    d["month"] = d.day.dt.to_period("M").dt.to_timestamp()
    g = d.groupby(["month", "vendor"]).price_cent
    out = pd.DataFrame({"typical": g.median(), "low": g.quantile(0.25), "high": g.quantile(0.75)}).div(100)
    out = out.reset_index().sort_values(["vendor", "month"])
    if smooth_months > 1:
        for c in ["typical", "low", "high"]:
            out[c] = (out.groupby("vendor")[c]
                      .transform(lambda x: x.rolling(smooth_months, min_periods=1).median()).round(2))
    return out.reset_index(drop=True)


def end_label_positions(last_prices: dict, min_gap: float) -> dict:
    """Spread the price labels at the end of a line chart so they don't overlap (at least `min_gap` apart)."""
    order = sorted(last_prices, key=lambda k: last_prices[k])
    placed = {}
    for k in order:
        y = last_prices[k]
        below = [placed[j] for j in placed]
        if below and y < max(below) + min_gap:
            y = max(below) + min_gap
        placed[k] = y
    return placed


def headline(monthly: pd.DataFrame) -> str:
    """One sentence for a chart title: typical price across chains, first month vs latest month."""
    if monthly.empty:
        return "No price history for this product"
    by_month = monthly.groupby("month").typical.median()
    first, last = by_month.iloc[0], by_month.iloc[-1]
    change = 100 * (last - first) / first
    return (f"Typical price ${first:.2f} in {by_month.index[0]:%b %Y} → ${last:.2f} in {by_month.index[-1]:%b %Y} "
            f"({change:+.0f}%)")


def daily_prices(s: Settings, name: str, product_ids, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Expand spells back into one row per day, for a few products (for charts). Gaps stay empty."""
    ids = ", ".join(str(int(p)) for p in product_ids)
    where = [f"product_id in ({ids})"]
    if start:
        where.append(f"valid_to >= DATE '{start}'")
    if end:
        where.append(f"valid_from <= DATE '{end}'")
    df = duckdb.execute(f"""
        select product_id, store_id, vendor, unnest(generate_series(valid_from, valid_to, interval 1 day))::date as day,
               price_cent
        from {spells_relation(s, name)} where {' and '.join(where)}""").df()
    df["day"] = pd.to_datetime(df["day"])
    if start:
        df = df[df.day >= pd.Timestamp(start)]
    if end:
        df = df[df.day <= pd.Timestamp(end)]
    return df.reset_index(drop=True)


def weekly_chain_prices(s: Settings, name: str, product_id: int, start: str | None = None) -> pd.DataFrame:
    """Median price across each chain's stores, week by week, in dollars: one column per chain."""
    d = daily_prices(s, name, [product_id], start=start)
    if d.empty:
        return d
    d["week"] = d.day.dt.to_period("W-SUN").dt.start_time
    w = d.groupby(["week", "vendor"]).price_cent.median().div(100).unstack("vendor")
    return w
