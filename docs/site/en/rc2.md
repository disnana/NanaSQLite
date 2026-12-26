# Choosing an operation and upgrading to 1.8.0rc2

Use `python -m pip install "nanasqlite==1.8.0rc2"` in a fresh environment. Back up your stable or RC1 database first. Test reads, writes and reopening on a copy.

For resumable value scans, V1 batches in transactions and a fix for stale pooled reads after restore, see the [RC2 to 1.8.0 upgrade guide](./upgrade_1_8.md).

## Choose the result you need

| Task | Call | Behavior and cost |
| --- | --- | --- |
| Deduplicate jobs | `put_if_absent(key, value)` | Returns `True` only when SQLite inserts the row. Preserves stored `None`. The candidate is serialized even if the key exists. |
| Count keys already stored | `count_present(keys, chunk_size=900)` | Counts distinct matching input strings from one snapshot. Empty input returns 0. Reads chunks of 1–900 without decoding values or filling the cache. |
| Show matching documents | `find_items_by(path, value, limit=100, after_key=None)` | One SELECT returns key/value pairs in ascending key order. Requires plaintext JSON. Use `find_by` for keys alone. |
| Export keys | `iter_keys(batch_size=1000, after_key=None)` | Positive page size. Skips values, hooks and cache fills. In V2 the scan starts with a flush and stops on unresolved errors. |
| Inspect cache occupancy | `get_cache_stats()` | Current entry counts, including negative entries. No key or value disclosure, LRU promotion or cumulative hit-rate counters. |

The first three calls require an idle V1 connection with immediate writes. They support unbounded and LRU caches, with manual or automatic consistency. TTL, hooks, validators, V2 and `memory_first` raise `NanaSQLiteValidationError`. Active transactions or read cursors raise `NanaSQLiteTransactionError`. Insertion and counting work with encrypted values. JSON search on an encrypted database raises `NanaSQLiteDatabaseError`.

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:", cache_strategy="lru", cache_size=32) as db:
    created = db.put_if_absent("job:01", {"state": "ready"})
    duplicate = db.put_if_absent("job:01", {"state": "done"})
    db["job:02"] = {"state": "ready"}
    assert created and not duplicate
    assert db.count_present(["job:01", "job:01", "missing"]) == 1
    db.create_json_index("$.state")
    after = None
    while True:
        page = db.find_items_by("$.state", "ready", limit=1, after_key=after)
        if not page:
            break
        for key, row in page:
            print(key, row)
        after = page[-1][0]
    print(list(db.iter_keys(batch_size=1)), db.get_cache_stats())
```

The `after_key` boundary is exclusive for both search methods. A zero `limit` returns an empty list. A `None` filter matches JSON null and absent paths. Booleans are distinct from numeric 0 and 1. For repeated queries, weigh the cost of creating and maintaining a JSON index against the reads saved. Changes may be visible between pages. Use a backup copy for a consistent full export. For a result per key, see [snapshot reads](./snapshot_reads). On a NOCASE table, `Alice` and `alice` count as two distinct input strings even if they match the same stored row.

## Async ownership and write-back

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:") as db:
        await db.aput_if_absent("job:01", {"state": "ready"})
        print(await db.acount_present(["job:01"]))
        print(await db.find_items_by("$.state", "ready"))
        async for key in db.aiter_keys(batch_size=10):
            print(key)
        print(await db.get_cache_stats())

asyncio.run(main())
```

The new KV operations also have aliases matching the synchronous names. Use `async for` with `iter_keys`. Within explicit transactions, await operations directly from the starting task for the parent and its child tables. Competing tasks on that connection receive `NanaSQLiteTransactionError`. Reads in the transaction use the main connection. Cancellation may wait for accepted work and cleanup. Check the outcome before retrying a write that may already have committed.

V2 `batch_update` stages a batch only after every conversion succeeds. Disk flushes may commit in multiple chunks. Use `flush(wait=True, check_errors=True)` before shutdown. Use immediate V1 for a single commit. `batch_update_partial` returns rejected keys with reasons. For V1 imports with one built-in `UniqueHook("email", use_index=True)`, new string keys and plain dictionaries with string email values, the library avoids repeated scans. The first successfully accepted value wins. Replacements, custom hooks and mixed types keep the general validation path. Use a SQL UNIQUE constraint for enforcement across connections.

## TTL and upgrade checks

- With `cache_strategy="ttl"` and `cache_ttl=60`, the default behaves like `ttl_scope="cache"` and retains stored rows. `ttl_scope="database"` also attempts to delete the stored row when expiry is detected. This corresponds to `cache_persistence_ttl=True`. Conflicting settings raise an error. Children inherit the parent setting.
- Expiry checks guard against missing entries and stale callbacks deleting a newer value. Other connection activity can cause deletion to be skipped. Identical byte-for-byte rewrites may go undetected. Deadlines are not stored on disk or guaranteed to fire on schedule. For strict expiry, store an expiration column and include it in both read and delete conditions.
- `get_cache_stats()` reports `strategy`, `capacity`, `entries`, `positive_entries`, `negative_entries`, `ttl_seconds` and `ttl_scope`. Counting can scan a TTL or LRU cache. Sample periodically.
- Setting `memory_first=True` only on a child of a V1 parent raises at creation. Enable write-back on the parent if needed. Since `items()` applies `after_read`, remove any duplicate transformations in callers.
- SQL `upsert` returns the affected ROWID, 0 for no change, and `None` for inaccessible ROWIDs or KV writes. Pass the same set of columns in each row of `import_from_dict_list`. Check generated columns in query and export results and queries using `offset` alone.
- An upgrade cannot reconstruct previously lost values. Reconcile keys and values with the original source. See the [changelog](./changelog) and [JSON compatibility](./json_compatibility).
