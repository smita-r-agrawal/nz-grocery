"""One function per discovery question. Notebook 02 calls them one cell at a time.

Each function takes a Discovery context, writes findings to the report, and returns a DataFrame
so the notebook can dig deeper.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..config import Settings
from ..features import brands as B
from ..features import sizes as S
from ..features import tags as T
from ..sources import grocer
from .profile import profile_relation, profile_tables
from .report import Report


@dataclass
class Discovery:
    settings: Settings
    out_dir: Path
    files_dir: Path
    report: Report = field(default_factory=Report)
    con: object = None
    products: pd.DataFrame | None = None
    text_cols: list[str] = field(default_factory=list)

    @property
    def prices_dir(self) -> Path:
        return self.files_dir / "prices"

    @property
    def history_dir(self) -> Path:
        return self.out_dir / "history"

    def tables(self) -> set[str]:
        return grocer.tables(self.con)

    def cols(self, table: str) -> list[str]:
        return grocer.columns(self.con, table)


def start(settings: Settings, day: str, reuse_snapshot_day: str | None = None) -> Discovery:
    out = settings.discovery_dir(day)
    files = settings.raw_day(reuse_snapshot_day) if reuse_snapshot_day else out / "files"
    d = Discovery(settings, out, files)
    base = grocer.fetch_base(settings, files)
    d.con = grocer.open_base(base, settings, name="discovery")
    return d


# 1 ---------------------------------------------------------------------------
def column_inventory(d: Discovery) -> pd.DataFrame:
    inv = profile_tables(d.con, d.tables())
    d.out_dir.mkdir(parents=True, exist_ok=True)
    inv.to_csv(d.out_dir / "column_inventory.csv", index=False)
    d.report.note("1. Every column (full list in column_inventory.csv)", inv)
    return inv


# 2 ---------------------------------------------------------------------------
def retailers(d: Discovery) -> pd.DataFrame:
    has_enabled = "is_enabled" in d.cols("public_stores")
    enabled = "sum(case when coalesce(s.is_enabled, true) then 1 else 0 end)" if has_enabled else "count(s.id)"
    v = d.con.execute(f"""
        select v.id as vendor_id, v.name as vendor, count(s.id) as stores, {enabled} as enabled
        from public_vendors v left join public_stores s on s.vendor_id = v.id
        group by 1, 2 order by stores desc""").df()
    v["group"] = v.vendor.map(B.group_of)
    d.report.note("2. Retailers and stores", v,
                  "Look for The Warehouse and smaller chains. Store columns: `" + ", ".join(d.cols("public_stores")) + "`")
    d.report.feature("retailer_group", "vendor name", 1.0, "derived", "check RETAILER_GROUP in features/brands.py")
    return v


def fetch_sample_prices(d: Discovery, stores_per_vendor: int = 2) -> pd.DataFrame:
    """Download today's prices for a few stores per retailer, and set up the `prices` / `priced` views."""
    enabled = "where coalesce(is_enabled, true)" if "is_enabled" in d.cols("public_stores") else ""
    sample = d.con.execute(f"""
        select id as store_id from (
            select s.*, row_number() over (partition by vendor_id order by id) rn from public_stores s {enabled})
        where rn <= {int(stores_per_vendor)}""").df()
    grocer.fetch_store_prices(d.settings, sample.store_id, d.prices_dir, progress_every=0)
    d.con.execute(f"create or replace temp view prices as select * from {grocer.prices_relation(d.prices_dir)}")
    d.con.execute("""create or replace temp view priced as
        select p.*, s.name as store_name, v.name as vendor
        from prices p join public_stores s on s.id = p.store_id join public_vendors v on v.id = s.vendor_id""")
    prof = profile_relation(d.con, "prices (sample stores)", "prices")
    d.report.note("Price file columns", prof)
    return prof


# 3 ---------------------------------------------------------------------------
def brands(d: Discovery) -> pd.DataFrame:
    if "brand" not in d.cols("public_products"):
        d.report.note("3. Brands", text="No `brand` column: brand would have to come from product names.")
        d.report.feature("brand", "products.brand", None, "not in data", "fall back to product names")
        return pd.DataFrame()
    bv = d.con.execute("""
        select coalesce(nullif(trim(pr.brand), ''), '(no brand)') as brand, v.name as vendor,
               count(distinct pr.id) as products
        from prices p join public_products pr on pr.id = p.product_id
        join public_stores s on s.id = p.store_id join public_vendors v on v.id = s.vendor_id
        group by 1, 2""").df()
    cand = B.store_brand_candidates(bv)
    d.report.note("3a. Possible store brands (sold almost only by one supermarket group, 20+ products)", cand,
                  "Candidates only: confirm by hand, then record them in KNOWN_STORE_BRANDS. "
                  "The Warehouse is left out: its exclusive brands are mostly not store brands. "
                  "Counted on the sample stores only, so a brand stocked elsewhere may still show here.")
    known = cand[cand.brand.str.lower().isin(B.KNOWN_STORE_BRANDS)]
    d.report.note("3b. Known store brands found", known)
    filled = d.con.execute("select avg(case when nullif(trim(brand), '') is not null then 1 else 0 end) "
                           "from public_products").fetchone()[0]
    d.report.feature("brand", "products.brand", filled, "available")
    d.report.feature("is_store_brand", "brand + which group sells it", filled, "derived", "needs confirmed list")
    return cand


