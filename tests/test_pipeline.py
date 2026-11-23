"""End-to-end: snapshot and discovery against the fake grocer.nz server."""
import json

from nzgrocery.collect.snapshot import history_status, run_snapshot
from nzgrocery.discovery import sections as D
from nzgrocery.quality.checks import missing_days


def test_snapshot_runs_twice_safely(settings):
    r1 = run_snapshot(settings, day="2026-11-24")
    assert r1.stores_requested == 6 and r1.store_files_ok == 6 and r1.price_rows == 180 and not r1.problems
    manifest = json.loads((settings.raw_day("2026-11-24") / "manifest.json").read_text())
    assert len(manifest["files"]) == 7 and all(f["sha256"] for f in manifest["files"])
    r2 = run_snapshot(settings, day="2026-11-24")
    assert r2.status_counts == {"cached": 6}
    assert not list(settings.raw_day("2026-11-24").glob("*.duckdb"))   # unzipped copy stays off Drive


def test_snapshot_vendor_filter_and_status(settings):
    r = run_snapshot(settings, only_vendors=["Woolworths"], day="2026-11-24")
    assert r.stores_requested == 2
    run_snapshot(settings, max_stores=1, day="2026-11-26")
    st = history_status(settings)
    assert st["days"] == 2 and st["missing"] == ["2026-11-25"]


def test_missing_days():
    assert missing_days(["2026-11-01", "2026-11-04"]) == ["2026-11-02", "2026-11-03"]
    assert missing_days([]) == []


def test_discovery_end_to_end(settings):
    d = D.start(settings, day="2026-11-24")
    D.column_inventory(d)
    D.retailers(d)
    D.fetch_sample_prices(d, stores_per_vendor=1)
    D.brands(d)
    D.load_products(d)
    tags = D.origin_and_labels(d)
    sizes = D.pack_sizes(d)
    D.categories(d)
    D.todays_prices(d)
    hist = D.price_history(d, sample_products=5)
    paths = D.finish(d)
    report = paths["report"].read_text()
    assert "9b. How far back" in report and "Feature catalogue" in report
    assert tags.set_index("tag").loc["sold_each", "products"] == 5           # only the bananas, not the unit column
    assert sizes.size_unit.notna().all()
    assert hist["depth"].median_span_days.iloc[0] == 133


def test_snapshot_when_base_arrives_unzipped(settings, tmp_path):
    """The real grocer.nz delivery network often sends the .br file already unzipped."""
    import brotli
    from nzgrocery.sources import grocer
    day = "2026-11-27"
    raw = settings.raw_day(day)
    raw.mkdir(parents=True)
    # first fetch the normal (compressed) file, then replace it with its unzipped form before the run uses it
    br = grocer.fetch_base(settings, raw)
    br.write_bytes(brotli.decompress(br.read_bytes()))
    r = run_snapshot(settings, day=day)
    assert r.store_files_ok == 6 and not r.problems
    assert json.loads((raw / "manifest.json").read_text())["base_file_format"] == "duckdb"
