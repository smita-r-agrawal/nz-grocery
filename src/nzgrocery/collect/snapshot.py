"""Daily snapshot: save today's grocer.nz prices exactly as downloaded, plus one tidy file for analysis.

Layout (under Settings.root):
    raw/YYYY-MM-DD/base_v3.duckdb.br
    raw/YYYY-MM-DD/prices/public_prices_<store>.parquet
    raw/YYYY-MM-DD/manifest.json
    processed/daily_prices/snapshot_date=YYYY-MM-DD/prices.parquet

Safe to run twice a day: files already saved are skipped.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

import duckdb

from ..config import NZ_TZ, Settings, today_nz
from ..quality.checks import check_price_file, missing_days
from ..sources import grocer
from ..utils.files import sha256, write_json


@dataclass
class SnapshotResult:
    day: str
    stores_requested: int
    store_files_ok: int
    price_rows: int
    problems: list = field(default_factory=list)
    status_counts: dict = field(default_factory=dict)

    def summary(self) -> str:
        return (f"{self.day}: {self.store_files_ok}/{self.stores_requested} store files OK, "
                f"{self.price_rows:,} price rows, {len(self.problems)} problems")


def run_snapshot(s: Settings, only_vendors: list[str] | None = None, max_stores: int | None = None,
                 day: str | None = None) -> SnapshotResult:
    day = day or today_nz()
    raw = s.raw_day(day)
    raw.mkdir(parents=True, exist_ok=True)

    base = grocer.fetch_base(s, raw)
    con = grocer.open_base(base, s, name="snapshot")
    st = grocer.stores(con, only_vendors)
    if max_stores:
        st = st.head(max_stores)
    con.close()

    status = grocer.fetch_store_prices(s, st.store_id, raw / "prices")

    problems = []
    files = sorted((raw / "prices").glob("*.parquet"))
    for f in files:
        issue = check_price_file(f)
        if issue:
            problems.append({"file": f.name, "problem": issue})
            f.unlink()  # broken file: remove so the next run re-downloads it
    good = [f for f in files if f.exists()]

    rows = 0
    if good:
        out = s.processed_prices(day)
        out.mkdir(parents=True, exist_ok=True)
        duckdb.execute(f"""
            copy (select '{day}'::date as snapshot_date, *, now() as collected_at
                  from {grocer.prices_relation(raw / 'prices')})
            to '{out / 'prices.parquet'}' (format parquet)""")
        rows = duckdb.execute(f"select count(*) from read_parquet('{out / 'prices.parquet'}')").fetchone()[0]

    result = SnapshotResult(day, len(st), len(good), rows, problems, status.status.value_counts().to_dict())
    write_json(raw / "manifest.json", {
        **asdict(result),
        "created_at_nz": datetime.now(NZ_TZ).isoformat(),
        "source": s.base_url,
        "base_file_format": grocer.base_file_format(base),
        "files": [{"file": str(p.relative_to(raw)), "bytes": p.stat().st_size, "sha256": sha256(p)} for p in [base, *good]],
    })
    return result


def history_status(s: Settings) -> dict:
    """How many days collected so far, which are missing, and storage used.
    Only date-named folders are days (raw/ also holds e.g. the 'history' downloads)."""
    import re
    raw_root = s.root / "raw"
    folders = [p for p in raw_root.iterdir() if p.is_dir()] if raw_root.exists() else []
    day_dirs = [p for p in folders if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)]
    days = sorted(p.name for p in day_dirs)
    mb = lambda dirs: round(sum(f.stat().st_size for d in dirs for f in d.rglob("*") if f.is_file()) / 1e6, 1)
    other = [p for p in folders if p not in day_dirs]
    return {"days": len(days), "first": days[0] if days else None, "latest": days[-1] if days else None,
            "missing": missing_days(days), "raw_mb": mb(day_dirs), "other_folders_mb": mb(other)}
