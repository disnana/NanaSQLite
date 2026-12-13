---
outline: [2, 3]
---

# Asynchronous API Reference

Reference for the asynchronous AsyncNanaSQLite class.

## AsyncNanaSQLite

```python
class AsyncNanaSQLite(db_path: str, table: str = 'data', bulk_load: bool = False, optimize: bool = True, cache_size_mb: int = 64, max_workers: int = 5, strict_sql_validation: bool = True, validator: Any | None = None, coerce: bool = False, v2_mode: bool = False, v2_config: V2Config | None = None, *, json_backend: Literal['auto', 'json', 'orjson'] = 'auto', **kwargs: Any) -> None
```

Initializes the AsyncNanaSQLite interface.

Pass `json_backend` by keyword. Other options listed below that do not appear in the signature, such as `lock_timeout`, are accepted as keywords through `**kwargs`.

**Parameters:**

- `db_path` (str): Path to the SQLite database file.
- `table` (str, optional): Table name to use for storage. Defaults to `"data"`.
- `json_backend` (keyword-only, 1.8.0rc1) — `"auto"` (default) uses `orjson` if importable, otherwise standard `json`. Set `"json"` or `"orjson"` to require a specific backend.
- `max_workers` (int, optional): Maximum number of threads in the thread pool. Defaults to `5`.
  - Increase this for high-concurrency read workloads.
- `read_pool_size` (int, optional): Size of the dedicated read-only connection pool. Defaults to `0` (disabled).
  - Snapshot reads use the main connection in a single worker even when a pool is configured.
- `lock_timeout` (float | None, optional): Maximum number of seconds to wait for the internal lock. If the lock cannot be acquired within this time, `NanaSQLiteLockError` is raised. `None` (default) waits indefinitely. Sub-tables inherit the parent setting.
- `strict_sql_validation`, `allowed_sql_functions`, etc.: Same security parameters as `NanaSQLite`.
- `validator` (dict | Schema | None, optional): A validkit-py validation schema. Behaves identically to the `validator` parameter of `NanaSQLite`. Validates values on every write and raises `NanaSQLiteValidationError` on schema violations. Requires `pip install nanasqlite[validation]`. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, the coerced/converted value returned by validkit-py is stored instead of the original. **Important**: Field validators in the schema must also have `.coerce()` (e.g., `v.int().coerce()`) for type conversion to occur. Only has effect when `validator` is also set. Defaults to `False`. (v1.3.4b2+)

---

## Constructor

### `json_backend`

```python
db.json_backend
```

**Read-only, 1.8.0rc1.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

---

## Core Methods

### `close`

```python
async def close() -> None
```

Drain accepted work and close; caller cancellation is shielded.


---

### `table`

```python
async def table(table_name: str, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis) -> AsyncNanaSQLite
```

Asynchronously creates a new `AsyncNanaSQLite` instance for a sub-table.
Shares the thread pool and connection with the parent.

**Parameters:**
- `table_name` (str): The name of the sub-table.
- `validator` (dict | Schema | None, optional): A validkit-py schema for this sub-table. When omitted, the parent's schema is inherited automatically. Pass `None` explicitly to disable validation for this sub-table. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, enables auto-conversion for this sub-table. When omitted, the parent's `coerce` setting is inherited automatically. (v1.3.4b2+)
- `warn_duplicate_table_instance` (bool | None, optional): Warns when another live `table()` instance targets the same database and table. Pass `False` when intentional. (v1.5.8+)

**Cache consistency note:** Multiple live instances for the same sub-table keep independent caches and may observe stale values. Reuse one table instance when possible.


---

## Dictionary Interface

### `get`

```python
async def get(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    user = await db.aget("user")
    config = await db.aget("config", {})
```
:::


---

### `keys`

```python
async def keys() -> list[str]
```

#### Returns

**Type:** `list[str]`

::: tip Example
```python
    keys = await db.akeys()
```
:::


---

### `values`

```python
async def values() -> list[Any]
```

#### Returns

**Type:** `list[Any]`

::: tip Example
```python
    values = await db.avalues()
```
:::


---

### `items`

```python
async def items() -> list[tuple[str, Any]]
```

#### Returns

**Type:** `list[tuple[str, Any]]`

::: tip Example
```python
    items = await db.aitems()
```
:::


---

### `to_dict`

```python
async def to_dict() -> dict
```

#### Returns

**Type:** `dict`

::: tip Example
```python
    data = await db.to_dict()
```
:::


---

