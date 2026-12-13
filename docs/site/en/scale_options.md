# Large exports, grouped writes and async admission

::: tip 1.8.0rc3 · unpublished release candidate
Use the [RC2 to RC3 upgrade guide](./rc3.md) to install from source and try restoring a database with pooled SQL reads.
:::

| Task | Option | When to use it |
| --- | --- | --- |
| Resume an export | `iter_items(after_key=...)` | Save the last key acknowledged by the destination. |
| Process just the values | `iter_values()` | Keeps duplicates. Use `iter_items` when you need keys to track progress. |
| Commit parent and child changes together | V1 batches inside `transaction()` | Splitting the input limits batch memory. The outer transaction may still hold the writer until commit. |
| Tune temporary storage for large sorts | `temp_store="file"` | Measure memory, free space and latency together. |
| Reject excess load immediately | `max_pending_operations` with `admission_timeout=0` | Use `get_admission_stats()` to monitor the queue and refusals. |

## Resume in key order

The keyword-only `after_key` defaults to `None`, which starts at the beginning. A string resumes strictly after that key using the SQLite column’s collation. You can resume even if someone has deleted the boundary key. Passing `""` skips the empty key. Use fixed-width numeric suffixes for numeric ordering.

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db:
    db.batch_update({"job:01": 4, "job:02": 7, "job:03": 7})
    last_saved = "job:01"
    for key, value in db.iter_items(batch_size=1, after_key=last_saved):
        print(key, value)
        last_saved = key
    print(sum(db.iter_values(after_key="job:01")))  # 14
```

In async code, use `async for` with `aiter_items` or `aiter_values`. The aliases `iter_items` and `iter_values` return the same async iterators. Omit `await` on the iterator. For keys alone, `iter_keys` and `aiter_keys` skip value decoding.

- `batch_size` is a positive integer below `2**63` and defaults to 1,000 entries per page. Value scans decode the page and apply `after_read` without populating the cache. Reduce the page size for larger values.
- V2 flushes before iteration and stops on unresolved failures. Writes can appear between pages. New keys inserted before the last boundary can be missed.
- For a consistent export, scan a verified backup. If the output and the checkpoint commit separately, make the destination tolerate repeated delivery.

## Commit parent and child batches together

With immediate V1 writes, you can call `batch_update`, `batch_delete` and `batch_update_partial` on the same connection within `transaction()`. Each batch uses an internal savepoint. The outer transaction decides when to commit. Outside an explicit transaction, each batch commits independently.

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db, db.table("orders") as orders:
    with db.transaction():
        orders.batch_update({"order:01": {"total": 1200}})
        orders.batch_delete(["draft:01"])
        rejected = db.batch_update_partial({"last_order": "order:01"})
        if rejected:
            raise ValueError("Import rejected")
    print(db["last_order"], orders["order:01"])
```

- `batch_update_partial` returns rejected keys and validation or conversion errors. To roll back the accepted entries too, let an exception leave the block as shown above.
- On an ordinary batch exception, the batch changes roll back if the enclosing transaction remains active. External hook effects such as notifications cannot be undone.
- Stop processing if a trigger uses `RAISE(ROLLBACK)` or SQLite otherwise rolls back the entire transaction. Let the exception leave `transaction()` for cleanup. If you began the transaction manually, call `rollback()` on the instance that opened it. Retry the whole unit, including earlier changes.
- In async code, await each operation sequentially from the task that opened `async with db.transaction():`. Nested `transaction()` blocks, raw SQL `BEGIN`, V2 and `memory_first` are outside this contract. On RC2, use individual assignments and deletions to group changes across tables.

## Choose temporary storage

Both constructors accept the keyword-only `temp_store` option. It controls SQLite's preference for temporary data such as sort results and temporary tables.

| Setting | Main connection | Async reader pool |
| --- | --- | --- |
| `None` (default) | MEMORY with `optimize=True`. Preserves initial SQLite setting with `False`. | Retains MEMORY in either case. |
| `"default"` | SQLite build default (0) | Same |
| `"file"` | Prefer files (1) | Same |
| `"memory"` | Prefer memory (2) | Same |

For example, `NanaSQLite("app.db", optimize=False, temp_store="file")` sets just the storage preference. Inspect the main connection with `db.pragma("temp_store")` or `await db.apragma("temp_store")`. Actual placement depends on [SQLite build settings](https://www.sqlite.org/pragma.html#pragma_temp_store). Even `"file"` can use memory. This option sets no RSS or WAL size limit and leaves durability settings alone.

The client configures new handles, including those opened during restore. A `table()` child shares the main connection and leaves the setting alone. Changing `PRAGMA temp_store` during use can delete existing TEMP objects, so choose the setting at construction.

## Decide what to do when all slots are taken

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(
        ":memory:", max_workers=2, max_pending_operations=4, admission_timeout=0
    ) as db:
        try:
            await db.batch_update({"a": 1, "b": 2})
        except asyncio.TimeoutError:
            print("Busy")
            return
        async for value in db.aiter_values(batch_size=1, after_key="a"):
            print(value)  # 2
        print(db.get_admission_stats())

asyncio.run(main())
```

`max_pending_operations` bounds the total number of queued and running executor jobs. With a positive limit, choose `admission_timeout=None` to wait for capacity, a positive finite number of seconds to bound the wait, or `0` to raise `asyncio.TimeoutError` immediately if no slot is free. This deadline also applies when waiting for earlier jobs before starting a transaction or restoring a database. SQL execution time is independent of this setting. Specifying a timeout without a limit raises `ValueError`.

Call `get_admission_stats()` on the owning event loop without `await`. It returns a dictionary with current values and cumulative counters shared by the parent and its children.

| Key | Meaning |
| --- | --- |
| `max_pending_operations` / `admission_timeout` | Configured limit and wait deadline |
| `waiting` / `active` | Current slot waiters and submitted jobs still outstanding |
| `admitted` / `timed_out` | Total jobs submitted and slot timeouts, including immediate refusals. Waiting for earlier jobs before transaction start or restore is excluded from `timed_out`. |
| `cancelled_waiting` / `cancelled_active` | Cumulative caller cancellations while waiting for a slot and after submission |

Counters track individual executor jobs. Separate jobs for transactions and restore each count. Initialization, close and cache-only reads are excluded. A job can complete after caller cancellation and holds its slot until it finishes. Check the outcome before retrying. Bound the application backlog and V2 write-back buffer separately.
