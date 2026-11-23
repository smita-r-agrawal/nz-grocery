"""The daily robot: what GitHub Actions runs each morning.

    python -m nzgrocery.collect.robot

Settings come from environment variables (the workflow file sets them):
    HF_TOKEN    key to the locker. Comes from a GitHub Secret; never printed.
    HF_REPO     the locker, e.g. smita-r-agrawal/nz-grocery-daily
    MAX_STORES  optional: only this many stores (a test run, saved under test-runs/)
    FORCE       optional: "true" collects again even if today is already in the locker
    MIN_OK_SHARE optional: fail the run if fewer than this share of stores worked (default 0.95)

Exit code 0 = all good, or nothing to do. Exit code 1 = something needs a look:
GitHub then marks the run red and emails you.
"""
from __future__ import annotations

import os
import sys

from ..config import Settings, today_nz
from .cloud import push_day, remote_days
from .snapshot import run_snapshot


def _summary(text: str) -> None:
    """Print, and also add to the run's summary page on GitHub."""
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def main(api=None) -> int:
    token = os.environ.get("HF_TOKEN") or None
    repo = os.environ.get("HF_REPO", "").strip()
    max_stores = int(os.environ["MAX_STORES"]) if os.environ.get("MAX_STORES", "").strip() else None
    force = os.environ.get("FORCE", "").strip().lower() == "true"
    min_ok = float(os.environ.get("MIN_OK_SHARE", "0.95"))
    test_run = max_stores is not None

    if not repo:
        _summary("HF_REPO isn't set, so I don't know which locker to use.")
        return 1
    if not token and api is None:
        _summary("HF_TOKEN is empty. Check the secret is called exactly HF_TOKEN in Settings → Secrets → Actions.")
        return 1

    s = Settings()
    day = today_nz()

    if not test_run and not force and day in remote_days(repo, token, api=api):
        _summary(f"{day} is already in the locker. Nothing to do.")
        return 0

    result = run_snapshot(s, max_stores=max_stores, day=day)
    _summary(f"### {'Test run' if test_run else 'Snapshot'} {day}\n\n{result.summary()}")
    for p in result.problems[:10]:
        print("  problem:", p)

    if result.store_files_ok == 0:
        _summary("No store files worked, so nothing was uploaded. grocer.nz may be down; the back-up run will try again.")
        return 1

    saved_as = push_day(s, day, repo, token, api=api, test_run=test_run)
    _summary(f"Saved to the locker as `{saved_as}`.")

    share = result.store_files_ok / max(result.stores_requested, 1)
    if share < min_ok:
        _summary(f"Only {share:.0%} of stores worked (expected at least {min_ok:.0%}). Worth a look.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
