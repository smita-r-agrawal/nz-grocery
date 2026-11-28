"""Shopping list pricing: matching items to products, fair units, loyalty cards and fair store comparison."""
import pandas as pd
import pytest

from nzgrocery.collect.snapshot import run_snapshot
from nzgrocery.pricing import shopping_list as SL
from nzgrocery.pricing.shopping_list import ListItem

# Real product names and categories from the 28 Nov staples review
PRODUCTS = pd.DataFrame([
    (4081, "Anchor Butter", "Anchor", "500g", "ea", "Butter & Spreads | Chilled | Dairy & Eggs"),
    (6403, "Sanitarium Weet-Bix Breakfast Cereal", "Sanitarium", "1.2kg", "ea", "Breakfast Cereals | Cold Cereals"),
    (201, "Anchor Blue Top Milk 2L", "Anchor", "2l", "ea", "Dairy & Eggs | Fresh Milk"),
    (202, "Pams Standard Milk 2L", "Pams", "2l", "ea", "Dairy & Eggs | Fresh Milk"),
    (203, "Anchor Lite Milk 2L", "Anchor", "2l", "ea", "Dairy & Eggs | Fresh Milk"),
    (204, "Anchor Milk UHT Zero Lacto Blue", "Anchor", "1l", "ea", "Long Life Milk & Milk Powder"),
    (205, "Woolworths Standard Milk 3L", "Woolworths", "3l", "ea", "Dairy & Eggs | Fresh Milk"),
    (11, "Fresh Bananas Yellow Fair Trade 850g Bunch", "Woolworths", "850g", "ea", "Bananas | Fruit"),
    (54, "Fresh Bananas Loose", None, None, "kg", "Bananas | Fruit"),
    (87984, "Bananas Snack Pack 6 Pack", "Fyffes", "6pk", "ea", "Bananas | Fruit"),
    (6833, "Harraways Oats Rolled", "Harraways", "800g", "ea", "Breakfast Cereals | Muesli & Oats"),
    (20060, "Harraways Oats Whole Grain Traditional", "Harraways", "1kg", "ea", "Breakfast Cereals | Muesli & Oats"),
    (301, "Uncle Tobys Quick Oats Sachets", "Uncle Tobys", "10pk", "ea", "Breakfast Cereals | Muesli & Oats"),
    (4086, "Natures Fresh Bread Multigrain Toast", "Nature's Fresh", "700g", "ea", "Bakery | Grain & Seeded Bread (Sliced)"),
    (401, "Freyas Wheatmeal Bread", "Freya's", "750g", "ea", "Bakery | Grain & Seeded Bread (Sliced)"),
    (402, "Multigrain Rolls 6 Pack", "Tip Top", "6pk", "ea", "Bakery | Rolls & Buns"),
    (2082, "Fresh Avocado (Minimum 5 Per Pack) 1kg Bag", "The Odd Bunch", "1kg", "ea", "Avocados | Fruit"),
    (110, "Fresh Avocado Pre-Ripened", "Woolworths", None, "ea", "Avocados | Fruit"),
    (501, "Avocado Oil 250ml", "Olivado", "250ml", "ea", "Cooking Oils"),
], columns=["product_id", "name", "brand", "size", "unit", "categories"])

MY_LIST = [
    ListItem("Anchor Butter 500g", "exact", product_ids=(4081,)),
    ListItem("Full-fat milk 2L, any brand", include=r"\bmilk\b", exclude=r"lite|light|trim|skim|lacto|uht|protein",
             categories="fresh milk", size="2l"),
    ListItem("Bananas", include="banana", exclude="snack|chips|green cooking", categories="banana", basis="per_kg"),
    ListItem("Weet-Bix 1.2kg", "exact", product_ids=(6403,)),
    ListItem("Rolled oats", include=r"rolled|traditional", exclude="quick|instant|sachet", categories="oats",
             basis="per_kg"),
    ListItem("Wheatmeal or multigrain bread", include=r"wheatmeal|multi ?grain", exclude=r"roll|wrap|bun",
             categories="bread", min_size="600g"),
    ListItem("Avocados", include="avocado", exclude="oil|dip|guac", categories="avocado", basis="per_item", amount=3),
]

STORES = pd.DataFrame({"store_id": [1, 2, 3], "store_name": ["Woolworths Westgate", "New World Westgate",
                                                             "PAK'nSAVE Lincoln Road"],
                       "vendor": ["Woolworths", "New World", "PAK'nSAVE"]})


def _prices(rows):
    return pd.DataFrame(rows, columns=["store_id", "product_id", "original_price_cent", "sale_price_cent",
                                       "club_price_cent"])


def test_candidates_match_the_way_a_shopper_means_it():
    milk = SL.candidates(MY_LIST[1], PRODUCTS)
    assert set(milk.product_id) == {201, 202}                     # no lite, no UHT, no 3L
    bananas = SL.candidates(MY_LIST[2], PRODUCTS).set_index("product_id")
    assert bananas.loc[54, "grams"] == 1000 and bananas.loc[11, "grams"] == 850
    assert 87984 not in bananas.index                             # snack pack: excluded by the rule
    oats = SL.candidates(MY_LIST[4], PRODUCTS)
    assert set(oats.product_id) == {6833, 20060}
    bread = SL.candidates(MY_LIST[5], PRODUCTS)
    assert set(bread.product_id) == {4086, 401}                   # rolls left out
    avo = SL.candidates(MY_LIST[6], PRODUCTS).set_index("product_id")
    assert avo.loc[2082, "pieces"] == 5 and avo.loc[110, "pieces"] == 1 and 501 not in avo.index


