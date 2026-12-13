---
outline: [2, 3]
---

# Synchronous API Reference

Reference for the synchronous NanaSQLite class.

## NanaSQLite

```python
class NanaSQLite(db_path: str, table: str = 'data', bulk_load: bool = False, optimize: bool = True, cache_size_mb: int = 64, strict_sql_validation: bool = True, validator: Any | None = None, coerce: bool = False, v2_mode: bool = False, v2_config: V2Config | None = None, *, json_backend: Literal['auto', 'json', 'orjson'] = 'auto', temp_store: Literal['default', 'file', 'memory'] | None = None, ttl_scope: Literal['cache', 'database'] | None = None, **kwargs: Any)
```

Initializes the NanaSQLite database connection.

Pass `json_backend`, `temp_store` and `ttl_scope` by keyword. Options such as `cache_strategy` are accepted through `**kwargs`.

**Parameters:**

- `db_path` (str): Path to the SQLite database file.
- `table` (str, optional): Table name to use for storage. Defaults to `"data"`.
- `json_backend` (keyword-only, 1.8.0rc2) — `"auto"` (default) uses `orjson` if importable, otherwise standard `json`. Set `"json"` or `"orjson"` to require a specific backend.
- [Development only](/en/scale_options.md) — `temp_store` accepts `"default"` (SQLite build default), `"file"` or `"memory"`. The default `None` uses MEMORY on the main connection with `optimize=True` and leaves its initial setting alone with `False`. Restore configures new handles too. Invalid inputs raise `NanaSQLiteValidationError`.
- Choose `"unbounded"` (default), `"lru"` or `"ttl"` for `cache_strategy`. Set `cache_size` in entries and `cache_ttl` in seconds.
- Use `ttl_scope` with settings such as `cache_strategy="ttl", cache_ttl=60`. With `"cache"`, only the cached entry expires. With `"database"`, detection of expiry also triggers an attempt to delete the unchanged stored row. Cached misses, capacity evictions and cache clears never trigger row deletion.
- `ttl_scope=None` (default) follows the existing `cache_persistence_ttl` setting. `False` (default) means `"cache"` and `True` means `"database"`. Conflicting settings, unknown values and explicit scopes on non-TTL caches raise `NanaSQLiteValidationError`.
- Deadlines live in memory. A restart or another connection's changes can prevent deletion. A byte-identical rewrite can go undetected if SQLite records no change. For strict retention, store a deadline in a SQL column and check it on reads and deletes.
- `bulk_load` (bool, optional): If `True`, loads all data into memory at initialization. Useful for smaller datasets requiring fast read access. Defaults to `False`.
- `optimize` (bool, optional): If `True`, applies performance optimizations such as WAL mode and memory-mapped I/O. Defaults to `True`.
- `cache_size_mb` (int, optional): SQLite cache size in megabytes. Defaults to `64`.
- `strict_sql_validation` (bool, optional): If `True`, rejects queries containing unknown SQL functions to prevent potential injection vectors. Defaults to `True` (v1.2.0+).
- `allowed_sql_functions` (list[str] | None, optional): List of additional SQL functions to allow.
- `forbidden_sql_functions` (list[str] | None, optional): List of SQL functions to explicitly forbid.
- `max_clause_length` (int | None, optional): Maximum length for SQL clauses (ReDoS protection). Defaults to `1000`.
- `lock_timeout` (float | None, optional): Maximum seconds to wait for the internal lock. Raises `NanaSQLiteLockError` if the lock cannot be acquired in time. `None` (default) means wait indefinitely. (v1.3.4b1+)
- `validator` (dict | Schema | None, optional): A validkit-py validation schema (plain dict or `Schema` object). When supplied, every `__setitem__` call (`db["key"] = value`) validates the value against the schema before writing. Raises `NanaSQLiteValidationError` on schema violations. Requires `pip install nanasqlite[validation]`. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, the coerced/converted value returned by validkit-py is stored instead of the original.
  **Important**: Type coercion requires `.coerce()` to be called on each field validator in the schema (e.g., `v.int().coerce()`). Without that, values whose types don't match the schema still fail validation even when `coerce=True`. This parameter only controls whether the converted result is persisted. Only has effect when `validator` is also set. Defaults to `False`. (v1.3.4b2+)
