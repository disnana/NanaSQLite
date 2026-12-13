"""Connection ownership, cache publication and cancellation at transaction boundaries."""

import asyncio
import threading

import apsw
import pytest

from nanasqlite import (
    AsyncNanaSQLite,
    NanaSQLite,
    NanaSQLiteDatabaseError,
    NanaSQLiteTransactionError,
    NanaSQLiteValidationError,
    UniqueHook,
)


def test_child_transforms_join_the_opening_transaction():
    with NanaSQLite(":memory:") as db, db.table("items") as child:
        child["count"] = 2
        db.begin_transaction()
        db["parent"] = 1
        assert child.in_transaction()
        count = child.increment("count")
        info = child.patch("info", {"paid": True}, create=True)
        assert count == 3
        assert info == {"paid": True}
        with pytest.raises(KeyError):
            child.increment("missing")
        for operation in (child.begin_transaction, child.commit, child.rollback):
            with pytest.raises(NanaSQLiteTransactionError):
                operation()
        assert db.get_fresh("parent") == 1
        assert child.get_fresh("count") == 3
        db.rollback()
        assert not child.in_transaction()
        assert child["count"] == 2
        assert "info" not in child
        assert "parent" not in db

        with child.transaction():
            db.increment("parent", default=0)
        assert db.get_fresh("parent") == 1


def test_failed_begin_for_increment_does_not_rollback_unmanaged_transaction():
    with NanaSQLite(":memory:") as db, db.table("child") as child:
        db.execute("BEGIN")
        try:
            db["outer"] = 7
            with pytest.raises(apsw.SQLError):
                child.increment("n", default=0)
            assert not db._connection.getautocommit()
            assert db.get_fresh("outer") == 7
        finally:
            if not db._connection.getautocommit():
                db.execute("ROLLBACK")


def test_rollback_invalidates_siblings_descendants_and_unique_indexes():
    with NanaSQLite(":memory:") as root:
        owner = root.table("orders")
        child = root.table("users")
        # A live grandchild can outlast its intermediate wrapper.
        grandchild = child.table("temporary").table("emails", hooks=[UniqueHook("email", use_index=True)])
        child["k"] = "old"
        grandchild["first"] = {"email": "a"}
        owner.begin_transaction()
        root["created"] = 1
        del child["k"]
        grandchild["first"] = {"email": "b"}
        owner.rollback()
        assert "created" not in root
        assert child["k"] == "old"
        assert grandchild["first"] == {"email": "a"}
        grandchild["second"] = {"email": "b"}
        with pytest.raises(NanaSQLiteValidationError):
            grandchild["third"] = {"email": "a"}


@pytest.mark.parametrize("cache", ["unbounded", "lru"])
def test_busy_batch_delete_does_not_publish_uncommitted_absences(tmp_path, cache):
    path = str(tmp_path / "busy.db")
    options = {"cache_strategy": cache, "cache_size": 8}
    with NanaSQLite(path, optimize=False, **options) as db, NanaSQLite(path, optimize=False) as reader:
        db["k"] = 5
        reader.execute("BEGIN")
        try:
            reader.fetch_all("SELECT * FROM data")
            with pytest.raises(apsw.BusyError):
                db.batch_delete(["k", "missing"])
        finally:
            reader.execute("ROLLBACK")
        assert db._connection.getautocommit()
        assert db.get("k") == db.get_fresh("k") == 5
        db.batch_delete(["k"])
        assert "k" not in db
        assert reader.get_fresh("k") is None


