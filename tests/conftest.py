"""Test fixtures: a tiny fake copy of grocer.nz's documented file layout, served on localhost."""
import functools
import http.server
import threading

import brotli
import duckdb
import pytest

from nzgrocery.config import Settings


def _build_mock(root):
    pub = root / "public"
    (pub / "prices_per_store_v3").mkdir(parents=True)
    (pub / "price_history_v3").mkdir(parents=True)
    db = root / "base.duckdb"
    con = duckdb.connect(str(db))
    con.execute("create table public_vendors(id int, name varchar); insert into public_vendors values (1,'Woolworths'),(2,'PAK''nSAVE'),(3,'New World')")
    con.execute("create table public_stores(id int, vendor_id int, name varchar, is_enabled boolean)")
    for i in range(1, 7):
        con.execute("insert into public_stores values (?,?,?,true)", [i, (i - 1) % 3 + 1, f"Store {i}"])
    items = [("Anchor", "Butter", "500g"), ("Pams", "Free Range Eggs", "12pk"), ("Woolworths", "Milk", "2L"),
             ("", "NZ Royal Gala Apples", "per kg"), ("", "Bananas Imported Ecuador", "each"), ("Coke", "Coke", "6 x 330ml")]
    con.execute("create table public_products(id int, name varchar, brand varchar, unit varchar, size varchar, redirected_to int)")
    pid = 0
    for _ in range(5):
        for b, n, s in items:
            pid += 1
            con.execute("insert into public_products values (?,?,?,?,?,null)", [pid, f"{b} {n}".strip(), b or None, "ea", s])
    con.execute("create table public_collections(id int, name varchar, is_comparable boolean); insert into public_collections values "
                "(1,'Pantry',true),(2,'Dairy',true),(3,'Milk',true),(4,'Butter & Spreads',false),(5,'Eggs',false),"
                "(6,'Fresh Milk',false),(7,'Apples',false),(8,'Bananas',false),(9,'Soft Drinks',false)")
    con.execute("create table public_collection_hierarchy(parent_id int, child_id int); insert into public_collection_hierarchy values "
                "(2,3),(2,4),(2,5),(3,6),(1,7),(1,8),(1,9)")
    con.execute("create table public_collection_members(collection_id int, product_id int); insert into public_collection_members select 1 + id % 3, id from public_products")
    # realistic leaf categories, one per kind of item (Butter, Eggs, Milk, Apples, Bananas, Coke)
    con.execute("insert into public_collection_members select 4 + (id - 1) % 6, id from public_products")
    for s in range(1, 7):
        con.execute(f"""copy (select now() updated_at, {s} store_id, id product_id, 499 + id * 10 original_price_cent,
            case when id % 4 = 0 then 399 end sale_price_cent, case when id % 5 = 0 then 350 end club_price_cent,
            null::int online_price_cent, null::int multibuy_price_cent, null::int multibuy_quantity
            from public_products) to '{pub}/prices_per_store_v3/public_prices_{s}.parquet' (format parquet)""")
    for p in range(1, pid + 1):
        con.execute(f"""copy (select (timestamp '2026-01-05 18:00' + interval (g * 7) day)::timestamptz updated_at, 1 store_id,
            (500 - case when g % 3 = 0 then 100 else 0 end)::int price_cent from range(0, 20) t(g))
            to '{pub}/price_history_v3/price_history_{p}.parquet' (format parquet)""")
    con.close()
    (pub / "base_v3.duckdb.br").write_bytes(brotli.compress(db.read_bytes()))


@pytest.fixture(scope="session")
def mock_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("mock")
    _build_mock(root)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/public"
    srv.shutdown()


@pytest.fixture
def settings(tmp_path, mock_server):
    return Settings(root=tmp_path / "project", base_url=mock_server, delay_seconds=0, retry_wait_seconds=0,
                    temp_dir=tmp_path)
