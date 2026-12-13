"""Cache deadlines, local read semantics, and the lifetime of shared tables."""

from types import SimpleNamespace

import pytest

from nanasqlite import AsyncNanaSQLite, NanaSQLite, NanaSQLiteClosedError, NanaSQLiteValidationError, UniqueHook
from nanasqlite.hooks import BaseHook
from nanasqlite.utils import ExpiringDict


@pytest.fixture
def clock(monkeypatch):
    # Keep lazy expiry reproducible and run scheduler eviction explicitly.
    now = SimpleNamespace(value=100.0)
    monkeypatch.setattr("nanasqlite.utils.time", SimpleNamespace(time=lambda: now.value))
    monkeypatch.setattr(ExpiringDict, "_start_scheduler", lambda self: None)
    return now


TTL = {"cache_strategy": "ttl", "cache_ttl": 1, "cache_size": 2}


@pytest.mark.parametrize("scope", ["cache", "database"])
def test_full_expired_cache_accepts_an_overwrite_and_new_key(clock, tmp_path, scope):
    path = str(tmp_path / "ttl.db")
    with NanaSQLite(path, ttl_scope=scope, **TTL) as db:
        db.batch_update({"a": 1, "b": 2})
        clock.value += 2
        db["a"] = 3
        assert db["a"] == db.get_fresh("a") == 3
        db["new"] = 4
        assert db.get_cache_stats()["entries"] == 2
        assert db["new"] == 4
    with NanaSQLite(path) as reopened:
        assert reopened["new"] == 4
        assert reopened["a"] == 3
        assert reopened.get("b") == (2 if scope == "cache" else None)


def test_full_expired_cache_accepts_new_keys_without_auxiliary_growth(clock):
    with NanaSQLite(":memory:", **TTL) as db:
        for i in range(20):
            db.batch_update({f"a{i}": 1, f"b{i}": 2})
            assert db.get_cache_stats()["entries"] == 2
            clock.value += 2
            assert db.get_cache_stats()["entries"] == 0
            assert not db.is_cached(f"a{i}")
            assert not hasattr(db._cache, "_cached_keys")
        assert len(db) == 40


@pytest.mark.parametrize("via_scheduler", [True, False])
@pytest.mark.parametrize("existing", [True, False])
def test_foreign_insert_or_update_survives_old_deadline(clock, tmp_path, via_scheduler, existing):
    path = str(tmp_path / "foreign.db")
    with NanaSQLite(path, cache_persistence_ttl=True, **TTL) as reader, NanaSQLite(path) as writer:
        if existing:
            reader["key"] = "old"
        else:
            assert reader.get("key") is None
        writer["key"] = "new"
        clock.value += 2
        if via_scheduler:
            reader._data._evict("key", 101.0)
        assert reader.get("key") == "new"
        assert writer.get_fresh("key") == "new"
    with NanaSQLite(path) as reopened:
        assert reopened["key"] == "new"


def test_external_aba_update_does_not_reuse_an_old_deadline(clock, tmp_path):
    path = str(tmp_path / "aba.db")
    with NanaSQLite(path, ttl_scope="database", **TTL) as reader, NanaSQLite(path) as writer:
        reader["key"] = 1
        writer["key"] = 2
        writer["key"] = 1
        clock.value += 2
        assert not reader.is_cached("key")
        assert writer.get_fresh("key") == 1


@pytest.mark.parametrize("evict", [False, True])
def test_notification_already_dispatched_cannot_delete_a_new_deadline(clock, evict):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        pending = []
        db._data.set_on_expire_callback(lambda key, expired: pending.append((key, expired)))
        db["key"] = "same"
        clock.value += 2
        assert not db.is_cached("key")
        db["key"] = "same"
        if evict:
            db.batch_update({"evict1": 1, "evict2": 2})
            assert not db.is_cached("key")
        db._delete_from_db_on_expire(*pending.pop())
        assert db.get_fresh("key") == "same"


def test_ttl_statistics_are_read_only_and_expiration_still_occurs(clock):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        db["saved"] = None
        assert db.get("missing") is None
        assert db.get_cache_stats() == {
            "strategy": "ttl", "capacity": 2, "entries": 2,
            "positive_entries": 1, "negative_entries": 1, "ttl_seconds": 1, "ttl_scope": "database",
        }
        clock.value += 2
        assert db.get_cache_stats()["entries"] == 0
        assert db.fetch_one("SELECT count(*) FROM data") == (1,)
        assert not db.is_cached("saved")
        assert db.fetch_one("SELECT count(*) FROM data") == (0,)