@pytest.mark.asyncio
async def test_foreign_tasks_cannot_join_transaction_through_cache_child_or_pool(tmp_path):
    path = str(tmp_path / "owner.db")
    async with AsyncNanaSQLite(path, read_pool_size=1) as db:
        child = await db.table("child")
        await db.aset("k", 1)
        await child.aset("count", 1)

        async def abort_transaction():
            async with db.transaction():
                await db.aset("k", 2)
                count = await child.aincrement("count")
                assert count == 2
                assert await db.fetch_one("SELECT value FROM data") == ("2",)
                assert await db.fetch_all("SELECT value FROM data") == [("2",)]
                assert await db.query("data", columns=["value"]) == [{"value": "2"}]

                async def peer():
                    with pytest.raises(NanaSQLiteTransactionError):
                        _ = child.sync_db
                    for call in (
                        lambda: db.aget("k"),
                        lambda: db.acontains("k"),
                        lambda: db.abatch_get(["k"]),
                        lambda: db.fetch_all("SELECT * FROM data"),
                        lambda: child.aget("count"),
                        lambda: child.aset("lost", 3),
                        db.commit,
                        db.rollback,
                        db.close,
                    ):
                        with pytest.raises(NanaSQLiteTransactionError):
                            await call()

                await asyncio.wait_for(asyncio.create_task(peer()), timeout=3)
                with pytest.raises(NanaSQLiteTransactionError):
                    await child.commit()
                raise ValueError("abort")

        with pytest.raises(ValueError, match="abort"):
            await abort_transaction()
        assert await db.aget("k") == 1
        assert await child.aget("count") == 1
        await asyncio.create_task(child.aset("after", 4))
        assert await child.abatch_get_snapshot(["after", "lost"]) == {"after": 4}


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["begin_transaction", "write", "commit", "rollback"])
async def test_cancellation_drains_transaction_and_preserves_the_actual_outcome(tmp_path, monkeypatch, phase):
    path = str(tmp_path / "cancel.db")
    entered, release = threading.Event(), threading.Event()

    def pause():
        entered.set()
        if not release.wait(5):
            raise AssertionError("worker did not resume")

    async with AsyncNanaSQLite(path, max_pending_operations=1, admission_timeout=0.03) as db:
        await db.aset("k", 1)
        # Pause after SQLite has taken action but before the worker reports completion.
        method = "_update_cache" if phase == "write" else phase
        original = getattr(db.sync_db, method)

        def delayed(*args, **kwargs):
            result = original(*args, **kwargs)
            pause()
            return result

        async def writer():
            async with db.transaction():
                if phase == "begin_transaction":
                    pytest.fail("cancelled transaction body executed")
                await db.aset("k", 2)
                if phase == "rollback":
                    raise ValueError("abort")

        with monkeypatch.context() as patch:
            patch.setattr(db.sync_db, method, delayed)
            task = asyncio.create_task(writer())
            try:
                reached = await asyncio.to_thread(entered.wait, 3)
                assert reached
                task.cancel()
                await asyncio.sleep(0.06)  # longer than the admission timeout
                task.cancel()
                await asyncio.sleep(0)
                assert not task.done()
            finally:
                release.set()
            with pytest.raises(asyncio.CancelledError):
                await task

        assert not db._admission.active
        assert not await db.in_transaction()
        assert db.sync_db._connection.getautocommit()
        await db.aset("after", 3)
    with NanaSQLite(path) as reopened:
        assert reopened["k"] == (2 if phase == "commit" else 1)
        assert reopened["after"] == 3


@pytest.mark.asyncio
async def test_begin_drains_accepted_work_and_rechecks_an_admission_waiter():
    async with AsyncNanaSQLite(":memory:", max_pending_operations=1) as db:
        entered, release = threading.Event(), threading.Event()

        write = db.sync_db.__setitem__

        def previous_job():
            entered.set()
            if not release.wait(5):
                raise AssertionError("worker did not resume")
            write("before", 1)

        async def owner():
            async with db.transaction():
                await db.aset("inside", 2)
                raise ValueError("abort")

        prior = asyncio.create_task(db._run_in_executor(previous_job))
        try:
            reached = await asyncio.to_thread(entered.wait, 3)
            assert reached
            queued = asyncio.create_task(db.aset("queued", 3))
            await asyncio.sleep(0)
            opening = asyncio.create_task(owner())
            await asyncio.sleep(0)
            assert not opening.done()
        finally:
            release.set()
        await prior
        with pytest.raises(NanaSQLiteTransactionError):
            await queued
        with pytest.raises(ValueError, match="abort"):
            await opening
        assert await db.abatch_get_snapshot(["before", "inside", "queued"]) == {"before": 1}


