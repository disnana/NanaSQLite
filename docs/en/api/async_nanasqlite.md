# AsyncNanaSQLite API Reference

Methods and options for the asynchronous `AsyncNanaSQLite` class.

## Class: `AsyncNanaSQLite`

```python
class AsyncNanaSQLite
```

An asynchronous wrapper for `NanaSQLite`. Workers handle SQLite operations. Eligible cache hits return directly.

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
    max_workers: int = 5,
    strict_sql_validation: bool = True,
    validator: Any | None = None,
    coerce: bool = False,
    v2_mode: bool = False,
    v2_config: V2Config | None = None,
    *,
    json_backend: Literal["auto", "json", "orjson"] = "auto",
    temp_store: Literal["default", "file", "memory"] | None = None,
    **kwargs: Any,
) -> None
```

Initializes the AsyncNanaSQLite interface.

Pass `json_backend` and `temp_store` by keyword. Cache options including `ttl_scope` and `cache_strategy` are accepted through `**kwargs`.

**Parameters:**

- `db_path` (str): Path to the SQLite database file.
- `table` (str, optional): Table name to use for storage. Defaults to `"data"`.
- `json_backend` (keyword-only, 1.8.0rc2) — `"auto"` (default) uses `orjson` if importable, otherwise standard `json`. Set `"json"` or `"orjson"` to require a specific backend.
- [`temp_store` in 1.8.0rc3](../../site/en/scale_options.md) accepts `"default"` (SQLite build default), `"file"` or `"memory"`. The default `None` uses MEMORY on the main connection with `optimize=True` and leaves its initial setting alone with `False`. Readers keep MEMORY when the option is `None`. Explicit settings apply to every reader. Restore configures new handles too. Invalid inputs raise `NanaSQLiteValidationError`.
- Choose `"unbounded"` (default), `"lru"` or `"ttl"` for `cache_strategy`. Set `cache_size` in entries and `cache_ttl` in seconds.
- Use `ttl_scope` with settings such as `cache_strategy="ttl", cache_ttl=60`. With `"cache"`, only the cached entry expires. With `"database"`, detection of expiry also triggers an attempt to delete the unchanged stored row. Cached misses, capacity evictions and cache clears never trigger row deletion.
- `ttl_scope=None` (default) follows the existing `cache_persistence_ttl` setting. `False` (default) means `"cache"` and `True` means `"database"`. Conflicting settings, unknown values and explicit scopes on non-TTL caches raise `NanaSQLiteValidationError`.
- Deadlines live in memory. A restart or another connection's changes can prevent deletion. A byte-identical rewrite can go undetected if SQLite records no change. For strict retention, store a deadline in a SQL column and check it on reads and deletes.
- `max_workers` (int, optional): Maximum number of threads in the thread pool. Defaults to `5`.
- `max_pending_operations` takes a positive integer to bound queued and running jobs across the parent and children. `None` (default) leaves submissions unbounded.
- `admission_timeout` limits the wait for a slot and for earlier jobs before a transaction or restore. `None` waits indefinitely. Any other value requires `max_pending_operations`. Choose a positive finite number of seconds or, in RC3, `0` to raise `asyncio.TimeoutError` immediately when full. SQL execution time is independent.
- `read_pool_size` defaults to `0` (disabled). A positive size requires a database file. In RC3, an in-memory database or empty path with a positive pool size raises `ValueError` at construction.
  - Only `fetch_one`, `fetch_all`, `query` and `query_with_pagination` on the parent use pooled readers outside explicit transactions. Child tables, transactions and snapshot reads use the main connection. `aget` uses the cache or main connection.
- `lock_timeout` (float | None, optional): Maximum number of seconds to wait for the internal lock. If the lock cannot be acquired within this time, `NanaSQLiteLockError` is raised. `None` (default) waits indefinitely. Sub-tables inherit the parent setting.
- `strict_sql_validation`, `allowed_sql_functions`, etc.: Same security parameters as `NanaSQLite`.
- `validator` (dict | Schema | None, optional): A validkit-py validation schema. Behaves identically to the `validator` parameter of `NanaSQLite`. Validates values on every write and raises `NanaSQLiteValidationError` on schema violations. Requires `pip install nanasqlite[validation]`. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, the coerced/converted value returned by validkit-py is stored instead of the original. **Important**: Field validators in the schema must also have `.coerce()` (e.g., `v.int().coerce()`) for type conversion to occur. Only has effect when `validator` is also set. Defaults to `False`. (v1.3.4b2+)

### `json_backend`

```python
db.json_backend
```

**Read-only, 1.8.0rc2.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](../../site/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

---

## Core Methods

### `close`

```python
async def close(self) -> None
```

Closes the database connection and shuts down the thread pool.

### `table`

```python
async def table(
    self,
    table_name: str,
    validator: Any | None = ...,
    coerce: bool = ...,
    hooks: list[NanaHook] | None = ...,
    warn_duplicate_table_instance: bool = ...,
    *,
    ttl_scope: Literal["cache", "database"] | None = None,
) -> AsyncNanaSQLite
```

Asynchronously creates a new `AsyncNanaSQLite` instance for a sub-table.
Shares the thread pool and connection with the parent.

**Parameters:**
- `table_name` (str): The name of the sub-table.
- The keyword-only `ttl_scope` inherits the parent’s scope when omitted. With a TTL parent, `await db.table("events", ttl_scope="cache")` retains the child’s stored rows. `"database"` also attempts to delete expired rows. An explicit scope with a non-TTL cache raises `NanaSQLiteValidationError`.
- `validator` (dict | Schema | None, optional): A validkit-py schema for this sub-table. When omitted, the parent's schema is inherited automatically. Pass `None` explicitly to disable validation for this sub-table. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, enables auto-conversion for this sub-table. When omitted, the parent's `coerce` setting is inherited automatically. (v1.3.4b2+)
- `warn_duplicate_table_instance` (bool | None, optional): Warns when another live `table()` instance targets the same database and table. Pass `False` when intentional. (v1.5.8+)

**Cache consistency note:** Multiple live instances for the same sub-table keep independent caches and may observe stale values. Reuse one table instance when possible.

---

## Async Dict-like Interface

These methods mirror standard dictionary operations but are `async`.

### `aget` (Alias: `get`)
```python
async def aget(self, key: str, default: Any = None) -> Any
```
Asynchronously retrieves a value.

### `aset`
```python
async def aset(self, key: str, value: Any) -> None
```
Asynchronously sets a value.

### `adelete`
```python
async def adelete(self, key: str) -> None
```
Asynchronously deletes a key.

### `acontains` (Alias: `contains`)
```python
async def acontains(self, key: str) -> bool
```
Asynchronously checks for key existence.

### `alen`
```python
async def alen(self) -> int
```
Asynchronously returns the number of items.

### `akeys` (Alias: `keys`)
```python
async def akeys(self) -> list[str]
```
Asynchronously returns all keys.

### `avalues`

```python
async def avalues(self) -> list[Any]
```

Returns a list of all values. Applies `after_read` to each value. Use `await db.to_dict()` or `await db.copy()` to read values before that hook. Also available as `values`.

### `aitems`

```python
async def aitems(self) -> list[tuple[str, Any]]
```

Returns a list of all key-value pairs. Applies `after_read` to each value. Use `await db.to_dict()` or `await db.copy()` to read values before that hook. Also available as `items`.

### `aupdate`
```python
async def aupdate(self, mapping: dict = None, **kwargs) -> None
```
Asynchronously updates multiple keys.

### `aclear`
```python
async def aclear(self) -> None
```
Asynchronously effectively clears the database.

### `apop`
```python
async def apop(self, key: str, *args) -> Any
```
Asynchronously pops a value.

### `asetdefault`
```python
async def asetdefault(self, key: str, default: Any = None) -> Any
```
Asynchronously sets a default value if missing.

---

## Data Management

### `load_all`

```python
async def load_all(self) -> None
```
Loads all data into memory asynchronously.

### `refresh`

```python
async def refresh(self, key: str | None = None) -> None
```

Refreshes one key. In `memory_first` mode this flushes pending writes before reloading that key. Omit `key` to clear the cache.

### `get_fresh`

```python
async def get_fresh(self, key: str, default: Any = None) -> Any
```
Asynchronously fetches fresh data from DB.

### `put_if_absent`

```python
async def put_if_absent(self, key: str, value: Any) -> bool
```

Atomically inserts a missing key in SQLite. Returns `True` on insertion and `False` for an existing key, including one storing `None`. The candidate value must be serializable even on conflict. Other constraint violations raise errors. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`. Cancellation after submission can leave a completed write. Check the result before retrying.

