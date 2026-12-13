"""Regression tests for one committed view across all batch read chunks."""

import asyncio
import threading
from contextlib import contextmanager

import apsw
import pytest

from nanasqlite import (
    AsyncNanaSQLite,
    NanaSQLite,
    NanaSQLiteClosedError,
    NanaSQLiteTransactionError,
    NanaSQLiteValidationError,
)
from nanasqlite.hooks import BaseHook


def snapshot_methods(db):
    return db.batch_get_snapshot, db.batch_contains_snapshot


@contextmanager
def before_select(db, number, callback):
    """Interleave work just before SQLite steps a read, without timing sleeps."""
    connection = db._connection
    previous = connection.getexectrace()
    sizes = []

    def trace(cursor, sql, bindings):
        if sql.lstrip().upper().startswith("SELECT") and bindings:
            sizes.append(len(bindings))
            if len(sizes) == number:
                callback()
        return True

    connection.setexectrace(trace)
    try:
        yield sizes
    finally:
        connection.setexectrace(previous)


@pytest.mark.parametrize("consistency", ["manual", "auto"])
def test_snapshot_bypasses_positive_and_negative_caches(tmp_path, consistency):
    path = str(tmp_path / "cache.db")
    with NanaSQLite(path) as writer, NanaSQLite(path, cache_consistency=consistency) as reader:
        original = {"changed": 1, "removed": 2}
        writer.batch_update(original)
        warm = ["changed", "removed", "inserted"]
        assert reader.batch_get(warm) == original
        writer.batch_update({"changed": 3, "inserted": None, "cold '?": 4})
        del writer["removed"]

        keys = ["inserted", "cold '?", "missing", *warm, "missing"]
        assert reader.batch_get_snapshot([]) == {}
        assert reader.batch_contains_snapshot([]) == {}
        assert reader.batch_contains_snapshot(keys) == {
            "inserted": True,
            "cold '?": True,
            "missing": False,
            "changed": True,
            "removed": False,
        }
        assert reader.batch_get_snapshot(keys) == {"changed": 3, "inserted": None, "cold '?": 4}

        # A regular read must still follow its own cache policy. Neither a cold
        # hit nor a cold miss from the snapshot should have been cached.
        expected = original if consistency == "manual" else {"changed": 3, "inserted": None}
        assert reader.batch_get(warm) == expected
        writer.batch_update({"cold '?": 5, "missing": 6})
        assert reader.batch_get(["cold '?", "missing"]) == {"cold '?": 5, "missing": 6}


def test_snapshot_does_not_change_lru_eviction_order(tmp_path):
    path = str(tmp_path / "lru.db")
    with NanaSQLite(path) as writer, NanaSQLite(path, cache_strategy="lru", cache_size=2) as reader:
        writer.batch_update({"a": 1, "b": 2, "c": 3})
        assert reader["a"] == 1
        assert reader["b"] == 2
        assert reader.batch_get_snapshot(["a"]) == {"a": 1}
        assert reader.batch_contains_snapshot(["a", "missing"]) == {"a": True, "missing": False}
        assert reader["c"] == 3
        assert reader.is_cached("b")
        assert not reader.is_cached("a")


@pytest.mark.parametrize("consistency", ["manual", "auto"])
@pytest.mark.parametrize("contains", [False, True], ids=["get", "contains"])
def test_snapshot_keeps_one_wal_view_across_chunks(tmp_path, consistency, contains):
    path = str(tmp_path / "chunks.db")
    keys = [f"k{i}" for i in range(901)]
    before = dict.fromkeys(keys, 0)
    after = dict.fromkeys(keys, 1)
    with NanaSQLite(path) as writer, NanaSQLite(path, cache_consistency=consistency) as reader:
        writer.pragma("busy_timeout", 0)
        writer.batch_update(before)
        assert reader[keys[0]] == 0
        snapshot = reader.batch_contains_snapshot if contains else reader.batch_get_snapshot

        def commit_between_chunks():
            if contains:
                writer.batch_delete(keys)
            else:
                writer.batch_update(after)

        with before_select(reader, 2, commit_between_chunks) as chunks:
            assert snapshot(keys) == (dict.fromkeys(keys, True) if contains else before)
        assert chunks == [900, 1]
        assert reader._connection.getautocommit()
        assert snapshot(keys) == (dict.fromkeys(keys, False) if contains else after)
        if consistency == "auto":
            assert reader.batch_get(keys) == ({} if contains else after)


