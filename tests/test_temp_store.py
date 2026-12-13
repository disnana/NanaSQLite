"""Connection-local temporary storage settings, including pooled and restored handles."""

import os

import apsw
import pytest

from nanasqlite import AsyncNanaSQLite, NanaSQLite, NanaSQLiteDatabaseError, NanaSQLiteValidationError

MODES = [("default", 0), ("file", 1), ("memory", 2)]


@pytest.mark.parametrize("client", [NanaSQLite, AsyncNanaSQLite])
@pytest.mark.parametrize("invalid", ["", "default ", "MEMORY", "disk", False, 1, []])
def test_invalid_setting_rejected_before_opening(client, invalid, tmp_path):
    path = tmp_path / "never-created.db"
    with pytest.raises(NanaSQLiteValidationError, match="temp_store"):
        client(str(path), temp_store=invalid)
    assert not path.exists()


@pytest.mark.parametrize("optimize", [False, True])
@pytest.mark.parametrize(("mode", "value"), MODES)
def test_explicit_setting_independent_of_optimizations_and_local_to_connection(tmp_path, optimize, mode, value):
    path = str(tmp_path / "store.db")
    with NanaSQLite(path, optimize=optimize, temp_store=mode) as db, NanaSQLite(path, optimize=False) as other:
        assert db.pragma("temp_store") == value
        assert other.pragma("temp_store") == 0
        assert db.pragma("journal_mode") == ("wal" if optimize else "delete")


def test_none_leaves_unoptimized_handle_untouched_and_default_resets_it(tmp_path, monkeypatch):
    # Simulate a connection initialized by a user hook. The usual initial value
    # of zero would hide a PRAGMA DEFAULT incorrectly issued for None.
    connect = apsw.Connection

    def preconfigured(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.execute("PRAGMA temp_store = FILE")
        return conn

    monkeypatch.setattr(apsw, "Connection", preconfigured)
    path = str(tmp_path / "preconfigured.db")
    with NanaSQLite(path, optimize=False) as db:
        assert db.pragma("temp_store") == 1
    with NanaSQLite(path, optimize=False, temp_store="default") as db:
        assert db.pragma("temp_store") == 0
    with NanaSQLite(path) as db:
        assert db.pragma("temp_store") == 2


def test_shared_handles_leave_existing_temp_objects_undisturbed():
    with NanaSQLite(":memory:", temp_store="file") as db:
        # A manual override must survive ordinary use, including table().
        db.pragma("temp_store", "memory")
        db.execute("CREATE TEMP TABLE scratch AS SELECT 23 AS n")
        with db.table("child") as child, child.table("grand") as grand:
            grand["key"] = 1
            assert grand.pragma("temp_store") == 2
            assert grand.fetch_all("SELECT n FROM temp.scratch") == [(23,)]
        assert db.fetch_all("SELECT n FROM temp.scratch") == [(23,)]


@pytest.mark.parametrize("optimize", [False, True])
def test_setting_reapplied_on_recovery_after_failed_replace(tmp_path, monkeypatch, optimize):
    path, backup = str(tmp_path / "live.db"), str(tmp_path / "copy.db")

    def fail_replace(source, destination):
        raise OSError("replace failed")

    with NanaSQLite(path, temp_store="file", optimize=optimize) as db, db.table("child") as child:
        db.backup(backup)
        child["key"] = 1
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", fail_replace)
            with pytest.raises(NanaSQLiteDatabaseError, match="replace failed"):
                db.restore(backup)
        assert child["key"] == 1
        assert db.pragma("temp_store") == child.pragma("temp_store") == 1


@pytest.mark.parametrize("optimize", [False, True])
@pytest.mark.parametrize(("mode", "value"), [*MODES, (None, None)])
async def test_main_and_all_pool_readers_before_and_after_restore(tmp_path, optimize, mode, value):
    path, backup = str(tmp_path / "live.db"), str(tmp_path / "copy.db")
    main_value = value if mode is not None else (2 if optimize else 0)
    reader_value = value if mode is not None else 2
    async with AsyncNanaSQLite(path, read_pool_size=3, optimize=optimize, temp_store=mode) as db:
        child = await db.table("child")
        await child.aset("marker", 1)
        await db.abackup(backup)
        for restore in (False, True):
            if restore:
                await child.aset("marker", 2)
                await db.arestore(backup)
            assert await child.aget("marker") == 1
            assert await db.apragma("temp_store") == main_value
            assert await child.apragma("temp_store") == main_value
            # Sequential calls cycle through all pooled handles.
            values = [await db.fetch_one("PRAGMA temp_store") for _ in range(3)]
            assert values == [(reader_value,)] * 3