### `copy`

```python
async def copy() -> dict
```

#### Returns

**Type:** `dict`

::: tip Example
```python
    data_copy = await db.copy()
```
:::


---

### `clear_cache`

```python
async def clear_cache() -> None
```




---

## Data Management

### `aflush`

```python
async def aflush(wait: bool = False, *, check_errors: bool = False) -> None
```

::: tip Example
```python
    await db.aflush(wait=True)
```
:::


---

### `flush`

```python
async def flush(wait: bool = False, *, check_errors: bool = False) -> None
```

::: tip Example
```python
    await db.aflush(wait=True)
```
:::


---

### `aget_dlq`

```python
async def aget_dlq() -> list[dict[str, Any]]
```

::: tip Example
```python
    failed = await db.aget_dlq()
```
:::


---

### `get_dlq`

```python
async def get_dlq() -> list[dict[str, Any]]
```

::: tip Example
```python
    failed = await db.aget_dlq()
```
:::


---

### `aretry_dlq`

```python
async def aretry_dlq() -> None
```

::: tip Example
```python
    await db.aretry_dlq()
```
:::


---

### `retry_dlq`

```python
async def retry_dlq() -> None
```

::: tip Example
```python
    await db.aretry_dlq()
```
:::


---

### `aclear_dlq`

```python
async def aclear_dlq() -> None
```

::: tip Example
```python
    await db.aclear_dlq()
```
:::


---

### `clear_dlq`

```python
async def clear_dlq() -> None
```

::: tip Example
```python
    await db.aclear_dlq()
```
:::


---

### `aget_v2_metrics`

```python
async def aget_v2_metrics() -> dict[str, Any]
```

::: tip Example
```python
    metrics = await db.aget_v2_metrics()
    print(metrics["flush_count"])
```
:::


---

### `get_v2_metrics`

```python
async def get_v2_metrics() -> dict[str, Any]
```

::: tip Example
```python
    metrics = await db.aget_v2_metrics()
    print(metrics["flush_count"])
```
:::


---

### `load_all`

```python
async def load_all() -> None
```

::: tip Example
```python
    await db.load_all()
```
:::


---

### `refresh`

```python
async def refresh(key: str | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str \| None` |  |

::: tip Example
```python
    await db.refresh("user")
    await db.refresh()
```
:::


---

### `is_cached`

```python
async def is_cached(key: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    cached = await db.is_cached("user")
```
:::


---

### `batch_update`

```python
async def batch_update(mapping: dict[str, Any]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |

::: tip Example
```python
    await db.batch_update({
        "key1": "value1",
        "key2": "value2",
        "key3": {"nested": "data"}
    })
```
:::


---

### `batch_update_partial`

```python
async def batch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |



---

### `aincrement`