@pytest.mark.parametrize("method", ["batch_get_snapshot", "batch_contains_snapshot"])
def test_snapshot_error_releases_transaction_without_publishing_partial_results(tmp_path, method):
    path = str(tmp_path / "error.db")
    keys = ["a", "b", "c"]
    with NanaSQLite(path) as writer, NanaSQLite(path) as reader:
        writer.batch_update(dict.fromkeys(keys, 0))
        limit = reader._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, 2)

        def interrupt_second_chunk():
            # Interrupt sqlite3_step once. Let SQLite execute the cleanup SQL.
            interrupts = iter([True])
            reader._connection.setprogresshandler(lambda: next(interrupts, False), 1)

        try:
            with before_select(reader, 2, interrupt_second_chunk), pytest.raises(apsw.InterruptError):
                getattr(reader, method)(keys)
        finally:
            reader._connection.setprogresshandler(None)
        assert reader._connection.getautocommit()
        assert reader._connection.txn_state() == apsw.SQLITE_TXN_NONE
        assert not reader.in_transaction()
        reader._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, limit)
        updated = dict.fromkeys(keys, 1)
        writer.batch_update(updated)
        assert reader.batch_get(keys) == updated
        assert reader.batch_get_snapshot(keys) == updated


@pytest.mark.parametrize("method", ["batch_get_snapshot", "batch_contains_snapshot"])
@pytest.mark.parametrize("phase", ["after_begin", "before_rollback"])
def test_snapshot_interrupted_at_transaction_boundary_restores_autocommit(tmp_path, method, phase):
    path = str(tmp_path / "boundary.db")
    with NanaSQLite(path) as reader, NanaSQLite(path) as observer:
        conn = reader._connection
        # Place a single interruption at a precise boundary without relying on
        # the number of VM instructions used by a particular SQLite version.
        def after_statement(sql, elapsed):
            if phase == "after_begin" and sql.startswith("BEGIN"):
                raise apsw.InterruptError("after BEGIN")

        def before_statement(cursor, sql, bindings):
            if phase == "before_rollback" and sql == "ROLLBACK":
                conn.setexectrace(None)
                raise apsw.InterruptError("before ROLLBACK")
            return True

        conn.setprofile(after_statement)
        conn.setexectrace(before_statement)
        try:
            with pytest.raises(apsw.InterruptError):
                getattr(reader, method)(["k"])
        finally:
            conn.setprofile(None)
            conn.setexectrace(None)
        assert conn.getautocommit()
        assert conn.txn_state() == apsw.SQLITE_TXN_NONE
        reader["k"] = 1
        assert observer["k"] == 1


def test_snapshot_require_all_uses_first_missing_key_in_request_order():
    with NanaSQLite(":memory:") as db:
        db["present"] = None
        assert db.batch_get_snapshot(["present", "present"], require_all=True) == {"present": None}
        with pytest.raises(KeyError) as exc:
            db.batch_get_snapshot(["present", "z", "a", "z"], require_all=True, chunk_size=1)
        assert exc.value.args == ("z",)
        assert db._connection.getautocommit()
        db["z"] = 1
        assert db.batch_get_snapshot(["z"], require_all=True) == {"z": 1}


def test_contains_snapshot_freezes_input_and_skips_decoding():
    with NanaSQLite(":memory:") as db:
        db._connection.execute("INSERT INTO data(key, value) VALUES(?, ?)", ("bad", "invalid JSON"))
        keys = ["bad", "missing", "bad"]
        with before_select(db, 1, keys.clear) as sizes:
            result = db.batch_contains_snapshot(keys, chunk_size=1)
        assert sizes == [1, 1, 1]
        assert len(result) == 2
        assert result["bad"] is True
        assert result["missing"] is False


