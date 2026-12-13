"""Atomic insert, one-view reads and resumable keyset access."""

import threading
from concurrent.futures import ThreadPoolExecutor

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


@pytest.mark.parametrize("options", [{}, {"cache_consistency": "auto"}, {"cache_strategy": "lru", "cache_size": 2}])
def test_put_if_absent_race_and_cache(tmp_path, options):
    path = str(tmp_path / "claim.db")
    with NanaSQLite(path, **options) as first, NanaSQLite(path, **options) as second:
        handles = (first, second)
        ready = threading.Barrier(2, timeout=5)

        def claim(index):
            db = handles[index]
            assert db.get("task") is None
            ready.wait()
            return db.put_if_absent("task", index)

        with ThreadPoolExecutor(2) as workers:
            outcomes = list(workers.map(claim, [0, 1]))
        assert sorted(outcomes) == [False, True]
        winner = outcomes.index(True)
        assert first["task"] == second["task"] == winner
        second["task"] = None
        inserted = first.put_if_absent("task", "replacement")
        assert inserted is False
        assert first["task"] is None
        first._connection.execute("CREATE UNIQUE INDEX unique_value ON data(value)")
        with pytest.raises(apsw.ConstraintError):
            first.put_if_absent("new", None)
        assert first.count_present(["task", "new"]) == 1
    with NanaSQLite(path) as reader:
        assert reader["task"] is None


def test_put_if_absent_preflights_serialization_and_preserves_timeout():
    with NanaSQLite(":memory:", json_backend="json") as db:
        db.pragma("busy_timeout", 17)
        inserted = db.put_if_absent("task", None)
        assert inserted
        assert db._connection.execute("PRAGMA busy_timeout").fetchone() == (17,)
        with pytest.raises(TypeError):
            db.put_if_absent("task", object())
        assert db.batch_get_snapshot(["task"]) == {"task": None}


def test_nocase_preserves_requested_spellings(tmp_path):
    path = str(tmp_path / "collation.db")
    conn = apsw.Connection(path)
    conn.execute("CREATE TABLE data(key TEXT COLLATE NOCASE PRIMARY KEY, value TEXT NOT NULL)")
    conn.close()
    with NanaSQLite(path) as db:
        inserted = db.put_if_absent("Alice", None)
        assert inserted
        inserted = db.put_if_absent("ALICE", 2)
        assert not inserted
        keys = ["alice", "MISSING", "ALICE", "alice"]
        for chunk_size in [1, 900]:
            assert db.batch_get_snapshot(keys, chunk_size=chunk_size) == {"alice": None, "ALICE": None}
            assert db.batch_get_snapshot(["alice"], require_all=True) == {"alice": None}
            assert db.batch_contains_snapshot(keys, chunk_size=chunk_size) == {
                "alice": True,
                "MISSING": False,
                "ALICE": True,
            }
            assert db.count_present(keys, chunk_size=chunk_size) == 2
        assert list(db.iter_keys(after_key="ALICE")) == []


def test_count_present_one_view_and_connection_limit(tmp_path):
    path = str(tmp_path / "presence.db")
    with NanaSQLite(path) as reader, NanaSQLite(path) as writer:
        assert reader.count_present([]) == 0
        writer.batch_update({"a": 1, "b": None})
        binding_sizes = []

        def on_execute(cursor, sql, bindings):
            if sql.upper().startswith("SELECT") and bindings:
                binding_sizes.append(len(bindings))
                if len(binding_sizes) == 2:
                    writer.clear()
            return True

        reader._connection.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER, 1)
        reader._connection.setexectrace(on_execute)
        assert reader.count_present(["a", "b", "a", "missing"]) == 2
        assert binding_sizes == [1, 1, 1]
        assert reader.count_present(["a", "b"]) == 0
        assert not reader.is_cached("a")


def test_find_items_by_in_one_statement(tmp_path):
    path = str(tmp_path / "fields.db")
    with NanaSQLite(path) as db, NanaSQLite(path) as writer:
        db.batch_update({"a": {"n": 1}, "b": {"n": True}, "c": {"n": 1.0}, "d": {}, "e": {"n": None}})
        db.create_json_index("$.n")
        writer["a"] = {"n": 1, "v": "current"}
        statements = []

        def trace(cursor, sql, bindings):
            if sql.upper().startswith("SELECT"):
                statements.append(sql)
            return True

        db._connection.setexectrace(trace)
        assert db.find_items_by("$.n", 1, limit=1) == [("a", {"n": 1, "v": "current"})]
        assert len(statements) == 1
        assert db["a"] == {"n": 1}  # the manual cache still contains the old value
        assert db.find_items_by("$.n", 1, after_key="a") == [("c", {"n": 1.0})]
        assert db.find_by("$.n", 1, after_key="a") == ["c"]
        assert db.find_items_by("$.n", True) == [("b", {"n": True})]
        assert db.find_items_by("$.n", None) == [("d", {}), ("e", {"n": None})]
        assert db.find_items_by("$.n", None, limit=0) == []


