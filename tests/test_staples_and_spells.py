"""Staples list, history download and the price changes (spells) table."""
import duckdb
import pandas as pd
import pytest

from nzgrocery.analysis import spells as SP
from nzgrocery.analysis.staples import (build_staples_list, load_staples_list, save_staples_list,
                                        select_staples)
from nzgrocery.collect.history import fetch_product_history, history_dir
from nzgrocery.collect.snapshot import run_snapshot
from nzgrocery.features.staples import StapleGroup, match_staples


# ---------- staples ----------

def test_match_staples_skips_look_alikes():
    names = pd.Series(["Anchor Blue Top Milk 2L", "Cadbury Dairy Milk Chocolate", "Kara Coconut Milk",
                       "Pams Free Range Eggs 12pk", "Cadbury Creme Egg", "Pic's Peanut Butter", "Anchor Butter 500g",
                       "Tea Light Candles", "Dilmah Tea Bags 100pk", "Bluebird Salt & Vinegar Chips"])
    g = match_staples(names).staple_group
    assert list(g.fillna("-")) == ["Milk", "-", "Plant-based milk", "Eggs", "-", "Spreads", "Butter", "-", "Tea", "-"]
    plant = match_staples(pd.Series(["So Good Almond Milk Unsweetened 1L", "Oat Milk Barista 1L", "Vitasoy Soy Milk 1L",
                                     "Kara Coconut Cream 400ml", "Almond Milk Chocolate Bar"])).staple_group
    assert list(plant.fillna("-")) == ["Plant-based milk"] * 4 + ["-"]


def _candidates():
    rows = []
    for i in range(12):   # 12 milks: brand A has 6, brand B has 6
        rows.append({"product_id": i, "name": f"Milk {i} 2L", "brand": "A" if i < 6 else "B", "stores": 100 - i, "chains": 3})
    for i in range(2):    # only 2 breads exist
        rows.append({"product_id": 100 + i, "name": f"White Bread {i}", "brand": "C", "stores": 50, "chains": 2})
    for i in range(10):   # unbranded bananas: never brand-capped
        rows.append({"product_id": 200 + i, "name": f"Bananas {i}", "brand": None, "stores": 80 - i, "chains": 4})
    return pd.DataFrame(rows)


GROUPS = [StapleGroup("Milk", "Dairy", r"\bmilk\b", "", 4), StapleGroup("Bread", "Bakery", r"bread", "", 4),
          StapleGroup("Bananas", "Produce", r"banana", "", 2)]


def test_select_staples_quotas_brand_cap_and_sharing():
    lst, summary = select_staples(_candidates(), size=10, max_per_brand=3, groups=GROUPS, popular_share=1.0)
    assert len(lst) == 10
    by = lst.groupby("staple_group").size().to_dict()
    assert by["Bread"] == 2                                   # only two exist; spare places go elsewhere
    milk = lst[lst.staple_group == "Milk"]
    assert milk.groupby("brand").size().max() <= 3            # brand cap holds
    assert by["Milk"] + by["Bananas"] == 8
    assert summary.set_index("staple_group").loc["Bread", "candidates"] == 2
    assert list(milk.rank_in_group) == list(range(1, len(milk) + 1))


def test_popular_products_skip_the_brand_limit():
    # milks are stocked in 89-100 stores: all within 50% of the top, so all are popular and brand A isn't capped
    lst, _ = select_staples(_candidates(), size=10, max_per_brand=3, groups=GROUPS, popular_share=0.5)
    milk = lst[lst.staple_group == "Milk"]
    assert milk.popular.all() and milk.groupby("brand").size().max() > 3


def test_select_staples_excludes_ids():
    lst, _ = select_staples(_candidates(), size=10, groups=GROUPS, exclude_ids=[0, 1])
    assert not {0, 1} & set(lst.product_id)


