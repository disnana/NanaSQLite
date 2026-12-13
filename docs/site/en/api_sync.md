# Synchronous API Reference

Reference for the synchronous NanaSQLite class.

## NanaSQLite

```python
class NanaSQLite(db_path: str, table: str = 'data', bulk_load: bool = False, optimize: bool = True, cache_size_mb: int = 64, strict_sql_validation: bool = True, validator: Any | None = None, coerce: bool = False, v2_mode: bool = False, v2_config: V2Config | None = None, *, json_backend: Literal['auto', 'json', 'orjson'] = 'auto', **kwargs: Any)
```

APSW SQLite-backed dict wrapper with Security and Connection Enhancements (v1.2.0).

Internally maintains a Python dict and synchronizes with SQLite during operations.
In v1.2.0, enhanced dynamic SQL validation, ReDoS protection, and strict connection management are introduced.

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `db_path` | `str` |  |
| `table` | `str` |  |
| `bulk_load` | `bool` |  |
| `optimize` | `bool` |  |
| `cache_size_mb` | `int` |  |
| `strict_sql_validation` | `bool` |  |
| `validator` | `Any | None` |  |
| `coerce` | `bool` | ``True`` の場合、validkit-py の自動変換（コアース）機能を有効にする。 |
| `v2_mode` | `bool` |  |
| `v2_config` | `V2Config | None` |  |
| `json_backend` | `Literal['auto', 'json', 'orjson']` | "auto" (default) uses orjson when available, otherwise json. Select "json" for the standard library or "orjson" to require the optional package. |



---

## Constructor

### `json_backend`

```python
db.json_backend
```

**Read-only, 1.8.0.dev0.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

---

## Core Methods

### `close`

```python
def close() -> None
```

---

### `table`

```python
def table(table_name: str, cache_strategy: CacheType | Literal['unbounded', 'lru', 'ttl'] | None = None, cache_size: int | None = None, cache_ttl: float | None = None, cache_persistence_ttl: bool | None = None, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, v2_enable_metrics: bool | EllipsisType = Ellipsis, memory_first: bool | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis)
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `cache_strategy` | `CacheType | Literal[unbounded, lru, ttl] | None` |  |
| `cache_size` | `int | None` |  |
| `cache_ttl` | `float | None` |  |
| `cache_persistence_ttl` | `bool | None` |  |
| `validator` | `Any | None | EllipsisType` |  |
| `coerce` | `bool | EllipsisType` | ``True`` の場合、validkit-py の自動変換機能を有効にする。 ``None`` を明示的に渡すとフックなしで使用できる。 |
| `hooks` | `list[NanaHook] | None | EllipsisType` |  |
| `v2_enable_metrics` | `bool | EllipsisType` | ``True`` の場合、V2 エンジンのメトリクス収集を有効にする。 |
| `memory_first` | `bool | EllipsisType` | ``True`` の場合、起動時に全件ロードし、KVS CRUD をメモリ優先で処理する。 sub1 = db.table("users") users_db = db.table("users") |
| `warn_duplicate_table_instance` | `bool | EllipsisType` |  |

::: warning Raises
:::

::: tip Example
```python
    from validkit import v
    with NanaSQLite("app.db", table="main") as main_db:
        users_schema = {"name": v.str(), "age": v.int()}
        users_db = main_db.table("users", validator=users_schema)
        products_db = main_db.table("products")
        users_db["user1"] = {"name": "Alice", "age": 30}
        products_db["prod1"] = {"name": "Laptop"}
```
:::


---

## Dictionary Interface

### `__getitem__`

```python
def __getitem__(key: str) -> Any
```




---

### `__setitem__`

```python
def __setitem__(key: str, value: Any) -> None
```




---

### `__delitem__`

```python
def __delitem__(key: str) -> None
```




---

### `__contains__`

```python
def __contains__(key: str) -> bool
```




---

### `__len__`

```python
def __len__() -> int
```




---

### `__iter__`

```python
def __iter__() -> Iterator[str]
```

for key in dict


---

### `keys`

```python
def keys() -> list
```




---

### `values`

```python
def values() -> list
```




---

### `items`

```python
def items() -> list
```




---

### `get`

```python
def get(key: str, default: Any = None) -> Any
```

dict.get(key, default)


---

### `pop`

```python
def pop(key: str, *args) -> Any
```

dict.pop(key[, default])


---

### `update`

```python
def update(mapping: dict | None = None, **kwargs) -> None
```




---

### `clear`

```python
def clear() -> None
```




---

### `setdefault`

```python
def setdefault(key: str, default: Any = None) -> Any
```

dict.setdefault(key, default)


---

### `to_dict`

```python
def to_dict() -> dict
```




---

### `copy`

```python
def copy() -> dict
```




---

### `clear_cache`

```python
def clear_cache() -> None
```




---

## Data Management

### `get_fresh`

```python
def get_fresh(key: str, default: Any = None) -> Any
```

`execute()`でDBを直接変更した後などに使用。

通常の`get()`よりオーバーヘッドがあるため、

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
    value = db.get_fresh("key")  # DBから最新値を取得
```
:::


