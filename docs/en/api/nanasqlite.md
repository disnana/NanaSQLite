# NanaSQLite API Reference

Complete documentation for the synchronous `NanaSQLite` class.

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
def __init__(self, db_path: str, table: str = "data", bulk_load: bool = False,
             optimize: bool = True, cache_size_mb: int = 64,
             strict_sql_validation: bool = True,
             allowed_sql_functions: list[str] | None = None,
             forbidden_sql_functions: list[str] | None = None,
             max_clause_length: int | None = 1000,
             lock_timeout: float | None = None,
             validator: Any | None = None,
             coerce: bool = False,
             memory_first: bool = False,
             memory_flush_interval: float = 5.0,
             *, json_backend: Literal["auto", "json", "orjson"] = "auto")
```

Initializes the NanaSQLite database connection.

**Parameters:**

- `db_path` (str): Path to the SQLite database file.
- `table` (str, optional): Table name to use for storage. Defaults to `"data"`.
- `json_backend` (keyword-only, 1.8.0.dev0) — `"auto"` (default) uses `orjson` if importable, otherwise standard `json`. Set `"json"` or `"orjson"` to require a specific backend.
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

**Read-only, 1.8.0.dev0.** Reports the selected backend, `"json"` or `"orjson"`. Child tables created with `table()` inherit it. `HAS_ORJSON` only reports whether `orjson` is importable. Opening with `json_backend="orjson"` raises `ImportError` when unavailable. Invalid settings raise `NanaSQLiteValidationError`. See [choosing a JSON backend](../../site/en/json_compatibility.md) for the standard-library example, exceptions and advisories.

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
def table(self, table_name: str,
          cache_strategy: CacheType | str | None = ...,
          cache_size: int | None = ...,
          cache_ttl: float | None = ...,
          cache_persistence_ttl: bool | None = ...,
          validator: Any | None = ...,
          coerce: bool = ...,
          memory_first: bool | None = ...,
          warn_duplicate_table_instance: bool | None = ...) -> NanaSQLite
```

Returns a new `NanaSQLite` instance for a specific sub-table.

The new instance shares the same underlying connection and lock as the parent, ensuring thread safety and preventing database locking issues.

**Parameters:**
- `table_name` (str): The name of the sub-table.
- `cache_strategy` (CacheType | str | None, optional): Cache strategy for this table. Defaults to the parent's strategy.
- `cache_size` (int | None, optional): Cache size for this table. Defaults to the parent's size.
- `cache_ttl` (float | None, optional): Cache TTL in seconds for this table. Required when `cache_strategy` is `CacheType.TTL` and the parent is not using TTL. When omitted, inherits the parent's TTL. (v1.3.4b2+)
- `cache_persistence_ttl` (bool | None, optional): Whether to persist expired TTL entries to disk for this table. When omitted, inherits the parent's setting. (v1.3.4b2+)
- `validator` (dict | Schema | None, optional): A validkit-py schema for this sub-table. When omitted, the parent's schema is inherited automatically. Pass `None` explicitly to disable validation for this sub-table. (v1.3.4b2+)
- `coerce` (bool, optional): When `True`, the coerced/converted value returned by validkit-py is stored for this sub-table. Requires `.coerce()` on the field validators in the schema to take effect. When omitted, the parent's `coerce` setting is inherited automatically. (v1.3.4b2+)
- `memory_first` (bool | None, optional): Enables or disables memory-first mode for this table. When omitted, inherits the parent's setting. (v1.5.7+)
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
Returns a list of all values. **Triggers a full bulk load.**

### `items`
```python
def items(self) -> list[tuple[str, Any]]
```
Returns a list of all (key, value) pairs. **Triggers a full bulk load.**

