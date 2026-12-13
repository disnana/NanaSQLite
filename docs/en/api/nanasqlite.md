# NanaSQLite API Reference

Methods and options for the synchronous `NanaSQLite` class.

## Class: `NanaSQLite`

```python
class NanaSQLite(MutableMapping)
```

A dictionary-like wrapper for SQLite with instant persistence and intelligent caching.
Designed for use cases where you want the simplicity of a dictionary but the persistence and querying power of SQLite.

---

## Constructor

### `__init__`

```python
def __init__(
    self,
    db_path: str,
    table: str = "data",
    bulk_load: bool = False,
    optimize: bool = True,
    cache_size_mb: int = 64,
    strict_sql_validation: bool = True,
    validator: Any | None = None,
    coerce: bool = False,
    v2_mode: bool = False,
    v2_config: V2Config | None = None,
    *,
    json_backend: Literal["auto", "json", "orjson"] = "auto",
    temp_store: Literal["default", "file", "memory"] | None = None,
    ttl_scope: Literal["cache", "database"] | None = None,
    **kwargs: Any,
)
```

Initializes the NanaSQLite database connection.

Pass `json_backend`, `temp_store` and `ttl_scope` by keyword. Options such as `cache_strategy` are accepted through `**kwargs`.

**Parameters:**

- `db_path` (str): Path to the SQLite database file.
- `table` (str, optional): Table name to use for storage. Defaults to `"data"`.
- `json_backend` (keyword-only, 1.8.0rc2) — `"auto"` (default) uses `orjson` if importable, otherwise standard `json`. Set `"json"` or `"orjson"` to require a specific backend.
- [Development only](../../site/en/scale_options.md) — `temp_store` accepts `"default"` (SQLite build default), `"file"` or `"memory"`. The default `None` uses MEMORY on the main connection with `optimize=True` and leaves its initial setting alone with `False`. Restore configures new handles too. Invalid inputs raise `NanaSQLiteValidationError`.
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

### `json_backend`

```python
db.json_backend
```

