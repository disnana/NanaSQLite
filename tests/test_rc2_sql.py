"""SQL regression cases from the RC1 usage audit."""

import pytest

from nanasqlite import AsyncNanaSQLite, NanaSQLite, NanaSQLiteValidationError

_USERS = "CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, score INTEGER)"
_SCORES = (
    "CREATE TABLE scores(n INTEGER, twice INTEGER AS (n*2) VIRTUAL, "
    "label TEXT, half REAL AS (n/2.0) STORED, tail INTEGER)"
)
_EXPECTED = [
    {"n": 1, "twice": 2, "label": "one", "half": 0.5, "tail": 7},
    {"n": 2, "twice": 4, "label": "two", "half": 1.0, "tail": 8},
]


@pytest.mark.parametrize("v2_mode", [False, True])
def test_upsert_returns_affected_rowid(tmp_path, v2_mode):
    with NanaSQLite(str(tmp_path / "rows.db"), v2_mode=v2_mode) as db:
        db.execute(_USERS)
        db.execute("CREATE TABLE log(id INTEGER PRIMARY KEY, updated_id INTEGER)")
        db.execute("CREATE TRIGGER log_update AFTER UPDATE ON users BEGIN INSERT INTO log VALUES(75, new.id); END")
        ids = [db.upsert("users", {"email": name, "score": n}, ["email"]) for n, name in enumerate(["a", "b", "a"])]
        assert ids == [1, 2, 1]
        row_id = db.upsert("users", {"email": "a"}, ["email"])
        assert row_id == 0
        assert db.query("users", order_by="id") == [
            {"id": 1, "email": "a", "score": 2},
            {"id": 2, "email": "b", "score": 1},
        ]
        assert db.query("log") == [{"id": 75, "updated_id": 1}]
        db.execute("CREATE TABLE rowless(name TEXT PRIMARY KEY, v INT) WITHOUT ROWID")
        row_id = db.upsert("rowless", {"name": "a", "v": 1}, ["name"])
        assert row_id is None
        row_id = db.upsert("rowless", {"name": "a", "v": 2}, ["name"])
        assert row_id is None
        assert db.query("rowless") == [{"name": "a", "v": 2}]
        db.execute("CREATE TABLE shadowed(ROWID TEXT, name TEXT UNIQUE)")
        row_id = db.upsert("shadowed", {"ROWID": "user-defined", "name": "test"}, ["name"])
        assert row_id == 1
        row_id = db.upsert("key", "value")
        assert row_id is None


@pytest.mark.parametrize("row", [{"n": 2}, {"n": 2, "label": "test", "tail": 9}, {"other": 2, "label": "test"}, None])
def test_heterogeneous_import_fails_before_any_write(row):
    with NanaSQLite(":memory:") as db:
        db.execute(_SCORES)
        with pytest.raises(NanaSQLiteValidationError):
            db.import_from_dict_list("scores", [{"n": 1, "label": "one"}, row])
        assert db.query("scores") == []
        assert db.import_from_dict_list("scores", []) == 0


@pytest.mark.parametrize("row", [{"n": 1, '"N"': 2}, {"n": 1, "N": 2}, {}, {2: 1}])
def test_import_rejects_invalid_or_duplicate_columns(row):
    with NanaSQLite(":memory:") as db:
        db.execute(_SCORES)
        with pytest.raises(NanaSQLiteValidationError):
            db.import_from_dict_list("scores", [row])
        assert db.query("scores") == []


def test_import_respects_sqlite_ascii_only_case_folding():
    with NanaSQLite(":memory:") as db:
        db.execute("CREATE TABLE chars(vÅ INT, vå INT)")
        assert db.import_from_dict_list("chars", [{"vÅ": 1, "vå": 2}]) == 1
        assert db.query("chars") == [{"vÅ": 1, "vå": 2}]


def test_generated_columns_discovered_from_result():
    with NanaSQLite(":memory:") as db:
        db.execute(_SCORES)
        assert db.query("scores") == []
        assert (
            db.import_from_dict_list(
                "scores",
                [
                    {"n": 1, "tail": 7, "label": "one"},
                    {"label": "two", "n": 2, "tail": 8},
                ],
            )
            == 2
        )
        assert db.query("scores", order_by="n") == _EXPECTED
        assert db.query("scores", columns=["*"], order_by="n") == _EXPECTED
        assert db.query("scores", columns=["tail", "twice"], order_by="n") == [
            {"tail": 7, "twice": 2},
            {"tail": 8, "twice": 4},
        ]
        assert db.query_with_pagination("scores", order_by="n", offset=1) == _EXPECTED[1:]
        assert db.query_with_pagination("scores", order_by="n", limit=1, offset=0) == _EXPECTED[:1]
        assert db.query_with_pagination("scores", order_by="n", offset=2) == []
        assert db.export_table_to_dict("scores") == _EXPECTED


@pytest.mark.parametrize("read_pool_size", [0, 1])
async def test_async_sql_and_index_metadata(tmp_path, read_pool_size):
    path = str(tmp_path / "async.db")
    with NanaSQLite(path) as db:
        db.execute(_SCORES)
        db.execute(_USERS)
        db.execute("CREATE INDEX idx_user ON users(score)")
        db.execute("CREATE INDEX idx_scores ON scores(twice)")
        db.import_from_dict_list("scores", [{"n": 1, "tail": 7, "label": "one"}, {"label": "two", "n": 2, "tail": 8}])
    async with AsyncNanaSQLite(path, read_pool_size=read_pool_size) as db:
        row_id = await db.upsert("users", {"email": "a", "score": 2}, conflict_columns=["email"])
        assert row_id == 1
        row_id = await db.aupsert("users", {"email": "b", "score": 4}, ["email"])
        assert row_id == 2
        row_id = await db.aupsert("users", {"email": "a", "score": 7}, ["email"])
        assert row_id == 1
        assert await db.query("scores", order_by="n") == _EXPECTED
        assert await db.query_with_pagination("scores", order_by="n", offset=1) == _EXPECTED[1:]
        assert await db.query_with_pagination("scores", offset=2) == []
        indexes = await db.alist_indexes()
        assert {(i["name"], i["table"]) for i in indexes} == {("idx_user", "users"), ("idx_scores", "scores")}
        assert all(set(i) == {"name", "table", "sql"} for i in indexes)
        assert await db.alist_indexes("scores") == [i for i in indexes if i["table"] == "scores"]
