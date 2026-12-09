"""Compare end-to-end v2 flush and to_dict across two NanaSQLite source trees.

Run using an environment with NanaSQLite's dependencies installed.

    python scripts/benchmark_materialization.py \
        --baseline /path/to/baseline/src --candidate src > results.json
"""

import argparse
import gc
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc

CASES = (
    ("flush", 100),
    ("flush", 10_000),
    ("flush", 100_000),
    ("bounded_snapshot", 100),
    ("bounded_snapshot", 10_000),
    ("bounded_snapshot", 100_000),
    ("unbounded_snapshot", 10_000),
)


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
    parser.add_argument("--baseline")
    parser.add_argument("--candidate")
    parser.add_argument("--worker", nargs=2)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--memory", action="store_true")
    args = parser.parse_args()
    if args.worker:
        action, count = args.worker
        print(json.dumps(measure(action, int(count), args.samples, args.memory)))
        return

    if not args.baseline or not args.candidate:
        parser.error("--baseline and --candidate are required")
    if min(args.samples, args.rounds) < 1:
        parser.error("--samples and --rounds must be positive")
    variants = {"before": os.path.abspath(args.baseline), "after": os.path.abspath(args.candidate)}
    result = {"python": sys.version, "platform": platform.platform(), "cases": []}
    for action, count in CASES:
        case = {"action": action, "count": count, "time": {"before": [], "after": []}, "memory": {}}
        for round_index in range(args.rounds + 1):
            order = list(variants)
            if round_index % 2:
                order.reverse()
            memory = round_index == args.rounds
            for variant in order:
                env = {
                    **os.environ,
                    "PYTHONPATH": variants[variant],
                    "PYTHONHASHSEED": "0",
                    "NANASQLITE_SUPPRESS_MP_WARNING": "1",
                }
                command = [
                    sys.executable,
                    __file__,
                    "--worker",
                    action,
                    str(count),
                    "--samples",
                    str(1 if memory else args.samples),
                ]
                if memory:
                    command.append("--memory")
                sample = json.loads(subprocess.check_output(command, env=env, timeout=120))
                samples = sample.pop("samples")
                assert os.path.commonpath([variants[variant], sample["module_path"]]) == variants[variant]
                case.setdefault("environment", {})[variant] = sample
                if memory:
                    case["memory"][variant] = samples[0]["traced_peak_bytes"]
                else:
                    case["time"][variant].extend(samples)
        for metric in ("wall_ns", "cpu_ns"):
            case[f"median_{metric}"] = {
                variant: statistics.median(row[metric] for row in case["time"][variant]) for variant in variants
            }
        print(action, count, case["median_wall_ns"], case["median_cpu_ns"], case["memory"], file=sys.stderr, flush=True)
        result["cases"].append(case)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
