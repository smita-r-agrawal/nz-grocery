"""Polite, safe downloads."""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from pathlib import Path

from ..config import USER_AGENT


def download(url: str, dest: Path, delay: float = 1.0, retries: int = 3, retry_wait: float = 5.0) -> str:
    """Download url to dest. Returns 'cached', 'ok', 'http 404' etc., or 'failed'.

    - pauses `delay` seconds before every request (gentle on the source)
    - retries with growing waits on network errors
    - writes to a temporary file first, so a broken download never replaces a good file
    """
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return "cached"
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries):
        time.sleep(delay)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = resp.read()
            if not data:
                raise ValueError("empty response")
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return "ok"
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return f"http {e.code}"
        except Exception:
            pass
        time.sleep(retry_wait * (attempt + 1))
    return "failed"