def test_categories_keep_out_look_alikes():
    names = pd.Series(["Anchor Blue Top Milk 2L", "Palmolive Body Wash Milk & Honey 1L", "Doritos Cheese Supreme",
                       "Mainland Tasty Cheese 1kg", "Nivea Roll On Deodorant", "Tip Top Rolls Long 6 Pack"])
    cats = pd.Series(["Dairy | Fresh Milk", "Body Wash & Scrubs", "Popcorn, Nuts & Savoury Snacks",
                      "Cheese", "Roll On Deodorant", "Wraps & Flat Breads | Rolls & Buns"])
    by_name = match_staples(names).staple_group.fillna("-").tolist()
    by_both = match_staples(names, categories=cats).staple_group.fillna("-").tolist()
    assert by_name == ["Milk", "-", "Cheese", "Cheese", "Wraps & rolls", "Wraps & rolls"]      # names alone
    assert by_both == ["Milk", "-", "-", "Cheese", "-", "Wraps & rolls"]                      # name AND category


def test_v3_keeps_plain_staples_and_drops_processed_versions():
    rows = [("Tegel Free Range Chicken Breast Fillets 500g", "Chicken Breasts", "Chicken"),
            ("Chicken Nuggets Tempura 1kg Bag", "Crumbed, Marinated & Easy to Cook", "-"),
            ("NZ Beef Rump Steak Grass Fed 250g", "BBQ Beef", "Beef, lamb & pork"),
            ("Jack Links Beef Biltong Original", "BBQ Beef", "-"),
            ("Surebake Active Yeast Mix 130g", "Yeast & Raising Agents", "Baking basics"),
            ("Betty Crocker Cake Mix Vanilla", "Baking Mixes", "-"),
            ("Sugar Substitute Stevia White Sweetener 300g", "Sugar Substitutes", "-"),
            ("Ceres Organics Tomato Passata", "Tomatoes, Cucumber & Capsicum", "Canned tomatoes & beans"),
            ("Fresh Tomatoes Loose", "Tomatoes, Cucumber & Capsicum", "Tomatoes & salad veg"),
            ("Fruit Jerky Kiwifruit 100g", "Feijoa & Kiwifruit", "-"),
            ("Kiwifruit Gold", "Feijoa & Kiwifruit", "Citrus & kiwifruit")]
    g = match_staples(pd.Series([r[0] for r in rows]), categories=pd.Series([r[1] for r in rows])).staple_group
    assert g.fillna("-").tolist() == [r[2] for r in rows]


def test_v4_plain_versions_split_pasta_noodles_and_one_chesdale():
    rows = [("Anchor Butter 500g", "Butter & Spreads", "Butter"),
            ("Lewis Road Creamery Butter - Garlic & Parsley", "Butter & Spreads", "-"),
            ("Kalo Natural Authentic Greek Yoghurt", "Yoghurt & Dairy Food", "Yoghurt"),
            ("Kids Yoghurt Pouch Strawberry 70g Pouch", "Yoghurt & Dairy Food", "-"),
            ("Moccona Instant Coffee Classic Medium Roast", "Instant & Flavoured Coffee", "Coffee"),
            ("Nescafe Coffee Sachet Mocha 10 Pack", "Instant & Flavoured Coffee", "-"),
            ("Tuna Chunky Style In Spring Water 185g Can", "Canned Tuna & Seafood", "Canned fish"),
            ("Sensations Tuna Lemon Pepper 95g", "Canned Tuna & Seafood", "-"),
            ("San Remo Pasta Penne Rigati", "Dried Pastas", "Pasta"),
            ("Mi Goreng Instant Noodles BBQ Chicken 5 Pack", "Noodle Meals", "Noodles"),
            ("Lamb Loin Chops", "Chops & Cutlets", "Beef, lamb & pork"),
            ("Hellers Craft Shredded Roast Chicken", "Whole Chicken", "-"),
            ("Free Range Chicken Drumsticks", "Free Range Chicken", "Chicken"),
            ("Ingham's Chicken Chipees", "Frozen Chicken & Poultry", "-")]
    g = match_staples(pd.Series([r[0] for r in rows]), categories=pd.Series([r[1] for r in rows])).staple_group
    assert g.fillna("-").tolist() == [r[2] for r in rows]
    cheese = pd.DataFrame([{"product_id": i, "name": f"Cheese Slices {k}", "brand": "Chesdale", "stores": 460 - i,
                            "chains": 5, "categories": "Cheese"} for i, k in enumerate(["Tasty", "Cheddar", "Mild"])]
                          + [{"product_id": 10 + i, "name": f"Tasty Cheese Block {i}", "brand": f"B{i}", "stores": 400,
                              "chains": 4, "categories": "Cheese"} for i in range(5)])
    lst, _ = select_staples(cheese, size=5, groups=[g for g in __import__("nzgrocery.features.staples",
                                                    fromlist=["STAPLES"]).STAPLES if g.name == "Cheese"])
    assert (lst.brand == "Chesdale").sum() == 1