def test_price_with_and_without_cards_and_fair_comparison():
    rows = [
        # Woolworths: butter has a member price; bananas loose $3.49/kg; avocados $2.50 each
        (1, 4081, 899, None, 749), (1, 6403, 1099, None, None), (1, 201, 549, None, None), (1, 202, 489, None, None),
        (1, 54, 349, None, None), (1, 11, 399, None, None), (1, 6833, 649, None, None), (1, 4086, 450, 399, None),
        (1, 110, 250, None, None), (1, 2082, 999, None, None),
        # New World: no oats in stock; a 1kg avocado bag at $8 (min 5 => $1.60 each)
        (2, 4081, 949, None, 799), (2, 6403, 1049, None, None), (2, 201, 559, None, None), (2, 54, 329, None, None),
        (2, 401, 520, None, None), (2, 2082, 800, None, None),
        # PAK'nSAVE: everything, regular prices only
        (3, 4081, 829, None, None), (3, 6403, 999, None, None), (3, 202, 465, None, None), (3, 54, 299, None, None),
        (3, 20060, 699, None, None), (3, 4086, 429, None, None), (3, 110, 199, None, None),
    ]
    r = SL.price_frames(MY_LIST, PRODUCTS, _prices(rows), STORES, {"Foodstuffs", "Woolworths NZ"}, "2026-11-28")
    L = r.lines.set_index(["store_name", "item"])
    assert L.loc[("Woolworths Westgate", "Anchor Butter 500g"), "cost"] == 7.49           # member price with card
    assert L.loc[("Woolworths Westgate", "Anchor Butter 500g"), "cost_without_cards"] == 8.99
    assert L.loc[("Woolworths Westgate", "Full-fat milk 2L, any brand"), "product"] == "Pams Standard Milk 2L"
    assert L.loc[("Woolworths Westgate", "Bananas"), "unit_price"] == 3.49                # loose beats the bunch per kg
    assert L.loc[("Woolworths Westgate", "Wheatmeal or multigrain bread"), "rule"] == "sale"
    assert L.loc[("New World Westgate", "Avocados"), "unit_price"] == 1.6                  # 1kg bag, min 5
    assert L.loc[("New World Westgate", "Avocados"), "cost"] == 4.8                        # 3 avocados
    assert L.loc[("PAK'nSAVE Lincoln Road", "Rolled oats"), "unit_price"] == 6.99
    S = r.summary.set_index("store_name")
    assert S.loc["New World Westgate", "items_missing"] == 1                              # no oats
    assert r.summary.items_compared.iloc[0] == 6                                          # oats left out of the fair total
    assert S.loc["PAK'nSAVE Lincoln Road", "rank"] == 1
    assert S.loc["Woolworths Westgate", "cards_save"] == 1.5
    assert any("Rolled oats" in n for n in r.notes)
    assert list(r.best_per_item.item) == [i.label for i in MY_LIST]


def test_list_items_are_checked_when_written():
    with pytest.raises(ValueError, match="needs product_ids"):
        ListItem("Butter", "exact")
    with pytest.raises(ValueError, match="basis"):
        ListItem("Milk", include="milk", basis="per_litre")
    assert ListItem("Avocados", include="avocado", basis="per_item", amount=3).amount_label == "3 items"
    assert ListItem("Bananas", include="banana", basis="per_kg").amount_label == "1 kg"


def test_end_to_end_on_saved_day(settings):
    day = "2026-11-28"
    run_snapshot(settings, day=day)
    stores = SL.find_stores(settings, day, ["store 1", "store 2"])
    assert set(stores.store_name) == {"Store 1", "Store 2"}
    items = [ListItem("Anchor Butter 500g", "exact", product_ids=(1,)),
             ListItem("Milk 2L", include=r"\bmilk\b", size="2l")]
    r = SL.price_list(settings, day, items, stores.store_id, {"Woolworths NZ"})
    assert set(r.lines.item) == {"Anchor Butter 500g", "Milk 2L"} and r.summary.items_found.min() == 2
    out = SL.save(r, settings)
    assert (out / "summary.csv").exists() and (out / "lines.csv").exists()


def test_match_report_shows_what_each_item_matched():
    prices = _prices([(1, 4081, 899, None, None), (1, 201, 549, None, None), (2, 202, 489, None, None)])
    m = SL.match_report(MY_LIST[:3], PRODUCTS, prices).set_index("item")
    assert m.loc["Anchor Butter 500g", "matching_products"] == 1
    assert m.loc["Full-fat milk 2L, any brand", "stores_with_one"] == 2
    assert m.loc["Bananas", "matching_products"] == 0             # not stocked at these stores in this sample


def test_no_matches_is_an_empty_table_not_an_error():
    item = ListItem("Rye bread", include="rye", categories="bread", min_size="600g")
    assert SL.candidates(item, PRODUCTS).empty


def test_no_stores_gives_full_empty_summary():
    import pandas as pd
    from nzgrocery.pricing.shopping_list import ListItem, price_frames
    stores = pd.DataFrame(columns=["store_id", "store_name", "vendor", "retailer_group"])
    r = price_frames([ListItem("Butter", "exact", product_ids=(1,))], pd.DataFrame(columns=["product_id", "name", "brand", "size", "unit", "categories"]),
                     pd.DataFrame(columns=["store_id", "product_id"]), stores, set(), "2026-11-28")
    for c in ["rank", "items_missing", "comparable_with_cards", "cards_save", "items_compared"]:
        assert c in r.summary.columns
    assert r.notes == ["No stores to compare."]
