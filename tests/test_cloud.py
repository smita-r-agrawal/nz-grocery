"""Robot → locker → Colab round trip, with a fake Hugging Face locker (no internet, no token)."""
import io
import shutil
import tarfile
from pathlib import Path

import pytest

from nzgrocery.collect import cloud, robot
from nzgrocery.collect.snapshot import run_snapshot
from nzgrocery.config import Settings, today_nz


class FakeLocker:
    """Behaves like the bits of huggingface_hub.HfApi we use."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.commits = []

    def list_repo_files(self, repo_id, repo_type):
        return sorted(p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*") if p.is_file())

    def upload_file(self, path_or_fileobj, path_in_repo, repo_id, repo_type, commit_message):
        dest = self.folder / path_in_repo
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path_or_fileobj, dest)
        self.commits.append(commit_message)

    def hf_hub_download(self, repo_id, filename, repo_type, local_dir):
        dest = Path(local_dir) / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.folder / filename, dest)
        return str(dest)


@pytest.fixture
def locker(tmp_path):
    return FakeLocker(tmp_path / "locker")


def colab_settings(tmp_path, settings):
    return Settings(root=tmp_path / "drive", base_url=settings.base_url, temp_dir=tmp_path / "colab_tmp")


def test_round_trip(settings, locker, tmp_path):
    day = "2026-11-24"
    res = run_snapshot(settings, day=day)
    cloud.push_day(settings, day, "me/locker", api=locker)
    assert cloud.remote_days("me/locker", api=locker) == [day]

    colab = colab_settings(tmp_path, settings)
    out = cloud.pull_new_days(colab, "me/locker", api=locker)
    assert out.added == [day] and not out.failed
    assert cloud.verify_day(colab.root, colab, day) == []
    assert (colab.processed_prices(day) / "prices.parquet").exists()
    assert res.price_rows > 0

    again = cloud.pull_new_days(colab, "me/locker", api=locker)  # second pull does nothing
    assert again.added == [] and again.already_had == [day]


def test_never_overwrites_a_day_already_in_drive(settings, locker, tmp_path):
    day = "2026-11-24"
    run_snapshot(settings, day=day)
    cloud.push_day(settings, day, "me/locker", api=locker)
    colab = colab_settings(tmp_path, settings)
    run_snapshot(Settings(root=colab.root, base_url=settings.base_url, delay_seconds=0, temp_dir=tmp_path), day=day)
    before = (colab.raw_day(day) / "manifest.json").read_text()
    assert cloud.pull_new_days(colab, "me/locker", api=locker).already_had == [day]
    assert (colab.raw_day(day) / "manifest.json").read_text() == before


def test_damaged_archive_is_refused(settings, locker, tmp_path):
    day = "2026-11-24"
    run_snapshot(settings, day=day)
    archive = cloud.pack_day(settings, day, tmp_path / "out")
    # damage one price file inside the archive
    bad = tmp_path / "bad.tar"
    with tarfile.open(archive) as src, tarfile.open(bad, "w") as dst:
        for m in src.getmembers():
            data = src.extractfile(m).read() if m.isfile() else None
            if data and m.name.endswith(".parquet") and "/prices/" in m.name:
                data = data[:-10] + b"0" * 10
            dst.addfile(m, io.BytesIO(data) if data is not None else None)
    colab = colab_settings(tmp_path, settings)
    with pytest.raises(cloud.BadArchive, match="damaged"):
        cloud.unpack_day(bad, colab, day)
    assert not cloud.is_complete_day(colab, day)  # nothing half-copied


def test_unsafe_paths_are_refused(settings, tmp_path):
    day = "2026-11-24"
    bad = tmp_path / "evil.tar"
    with tarfile.open(bad, "w") as tar:
        info = tarfile.TarInfo("../../outside.txt")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"hi"))
    colab = colab_settings(tmp_path, settings)
    with pytest.raises(cloud.BadArchive, match="unsafe"):
        cloud.unpack_day(bad, colab, day)
    other = tmp_path / "other.tar"
    with tarfile.open(other, "w") as tar:
        info = tarfile.TarInfo("raw/2020-01-01/x.txt")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"hi"))
    with pytest.raises(cloud.BadArchive, match="unexpected"):
        cloud.unpack_day(other, colab, day)


def _robot_env(monkeypatch, settings, **extra):
    monkeypatch.setenv("NZGROCERY_ROOT", str(settings.root))
    monkeypatch.setenv("HF_REPO", "me/locker")
    for k in ("MAX_STORES", "FORCE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    # Settings() reads base_url and delay when the module loads, so point them at the mock server here
    monkeypatch.setattr(robot, "Settings", lambda: Settings(root=settings.root, base_url=settings.base_url,
                                                            delay_seconds=0, retry_wait_seconds=0,
                                                            temp_dir=settings.temp_dir))


def test_robot_daily_run_then_skip(settings, locker, monkeypatch):
    _robot_env(monkeypatch, settings)
    assert robot.main(api=locker) == 0
    assert cloud.remote_days("me/locker", api=locker) == [today_nz()]
    assert robot.main(api=locker) == 0            # back-up run: already saved, does nothing
    assert len(locker.commits) == 1
    monkeypatch.setenv("FORCE", "true")
    assert robot.main(api=locker) == 0            # forced: collects again
    assert len(locker.commits) == 2


def test_robot_test_run_goes_to_test_folder(settings, locker, monkeypatch):
    _robot_env(monkeypatch, settings, MAX_STORES="2")
    assert robot.main(api=locker) == 0
    assert cloud.remote_days("me/locker", api=locker) == []      # doesn't count as a real day
    assert any(f.startswith("test-runs/") for f in locker.list_repo_files("me/locker", "dataset"))


def test_robot_needs_repo_and_token(settings, monkeypatch):
    _robot_env(monkeypatch, settings)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert robot.main() == 1
    monkeypatch.setenv("HF_REPO", "")
    assert robot.main() == 1