# 4-5 -------------------------------------------------------------------------
def load_products(d: Discovery) -> pd.DataFrame:
    desc = d.con.execute("describe public_products").df()
    all_text = [c for c, t in desc[["column_name", "column_type"]].itertuples(index=False) if "VARCHAR" in t.upper()]
    d.text_cols = T.descriptive_columns(all_text)
    for c in [c for c in all_text if c not in d.text_cols]:
        vc = d.con.execute(f'select "{c}" as value, count(*) as products from public_products group by 1 order by 2 desc limit 15').df()
        d.report.note(f"Values in products.{c}", vc, "A short list of values often means a useful category.")
        fill = d.con.execute(f'select avg(case when "{c}" is not null then 1 else 0 end) from public_products').fetchone()[0]
        d.report.feature(f"products.{c}", f"products.{c}", fill, "available")
    cols = ", ".join(f'"{c}"' for c in ["id", *all_text])
    p = d.con.execute(f"select {cols} from public_products").df()
    p["text"] = p[d.text_cols].fillna("").astype(str).agg(" ".join, axis=1)
    d.products = p
    return p


def origin_and_labels(d: Discovery) -> pd.DataFrame:
    p = d.products if d.products is not None else load_products(d)
    tags = T.tag_frame(p.text)
    first = d.text_cols[0]
    rows = []
    for tag in tags.columns:
        hit = tags[tag]
        rows.append({"tag": tag, "products": int(hit.sum()), "share_pct": round(100 * hit.mean(), 2),
                     "examples": " | ".join(p.loc[hit, first].astype(str).head(3))})
        d.report.feature(f"tag_{tag}", "product text: " + ", ".join(d.text_cols), hit.mean(),
                         "derived (keyword)" if hit.any() else "not found")
    out = pd.DataFrame(rows)
    d.report.note("4-5. Origin, labels and packaging in product text", out,
                  "Keyword matches only: check examples. Origin is legally required for fresh fruit, vegetables, "
                  "meat and fish, but it may be on labels and websites rather than in this data.")
    countries = T.country_mentioned(p.text).value_counts().rename_axis("country").reset_index(name="products")
    d.report.note("Countries mentioned", countries.head(20))
    return out


# 6 ---------------------------------------------------------------------------
def pack_sizes(d: Discovery) -> pd.DataFrame:
    p = d.products if d.products is not None else load_products(d)
    col = "size" if "size" in p.columns else d.text_cols[0]
    parsed = p[col].map(S.parse_size)
    sizes = pd.DataFrame({"size_qty": parsed.map(lambda x: x.qty), "size_unit": parsed.map(lambda x: x.unit),
                          "pack_count": parsed.map(lambda x: x.pack_count), "approx": parsed.map(lambda x: x.approx),
                          "sold_by_weight": parsed.map(lambda x: x.sold_by_weight)}, index=p.index)
    d.products = pd.concat([p.drop(columns=[c for c in sizes.columns if c in p.columns]), sizes], axis=1)
    # products.unit says how it's sold: 'kg' = priced by weight (loose fruit, deli, meat)
    if "unit" in p.columns:
        sizes["sold_by_weight"] = sizes.sold_by_weight.fillna(False).astype(bool) | p["unit"].astype(str).str.lower().eq("kg")
        d.products["sold_by_weight"] = sizes.sold_by_weight
    rate = sizes.size_unit.notna().mean()
    has_size = p[col].notna() & p[col].astype(str).str.strip().ne("")
    rate_of_filled = sizes.size_unit[has_size].notna().mean() if has_size.any() else 0
    unparsed = " | ".join(p.loc[has_size & sizes.size_unit.isna(), col].astype(str).value_counts().head(12).index)
    d.report.note("6. Pack sizes I could read",
                  sizes.size_unit.value_counts(dropna=False).rename_axis("unit").reset_index(name="products"),
                  f"`{col}` is filled for {has_size.mean():.0%} of products. Of those, I could read {rate_of_filled:.0%} "
                  f"({rate:.0%} of all products). Most common sizes I couldn't read: {unparsed or 'none'}")
    d.report.feature("pack_size (qty, unit, pack_count)", col, rate, "derived")
    d.report.feature("unit_price (per kg, L or item)", "price / pack size", rate, "derived", "check against shop unit prices")
    d.report.feature("is_multipack", col, (sizes.pack_count > 1).mean(), "derived")
    d.report.feature("sold_by_weight", col, sizes.sold_by_weight.mean(), "derived")
    return sizes