def test_whole_word_rules_really_work():
    """Rules like \\bcan\\b must match the word 'can' (a slip once wrote them so they matched nothing)."""
    import re
    from nzgrocery.features import staples as S
    for groups in (S.EXTRA_EXCLUDES, S.PLAIN_ONLY):
        for name, pattern in groups.items():
            assert "\\\\b" not in pattern, f"{name}: double-escaped word boundary"
            re.compile(pattern)
    rows = [("Pears Quarters No Added Sugar 400g Can", "Pears", "-"),
            ("Pears Packham Loose", "Pears", "Apples & pears"),
            ("Homestyle Dip Kumara & Cashew 200g", "Potato & Kumara", "-"),
            ("Taylor Farms Sweet Kale Chopped Kit", "Spinach, Greens & Kale", "-"),
            ("Sweet & Smoky The Chicken Rub Free Range Butterflied Chicken", "Free Range Chicken", "-"),
            ("Thick & Creamy Unsweetened Greek Style Yogurt Base", "Yoghurt Bases", "-"),
            ("Gopala Yoghurt Natural Standard", "Yoghurt & Dairy Food", "Yoghurt"),
            ("Nuttelex Light Buttery Plant-Based Butter Alternative", "Dairy & Lactose Free", "-")]
    g = match_staples(pd.Series([r[0] for r in rows]), categories=pd.Series([r[1] for r in rows])).staple_group
    assert g.fillna("-").tolist() == [r[2] for r in rows]


def test_popular_brand_limit_has_a_ceiling():
    rows = [{"product_id": i, "name": f"Tuna {i} 95g", "brand": "Sealord", "stores": 470 - i, "chains": 5,
             "categories": "Canned Tuna & Seafood"} for i in range(10)]
    rows += [{"product_id": 50 + i, "name": f"Tuna {i} 185g", "brand": f"Other{i}", "stores": 300, "chains": 4,
              "categories": "Canned Tuna & Seafood"} for i in range(10)]
    groups = [StapleGroup("Canned fish", "Pantry", r"tuna", "", 10, r"canned tuna")]
    lst, _ = select_staples(pd.DataFrame(rows), size=10, groups=groups)
    assert (lst.brand == "Sealord").sum() == 6            # popular, so past 3, but never past 6


def test_category_check_shows_what_was_kept(settings):
    from nzgrocery.analysis.staples import category_check, products_with_reach
    run_snapshot(settings, day="2026-11-23")
    cc = category_check(products_with_reach(settings, "2026-11-23"))
    assert {"staple_group", "category", "kept", "products", "widest_stocked"} <= set(cc.columns)
    assert cc[cc.staple_group == "Butter"].kept.all()


def test_build_and_save_staples_list(settings):
    run_snapshot(settings, day="2026-11-23")
    lst, summary = build_staples_list(settings, size=10)
    assert 0 < len(lst) <= 10 and (lst.chosen_from_day == "2026-11-23").all()
    assert {"Butter", "Eggs", "Milk"} <= set(lst.staple_group)
    path = save_staples_list(lst, settings, "v1")
    with pytest.raises(FileExistsError):
        save_staples_list(lst, settings, "v1")                # versions are never silently replaced
    assert len(load_staples_list(settings, "v1")) == len(lst) and path.exists()


# ---------- history download ----------

def test_fetch_history_is_resumable_and_polite(settings):
    m1 = fetch_product_history(settings, [1, 2, 3], download_day="2026-11-24")
    assert m1["files_ok"] == 3 and not m1["problems"]
    m2 = fetch_product_history(settings, [1, 2, 3], download_day="2026-11-24")
    assert m2["status_counts"] == {"cached": 3}               # nothing downloaded twice
    with pytest.raises(ValueError, match="big download"):
        fetch_product_history(settings, range(5000))


