"""Price a real shopping list at nearby stores: the Phase 1 basket comparison.

A list item is written the way a shopper thinks about it:
  - exact:    one specific product, e.g. "Anchor Butter 500g" (product id 4081, the same id at every chain)
  - flexible: the cheapest of a kind, e.g. "full-fat milk 2L, any brand", described by name, category and size rules

Flexible items are compared on a fair basis, then priced for the amount on the list:
  - pack:      price of one pack (optionally a set pack size, or at least a minimum size), e.g. milk 2L, bread
  - per_kg:    price per kg; loose items sold by the kg are already per kg; packs are converted from their weight
  - per_item:  price per piece, e.g. avocados; a bag's count comes from its size ("4pk") or name ("Minimum 5 Per Pack",
               counted at the minimum, so the per-avocado price is never flattered)

Each store gets the cheapest matching product it stocks, separately WITH the shopper's loyalty cards and WITHOUT,
using the same price rules as pricing/basket.py (lowest qualifying price; member prices need that group's card;
missing, $0 or over-$1,000 prices count as unavailable).

Stores are compared fairly on the items they all stock; coverage is shown separately.
No UI here: plain tables, so a notebook, Gradio app or phone app can all use it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from ..config import Settings
from ..features.brands import group_of
from ..features.sizes import parse_size
from ..sources import grocer
from .basket import best_single_price
from .loaders import load_day
from .models import Offer

BASES = ("pack", "per_kg", "per_item")


@dataclass(frozen=True)
class ListItem:
    label: str                       # how the shopper describes it
    mode: str = "flexible"           # "exact" or "flexible"
    product_ids: tuple = ()          # exact: the product(s); several ids = acceptable equivalents
    include: str = ""                # flexible: name must match (lower case pattern)
    exclude: str = ""                # flexible: name must not match
    categories: str = ""             # flexible: one of its grocer.nz categories must match
    size: str = ""                   # pack must be exactly this size, e.g. "2l", "500g"
    min_size: str = ""               # pack must be at least this size, e.g. "600g"
    basis: str = "pack"              # "pack", "per_kg" or "per_item"
    amount: float = 1                # packs, kg or items to buy
    note: str = ""

    def __post_init__(self):
        if self.mode not in ("exact", "flexible"):
            raise ValueError(f"{self.label}: mode must be 'exact' or 'flexible'")
        if self.basis not in BASES:
            raise ValueError(f"{self.label}: basis must be one of {BASES}")
        if self.mode == "exact" and not self.product_ids:
            raise ValueError(f"{self.label}: an exact item needs product_ids")
        if self.mode == "flexible" and not self.include:
            raise ValueError(f"{self.label}: a flexible item needs an include pattern")
        for p in (self.include, self.exclude, self.categories):
            re.compile(p or "^$")

    @property
    def amount_label(self) -> str:
        unit = {"pack": "pack", "per_kg": "kg", "per_item": "item"}[self.basis]
        n = f"{self.amount:g}"
        return f"{n} {unit}" + ("" if self.amount == 1 or unit == "kg" else "s")


# ---------- reading the day's data ----------

def product_table(s: Settings, day: str) -> pd.DataFrame:
    """All products with name, brand, size, selling unit and every grocer.nz category (joined with ' | ')."""
    con = grocer.open_base(s.raw_day(day) / grocer.BASE_FILE, s, name=f"list_{day}")
    products = con.execute("select id as product_id, name, brand, size, unit from public_products").df()
    if {"public_collections", "public_collection_members"} <= grocer.tables(con):
        cats = con.execute("""select m.product_id, string_agg(distinct c.name, ' | ' order by c.name) as categories
                              from public_collection_members m join public_collections c on c.id = m.collection_id
                              group by 1""").df()
        products = products.merge(cats, on="product_id", how="left")
    else:
        products["categories"] = ""
    con.close()
    return products


def find_stores(s: Settings, day: str, words) -> pd.DataFrame:
    """Stores whose name contains any of `words` (case ignored), e.g. ["westgate", "lincoln"]."""
    con = grocer.open_base(s.raw_day(day) / grocer.BASE_FILE, s, name=f"stores_{day}")
    st = grocer.stores(con, enabled_only=False)
    con.close()
    pattern = "|".join(re.escape(w.lower()) for w in words)
    found = st[st.store_name.str.lower().str.contains(pattern, regex=True)].copy()
    found["retailer_group"] = found.vendor.map(group_of)
    return found.sort_values(["vendor", "store_name"]).reset_index(drop=True)


# ---------- matching and fair units ----------

_COUNT_IN_NAME = re.compile(r"(?:minimum|min\.?)\s*(\d+)|(\d+)\s*(?:pack|pk|per pack)\b|(\d+)\s*(?:x\s*)?(?:pieces|pcs)\b")


def _grams(size_text) -> float | None:
    p = parse_size(size_text if isinstance(size_text, str) else "")
    return p.qty if p.unit == "g" and p.qty else None


def _size_matches(item: ListItem, size_text) -> bool:
    if not item.size and not item.min_size:
        return True
    p = parse_size(size_text if isinstance(size_text, str) else "")
    if not p.parsed or p.unit == "each":
        return False
    if item.size:
        want = parse_size(item.size)
        return want.unit == p.unit and abs(want.qty - p.qty) < 1e-6
    want = parse_size(item.min_size)
    return want.unit == p.unit and p.qty >= want.qty


def candidates(item: ListItem, products: pd.DataFrame) -> pd.DataFrame:
    """Products that fit the item, each with its fair unit: grams (per_kg) or pieces (per_item)."""
    if item.mode == "exact":
        c = products[products.product_id.isin([int(p) for p in item.product_ids])].copy()
    else:
        name = products.name.fillna("").str.lower()
        hit = name.str.contains(item.include, regex=True)
        if item.exclude:
            hit &= ~name.str.contains(item.exclude, regex=True)
        if item.categories:
            hit &= products.categories.fillna("").str.lower().str.contains(item.categories, regex=True)
        c = products[hit].copy()
        if item.size or item.min_size:
            c = c[c["size"].map(lambda t: _size_matches(item, t)).astype(bool)]
    if item.basis == "per_kg":
        sold_by_kg = c.unit.fillna("").str.lower().eq("kg")
        c["grams"] = [1000.0 if kg else _grams(t) for kg, t in zip(sold_by_kg, c["size"])]
        c = c[c.grams.notna()]
    elif item.basis == "per_item":
        pieces = []
        for nm, t, u in zip(c.name.fillna(""), c["size"], c.unit.fillna("")):
            m = _COUNT_IN_NAME.search(nm.lower())
            p = parse_size(t if isinstance(t, str) else "")
            if m:
                pieces.append(float(next(g for g in m.groups() if g)))
            elif p.unit == "each" and p.qty:
                pieces.append(p.qty)
            elif u.lower() == "ea" and not p.parsed:
                pieces.append(1.0)                   # sold singly
            else:
                pieces.append(None)                  # weight only: count unknown, can't compare fairly
        c["pieces"] = pieces
        c = c[c.pieces.notna()]
    return c


def match_report(items: list[ListItem], products: pd.DataFrame, prices: pd.DataFrame, examples: int = 6) -> pd.DataFrame:
    """Before pricing: what each item matched among products these stores actually stock. Check it at a glance;
    a wrong rule shows up as odd examples, or as 0 matches."""
    stocked = set(prices.product_id)
    rows = []
    for item in items:
        c = candidates(item, products)
        here = c[c.product_id.isin(stocked)]
        stores_with = prices[prices.product_id.isin(here.product_id)].store_id.nunique()
        names = (here.name + " " + here["size"].fillna("").astype(str)).str.strip().tolist()
        rows.append({"item": item.label, "mode": item.mode, "compared": item.basis.replace("_", " "),
                     "amount": item.amount_label, "matching_products": len(here), "stores_with_one": stores_with,
                     "examples": " | ".join(names[:examples]) + (" …" if len(names) > examples else "")})
    return pd.DataFrame(rows)


# ---------- pricing ----------

@dataclass
class ListResult:
    day: str
    stores: pd.DataFrame          # the stores compared
    lines: pd.DataFrame           # one row per store and item: what to buy there and what it costs
    summary: pd.DataFrame         # one row per store: totals with and without cards, coverage, rank
    best_per_item: pd.DataFrame   # the cheapest store for each item (with cards)
    notes: list = field(default_factory=list)


def _offer(row, retailer_group) -> Offer:
    num = lambda v: None if pd.isna(v) else int(v)
    return Offer(store_id=int(row.store_id), product_id=int(row.product_id),
                 regular_cents=num(row.original_price_cent), sale_cents=num(getattr(row, "sale_price_cent", None)),
                 member_cents=num(getattr(row, "club_price_cent", None)), retailer_group=retailer_group)


def price_frames(items: list[ListItem], products: pd.DataFrame, prices: pd.DataFrame, stores: pd.DataFrame,
                 memberships: set[str], day: str = "") -> ListResult:
    """The core, on plain tables (so it can be tested without files).

    stores: store_id, store_name, vendor (retailer_group is worked out from vendor if missing).
    prices: one day's rows for those stores (store_id, product_id, original/sale/club price columns).
    """
    stores = stores.copy()
    if "retailer_group" not in stores:
        stores["retailer_group"] = stores.vendor.map(group_of)
    group_by_store = dict(zip(stores.store_id, stores.retailer_group))
    rows = []
    for item in items:
        cand = candidates(item, products)
        p = prices.merge(cand, on="product_id", how="inner")
        for store_id, sp in p.groupby("store_id"):
            if store_id not in group_by_store:
                continue
            best = {}
            for r in sp.itertuples(index=False):
                offer = _offer(r, group_by_store[store_id])
                for scenario, cards in (("with_cards", memberships), ("without_cards", set())):
                    unit, rule = best_single_price(offer, cards)
                    if unit is None:
                        continue
                    per = {"pack": unit, "per_kg": unit / r.grams * 1000 if item.basis == "per_kg" else None,
                           "per_item": unit / r.pieces if item.basis == "per_item" else None}[item.basis]
                    if scenario not in best or per < best[scenario][0]:
                        best[scenario] = (per, unit, rule, r)
            if "with_cards" not in best:
                continue
            per, unit, rule, r = best["with_cards"]
            per_wo = best.get("without_cards", (None,))[0]
            rows.append({
                "store_id": store_id, "item": item.label, "mode": item.mode, "amount": item.amount_label,
                "product_id": int(r.product_id), "product": r.name, "size": r.size, "rule": rule,
                "shelf_price": round(unit / 100, 2),
                "unit_price": round(per / 100, 2) if item.basis != "pack" else None,
                "unit": {"pack": "", "per_kg": "per kg", "per_item": "per item"}[item.basis],
                "cost": round(per * item.amount / 100, 2),
                "cost_without_cards": round(per_wo * item.amount / 100, 2) if per_wo is not None else None,
                "choices_here": int(len(sp)),
            })
    lines = pd.DataFrame(rows)
    if lines.empty:
        empty = stores[["store_id", "store_name", "vendor"]].assign(
            items_found=0, total_with_cards=0.0, total_without_cards=0.0, comparable_with_cards=float("nan"),
            comparable_without_cards=float("nan"), items_missing=len(items), cards_save=float("nan"),
            rank=pd.array([pd.NA] * len(stores), dtype="Int64"), items_compared=0)
        note = "No stores to compare." if stores.empty else "No list item matched any product at these stores."
        return ListResult(day, stores, lines, empty, pd.DataFrame(), [note])
    lines = stores[["store_id", "store_name", "vendor"]].merge(lines, on="store_id", how="right")

    n_items = len(items)
    found_everywhere = set.intersection(*[set(g.item) for _, g in lines.groupby("store_id")]) if len(stores) else set()
    missing_somewhere = [i.label for i in items if i.label not in found_everywhere]
    summ = (lines.groupby(["store_id", "store_name", "vendor"])
            .agg(items_found=("item", "nunique"), total_with_cards=("cost", "sum"),
                 total_without_cards=("cost_without_cards", "sum")).reset_index())
    comp = lines[lines.item.isin(found_everywhere)].groupby("store_id").agg(
        comparable_with_cards=("cost", "sum"), comparable_without_cards=("cost_without_cards", "sum")).reset_index()
    summ = stores[["store_id", "store_name", "vendor"]].merge(summ, how="left").merge(comp, how="left")
    summ["items_found"] = summ.items_found.fillna(0).astype(int)
    summ["items_missing"] = n_items - summ.items_found
    summ["cards_save"] = (summ.comparable_without_cards - summ.comparable_with_cards).round(2)
    for c in ["total_with_cards", "total_without_cards", "comparable_with_cards", "comparable_without_cards"]:
        summ[c] = summ[c].round(2)
    summ = summ.sort_values(["comparable_with_cards", "items_missing"]).reset_index(drop=True)
    summ["rank"] = summ.comparable_with_cards.rank(method="min").astype("Int64")
    summ["items_compared"] = len(found_everywhere)

    best = lines.loc[lines.groupby("item").cost.idxmin(),
                     ["item", "amount", "store_name", "vendor", "product", "size", "cost", "rule"]]
    order = {i.label: k for k, i in enumerate(items)}
    best = best.sort_values("item", key=lambda x: x.map(order)).reset_index(drop=True)

    notes = []
    if missing_somewhere:
        notes.append("Not stocked (or no valid price) at every store, so left out of the fair comparison: "
                     + ", ".join(missing_somewhere) + ".")
    never = [i.label for i in items if i.label not in set(lines.item)]
    if never:
        notes.append("No matching product at any of these stores: " + ", ".join(never) + ". Check that item's rule.")
    split = best.cost.sum()
    one_stop = summ.dropna(subset=["comparable_with_cards"])
    if len(one_stop) and not missing_somewhere:
        notes.append(f"Buying each item wherever it's cheapest would cost ${split:.2f}, versus ${one_stop.comparable_with_cards.min():.2f} "
                     f"at the cheapest single store.")
    return ListResult(day, stores, lines, summ, best, notes)


def price_list(s: Settings, day: str, items: list[ListItem], store_ids, memberships: set[str]) -> ListResult:
    """Price the list at these stores using that day's saved prices."""
    store_ids = [int(i) for i in store_ids]
    con = grocer.open_base(s.raw_day(day) / grocer.BASE_FILE, s, name=f"price_{day}")
    st = grocer.stores(con, enabled_only=False)
    con.close()
    st = st[st.store_id.isin(store_ids)]
    return price_frames(items, product_table(s, day), load_day(s, day, store_ids), st, memberships, day)


