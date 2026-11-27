"""Download grocer.nz's full price history for a chosen list of products.

grocer.nz keeps one history file per product (every store, every day, back to mid-2022).
There are ~117,000 products, so I never fetch them all: only a chosen list (e.g. the 500 staples),
one file per second, as agreed with grocer.nz. Anything much bigger: ask Roc first.

Layout (raw files are never edited):
    raw/history/<download day>/price_history_<product id>.parquet
    raw/history/<download day>/manifest.json

Safe to re-run: files already downloaded are skipped, so a disconnected Colab session just carries on.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import duckdb

from ..config import NZ_TZ, Settings, today_nz
from ..sources import grocer
from ..utils.files import sha256, write_json

POLITE_LIMIT = 2_000   # above this many files in one go, check with grocer.nz first


def history_dir(s: Settings, download_day: str) -> Path:
    return s.root / "raw" / "history" / download_day


def _readable(path: Path) -> str | None:
    try:
        n = duckdb.execute(f"select count(*) from read_parquet('{path.as_posix()}')").fetchone()[0]
        return None if n > 0 else "empty file"
    except Exception as e:  # damaged or half-written file
        return f"unreadable: {type(e).__name__}"


def fetch_product_history(s: Settings, product_ids, download_day: str | None = None, list_name: str = "",
                          allow_large: bool = False) -> dict:
    """Download history files for these products. Returns a summary dict (also saved as manifest.json)."""
    ids = sorted({int(p) for p in product_ids})
    if len(ids) > POLITE_LIMIT and not allow_large:
        raise ValueError(f"{len(ids):,} files is a big download. Check with grocer.nz first, "
                         "then pass allow_large=True.")
    day = download_day or today_nz()
    dest = history_dir(s, day)
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {len(ids)} history files to {dest} (about {len(ids) * s.delay_seconds / 60:.0f} min; "
          "files already there are skipped)")
    status = grocer.fetch_history(s, ids, dest)

    problems = []
    for pid in ids:
        f = dest / f"price_history_{pid}.parquet"
        if f.exists():
            issue = _readable(f)
            if issue:
                problems.append({"product_id": pid, "problem": issue})
                f.unlink()  # so the next run downloads it again
    files = sorted(dest.glob("price_history_*.parquet"))
    manifest = {
        "download_day": day, "list": list_name, "requested": len(ids), "files_ok": len(files),
        "status_counts": status.status.value_counts().to_dict(), "problems": problems,
        "created_at_nz": datetime.now(NZ_TZ).isoformat(), "source": s.base_url,
        "files": [{"file": f.name, "bytes": f.stat().st_size, "sha256": sha256(f)} for f in files],
    }
    write_json(dest / "manifest.json", manifest)
    mb = sum(f["bytes"] for f in manifest["files"]) / 1e6
    print(f"{len(files)}/{len(ids)} files OK, {mb:,.0f} MB, {len(problems)} problems")
    return manifest