# ---------- spells ----------

def _write_history(folder, product_id, rows):
    """rows: (utc timestamp text, store_id, price_cent)"""
    folder.mkdir(parents=True, exist_ok=True)
    values = ", ".join(f"(timestamptz '{t}', {st}, {p})" for t, st, p in rows)
    duckdb.execute(f"""copy (select * from (values {values}) v(updated_at, store_id, price_cent))
                       to '{folder / f'price_history_{product_id}.parquet'}' (format parquet)""")


def test_spells_squeeze_drops_and_gaps(settings, tmp_path):
    run_snapshot(settings, day="2026-11-23")                  # gives store names
    days = pd.date_range("2026-01-01", periods=40, freq="D")
    price = {d: 500 for d in days}
    for d in days[10:17]:
        price[d] = 400                                         # a 7-day special
    for d in days[30:]:
        price[d] = 550                                         # a lasting rise
    rows = [(f"{d.date()} 18:00:00+00", 1, price[d]) for d in days if not (20 <= (d - days[0]).days < 28)]  # 8-day gap
    rows += [(f"{days[0].date()} 19:00:00+00", 1, 505)]       # later record same NZ day wins
    rows += [(f"{days[0].date()} 18:00:00+00", 2, 0)]          # faulty $0 price dropped
    folder = tmp_path / "hist"
    _write_history(folder, 1, rows)

    summary = SP.build_spells(settings, folder, "test", batch_size=1)
    sp = duckdb.execute(f"select * from {SP.spells_relation(settings, 'test')} order by spell_no").df()
    assert list(sp.price_cent) == [505, 500, 400, 500, 500, 550]
    assert list(sp.move) == ["first seen", "down", "down", "up", "same after gap", "up"]
    special = sp.iloc[2]
    assert special.drop_kind == "temporary drop" and special.days_long == 7 and special.drop_depth_pct == 20.0
    assert sp.iloc[4].gap_before_days == 9                     # 8 missing days → new spell
    assert sp.is_current.tolist() == [False] * 5 + [True]
    assert summary["products"] == 1 and summary["stores"] == 1
    assert (sp.vendor == "Woolworths").all() and sp.store_name.notna().all()
    assert sum(sp.days_seen) == len(days) - 8                  # every valid day accounted for

    w = SP.weekly_chain_prices(settings, "test", 1)
    assert list(w.columns) == ["Woolworths"] and w.min().min() < 5.0

    d = SP.daily_prices(settings, "test", [1], start="2026-01-12", end="2026-01-13")   # 18:00 UTC = next day in NZ
    assert set(d.price_cent) == {400} and len(d) == 2


def test_check_against_snapshot_finds_regular_price(settings, tmp_path):
    day = "2026-11-24"
    run_snapshot(settings, day=day)
    snap = duckdb.execute(f"select store_id, product_id, original_price_cent from "
                          f"read_parquet('{settings.processed_prices(day) / 'prices.parquet'}') where product_id <= 3").fetchall()
    folder = tmp_path / "hist"
    for pid in {p for _, p, _ in snap}:
        _write_history(folder, pid, [("2026-11-23 18:00:00+00", st, price) for st, p, price in snap if p == pid])
    SP.build_spells(settings, folder, "check")
    c = SP.check_against_snapshot(settings, "check", day)
    assert c.compared.sum() == len(snap)
    assert (c.matches_regular_pct == 100).all() and (c.matches_none_pct == 0).all()


def test_spells_use_only_the_listed_products(settings, tmp_path):
    """The history folder can hold files from an earlier list; only the current list's products are used."""
    run_snapshot(settings, day="2026-11-23")
    folder = tmp_path / "hist"
    for pid in (1, 2, 3):
        _write_history(folder, pid, [("2026-01-01 18:00:00+00", 1, 500), ("2026-01-02 18:00:00+00", 1, 450)])
    summary = SP.build_spells(settings, folder, "only", products=pd.DataFrame({"product_id": [1, 3], "name": ["A", "C"]}))
    assert summary["products"] == 2
    got = duckdb.execute(f"select distinct product_id from {SP.spells_relation(settings, 'only')} order by 1").fetchall()
    assert [g[0] for g in got] == [1, 3]