---

### `batch_get`

```python
def batch_get(keys: list[str]) -> dict[str, Any]
```

Reads cached entries first and fetches missing keys in batches. A single call can see values from different points in time.


---

### `batch_get_snapshot`

```python
def batch_get_snapshot(keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0.dev0 (unreleased).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.


---

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0.dev0 (unreleased).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.


---

### `increment`

```python
def increment(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically increment a numeric value or a top-level numeric dict field.

A missing key or field raises ``KeyError`` unless ``default`` is given.
Boolean and non-finite numeric values are rejected.


---

### `patch`

```python
def patch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Atomically apply a shallow dictionary merge and return the stored value.


---

### `flush`

```python
def flush(wait: bool = False, *, check_errors: bool = False) -> None
```

[v2 Feature] Explicitly flush the v2 engine's background buffer and queue to SQLite.
With wait=True, pass check_errors=True to raise on unresolved failures.
If v2_mode is False, this operates as a no-op.


---

### `get_dlq`

```python
def get_dlq() -> list[dict[str, Any]]
```




---

### `retry_dlq`

```python
def retry_dlq() -> None
```




---

### `clear_dlq`

```python
def clear_dlq() -> None
```




---

### `get_v2_metrics`

```python
def get_v2_metrics() -> dict[str, Any]
```




---

### `load_all`

```python
def load_all() -> None
```




---

### `refresh`

```python
def refresh(key: str | None = None) -> None
```

---

### `is_cached`

```python
def is_cached(key: str) -> bool
```




---

### `batch_update`

```python
def batch_update(mapping: dict[str, Any]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |

#### Returns

None

::: tip Example
```python
    db.batch_update({"key1": "value1", "key2": "value2", ...})
```
:::


---

### `batch_update_partial`

```python
def batch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

`batch_update()` のアトミック契約は維持したまま、各キーを個別に準備し、

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |

#### Returns

**Type:** `dict[str, str]`

::: tip Example
```python
    failed = db.batch_update_partial({"ok": 1, "bad": object()})
    print(failed)
```
:::


---

### `batch_delete`

```python
def batch_delete(keys: list[str]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `keys` | `list[str]` |  |

#### Returns

None


---

## Transaction Control

### `begin_transaction`

```python
def begin_transaction() -> None
```

Note:

::: warning Raises
:::

::: tip Example
```python
    db.begin_transaction()
    try:
        db.sql_insert("users", {"name": "Alice"})
        db.sql_insert("users", {"name": "Bob"})
        db.commit()
    except:
        db.rollback()
```
:::


---

### `commit`

```python
def commit() -> None
```

---

### `rollback`

```python
def rollback() -> None
```

---

### `in_transaction`

```python
def in_transaction() -> bool
```

#### Returns

**Type:** `bool`

::: tip Example
```python
    db.begin_transaction()
    print(db.in_transaction())  # True
    db.commit()
    print(db.in_transaction())  # False
```
:::


---

### `transaction`

```python
def transaction()
```

::: warning Raises
:::

::: tip Example
```python
    with db.transaction():
        db.sql_insert("users", {"name": "Alice"})
        db.sql_insert("users", {"name": "Bob"})
        # 自動的にコミット、例外時はロールバック
```
:::


---

## SQL Wrapper (CRUD)

### `sql_insert`

```python
def sql_insert(table_name: str, data: dict) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `data` | `dict` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    rowid = db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `sql_update`

```python
def sql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `data` | `dict` |  |
| `where` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `sql_delete`

```python
def sql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `where` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = db.sql_delete("users", "age < ?", (18,))
```
:::


---

### `upsert`

```python
def upsert(table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | Any` |  |
| `conflict_columns` | `list[str] | None` |  |

#### Returns

**Type:** `int | None`

::: tip Example
```python
    # テーブル指定（標準）
    db.upsert("users", {"id": 1, "name": "Alice", "age": 25})
    # キー/値指定 (v2互換)
    db.upsert("user:1", {"name": "Nana"})
```
:::


---

## Query

### `query`

```python
def query(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | None` |  |
| `columns` | `list[str] | None` |  |
| `where` | `str | None` |  |
| `parameters` | `tuple | None` |  |
| `order_by` | `str | None` |  |
| `limit` | `int | None` |  |
| `strict_sql_validation` | `bool | None` |  |
| `allowed_sql_functions` | `list[str] | None` |  |
| `forbidden_sql_functions` | `list[str] | None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    # デフォルトテーブルから全データ取得
    results = db.query()
```

```python
    # 条件付き検索
    results = db.query(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10
    )
```
:::


---

### `count`

```python
def count(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | None` |  |
| `where` | `str | None` |  |
| `parameters` | `tuple | None` |  |
| `strict_sql_validation` | `bool | None` |  |
| `allowed_sql_functions` | `list[str] | None` |  |
| `forbidden_sql_functions` | `list[str] | None` |  |
| `override_allowed` | `bool` |  |

::: tip Example
```python
    total = db.count("users")
    adults = db.count("users", "age >= ?", (18,))
```
:::


---

### `exists`

```python
def exists(table_name: str, where: str, parameters: tuple | None = None) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `where` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    if db.exists("users", "email = ?", ("alice@example.com",)):
        print("User exists")
```
:::


---

### `query_with_pagination`

```python
def query_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | None` |  |
| `columns` | `list[str] | None` |  |
| `where` | `str | None` |  |
| `parameters` | `tuple | None` |  |
| `order_by` | `str | None` |  |
| `limit` | `int | None` |  |
| `offset` | `int | None` |  |
| `group_by` | `str | None` |  |
| `strict_sql_validation` | `bool | None` |  |
| `allowed_sql_functions` | `list[str] | None` |  |
| `forbidden_sql_functions` | `list[str] | None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    # ページネーション
    page2 = db.query_with_pagination("users",
        limit=10, offset=10, order_by="id ASC")
```

```python
    # グループ集計
    stats = db.query_with_pagination("orders",
        columns=["user_id", "COUNT(*) as order_count"],
        group_by="user_id"
    )
```
:::


---

## Direct SQL Execution

### `execute`

```python
def execute(sql: str, parameters: tuple | None = None) -> apsw.Cursor
```

.. warning::
    キャッシュを更新するには `refresh()` を呼び出してください。

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `apsw.Cursor`

::: warning Raises
:::

::: tip Example
```python
    cursor = db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
    for row in cursor:
        print(row)
```

```python
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
    db.refresh("key")  # キャッシュを更新
```
:::


---

### `execute_many`

```python
def execute_many(sql: str, parameters_list: list[tuple]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters_list` | `list[tuple]` |  |

::: tip Example
```python
    db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `fetch_one`

```python
def fetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `tuple | None`

::: tip Example
```python
    row = db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
    print(row[0])
```
:::


---

### `fetch_all`

```python
def fetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple | None` |  |

#### Returns

**Type:** `list[tuple]`

::: tip Example
```python
    rows = db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
    for key, value in rows:
        print(key, value)
```
:::


---

## Schema Management

### `create_table`

```python
def create_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `columns` | `dict` |  |
| `if_not_exists` | `bool` |  |
| `primary_key` | `str | None` |  |

::: tip Example
```python
    db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE",
        "age": "INTEGER"
    })
    db.create_table("posts", {
        "id": "INTEGER",
        "title": "TEXT",
        "content": "TEXT"
    }, primary_key="id")
```
:::


---

### `create_index`

```python
def create_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `index_name` | `str` |  |
| `table_name` | `str` |  |
| `columns` | `list[str]` |  |
| `unique` | `bool` |  |
| `if_not_exists` | `bool` |  |

::: tip Example
```python
    db.create_index("idx_users_email", "users", ["email"], unique=True)
    db.create_index("idx_posts_user", "posts", ["user_id", "created_at"])
```
:::


---

### `table_exists`

```python
def table_exists(table_name: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    if db.table_exists("users"):
        print("users table exists")
```
:::


---

### `list_tables`

```python
def list_tables() -> list[str]
```

#### Returns

**Type:** `list[str]`

::: tip Example
```python
    tables = db.list_tables()
    print(tables)  # ['data', 'users', 'posts']
```
:::


---

### `drop_table`

```python
def drop_table(table_name: str, if_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `if_exists` | `bool` |  |

::: tip Example
```python
    db.drop_table("old_table")
    db.drop_table("temp", if_exists=True)
```
:::


---

### `drop_index`

```python
def drop_index(index_name: str, if_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `index_name` | `str` |  |
| `if_exists` | `bool` |  |

::: tip Example
```python
    db.drop_index("idx_users_email")
```
:::


---

### `alter_table_add_column`

```python
def alter_table_add_column(table_name: str, column_name: str, column_type: str, default: Any = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `column_name` | `str` |  |
| `column_type` | `str` |  |

::: tip Example
```python
    db.alter_table_add_column("users", "phone", "TEXT")
    db.alter_table_add_column("users", "status", "TEXT", default="'active'")
```
:::


---

### `get_table_schema`

```python
def get_table_schema(table_name: str | None = None) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | None` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    schema = db.get_table_schema("users")
    for col in schema:
        print(f"{col['name']}: {col['type']}")
```
:::


---

### `list_indexes`

```python
def list_indexes(table_name: str | None = None) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str | None` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    indexes = db.list_indexes("users")
    for idx in indexes:
        print(f"{idx['name']}: {idx['columns']}")
```
:::


---

## Utility Functions

### `vacuum`

```python
def vacuum() -> None
```

::: tip Example
```python
    db.vacuum()
```
:::


---

### `get_db_size`

```python
def get_db_size() -> int
```

#### Returns

**Type:** `int`

::: tip Example
```python
    size = db.get_db_size()
    print(f"DB size: {size / 1024 / 1024:.2f} MB")
```
:::


---

### `get_last_insert_rowid`

```python
def get_last_insert_rowid() -> int
```

#### Returns

**Type:** `int`

::: tip Example
```python
    db.sql_insert("users", {"name": "Alice"})
    rowid = db.get_last_insert_rowid()
```
:::


---

### `pragma`

```python
def pragma(pragma_name: str, value: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `pragma_name` | `str` |  |

#### Returns

::: tip Example
```python
    # 取得
    mode = db.pragma("journal_mode")
```

```python
    # 設定
    db.pragma("foreign_keys", 1)
```
:::


---

## Backup & Restore

### `backup`

```python
def backup(dest_path: str, *, verify: bool = True, flush: bool = True, allow_incomplete: bool = False) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `dest_path` | `str` |  |
| `verify` | `bool` | 作成したバックアップに ``PRAGMA integrity_check`` を実行する |
| `flush` | `bool` |  |
| `allow_incomplete` | `bool` |  |



---

### `restore`

```python
def restore(src_path: str) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `src_path` | `str` |  |



---

## Pydantic Support

### `set_model`

```python
def set_model(key: str, model: Any) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

::: tip Example
```python
    from pydantic import BaseModel
    class User(BaseModel):
        name: str
        age: int
    user = User(name="Nana", age=20)
    db.set_model("user", user)
```
:::


---

### `get_model`

```python
def get_model(key: str, model_class: type | None = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |
| `model_class` | `type | None` |  |

#### Returns

::: tip Example
```python
    user = db.get_model("user", User)
    print(user.name)  # "Nana"
```
:::


---

## Other Methods

### `add_hook`

```python
def add_hook(hook: NanaHook) -> None
```

[v1.5.0 Feature] Add a hook/constraint to intercept read, write, and delete operations.

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `hook` | `NanaHook` | Instantiated hook (e.g., CheckHook, UniqueHook, PydanticHook). |



---

### `iter_items`

```python
def iter_items(batch_size: int = 1000) -> Iterator[tuple[str, Any]]
```

Yield persisted KVS pairs in key order using bounded keyset pages.

Flushes write-back data first and rejects unresolved failed writes.
Applies decryption and read hooks without filling the cache. No cursor
or lock survives a yield. Concurrent changes may affect later pages;
use a verified backup when a stable export snapshot is required.


---

### `get_dlq_summary`

```python
def get_dlq_summary() -> list[dict[str, Any]]
```

Return failure codes and timestamps, excluding payloads and error text.


---

### `get_status`

```python
def get_status() -> dict[str, Any]
```

Return a payload-free engine-wide snapshot (shared by table children).

Immediate mode has no write-back queue; flush timestamps are None.
This is diagnostic information, not proof that a transaction committed.


---

### `export_table_to_dict`

```python
def export_table_to_dict(table_name: str) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    all_users = db.export_table_to_dict("users")
```
:::


---

### `import_from_dict_list`

```python
def import_from_dict_list(table_name: str, data_list: list[dict]) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `data_list` | `list[dict]` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    users = [
        {"name": "Alice", "age": 25},
        {"name": "Bob", "age": 30}
    ]
    count = db.import_from_dict_list("users", users)
```
:::


---

### `get_by_path`

```python
def get_by_path(key: str, path: str)
```

:param key:
:param path:
:return:

::: warning Raises
:::

::: tip Example
```python
    # 例: JSON列から特定のフィールドを取得
    db.get_by_path("Alice", "$.age")
    db.get_by_path("Bob", "$.score")
```
:::


---

### `create_json_index`

```python
def create_json_index(path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

Index a JSON field. Include its type to cover searches with ambiguous SQLite scalar values.


---

### `find_by`

```python
def find_by(path: str, value: str | int | float | None, *, limit: int = 100) -> list[str]
```

Find keys by scalar JSON value in key order.

Booleans match only JSON booleans. Integer and real values compare numerically.
None matches JSON null and missing paths. Non-finite filters are rejected.
Reads SQLite rows visible to this connection.
Call flush(wait=True, check_errors=True) first to include buffered writes.


---

### `popitem`

```python
def popitem()
```

D.popitem() -> (k, v), remove and return some (key, value) pair
as a 2-tuple; but raise KeyError if D is empty.


---

