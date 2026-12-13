"""Pool lifetime and exclusive restore on the asynchronous wrapper."""

import asyncio
import threading

import apsw
import pytest

from nanasqlite import (
    AsyncNanaSQLite,
    NanaSQLite,
    NanaSQLiteConnectionError,
    NanaSQLiteDatabaseError,
    NanaSQLiteTransactionError,
)


@pytest.mark.parametrize("path", [":memory:", "file::memory:?cache=shared", ""])
def test_read_pool_requires_file_database(path):
    with pytest.raises(ValueError, match="read_pool_size"):
        AsyncNanaSQLite(path, read_pool_size=1)


@pytest.mark.parametrize("pool_size", [0, 1, 3])
async def test_arestore_rebinds_all_readers_and_children(tmp_path, pool_size):
    path = str(tmp_path / "live #1.db")
    backup = str(tmp_path / "backup.db")
    async with AsyncNanaSQLite(path, read_pool_size=pool_size) as db:
        child = await db.table("child")
        await child.aset("value", "old")
        await db.aset("original", 1)
        await db.abackup(backup)
        await child.aset("value", "updated")
        await db.aset("after", 2)
        assert len(await db.query()) == 2

        await db.arestore(backup)
        assert [key async for key in db.aiter_keys()] == ["original"]
        assert await child.aget("value") == "old"
        assert await child.fetch_one("SELECT key FROM data") == ("original",)
        for _ in range(pool_size + 1):
            assert await db.query(columns=["key"]) == [{"key": "original"}]
        assert await db.fetch_one("SELECT count(*) FROM data") == (1,)
        assert await db.fetch_all("SELECT key FROM data") == [("original",)]
        await db.aset("new", 3)
        assert await db.fetch_all("SELECT key FROM data ORDER BY key") == [("new",), ("original",)]
        if pool_size:
            with pytest.raises(apsw.ReadOnlyError):
                await db.fetch_all("DELETE FROM data")

    with NanaSQLite(path) as reopened:
        assert list(reopened.iter_keys()) == ["new", "original"]


async def test_rejected_restore_leaves_existing_database_and_pool_usable(tmp_path):
    path = str(tmp_path / "live.db")
    missing = str(tmp_path / "missing.db")
    async with AsyncNanaSQLite(path, read_pool_size=2) as db:
        child = await db.table("items")
        await db.aset("live", 2)
        with pytest.raises(NanaSQLiteConnectionError):
            await child.arestore(missing)
        async with db.transaction():
            with pytest.raises(NanaSQLiteTransactionError):
                await db.arestore(missing)
        with pytest.raises(NanaSQLiteDatabaseError):
            await db.arestore(missing)
        assert await db.query(columns=["key"]) == [{"key": "live"}]
        with pytest.raises(apsw.ReadOnlyError):
            await db.fetch_all("DELETE FROM data")


def pause(entered, release):
    entered.set()
    if not release.wait(5):
        raise AssertionError("Test worker timed out")


@pytest.mark.parametrize("outcome", ["complete", "cancel", "timeout"])
async def test_restore_waits_for_reader_after_its_caller_is_cancelled(tmp_path, outcome):
    path = str(tmp_path / "live.db")
    backup = str(tmp_path / "backup.db")
    entered, release = threading.Event(), threading.Event()
    timeout = 0.05 if outcome == "timeout" else None
    async with AsyncNanaSQLite(
        path,
        read_pool_size=1,
        max_pending_operations=1,
        admission_timeout=timeout,
    ) as db:
        await db.aset("original", 1)
        await db.abackup(backup)
        await db.aset("after", 2)
        child = await db.table("child")
        await child.aset("cached", 3)

        def borrower():
            with db._read_connection() as connection:
                pause(entered, release)
                return connection.execute("SELECT count(*) FROM data").fetchone()

        reader = asyncio.create_task(db._run_in_executor(borrower))
        try:
            reached = await asyncio.to_thread(entered.wait, 3)
            assert reached
            (worker,) = db._admission.active
            reader.cancel()
            with pytest.raises(asyncio.CancelledError):
                await reader
            restore = asyncio.create_task(db.arestore(backup))
            await asyncio.sleep(0)
            assert not restore.done()
            with pytest.raises(NanaSQLiteTransactionError, match="restore"):
                await child.aget("cached")
            with pytest.raises(NanaSQLiteTransactionError, match="restore"):
                await db.aset("concurrent", 3)
            if outcome == "timeout":
                with pytest.raises(asyncio.TimeoutError):
                    await restore
            elif outcome == "cancel":
                restore.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await restore
        finally:
            release.set()
        assert await worker == (2,)
        if outcome == "complete":
            await restore
        expected = 1 if outcome == "complete" else 2
        assert await db.fetch_one("SELECT count(*) FROM data") == (expected,)


