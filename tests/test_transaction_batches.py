"""Batch operations in a caller-owned V1 transaction share its final outcome."""

import asyncio
import threading

import apsw
import pytest

from nanasqlite import (
    AsyncNanaSQLite,
    NanaSQLite,
    NanaSQLiteTransactionError,
    NanaSQLiteValidationError,
    UniqueHook,
)
from nanasqlite.hooks import BaseHook


@pytest.mark.parametrize("cache", ["unbounded", "lru", "ttl"])
def test_batches_share_commit_and_stay_invisible_until_then(tmp_path, cache):
    path = str(tmp_path / "orders.db")
    options = {"cache_strategy": cache}
    if cache == "lru":
        options["cache_size"] = 8
    if cache == "ttl":
        options["cache_ttl"] = 300
    with NanaSQLite(path, **options) as root, root.table("orders") as child:
        root["old"] = 11
        with NanaSQLite(path) as other, other.table("orders", warn_duplicate_table_instance=False) as outside:
            with child.transaction():
                root.batch_update({"p": 1, "q": 2})
                rejected = child.batch_update_partial({"bad": object(), "first": 3})
                root.batch_delete(["old", "q", "missing"])
                assert list(rejected) == ["bad"]
                assert child["first"] == 3
                assert root["p"] == 1
                assert "q" not in root
                assert "old" not in root
                assert outside.get_fresh("first") is None
                assert other.get_fresh("old") == 11
                assert other.get_fresh("p") is None
                with pytest.raises(NanaSQLiteTransactionError):
                    root.commit()
                with pytest.raises(NanaSQLiteTransactionError):
                    child.begin_transaction()
            assert other.get_fresh("p") == 1
            assert other.get_fresh("old") is None
            assert outside.get_fresh("first") == 3
    with NanaSQLite(path) as root, root.table("orders") as orders:
        assert root.to_dict() == {"p": 1}
        assert orders.to_dict() == {"first": 3}


def test_rollback_discards_cache_absences_and_partial_unique_index_changes():
    with NanaSQLite(":memory:") as root, root.table("users", hooks=[UniqueHook("email", use_index=True)]) as child:
        child["a"] = {"email": "old"}
        root["existing"] = 1
        root.begin_transaction()
        child.batch_delete(["a"])
        root.batch_delete(["existing"])
        child.batch_update({"b": {"email": "old"}})
        errors = child.batch_update_partial({"c": {"email": "new"}, "d": {"email": "new"}})
        assert list(errors) == ["d"]
        assert child["c"] == {"email": "new"}
        assert "existing" not in root
        root.rollback()
        assert child.to_dict() == {"a": {"email": "old"}}
        assert root["existing"] == 1
        assert "c" not in child
        child["after"] = {"email": "new"}
        with pytest.raises(NanaSQLiteValidationError):
            child["dupe"] = {"email": "old"}


OPERATIONS = ["batch_update", "batch_update_partial", "batch_delete"]


def batch(db, operation):
    data = {"first": 100, "stop": 200, "last": 300}
    return getattr(db, operation)(list(data) if operation == "batch_delete" else data)


@pytest.mark.parametrize("operation", OPERATIONS)
def test_trigger_failure_unwinds_just_the_batch_and_keeps_earlier_work(operation):
    with NanaSQLite(":memory:") as db, db.table("items") as child:
        child.batch_update({"stop": 2, "first": 1})
        child.execute(
            "CREATE TRIGGER stop_delete BEFORE DELETE ON items WHEN OLD.key='stop' "
            "BEGIN SELECT RAISE(FAIL, 'blocked'); END"
        )
        child.execute(
            "CREATE TRIGGER stop_insert BEFORE INSERT ON items WHEN NEW.key='stop' "
            "BEGIN SELECT RAISE(ABORT, 'blocked'); END"
        )
        with db.transaction():
            db.batch_update({"earlier": 1})
            child.batch_update({"accepted": 4})
            with pytest.raises(apsw.ConstraintError, match="blocked"):
                batch(child, operation)
            assert db.in_transaction()
            assert child.in_transaction()
            assert not db.is_cached("earlier")
            assert not child.is_cached("accepted")
            assert db.get_fresh("earlier") == 1
            assert child.to_dict() == {"accepted": 4, "first": 1, "stop": 2}
            child.batch_update({"after": 5})
        assert child.to_dict() == {"accepted": 4, "first": 1, "stop": 2, "after": 5}
        assert db["earlier"] == 1


