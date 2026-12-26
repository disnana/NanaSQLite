"""Cancellation can arrive between an executor completion and the next waiter resuming."""

import asyncio
import threading
from contextlib import asynccontextmanager

import pytest

from nanasqlite import AsyncNanaSQLite


@asynccontextmanager
async def occupied(db):
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    release = threading.Event()

    def block():
        loop.call_soon_threadsafe(started.set)
        if not release.wait(10):
            raise RuntimeError("test gate expired")

    holder = asyncio.create_task(db._run_in_executor(block))
    try:
        await asyncio.wait_for(started.wait(), 3)
        yield
    finally:
        release.set()
        await asyncio.wait_for(holder, 3)


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [None, 5])
@pytest.mark.parametrize("successor", [False, True])
async def test_cancel_at_slot_handoff_neither_writes_nor_loses_capacity(tmp_path, timeout, successor):
    path = str(tmp_path / "handoff.db")
    async with AsyncNanaSQLite(path, max_pending_operations=1, admission_timeout=timeout) as db:
        child = await db.table("events")
        previous = db.get_admission_stats()["admitted"]
        async with occupied(db):
            waiting = asyncio.create_task(child.abatch_update({"cancelled": 1}))
            if successor:
                following = asyncio.create_task(db.aset("following", 2))
            # Enter admission and let an inner acquire task run on older interpreters.
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            assert child.get_admission_stats()["waiting"] == 1 + int(successor)
            (worker,) = db._admission.active
            # The slot is handed off by the first callback. This callback runs
            # before the resumed waiter gets to submit the write.
            worker.add_done_callback(lambda _: waiting.cancel())
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(waiting, 3)
        if successor:
            await asyncio.wait_for(following, 3)
        await asyncio.wait_for(child.aset("after", 3), 3)
        stats = db.get_admission_stats()
        assert child.get_admission_stats() == stats
        assert stats["admitted"] == previous + 2 + int(successor)
        assert stats["cancelled_waiting"] == 1
        assert stats["active"] == stats["waiting"] == stats["timed_out"] == stats["cancelled_active"] == 0
        assert await child.ato_dict() == {"after": 3}
        assert await db.ato_dict() == ({"following": 2} if successor else {})


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, 0.01])
async def test_rejected_batch_burst_does_not_consume_slots(tmp_path, timeout):
    async with AsyncNanaSQLite(
        str(tmp_path / "full.db"), max_pending_operations=1, admission_timeout=timeout
    ) as db:
        async with occupied(db):
            tasks = [db.abatch_update({str(i): i}) for i in range(32)]
            results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 3)
            assert all(isinstance(result, asyncio.TimeoutError) for result in results)
            stats = db.get_admission_stats()
            assert stats["timed_out"] == 32
            assert stats["waiting"] == 0
            assert stats["admitted"] == stats["active"] == 1
        async with db.transaction():
            await db.abatch_update({"a": 1, "b": 2, "c": 3})
            await db.abatch_delete(["b"])
        actual = [item async for item in db.aiter_items(1, after_key="a")]
        assert actual == [("c", 3)]
        assert await db.ato_dict() == {"a": 1, "c": 3}
        assert db.get_admission_stats()["active"] == 0


@pytest.mark.asyncio
async def test_cancelled_queue_and_failed_submission_keep_next_slot_available(tmp_path, monkeypatch):
    async with AsyncNanaSQLite(str(tmp_path / "retry.db"), max_pending_operations=1) as db:
        async with occupied(db):
            queued = [asyncio.create_task(db.aset(str(i), i)) for i in range(18)]
            await asyncio.sleep(0)
            assert db.get_admission_stats()["waiting"] == 18
            for task in queued[:16]:
                task.cancel()
            cancelled = await asyncio.gather(*queued[:16], return_exceptions=True)
            assert all(isinstance(outcome, asyncio.CancelledError) for outcome in cancelled)
            assert db.get_admission_stats()["waiting"] == 2
            submit = db._executor.submit

            def reject_once(*args, **kwargs):
                monkeypatch.setattr(db._executor, "submit", submit)
                raise RuntimeError("test rejected submission")

            monkeypatch.setattr(db._executor, "submit", reject_once)
        with pytest.raises(RuntimeError, match="test rejected submission"):
            await asyncio.wait_for(queued[16], 3)
        await asyncio.wait_for(queued[17], 3)
        stats = db.get_admission_stats()
        assert stats["waiting"] == stats["active"] == 0
        assert stats["cancelled_waiting"] == 16
        assert stats["admitted"] == 2
        assert await db.ato_dict() == {"17": 17}


@pytest.mark.asyncio
async def test_completed_worker_needs_no_loop_turn_before_next_submission(tmp_path, monkeypatch):
    async with AsyncNanaSQLite(
        str(tmp_path / "ready.db"), max_pending_operations=1, admission_timeout=0
    ) as db:
        loop = asyncio.get_running_loop()

        def immediate(executor, func, *args):
            result = loop.create_future()
            result.set_result(func(*args))
            return result

        with monkeypatch.context() as patch:
            patch.setattr(loop, "run_in_executor", immediate)
            for i in range(3):
                assert await db._run_in_executor(int, i) == i
                assert db.get_admission_stats()["active"] == 0
        # Delayed completion callbacks must not release the same slot twice.
        await asyncio.sleep(0)
        async with occupied(db):
            with pytest.raises(asyncio.TimeoutError):
                await db.aset("unexpected", 1)
        assert await db.ato_dict() == {}