@pytest.mark.parametrize("strategy", ["unbounded", "lru"])
def test_cache_stats_do_not_change_eviction_order(strategy):
    with NanaSQLite(":memory:", cache_size=2, cache_strategy=strategy) as db:
        db["first"] = None
        db["second"] = 1
        stats = db.get_cache_stats()
        assert stats["positive_entries"] == stats["entries"] == stats["capacity"] == 2
        assert stats["ttl_scope"] is stats["ttl_seconds"] is None
        db["third"] = 2
        assert not db.is_cached("first")
        assert db.get("absent") is None
        assert db.get_cache_stats()["negative_entries"] == 1


@pytest.mark.parametrize("constructor", [NanaSQLite, AsyncNanaSQLite])
def test_ttl_scope_rejects_invalid_ambiguous_and_inactive_options(constructor):
    with pytest.raises(NanaSQLiteValidationError):
        constructor(":memory:", ttl_scope="invalid", **TTL)
    with pytest.raises(NanaSQLiteValidationError):
        constructor(":memory:", ttl_scope="database", cache_persistence_ttl=False, **TTL)
    with pytest.raises(NanaSQLiteValidationError):
        constructor(":memory:", ttl_scope="cache")


def test_child_inherits_and_can_override_ttl_scope(clock):
    with NanaSQLite(":memory:", cache_persistence_ttl=True, **TTL) as db:
        child = db.table("cache_only", ttl_scope="cache")
        assert child.get_cache_stats()["ttl_scope"] == "cache"
        assert db.table("sessions").get_cache_stats()["ttl_scope"] == "database"
        child["key"] = 1
        clock.value += 2
        assert child.get("key") == 1


@pytest.mark.asyncio
async def test_async_ttl_stats_and_inheritance(clock):
    async with AsyncNanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        child = await db.table("sessions")
        await child.aset("saved", 1)
        assert (await child.get_cache_stats())["ttl_scope"] == "database"
        clock.value += 2
        assert (await child.get_cache_stats())["entries"] == 0
        assert await child.aget("saved") is None
        temporary = await db.table("temporary", ttl_scope="cache")
        assert (await temporary.aget_cache_stats())["ttl_scope"] == "cache"
        assert (await db.get_cache_stats())["ttl_scope"] == "database"


def test_child_only_write_back_rejected_before_table_creation():
    with NanaSQLite(":memory:") as db:
        with pytest.raises(NanaSQLiteValidationError, match="memory_first"):
            db.table("child", memory_first=True)
        assert not db.table_exists("child")


def test_refresh_memory_first_retains_pending_and_flushed_rows(tmp_path):
    path = str(tmp_path / "memory.db")
    with NanaSQLite(path, memory_first=True, flush_mode="manual") as db:
        child = db.table("orders")
        child["qty"] = 2
        child.refresh("qty")
        assert len(child) == 1
        assert child["qty"] == 2
        db.flush(wait=True, check_errors=True)
        child.refresh("qty")
        assert len(child) == 1
        assert child["qty"] == 2
    with NanaSQLite(path, table="orders") as reopened:
        assert reopened["qty"] == 2


@pytest.mark.parametrize("v2", [False, True])
def test_restore_rebinds_and_invalidates_all_generations(tmp_path, v2):
    backup = str(tmp_path / "saved.db")
    with NanaSQLite(str(tmp_path / "live.db"), v2_mode=v2, flush_mode="manual") as db:
        nested = db.table("orders").table("details")
        nested["n"] = 1
        db.flush(wait=True, check_errors=True)
        db.backup(backup)
        nested["n"] = 2
        db.restore(backup)
        assert nested["n"] == nested.get_fresh("n") == 1
        nested["n"] = 3
        db.flush(wait=True, check_errors=True)
        assert nested.get_fresh("n") == 3


@pytest.mark.parametrize("closed", ["parent", "child"])
def test_read_after_close_raises_library_error(closed):
    with NanaSQLite(":memory:") as db:
        child = db.table("orders")
        child["n"] = 1
        (child if closed == "child" else db).close()
        for read in (child.get, child.__getitem__, child.__contains__, child.is_cached, child.setdefault):
            with pytest.raises(NanaSQLiteClosedError):
                read("n")
        with pytest.raises(NanaSQLiteClosedError):
            child.batch_get(["n"])
        with pytest.raises(NanaSQLiteClosedError):
            child.get_cache_stats()


@pytest.mark.parametrize("indexed", [True, False])
def test_public_items_run_hooks_without_changing_validation_or_storage(indexed):
    class NameOnly(BaseHook):
        def after_read(self, db, key, value):
            return value["name"]

    with NanaSQLite(":memory:", hooks=[UniqueHook("email", use_index=indexed), NameOnly()]) as db:
        db["a"] = {"name": "A", "email": "same"}
        assert db.items() == list(db.iter_items()) == [("a", "A")]
        assert db.values() == ["A"]
        assert db.to_dict()["a"]["email"] == "same"
        with pytest.raises(NanaSQLiteValidationError):
            db["b"] = {"name": "B", "email": "same"}
        db.clear()
        db["b"] = {"name": "B", "email": "same"}
        assert db.items() == [("b", "B")]


