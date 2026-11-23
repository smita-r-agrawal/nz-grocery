"""Hand finished days from the GitHub robot to Colab, through a private Hugging Face dataset (the "locker").

The robot packs one day into a single file:
    days/YYYY-MM-DD.tar        (inside: raw/YYYY-MM-DD/... and processed/daily_prices/snapshot_date=YYYY-MM-DD/...)
Test runs (only a few stores) go to test-runs/YYYY-MM-DD.tar, so they never block the real daily run
and are never pulled into Drive.

Colab pulls any day it doesn't have yet, checks every file against the day's manifest, and only then
moves it into the project folder. A day that already exists in Drive is never overwritten.

One plain .tar per day (no extra compression: parquet is already compressed) keeps the locker to a
few hundred files a year, well inside Hugging Face's per-folder limits.
The locker is private: grocer.nz's raw data must never go into a public repository.
"""
from __future__ import annotations

import json
import re
import shutil
import tarfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from ..config import Settings
from ..utils.files import sha256

DAYS_DIR = "days"
TEST_DIR = "test-runs"
_DAY_FILE = re.compile(r"^days/(\d{4}-\d{2}-\d{2})\.tar$")


class BadArchive(RuntimeError):
    """The archive contains something it shouldn't, or its files don't match the manifest."""


def _hf_api(token: str | None):
    from huggingface_hub import HfApi  # optional dependency: pip install nzgrocery[cloud]
    return HfApi(token=token)


def _day_parts(s: Settings, day: str) -> list[Path]:
    """The folders that make up one day, relative to the project root."""
    return [s.raw_day(day).relative_to(s.root), s.processed_prices(day).relative_to(s.root)]


def is_complete_day(s: Settings, day: str) -> bool:
    return (s.raw_day(day) / "manifest.json").exists()


# ---------- packing (robot side) ----------

def pack_day(s: Settings, day: str, dest_dir: Path) -> Path:
    """Put one day's raw and processed folders into dest_dir/YYYY-MM-DD.tar."""
    if not is_complete_day(s, day):
        raise FileNotFoundError(f"{day}: no manifest.json, so the snapshot didn't finish")
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{day}.tar"
    part = out.with_suffix(".tar.part")
    with tarfile.open(part, "w") as tar:
        for rel in _day_parts(s, day):
            if (s.root / rel).exists():
                tar.add(s.root / rel, arcname=rel.as_posix())
    part.replace(out)
    return out


# ---------- unpacking (Colab side) ----------

def _check_members(tar: tarfile.TarFile, s: Settings, day: str) -> None:
    """Refuse anything outside this day's two folders, and anything that isn't a plain file or folder."""
    allowed = [PurePosixPath(p.as_posix()) for p in _day_parts(s, day)]
    for m in tar.getmembers():
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts:
            raise BadArchive(f"unsafe path in archive: {m.name}")
        if not (m.isfile() or m.isdir()):
            raise BadArchive(f"links and special files aren't allowed: {m.name}")
        if not any(p == a or a in p.parents for a in allowed):
            raise BadArchive(f"unexpected file for {day}: {m.name}")


def verify_day(root: Path, s: Settings, day: str) -> list[str]:
    """Check a day's files against its manifest. Returns a list of problems (empty = all good)."""
    rel_raw, rel_proc = _day_parts(s, day)
    raw = root / rel_raw
    manifest_path = raw / "manifest.json"
    if not manifest_path.exists():
        return ["manifest.json is missing"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    if manifest.get("day") != day:
        problems.append(f"manifest is for {manifest.get('day')}, not {day}")
    for f in manifest.get("files", []):
        p = raw / f["file"]
        if not p.exists():
            problems.append(f"missing: {f['file']}")
        elif p.stat().st_size != f["bytes"] or sha256(p) != f["sha256"]:
            problems.append(f"changed or damaged: {f['file']}")
    if manifest.get("price_rows", 0) > 0:
        tidy = root / rel_proc / "prices.parquet"
        if not tidy.exists():
            problems.append("processed prices.parquet is missing")
        else:
            import duckdb
            n = duckdb.execute(f"select count(*) from read_parquet('{tidy.as_posix()}')").fetchone()[0]
            if n != manifest["price_rows"]:
                problems.append(f"processed file has {n:,} rows, manifest says {manifest['price_rows']:,}")
    return problems


def unpack_day(archive: Path, s: Settings, day: str) -> str:
    """Check and unpack one day into the project folder. Returns 'added' or 'already had it'."""
    if is_complete_day(s, day):
        return "already had it"
    staging = Path(s.temp_dir) / f"unpack_{day}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with tarfile.open(archive, "r") as tar:
            _check_members(tar, s, day)
            tar.extractall(staging, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        problems = verify_day(staging, s, day)
        if problems:
            raise BadArchive(f"{day}: " + "; ".join(problems[:5]))
        # copy the processed folder first and the raw folder (with its manifest) last,
        # so a day only counts as complete once everything is in place
        for rel in reversed(_day_parts(s, day)):
            src = staging / rel
            if src.exists():
                shutil.copytree(src, s.root / rel, dirs_exist_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return "added"


# ---------- talking to the locker ----------

def remote_days(repo_id: str, token: str | None = None, api=None) -> list[str]:
    """Days saved in the locker (test runs not included), oldest first."""
    api = api or _hf_api(token)
    files = api.list_repo_files(repo_id=repo_id, repo_type="dataset")
    return sorted(m.group(1) for f in files if (m := _DAY_FILE.match(f)))


def push_day(s: Settings, day: str, repo_id: str, token: str | None = None, api=None, test_run: bool = False) -> str:
    """Pack a day and upload it to the locker. Returns the path it was saved under."""
    api = api or _hf_api(token)
    archive = pack_day(s, day, Path(s.temp_dir) / "outbox")
    path_in_repo = f"{TEST_DIR if test_run else DAYS_DIR}/{day}.tar"
    api.upload_file(path_or_fileobj=str(archive), path_in_repo=path_in_repo, repo_id=repo_id,
                    repo_type="dataset", commit_message=f"{'Test run' if test_run else 'Snapshot'} {day}")
    return path_in_repo


@dataclass
class PullResult:
    added: list = field(default_factory=list)
    already_had: list = field(default_factory=list)
    failed: dict = field(default_factory=dict)

    def summary(self) -> str:
        lines = [f"added {len(self.added)} day(s), already had {len(self.already_had)}, failed {len(self.failed)}"]
        lines += [f"  added: {d}" for d in self.added]
        lines += [f"  FAILED {d}: {why}" for d, why in self.failed.items()]
        return "\n".join(lines)


def pull_new_days(s: Settings, repo_id: str, token: str | None = None, api=None,
                  days: list[str] | None = None) -> PullResult:
    """Copy every day from the locker that isn't in the project folder yet. Safe to run any time."""
    api = api or _hf_api(token)
    result = PullResult()
    wanted = days or remote_days(repo_id, api=api)
    inbox = Path(s.temp_dir) / "inbox"
    for day in wanted:
        if is_complete_day(s, day):
            result.already_had.append(day)
            continue
        try:
            local = api.hf_hub_download(repo_id=repo_id, filename=f"{DAYS_DIR}/{day}.tar",
                                        repo_type="dataset", local_dir=str(inbox))
            result.added.append(day) if unpack_day(Path(local), s, day) == "added" else result.already_had.append(day)
        except Exception as e:  # one bad day shouldn't stop the others
            result.failed[day] = f"{type(e).__name__}: {e}"
        finally:
            (inbox / DAYS_DIR / f"{day}.tar").unlink(missing_ok=True)
    return result