# 7 ---------------------------------------------------------------------------
def categories(d: Discovery) -> pd.DataFrame | None:
    t = d.tables()
    if not {"public_collections", "public_collection_members"} <= t:
        d.report.note("7. Categories", text="No collection tables: categories must come from the product sorter.")
        d.report.feature("category", "product sorter model", None, "model")
        return None
    cov = d.con.execute("select count(distinct product_id) * 1.0 / (select count(*) from public_products) "
                        "from public_collection_members").fetchone()[0]
    depth = None
    if "public_collection_hierarchy" in t:
        hc = d.cols("public_collection_hierarchy")
        parent, child = ("parent_id", "child_id") if {"parent_id", "child_id"} <= set(hc) else (hc[0], hc[1])
        depth = d.con.execute(f"""
            with recursive lv(id, lvl) as (
                select id, 1 from public_collections where id not in (select {child} from public_collection_hierarchy)
                union all
                select h.{child}, lv.lvl + 1 from public_collection_hierarchy h join lv on h.{parent} = lv.id where lv.lvl < 10)
            select lvl as level, count(distinct id) as collections from lv group by 1 order by 1""").df()
    d.report.note("7. Categories (collections)", depth,
                  f"{cov:.0%} of products are in at least one collection. Columns: `{', '.join(d.cols('public_collections'))}`")
    d.report.feature("category (collections)", "collection tables", cov, "available")
    d.report.feature("category for the rest", "product sorter model", 1 - cov, "model")
    return depth


# 8 ---------------------------------------------------------------------------
def todays_prices(d: Discovery) -> dict[str, pd.DataFrame]:
    pc = list(d.con.execute("describe prices").df().column_name)
    has = lambda c: c in pc
    share = lambda c: f"round(100 * avg(case when {c} is not null then 1 else 0 end), 1)" if has(c) else "null"
    out = {}
    out["types"] = d.con.execute(f"""
        select vendor, count(*) as rows, count(distinct store_id) as stores,
               {share('sale_price_cent')} as on_sale_pct, {share('club_price_cent')} as member_price_pct,
               {share('multibuy_price_cent')} as multibuy_pct, {share('online_price_cent')} as online_price_pct
        from priced group by 1 order by 1""").df()
    d.report.note("8a. Price types by retailer (today)", out["types"])
    for c, f in [("sale_price_cent", "on_sale"), ("club_price_cent", "member_price"),
                 ("multibuy_price_cent", "multibuy"), ("online_price_cent", "online_price")]:
        d.report.feature(f, f"prices.{c}", None, "available" if has(c) else "not in data")
    if has("original_price_cent") and has("sale_price_cent"):
        out["discount"] = d.con.execute("""
            select vendor, round(100 * median(1 - sale_price_cent * 1.0 / original_price_cent), 1) as median_discount_pct,
                   round(100 * quantile_cont(1 - sale_price_cent * 1.0 / original_price_cent, 0.9), 1) as p90_discount_pct
            from priced where sale_price_cent is not null and original_price_cent > 0 group by 1""").df()
        d.report.note("8b. How deep are today's specials?", out["discount"])
        d.report.feature("discount_depth_pct", "sale vs regular price", None, "derived")
    if has("original_price_cent"):
        out["endings"] = d.con.execute("""
            select vendor, round(100 * avg(case when original_price_cent % 100 = 99 then 1 else 0 end), 1) as ends_99_pct,
                   round(100 * avg(case when original_price_cent % 100 = 0 then 1 else 0 end), 1) as ends_00_pct,
                   round(100 * avg(case when original_price_cent % 10 = 9 then 1 else 0 end), 1) as ends_9_pct
            from priced group by 1""").df()
        d.report.note("8c. Price endings", out["endings"])
        out["chains"] = d.con.execute("""
            with g as (select product_id, vendor, median(original_price_cent) p from priced group by 1, 2)
            select count(*) as products_in_2plus_chains, round(median(spread), 1) as median_gap_pct
            from (select product_id, 100 * (max(p) - min(p)) / min(p) spread from g group by 1
                  having count(*) >= 2 and min(p) > 0)""").df()
        d.report.note("8d. Same product, different chains", out["chains"])
        out["stores"] = d.con.execute("""
            select vendor, count(*) as products_in_2plus_stores,
                   round(100 * avg(case when mx > mn then 1 else 0 end), 1) as pct_different_prices
            from (select vendor, product_id, max(original_price_cent) mx, min(original_price_cent) mn,
                         count(distinct store_id) k from priced group by 1, 2) where k >= 2 group by 1""").df()
        d.report.note("8e. Same chain, different store prices", out["stores"])
        for f in ["price_ending", "price_gap_vs_other_chains", "store_price_vs_chain_median"]:
            d.report.feature(f, "today's prices", None, "derived")
    return out


