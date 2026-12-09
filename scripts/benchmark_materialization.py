"""Measure SQLite writes, dictionary snapshots and paged iteration through public APIs.

Run with NanaSQLite's dependencies installed. Select a source tree with
PYTHONPATH and run the same case in a fresh process per variant and round.

    PYTHONPATH=src PYTHONHASHSEED=0 python scripts/benchmark_materialization.py flush 100000
"""

import argparse
import gc
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
import tracemalloc


def measure(action, count, repetitions, memory, page_size):
    import apsw

    from nanasqlite import CheckHook, NanaSQLite, UniqueHook
    from nanasqlite.core import HAS_ORJSON
    from nanasqlite.core import __file__ as module_path

    values = {f"k{i:06d}": {"n": i, "text": "日本語" * 8} for i in range(count)}
    is_snapshot = action in ("bounded_snapshot", "unbounded_snapshot")
    is_write = action in ("flush", "partial_write", "partial_check_hook", "indexed_unique")
    expected_values = values
    if action == "indexed_unique":
        for key, value in values.items():
            value["email"] = f"{key}@test.example"
        seed = {f"s{key}": {"email": f"s{key}@test.example"} for key in values}
        expected_values = {**seed, **values}
    expected_pairs = sorted(values.items()) if action == "iter_items" else []
    rows = []
    checks = []
    with tempfile.TemporaryDirectory() as directory:
        snapshot_path = os.path.join(directory, "snapshot.db")
        if not is_write:
            with NanaSQLite(snapshot_path) as db:
                db.batch_update(values)
        for sample in range(repetitions + 1):
            # Each write inserts into a new database. Warmups prime the Python
            # process and use independent files, just like recorded samples.
            path = os.path.join(directory, f"write-{sample}.db") if is_write else snapshot_path
            options = {}
            if action == "flush":
                options = {"v2_mode": True, "flush_mode": "manual"}
            elif action == "bounded_snapshot":
                options = {"cache_strategy": "lru", "cache_size": 64}
            elif action == "partial_check_hook":
                options = {"hooks": [CheckHook(lambda key, value: value["n"] >= 0)]}
            elif action == "indexed_unique":
                with NanaSQLite(path) as writer:
                    writer.batch_update(seed)
                options = {"hooks": [UniqueHook("email", use_index=True)]}
            with NanaSQLite(path, **options) as db:
                if action == "flush":
                    db.batch_update(values)
                elif is_snapshot:
                    db.load_all()
                gc.collect()
                if memory:
                    tracemalloc.start()
                cpu_start = time.process_time_ns()
                wall_start = time.perf_counter_ns()
                if action == "flush":
                    db.flush(wait=True, check_errors=True)
                elif is_snapshot:
                    snapshot = db.to_dict()
                elif action == "indexed_unique":
                    db.batch_update(values)
                elif action == "iter_items":
                    expected = iter(expected_pairs)
                    for pair in db.iter_items(page_size):
                        assert pair == next(expected)
                    assert next(expected, None) is None
                else:
                    rejected = db.batch_update_partial(values)
                elapsed = time.perf_counter_ns() - wall_start
                cpu = time.process_time_ns() - cpu_start
                peak = tracemalloc.get_traced_memory()[1] if memory else None
                if memory:
                    tracemalloc.stop()
                if sample:
                    rows.append({"wall_ns": elapsed, "cpu_ns": cpu, "traced_peak_bytes": peak})
                if action == "flush":
                    assert db.get_status()["failed_count"] == 0
                elif is_snapshot:
                    assert snapshot == values
                    del snapshot
                elif action in ("partial_write", "partial_check_hook"):
                    assert rejected == {}
                checks.append({"journal": db.pragma("journal_mode"), "sync": db.pragma("synchronous")})
            if is_write:
                with sqlite3.connect(path) as persisted:
                    actual = {key: json.loads(raw) for key, raw in persisted.execute("SELECT key, value FROM data")}
                persisted.close()
                assert actual == expected_values
                del actual
    assert all(value == checks[0] for value in checks)
    return {
        "samples": rows,
        "sqlite": apsw.sqlitelibversion(),
        "apsw": apsw.apswversion(),
        "orjson": HAS_ORJSON,
        "pragma": checks[0],
        "module_path": module_path,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=(
        "flush", "bounded_snapshot", "unbounded_snapshot", "partial_write",
        "partial_check_hook", "iter_items", "indexed_unique",
    ))
    parser.add_argument("rows", type=int)
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--memory", action="store_true", help="measure Python allocations separately from timing")
    parser.add_argument("--page-size", type=int, default=1000, help="iter_items rows per page")
    args = parser.parse_args()
    if min(args.samples, args.rows, args.page_size) < 1:
        parser.error("rows, samples and page size must be positive")
    result = measure(args.action, args.rows, args.samples, args.memory, args.page_size)
    result.update({
        "python": sys.version,
        "platform": platform.platform(),
        "action": args.action,
        "rows": args.rows,
        "traced": args.memory,
    })
    if args.action == "iter_items":
        result["page_size"] = args.page_size
    for metric in ("wall_ns", "cpu_ns"):
        result[f"median_{metric}"] = statistics.median(sample[metric] for sample in result["samples"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