- `memory_first` (bool, optional): Enables the CRUD-optimized memory-first mode. Loads the full KVS table into memory, serves CRUD operations from memory, and flushes changed keys through the v2 engine in the background. Requires the default unbounded cache and is single-process only. Defaults to `False`. (v1.5.7+)
- `memory_flush_interval` (float, optional): Flush interval in seconds for `memory_first=True`. Defaults to `5.0`. (v1.5.7+)

---

## Constructor

### `json_backend`

```python
db.json_backend
```

**Read-only, 1.8.0rc2.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

---

## Core Methods

### `close`

```python
def close() -> None
```

---

### `table`

```python
def table(table_name: str, cache_strategy: CacheType | Literal['unbounded', 'lru', 'ttl'] | None = None, cache_size: int | None = None, cache_ttl: float | None = None, cache_persistence_ttl: bool | None = None, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, v2_enable_metrics: bool | EllipsisType = Ellipsis, memory_first: bool | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis, *, ttl_scope: Literal['cache', 'database'] | None = None)
```

Returns a new `NanaSQLite` instance for a specific sub-table.

The child shares its parent’s connection, lock and explicit transaction. Other connections can still contend for locks.

**Parameters:**
- `table_name` (str): The name of the sub-table.
- The keyword-only `ttl_scope` inherits the parent’s scope when omitted. With a TTL parent, `db.table("events", ttl_scope="cache")` retains the child’s stored rows. `"database"` also attempts to delete expired rows. An explicit scope with a non-TTL cache raises `NanaSQLiteValidationError`.
- `cache_strategy` (CacheType | str | None, optional): Cache strategy for this table. Defaults to the parent's strategy.
- `cache_size` (int | None, optional): Cache size for this table. Defaults to the parent's size.
- `cache_ttl` (float | None, optional): Cache TTL in seconds for this table. Required when `cache_strategy` is `CacheType.TTL` and the parent is not using TTL. When omitted, inherits the parent's TTL. (v1.3.4b2+)
- The older `cache_persistence_ttl` option accepts `True` to attempt deletion of expired rows or `False` to retain them.
- `validator` (dict | Schema | None, optional): A validkit-py schema for this sub-table. When omitted, the parent's schema is inherited automatically. Pass `None` explicitly to disable validation for this sub-table. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, the coerced/converted value returned by validkit-py is stored for this sub-table. Requires `.coerce()` on the field validators in the schema to take effect. When omitted, the parent's `coerce` setting is inherited automatically. (v1.3.4b2+)
- `memory_first` inherits from the parent. Enabling it only on a child of an immediate V1 parent raises `NanaSQLiteValidationError`. Set `memory_first=True` or `v2_mode=True` on the parent to share its write-back engine.
- `warn_duplicate_table_instance` (bool | None, optional): Warns when another live `table()` instance targets the same database and table. This check runs only when creating the table instance and does not affect read/write hot paths. Pass `False` when intentional. (v1.5.8+)

**Cache consistency note:** Multiple live instances for the same sub-table keep independent caches and may observe stale values. Reuse one table instance when possible.

**Returns:**
- `NanaSQLite`: A new instance targeting the specified table.

**Example:**
```python
from validkit import v

db = NanaSQLite("app.db", validator={"name": v.str(), "age": v.int()})

# Omit validator → inherits parent schema
users_db = db.table("users")
users_db["u1"] = {"name": "Alice", "age": 30}  # OK

# Override with a table-specific schema
scores_db = db.table("scores", validator={"score": v.float()})
scores_db["s1"] = {"score": 9.5}  # OK

# validator=None → disable validation for this table
cache_db = db.table("cache", validator=None)
cache_db["k"] = {"anything": True}  # OK (no schema check)

# coerce=True → auto-convert values to the schema's expected types
coerce_db = db.table("users2", validator={"age": v.int().coerce()}, coerce=True)
coerce_db["u1"] = {"age": "30"}  # stored as {"age": 30}
```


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

Returns a list of all values. Applies `after_read` to each value. Use `db.to_dict()` or `db.copy()` to read values before that hook.


