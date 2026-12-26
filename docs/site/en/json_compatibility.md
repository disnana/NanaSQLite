# Choosing a JSON backend

**NanaSQLite 1.8.0** supports `json_backend` on both `NanaSQLite` and `AsyncNanaSQLite`. The default keeps the existing automatic selection. To keep serialization consistent across deployments, specify the same backend when opening each instance.

| Setting | Selected backend | When to use it |
| --- | --- | --- |
| `"auto"` (default) | `orjson` if importable, otherwise standard `json` | Retain the existing environment-dependent choice |
| `"json"` | Python’s standard `json` | Use standard conversion rules regardless of installed extras |
| `"orjson"` | `orjson` | Require its conversions or measured behavior and detect missing installations |

Check the read-only `db.json_backend` property for the selected name (`"json"` or `"orjson"`). Children created with `table()` inherit the parent's choice. `nanasqlite.HAS_ORJSON` only reports whether the package can be imported, so it can be `True` even if you selected `"json"`. An explicit `"orjson"` request raises `ImportError` if unavailable. Invalid settings raise `NanaSQLiteValidationError`.

```python
from nanasqlite import HAS_ORJSON, NanaSQLite

with NanaSQLite(":memory:") as db:
    assert db.json_backend == ("orjson" if HAS_ORJSON else "json")

if HAS_ORJSON:
    with NanaSQLite(":memory:", json_backend="orjson") as db:
        assert db.json_backend == "orjson"
```

## Dependencies and advisories

The `[speed]`, `[dev]` and `[all]` extras still include `orjson`. Other packages may also install it and affect the result of `"auto"`. Selecting `json_backend="json"` controls reads and writes for one instance. It leaves installed packages and other applications unchanged.

NanaSQLite 1.8.0 includes `orjson` 3.13.0 in its `[speed]`, `[dev]` and `[all]` extras. Four known OSV advisories list this version as affected. For workloads that process untrusted JSON, explicitly set `json_backend="json"` instead of relying on `"auto"`. The standard backend does not automatically convert values such as `datetime`, so convert them before writing. When a fix becomes available, confirm which advisories it addresses, update the dependency and retest compatibility and performance.

[PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) · [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) · [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) · [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406)

## Use standard json

This example converts a timestamp and a large ID to strings, checks for non-finite numbers and uses `get_fresh()` to verify the types after reading back from SQLite.

```python
from datetime import datetime, timezone
import json

from nanasqlite import NanaSQLite

event = {
    "at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
    "id": str(2**64),
    "amount": 12.5,
}
json.dumps(event, allow_nan=False)

with NanaSQLite(":memory:", json_backend="json") as db:
    assert db.json_backend == "json"
    events = db.table("events")
    assert events.json_backend == db.json_backend
    events["first"] = event
    saved = events.get_fresh("first")
    assert saved == event
    assert datetime.fromisoformat(saved["at"]).tzinfo == timezone.utc
```

### Async example

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:", json_backend="json") as db:
        events = await db.table("events")
        assert events.json_backend == db.json_backend == "json"
        await events.aset("first", {"amount": 12.5})
        assert await events.get_fresh("first") == {"amount": 12.5}

asyncio.run(main())
```

## Before switching backends

Changing the selection does not migrate or rewrite existing database files. Standard JSON within both backends' supported ranges remains readable. Encrypted values require the same mode and key. A date previously stored as a string or a value converted to `null` retains its stored representation.

| Input | Differences and precautions |
| --- | --- |
| Dates, UUIDs, dataclasses | For values that `orjson` converts automatically, prepare standard JSON with `datetime.isoformat()`, `str(uuid)` or `dataclasses.asdict()`. Check nested values too. |
| Whitespace and bytes | Standard `json.dumps(value, ensure_ascii=False)` adds spaces after `,` and `:`. `orjson` omits them. Rewriting a value can change its byte length or hash. |
| `NaN` and infinities | `orjson` emits `null`. Standard defaults emit `NaN`, `Infinity` or `-Infinity`. For strict JSON or SQLite JSON functions, validate with `allow_nan=False` as above or explicitly map these values to `None`. |
| Large integers | `orjson` limits integer writes to a 64-bit range. Standard `json` accepts larger integers subject to Python’s digit limits. Consumers may lose precision. Store IDs as strings when every digit matters. |
| Dictionary keys inside a value | `orjson` requires strings by default. Standard `json` converts some keys, including integers, to strings. Keys `1` and `"1"` collide and one entry is lost on readback. Check types and collisions before conversion. |

### Upgrading from 1.7.1

1. Record whether the current application has `orjson` installed, note its version and create a [backup](./operations.md). A dependency change can alter the selection made by `"auto"`.
2. Open the copy with 1.8.0 and check `db.json_backend`. Compare the types and values of representative records using `get_fresh()`. For supported v1 immediate-persistence settings, a [snapshot read](./snapshot_reads.md) can check several keys together.
3. Write test values to the copy, close it and reopen it. If the old application will keep reading the same database, confirm it can read the new values too.

## Compare size and performance

Record package versions and `db.json_backend`. Measure writes, readback and storage size with representative data. Keep Python and APSW versions, encryption, cache state and transaction size comparable. Measure cache hits separately from reads that go to SQLite. Rerun benchmarks when you change versions.

[Python json documentation](https://docs.python.org/3/library/json.html) · [Performance tuning](./performance_tuning.md) · [Changelog](./changelog.md)