@pytest.mark.parametrize("operation", OPERATIONS)
def test_raw_transaction_rejected_before_hooks_and_left_intact(operation):
    calls = []

    class Observer(BaseHook):
        def before_write(self, db, key, value):
            calls.append(key)
            return value

        def before_delete(self, db, key):
            calls.append(key)

    with NanaSQLite(":memory:") as db, db.table("items") as child:
        child["first"] = 1
        child.add_hook(Observer())
        db.execute("BEGIN")
        db.execute("INSERT INTO data VALUES ('earlier', '42')")
        try:
            with pytest.raises(NanaSQLiteTransactionError, match="unmanaged"):
                batch(child, operation)
            assert not calls
            assert not db._connection.getautocommit()
            assert db.get_fresh("earlier") == 42
        finally:
            db.execute("ROLLBACK")
        assert db.get_fresh("earlier") is None
        assert child.get_fresh("first") == 1


@pytest.mark.parametrize("operation", OPERATIONS)
def test_failed_callback_reverts_nested_child_effects(operation):
    with NanaSQLite(":memory:") as db, db.table("items") as child:
        child["first"] = 1

        class FailingHook(BaseHook):
            def on_write_success(self, table, key, value, old_value):
                db.batch_update({"nested": 1})
                raise RuntimeError("hook failed")

            def on_delete_success(self, table, key, old_value):
                db.batch_update({"nested": 1})
                raise RuntimeError("hook failed")

        child.add_hook(FailingHook())
        with db.transaction():
            db.batch_update({"before": 7})
            with pytest.raises(RuntimeError, match="hook failed"):
                batch(child, operation)
            assert "nested" not in db
            assert child["first"] == 1
        assert db.to_dict() == {"before": 7}
        assert child.to_dict() == {"first": 1}


def test_hook_cannot_commit_caller_transaction():
    class CommitHook(BaseHook):
        def before_write(self, db, key, value):
            db.commit()

    with NanaSQLite(":memory:") as db:
        db.add_hook(CommitHook())
        with db.transaction():
            with pytest.raises(NanaSQLiteTransactionError, match="hook"):
                db.batch_update({"attempt": 1})
            assert db.in_transaction()
        assert "attempt" not in db


ROLLBACK_TRIGGER = (
    "CREATE TRIGGER hard_abort BEFORE INSERT ON data WHEN NEW.key='stop' "
    "BEGIN SELECT RAISE(ROLLBACK, 'whole transaction'); END"
)