```python
async def aincrement(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically increment a numeric value or top-level numeric dict field.


---

### `increment`

```python
async def increment(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically increment a numeric value or top-level numeric dict field.


---

### `apatch`

```python
async def apatch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Atomically apply a shallow dictionary merge and return the stored value.


---

### `patch`

```python
async def patch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Atomically apply a shallow dictionary merge and return the stored value.


---

### `batch_delete`

```python
async def batch_delete(keys: list[str]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `keys` | `list[str]` |  |

::: tip Example
```python
    await db.batch_delete(["key1", "key2", "key3"])
```
:::


---

### `get_fresh`

```python
async def get_fresh(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    value = await db.get_fresh("key")
```
:::


---

### `abatch_get`

```python
async def abatch_get(keys: list[str]) -> dict[str, Any]
```

Reads cached entries first and fetches missing keys in batches. A single call can see values from different points in time.


---

### `abatch_get_snapshot`

```python
async def abatch_get_snapshot(keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc1 (release candidate).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.


---

### `abatch_contains_snapshot`

```python
async def abatch_contains_snapshot(keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc1 (release candidate).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = await db.abatch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.


---

## Transaction Control

### `begin_transaction`

```python
async def begin_transaction() -> None
```

::: tip Example
```python
    await db.begin_transaction()
    try:
        await db.sql_insert("users", {"name": "Alice"})
        await db.sql_insert("users", {"name": "Bob"})
        await db.commit()
    except:
        await db.rollback()
```
:::


---

### `commit`

```python
async def commit() -> None
```

::: tip Example
```python
    await db.commit()
```
:::


---

### `rollback`

```python
async def rollback() -> None
```

::: tip Example
```python
    await db.rollback()
```
:::


---

### `in_transaction`

```python
async def in_transaction() -> bool
```

#### Returns

**Type:** `bool`

::: tip Example
```python
    status = await db.in_transaction()
    print(f"In transaction: {status}")
```
:::


---

### `transaction`

```python
def transaction()
```

::: tip Example
```python
    async with db.transaction():
        await db.sql_insert("users", {"name": "Alice"})
        await db.sql_insert("users", {"name": "Bob"})
```
:::


---

## SQL Wrapper (CRUD)

### `upsert`

```python
async def upsert(table_name: str | None = None, data: dict[str, Any] | Any | None = None, *, conflict_columns: list[str] | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `data` | `dict[str, Any] \| Any \| None` |  |
| `conflict_columns` | `list[str] \| None` |  |

::: tip Example
```python
    await db.aupsert("users", {"id": 1, "name": "Alice"})
    await db.aupsert("user:1", {"name": "Nana"})
```
:::


---

### `sql_insert`

```python
async def sql_insert(table_name: str, data: dict) -> int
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
    rowid = await db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `sql_update`

```python
async def sql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `data` | `dict` |  |
| `where` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `sql_delete`

```python
async def sql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `where` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.sql_delete("users", "age < ?", (18,))
```
:::


---

## Query

### `query`

```python
async def query(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `columns` | `list[str] \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `order_by` | `str \| None` |  |
| `limit` | `int \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    results = await db.query(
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

### `query_with_pagination`

```python
async def query_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `columns` | `list[str] \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `order_by` | `str \| None` |  |
| `limit` | `int \| None` |  |
| `offset` | `int \| None` |  |
| `group_by` | `str \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    results = await db.query_with_pagination(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10,
        offset=0
    )
```
:::


---

### `count`

```python
async def count(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.count("users", "age < ?", (18,))
```
:::


---

## Direct SQL Execution

### `execute`

```python
async def execute(sql: str, parameters: tuple | None = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

::: tip Example
```python
    cursor = await db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `execute_many`

```python
async def execute_many(sql: str, parameters_list: list[tuple]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters_list` | `list[tuple]` |  |

::: tip Example
```python
    await db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `fetch_one`

```python
async def fetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `tuple | None`

::: tip Example
```python
    row = await db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
```
:::


---

### `fetch_all`

```python
async def fetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `list[tuple]`

::: tip Example
```python
    rows = await db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

## Schema Management

### `create_table`

```python
async def create_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `columns` | `dict` |  |
| `if_not_exists` | `bool` |  |
| `primary_key` | `str \| None` |  |

::: tip Example
```python
    await db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE"
    })
```
:::


---

### `create_index`

```python
async def create_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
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
    await db.create_index("idx_users_email", "users", ["email"], unique=True)
```
:::


---

### `table_exists`

```python
async def table_exists(table_name: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    exists = await db.table_exists("users")
```
:::


---

### `list_tables`

```python
async def list_tables() -> list[str]
```

#### Returns

**Type:** `list[str]`

::: tip Example
```python
    tables = await db.list_tables()
```
:::


---

### `drop_table`

```python
async def drop_table(table_name: str, if_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `if_exists` | `bool` |  |

::: tip Example
```python
    await db.drop_table("old_table")
```
:::


---

### `drop_index`

```python
async def drop_index(index_name: str, if_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `index_name` | `str` |  |
| `if_exists` | `bool` |  |

::: tip Example
```python
    await db.drop_index("idx_users_email")
```
:::


---

## Utility Functions

### `vacuum`

```python
async def vacuum() -> None
```

::: tip Example
```python
    await db.vacuum()
```
:::


---

## Pydantic Support

### `set_model`

```python
async def set_model(key: str, model: Any) -> None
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
    await db.set_model("user", user)
```
:::


---

### `get_model`

```python
async def get_model(key: str, model_class: type = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |
| `model_class` | `type` |  |

#### Returns

::: tip Example
```python
    user = await db.get_model("user", User)
```
:::


---

## Other Methods

### `add_hook`

```python
async def add_hook(hook: NanaHook) -> None
```

[v1.5.0 Feature] Add a hook/constraint to intercept read, write, and delete operations.

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `hook` | `NanaHook` | Any object implementing the NanaHook protocol. |



---

### `aget_status`

```python
async def aget_status() -> dict[str, Any]
```

Return payload-free persistence diagnostics.


---

### `aget_dlq_summary`

```python
async def aget_dlq_summary() -> list[dict[str, Any]]
```

Return redacted failure codes and timestamps.


---

### `aiter_items`

```python
async def aiter_items(batch_size: int = 1000) -> AsyncIterator[tuple[str, Any]]
```

Async keyset iteration; see NanaSQLite.iter_items for consistency rules.


---

### `aget`

```python
async def aget(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    user = await db.aget("user")
    config = await db.aget("config", {})
```
:::


---

### `aset`

```python
async def aset(key: str, value: Any) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

::: tip Example
```python
    await db.aset("user", {"name": "Nana", "age": 20})
```
:::


---

### `adelete`

```python
async def adelete(key: str) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

::: warning Raises
:::

::: tip Example
```python
    await db.adelete("old_data")
```
:::


---

### `acontains`

```python
async def acontains(key: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    if await db.acontains("user"):
        print("User exists")
```
:::


---

### `contains`

```python
async def contains(key: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    if await db.acontains("user"):
        print("User exists")
```
:::


---

### `alen`

```python
async def alen() -> int
```

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.alen()
```
:::


---

### `akeys`

```python
async def akeys() -> list[str]
```

#### Returns

**Type:** `list[str]`

::: tip Example
```python
    keys = await db.akeys()
```
:::


---

### `avalues`

```python
async def avalues() -> list[Any]
```

#### Returns

**Type:** `list[Any]`

::: tip Example
```python
    values = await db.avalues()
```
:::


---

### `aitems`

```python
async def aitems() -> list[tuple[str, Any]]
```

#### Returns

**Type:** `list[tuple[str, Any]]`

::: tip Example
```python
    items = await db.aitems()
```
:::


---

### `apop`

```python
async def apop(key: str, *args) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    value = await db.apop("temp_data")
    value = await db.apop("maybe_missing", "default")
```
:::


---

### `aupdate`

```python
async def aupdate(mapping: dict | None = None, **kwargs) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict \| None` |  |

::: tip Example
```python
    await db.aupdate({"key1": "value1", "key2": "value2"})
    await db.aupdate(key3="value3", key4="value4")
```
:::


---

### `aclear`

```python
async def aclear() -> None
```

::: tip Example
```python
    await db.aclear()
```
:::


---

### `asetdefault`

```python
async def asetdefault(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    value = await db.asetdefault("config", {})
```
:::


---

### `aload_all`

```python
async def aload_all() -> None
```

::: tip Example
```python
    await db.load_all()
```
:::


---

### `arefresh`

```python
async def arefresh(key: str | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str \| None` |  |

::: tip Example
```python
    await db.refresh("user")
    await db.refresh()
```
:::


---

### `ais_cached`

```python
async def ais_cached(key: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    cached = await db.is_cached("user")
```
:::


---

### `abatch_update`

```python
async def abatch_update(mapping: dict[str, Any]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |

::: tip Example
```python
    await db.batch_update({
        "key1": "value1",
        "key2": "value2",
        "key3": {"nested": "data"}
    })
```
:::


---

### `abatch_update_partial`

```python
async def abatch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `mapping` | `dict[str, Any]` |  |



---

### `abatch_delete`

```python
async def abatch_delete(keys: list[str]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `keys` | `list[str]` |  |

::: tip Example
```python
    await db.batch_delete(["key1", "key2", "key3"])
```
:::


---

### `ato_dict`

```python
async def ato_dict() -> dict
```

#### Returns

**Type:** `dict`

::: tip Example
```python
    data = await db.to_dict()
```
:::


---

### `acopy`

```python
async def acopy() -> dict
```

#### Returns

**Type:** `dict`

::: tip Example
```python
    data_copy = await db.copy()
```
:::


---

### `aget_fresh`

```python
async def aget_fresh(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    value = await db.get_fresh("key")
```
:::


---

### `aset_model`

```python
async def aset_model(key: str, model: Any) -> None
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
    await db.set_model("user", user)
```
:::


---

### `aget_model`

```python
async def aget_model(key: str, model_class: type = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |
| `model_class` | `type` |  |

#### Returns

::: tip Example
```python
    user = await db.get_model("user", User)
```
:::


---

### `aexecute`

```python
async def aexecute(sql: str, parameters: tuple | None = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

::: tip Example
```python
    cursor = await db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `aexecute_many`

```python
async def aexecute_many(sql: str, parameters_list: list[tuple]) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters_list` | `list[tuple]` |  |

::: tip Example
```python
    await db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `afetch_one`

```python
async def afetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `tuple | None`

::: tip Example
```python
    row = await db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
```
:::


---

### `afetch_all`

```python
async def afetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `list[tuple]`

::: tip Example
```python
    rows = await db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `acreate_table`

```python
async def acreate_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `columns` | `dict` |  |
| `if_not_exists` | `bool` |  |
| `primary_key` | `str \| None` |  |

::: tip Example
```python
    await db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE"
    })
```
:::


---

### `acreate_index`

```python
async def acreate_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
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
    await db.create_index("idx_users_email", "users", ["email"], unique=True)
```
:::


---

### `create_json_index`

```python
async def create_json_index(path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

Create an opt-in JSON expression index in the executor.


---

### `find_by`

```python
async def find_by(path: str, value: str | int | float | None, *, limit: int = 100) -> list[str]
```

Find keys by scalar JSON value in committed rows.


---

### `aquery`

```python
async def aquery(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `columns` | `list[str] \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `order_by` | `str \| None` |  |
| `limit` | `int \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    results = await db.query(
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

### `aquery_with_pagination`

```python
async def aquery_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `columns` | `list[str] \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `order_by` | `str \| None` |  |
| `limit` | `int \| None` |  |
| `offset` | `int \| None` |  |
| `group_by` | `str \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `list[dict]`

::: tip Example
```python
    results = await db.query_with_pagination(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10,
        offset=0
    )
```
:::


---

### `atable_exists`

```python
async def atable_exists(table_name: str) -> bool
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |

#### Returns

**Type:** `bool`

::: tip Example
```python
    exists = await db.table_exists("users")
```
:::


---

### `alist_tables`

```python
async def alist_tables() -> list[str]
```

#### Returns

**Type:** `list[str]`

::: tip Example
```python
    tables = await db.list_tables()
```
:::


---

### `adrop_table`

```python
async def adrop_table(table_name: str, if_exists: bool = True) -> None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `if_exists` | `bool` |  |

::: tip Example
```python
    await db.drop_table("old_table")
```
:::


---

### `asql_insert`

```python
async def asql_insert(table_name: str, data: dict) -> int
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
    rowid = await db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `asql_update`

```python
async def asql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `data` | `dict` |  |
| `where` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `asql_delete`

```python
async def asql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `where` | `str` |  |
| `parameters` | `tuple \| None` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.sql_delete("users", "age < ?", (18,))
```
:::


---

### `acount`

```python
async def acount(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
| `override_allowed` | `bool` |  |

#### Returns

**Type:** `int`

::: tip Example
```python
    count = await db.count("users", "age < ?", (18,))
```
:::


---

### `avacuum`

```python
async def avacuum() -> None
```

::: tip Example
```python
    await db.vacuum()
```
:::


---

### `aclear_cache`

```python
async def aclear_cache() -> None
```




---

### `atable`

```python
async def atable(table_name: str, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis) -> AsyncNanaSQLite
```

sub1 = await db.table("users")

    users_db = await db.table("users")

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str` |  |
| `validator` | `Any \| None \| EllipsisType` |  |
| `coerce` | `bool \| EllipsisType` |  |
| `hooks` | `list[NanaHook] \| None \| EllipsisType` |  |
| `warn_duplicate_table_instance` | `bool \| EllipsisType` |  |

#### Returns

**Type:** `AsyncNanaSQLite`

::: tip Example
```python
    async with AsyncNanaSQLite("mydata.db", table="main") as db:
        users_db = await db.table("users")
        products_db = await db.table("products")
        await users_db.aset("user1", {"name": "Alice"})
        await products_db.aset("prod1", {"name": "Laptop"})
```
:::


---

### `abackup`

```python
async def abackup(target_path: str, *, verify: bool = True, flush: bool = True, allow_incomplete: bool = False) -> None
```

---

### `arestore`

```python
async def arestore(source_path: str) -> None
```

---

### `apragma`

```python
async def apragma(pragma_name: str, value: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `pragma_name` | `str` |  |



---

### `aget_table_schema`

```python
async def aget_table_schema(table_name: str | None = None) -> list[dict]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |



---

### `alist_indexes`

```python
async def alist_indexes(table_name: str | None = None) -> list[str]
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| None` |  |



---

### `aalter_table_add_column`

```python
async def aalter_table_add_column(table_name: str, column_name: str, column_type: str) -> None
```

---

### `aupsert`

```python
async def aupsert(table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `table_name` | `str \| Any` |  |
| `conflict_columns` | `list[str] \| None` |  |



---