@pytest.mark.parametrize("contains", [False, True], ids=["get", "contains"])
def test_snapshot_skips_repeated_bindings_but_keeps_one_view_and_requested_spellings(tmp_path, contains):
    path = str(tmp_path / "duplicates.db")
    conn = apsw.Connection(path)
    conn.execute("CREATE TABLE data(key TEXT COLLATE NOCASE PRIMARY KEY, value TEXT NOT NULL)")
    conn.close()
    with NanaSQLite(path) as writer, NanaSQLite(path) as reader:
        writer.batch_update({"Alice": None, "next": 42})
        reader._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, 2)
        keys = ["alice", "z"] * 32 + ["ALICE", "z", "a", "next"] * 16

        def change_after_first_chunk():
            keys.clear()
            writer.clear()

        snapshot = reader.batch_contains_snapshot if contains else reader.batch_get_snapshot
        with before_select(reader, 2, change_after_first_chunk) as sizes:
            result = snapshot(keys)
        assert sizes == [2, 1, 2]
        if contains:
            assert result == {"alice": True, "ALICE": True, "next": True, "z": False, "a": False}
        else:
            assert result == {"alice": None, "ALICE": None, "next": 42}
        assert reader._connection.getautocommit()
        assert reader._cache.size == 0
        assert reader.batch_get_snapshot(["alice", "next"]) == {}


def test_repeated_snapshot_keys_preserve_first_missing_and_fallback_after_many_distinct_keys():
    with NanaSQLite(":memory:") as db:
        keys = ["present"] * 64 + [f"k{i}" for i in range(1024)] + ["late", "present"]
        values = dict.fromkeys(keys)
        db.batch_update(values)
        assert db.batch_get_snapshot(keys, require_all=True, chunk_size=128) == values
        assert db.batch_contains_snapshot(keys, chunk_size=128) == dict.fromkeys(keys, True)
        for requested in (keys[:64], keys):
            with pytest.raises(KeyError) as exc:
                db.batch_get_snapshot([*requested, "z", "a", "z"], require_all=True, chunk_size=2)
            assert exc.value.args == ("z",)
            assert db._connection.getautocommit()


def test_snapshot_does_not_hash_string_subclasses_to_filter_bindings():
    hashes = []

    class TrackedKey(str):
        # Preserve the str equality/hash contract while recording hash calls.
        def __eq__(self, other):
            return super().__eq__(other)

        def __hash__(self):
            hashes.append(str(self))
            return super().__hash__()

    with NanaSQLite(":memory:") as db:
        db.batch_update({"a": 1, "b": 2})
        key = TrackedKey("b")
        assert key == "b"
        assert hash(key) == hash("b")
        hashes.clear()
        keys = ["a"] * 64 + [key]
        # One binding per query never needed hashing for the value lookup.
        assert db.batch_get_snapshot(keys, chunk_size=1) == {"a": 1, "b": 2}
        assert hashes == []
        assert db.batch_contains_snapshot(keys, chunk_size=1) == {"a": True, "b": True}
        assert hashes == ["b"]  # setdefault after the transaction


@pytest.mark.parametrize("contains", [False, True], ids=["get", "contains"])
def test_duplicate_filter_does_not_mask_sql_length_error(contains):
    with NanaSQLite(":memory:") as db:
        db._connection.limit(apsw.SQLITE_LIMIT_SQL_LENGTH, 150)
        snapshot = db.batch_contains_snapshot if contains else db.batch_get_snapshot
        # Sixteen bindings exceed the limit. Filtering repeats would leave
        # at most eight per query and inadvertently hide the error.
        keys = list("abcdefgh") * 9 + list("ijklmnop")
        with pytest.raises(apsw.TooBigError):
            snapshot(keys, chunk_size=16)
        assert db._connection.getautocommit()


def test_snapshot_releases_reader_before_custom_decode():
    class FailingDecoder(NanaSQLite):
        def _deserialize(self, value):
            assert self._connection.getautocommit()
            assert self._connection.txn_state() == apsw.SQLITE_TXN_NONE
            raise ValueError("decoder failed")

    with FailingDecoder(":memory:") as db:
        db["key"] = 1
        with pytest.raises(ValueError, match="decoder failed"):
            db.batch_get_snapshot(["key"])
        assert db.batch_contains_snapshot(["key"]) == {"key": True}


