"""A partial import must agree with the full per-prefix validator, including errors."""

import pytest

from nanasqlite import NanaSQLite, UniqueHook


class ReferenceHook(UniqueHook):
    """Use the general hook path without changing its validation semantics."""


def run_batch(path, hook, batch, monkeypatch):
    with NanaSQLite(str(path), cache_strategy="lru", cache_size=4, json_backend="json") as db:
        db.batch_update({f"existing-{i}": {"email": f"user-{i}"} for i in range(24)})
        db.add_hook(hook)
        decode = db._deserialize
        decoded = []

        def record(raw):
            decoded.append(None)
            return decode(raw)

        monkeypatch.setattr(db, "_deserialize", record)
        failed = db.batch_update_partial(batch)
        reads = len(decoded)
        subsequent = db.batch_update_partial({"again": {"email": "new"}})
    with NanaSQLite(str(path)) as reader:
        return (failed, subsequent, dict(reader.items())), reads


def test_partial_unique_plain_strings_do_not_rescan_every_prefix(tmp_path, monkeypatch):
    batch = {
        "bad": {"email": "new", "other": object()},
        "first": {"email": "new"},
        "duplicate": {"email": "new"},
        "in-db": {"email": "user-8"},
        **{f"k{i}": {"email": f"person-{i}"} for i in range(32)},
    }
    result, reads = run_batch(tmp_path / "fast.db", UniqueHook("email", use_index=True), batch, monkeypatch)
    expected, scans = run_batch(tmp_path / "ref.db", ReferenceHook("email", use_index=True), batch, monkeypatch)
    assert result == expected
    assert list(result[0]) == ["bad", "duplicate", "in-db"]
    assert list(result[1]) == ["again"]
    assert reads <= 2 * 24
    assert scans > 24 * 30


@pytest.mark.parametrize("case", ["overwrite", "mixed", "filter", "extractor", "pattern"])
def test_partial_unique_fallback_keeps_custom_and_update_semantics(tmp_path, monkeypatch, case):
    options = {"use_index": True}
    field = "email"
    batch = {"a": {"email": "new"}, "b": {"email": "new"}}
    if case == "overwrite":
        batch["existing-2"] = {"email": "renamed"}
    elif case == "mixed":
        batch.update({"c": {"email": 1}, "d": {"email": True}, "e": {"email": None}})
    elif case == "filter":
        options["key_filter"] = lambda k: k != "b"
    elif case == "extractor":
        field = lambda k, v: v["email"].casefold()  # noqa: E731
    else:
        options["key_pattern"] = "^a"
    actual, _ = run_batch(tmp_path / "fallback.db", UniqueHook(field, **options), batch, monkeypatch)
    expected, _ = run_batch(tmp_path / "ref.db", ReferenceHook(field, **options), batch, monkeypatch)
    assert actual == expected