---

### `items`

```python
def items() -> list
```

Returns a list of all key-value pairs. Applies `after_read` to each value. Use `db.to_dict()` or `db.copy()` to read values before that hook.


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

### `iter_items`

```python
def iter_items(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[tuple[str, Any]]
```

Reads key-value pairs in ascending key order, one page at a time. Decodes values and applies `after_read` without filling the cache.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup.

On the development branch, pass the last processed key as `after_key` to resume strictly after it. The default `None` starts at the beginning.


---

### `iter_values`

```python
def iter_values(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[Any]
```

[Development only](/en/scale_options.md). Reads one page at a time and yields individual decoded values in key order, retaining duplicates. Applies `after_read` without filling the cache. `after_key` excludes the boundary key. Choose `iter_items` to save a resume key. V2 flushes before iteration. Later pages can see intervening changes.


---

### `iter_keys`

```python
def iter_keys(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[str]
```

Yields stored keys in ascending order using a positive integer `batch_size`. Pass the last processed key as `after_key` to resume strictly after it. Skips reading and decoding values, read hooks and cache population.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup.

```python
for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```


---

### `get_fresh`

```python
def get_fresh(key: str, default: Any = None) -> Any
```

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `key` | `str` |  |

#### Returns

::: tip Example
```python
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
    value = db.get_fresh("key")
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

**1.8.0rc2 (release candidate).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.


---

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2 (release candidate).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.


---

### `count_present`

```python
def count_present(keys: list[str], *, chunk_size: int = 900) -> int
```

Counts distinct requested strings that match a stored key at one SQLite snapshot. An empty list returns 0. Duplicates count once and a stored `None` counts as present. With `NOCASE`, `"Alice"` and `"alice"` count as two matches even if they refer to one row. Set `chunk_size` to 1–900. The connection’s variable limit can reduce the actual chunk size. Skips value decoding, result dictionary creation and cache updates. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
present = db.count_present(["job:01", "job:01", "job:02"])
```


---

### `put_if_absent`

```python
def put_if_absent(key: str, value: Any) -> bool
```