def test_unlisted_stores_are_labelled(settings, tmp_path):
    run_snapshot(settings, day="2026-11-23")
    folder = tmp_path / "hist"
    _write_history(folder, 1, [("2026-01-01 18:00:00+00", 1, 500), ("2026-01-01 18:00:00+00", 999, 500)])
    SP.build_spells(settings, folder, "unl")
    got = dict(duckdb.execute(f"select store_id, vendor from {SP.spells_relation(settings, 'unl')}").fetchall())
    assert got[1] == "Woolworths" and got[999] == SP.UNLISTED


def test_chain_reliability_lets_the_data_decide(settings, tmp_path):
    check = pd.DataFrame([
        {"vendor": "Woolworths", "compared": 1000, "matches_regular_pct": 60.5, "matches_special_pct": 31.9,
         "matches_member_pct": 4.9, "matches_shelf_pct": 92.3, "matches_lowest_pct": 97.2, "matches_none_pct": 2.7},
        {"vendor": "Fresh Choice", "compared": 4000, "matches_regular_pct": 61.9, "matches_special_pct": 2.5,
         "matches_member_pct": 0.0, "matches_shelf_pct": 31.1, "matches_lowest_pct": 31.1, "matches_none_pct": 35.6},
        {"vendor": SP.UNLISTED, "compared": 50, "matches_regular_pct": 99, "matches_special_pct": 0,
         "matches_member_pct": 0, "matches_shelf_pct": 99, "matches_lowest_pct": 99, "matches_none_pct": 1}])
    rel = SP.chain_reliability(check).set_index("vendor")
    assert rel.loc["Woolworths", "use_history"] and rel.loc["Woolworths", "best_match"] == "lowest"
    assert not rel.loc["Fresh Choice", "use_history"] and "needs 90%" in rel.loc["Fresh Choice", "why"]
    assert not rel.loc[SP.UNLISTED, "use_history"]
    small = check.copy(); small.loc[0, "compared"] = 40       # e.g. The Warehouse: one store, 40 comparisons
    r = SP.chain_reliability(small).set_index("vendor").loc["Woolworths"]
    assert not r.use_history and "only 40 comparisons" in r.why
    # if Fresh Choice's history improves, it's included automatically
    better = check.copy()
    better.loc[1, ["matches_lowest_pct", "matches_none_pct"]] = [95.0, 3.0]
    assert SP.chain_reliability(better).set_index("vendor").loc["Fresh Choice", "use_history"]
    log = SP.log_reliability(rel.reset_index(), settings, "t", "2026-11-23")
    SP.log_reliability(rel.reset_index(), settings, "t", "2026-11-24")
    assert len(pd.read_csv(log)) == 6                      # a running history, two runs of three chains


def test_monthly_story_and_headline(settings, tmp_path):
    run_snapshot(settings, day="2026-11-23")
    folder = tmp_path / "hist"
    days = pd.date_range("2026-01-01", "2026-03-30", freq="D")     # 18:00 UTC = next day in NZ
    _write_history(folder, 1, [(f"{d.date()} 18:00:00+00", 1, 400 if d.month == 1 else 500) for d in days])
    SP.build_spells(settings, folder, "m")
    m = SP.monthly_chain_prices(settings, "m", 1)
    assert list(m.typical) == [4.0, 4.5, 5.0] and set(m.columns) == {"month", "vendor", "typical", "low", "high"}
    assert list(SP.monthly_chain_prices(settings, "m", 1, smooth_months=1).typical) == [4.0, 5.0, 5.0]
    pos = SP.end_label_positions({"Woolworths": 9.28, "New World": 9.28, "PAK'nSAVE": 8.79}, min_gap=0.25)
    assert pos["PAK'nSAVE"] == 8.79 and abs(pos["New World"] - pos["Woolworths"]) >= 0.25
    assert SP.headline(m) == "Typical price $4.00 in Jan 2026 → $5.00 in Mar 2026 (+25%)"
    assert SP.monthly_chain_prices(settings, "m", 1, vendors=["New World"]).empty
