import brotli
import duckdb
import pytest

from nzgrocery.sources.grocer import BadDownload, base_file_format, open_base, read_base_database


@pytest.fixture
def duck_bytes(tmp_path):
    db = tmp_path / "real.duckdb"
    con = duckdb.connect(str(db))
    con.execute("create table public_vendors(id int, name varchar); create table public_stores(id int, vendor_id int, name varchar); create table public_products(id int, name varchar)")
    con.close()
    return db.read_bytes()


def test_already_unzipped_file_is_used_as_is(tmp_path, duck_bytes, settings):
    day = tmp_path / "raw" / "2026-11-23"; day.mkdir(parents=True)
    f = day / "base_v3.duckdb.br"
    f.write_bytes(duck_bytes)                      # what the delivery network actually sends
    assert base_file_format(f) == "duckdb"
    assert read_base_database(f) == duck_bytes
    open_base(f, settings, name="t1").close()


def test_brotli_file_is_unzipped(tmp_path, duck_bytes):
    f = tmp_path / "base_v3.duckdb.br"
    f.write_bytes(brotli.compress(duck_bytes))
    assert base_file_format(f) == "brotli"
    assert read_base_database(f) == duck_bytes


@pytest.mark.parametrize("content", [b"<html>Access denied</html>", b"\x00\x01garbage-bytes-here"])
def test_bad_file_gives_clear_error_and_is_deleted(tmp_path, content, settings):
    day = tmp_path / "raw" / "2026-11-24"; day.mkdir(parents=True)
    f = day / "base_v3.duckdb.br"
    f.write_bytes(content)
    with pytest.raises(BadDownload):
        open_base(f, settings, name="t2")
    assert not f.exists()                          # next run will download it again