def test_iter_keys_live_pages_do_not_read_values(tmp_path):
    path = str(tmp_path / "keys.db")
    with NanaSQLite(path) as db, NanaSQLite(path) as writer:
        writer._connection.executemany(
            "INSERT INTO data VALUES (?,?)", [(key, "invalid-json") for key in ("", "b", "日")]
        )
        keys = db.iter_keys(1)
        assert next(keys) == ""
        assert db._connection.txn_state() == apsw.SQLITE_TXN_NONE
        writer["a"] = 0
        assert list(keys) == ["a", "b", "日"]
        assert list(db.iter_keys(2, after_key="")) == ["a", "b", "日"]
        assert list(db.iter_keys(1, after_key="b")) == ["日"]
        assert db.count_present(["b", "日"]) == 2
        assert not db.is_cached("b")


def test_iter_keys_flushes_v2_and_refuses_failed_writes(tmp_path):
    with NanaSQLite(str(tmp_path / "v2.db"), v2_mode=True, flush_mode="manual") as db:
        db["a"] = 1
        assert list(db.iter_keys()) == ["a"]
        db._connection.execute("CREATE TRIGGER fail BEFORE INSERT ON data BEGIN SELECT RAISE(ABORT,'fail'); END")
        db["b"] = 2
        with pytest.raises(NanaSQLiteDatabaseError, match="failed writes"):
            list(db.iter_keys())


def _idle_only(db):
    return [lambda: db.put_if_absent("a", 1), lambda: db.count_present([]), lambda: db.find_items_by("$", 1)]


@pytest.mark.parametrize(
    "options",
    [
        {"hooks": [BaseHook()]},
        {"cache_strategy": "ttl", "cache_ttl": 60},
        {"memory_first": True},
        {"v2_mode": True, "flush_mode": "manual"},
    ],
)
def test_unsupported_modes(tmp_path, options):
    with NanaSQLite(str(tmp_path / "limits.db"), **options) as db:
        for operation in _idle_only(db):
            with pytest.raises(NanaSQLiteValidationError):
                operation()
        assert list(db.iter_keys()) == []


def test_busy_connection_and_invalid_inputs():
    with NanaSQLite(":memory:") as db:
        with db.transaction():
            for operation in _idle_only(db):
                with pytest.raises(NanaSQLiteTransactionError):
                    operation()
        db["x"] = 1
        cursor = db._connection.execute("SELECT * FROM data")
        try:
            for operation in _idle_only(db):
                with pytest.raises(NanaSQLiteTransactionError):
                    operation()
        finally:
            cursor.close()
        for operation in [
            lambda: db.put_if_absent(None, 1),
            lambda: db.count_present([0]),
            lambda: db.count_present([], chunk_size=True),
            lambda: db.count_present([], chunk_size=901),
            lambda: db.find_items_by("$", 1, limit=False),
            lambda: db.find_items_by("$", 1, limit=2**63),
            lambda: db.find_items_by("$", 1, after_key=False),
            lambda: db.find_by("$", 1, after_key=1),
            lambda: list(db.iter_keys(True)),
            lambda: list(db.iter_keys(after_key=[])),
            lambda: list(db.iter_keys(0)),
        ]:
            with pytest.raises(NanaSQLiteValidationError):
                operation()


async def test_async_access_and_aliases(tmp_path):
    async with AsyncNanaSQLite(str(tmp_path / "async.db"), read_pool_size=1) as db:
        inserted = await db.aput_if_absent("a", {"n": 5})
        assert inserted
        inserted = await db.put_if_absent("a", None)
        assert not inserted
        inserted = await db.put_if_absent("b", {"n": 5})
        assert inserted
        assert await db.count_present(["b", "b", "a"], chunk_size=1) == 2
        assert await db.acount_present(["a", "missing"]) == 1
        assert await db.find_items_by("$.n", 5, limit=1) == [("a", {"n": 5})]
        assert await db.afind_items_by("$.n", 5, after_key="a") == [("b", {"n": 5})]
        assert await db.find_by("$.n", 5, after_key="a") == ["b"]
        assert [key async for key in db.aiter_keys(1)] == ["a", "b"]
        assert [key async for key in db.iter_keys(after_key="a")] == ["b"]


async def test_encrypted_key_access(tmp_path):
    aes = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead").AESGCM
    async with AsyncNanaSQLite(str(tmp_path / "encrypted.db"), encryption_key=aes.generate_key(128)) as db:
        inserted = await db.put_if_absent("a", None)
        assert inserted
        inserted = await db.put_if_absent("a", 1)
        assert not inserted
        assert await db.abatch_get_snapshot(["a"]) == {"a": None}
        assert await db.count_present(["a", "z"]) == 1
        assert [key async for key in db.iter_keys()] == ["a"]
        with pytest.raises(NanaSQLiteDatabaseError):
            await db.find_items_by("$", None)