```python
created = await db.put_if_absent("job:01", {"state": "ready"})
```

You can also call this method as `aput_if_absent`.

### `count_present`

```python
async def count_present(self, keys: list[str], *, chunk_size: int = 900) -> int
```

Counts distinct requested strings that match a stored key at one SQLite snapshot. An empty list returns 0. Duplicates count once and a stored `None` counts as present. With `NOCASE`, `"Alice"` and `"alice"` count as two matches even if they refer to one row. Set `chunk_size` to 1–900. The connection’s variable limit can reduce the actual chunk size. Skips value decoding, result dictionary creation and cache updates. Encrypted stores are supported.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
present = await db.count_present(["job:01", "job:01", "job:02"])
```

You can also call this method as `acount_present`.

### `find_items_by`

```python
async def find_items_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

Filters plaintext JSON and reads the matching documents in one SELECT. Returns key-value pairs in ascending key order. Use `find_by` for keys alone. Encrypted stores raise `NanaSQLiteDatabaseError`.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.

Use immediate V1 persistence with the default cache or LRU. TTL, hooks, a `validator`, V2 or `memory_first` raise `NanaSQLiteValidationError`. An active transaction or read cursor on the same connection raises `NanaSQLiteTransactionError`.

```python
page = await db.find_items_by("$.state", "ready", limit=25)
if page:
    more = await db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```