def test_snapshot_decrypts_with_reduced_variable_limit(tmp_path):
    aes = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead").AESGCM
    with NanaSQLite(str(tmp_path / "encrypted.db"), encryption_key=aes.generate_key(128)) as db:
        values = {"a": {"k": "日本語"}, "b": None, "c": [1, 2]}
        db.batch_update(values)
        db.clear_cache()
        db._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, 2)
        assert db.batch_get_snapshot(["missing", *values, "a"]) == values
        assert db.batch_contains_snapshot(list(values)) == dict.fromkeys(values, True)
        assert db._cache.size == 0


def test_snapshot_rejects_zero_variable_limit():
    with NanaSQLite(":memory:") as db:
        db._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, 0)
        for keys in ([], ["a"]):
            for snapshot in snapshot_methods(db):
                with pytest.raises(NanaSQLiteValidationError):
                    snapshot(keys)


@pytest.mark.parametrize("size", [True, 0, -1, 901, 1.5, "1"])
def test_snapshot_rejects_invalid_chunk_size(size):
    with NanaSQLite(":memory:") as db:
        for snapshot in snapshot_methods(db):
            with pytest.raises(NanaSQLiteValidationError):
                snapshot([], chunk_size=size)


@pytest.mark.parametrize("require_all", [0, 1, None, "false"])
def test_snapshot_requires_boolean_flag(require_all):
    with NanaSQLite(":memory:") as db, pytest.raises(NanaSQLiteValidationError):
        db.batch_get_snapshot([], require_all=require_all)


@pytest.mark.parametrize("keys", [None, "key", ("key",), ["valid", 1], [["nested"]]])
def test_snapshot_requires_list_of_strings(keys):
    with NanaSQLite(":memory:") as db:
        for snapshot in snapshot_methods(db):
            with pytest.raises(NanaSQLiteValidationError):
                snapshot(keys)


def test_snapshot_checks_closed_connection_even_for_empty_request():
    db = NanaSQLite(":memory:")
    db.close()
    for snapshot in snapshot_methods(db):
        with pytest.raises(NanaSQLiteClosedError):
            snapshot([])


def test_snapshot_does_not_end_caller_or_shared_transaction(tmp_path):
    with NanaSQLite(str(tmp_path / "transactions.db")) as db, db.table("child") as child:
        db["key"] = "original"
        with db.transaction():
            db["key"] = "committed"
            for target, keys in ((db, []), (db, ["key"]), (child, ["key"])):
                for snapshot in snapshot_methods(target):
                    with pytest.raises(NanaSQLiteTransactionError):
                        snapshot(keys)
                assert db.in_transaction()
                assert not db._connection.getautocommit()

        db._connection.execute("BEGIN")
        db._connection.execute("DELETE FROM data")
        for snapshot in snapshot_methods(db):
            with pytest.raises(NanaSQLiteTransactionError):
                snapshot(["key"])
        assert not db._connection.getautocommit()
        db._connection.execute("ROLLBACK")
        assert db.batch_get_snapshot(["key"]) == {"key": "committed"}


def test_snapshot_rejects_unfinished_cursor_even_in_autocommit(tmp_path):
    path = str(tmp_path / "cursor.db")
    with NanaSQLite(path) as writer, NanaSQLite(path) as reader:
        writer.batch_update({"a": 1, "b": 2})
        cursor = reader._connection.execute("SELECT key FROM data ORDER BY key")
        assert cursor.fetchone() == ("a",)
        assert reader._connection.getautocommit()
        writer["a"] = 3
        for snapshot in snapshot_methods(reader):
            with pytest.raises(NanaSQLiteTransactionError):
                snapshot(["a"])
        assert cursor.fetchall() == [("b",)]
        assert reader.batch_get_snapshot(["a"]) == {"a": 3}


@pytest.mark.parametrize(
    "options",
    [
        {"v2_mode": True, "flush_mode": "manual"},
        {"memory_first": True},
        {"cache_strategy": "ttl", "cache_ttl": 60},
        {"cache_strategy": "ttl", "cache_ttl": 60, "cache_persistence_ttl": True},
        {"hooks": [BaseHook()]},
    ],
)
def test_snapshot_rejects_incompatible_modes(tmp_path, options):
    with NanaSQLite(str(tmp_path / "incompatible.db"), **options) as db:
        db["key"] = 1
        for keys in ([], ["key"], ["key"] * 128):
            for snapshot in snapshot_methods(db):
                with pytest.raises(NanaSQLiteValidationError):
                    snapshot(keys)
        assert db["key"] == 1


