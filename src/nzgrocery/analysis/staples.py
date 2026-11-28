"""Pick the Kiwi kitchen staples list: about 500 everyday products to follow closely.

How a product is chosen:
  1. Its name matches a staple group (features/staples.py), e.g. Milk, Bread, Eggs, AND it sits in one of
     that group's grocer.nz categories (e.g. Milk needs "Fresh Milk" or "Long Life Milk").
  2. Within each group, the most widely stocked products come first: the number of stores selling it
     on the chosen day. There's no sales data, so how widely a product is stocked is my stand-in for
     how popular it is.
  3. A flexible brand limit: normally at most `max_per_brand` (3) products from one brand per group, so one
     brand can't fill a group and home brands get a fair look. A product stocked in at least `popular_share`
     (95%) of the stores the group's top product reaches is "popular" and may take its brand past 3, up to
     `max_per_brand_popular` (6). Unbranded products (mostly fresh produce) aren't limited.
     (v1 used 60% with no ceiling: nearly every staple is sold by both big groups, so everything counted as
     popular and the limit never applied, e.g. 10 Sealord tuna cans.)
  4. Group targets are scaled to add up to `size`; places a small group can't fill are shared out
     round-robin to groups that still have good candidates.

The list is saved with a version (reference/staples_v1.csv) so every analysis says which list it used.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from ..config import Settings
from ..features.brands import KNOWN_STORE_BRANDS, group_of
from ..features.staples import BRAND_LIMITS, STAPLES, StapleGroup, match_staples
from ..sources import grocer
from .daily_changes import MAX_SANE_CENTS, saved_days


def staples_path(s: Settings, version: str = "v1") -> Path:
    return s.root / "reference" / f"staples_{version}.csv"


def _quotas(groups: list[StapleGroup], size: int) -> dict[str, int]:
    total = sum(g.target for g in groups)
    raw = {g.name: g.target * size / total for g in groups}
    q = {k: math.floor(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - q[k], reverse=True)[: size - sum(q.values())]:
        q[k] += 1
    return q


def products_with_reach(s: Settings, day: str) -> pd.DataFrame:
    """Every product with its name, brand, size, a category name, and how widely it was stocked on `day`."""
    con = grocer.open_base(s.raw_day(day) / grocer.BASE_FILE, s, name=f"staples_{day}")
    stores = grocer.stores(con, enabled_only=False)[["store_id", "vendor"]]
    products = con.execute("select id as product_id, name, brand, size, unit from public_products").df()
    tables = grocer.tables(con)
    if {"public_collections", "public_collection_members"} <= tables:
        leaf = ("and c.id not in (select parent_id from public_collection_hierarchy)"
                if "public_collection_hierarchy" in tables else "")
        cats = con.execute(f"""
            select m.product_id,
                   min(c.name) filter (where true {leaf}) as category,
                   string_agg(distinct c.name, ' | ' order by c.name) as categories
            from public_collection_members m join public_collections c on c.id = m.collection_id
            group by 1""").df()
        products = products.merge(cats, on="product_id", how="left")
    con.close()

    import duckdb
    q = duckdb.connect()
    q.register("store_vendor", stores)
    reach = q.execute(f"""
        select p.product_id, count(distinct p.store_id) as stores, count(distinct v.vendor) as chains,
               string_agg(distinct v.vendor, ', ' order by v.vendor) as chain_list
        from read_parquet('{(s.processed_prices(day) / 'prices.parquet').as_posix()}') p
        join store_vendor v using (store_id)
        where p.original_price_cent > 0 and p.original_price_cent <= {MAX_SANE_CENTS}
        group by 1""").df()
    q.close()
    out = products.merge(reach, on="product_id", how="inner")
    out["is_store_brand"] = out.brand.fillna("").str.strip().str.lower().isin(KNOWN_STORE_BRANDS)
    return out


def select_staples(candidates: pd.DataFrame, size: int = 500, max_per_brand: int = 3,
                   exclude_ids=(), groups: list[StapleGroup] | None = None,
                   popular_share: float = 0.95, max_per_brand_popular: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Choose the list from products that have name, brand, stores and chains columns.

    Returns (the list, a per-group summary of target vs chosen).
    """
    groups = groups or STAPLES
    c = candidates[~candidates.product_id.isin(set(exclude_ids))].copy()
    cats = c["categories"] if "categories" in c.columns else None
    c = pd.concat([c, match_staples(c.name, groups, cats)], axis=1).dropna(subset=["staple_group"])
    c = c.sort_values(["stores", "chains", "name"], ascending=[False, False, True])
    # flexible brand limit: popular products always stay; the limit applies to the rest of a brand's products
    brand_key = c.brand.fillna("").str.strip().str.lower()
    c["popular"] = c.stores >= popular_share * c.groupby("staple_group").stores.transform("max")
    c["brand_rank"] = c.assign(_b=brand_key).groupby(["staple_group", "_b"]).cumcount()
    c = c[(brand_key == "") | (c.brand_rank < max_per_brand)
          | (c.popular & (c.brand_rank < max_per_brand_popular))]
    # specific limits for one brand in one group (e.g. one Chesdale in Cheese)
    for (group, brand), limit in BRAND_LIMITS.items():
        bk = c.brand.fillna("").str.strip().str.lower()
        c = c[~((c.staple_group == group) & (bk == brand) & (c.brand_rank >= limit))]

    quotas = _quotas(groups, size)
    pools = {g.name: c[c.staple_group == g.name] for g in groups}
    taken = {g: p.head(quotas[g]) for g, p in pools.items()}
    spare = {g: p.iloc[len(taken[g]):] for g, p in pools.items()}
    short = size - sum(len(t) for t in taken.values())
    while short > 0 and any(len(v) for v in spare.values()):
        # one extra place at a time, to whichever group's next-best product is most widely stocked
        g = max((g for g in spare if len(spare[g])), key=lambda g: spare[g].iloc[0].stores)
        taken[g] = pd.concat([taken[g], spare[g].iloc[:1]])
        spare[g] = spare[g].iloc[1:]
        short -= 1

    chosen = pd.concat(taken.values(), ignore_index=True)
    chosen["rank_in_group"] = chosen.groupby("staple_group").cumcount() + 1
    order = {g.name: i for i, g in enumerate(groups)}
    chosen = chosen.sort_values(["staple_group", "rank_in_group"], key=lambda s: s.map(order) if s.name == "staple_group" else s)
    cols = ["aisle", "staple_group", "rank_in_group", "product_id", "name", "brand", "size", "category",
            "categories", "stores", "chains", "chain_list", "popular", "is_store_brand"]
    chosen = chosen[[c for c in cols if c in chosen.columns]].reset_index(drop=True)

    summary = pd.DataFrame([{"aisle": g.aisle, "staple_group": g.name, "target": quotas[g.name],
                             "candidates": len(pools[g.name]), "chosen": len(taken[g.name])} for g in groups])
    return chosen, summary


