from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import uuid
import pgserver
import psycopg
from psycopg.types.json import Jsonb

with TemporaryDirectory() as folder:
    server = pgserver.get_server(Path(folder))
    url = server.get_uri()
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(
            "create role anon;create role authenticated;create role service_role;create schema storage;create table storage.buckets(id text,name text,public boolean,file_size_limit bigint,allowed_mime_types text[])"
        )
        db.execute(Path("sql/001.sql").read_text())
        db.execute("insert into eh.users(id,roblox,balance) values(1,1,50000000)")
        gate = Barrier(16)

        def request(_):
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute("set role service_role")
                gate.wait(timeout=15)
                try:
                    conn.execute(
                        "select public.eh_api(1,'withdraw',%s)",
                        (Jsonb(dict(key=str(uuid.uuid4()), amount=1500000)),),
                    )
                    return True
                except psycopg.errors.UniqueViolation:
                    return False

        with ThreadPoolExecutor(16) as pool:
            assert sum(pool.map(request, range(16))) == 1
        assert db.execute("select available from eh.wallets").fetchone()[0] == 48500000
        print("PASS 16 simultaneous requests, one reservation")
    server.cleanup()
