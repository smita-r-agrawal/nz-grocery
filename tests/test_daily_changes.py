"""Comparing two days: counts must match the changes we deliberately make."""
import duckdb
import pytest

from nzgrocery.analysis.daily_changes import compare_days, latest_two_days, saved_days
from nzgrocery.collect.snapshot import run_snapshot


def _make_day_b(settings, day_a, day_b):
    """Day B = day A with known edits: two regular rises in store 1, a new special, one listing gone, one new."""
    run_snapshot(settings, day=day_b)  # gives day B its raw base file and a processed file we then replace
    src = settings.processed_prices(day_a) / "prices.parquet"
    out = settings.processed_prices(day_b) / "prices.parquet"
    duckdb.execute(f"""
        copy (
          select '{day_b}'::date as snapshot_date, updated_at + interval 1 day as updated_at, store_id, product_id,
                 case when product_id in (1, 2) then original_price_cent + 50 else original_price_cent end as original_price_cent,
                 case when product_id = 3 and store_id = 1 then 100 else sale_price_cent end as sale_price_cent,
                 club_price_cent, online_price_cent, multibuy_price_cent, multibuy_quantity, collected_at
          from read_parquet('{src}')
          where not (store_id = 2 and product_id = 7)
          union all
          select '{day_b}'::date, now(), 1, 999, 500, null, null, null, null, null, now()
        ) to '{out}' (format parquet)""")


def test_compare_known_changes(settings):
    a, b = "2026-11-23", "2026-11-24"
    run_snapshot(settings, day=a)
    _make_day_b(settings, a, b)
    assert saved_days(settings) == [a, b]
    assert latest_two_days(settings) == (a, b)

    c = compare_days(settings, min_stores=1)
    moves = c.moves.set_index("vendor")
    assert moves.regular_up.sum() == 2 * 6       # products 1 and 2, in all 6 stores
    assert moves.regular_down.sum() == 0
    assert moves.specials_started.sum() == 1     # product 3 in store 1
    assert c.listings.gone_by_day_b.sum() == 1
    assert c.listings.new_on_day_b.sum() == 1
    assert set(c.widest_rises.change_pct) <= {round(100 * 50 / (499 + 10), 1), round(100 * 50 / (499 + 20), 1)}
    assert c.widest_drops.empty
    assert "→" in c.to_markdown()
    out = c.save(settings)
    assert (out / "report.md").exists() and (out / "moves.csv").exists() and (out / "glossary.csv").exists()
    assert "## Glossary" in (out / "report.md").read_text()


def test_compare_needs_two_days(settings):
    run_snapshot(settings, day="2026-11-23")
    with pytest.raises(ValueError, match="two saved days"):
        compare_days(settings)
    with pytest.raises(ValueError, match="earlier"):
        compare_days(settings, "2026-11-24", "2026-11-23")


def test_glossary_has_every_table():
    from nzgrocery.analysis.daily_changes import GLOSSARY, glossary
    assert set(GLOSSARY) == {"coverage", "listings", "moves", "widest_rises", "widest_drops"}
    assert len(glossary("moves")) == 12
    with pytest.raises(KeyError):
        glossary("nope")


def test_glossary_matches_real_columns(settings):
    """Every column the comparison produces has a meaning written down: no undocumented columns."""
    from nzgrocery.analysis.daily_changes import GLOSSARY
    a, b = "2026-11-23", "2026-11-24"
    run_snapshot(settings, day=a)
    _make_day_b(settings, a, b)
    c = compare_days(settings, min_stores=1)
    for table, cols in GLOSSARY.items():
        documented = {x.strip() for c_, _ in cols for x in c_.split(",")}
        actual = {col.replace(a, "<day>").replace(b, "<day>") for col in getattr(c, table).columns}
        actual = {"products <day B>" if col == "products <day>" else col for col in actual}
        assert actual <= documented, f"{table}: undocumented columns {actual - documented}"
