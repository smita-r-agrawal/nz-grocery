"""The build record decides when notebook 06 can skip a slow step, so it must notice every real change."""
import os

import pytest

from nzgrocery.analysis import build_record as BR


def _files(folder, ids):
    folder.mkdir(parents=True, exist_ok=True)
    for i in ids:
        (folder / f"price_history_{i}.parquet").write_bytes(b"x" * i)


def test_same_files_skip_and_any_change_rebuilds(settings, tmp_path):
    folder = tmp_path / "history" / "2026-11-23"
    _files(folder, [1, 2, 3])
    out = tmp_path / "spells"; out.mkdir()
    fp = BR.history_fingerprint(folder, [1, 2, 3])
    BR.update_record(settings, "t", spells={"from": fp})
    rec = BR.load_record(settings, "t")                       # read back from disk, as the next session would
    assert BR.is_current(rec, "spells", BR.history_fingerprint(folder, [1, 2, 3]), out)

    (folder / "price_history_4.parquet").write_bytes(b"new")  # a new product's file
    assert not BR.is_current(rec, "spells", BR.history_fingerprint(folder, [1, 2, 3, 4]), out)
    (folder / "price_history_2.parquet").write_bytes(b"changed!!")   # a re-downloaded file
    assert not BR.is_current(rec, "spells", BR.history_fingerprint(folder, [1, 2, 3]), out)


def test_files_for_other_products_are_ignored(settings, tmp_path):
    folder = tmp_path / "h"
    _files(folder, [1, 2])
    a = BR.history_fingerprint(folder, [1, 2])
    _files(folder, [99])                                      # left over from an earlier list
    assert BR.history_fingerprint(folder, [1, 2]) == a


def test_missing_output_means_rebuild(settings, tmp_path):
    BR.update_record(settings, "t", spells={"from": {"files": 1}})
    rec = BR.load_record(settings, "t")
    assert not BR.is_current(rec, "spells", {"files": 1}, tmp_path / "deleted")
    assert not BR.is_current(rec, "specials", {"files": 1})  # never built


def test_record_keeps_other_entries_and_says_what_is_built(settings):
    BR.update_record(settings, "t", version="v5", spells={"summary": {"spells": 1200, "first_day": "2022-06-01",
                                                                     "latest_day": "2026-11-27"}})
    BR.update_record(settings, "t", use_chains=["Woolworths", "New World"],
                     specials={"drops": 5000, "since": "2024-01-01"})
    note = BR.ready_note(BR.load_record(settings, "t"))
    assert "v5" in note and "1,200 spells" in note and "Woolworths, New World" in note and "5,000 drops" in note


def test_story_notebook_says_run_06_first(settings):
    with pytest.raises(FileNotFoundError, match="notebook 06"):
        BR.load_record(settings, "nothing")
