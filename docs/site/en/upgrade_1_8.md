# Upgrading to NanaSQLite 1.8.0

**NanaSQLite 1.8.0 is the stable release.** Install it from PyPI in a fresh virtual environment. Back up existing databases and test reads, writes and reopening on a copy.

```bash
python -m pip install "nanasqlite==1.8.0"
python -c "import nanasqlite; print(nanasqlite.__version__)"
```

The standard install above requires APSW at runtime. If `orjson` is already installed, the default `json_backend="auto"` selects it. `orjson` 3.13.0 is affected by four known OSV advisories. For workloads that process untrusted JSON, set `json_backend="json"`. The standard backend requires converting values such as `datetime` before writing. See [JSON backends and dependencies](./json_compatibility.md) for advisories and compatibility details.

## Changes since RC2

| Task | RC2 | 1.8.0 |
| --- | --- | --- |
| [Restore an async database](./async_guide.md) | Close all clients and restore on a dedicated connection without a pool | Close other connections and call `await db.arestore(path)` on the parent to rebuild the read pool |
| Use an in-memory database or an empty path | A pool could read a separate, empty database | A positive `read_pool_size` raises `ValueError` at construction. Keep the default `0` |
| [Resume an export](./scale_options.md) | Resume a key scan with `iter_keys` | `iter_items` and the new `iter_values` also resume strictly after `after_key`. Changes may appear between pages |
| [Commit across tables](./transaction_guide.md) | Use individual assignments and deletes inside a transaction | Group `batch_update`, `batch_update_partial` and `batch_delete` in one transaction with immediate V1 writes |
| [Choose temporary storage](./scale_options.md) | Follow connection optimization settings | Keep `temp_store=None` for prior behavior. Choose `"default"`, `"file"` or `"memory"` for the main connection and pooled readers |
| [Handle overload](./scale_options.md) | Set a limit and wait indefinitely or for a positive number of seconds | Set `max_pending_operations` and `admission_timeout=0` to reject immediately when full. Check waiters and refusals with `get_admission_stats()` |

## Try a restore with pooled reads

This example creates a database and a backup in a temporary directory. After deleting an order and restoring the backup, the count from the pooled SQL query should return to three. The last order ID comes from the parent. The existing child then reads the amounts for the second and third orders.

```python
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from nanasqlite import AsyncNanaSQLite


async def main():
    with TemporaryDirectory() as tmp:
        live = str(Path(tmp) / "orders.db")
        backup = str(Path(tmp) / "backup.db")
        async with AsyncNanaSQLite(
            live, read_pool_size=2, temp_store="file",
            max_pending_operations=4, admission_timeout=0,
        ) as db:
            orders = await db.table("orders")
            async with db.transaction():
                await orders.abatch_update({"o:01": 10, "o:02": 20, "o:03": 20})
                await db.abatch_update({"last_order": "o:03"})
            await db.abackup(backup)

            await orders.abatch_delete(["o:02"])
            await db.aset("last_order", "o:04")
            print(await db.fetch_one("SELECT count(*) FROM orders"))  # (2,)

            await db.arestore(backup)
            print(await db.fetch_one("SELECT count(*) FROM orders"))  # (3,)
            print(await db.aget("last_order"))  # o:03
            values = [v async for v in orders.aiter_values(1, after_key="o:01")]
            print(values)  # [20, 20]
            print(await db.apragma("temp_store"))  # 1
            print(db.get_admission_stats()["active"])  # 0


asyncio.run(main())
```

## Before deploying

- Only the parent's `query`, `query_with_pagination`, `fetch_one` and `fetch_all` use pooled readers outside explicit transactions. SQL on child tables or within transactions uses the main connection. `aget` uses the cache or main connection.
- Finish transactions and scans before restoring. Start a fresh iterator afterwards because earlier iterators can retain buffered rows. Calling `db.sync_db.restore(path)` bypasses pool management.
- New parent and child operations raise `NanaSQLiteTransactionError` throughout restore, including while `arestore` waits for admitted work. A timeout during that wait prevents restore from starting. If cancelled after submission, check the outcome once the worker finishes. If the pool cannot reopen, close and reopen the client and verify the stored data.
- Await each operation in an explicit transaction directly from the task that opened it. To roll back accepted entries when `batch_update_partial` returns any rejections, let an exception leave the block. V2 and `memory_first` retain their existing write-back boundaries.

If upgrading from 1.7.1 or RC1, also review the [RC2 upgrade guide](./rc2.md). See the [changelog](./changelog.md) for the full list of fixes.
