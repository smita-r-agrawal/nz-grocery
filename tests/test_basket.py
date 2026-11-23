import pytest

from nzgrocery.pricing.basket import compare_stores, price_line, quote_store
from nzgrocery.pricing.models import BasketItem, Offer

FS = "Foodstuffs"


def offer(**kw):
    base = dict(store_id=1, product_id=1, regular_cents=500, retailer_group=FS)
    base.update(kw)
    return Offer(**base)


def test_regular_price():
    l = price_line(offer(), 2)
    assert (l.total_cents, l.rule, l.saving_cents) == (1000, "regular", 0)


def test_sale_beats_regular():
    assert price_line(offer(sale_cents=400), 1).rule == "sale"


def test_member_price_only_with_card():
    o = offer(sale_cents=450, member_cents=350)
    assert price_line(o, 1).total_cents == 450
    assert price_line(o, 1, {FS}).total_cents == 350
    assert price_line(o, 1, {"Woolworths NZ"}).total_cents == 450   # wrong card


def test_multibuy_full_groups_and_leftovers():
    o = offer(multibuy_qty=3, multibuy_cents=1200)
    assert price_line(o, 2).total_cents == 1000                    # not enough for the deal
    l = price_line(o, 4)
    assert (l.total_cents, l.rule) == (1700, "multibuy")            # 1200 + 1 x 500
    assert l.note == "leftover items at single price"


def test_multibuy_ignored_when_singles_cheaper():
    assert price_line(offer(sale_cents=300, multibuy_qty=3, multibuy_cents=1200), 3).rule == "sale"


def test_bad_prices_are_unavailable_not_free():
    assert price_line(offer(regular_cents=0), 1) is None
    assert price_line(offer(regular_cents=None), 1) is None
    assert price_line(offer(regular_cents=5_000_000), 1) is None
    assert price_line(offer(regular_cents=0, sale_cents=300), 1).total_cents == 300


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        price_line(offer(), 0)


def test_compare_on_common_items_with_coverage_and_ties():
    items = [BasketItem(1, 1), BasketItem(2, 1)]
    a = quote_store(1, {1: offer(store_id=1, product_id=1), 2: offer(store_id=1, product_id=2, regular_cents=300)}, items)
    b = quote_store(2, {1: offer(store_id=2, product_id=1, regular_cents=400)}, items)        # missing item 2
    c = quote_store(3, {1: offer(store_id=3, product_id=1, regular_cents=400),
                        2: offer(store_id=3, product_id=2, regular_cents=900)}, items)
    rows = {r["store_id"]: r for r in compare_stores([a, b, c])}
    assert rows[2]["items_missing"] == 1 and rows[2]["comparable_total_cents"] == 400
    assert rows[2]["rank"] == rows[3]["rank"] == 1                  # tie on the common item
    assert rows[1]["saving_vs_dearest_cents"] == 0 and rows[1]["items_compared"] == 1
    assert compare_stores([]) == []


def test_loader_from_snapshot(settings):
    from nzgrocery.collect.snapshot import run_snapshot
    from nzgrocery.pricing.loaders import load_day, offers_by_store
    run_snapshot(settings, day="2026-11-24")
    df = load_day(settings, "2026-11-24", store_ids=[1, 2])
    offers = offers_by_store(df, {1: "Woolworths", 2: "PAK'nSAVE"})
    assert set(offers) == {1, 2} and offers[2][4].sale_cents == 399 and offers[2][4].retailer_group == "Foodstuffs"
    q = quote_store(2, offers[2], [BasketItem(4, 2), BasketItem(999, 1)])
    assert q.total_cents == 798 and q.missing == [999]