Atomically inserts a missing key in SQLite. Returns `True` on insertion and `False` for an existing key, including one storing `None`. The candidate value must be serializable even on conflict. Other constraint violations raise errors. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
created = db.put_if_absent("job:01", {"state": "ready"})
```


---

### `increment`

```python
def increment(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically increment a numeric value or a top-level numeric dict field.

Join an explicit transaction on the same connection, including a parent's.
A missing key or field raises ``KeyError`` unless ``default`` is given.
Boolean and non-finite numeric values are rejected.


---

### `patch`

```python
def patch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Apply a shallow merge, joining any explicit transaction on this connection.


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

### `get_cache_stats`

```python
def get_cache_stats() -> dict[str, Any]
```

Reports current cache occupancy for this instance. Keys, values and cumulative hit rates are excluded. The count leaves cached entries and LRU order unchanged and reads no stored SQLite rows. TTL and LRU may require scanning the cache.

- `strategy` is `"unbounded"`, `"lru"` or `"ttl"`. `capacity` is the configured entry limit, or `None` if unset.
- `entries` sums `positive_entries` (cached values including `None`) and `negative_entries` (known misses). Expired entries are excluded. In `"unbounded"` mode with `cache_size`, known misses have a separate limit.
- `ttl_seconds` gives the lifetime in seconds and `ttl_scope` is `"cache"` or `"database"`. Both are `None` outside TTL mode.


---

### `batch_update`

```python
def batch_update(mapping: dict[str, Any]) -> None
```

Validates and converts all entries first. V1 commits a standalone call in one transaction. On the [development branch](/en/scale_options.md), a batch inside `transaction()` uses a savepoint. The outer transaction commits parent and child changes. On RC2, call outside an explicit transaction. V2 and `memory_first` accept the batch for write-back together. Persistence may span multiple commits or fail later. Check the outcome with `db.flush(wait=True, check_errors=True)`.


---

### `batch_update_partial`

```python
def batch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

Processes accepted entries as a batch and returns a dictionary mapping rejected keys to validation or serialization errors. Check V2 persistence separately with `flush`.

On the [development branch](/en/scale_options.md), V1 uses a savepoint for accepted changes inside `transaction()`. Rejections alone leave the transaction active. On RC2, call outside an explicit transaction.

With TTL disabled and the built-in `UniqueHook("email", use_index=True)` as the only hook, a batch of new string keys and dictionaries with string email addresses can reuse one scan of existing values for duplicate checks. The first accepted value wins. Updates and mixed types use the ordinary checks. Use a SQL `UNIQUE` constraint to enforce uniqueness across connections.


---

### `batch_delete`

```python
def batch_delete(keys: list[str]) -> None
```

In V1 a standalone delete updates the cache after commit. On the [development branch](/en/scale_options.md), a batch inside `transaction()` uses a savepoint and the outer transaction decides when to commit. On RC2, call outside an explicit transaction. V2 schedules deletes for write-back.


---

### `find_items_by`

```python
def find_items_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

Filters plaintext JSON and reads the matching documents in one SELECT. Returns key-value pairs in ascending key order. Use `find_by` for keys alone. Encrypted stores raise `NanaSQLiteDatabaseError`.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
page = db.find_items_by("$.state", "ready", limit=25)
if page:
    more = db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```


---

## Transaction Control

### `begin_transaction`

```python
def begin_transaction() -> None
```

All tables on this connection participate. Only the opening wrapper can end it.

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

Invalidate cached reads and hook indexes on all tables sharing this connection.


---

### `in_transaction`

```python
def in_transaction() -> bool
```

Return whether any table on this connection has an explicit transaction.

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
| `parameters` | `tuple \| None` |  |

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
| `parameters` | `tuple \| None` |  |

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

Pass an existing SQL table name and a dictionary of columns. With `conflict_columns`, a conflict on that unique key updates the other supplied columns. If there are none to update, the conflict uses `DO NOTHING`. Omitting the option uses `INSERT OR REPLACE`, which can replace the row and change its ROWID.

Returns the inserted or updated ROWID before AFTER triggers, 0 for `DO NOTHING`, or `None` for tables without an accessible row ID, such as `WITHOUT ROWID`. A two-argument call with a non-`None` value that does not match an existing table and dictionary performs a KV write and returns `None`. Use `db[key] = value` for an explicit KV write.

```python
db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```


---

## Query

### `query`

```python
def query(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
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
    results = db.query()
```

```python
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
| `table_name` | `str \| None` |  |
| `where` | `str \| None` |  |
| `parameters` | `tuple \| None` |  |
| `strict_sql_validation` | `bool \| None` |  |
| `allowed_sql_functions` | `list[str] \| None` |  |
| `forbidden_sql_functions` | `list[str] \| None` |  |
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
| `parameters` | `tuple \| None` |  |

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
    page2 = db.query_with_pagination("users",
        limit=10, offset=10, order_by="id ASC")
```

```python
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

#### Parameter

| Parameter | Type | Description |
|---|---|---|
| `sql` | `str` |  |
| `parameters` | `tuple \| None` |  |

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
    db.refresh("key")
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
| `parameters` | `tuple \| None` |  |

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
| `parameters` | `tuple \| None` |  |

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
| `primary_key` | `str \| None` |  |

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
| `table_name` | `str \| None` |  |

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

Lists explicit indexes across all tables by name. Pass `table_name` to restrict the result to one table. Each dictionary contains `name` (index), `table` and `sql` (definition). SQLite’s automatic indexes are excluded.

```python
indexes = db.list_indexes("users")
```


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
    mode = db.pragma("journal_mode")
```

```python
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
| `verify` | `bool` |  |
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
| `model_class` | `type \| None` |  |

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

Insert dictionaries with the same non-empty set of columns in any order.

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
def find_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

Returns matching keys from plaintext JSON in ascending order. To read documents at the same point in time as the filter, use `find_items_by`. Call `db.flush(wait=True, check_errors=True)` first to include buffered writes.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.


---

### `popitem`

```python
def popitem()
```

D.popitem() -> (k, v), remove and return some (key, value) pair
as a 2-tuple; but raise KeyError if D is empty.


---