You can also call this method as `afind_items_by`.

### `find_by`

```python
async def find_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

Returns matching keys from plaintext JSON in ascending order. To read documents at the same point in time as the filter, use `find_items_by`. Call `await db.flush(wait=True, check_errors=True)` first to include buffered writes.

`None` matches both JSON null and missing paths. Booleans are distinct from numeric 0 and 1. Use a non-negative integer for `limit`. Zero returns an empty list. The `after_key` boundary is exclusive. Changes between pages may affect later results.

### `create_json_index`

```python
async def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

Creates an expression index for a plaintext JSON path such as `"$.state"` and returns its name. `order_by_key=True` includes the key for ordering. `include_type=True` also indexes the JSON type. For frequently used paths, weigh read latency against the space and write cost of the index.

### `iter_keys`

```python
async def iter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[str]
```

Yields stored keys in ascending order using a positive integer `batch_size`. Pass the last processed key as `after_key` to resume strictly after it. Skips reading and decoding values, read hooks and cache population.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup. `aiter_keys` returns the same kind of asynchronous iterator. Use `async for` directly without `await`.

```python
async for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```

### `aiter_items`

```python
async def aiter_items(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[tuple[str, Any]]
```

Reads key-value pairs in ascending key order, one page at a time. Decodes values and applies `after_read` without filling the cache.

In V2, iteration flushes pending writes first and raises `NanaSQLiteDatabaseError` if failures remain. Later pages can see concurrent changes. For a stable export, iterate over a verified backup.

In 1.8.0rc3, pass the last processed key as `after_key` to resume strictly after it. The default `None` starts at the beginning. The `iter_items` alias also returns an async iterator. Use `async for` without `await`.

### `aiter_values`

```python
async def aiter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[Any]
```

[New in 1.8.0rc3](../../site/en/scale_options.md). Reads one page at a time and yields individual decoded values in key order, retaining duplicates. Applies `after_read` without filling the cache. `after_key` excludes the boundary key. Choose `aiter_items` to save a resume key. V2 flushes before iteration. Later pages can see intervening changes. The `iter_values` alias also returns an async iterator. Use `async for` without `await`.

### `get_admission_stats`

