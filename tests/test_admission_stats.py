import asyncio
import threading

import pytest

from nanasqlite import AsyncNanaSQLite


async def _until(db, name, count):
    # Allow scheduled jobs and their completion callbacks to run.
    async def poll():
        for _ in range(5000):
            if db.get_admission_stats()[name] == count:
                return
            await asyncio.sleep(0.001)
        pytest.fail(f"{name} never reached {count}")

    await asyncio.wait_for(poll(), timeout=8)


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [None, 0, 0.03])
async def test_stats_distinguish_waiting_from_cancelled_workers(tmp_path, timeout):
    async with AsyncNanaSQLite(
        str(tmp_path / "stats.db"), max_pending_operations=1, admission_timeout=timeout
    ) as db:
        child = await db.table("events")
        snapshot = db.get_admission_stats()
        assert snapshot["max_pending_operations"] == 1
        assert snapshot["admission_timeout"] == timeout
        assert child.get_admission_stats() == snapshot
        gate = threading.Event()
        started = threading.Event()

        def block():
            started.set()
            assert gate.wait(10)

        job = asyncio.create_task(db._run_in_executor(block))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
            assert child.get_admission_stats()["active"] == 1
            if timeout is None:
                waiting = asyncio.create_task(child.aget("secret"))
                await _until(db, "waiting", 1)
                waiting.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await waiting
            else:
                with pytest.raises(asyncio.TimeoutError):
                    await child.aget("secret")
            stats = child.get_admission_stats()
            assert stats["active"] == 1
            assert stats["waiting"] == 0
            assert stats["admitted"] == snapshot["admitted"] + 1
            assert stats["cancelled_active"] == 1
            assert stats["cancelled_waiting"] == int(timeout is None)
            assert stats["timed_out"] == int(timeout is not None)
        finally:
            gate.set()
            await _until(db, "active", 0)
        await child.aset("secret", 123)
        assert await db.aget("secret") is None
        # A fast cache hit does not submit an executor job.
        assert await child.aget("secret") == 123
        assert "secret" not in repr(db.get_admission_stats())
        assert db.get_admission_stats()["admitted"] == snapshot["admitted"] + 3


@pytest.mark.asyncio
async def test_stats_include_exclusive_workers_without_creating_db(tmp_path):
    path = tmp_path / "stats.db"
    db = AsyncNanaSQLite(str(path))
    stats = db.get_admission_stats()
    assert not path.exists()
    assert stats["max_pending_operations"] is None
    stats["admitted"] = 40
    async with db:
        async with db.transaction():
            await db.aset("k", 1)
        assert db.get_admission_stats()["admitted"] == 3
    assert db.get_admission_stats()["active"] == 0
    assert db.get_admission_stats()["admitted"] == 3


def test_negative_admission_timeout():
    with pytest.raises(ValueError, match="admission_timeout"):
        AsyncNanaSQLite(":memory:", max_pending_operations=1, admission_timeout=-1)
