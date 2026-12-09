"""Measure end-to-end v2 flush and to_dict using public APIs.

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


def measure(action, count, repetitions, memory):
    import apsw

    from nanasqlite import NanaSQLite
    from nanasqlite.core import HAS_ORJSON
    from nanasqlite.core import __file__ as module_path

    values = {f"k{i:06d}": {"n": i, "text": "日本語" * 8} for i in range(count)}
    rows = []
    checks = []
    with tempfile.TemporaryDirectory() as directory:
        snapshot_path = os.path.join(directory, "snapshot.db")
        if action != "flush":
            with NanaSQLite(snapshot_path) as db:
                db.batch_update(values)
        for sample in range(repetitions + 1):
            # Each flush inserts into a new database. Warmups prime the Python
            # process and use independent files, just like recorded samples.
            path = os.path.join(directory, f"flush-{sample}.db") if action == "flush" else snapshot_path
            options = (
                {"v2_mode": True, "flush_mode": "manual"}
                if action == "flush"
                else {"cache_strategy": "lru", "cache_size": 64}
                if action == "bounded_snapshot"
                else {}
            )
            with NanaSQLite(path, **options) as db:
                if action == "flush":
                    db.batch_update(values)
                else:
                    db.load_all()
                gc.collect()
                if memory:
                    tracemalloc.start()
                cpu_start = time.process_time_ns()
                wall_start = time.perf_counter_ns()
                if action == "flush":
                    db.flush(wait=True, check_errors=True)
                else:
                    snapshot = db.to_dict()
                elapsed = time.perf_counter_ns() - wall_start
                cpu = time.process_time_ns() - cpu_start
                peak = tracemalloc.get_traced_memory()[1] if memory else None
                if memory:
                    tracemalloc.stop()
                if sample:
                    rows.append({"wall_ns": elapsed, "cpu_ns": cpu, "traced_peak_bytes": peak})
                if action == "flush":
                    assert db.get_status()["failed_count"] == 0
                else:
                    assert snapshot == values
                    del snapshot
                checks.append({"journal": db.pragma("journal_mode"), "sync": db.pragma("synchronous")})
            if action == "flush":
                with sqlite3.connect(path) as persisted:
                    actual = {key: json.loads(raw) for key, raw in persisted.execute("SELECT key, value FROM data")}
                persisted.close()
                assert actual == values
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
    parser.add_argument("action", choices=("flush", "bounded_snapshot", "unbounded_snapshot"))
    parser.add_argument("rows", type=int)
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--memory", action="store_true", help="measure Python allocations separately from timing")
    args = parser.parse_args()
    if min(args.samples, args.rows) < 1:
        parser.error("rows and samples must be positive")
    result = measure(args.action, args.rows, args.samples, args.memory)
    result.update({
        "python": sys.version,
        "platform": platform.platform(),
        "action": args.action,
        "rows": args.rows,
        "traced": args.memory,
    })
    for metric in ("wall_ns", "cpu_ns"):
        result[f"median_{metric}"] = statistics.median(sample[metric] for sample in result["samples"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
