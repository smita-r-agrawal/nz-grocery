"""Basket pricing rules, shared by every app (Gradio now, a phone app later).

Rules (from the plan's edge-case list):
- Use the lowest price the shopper actually qualifies for.
- Member prices only count if the shopper has that retailer group's card.
- Multibuys only apply to full groups; leftover items pay the best single price.
- Missing, zero or absurd prices are treated as "not available", never as $0.
- Compare stores on the items they ALL have, and show coverage separately.
"""
from __future__ import annotations

from .models import BasketItem, LineQuote, Offer, StoreQuote

MAX_SANE_CENTS = 100_000   # $1,000 per item: anything above is treated as a data error


def _ok(c: int | None) -> bool:
    return c is not None and 0 < c <= MAX_SANE_CENTS


def best_single_price(offer: Offer, memberships: set[str]) -> tuple[int | None, str]:
    """Lowest valid price for one unit, and which rule it came from."""
    options = []
    if _ok(offer.regular_cents):
        options.append((offer.regular_cents, "regular"))
    if _ok(offer.sale_cents):
        options.append((offer.sale_cents, "sale"))
    if _ok(offer.member_cents) and offer.retailer_group in memberships:
        options.append((offer.member_cents, "member"))
    if not options:
        return None, "unavailable"
    return min(options)


def price_line(offer: Offer, quantity: int, memberships: set[str] | None = None) -> LineQuote | None:
    """Total for `quantity` of one product at one store. None if the store has no valid price."""
    memberships = memberships or set()
    if quantity <= 0:
        raise ValueError("quantity must be at least 1")
    unit, rule = best_single_price(offer, memberships)
    if unit is None:
        return None
    best_total, best_rule = unit * quantity, rule

    deals = []
    if offer.multibuy_qty and _ok(offer.multibuy_cents):
        deals.append((offer.multibuy_qty, offer.multibuy_cents, "multibuy"))
    if offer.member_multibuy_qty and _ok(offer.member_multibuy_cents) and offer.retailer_group in memberships:
        deals.append((offer.member_multibuy_qty, offer.member_multibuy_cents, "member multibuy"))
    for n, deal_cents, deal_rule in deals:
        if n > 0 and quantity >= n:
            groups, rest = divmod(quantity, n)
            total = groups * deal_cents + rest * unit
            if total < best_total:
                best_total, best_rule = total, deal_rule

    regular_total = offer.regular_cents * quantity if _ok(offer.regular_cents) else None
    note = "" if best_rule != "multibuy" or quantity % (offer.multibuy_qty or 1) == 0 else "leftover items at single price"
    return LineQuote(offer.product_id, quantity, best_total, regular_total, best_rule, note)


def quote_store(store_id: int, offers: dict[int, Offer], items: list[BasketItem],
                memberships: set[str] | None = None) -> StoreQuote:
    """offers: product_id -> Offer for this store."""
    lines, missing = [], []
    for it in items:
        offer = offers.get(it.product_id)
        line = price_line(offer, it.quantity, memberships) if offer else None
        (lines.append(line) if line else missing.append(it.product_id))
    return StoreQuote(store_id, sum(l.total_cents for l in lines), lines, missing)


def compare_stores(quotes: list[StoreQuote]) -> list[dict]:
    """Rank stores fairly: totals over the items every store has, plus each store's coverage.

    Returns one dict per store, cheapest comparable total first. Ties keep the same rank.
    """
    if not quotes:
        return []
    common = set.intersection(*[{l.product_id for l in q.lines} for q in quotes])
    rows = []
    for q in quotes:
        comparable = sum(l.total_cents for l in q.lines if l.product_id in common)
        rows.append({"store_id": q.store_id, "comparable_total_cents": comparable, "full_total_cents": q.total_cents,
                     "items_found": q.found, "items_missing": len(q.missing),
                     "saving_from_deals_cents": sum(l.saving_cents for l in q.lines)})
    rows.sort(key=lambda r: (r["comparable_total_cents"], r["items_missing"]))
    dearest = max(r["comparable_total_cents"] for r in rows)
    rank, prev = 0, None
    for i, r in enumerate(rows, 1):
        if r["comparable_total_cents"] != prev:
            rank, prev = i, r["comparable_total_cents"]
        r["rank"] = rank
        r["saving_vs_dearest_cents"] = dearest - r["comparable_total_cents"]
        r["items_compared"] = len(common)
    return rows