def test_snapshot_rejects_validator_hook():
    schema = {"name": pytest.importorskip("validkit").v.str()}
    with NanaSQLite(":memory:", validator=schema) as db:
        for snapshot in snapshot_methods(db):
            with pytest.raises(NanaSQLiteValidationError):
                snapshot(["key"])


@pytest.mark.asyncio
async def test_async_snapshot_skips_repeated_keys_across_chunks():
    async with AsyncNanaSQLite(":memory:") as db:
        await db.aset("present", None)
        keys = ["present", "z", "a", "present"] * 32
        with before_select(db._db, 1, lambda: None) as sizes:
            assert await db.abatch_get_snapshot(keys, chunk_size=1) == {"present": None}
            assert sizes == [1, 1, 1]
            sizes.clear()
            flags = await db.abatch_contains_snapshot(keys, chunk_size=1)
            assert sizes == [1, 1, 1]
        assert flags == {"present": True, "z": False, "a": False}
        with pytest.raises(KeyError) as exc:
            await db.abatch_get_snapshot(keys, chunk_size=1, require_all=True)
        assert exc.value.args == ("z",)


@pytest.mark.asyncio
async def test_async_snapshot_bypasses_full_cache_hit(tmp_path):
    path = str(tmp_path / "async.db")
    async with AsyncNanaSQLite(path) as db:
        with NanaSQLite(path) as writer:
            writer["k"] = 1
            keys = ["k", "missing", "k"]
            assert await db.abatch_get(keys) == {"k": 1}
            writer.batch_update({"k": 2, "missing": None})
            assert await db.abatch_get_snapshot(keys, require_all=True, chunk_size=1) == {"k": 2, "missing": None}
            assert await db.abatch_contains_snapshot(keys, chunk_size=1) == {"k": True, "missing": True}
            with pytest.raises(KeyError):
                await db.abatch_get_snapshot(["absent"], require_all=True)
            assert await db.abatch_get(keys) == {"k": 1}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,expected",
    [("abatch_get_snapshot", {"original": 42}), ("abatch_contains_snapshot", {"original": True}), ("acount_present", 1)],
)
async def test_async_snapshot_freezes_keys_before_queueing_on_shared_executor(method, expected):
    async with AsyncNanaSQLite(":memory:", max_workers=1) as db:
        child = await db.table("child")
        await child.aset("original", 42)
        release = threading.Event()
        blocker = asyncio.create_task(db._run_in_executor(release.wait, 5))
        keys = ["original"]
        pending = asyncio.create_task(getattr(child, method)(keys))
        try:
            # Let both tasks submit. Only the blocker can run on this executor.
            await asyncio.sleep(0)
            assert len(db._admission.active) == 2
            closing = asyncio.create_task(db.close())
            await asyncio.sleep(0)
            keys[:] = ["reused"]
        finally:
            release.set()
        assert await blocker
        await closing
        assert await pending == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["abatch_get_snapshot", "abatch_contains_snapshot", "acount_present"])
async def test_cancelled_snapshot_retains_admission_until_worker_finishes(tmp_path, method):
    path = str(tmp_path / "cancel.db")
    async with AsyncNanaSQLite(path, max_pending_operations=1, admission_timeout=0.05) as db:
        await db.aset("k", 1)
        entered, release = threading.Event(), threading.Event()

        def pause_select():
            entered.set()
            assert release.wait(5)

        with before_select(db._db, 1, pause_select):
            task = asyncio.create_task(getattr(db, method)(["k"]))
            try:
                assert await asyncio.to_thread(entered.wait, 5)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                with pytest.raises(asyncio.TimeoutError):
                    await db.aset("rejected", True)
            finally:
                release.set()
                await asyncio.gather(*tuple(db._admission.active))
        assert db._db._connection.getautocommit()
        assert await db.abatch_get_snapshot(["k", "rejected"]) == {"k": 1}
