"""Whole-batch preparation versus partial acceptance in the write-back engine."""

import pytest

from nanasqlite import AsyncNanaSQLite, NanaSQLite


@pytest.mark.parametrize("options", [{"v2_mode": True}, {"memory_first": True}])
def test_rejected_batch_never_reaches_cache_staging_or_disk(tmp_path, options):
    path = str(tmp_path / "prepared.db")
    with NanaSQLite(path, flush_mode="manual", **options) as db:
        db["old"] = "original"
        with pytest.raises(TypeError):
            db.batch_update({"old": "changed", "new": 2, "bad": object()})
        assert db["old"] == "original"
        assert "new" not in db
        assert "bad" not in db
        db.flush(wait=True, check_errors=True)
    with NanaSQLite(path) as db:
        assert dict(db.items()) == {"old": "original"}


def test_v2_prepares_each_item_once(tmp_path, monkeypatch):
    seen = []
    encode = NanaSQLite._serialize

    def track(self, value):
        seen.append(value)
        return encode(self, value)

    monkeypatch.setattr(NanaSQLite, "_serialize", track)
    path = str(tmp_path / "once.db")
    with NanaSQLite(path, v2_mode=True, flush_mode="manual") as db:
        db.batch_update({"a": 1, "b": 2})
        invalid = object()
        failed = db.batch_update_partial({"c": 3, "bad": invalid, "d": 4})
        assert list(failed) == ["bad"]
        assert seen == [1, 2, 3, invalid, 4]
        db.flush(wait=True, check_errors=True)
    with NanaSQLite(path) as reader:
        assert dict(reader.items()) == {"a": 1, "b": 2, "c": 3, "d": 4}


@pytest.mark.asyncio
async def test_async_rejected_batch_keeps_previous_write(tmp_path):
    path = str(tmp_path / "async.db")
    async with AsyncNanaSQLite(path, v2_mode=True, flush_mode="manual") as db:
        await db.batch_update({"old": 1})
        with pytest.raises(TypeError):
            await db.batch_update({"old": 2, "new": 3, "bad": object()})
        await db.aflush(wait=True, check_errors=True)
    with NanaSQLite(path) as reader:
        assert dict(reader.items()) == {"old": 1}