async def test_restore_cancellation_drains_rebuild_before_close(tmp_path, monkeypatch):
    path = str(tmp_path / "live.db")
    backup = str(tmp_path / "backup.db")
    entered, release = threading.Event(), threading.Event()
    async with AsyncNanaSQLite(path, read_pool_size=1) as db:
        await db.aset("original", 1)
        await db.abackup(backup)
        await db.aset("later", 2)
        build = db._open_read_pool

        def paused_build():
            pause(entered, release)
            return build()

        monkeypatch.setattr(db, "_open_read_pool", paused_build)
        restore = asyncio.create_task(db.arestore(backup))
        try:
            reached = await asyncio.to_thread(entered.wait, 3)
            assert reached
            restore.cancel()
            await asyncio.sleep(0)
            restore.cancel()
            close = asyncio.create_task(db.close())
            await asyncio.sleep(0)
            assert not restore.done()
            assert not close.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await restore
        await asyncio.wait_for(close, 3)
        assert db._read_pool is None
    with NanaSQLite(path) as reopened:
        assert list(reopened.iter_keys()) == ["original"]


async def test_rebuild_failure_blocks_writable_fallback_and_cached_child(tmp_path, monkeypatch):
    path = str(tmp_path / "live.db")
    backup = str(tmp_path / "backup.db")
    async with AsyncNanaSQLite(path, read_pool_size=1) as db:
        child = await db.table("child")
        await db.aset("original", 1)
        await db.abackup(backup)
        await db.aset("later", 2)

        def failed_build():
            raise apsw.CantOpenError("no readers available")

        monkeypatch.setattr(db, "_open_read_pool", failed_build)
        with pytest.raises(NanaSQLiteConnectionError, match="reopen"):
            await db.arestore(backup)
        with pytest.raises(NanaSQLiteConnectionError, match="reopen"):
            await db.fetch_all("DELETE FROM data")
        with pytest.raises(NanaSQLiteConnectionError, match="reopen"):
            await child.aget("cached")
    with NanaSQLite(path) as reopened:
        assert list(reopened.iter_keys()) == ["original"]


async def test_incomplete_pool_initialization_releases_handles_and_allows_retry(tmp_path, monkeypatch):
    path = str(tmp_path / "live.db")
    db = AsyncNanaSQLite(path, read_pool_size=2, optimize=False)
    readers = []
    connect = apsw.Connection

    def fail_second_reader(*args, **kwargs):
        if kwargs.get("flags") == apsw.SQLITE_OPEN_READONLY:
            if readers:
                raise apsw.CantOpenError("second reader")
            readers.append(connect(*args, **kwargs))
            return readers[0]
        return connect(*args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(apsw, "Connection", fail_second_reader)
            with pytest.raises(apsw.CantOpenError, match="second reader"):
                await db.query(columns=["key"])
        assert db.sync_db is None
        with pytest.raises(apsw.ConnectionClosedError):
            readers[0].execute("SELECT 1")
        await db.aset("retry", 1)
        assert await db.query(columns=["key"]) == [{"key": "retry"}]
        with pytest.raises(apsw.ReadOnlyError):
            await db.fetch_all("DELETE FROM data")
    finally:
        await db.close()