```python
def get_admission_stats(self) -> dict[str, int | float | None]
```

[New in 1.8.0rc3](../../site/en/scale_options.md). Call without `await` on the owning event loop. Returns a copy of the counters shared by the parent and children.

- `max_pending_operations` and `admission_timeout` are the configured settings. `waiting` counts current slot waiters. `active` counts outstanding submitted jobs.
- `admitted` counts submitted jobs. `timed_out` counts slot timeouts including immediate refusals. Waiting for earlier jobs before transaction start or restore is excluded.
- `cancelled_waiting` and `cancelled_active` count caller cancellations while waiting for a slot and after submission. Submitted work may continue.

Counts individual executor jobs, including transaction and restore jobs. Excludes initialization, close and cache-only reads.

### `get_cache_stats`

```python
async def get_cache_stats(self) -> dict[str, Any]
```

Reports current cache occupancy for this instance. Keys, values and cumulative hit rates are excluded. The count leaves cached entries and LRU order unchanged and reads no stored SQLite rows. TTL and LRU may require scanning the cache. The first call still initializes the database as usual.

- `strategy` is `"unbounded"`, `"lru"` or `"ttl"`. `capacity` is the configured entry limit, or `None` if unset.
- `entries` sums `positive_entries` (cached values including `None`) and `negative_entries` (known misses). Expired entries are excluded. In `"unbounded"` mode with `cache_size`, known misses have a separate limit.
- `ttl_seconds` gives the lifetime in seconds and `ttl_scope` is `"cache"` or `"database"`. Both are `None` outside TTL mode.

You can also call this method as `aget_cache_stats`.

### `batch_update`

```python
async def batch_update(self, mapping: dict[str, Any]) -> None
```

Validates and converts all entries first. V1 commits a standalone call in one transaction. In [1.8.0rc3](../../site/en/scale_options.md), a batch inside `transaction()` uses a savepoint. The outer transaction commits parent and child changes. On RC2, call outside an explicit transaction. V2 and `memory_first` accept the batch for write-back together. Persistence may span multiple commits or fail later. Check the outcome with `await db.flush(wait=True, check_errors=True)`.

You can also call this method as `abatch_update`.

### `batch_update_partial`

```python
async def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```

Processes accepted entries as a batch and returns a dictionary mapping rejected keys to validation or serialization errors. Check V2 persistence separately with `flush`.

In [1.8.0rc3](../../site/en/scale_options.md), V1 uses a savepoint for accepted changes inside `transaction()`. Rejections alone leave the transaction active. On RC2, call outside an explicit transaction.

With TTL disabled and the built-in `UniqueHook("email", use_index=True)` as the only hook, a batch of new string keys and dictionaries with string email addresses can reuse one scan of existing values for duplicate checks. The first accepted value wins. Updates and mixed types use the ordinary checks. Use a SQL `UNIQUE` constraint to enforce uniqueness across connections.

You can also call this method as `abatch_update_partial`.

### `flush`

```python
async def flush(self, wait: bool = False, *, check_errors: bool = False) -> None
```

Requests V2 write-back. Before shutdown, set `wait=True, check_errors=True` to wait for completion and detect unresolved failures.

You can also call this method as `aflush`.

### `batch_delete`

```python
async def batch_delete(self, keys: list[str]) -> None
```

In V1 a standalone delete updates the cache after commit. In [1.8.0rc3](../../site/en/scale_options.md), a batch inside `transaction()` uses a savepoint and the outer transaction decides when to commit. On RC2, call outside an explicit transaction. V2 schedules deletes for write-back.

You can also call this method as `abatch_delete`.

### `aincrement`

```python
async def aincrement(self, key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

Atomically adds to a number or a top-level numeric dictionary field. Missing keys or fields raise `KeyError` unless `default` supplies a starting value. Also available as `increment`.

Both `increment` and `patch` join an explicit transaction already open on the shared connection. In V2 and `memory_first` they wait for write-back first and refuse the update if failures remain.

### `apatch`

```python
async def apatch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

Atomically applies a shallow dictionary merge. Missing keys raise `KeyError` unless `create=True`. Also available as `patch`.

