"""Value-bearing scans use the same exclusive key boundary as iter_keys."""

import asyncio

import apsw
import pytest

from nanasqlite import (
    AsyncNanaSQLite,
    NanaSQLite,
    NanaSQLiteDatabaseError,
    NanaSQLiteTransactionError,
    NanaSQLiteValidationError,
)
from nanasqlite.hooks import BaseHook


@pytest.mark.parametrize("batch_size", [1, 2, 5, 20])
def test_items_and_values_resume_after_empty_missing_or_last_key(batch_size):
    rows = [("", 0), ("a", 2), ("b'", None), ("d", 2), ("日", {"x": [1]})]
    with NanaSQLite(":memory:") as db:
        db.batch_update(dict(reversed(rows)))
        for boundary, start in [(None, 0), ("", 1), ("b'", 3), ("c", 3), ("日", 5)]:
            assert list(db.iter_items(batch_size, after_key=boundary)) == rows[start:]
            assert list(db.iter_values(batch_size, after_key=boundary)) == [v for _, v in rows[start:]]


def test_resume_mid_page_after_reopen_and_no_longer_present_boundary(tmp_path):
    path = str(tmp_path / "resume.db")
    rows = [(f"key{i:03d}", i) for i in range(250)]
    with NanaSQLite(path) as db:
        db.batch_update(dict(rows))
        scan = db.iter_items(8)
        done = [next(scan) for _ in range(11)]
        scan.close()
        boundary = done[-1][0]
        del db[boundary]
    with NanaSQLite(path) as db:
        assert done + list(db.iter_items(9, after_key=boundary)) == rows
        assert db.get_cache_stats()["entries"] == 0


def test_resume_uses_sqlite_column_collation(tmp_path):
    path = str(tmp_path / "collation.db")
    conn = apsw.Connection(path)
    conn.execute("CREATE TABLE data(key TEXT COLLATE NOCASE PRIMARY KEY, value TEXT NOT NULL)")
    conn.close()
    with NanaSQLite(path) as db:
        db.batch_update({"apple": 1, "Banana": 2, "cherry": 3})
        assert list(db.iter_items(1, after_key="APPLE")) == [("Banana", 2), ("cherry", 3)]
        assert list(db.iter_values(1, after_key="banana")) == [3]


class TrackingHook(BaseHook):
    def __init__(self):
        super().__init__()
        self.keys = []

    def after_read(self, db, key, value):
        self.keys.append(key)
        return (key, value)


def test_encrypted_child_scan_decodes_only_requested_page_without_filling_cache(tmp_path):
    aes = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead").AESGCM
    hook = TrackingHook()
    with NanaSQLite(str(tmp_path / "child.db"), encryption_key=aes.generate_key(128)) as parent:
        parent["b"] = "other table"
        with parent.table("records", hooks=[hook]) as child:
            child.batch_update({"a": 1, "b": 2, "c": 3, "d": 4})
            child.clear_cache()
            stream = child.iter_values(2, after_key="a")
            assert not hook.keys
            assert next(stream) == ("b", 2)
            assert hook.keys == ["b", "c"]
            assert child._connection.txn_state() == apsw.SQLITE_TXN_NONE
            child["d"] = 40
            assert list(stream) == [("c", 3), ("d", 40)]
            assert hook.keys == ["b", "c", "d"]
            assert not child.is_cached("b")
            assert not child.is_cached("c")


def test_value_scan_ignores_stale_cache_and_does_not_replace_it(tmp_path):
    path = str(tmp_path / "live.db")
    with NanaSQLite(path) as reader, NanaSQLite(path) as writer:
        reader["k"] = 0
        writer["k"] = 1
        assert list(reader.iter_values(after_key="a")) == [1]
        assert reader["k"] == 0


def test_v2_validates_before_flush_and_rejects_failed_writes(tmp_path):
    with NanaSQLite(str(tmp_path / "v2.db"), v2_mode=True, flush_mode="manual") as db:
        db["a"] = 1
        for scan in (db.iter_items, db.iter_values):
            for kwargs in ({"after_key": False}, {"batch_size": 2**63}, {"batch_size": 0}):
                with pytest.raises(NanaSQLiteValidationError):
                    list(scan(**kwargs))
        assert db.get_status()["pending_kvs_count"] == 1
        assert list(db.iter_values(after_key="")) == [1]
        assert db.get_status()["pending_kvs_count"] == 0
        db._connection.execute("CREATE TRIGGER fail BEFORE INSERT ON data BEGIN SELECT RAISE(ABORT,'fail'); END")
        db["b"] = 2
        with pytest.raises(NanaSQLiteDatabaseError, match="failed writes"):
            list(db.iter_values(after_key="a"))


async def test_async_child_both_spellings_and_early_close(tmp_path):
    hook = TrackingHook()
    async with AsyncNanaSQLite(str(tmp_path / "async.db"), max_pending_operations=1) as db:
        child = await db.table("records", hooks=[hook])
        await child.abatch_update({"": 1, "b": 2, "c": None, "d": 4})
        await child.clear_cache()
        values = child.aiter_values(1, after_key="")
        assert await values.__anext__() == ("b", 2)
        await values.aclose()
        assert hook.keys == ["b"]
        assert (await child.get_cache_stats())["entries"] == 0
        await asyncio.wait_for(child.aset("e", 5), timeout=5)
        assert [v async for v in child.iter_values(2, after_key="b")] == [("c", None), ("d", 4), ("e", 5)]
        assert [p async for p in child.aiter_items(1, after_key="c")] == [("d", ("d", 4)), ("e", ("e", 5))]
        assert [p async for p in child.iter_items(after_key="e")] == []
        await child.close()


async def test_async_invalid_boundary_and_existing_size_error():
    async with AsyncNanaSQLite(":memory:") as db:
        for scan in (db.aiter_items, db.aiter_values):
            bad_key = scan(after_key=0)
            with pytest.raises(NanaSQLiteValidationError, match="after_key"):
                await bad_key.__anext__()
            bad_size = scan(False)
            with pytest.raises(ValueError, match="batch_size"):
                await bad_size.__anext__()


async def test_buffered_async_values_still_check_transaction_ownership(tmp_path):
    async with AsyncNanaSQLite(str(tmp_path / "owned.db")) as db:
        await db.abatch_update({"a": 1, "b": 2})
        async with db.transaction():
            stream = db.aiter_values(2, after_key="")
            assert await stream.__anext__() == 1
            peer = asyncio.create_task(stream.__anext__())
            with pytest.raises(NanaSQLiteTransactionError):
                await peer
            await stream.aclose()
