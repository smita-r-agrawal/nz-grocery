"""Special reality check, on made-up histories where the right answer is known."""
import duckdb
import pandas as pd

from nzgrocery.analysis import spells as SP
from nzgrocery.analysis import specials_check as SC
from nzgrocery.collect.snapshot import run_snapshot


def _history(folder, product_id, store_id, segments, start="2025-01-01"):
    """segments: [(days, price_cent)], one record per day, stamped so the NZ date is the given day."""
    rows, day = [], pd.Timestamp(start)
    for n, price in segments:
        for _ in range(n):
            rows.append(f"(timestamptz '{(day - pd.Timedelta(days=1)).date()} 18:00:00+00', {store_id}, {price})")
            day += pd.Timedelta(days=1)
    folder.mkdir(parents=True, exist_ok=True)
    duckdb.execute(f"""copy (select * from (values {', '.join(rows)}) v(updated_at, store_id, price_cent))
                       to '{folder / f'price_history_{product_id}.parquet'}' (format parquet)""").fetchall()


def _build(settings, tmp_path):
    run_snapshot(settings, day="2026-11-23")
    folder = tmp_path / "hist"
    # 1 butter (dairy, 8-week window): $7.50 for 80 days, raised to $8.99 for 14, "special" $7.49 for 7, back to $8.99
    _history(folder, 1, 1, [(80, 750), (14, 899), (7, 749), (20, 899)])
    # 2 rice (pantry, 13 weeks): steady $5.00, a real special at $4.00, back to $5.00
    _history(folder, 2, 1, [(120, 500), (7, 400), (20, 500)])
    # 3 coffee (pantry): usual $5.00, raised to $7.00 for 10 days, drop to $5.50: still above usual
    _history(folder, 3, 1, [(100, 500), (10, 700), (7, 550), (20, 700)])
    # 4 tomatoes (produce, 6 weeks): only 10 days of history before a drop
    _history(folder, 4, 1, [(10, 500), (7, 300), (10, 500)])
    products = pd.DataFrame({"product_id": [1, 2, 3, 4], "name": ["Butter", "Rice", "Coffee", "Tomatoes"],
                             "aisle": ["Dairy & eggs", "Pantry", "Pantry", "Produce"],
                             "staple_group": ["Butter", "Rice", "Coffee", "Tomatoes & salad veg"]})
    SP.build_spells(settings, folder, "t", products=products)
    return SC.check_specials(settings, "t", since=None).set_index("product_id")


def test_labels_savings_and_afterwards(settings, tmp_path):
    c = _build(settings, tmp_path)

    b = c.loc[1]                                    # the trick: looks like 17% off, really about the usual price
    assert b.window_days == 56 and b.usual_price_cent == 750
    assert b.saving_vs_before_pct == 16.7 and b.real_saving_pct == 0.1
    assert b.label == "about its usual price" and b.rise_before and b.rise_above_usual_pct == 19.9
    assert b.afterwards == "back to the price before"

    assert c.loc[3].rise_before and c.loc[3].rise_above_usual_pct == 40.0

    r = c.loc[2]                                    # a genuine special
    assert r.window_days == 91 and r.usual_price_cent == 500
    assert r.real_saving_pct == 20.0 and r.label == "below its usual price" and not r.rise_before

    k = c.loc[3]                                    # still dearer than usual
    assert k.usual_price_cent == 500 and k.real_saving_pct == -10.0 and k.label == "above its usual price"

    assert c.loc[4].label == "not enough history"   # 10 of 42 days: under half the window


def test_windows_follow_agreed_settings():
    assert SC.window_days("Produce", "Bananas") == 42
    assert SC.window_days("Dairy & eggs", "Milk") == 56
    assert SC.window_days("Dairy & eggs", "Plant-based milk") == 91
    assert SC.window_days("Pantry", "Rice") == 91 and SC.window_days(None, None) == 91
    assert min(SC.WINDOW_BY_AISLE.values()) > SC.RISE_LOOKBACK_DAYS   # a recent rise can't become "usual"
    assert SC.ABOUT_USUAL_PCT == 5.0


def test_summary_tables(settings, tmp_path):
    c = _build(settings, tmp_path).reset_index()
    t = SC.summarise(c, min_stores=1)
    chain = t["by_chain"].iloc[0]
    assert chain.drops == 4 and chain["about its usual price %"] == 25.0
    assert set(t["by_aisle"].aisle) == {"Dairy & eggs", "Pantry", "Produce"}
    ex = t["examples"]          # butter and coffee followed a rise. Coffee: 21.4% off "before", yet 10% above usual
    assert list(ex.product_name) == ["Coffee", "Butter"]
    assert list(ex.gap_pts) == [31.4, 16.6]
    assert (SC.save(c, settings, "t")).exists()
    out = SC.save_story(t, settings, "t")
    assert (out / "report.md").exists() and "## Glossary" in (out / "report.md").read_text()


def test_weekly_specials_cycle_is_not_a_rise(settings, tmp_path):
    """Back to normal after the last special isn't a rise: only going above the usual price is."""
    run_snapshot(settings, day="2026-11-23")
    folder = tmp_path / "cycle"
    _history(folder, 9, 1, [(21, 500), (7, 400)] * 8)      # a 7-day special every 4 weeks, regular price never changes
    SP.build_spells(settings, folder, "cycle", products=pd.DataFrame(
        {"product_id": [9], "name": ["Tea"], "aisle": ["Pantry"], "staple_group": ["Tea"]}))
    c = SC.check_specials(settings, "cycle", since=None)
    judged = c[c.label != "not enough history"]
    assert len(judged) >= 5
    assert not judged.rise_before.any()
    assert (judged.label == "below its usual price").all() and (judged.real_saving_pct == 20.0).all()


def test_only_chosen_chains_are_checked(settings, tmp_path):
    c = _build(settings, tmp_path)
    assert len(SC.check_specials(settings, "t", since=None, vendors=["Woolworths"])) == len(c)
    assert SC.check_specials(settings, "t", since=None, vendors=["New World"]).empty
    note = "Chains left out: Fresh Choice (history doesn't match the shelf)."
    assert note in SC.report(SC.summarise(c.reset_index(), min_stores=1), "t", note)
    assert "including loyalty-card" in SC.report(SC.summarise(c.reset_index(), min_stores=1), "t")