### `abackup`

```python
async def abackup(self, target_path: str, *, verify: bool = True, flush: bool = True, allow_incomplete: bool = False) -> None
```

Backs up the database. By default it flushes pending writes, refuses unresolved failures and verifies the backup before replacing the destination file.

### `arestore`

```python
async def arestore(self, source_path: str) -> None
```

Restore a file database from the backup at `source_path`. Finish transactions and scans, close other clients and call `await db.arestore(source_path)` on the parent. The existing child tables share the new connection and clear their caches. In [1.8.0rc3](../../site/en/rc3.md), the parent waits for admitted jobs, closes the pooled readers and reopens them after restore.

- Calling from a child raises `NanaSQLiteConnectionError`. An active transaction or new operations during restore raise `NanaSQLiteTransactionError`.
- If `admission_timeout` expires before submission, `asyncio.TimeoutError` is raised and restore has not started. Cancellation after submission waits for the worker. Check the result before retrying.
- If the pool cannot reopen, close and reopen the client after `NanaSQLiteConnectionError`. For the RC2 workaround, see the [async guide](../../site/en/async_guide.md).

### `abatch_get`

```python
async def abatch_get(self, keys: list[str]) -> dict[str, Any]
```

Reads cached entries first and fetches missing keys in batches. A single call can see values from different points in time.

### `abatch_get_snapshot`

```python
async def abatch_get_snapshot(self, keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2 (release candidate).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.

### `abatch_contains_snapshot`

```python
async def abatch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2 (release candidate).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = await db.abatch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

Result keys preserve the input spelling. With `NOCASE`, requesting both `"Alice"` and `"alice"` produces two entries even if both match one stored row.

---

## Transaction Control

### `begin_transaction`

```python
async def begin_transaction(self) -> None
```

Starts a V1 `BEGIN IMMEDIATE` transaction shared by all tables on this connection, including children and grandchildren. Nested starts, ending the transaction on another wrapper and starting one in V2 raise `NanaSQLiteTransactionError`.

Waits for previously admitted work before starting. Await operations directly in the opening task. During startup and the transaction, other tasks on this connection, including those created by `gather` or `create_task`, receive `NanaSQLiteTransactionError` even on cache hits. Use a separate connection for concurrency.

### `commit`

```python
async def commit(self) -> None
```

Commits on the wrapper that opened the transaction. After a manual commit error check `in_transaction()`. If the transaction remains open, retry or roll back. A cancelled await can still leave a successful commit. Check before resubmitting.

### `rollback`

```python
async def rollback(self) -> None
```

Rolls back and invalidates cached values, cached misses and hook indexes for all tables on the same connection. If the opening task exits with a manual transaction still open, another task may roll it back on the opening wrapper.

### `in_transaction`

```python
async def in_transaction(self) -> bool
```

Returns `True` during an explicit transaction on any table sharing this connection.

### `transaction`

```python
def transaction(self)
```

Commits on normal exit and rolls back on exception. Also attempts rollback if a failed commit leaves the transaction open. Cancellation leaving the block waits for submitted work before rollback. Cleanup is exempt from `admission_timeout`. Await operations directly in the opening task.

```python
async with db.transaction():
    await db.aset("a", 1)
    await db.aset("b", 2)
```

---

## Querying & SQL

The following SQL operations are available asynchronously. To test existence, check whether `await db.fetch_one("SELECT 1 FROM users WHERE id = ?", (1,))` returned `None`. Use `await db.query("users")` to read the whole table.

### `query`

