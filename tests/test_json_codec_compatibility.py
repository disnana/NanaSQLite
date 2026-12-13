"""JSON codec selection, table inheritance and compatibility with stored rows."""

import json
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from nanasqlite import HAS_ORJSON, AsyncNanaSQLite, NanaSQLite, NanaSQLiteValidationError

AUTO = "orjson" if HAS_ORJSON else "json"
SELECTIONS = [({}, AUTO), ({"json_backend": "auto"}, AUTO), ({"json_backend": "json"}, "json")]
if HAS_ORJSON:
    SELECTIONS.append(({"json_backend": "orjson"}, "orjson"))


def forbid_orjson_codecs(monkeypatch):
    if not HAS_ORJSON:
        return

    def unexpected_codec(*args, **kwargs):
        pytest.fail("Explicit json selection must bypass orjson")

    monkeypatch.setattr("orjson.dumps", unexpected_codec)
    monkeypatch.setattr("orjson.loads", unexpected_codec)


@pytest.fixture(params=SELECTIONS, ids=lambda case: case[0].get("json_backend", "default"))
def selection(request, monkeypatch):
    options, expected = request.param
    if expected == "json":
        forbid_orjson_codecs(monkeypatch)
    return options, expected


def stored_text(value, backend):
    separators = (",", ":") if backend == "orjson" else None
    return json.dumps(value, ensure_ascii=False, separators=separators)


@pytest.mark.parametrize("constructor", [NanaSQLite, AsyncNanaSQLite])
@pytest.mark.parametrize("invalid", ["unknown", None, True, ["json"]])
def test_invalid_json_backend_is_rejected_at_construction(constructor, invalid):
    with pytest.raises(NanaSQLiteValidationError):
        constructor(":memory:", json_backend=invalid)


@pytest.mark.skipif(HAS_ORJSON, reason="requires an environment without orjson")
@pytest.mark.parametrize("constructor", [NanaSQLite, AsyncNanaSQLite])
def test_explicit_orjson_does_not_fall_back_when_unavailable(constructor):
    with pytest.raises(ImportError):
        constructor(":memory:", json_backend="orjson")


def test_selected_codec_for_single_and_batch_writes_and_child_tables(selection):
    options, expected = selection
    value = {"label": "日本語", "items": [True, None]}
    with NanaSQLite(":memory:", **options) as db, db.table("child") as child:
        assert db.json_backend == child.json_backend == expected
        db["new"] = value
        child.batch_update({"new": value})
        text = stored_text(value, expected)
        assert db._connection.execute("SELECT value FROM data").fetchone() == (text,)
        assert db._connection.execute("SELECT value FROM child").fetchone() == (text,)
        db.clear_cache()
        assert db["new"] == value
        child.clear_cache()
        assert child.batch_get(["new"]) == {"new": value}
        assert child.batch_get_snapshot(["new"]) == {"new": value}


@pytest.mark.asyncio
async def test_async_codec_is_known_before_initialization_and_inherited(selection):
    options, expected = selection
    db = AsyncNanaSQLite(":memory:", **options)
    assert db.json_backend == expected
    async with db:
        child = await db.table("child")
        assert db.sync_db.json_backend == child.json_backend == child.sync_db.json_backend == expected
        await child.aset("k", {"count": 7})
        await child.aclear_cache()
        assert await child.aget("k") == {"count": 7}
        assert await child.abatch_get_snapshot(["k"]) == {"k": {"count": 7}}


def test_existing_compact_and_spaced_json_read_without_rewriting(selection):
    options, _ = selection
    rows = {"compact": '{"name":"既存","items":[1,true,null]}', "spaced": '{"name": "既存", "items": [1, true, null]}'}
    values = {key: json.loads(raw) for key, raw in rows.items()}
    with NanaSQLite(":memory:", **options) as db:
        db._connection.executemany("INSERT INTO data(key, value) VALUES(?, ?)", rows.items())
        assert db["compact"] == values["compact"]
        db.clear_cache()
        assert db.batch_get(list(rows)) == values
        assert db.batch_get_snapshot(list(rows)) == values
        assert dict(db._connection.execute("SELECT key, value FROM data")) == rows


@pytest.mark.skipif(not HAS_ORJSON, reason="requires both codecs")
def test_connections_to_the_same_database_keep_independent_decoders(tmp_path, monkeypatch):
    import orjson

    loads = Mock(wraps=orjson.loads)
    monkeypatch.setattr(orjson, "loads", loads)
    path = str(tmp_path / "shared.db")
    with NanaSQLite(path, json_backend="orjson") as compact, NanaSQLite(path, json_backend="json") as standard:
        standard["a"] = {"count": 2}
        assert compact.batch_get_snapshot(["a"]) == {"a": {"count": 2}}
        loads.assert_called()
        loads.reset_mock()
        compact["b"] = {"count": 3}
        assert standard.batch_get(["b"]) == {"b": {"count": 3}}
        loads.assert_not_called()


def test_standard_json_preserves_large_integers_and_requires_datetime_conversion(monkeypatch):
    forbid_orjson_codecs(monkeypatch)
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with NanaSQLite(":memory:", json_backend="json") as db:
        db["number"] = 2**70
        assert db.get_fresh("number") == 2**70
        db["event"] = "original"
        with pytest.raises(TypeError):
            db["event"] = when
        with pytest.raises(TypeError):
            db.batch_update({"extra": 1, "event": when})
        assert db["event"] == "original"
        assert db.batch_get_snapshot(["event", "extra"]) == {"event": "original"}
        db["event"] = when.isoformat()
        assert db.get_fresh("event") == when.isoformat()


def test_encrypted_storage_reads_compact_json_and_writes_selected_utf8_codec(selection):
    options, expected = selection
    fernet = pytest.importorskip("cryptography.fernet").Fernet
    key = fernet.generate_key()
    cipher = fernet(key)
    with NanaSQLite(":memory:", encryption_key=key, encryption_mode="fernet", **options) as db:
        legacy = cipher.encrypt(b'{"items":[true,null]}')
        db._connection.execute("INSERT INTO data(key, value) VALUES(?, ?)", ("old", legacy))
        db.batch_update({"new": {"label": "保存"}})
        raw = db._connection.execute("SELECT value FROM data WHERE key = 'new'").fetchone()[0]
        assert cipher.decrypt(raw) == stored_text({"label": "保存"}, expected).encode()
        assert db.batch_get_snapshot(["old", "new"]) == {"old": {"items": [True, None]}, "new": {"label": "保存"}}