# 9 ---------------------------------------------------------------------------
def price_history(d: Discovery, sample_products: int = 500, seed: int = 42) -> dict[str, pd.DataFrame]:
    random.seed(seed)
    pids = [r[0] for r in d.con.execute("select distinct product_id from prices").fetchall()]
    sample = random.sample(pids, min(sample_products, len(pids)))
    print(f"Downloading {len(sample)} history files (about {len(sample) * d.settings.delay_seconds / 60:.0f} min)")
    grocer.fetch_history(d.settings, sample, d.history_dir)
    H = grocer.history_relation(d.history_dir)
    hcols = list(d.con.execute(f"describe select * from {H}").df().column_name)
    d.report.note("9a. History columns", profile_relation(d.con, "history (sample)", H))
    ts = "updated_at" if "updated_at" in hcols else next((c for c in hcols if "date" in c or "time" in c), None)
    pc = "price_cent" if "price_cent" in hcols else next((c for c in hcols if "price" in c), None)
    out = {}
    if not (ts and pc):
        d.report.note("9. History", text="Could not find a time and a price column in the history files.")
        return out
    out["depth"] = d.con.execute(f"""
        with s as (select product_id, store_id, count(*) n, min({ts}) a, max({ts}) b from {H} group by 1, 2)
        select count(*) as series, min(a)::varchar as earliest, max(b)::varchar as latest,
               round(median(n), 1) as median_records, round(median(date_diff('day', a, b)), 0) as median_span_days,
               round(100 * avg(case when date_diff('day', a, b) >= 90 then 1 else 0 end), 1) as pct_90_days_plus,
               round(100 * avg(case when date_diff('day', a, b) >= 365 then 1 else 0 end), 1) as pct_1_year_plus
        from s""").df()
    d.report.note("9b. How far back does history go?", out["depth"])
    out["cadence"] = d.con.execute(f"""
        with g as (select {pc} - lag({pc}) over w as dp, date_diff('day', lag({ts}) over w, {ts}) as gap
                   from {H} window w as (partition by product_id, store_id order by {ts}))
        select round(median(gap), 1) as median_days_between_records,
               round(100 * avg(case when dp = 0 then 1 else 0 end), 1) as pct_unchanged,
               round(100 * avg(case when dp < 0 then 1 else 0 end), 1) as pct_drops,
               round(100 * avg(case when dp > 0 then 1 else 0 end), 1) as pct_rises
        from g where gap is not null""").df()
    d.report.note("9c. How do records arrive?", out["cadence"],
                  "pct_unchanged near 0 = a change log (a row only when the price changes); high = regular snapshots.")
    out["weekday"] = d.con.execute(f"""
        select dayname(timezone('Pacific/Auckland', {ts}::timestamptz)) as weekday_nz, count(*) as records
        from {H} group by 1 order by 2 desc""").df()
    out["hour"] = d.con.execute(f"""
        select hour(timezone('Pacific/Auckland', {ts}::timestamptz)) as hour_nz, count(*) as records
        from {H} group by 1 order by 1""").df()
    d.report.note("9d. Weekday changes are recorded (NZ time)", out["weekday"])
    d.report.note("9e. Hour changes are recorded (NZ time)", out["hour"],
                  "When grocer.nz recorded the change, not necessarily when the shop changed it.")
    for f in ["days_since_last_change", "change_frequency", "typical_price_90d", "low_price_spell_length",
              "weekday_of_change", "season_holiday_flags"]:
        d.report.feature(f, f"history.{ts}, history.{pc}", None, "derived")
    promo = [c for c in hcols if any(k in c for k in ("sale", "club", "original", "promo", "multibuy"))]
    d.report.feature("history_has_promo_labels", "history columns", None, "available" if promo else "not in data",
                     ", ".join(promo) or "infer specials from drops below the typical price")
    return out


# 10 --------------------------------------------------------------------------
def snapshot_only_features(d: Discovery) -> None:
    for f, why in [("pack size change at same price (shrinkflation)", "compare product size across days"),
                   ("special start and end day", "first and last day a sale price appears"),
                   ("new product launch date", "first day a product appears"),
                   ("product discontinued", "last day a product appears"),
                   ("member-price history", "history files may hold one price only"),
                   ("store opening or closing", "store list changes between days")]:
        d.report.feature(f, "my daily snapshots", None, "needs snapshots", why)


def finish(d: Discovery) -> dict[str, Path]:
    snapshot_only_features(d)
    return d.report.save(d.out_dir)