```python
async def query(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

Returns a list of row dictionaries for the specified table or the current table by default. Supply the condition in `where` without the `WHERE` keyword and bind its placeholders with the `parameters` tuple.

Uses SQLite result metadata to name columns and keeps generated columns in position. Use `AS` to choose a stable output name.

You can also call this method as `aquery`.

### `query_with_pagination`

```python
async def query_with_pagination(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    offset: int | None = None, group_by: str | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

Adds `offset` and `group_by` to `query`. An `offset` without `limit` skips that many rows and returns all remaining rows. Use `order_by` with a unique tie-breaker for deterministic pages.

You can also call this method as `aquery_with_pagination`.

### `execute` (Alias: `aexecute`)
```python
async def execute(self, sql: str, parameters: tuple | None = None) -> Any
```

### `execute_many` (Alias: `aexecute_many`)
```python
async def execute_many(self, sql: str, parameters_list: list[tuple]) -> None
```

### `fetch_all` (Alias: `afetch_all`)
```python
async def fetch_all(self, sql: str, parameters: tuple | None = None) -> list[tuple]
```

### `fetch_one` (Alias: `afetch_one`)
```python
async def fetch_one(self, sql: str, parameters: tuple | None = None) -> tuple | None
```

### `sql_insert` (Alias: `asql_insert`)
```python
async def sql_insert(self, table_name: str, data: dict) -> int
```

### `sql_update` (Alias: `asql_update`)
```python
async def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

### `sql_delete` (Alias: `asql_delete`)
```python
async def sql_delete(self, table_name: str, where: str, parameters: tuple | None = None) -> int
```

### `upsert`

```python
async def upsert(self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

Pass an existing SQL table name and a dictionary of columns. With `conflict_columns`, a conflict on that unique key updates the other supplied columns. If there are none to update, the conflict uses `DO NOTHING`. Omitting the option uses `INSERT OR REPLACE`, which can replace the row and change its ROWID.

Returns the inserted or updated ROWID before AFTER triggers, 0 for `DO NOTHING`, or `None` for tables without an accessible row ID, such as `WITHOUT ROWID`. A two-argument call with a non-`None` value that does not match an existing table and dictionary performs a KV write and returns `None`. Use `await db.aset(key, value)` for an explicit KV write.

```python
await db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = await db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```

You can also call this method as `aupsert`.

### `count`

```python
async def count(
    self, table_name: str | None = None, where: str | None = None, parameters: tuple | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> int
```

Counts rows matching the filter. Use `count_present` to count stored keys from an input list.

You can also call this method as `acount`.

### `create_table`
```python
async def create_table(self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

### `drop_table`
```python
async def drop_table(self, table_name: str, if_exists: bool = True) -> None
```

### `create_index`
```python
async def create_index(self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

### `drop_index`
```python
async def drop_index(self, index_name: str, if_exists: bool = True) -> None
```

### `aalter_table_add_column`

```python
async def aalter_table_add_column(self, table_name: str, column_name: str, column_type: str) -> None
```

Adds a column to an existing table.

### `aget_table_schema`

```python
async def aget_table_schema(self, table_name: str | None = None) -> list[dict]
```

Returns `PRAGMA table_info` column details for the specified table or the current table by default. Use `PRAGMA table_xinfo` for metadata including generated columns.

### `list_tables`
```python
async def list_tables(self) -> list[str]
```

### `table_exists`
```python
async def table_exists(self, table_name: str) -> bool
```

### `alist_indexes`

```python
async def alist_indexes(self, table_name: str | None = None) -> list[dict[str, Any]]
```

Lists explicit indexes across all tables by name. Pass `table_name` to restrict the result to one table. Each dictionary contains `name` (index), `table` and `sql` (definition). SQLite’s automatic indexes are excluded.

```python
indexes = await db.alist_indexes("users")
```

### `vacuum`
```python
async def vacuum(self) -> None
```

### `apragma`

```python
async def apragma(self, pragma_name: str, value: Any = None) -> Any
```

Reads or sets a SQLite PRAGMA.

---

## Pydantic Support

### `set_model`

```python
async def set_model(self, key: str, model: Any) -> None
```

### `get_model`

```python
async def get_model(self, key: str, model_class: type = None) -> Any
```

---

## Advanced

### `sync_db`

```python
@property
def sync_db(self) -> NanaSQLite | None
```
Access to the underlying synchronous `NanaSQLite` instance.
**Warning**: Calling methods on `sync_db` from an async function will block the event loop. Use with caution.

Keep the synchronous handle local to the current task and thread. Direct calls on a previously obtained handle bypass the async wrapper’s transaction ownership checks.