@pytest.mark.parametrize("method", ["batch_update", "batch_update_partial"])
def test_older_deadline_does_not_remove_later_replacement_in_same_batch(clock, method):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        db.batch_update({"a": 1, "b": 2})
        clock.value += 2
        getattr(db, method)({"c": 3, "a": 1})
        assert db.get_fresh("a") == 1
        assert db.get_fresh("c") == 3


def test_expiry_evidence_is_independent_of_mutable_input(clock):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        original = {"value": 1}
        db["same"] = original
        original["value"] = True
        db.execute("UPDATE data SET value=? WHERE key=?", ('{"value":true}', "same"))
        clock.value += 2
        assert not db.is_cached("same")
        assert db.get_fresh("same")["value"] is True


def test_expiry_does_not_join_callers_transaction(clock):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        db["keep"] = 10
        clock.value += 2
        with db.transaction():
            assert not db.is_cached("keep")
            assert db.in_transaction()
        assert db.get_fresh("keep") == 10


def test_encrypted_expiry_handles_the_same_json_with_different_nonces(clock):
    aes = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead").AESGCM
    with NanaSQLite(":memory:", encryption_key=aes.generate_key(128), ttl_scope="database", **TTL) as db:
        db["stored"] = {"name": "雪"}
        db["renewed"] = {"name": "雪"}
        clock.value += 2
        db["renewed"] = {"name": "雪"}
        assert not db.is_cached("stored")
        assert db.get_fresh("stored") is None
        assert db.get_fresh("renewed") == {"name": "雪"}


def test_callback_retained_across_restore_cannot_delete_restored_row(clock, tmp_path):
    backup = str(tmp_path / "saved.db")
    with NanaSQLite(str(tmp_path / "live.db"), ttl_scope="database", **TTL) as db:
        pending = []
        db._data.set_on_expire_callback(lambda key, expired: pending.append((key, expired)))
        db["keep"] = 5
        db.backup(backup)
        clock.value += 2
        assert not db.is_cached("keep")
        db.restore(backup)
        db._delete_from_db_on_expire(*pending.pop())
        assert db.get_fresh("keep") == 5


def test_foreign_commit_between_expiry_select_and_delete(clock, tmp_path):
    path = str(tmp_path / "race.db")
    with NanaSQLite(path, ttl_scope="database", **TTL) as db, NanaSQLite(path) as writer:
        db["key"] = "old"
        clock.value += 2
        updates = []

        def before_delete(cursor, sql, bindings):
            if sql.startswith("DELETE"):
                writer["key"] = "new"
                updates.append("committed")
            return True

        db._connection.setexectrace(before_delete)
        try:
            assert not db.is_cached("key")
        finally:
            db._connection.setexectrace(None)
        assert updates == ["committed"]
        assert writer.get_fresh("key") == "new"


@pytest.mark.asyncio
async def test_async_chained_table_close_and_public_read_hooks():
    class AsText(BaseHook):
        def after_read(self, db, key, value):
            return str(value)

    async with AsyncNanaSQLite(":memory:", hooks=[AsText()]) as db:
        nested = await (await db.table("first")).table("second")
        await nested.aset("k", 1)
        assert await nested.aitems() == [("k", "1")]
        assert await nested.avalues() == ["1"]
        assert await nested.to_dict() == {"k": 1}
    with pytest.raises(NanaSQLiteClosedError):
        await nested.aget("k")


def test_ordinary_eviction_does_not_delete_from_sqlite(clock):
    with NanaSQLite(":memory:", ttl_scope="database", **TTL) as db:
        db.batch_update({"a": 1, "b": 2, "c": 3})
        assert db.get_cache_stats()["positive_entries"] == 2
        assert len(db._ttl_claims) == 2
        assert db.fetch_one("SELECT count(*) FROM data") == (3,)
        db.clear_cache()
        clock.value += 2
        assert db.fetch_one("SELECT count(*) FROM data") == (3,)


@pytest.mark.parametrize("codec", ["json", "orjson"])
def test_ttl_tracks_json_round_trip_types(clock, codec):
    if codec == "orjson":
        pytest.importorskip("orjson")
    with NanaSQLite(":memory:", ttl_scope="database", json_backend=codec, **TTL) as db:
        db["tuple"] = ("a", 1)
        clock.value += 2
        assert not db.is_cached("tuple")
        assert db.fetch_one("SELECT count(*) FROM data") == (0,)