def build_staples_list(s: Settings, day: str | None = None, size: int = 500, max_per_brand: int = 3,
                       exclude_ids=(), popular_share: float = 0.95,
                       max_per_brand_popular: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pick the list from a saved day (default: the latest). Returns (list, summary)."""
    day = day or saved_days(s)[-1]
    lst, summary = select_staples(products_with_reach(s, day), size, max_per_brand, exclude_ids,
                                  popular_share=popular_share, max_per_brand_popular=max_per_brand_popular)
    lst.insert(0, "chosen_from_day", day)
    return lst, summary


def save_staples_list(df: pd.DataFrame, s: Settings, version: str = "v1", overwrite: bool = False) -> Path:
    path = staples_path(s, version)
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path.name} already exists. Use a new version (e.g. 'v2'), or overwrite=True "
                              "if you're sure nothing has used it yet.")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path


def load_staples_list(s: Settings, version: str = "v1") -> pd.DataFrame:
    return pd.read_csv(staples_path(s, version))


def chain_mix(df: pd.DataFrame) -> pd.DataFrame:
    """How the list splits by retailer group and store brand: a quick balance check."""
    groups = df.chain_list.fillna("").str.split(", ").map(lambda vs: sorted({group_of(v) for v in vs if v}))
    return pd.DataFrame({
        "products": [len(df)],
        "store_brand_products": [int(df.is_store_brand.sum())],
        "sold_by_both_big_groups": [int(groups.map(lambda g: {"Foodstuffs", "Woolworths NZ"} <= set(g)).sum())],
        "median_stores": [int(df.stores.median())],
    })


def category_check(candidates: pd.DataFrame, groups: list[StapleGroup] | None = None, top: int = 8) -> pd.DataFrame:
    """For tuning the rules: which grocer.nz categories each group's NAME matches come from, and which pass.

    One row per group and category: how many products match the group's name rule from that category, and
    whether the group's category rule lets that category in. Look for real staples in 'kept = False' rows
    (the category rule is too strict) and look-alikes in 'kept = True' rows (too loose).
    """
    groups = groups or STAPLES
    names_only = match_staples(candidates.name, groups)
    rows = []
    c = candidates.assign(staple_group=names_only.staple_group).dropna(subset=["staple_group"])
    for g in groups:
        sub = c[c.staple_group == g.name]
        if sub.empty:
            continue
        cat = sub.category.fillna("(none)") if "category" in sub else pd.Series("(none)", index=sub.index)
        allcats = sub["categories"].fillna("").str.lower() if "categories" in sub else cat.str.lower()
        kept = allcats.str.contains(g.categories, regex=True) if g.categories else pd.Series(True, index=sub.index)
        tab = (pd.DataFrame({"category": cat, "kept": kept, "stores": sub.stores})
               .groupby(["category", "kept"]).agg(products=("stores", "size"), widest_stocked=("stores", "max"))
               .reset_index().sort_values("widest_stocked", ascending=False).head(top))
        tab.insert(0, "staple_group", g.name)
        rows.append(tab)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
