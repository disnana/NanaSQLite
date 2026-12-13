# Snapshot reads

NOCASE tables preserve each requested spelling. Use `count_present` if you only need the count. [Choosing an operation and upgrading to RC2](./rc2)

**The examples work with both 1.8.0rc2 and 1.8.0rc3.** Combining an old price with a new currency can produce a quote that never existed. Write the pair in one `batch_update()` call and read it in one `batch_get_snapshot()` call.

## Choose a read operation

| Goal | Use | Cache and timing |
| --- | --- | --- |
| Look up the same keys repeatedly | `batch_get(keys)` | Uses the cache and fetches missing entries in batches. Values may come from different points in time. |
| Detect changes from other connections during ordinary reads | `cache_consistency="auto"` | Invalidates cached entries when a check detects changes. A writer can commit after the check. |
| Reread one key and update its cache entry | `get_fresh(key)` | Reads the database directly. Changes can occur between calls. |
| Read related keys at one point in time | `batch_get_snapshot(keys)` | The first SQLite read fixes the snapshot. The call bypasses the value and absence caches and leaves them unchanged. |
| Check which keys exist without decoding their values | `batch_contains_snapshot(keys)` | Returns one boolean per distinct key from one snapshot. |

## Read a quote updated by another connection

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from nanasqlite import NanaSQLite

with TemporaryDirectory() as folder:
    path = str(Path(folder) / "quotes.db")
    with NanaSQLite(path) as writer, NanaSQLite(path) as reader:
        writer.batch_update({"price": 120, "currency": "JPY", "tax": None})
        assert reader.batch_get(["price"]) == {"price": 120}
        writer.batch_update({"price": 2, "currency": "USD"})

        keys = ["currency", "tax", "price", "discount", "price"]
        quote = reader.batch_get_snapshot(keys)
        ordered = [quote[key] for key in keys if key in quote]
        assert ordered == ["USD", None, 2, 2]
        assert quote == {"currency": "USD", "tax": None, "price": 2}
        assert "tax" in quote and "discount" not in quote

        assert reader["price"] == 120
        assert reader.get_fresh("price") == 2
```

With the default `manual` setting, the final `reader["price"]` still returns the old cached value. To reflect changes in ordinary reads, use `get_fresh()`, `refresh()` or [automatic cache consistency](./operations.md).

- Each existing key appears once. Dictionary order is unspecified. To keep the input order and repeated keys, iterate the original list as shown with `ordered`. An empty list returns `{}`.
- A stored JSON `null` returns as `None`. Use `key in quote` to distinguish it from an absent key. Both produce `None` with `quote.get(key)`.

## Required keys and presence checks

Pass `require_all=True` to `batch_get_snapshot()` when a partial quote would be unusable. A missing key raises `KeyError`. If the caller only needs presence, `batch_contains_snapshot()` selects keys alone, avoiding value decoding and decryption. A positive result says nothing about whether a value can be decoded.

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db:
    db.batch_update({"price": 120, "currency": "JPY", "tax": None})
    keys = ["tax", "discount", "tax", "fee"]
    flags = db.batch_contains_snapshot(keys, chunk_size=2)
    assert flags == {"tax": True, "discount": False, "fee": False}
    try:
        db.batch_get_snapshot(keys, require_all=True, chunk_size=2)
    except KeyError as exc:
        assert exc.args == ("discount",)
```

Each call sees its own snapshot. If you need both presence and values at one point in time, call `batch_get_snapshot(keys)` once and test membership in its result. A prior presence check cannot reserve a key for a subsequent write.

### Repeated keys

If a `NOCASE` table contains `Alice`, passing `["Alice", "alice", "Alice"]` to `batch_contains_snapshot()` returns `{"Alice": True, "alice": True}`. Use `count_present()` if you only need the number of distinct input spellings that match. Here it returns `2`.

**Unreleased, after RC3.** Both snapshot methods and their async equivalents can skip keys already checked in earlier chunks of the same call. The number of SQL queries can vary with the input. Use one call for related keys so they share a snapshot.

## Read asynchronously

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:") as db:
        await db.batch_update({"price": 120, "currency": "JPY"})
        quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
        assert quote == {"price": 120, "currency": "JPY"}
        flags = await db.abatch_contains_snapshot(["tax", "price"])
        assert flags == {"tax": False, "price": True}

asyncio.run(main())
```

Both async methods copy the input list when the coroutine starts, before the first internal `await`. Creating a coroutine object alone leaves the input uncopied. The database snapshot is established later, at the worker’s first SQL read.

Pass all related keys in a single `await`. Each call gets its own snapshot, even when scheduled together with `asyncio.gather()`. Cancelling the await does not stop a running worker. If you limit concurrent submissions, the job keeps its slot until it finishes.

## Scope and limits

- One call locks the current connection and starts a short `BEGIN DEFERRED` transaction on a single table. The first read fixes the snapshot. A commit by another connection between queries stays out of the result. A newer version can exist by the time you receive the result.
- Each chunk contains up to `min(chunk_size, connection_variable_limit)` input keys, including duplicates. Both methods accept `chunk_size` as a keyword (default 900). A smaller value may increase the number of queries.
- If the writer commits the price and currency separately, a reader can observe the intermediate state. Group related writes in [one transaction](./transaction_guide.md).
- Use v1 immediate persistence with the default unbounded cache or LRU. Encryption and both `manual` and `auto` cache consistency modes are supported.
- After fetching the last row, the method ends the read transaction and releases the connection lock before decryption and JSON decoding.
- Even on a warm cache, this operation reads the database and keeps the entire result in memory. A long read can delay WAL checkpoints. Request only the keys you need. For a consistent full export, use a [backup](./operations.md).

## Handling errors

If a single interruption occurs just after the transaction starts or during rollback, the method releases the read transaction and propagates the exception. An interrupted rollback is retried once if the transaction is still open.

Both methods validate even an empty list (`[]`). Errors propagate to the caller. The method never silently falls back to a cached read.

| Exception | Cause and action |
| --- | --- |
| `KeyError(key)` | `require_all=True` encountered a missing key. The exception names the first one in input order. Stored `None` counts as present. |
| `NanaSQLiteValidationError` | Pass a list of strings, a boolean for `require_all`, and an integer from 1 to 900 for `chunk_size`. Booleans are invalid chunk sizes. The operation rejects v2, `memory_first=True`, TTL (including persistent TTL), hooks and validkit `validator` configurations. Use ordinary reads if you rely on these features. The connection must allow at least one SQL variable. |
| `NanaSQLiteTransactionError` | A transaction is already active on this connection, including one opened with raw SQL, or a cursor is still holding a read transaction. Finish your transaction and exhaust or close the cursor before calling. |
| `NanaSQLiteClosedError` | Use an open database. |

## Compare on your system

Install the development dependencies and run this from the repository root.

```sh
python -m pytest tests/test_benchmark.py -k snapshot_membership --benchmark-only
```

The benchmark counts how many of 1,024 keys exist. Half are present, each with a 1,024-character string in its value. It compares retrieving values and retrieving presence flags at chunk sizes 128 and 900. Each call uses its own snapshot. SQLite and OS page caches remain warm.

[Read values](./api_sync.md#batch-get-snapshot) · [Check keys](./api_sync.md#batch-contains-snapshot) · [Async values](./api_async.md#abatch-get-snapshot) · [Async keys](./api_async.md#abatch-contains-snapshot) · [SQLite isolation](https://sqlite.org/isolation.html)