def save(result: ListResult, s: Settings, name: str = "my_basket") -> "Path":
    from pathlib import Path
    out = Path(s.root) / "analysis" / "basket" / f"{name}_{result.day}"
    out.mkdir(parents=True, exist_ok=True)
    result.summary.to_csv(out / "summary.csv", index=False)
    result.lines.to_csv(out / "lines.csv", index=False)
    result.best_per_item.to_csv(out / "best_per_item.csv", index=False)
    return out


GLOSSARY = [
    ("items_found / items_missing", "How many list items the store stocks with a valid price that day."),
    ("comparable_with_cards", "Total for the items EVERY compared store stocks, using your loyalty cards. The fair comparison."),
    ("comparable_without_cards", "The same items, without any loyalty card."),
    ("cards_save", "What your cards save at that store on the comparable items."),
    ("total_with_cards / total_without_cards", "Total for everything the store stocks (stores stocking more look dearer)."),
    ("rank", "1 = cheapest on the comparable items, with cards. Ties share a rank."),
    ("cost", "What that item costs for the amount on your list: packs × price, or kg / items × unit price."),
    ("shelf_price", "The price of the product chosen (one pack, or per kg for loose items)."),
    ("unit_price", "Price per kg or per item, used to pick the cheapest choice fairly for flexible items."),
    ("rule", "Which price applied: regular, sale (special) or member (loyalty card)."),
    ("choices_here", "How many products fitting the item this store had: more choice, better odds of a cheap one."),
]