**Read-only, 1.8.0rc2.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](../../site/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

---

## Core Methods

### `close`

```python
def close(self) -> None
```

Closes the database connection.

**Raises:**
- `NanaSQLiteTransactionError`: If called while a transaction is in progress.

**Note:** If the instance was created via `.table()`, only the original connection owner will close the database.

### `table`

```python
def table(
    self,
    table_name: str,
    cache_strategy: CacheType | Literal["unbounded", "lru", "ttl"] | None = None,
    cache_size: int | None = None,
    cache_ttl: float | None = None,
    cache_persistence_ttl: bool | None = None,
    validator: Any | None = ...,
    coerce: bool = ...,
    hooks: list[NanaHook] | None = ...,
    v2_enable_metrics: bool = ...,
    memory_first: bool = ...,
    warn_duplicate_table_instance: bool = ...,
    *,
    ttl_scope: Literal["cache", "database"] | None = None,
) -> NanaSQLite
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

NanaSQLite implements the `MutableMapping` interface, so it behaves like a standard Python `dict`.

### `__getitem__`
```python
db["key"]
```
Gets a value. Uses lazy loading (reads from DB if not in memory). Raises `KeyError` if missing.

### `__setitem__`
```python
db["key"] = value
```
Sets a value. Immediately persists to SQLite and updates the in-memory cache.

### `__delitem__`
```python
del db["key"]
```
Deletes a key from both memory and SQLite. Raises `KeyError` if missing.

### `__contains__`
```python
"key" in db
```
Checks existence. Uses an optimized `SELECT 1` query if the key is not in memory.

### `__len__`
```python
len(db)
```
Returns the total number of keys in the database.

### `get`
```python
def get(self, key: str, default: Any = None) -> Any
```
Returns the value for `key` if it exists, else `default`.

### `setdefault`
```python
def setdefault(self, key: str, default: Any = None) -> Any
```
If `key` is in the database, returns its value. If not, inserts `key` with a value of `default` and returns `default`.

### `pop`
```python
def pop(self, key: str, *args) -> Any
```
Removes `key` and returns its value. If `key` is not found, returns `default` if provided, otherwise raises `KeyError`.

### `update`
```python
def update(self, mapping: dict = None, **kwargs) -> None
```
Updates the database with keys and values from `mapping` or keywords. For bulk updates, consider using `batch_update()` for better performance.

### `clear`
```python
def clear(self) -> None
```
Removes all items from the database (truncates the table) and clears the memory cache.

### `keys`
```python
def keys(self) -> list[str]
```
Returns a list of all keys in the database.

### `values`

```python
def values(self) -> list[Any]
```

Returns a list of all values. Applies `after_read` to each value. Use `db.to_dict()` or `db.copy()` to read values before that hook.

### `items`

```python
def items(self) -> list[tuple[str, Any]]
```

Returns a list of all key-value pairs. Applies `after_read` to each value. Use `db.to_dict()` or `db.copy()` to read values before that hook.

### `to_dict`

```python
def to_dict(self) -> dict
```

Returns the whole table as a dictionary before applying `after_read`.

### `copy`
```python
def copy(self) -> dict
```
Returns a shallow copy of the database as a dictionary (alias for `to_dict()`).

---

## Data Management

### `load_all`

```python
def load_all(self) -> None
```

Loads all data from the database into the memory cache. Subsequent reads will be memory-only (fast).

### `refresh`

```python
def refresh(self, key: str | None = None) -> None
```

Refreshes one key. In `memory_first` mode this flushes pending writes before reloading that key. Omit `key` to clear the cache.

### `get_fresh`

```python
def get_fresh(self, key: str, default: Any = None) -> Any
```

Accesses the database directly to get the latest value, bypassing the cache, and then updates the cache.

### `batch_get`

```python
def batch_get(self, keys: list[str]) -> dict[str, Any]
```

Reads cached entries first and fetches missing keys in batches. A single call can see values from different points in time.

### `batch_get_snapshot`

```python
def batch_get_snapshot(self, keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2 (release candidate).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2 (release candidate).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.

### `put_if_absent`

```python
def put_if_absent(self, key: str, value: Any) -> bool
```

Atomically inserts a missing key in SQLite. Returns `True` on insertion and `False` for an existing key, including one storing `None`. The candidate value must be serializable even on conflict. Other constraint violations raise errors. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
created = db.put_if_absent("job:01", {"state": "ready"})
```

### `count_present`

```python
def count_present(self, keys: list[str], *, chunk_size: int = 900) -> int
```

Counts distinct requested strings that match a stored key at one SQLite snapshot. An empty list returns 0. Duplicates count once and a stored `None` counts as present. With `NOCASE`, `"Alice"` and `"alice"` count as two matches even if they refer to one row. Set `chunk_size` to 1–900. The connection’s variable limit can reduce the actual chunk size. Skips value decoding, result dictionary creation and cache updates. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
present = db.count_present(["job:01", "job:01", "job:02"])
```

### `find_items_by`

```python
def find_items_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

Filters plaintext JSON and reads the matching documents in one SELECT. Returns key-value pairs in ascending key order. Use `find_by` for keys alone. Encrypted stores raise `NanaSQLiteDatabaseError`.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
page = db.find_items_by("$.state", "ready", limit=25)
if page:
    more = db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```

### `find_by`

```python
def find_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

Returns matching keys from plaintext JSON in ascending order. To read documents at the same point in time as the filter, use `find_items_by`. Call `db.flush(wait=True, check_errors=True)` first to include buffered writes.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.

### `create_json_index`

```python
def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

Creates an expression index for a plaintext JSON path such as `"$.state"` and returns its name. `order_by_key=True` includes the key for ordering. `include_type=True` also indexes the JSON type. For frequently used paths, weigh read latency against the space and write cost of the index.

### `iter_keys`

```python
def iter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[str]
```

Yields stored keys in ascending order using a positive integer `batch_size`. Pass the last processed key as `after_key` to resume strictly after it. Skips reading and decoding values, read hooks and cache population.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup.

```python
for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```

### `iter_items`

```python
def iter_items(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[tuple[str, Any]]
```

Reads key-value pairs in ascending key order, one page at a time. Decodes values and applies `after_read` without filling the cache.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup.

On the development branch, pass the last processed key as `after_key` to resume strictly after it. The default `None` starts at the beginning.

### `iter_values`

```python
def iter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[Any]
```

[Development only](../../site/en/scale_options.md). Reads one page at a time and yields individual decoded values in key order, retaining duplicates. Applies `after_read` without filling the cache. `after_key` excludes the boundary key. Choose `iter_items` to save a resume key. V2 flushes before iteration. Later pages can see intervening changes.

### `get_cache_stats`

```python
def get_cache_stats(self) -> dict[str, Any]
```

Reports current cache occupancy for this instance. Keys, values and cumulative hit rates are excluded. The count leaves cached entries and LRU order unchanged and reads no stored SQLite rows. TTL and LRU may require scanning the cache.

- `strategy` is `"unbounded"`, `"lru"` or `"ttl"`. `capacity` is the configured entry limit, or `None` if unset.
- `entries` sums `positive_entries` (cached values including `None`) and `negative_entries` (known misses). Expired entries are excluded. In `"unbounded"` mode with `cache_size`, known misses have a separate limit.
- `ttl_seconds` gives the lifetime in seconds and `ttl_scope` is `"cache"` or `"database"`. Both are `None` outside TTL mode.

### `batch_update`

```python
def batch_update(self, mapping: dict[str, Any]) -> None
```

Validates and converts all entries first. V1 commits a standalone call in one transaction. On the [development branch](../../site/en/scale_options.md), a batch inside `transaction()` uses a savepoint. The outer transaction commits parent and child changes. On RC2, call outside an explicit transaction. V2 and `memory_first` accept the batch for write-back together. Persistence may span multiple commits or fail later. Check the outcome with `db.flush(wait=True, check_errors=True)`.

### `batch_update_partial`

```python
def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```

Processes accepted entries as a batch and returns a dictionary mapping rejected keys to validation or serialization errors. Check V2 persistence separately with `flush`.

On the [development branch](../../site/en/scale_options.md), V1 uses a savepoint for accepted changes inside `transaction()`. Rejections alone leave the transaction active. On RC2, call outside an explicit transaction.

With TTL disabled and the built-in `UniqueHook("email", use_index=True)` as the only hook, a batch of new string keys and dictionaries with string email addresses can reuse one scan of existing values for duplicate checks. The first accepted value wins. Updates and mixed types use the ordinary checks. Use a SQL `UNIQUE` constraint to enforce uniqueness across connections.

### `flush`

```python
def flush(self, wait: bool = False, *, check_errors: bool = False) -> None
```

Requests V2 write-back. Before shutdown, set `wait=True, check_errors=True` to wait for completion and detect unresolved failures.

### `batch_delete`

```python
def batch_delete(self, keys: list[str]) -> None
```

In V1 a standalone delete updates the cache after commit. On the [development branch](../../site/en/scale_options.md), a batch inside `transaction()` uses a savepoint and the outer transaction decides when to commit. On RC2, call outside an explicit transaction. V2 schedules deletes for write-back.

### `is_cached`

```python
def is_cached(self, key: str) -> bool
```

Checks if a key is currently loaded in the memory cache.

---

## Transaction Control

### `begin_transaction`

```python
def begin_transaction(self) -> None
```

Starts a V1 `BEGIN IMMEDIATE` transaction shared by all tables on this connection, including children and grandchildren. Nested starts, ending the transaction on another wrapper and starting one in V2 raise `NanaSQLiteTransactionError`.

### `commit`

```python
def commit(self) -> None
```

Commits on the wrapper that opened the transaction. After a manual commit error check `in_transaction()`. If the transaction remains open, retry or roll back.

### `rollback`

```python
def rollback(self) -> None
```

Rolls back and invalidates cached values, cached misses and hook indexes for all tables on the same connection.

### `in_transaction`

```python
def in_transaction(self) -> bool
```

Returns `True` during an explicit transaction on any table sharing this connection.

### `transaction`

```python
def transaction(self)
```

Commits on normal exit and rolls back on exception. Also attempts rollback if a failed commit leaves the transaction open.

```python
with db.transaction():
    db["a"] = 1
    db["b"] = 2
```

---

## SQL Wrappers (CRUD)

Helper methods for executing common SQL operations safely without writing raw SQL.

### `sql_insert`

```python
def sql_insert(self, table_name: str, data: dict) -> int
```
Inserts a new row into the specified table.
**Returns:** The `ROWID` of the inserted row.

### `sql_update`

```python
def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple = None) -> int
```
Updates rows matching the `where` clause.
**Returns:** The number of affected rows.

### `sql_delete`

```python
def sql_delete(self, table_name: str, where: str, parameters: tuple = None) -> int
```
Deletes rows matching the `where` clause.
**Returns:** The number of affected rows.

### `upsert`

```python
def upsert(self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

Pass an existing SQL table name and a dictionary of columns. With `conflict_columns`, a conflict on that unique key updates the other supplied columns. If there are none to update, the conflict uses `DO NOTHING`. Omitting the option uses `INSERT OR REPLACE`, which can replace the row and change its ROWID.

Returns the inserted or updated ROWID before AFTER triggers, 0 for `DO NOTHING`, or `None` for tables without an accessible row ID, such as `WITHOUT ROWID`. A two-argument call with a non-`None` value that does not match an existing table and dictionary performs a KV write and returns `None`. Use `db[key] = value` for an explicit KV write.

```python
db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```

---

## Querying

### `query`

```python
def query(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

Returns a list of row dictionaries for the specified table or the current table by default. Supply the condition in `where` without the `WHERE` keyword and bind its placeholders with the `parameters` tuple.

Uses SQLite result metadata to name columns and keeps generated columns in position. Use `AS` to choose a stable output name.

### `query_with_pagination`

```python
def query_with_pagination(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    offset: int | None = None, group_by: str | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

Adds `offset` and `group_by` to `query`. An `offset` without `limit` skips that many rows and returns all remaining rows. Use `order_by` with a unique tie-breaker for deterministic pages.

### `count`

```python
def count(
    self, table_name: str | None = None, where: str | None = None, parameters: tuple | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> int
```

Counts rows matching the filter. Use `count_present` to count stored keys from an input list.

### `exists`

```python
def exists(self, table_name: str, where: str, parameters: tuple = None) -> bool
```
Checks efficiently if any row matches the criteria (uses `SELECT 1 ... LIMIT 1`).

---

## Direct SQL Execution

### `execute`

```python
def execute(self, sql: str, parameters: tuple | None = None) -> apsw.Cursor
```
Executes a raw SQL statement.
**Returns:** `apsw.Cursor` object.

### `execute_many`

```python
def execute_many(self, sql: str, parameters_list: list[tuple]) -> None
```
Executes the same SQL statement multiple times with different parameters (bulk execution).

### `fetch_one`

```python
def fetch_one(self, sql: str, parameters: tuple = None) -> tuple | None
```
Executes SQL and returns the first row (or `None`).

### `fetch_all`

```python
def fetch_all(self, sql: str, parameters: tuple = None) -> list[tuple]
```
Executes SQL and returns all rows.

---

## Schema Management

### `create_table`

```python
def create_table(self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str = None) -> None
```
Creates a new table.
**Example:** `db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")`

### `create_index`

```python
def create_index(self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```
Creates an index on a table.

### `alter_table_add_column`

```python
def alter_table_add_column(self, table_name: str, column_name: str, column_type: str, default: Any = None) -> None
```
Adds a column to an existing table.

### `drop_table`

```python
def drop_table(self, table_name: str, if_exists: bool = True) -> None
```
Drops (deletes) a table.

### `drop_index`

```python
def drop_index(self, index_name: str, if_exists: bool = True) -> None
```
Drops an index.

### `list_tables`

```python
def list_tables(self) -> list[str]
```
Returns a list of all tables in the database.

### `list_indexes`

```python
def list_indexes(self, table_name: str | None = None) -> list[dict]
```

Lists explicit indexes across all tables by name. Pass `table_name` to restrict the result to one table. Each dictionary contains `name` (index), `table` and `sql` (definition). SQLite’s automatic indexes are excluded.

```python
indexes = db.list_indexes("users")
```

### `get_table_schema`

```python
def get_table_schema(self, table_name: str | None = None) -> list[dict]
```

Returns `PRAGMA table_info` column details for the specified table or the current table by default. Use `PRAGMA table_xinfo` for metadata including generated columns.

### `table_exists`

```python
def table_exists(self, table_name: str) -> bool
```
Checks if a table exists.

---

## Utility Functions

### `export_table_to_dict`

```python
def export_table_to_dict(self, table_name: str) -> list[dict]
```

Returns a list of all row dictionaries, including generated columns. Omit generated columns when reimporting rows because SQLite computes them.

### `import_from_dict_list`

```python
def import_from_dict_list(self, table_name: str, data_list: list[dict]) -> int
```

Returns the number of inserted rows, or 0 for an empty list. Each row must have the same set of columns in any order. Empty dictionaries, missing or extra columns, and duplicate column names such as `name` and `NAME` raise `NanaSQLiteValidationError` before any insert.

### `vacuum`

```python
def vacuum(self) -> None
```
Optimizes the database file to reduce size (runs `VACUUM`).

### `get_db_size`

```python
def get_db_size(self) -> int
```
Returns the database file size in bytes.

### `pragma`

```python
def pragma(self, pragma_name: str, value: Any = None) -> Any
```
Gets or sets a SQLite PRAGMA value.

### `get_last_insert_rowid`

```python
def get_last_insert_rowid(self) -> int
```
Returns the `ROWID` of the last inserted row.

---

## Atomic updates (v1.6.0+)

Both `increment` and `patch` join an explicit transaction already open on the shared connection. In V2 and `memory_first` they wait for write-back first and refuse the update if failures remain.

### `increment`

```python
def increment(self, key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically adds to a number or to a top-level numeric dictionary field. Supply `default` for missing keys or fields to avoid `KeyError`. Booleans and non-finite numbers are rejected.

```python
db["user"] = {"score": 5}
assert db.increment("user", 2, field="score") == {"score": 7}
```

### `patch`

```python
def patch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Atomically merges top-level dictionary fields and returns the updated value. Missing keys raise `KeyError` unless `create=True`.

```python
db["user"] = {"name": "Nana", "active": False}
db.patch("user", {"active": True})
```

## Backup & Restore (v1.3.4b1+)

### `backup`

```python
def backup(
    self,
    dest_path: str,
    *,
    verify: bool = True,
    flush: bool = True,
    allow_incomplete: bool = False,
) -> None
```

Uses the SQLite online backup API through APSW. The backup is written to a temporary database and atomically moved to `dest_path` after the requested checks succeed.

- `verify=True` runs `PRAGMA integrity_check` on the backup.
- `flush=True` waits for pending V2 or `memory_first` writes.
- `allow_incomplete=False` rejects a backup if unresolved write failures remain. Opting in may produce an incomplete export.

**Raises:**
- `NanaSQLiteClosedError`: If the connection is already closed.
- `NanaSQLiteValidationError`: If `dest_path` is the same as the database file (self-copy prevention), or if `dest_path` is an in-memory database string (e.g., `':memory:'` or `'file::memory:...'`), which cannot be persisted.
- `NanaSQLiteDatabaseError`: If an error occurs during the backup.
- `NanaSQLiteLockError`: If `lock_timeout` is set and the internal lock cannot be acquired in time.

**Example:**
```python
db = NanaSQLite("app.db")
db["user"] = {"name": "Nana"}
db.backup("app_backup.db")
# app_backup.db now contains a complete copy of app.db
```

### `restore`

```python
def restore(self, src_path: str) -> None
```

Verifies the source, takes a snapshot including live WAL data and replaces the database file. Removes stale sidecar files, reopens the connection and clears the parent and descendant caches.

**Parameters:**
- `src_path` (str): Path to the backup file to restore from.

**Raises:**
- `NanaSQLiteClosedError`: If the connection is already closed.
- `NanaSQLiteConnectionError`: If called on an instance obtained via `.table()` (not the connection owner).
- `NanaSQLiteTransactionError`: If called while a transaction is in progress. Commit or rollback before calling `restore()`.
- `NanaSQLiteValidationError`: If the current database is an in-memory database (e.g., `':memory:'` or `'file::memory:...'`), which cannot be replaced by a file-based restore.
- `NanaSQLiteDatabaseError`: If an error occurs during the restore (e.g., file not found, or stale WAL sidecar file cannot be removed).
- `NanaSQLiteLockError`: If `lock_timeout` is set and the internal lock cannot be acquired in time.

**Example:**
```python
db = NanaSQLite("app.db")
db["user"] = {"name": "Nana"}
db.backup("snapshot.db")

db["user"] = {"name": "Modified"}
db.restore("snapshot.db")
print(db["user"])  # {'name': 'Nana'}
```

---

## Validkit Validation (v1.3.4b2+)

Schema-based write validation powered by [validkit-py](https://github.com/disnana/Validkit).

**Installation:**
```bash
pip install nanasqlite[validation]
```

### Basic Usage

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"name": v.str(), "age": v.int().range(0, 150)}
db = NanaSQLite("mydata.db", validator=schema)

db["user"] = {"name": "Alice", "age": 30}        # OK
db["user"] = {"name": "Bob", "age": "invalid"}   # → NanaSQLiteValidationError
```

### Auto-Conversion (coerce)

When `coerce=True`, the value coerced/converted by validkit-py is stored instead of the original. This is useful for automatically casting types (e.g., `"42"` → `42`).

> **Important — dual requirement**: Auto-conversion requires **both** of the following:
> 1. `.coerce()` must be called on each field validator in the schema (e.g., `v.int().coerce()`). This tells validkit-py to attempt type conversion during validation.
> 2. `coerce=True` must be passed to `NanaSQLite` (or `table()`). This tells NanaSQLite to store the converted value returned by validkit-py instead of the original.
>
> Without `.coerce()` on the field, validkit-py will still reject inputs whose types don't match the schema even when `coerce=True` is set on NanaSQLite.

```python
from validkit import v
from nanasqlite import NanaSQLite

# CORRECT: field validators have .coerce() + NanaSQLite has coerce=True
schema = {"age": v.int().coerce(), "score": v.float().coerce()}
db = NanaSQLite("mydata.db", validator=schema, coerce=True)

db["user"] = {"age": "30", "score": "9.5"}
print(db["user"])  # {"age": 30, "score": 9.5}  ← converted

# WRONG: .coerce() on field is missing — NanaSQLite coerce=True alone won't convert
schema_bad = {"age": v.int()}  # no .coerce() on field
db_bad = NanaSQLite("bad.db", validator=schema_bad, coerce=True)
db_bad["user"] = {"age": "30"}  # → NanaSQLiteValidationError (type mismatch)
```

### Per-Table Validators

```python
from validkit import v
from nanasqlite import NanaSQLite

user_schema  = {"name": v.str(), "age": v.int()}
score_schema = {"player": v.str(), "score": v.float().range(0.0, 100.0)}

db = NanaSQLite("app.db")

# Apply a different schema to each sub-table
users_db  = db.table("users",  validator=user_schema)
scores_db = db.table("scores", validator=score_schema)

# Inherit schema from parent automatically
db2      = NanaSQLite("app2.db", validator=user_schema)
child_db = db2.table("users2")              # inherits parent schema
free_db  = db2.table("cache", validator=None)  # validation disabled

# Per-table coerce: schema fields must also have .coerce() for conversion to work
coerce_schema = {"age": v.int().coerce()}
coerce_db = db2.table("users3", validator=coerce_schema, coerce=True)
coerce_db["u1"] = {"age": "30"}  # stored as {"age": 30}
```

### batch_update Validation

When a `validator` is set, `batch_update()` validates **all** values before touching the database. If any value fails, nothing is written (atomic failure guarantee).

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"name": v.str(), "age": v.int()}
db = NanaSQLite("batch.db", validator=schema)

try:
    db.batch_update({
        "u1": {"name": "Alice", "age": 30},
        "u2": {"name": "Bob", "age": "bad"},  # violates schema
    })
except NanaSQLiteValidationError:
    print("u1" in db)  # False — nothing was written
```

### Checking the Feature Flag

```python
from nanasqlite import HAS_VALIDKIT

if HAS_VALIDKIT:
    print("validkit-py is available")
else:
    print("validkit-py is not installed")
```

### Handling Validation Errors

```python
from nanasqlite import NanaSQLite, NanaSQLiteValidationError
from validkit import v

schema = {"name": v.str(), "score": v.int().range(0, 100)}
db = NanaSQLite("game.db", validator=schema)

try:
    db["player1"] = {"name": "Alice", "score": 150}  # range violation
except NanaSQLiteValidationError as e:
    print(f"Validation error: {e}")
    # Nothing was written to the DB
```

---

## Pydantic Support

### `set_model`

```python
def set_model(self, key: str, model: Any) -> None
```
Serializes and stores a Pydantic model.

### `get_model`

```python
def get_model(self, key: str, model_class: type = None) -> Any
```
Retrieves and deserializes a Pydantic model.
