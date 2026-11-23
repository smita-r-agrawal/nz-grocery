"""Everything that knows about grocer.nz's file layout lives here, and only here.

If grocer.nz changes its files, this is the one module to update.
Data: grocer.nz public datasets, used with permission. Provided as-is, without warranty.
"""
from __future__ import annotations

from pathlib import Path

import brotli
import duckdb
import pandas as pd

from ..config import Settings
from ..utils.http import download

BASE_FILE = "base_v3.duckdb.br"
REQUIRED_TABLES = {"public_stores", "public_vendors", "public_products"}


class LayoutChanged(RuntimeError):
    """grocer.nz's files don't look the way this code expects."""


def base_url(s: Settings) -> str:
    return f"{s.base_url}/{BASE_FILE}"


def store_prices_url(s: Settings, store_id: int) -> str:
    return f"{s.base_url}/prices_per_store_v3/public_prices_{int(store_id)}.parquet"


def history_url(s: Settings, product_id: int) -> str:
    return f"{s.base_url}/price_history_v3/price_history_{int(product_id)}.parquet"


def fetch_base(s: Settings, dest_dir: Path) -> Path:
    dest = Path(dest_dir) / BASE_FILE
    status = download(base_url(s), dest, s.delay_seconds, s.retries, s.retry_wait_seconds)
    if not dest.exists():
        raise RuntimeError(f"Could not download the base database ({status}). Try again later.")
    return dest


class BadDownload(RuntimeError):
    """The downloaded file isn't a usable database (it's deleted so the next run downloads it again)."""


def _is_duckdb(data: bytes) -> bool:
    return data[8:12] == b"DUCK"          # every DuckDB file has "DUCK" at bytes 8-11


def base_file_format(path: Path) -> str:
    """'duckdb' if the delivery network already unzipped it, 'brotli' if still compressed, else 'unknown'."""
    head = Path(path).read_bytes()[:16]
    if _is_duckdb(head):
        return "duckdb"
    if head[:1] in (b"<", b"{"):
        return "unknown"
    return "brotli"


def read_base_database(path: Path) -> bytes:
    """Return the base database as DuckDB bytes, whichever form it arrived in.

    The file is named .br (Brotli-compressed), but grocer.nz's delivery network often unzips it
    on the way, so it can arrive as a ready-to-use DuckDB file. Both are handled.
    """
    path = Path(path)
    data = path.read_bytes()
    if _is_duckdb(data):
        return data
    if data[:1] in (b"<", b"{"):
        raise BadDownload(f"Expected the database but got a web page or message instead: {data[:200]!r}")
    try:
        out = brotli.decompress(data)
    except brotli.error as e:
        raise BadDownload(f"Not a DuckDB file and not Brotli-compressed ({len(data):,} bytes, starts {data[:12]!r})") from e
    if not _is_duckdb(out):
        raise BadDownload("Unzipped the file, but the result isn't a DuckDB database")
    return out


def open_base(compressed: Path, s: Settings, name: str = "base") -> duckdb.DuckDBPyConnection:
    """Put a working copy of the base database on local temp disk (not Drive) and open it read-only."""
    compressed = Path(compressed)
    db = Path(s.temp_dir) / f"{name}_{compressed.parent.name}.duckdb"
    if not db.exists():
        try:
            data = read_base_database(compressed)
        except BadDownload:
            compressed.unlink(missing_ok=True)   # don't keep a bad file: the next run downloads it again
            raise
        tmp = db.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(db)
    con = duckdb.connect(str(db), read_only=True)
    check_layout(con)
    return con


def tables(con) -> set[str]:
    return set(con.execute("select table_name from information_schema.tables").df().table_name)


def columns(con, table: str) -> list[str]:
    return list(con.execute(f'describe "{table}"').df().column_name) if table in tables(con) else []


def check_layout(con) -> None:
    missing = REQUIRED_TABLES - tables(con)
    if missing:
        raise LayoutChanged(f"Expected tables are missing: {sorted(missing)}. grocer.nz may have changed its layout.")


def stores(con, only_vendors: list[str] | None = None, enabled_only: bool = True) -> pd.DataFrame:
    where = "where coalesce(s.is_enabled, true)" if enabled_only and "is_enabled" in columns(con, "public_stores") else ""
    df = con.execute(f"""
        select s.id as store_id, s.name as store_name, v.id as vendor_id, v.name as vendor
        from public_stores s join public_vendors v on v.id = s.vendor_id {where}
        order by s.id""").df()
    if only_vendors:
        df = df[df.vendor.isin(only_vendors)]
    return df.reset_index(drop=True)


def fetch_store_prices(s: Settings, store_ids, dest_dir: Path, progress_every: int = 50) -> pd.DataFrame:
    rows = []
    store_ids = list(store_ids)
    for i, sid in enumerate(store_ids, 1):
        dest = Path(dest_dir) / f"public_prices_{int(sid)}.parquet"
        rows.append({"store_id": int(sid), "status": download(store_prices_url(s, sid), dest, s.delay_seconds, s.retries, s.retry_wait_seconds)})
        if progress_every and i % progress_every == 0:
            print(f"  {i}/{len(store_ids)} stores")
    return pd.DataFrame(rows)


def fetch_history(s: Settings, product_ids, dest_dir: Path, progress_every: int = 100) -> pd.DataFrame:
    rows = []
    product_ids = list(product_ids)
    for i, pid in enumerate(product_ids, 1):
        dest = Path(dest_dir) / f"price_history_{int(pid)}.parquet"
        rows.append({"product_id": int(pid), "status": download(history_url(s, pid), dest, s.delay_seconds, s.retries, s.retry_wait_seconds)})
        if progress_every and i % progress_every == 0:
            print(f"  {i}/{len(product_ids)} history files")
    return pd.DataFrame(rows)


def prices_relation(prices_dir: Path) -> str:
    """SQL snippet that reads all store price files in a folder."""
    return f"read_parquet('{Path(prices_dir) / '*.parquet'}', union_by_name=true)"


def history_relation(history_dir: Path) -> str:
    """SQL snippet for history files, with product_id taken from each file name."""
    glob = Path(history_dir) / "*.parquet"
    return (f"(select regexp_extract(filename, 'price_history_(\\d+)', 1)::int as product_id, * exclude (filename) "
            f"from read_parquet('{glob}', filename=true, union_by_name=true))")