@pytest.mark.parametrize("options", [{}, {"cache_strategy": "ttl", "cache_ttl": 300, "ttl_scope": "database"}])
def test_database_rollback_requires_cleanup_before_next_write(options):
    with NanaSQLite(":memory:", **options) as db, db.table("child") as child:
        db.execute(ROLLBACK_TRIGGER)
        with pytest.raises(apsw.ConstraintError, match="whole transaction"), db.transaction():
            child["earlier"] = 1
            db.batch_update({"first": 1, "stop": 2})
        assert "earlier" not in child
        assert not db.in_transaction()

        child.begin_transaction()
        child["pending"] = 1
        with pytest.raises(apsw.ConstraintError, match="whole transaction"):
            db.batch_update_partial({"stop": 2})
        assert db._connection.getautocommit()
        for op in (lambda: db.batch_update({"leak": 1}), lambda: child.update({"leak": 2}), child.commit, db.rollback):
            with pytest.raises(NanaSQLiteTransactionError):
                op()
        child.rollback()
        assert not db.in_transaction()
        assert not child.to_dict()
        assert not db.to_dict()
        db.batch_update({"new": 3})
        assert db["new"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("options", [{}, {"cache_strategy": "ttl", "cache_ttl": 300, "ttl_scope": "database"}])
async def test_async_batch_ownership_and_rollback(tmp_path, options):
    path = str(tmp_path / "txn.db")
    async with AsyncNanaSQLite(path, read_pool_size=1, **options) as db:
        child = await db.table("child")
        await child.aset("old", 100)
        async with db.transaction():
            await db.abatch_update({"a": 1})
            errors = await child.abatch_update_partial({"b": 2, "bad": object()})
            assert list(errors) == ["bad"]
            await child.abatch_delete(["old"])
            peer = asyncio.create_task(child.abatch_update({"peer": 3}))
            with pytest.raises(NanaSQLiteTransactionError):
                await peer
            assert await db.fetch_one("SELECT value FROM child") == ("2",)
        await db.execute(ROLLBACK_TRIGGER)

        async def abort_batch():
            async with child.transaction():
                await child.abatch_delete(["b"])
                await db.abatch_update({"stop": 4})

        with pytest.raises(apsw.ConstraintError, match="whole transaction"):
            await abort_batch()
        await asyncio.create_task(child.abatch_update({"after": 5}))
        assert not await child.in_transaction()
    with NanaSQLite(path) as db, db.table("child") as child:
        assert db.to_dict() == {"a": 1}
        assert child.to_dict() == {"b": 2, "after": 5}


def test_interrupted_savepoint_cleanup_requires_whole_transaction_rollback():
    with NanaSQLite(":memory:") as db:
        db.execute(
            "CREATE TRIGGER deny BEFORE INSERT ON data WHEN NEW.key='stop' "
            "BEGIN SELECT RAISE(ABORT, 'blocked'); END"
        )
        db.begin_transaction()
        db.batch_update({"before": 1})

        def interrupt(cursor, statement, bindings):
            if statement.startswith("ROLLBACK TO "):
                raise RuntimeError("failed cleanup")
            return True

        db._connection.setexectrace(interrupt)
        try:
            with pytest.raises(RuntimeError, match="failed cleanup"):
                db.batch_update({"prefix": 3, "stop": 4})
        finally:
            db._connection.setexectrace(None)
        with pytest.raises(NanaSQLiteTransactionError, match="Roll back"):
            db.commit()
        with pytest.raises(NanaSQLiteTransactionError, match="Roll back"):
            _ = db["prefix"]
        with pytest.raises(NanaSQLiteTransactionError, match="Roll back"):
            db.get("prefix")
        with pytest.raises(NanaSQLiteTransactionError, match="Roll back"):
            _ = "prefix" in db
        db.rollback()
        assert db.to_dict() == {}


@pytest.mark.asyncio
async def test_cancelled_batch_drains_before_rollback(monkeypatch):
    entered, resume = threading.Event(), threading.Event()
    async with AsyncNanaSQLite(":memory:", max_pending_operations=1) as db:
        child = await db.table("items")
        update = child.sync_db._update_cache_batch

        def paused(values):
            update(values)
            entered.set()
            if not resume.wait(timeout=5):
                raise AssertionError("worker did not resume")

        async def write():
            async with db.transaction():
                await db.abatch_update({"parent": 1})
                await child.abatch_update({"child": 2})

        with monkeypatch.context() as context:
            context.setattr(child.sync_db, "_update_cache_batch", paused)
            task = asyncio.create_task(write())
            try:
                reached = await asyncio.to_thread(entered.wait, 3)
                assert reached
                task.cancel()
                await asyncio.sleep(0)
                assert not task.done()
            finally:
                resume.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert not await db.in_transaction()
        assert await db.aget("parent") is None
        assert await child.aget("child") is None
        await child.abatch_update({"next": 3})
        assert await child.aget("next") == 3