@pytest.mark.asyncio
async def test_busy_context_commit_rolls_back_before_reuse(tmp_path):
    path = str(tmp_path / "commit.db")
    async with AsyncNanaSQLite(path, optimize=False) as db:
        await db.aset("k", 1)
        with NanaSQLite(path, optimize=False) as reader:
            reader.execute("BEGIN")
            try:
                reader.fetch_all("SELECT * FROM data")
                async def write_while_busy():
                    async with db.transaction():
                        await db.aset("k", 2)

                with pytest.raises(NanaSQLiteDatabaseError, match="commit"):
                    await write_while_busy()
            finally:
                reader.execute("ROLLBACK")
        assert await db.aget("k") == 1
        async with db.transaction():
            await db.aset("k", 3)
        assert await db.get_fresh("k") == 3


def test_busy_sync_context_commit_rolls_back_the_owner(tmp_path):
    path = str(tmp_path / "sync-commit.db")
    with NanaSQLite(path, optimize=False) as db, NanaSQLite(path, optimize=False) as reader:
        child = db.table("child")
        child["k"] = 1
        reader.execute("BEGIN")
        try:
            reader.fetch_all("SELECT * FROM child")
            with pytest.raises(NanaSQLiteDatabaseError, match="commit"), db.transaction():
                child["k"] = 2
        finally:
            reader.execute("ROLLBACK")
        assert not db.in_transaction()
        assert child["k"] == 1
        with db.transaction(), db.table("temporary") as temporary:
            temporary["note"] = "persisted"
        assert db.table("temporary", warn_duplicate_table_instance=False)["note"] == "persisted"


@pytest.mark.asyncio
async def test_abandoned_manual_transaction_permits_rollback_only_on_opening_wrapper():
    async with AsyncNanaSQLite(":memory:") as db:
        child = await db.table("child")

        async def abandoned():
            await child.begin_transaction()
            await db.aset("not_committed", 1)

        await asyncio.create_task(abandoned())
        with pytest.raises(NanaSQLiteTransactionError):
            await child.commit()
        with pytest.raises(NanaSQLiteTransactionError):
            await db.rollback()
        await child.rollback()
        assert await db.aget("not_committed") is None

        async with db.transaction():
            async with await db.table("temporary") as temporary:
                await temporary.aset("k", 1)
        assert await db.fetch_one("SELECT value FROM temporary") == ("1",)


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [False, True])
async def test_interrupted_begin_cannot_cancel_accepted_work_or_leave_an_owner(cancel):
    async with AsyncNanaSQLite(":memory:", max_pending_operations=1, admission_timeout=0.03) as db:
        entered, release = threading.Event(), threading.Event()

        def pause():
            entered.set()
            return release.wait(5)

        prior = asyncio.create_task(db._run_in_executor(pause))
        try:
            reached = await asyncio.to_thread(entered.wait, 3)
            assert reached
            if cancel:
                opening = asyncio.create_task(db.begin_transaction())
                await asyncio.sleep(0)
                opening.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await opening
            else:
                with pytest.raises(asyncio.TimeoutError):
                    await db.begin_transaction()
            assert not prior.done()
        finally:
            release.set()
        completed = await prior
        assert completed
        assert not await db.in_transaction()
        await asyncio.create_task(db.aset("after", 1))
        assert await db.aget("after") == 1


@pytest.mark.asyncio
async def test_transaction_key_iterator_checks_owner_even_with_a_buffered_page(tmp_path):
    async with AsyncNanaSQLite(str(tmp_path / "scan.db")) as db:
        await db.batch_update({"a": 1, "b": 2, "c": 3})
        async with db.transaction():
            keys = db.aiter_keys(batch_size=3)
            first = await keys.__anext__()
            assert first == "a"

            async def peer():
                return await keys.__anext__()

            competing_read = asyncio.create_task(peer())
            with pytest.raises(NanaSQLiteTransactionError):
                await competing_read
            await keys.aclose()
