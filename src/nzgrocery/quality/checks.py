"""Data quality checks used by the collector and the analysis."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

PRICE_FILE_REQUIRED = {"store_id", "product_id"}


def check_price_file(path: Path, required: set[str] = PRICE_FILE_REQUIRED) -> str | None:
    """Return None if the file is fine, otherwise a short description of the problem."""
    try:
        cols = set(duckdb.execute(f"describe select * from read_parquet('{path}')").df().column_name)
    except Exception as e:  # unreadable or half-written
        return f"unreadable: {e}"
    missing = required - cols
    return f"missing columns {sorted(missing)}" if missing else None


def missing_days(day_folders: list[str]) -> list[str]:
    """Dates between the first and last snapshot that have no folder."""
    days = sorted(d for d in day_folders if len(d) == 10)
    if not days:
        return []
    all_days = pd.date_range(days[0], days[-1]).strftime("%Y-%m-%d")
    return sorted(set(all_days) - set(days))


def flag_price_outliers(df: pd.DataFrame, price_col: str = "original_price_cent") -> pd.Series:
    """True for prices that look wrong: missing, zero or negative, or over $1,000."""
    p = df[price_col]
    return p.isna() | (p <= 0) | (p > 100_000)