### `to_dict`
```python
def to_dict(self) -> dict
```
Converts the entire database to a standard Python dictionary.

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
def refresh(self, key: str = None) -> None
```

Refreshes the internal cache from the database.

**Parameters:**
- `key` (str, optional): If provided, refreshes only that specific key. If `None`, clears and reloads the entire cache state.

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

**1.8.0.dev0 (unreleased).** Reads all keys from one SQLite snapshot, including across multiple queries. Bypasses the application cache and leaves it unchanged. The dictionary includes existing keys once each. Key order is unspecified. Stored JSON `null` appears as `None`. Set `require_all=True` to raise `KeyError` on the first missing key in input order. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0.dev0 (unreleased).** Checks key existence in one SQLite snapshot without decoding values or touching the cache. The result includes each distinct key once. Key order is unspecified. A stored `None` returns `True` and an absent key returns `False`. Use `chunk_size` (integer 1–900) to limit keys per query.

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

Requires v1 immediate persistence and an idle connection. See [snapshot reads](../../site/en/snapshot_reads.md) for supported modes, exceptions and examples.

### `batch_update`

```python
def batch_update(self, mapping: dict[str, Any]) -> None
```

Performs a bulk write operation using a single transaction. Significantly faster (10-100x) than individual updates.

When a validator is configured, all values are validated upfront. If any value fails, nothing is written (atomic behavior).

### `batch_update_partial`

```python
def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```

Bulk write operation (partial success mode). Rejects only keys that fail validation or serialization, while successfully writing valid keys.

**Returns:** Dictionary of rejected keys and their error messages

**Example:**
```python
failed = db.batch_update_partial({
    "key1": {"valid": "data"},
    "key2": "invalid data that fails validation"
})
print(failed)  # {"key2": "Validation error: ..."}
```

### `batch_delete`

```python
def batch_delete(self, keys: list[str]) -> None
```

Performs a bulk delete operation using a single transaction.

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
Starts a manual transaction (`BEGIN IMMEDIATE`).
**Raises:** `NanaSQLiteTransactionError` if a transaction is already in progress.

### `commit`

```python
def commit(self) -> None
```
Commits the current transaction.

### `rollback`

```python
def rollback(self) -> None
```
Rolls back the current transaction.

### `in_transaction`

```python
def in_transaction(self) -> bool
```
Returns `True` if a transaction is currently in progress.

### `transaction`

```python
def transaction(self)
```
Context manager for automatic transaction handling.
Commits on success, rolls back on exception.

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
def upsert(self, table_name: str, data: dict, conflict_columns: list[str] = None) -> int
```
Performs an "Insert or Replace" or "Insert ... ON CONFLICT DO UPDATE" operation.

**Parameters:**
- `conflict_columns`: If provided, generates `ON CONFLICT (...) DO UPDATE`. If `None`, uses `INSERT OR REPLACE`.

---

## Querying

### `query`

```python
def query(self, table_name: str = None, columns: list[str] = None,
          where: str = None, parameters: tuple = None,
          order_by: str = None, limit: int = None,
          strict_sql_validation: bool = None, ...) -> list[dict]
```

Executes a `SELECT` query and returns the results as a list of dictionaries.

**Parameters:**
- `table_name`: Target table. Defaults to the main data table.
- `columns`: List of columns to select. Defaults to `*`.
- `where`: SQL `WHERE` clause (without the word "WHERE").
- `parameters`: Tuple of values for placeholders in the `where` clause.
- `limit`: Maximum number of rows to return.

### `query_with_pagination`

```python
def query_with_pagination(self, table_name: str = None, ..., offset: int = None, group_by: str = None) -> list[dict]
```

Extended version of `query` that supports `offset` (pagination) and `group_by`.

### `count`

```python
def count(self, table_name: str = None, where: str = None, parameters: tuple = None, ...) -> int
```
Returns the count of rows matching the criteria.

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
def list_indexes(self, table_name: str = None) -> list[dict]
```
Returns a list of indexes (optionally filtered by table).

### `get_table_schema`

```python
def get_table_schema(self, table_name: str) -> list[dict]
```
Returns detailed schema information for a table.

### `table_exists`

```python
def table_exists(self, table_name: str) -> bool
```
Checks if a table exists.

---

## Utility Functions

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

## Backup & Restore (v1.3.4b1+)

### `backup`

```python
def backup(self, dest_path: str) -> None
```

Backs up the current database to a file using APSW's SQLite online backup API.
The backup is performed page-by-page so it is safe even during concurrent reads/writes by other SQLite connections.
NanaSQLite's internal lock is **not** held during the actual backup, so other NanaSQLite operations in the same process are not blocked.

**Parameters:**
- `dest_path` (str): Destination file path for the backup.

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

Restores the database from a backup file.
Closes the current connection, copies the backup file over the database file,
removes any stale WAL/SHM/journal sidecar files (`-wal`/`-shm`/`-journal`),
and then re-establishes the connection. The in-memory cache is cleared after restore.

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
