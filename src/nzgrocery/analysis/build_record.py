"""The build record: a small note, saved in Drive, of what notebook 06 built and from which files.

Why: building the price changes table (5-10 min) and the special check (1-2 min) only needs redoing when
their inputs change. Each slow step writes down a "fingerprint" of what it used; next time, if the
fingerprint is the same, the step is skipped and the saved result is used. Story notebooks (08) read
the record to know which table, list version and chains to use, without re-running anything.

Saved at processed/builds/<name>.json. Holds names, counts, dates and chain decisions only, no prices.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..config import Settings


def record_path(s: Settings, name: str) -> Path:
    return s.root / "processed" / "builds" / f"{name}.json"


def load_record(s: Settings, name: str) -> dict:
    p = record_path(s, name)
    if not p.exists():
        raise FileNotFoundError(f"Nothing built yet for {name}. Run notebook 06 first.")
    return json.loads(p.read_text(encoding="utf-8"))


def update_record(s: Settings, name: str, **info) -> dict:
    """Add or replace entries in the record (other entries are kept) and save it."""
    p = record_path(s, name)
    rec = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"name": name}
    rec.update(info)
    rec["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8")
    return rec


def history_fingerprint(folder: Path, product_ids) -> dict:
    """What the history files for these products look like now: how many, how big, newest change.
    If any file is added, re-downloaded or changed, the fingerprint changes."""
    wanted = {int(p) for p in product_ids}
    files = [f for f in Path(folder).glob("price_history_*.parquet") if int(f.stem.rsplit("_", 1)[1]) in wanted]
    stats = [f.stat() for f in files]
    return {"folder": Path(folder).name, "files": len(files), "bytes": sum(x.st_size for x in stats),
            "newest_change": max((x.st_mtime for x in stats), default=0)}


def is_current(rec: dict, step: str, fingerprint: dict, needed: Path | None = None) -> bool:
    """True when `step` was last built from exactly this fingerprint (and its output still exists)."""
    done = rec.get(step) or {}
    if needed is not None and not Path(needed).exists():
        return False
    return done.get("from") == fingerprint


def ready_note(rec: dict) -> str:
    """One plain line saying what is built, for the end of notebook 06 and the start of notebook 08."""
    sp = rec.get("spells", {}).get("summary", {})
    sc = rec.get("specials", {})
    parts = [f"List {rec.get('version', '?')}"]
    if sp:
        parts.append(f"price changes table: {sp.get('spells', 0):,} spells, {sp.get('first_day')} to {sp.get('latest_day')}")
    if rec.get("use_chains") is not None:
        parts.append("chains used: " + (", ".join(rec["use_chains"]) or "none"))
    if sc:
        parts.append(f"special check: {sc.get('drops', 0):,} drops since {sc.get('since')}")
    return "; ".join(parts) + "."
