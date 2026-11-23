"""Settings in one place. Notebooks, scripts and apps all build a Settings object instead of hard-coding paths."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

NZ_TZ = ZoneInfo("Pacific/Auckland")
GROCER_BASE_URL = "https://assets-prod.grocer.nz/public"
USER_AGENT = "nzgrocery/0.1 (personal non-commercial project; with permission from grocer.nz)"


def in_colab() -> bool:
    return "google.colab" in sys.modules


def today_nz() -> str:
    return datetime.now(NZ_TZ).date().isoformat()


@dataclass
class Settings:
    root: Path = field(default_factory=lambda: Path(os.environ.get("NZGROCERY_ROOT", "grocery_project")))
    base_url: str = os.environ.get("NZGROCERY_BASE_URL", GROCER_BASE_URL)
    delay_seconds: float = float(os.environ.get("NZGROCERY_DELAY", "1.0"))
    retries: int = 3
    retry_wait_seconds: float = 5.0
    temp_dir: Path = field(default_factory=lambda: Path(os.environ.get("NZGROCERY_TMP", "/tmp")))

    # folders, all derived from root
    def raw_day(self, day: str) -> Path:
        return self.root / "raw" / day

    def processed_prices(self, day: str) -> Path:
        return self.root / "processed" / "daily_prices" / f"snapshot_date={day}"

    def discovery_dir(self, day: str) -> Path:
        return self.root / "discovery" / day


def colab_settings(mount_drive: bool = True, folder: str = "grocery_project", **overrides) -> Settings:
    """Settings for Google Colab: data lives in Google Drive so it survives session resets."""
    root = Path(folder)
    if in_colab() and mount_drive:
        from google.colab import drive  # type: ignore
        drive.mount("/content/drive")
        root = Path("/content/drive/MyDrive") / folder
    return Settings(root=root, **overrides)
