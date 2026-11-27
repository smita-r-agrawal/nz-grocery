import pandas as pd
import pytest

from nzgrocery.features.brands import group_of, store_brand_candidates
from nzgrocery.features.sizes import parse_size, unit_price_cents
from nzgrocery.features.tags import country_mentioned, descriptive_columns, tag_frame


@pytest.mark.parametrize("text,qty,unit,count,approx,by_weight", [
    ("500g", 500, "g", 1, False, False),
    ("1.5kg", 1500, "g", 1, False, False),
    ("2L", 2000, "ml", 1, False, False),
    ("6 x 330ml", 1980, "ml", 6, False, False),
    ("approx 1.2kg", 1200, "g", 1, True, False),
    ("12pk", 12, "each", 12, False, False),
    ("each", 1, "each", 1, False, False),
    ("per kg", 1000, "g", 1, False, True),
    ("1,5kg", 1500, "g", 1, False, False),
])
def test_parse_size(text, qty, unit, count, approx, by_weight):
    s = parse_size(text)
    assert (s.qty, s.unit, s.pack_count, s.approx, s.sold_by_weight) == (qty, unit, count, approx, by_weight)


def test_unreadable_size():
    assert not parse_size("family size").parsed
    assert unit_price_cents(500, parse_size("family size")) == (None, None)


def test_unit_price():
    assert unit_price_cents(450, parse_size("500g")) == (900, "per kg")
    assert unit_price_cents(398, parse_size("2L")) == (199, "per L")
    assert unit_price_cents(600, parse_size("12pk")) == (50, "per item")
    assert unit_price_cents(0, parse_size("500g")) == (None, None)


def test_tags():
    t = tag_frame(pd.Series(["NZ Royal Gala Apples per kg", "Bananas Imported Ecuador", "Pams Free Range Eggs",
                             "Organic Oats", "Coke 6 x 330ml"]))
    assert t.origin_nz.tolist() == [True, False, False, False, False]
    assert t.origin_imported[1] and t.origin_other_country[1]
    assert t.loose_per_kg[0] and t.free_range[2] and t.organic[3] and t.multipack[4]
    assert country_mentioned(pd.Series(["Bananas Ecuador"]))[0] == "ecuador"


def test_descriptive_columns_skips_codes():
    assert descriptive_columns(["name", "brand", "unit", "size"]) == ["name", "brand", "size"]
    assert descriptive_columns(["code"]) == ["code"]


def test_groups_and_store_brands():
    assert group_of("PAK'nSAVE") == "Foodstuffs" and group_of("Woolworths") == "Woolworths NZ"
    assert group_of("Unknown Mart") == "Unknown Mart"
    df = pd.DataFrame({"brand": ["Pams", "Pams", "Anchor", "Anchor"],
                       "vendor": ["New World", "PAK'nSAVE", "Woolworths", "New World"],
                       "products": [30, 30, 25, 25]})
    c = store_brand_candidates(df)
    assert c.brand.tolist() == ["Pams"] and c.only_sold_by.iloc[0] == "Foodstuffs"


def test_reload_code_picks_up_edits(tmp_path, monkeypatch):
    import sys
    pkg = tmp_path / "demo_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "mod.py").write_text("VALUE = 1\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    import demo_pkg.mod as m
    assert m.VALUE == 1
    (pkg / "mod.py").write_text("VALUE = 2  # edited\n")
    from nzgrocery.dev import reload_code
    assert reload_code("demo_pkg") == 2
    assert sys.modules["demo_pkg.mod"].VALUE == 2


def test_tag_fixes_from_first_real_run():
    """False matches found in the 2026-11-23 discovery report."""
    import pandas as pd
    from nzgrocery.features.tags import country_mentioned, tag_frame
    s = pd.Series(["Turkey Breast Roast", "Dried Apricots Product of Turkey", "Garage Project India Pale Ale 330ml",
                   "Chicken & Cranbrie Quiche (Made Instore)", "Loose Leaf Tea English Breakfast 125g",
                   "Early Light Sauvignon Blanc Low Alcohol 750mL", "Anchor Lite Milk 2L", "Pams Bulk Peanuts Repacked 500g"])
    t, c = tag_frame(s), country_mentioned(s)
    assert c.isna()[0] and c[1] == "turkey" and c.isna()[2]          # the meat and the beer aren't countries
    assert not t.origin_other_country[0] and t.origin_other_country[1] and not t.origin_other_country[2]
    assert t.made_instore[3] and not t.origin_statement[3]           # made instore is not an origin claim
    assert t.made_instore[7]                                         # repacked by the shop
    assert not t.loose_per_kg[4]                                     # loose leaf tea isn't sold loose
    assert t.low_alcohol[5] and not t.low_fat[5] and t.low_fat[6]


def test_super_value_is_woolworths_group_and_warehouse_brands_skipped():
    import pandas as pd
    assert group_of("Super Value") == "Woolworths NZ"
    df = pd.DataFrame({"brand": ["Woolworths", "Woolworths", "Revlon"], "vendor": ["Woolworths", "Super Value", "The Warehouse"],
                       "products": [100, 10, 50]})
    c = store_brand_candidates(df)
    assert list(c.brand) == ["Woolworths"]                           # Super Value no longer splits it; Revlon skipped
