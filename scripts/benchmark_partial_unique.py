"""Run with python scripts/benchmark_partial_unique.py RC1_ROOT RC2_SRC > nana_bench.json. Uses only temporary DBs."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import apsw

sys.dont_write_bytecode = True
BASE = {f"a{i}": {"email": f"a{i}"} for i in range(500)}
WARMUPS, ROUNDS = 1, 8
VERSIONS = ("1.8.0rc1", "1.8.0rc2")


def source_digest(root):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def load(root, label, expected):
    # Both builds use relative imports. Separate module namespaces keep their classes and hooks distinct.
    spec = importlib.util.spec_from_file_location(label, root / "__init__.py", submodule_search_locations=[str(root)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[label] = mod
    spec.loader.exec_module(mod)
    if mod.__version__ != expected:
        raise ValueError((mod.__version__, expected))
    return mod


def fixture(size, collisions):
    batch, stored, rejected = {}, BASE.copy(), []
    occupied = {row["email"] for row in stored.values()}
    for i in range(size):
        key = email = f"b{i}"
        if collisions and (size == 1 or i % 8 == 1):
            email = "a0"
        elif collisions and i % 8 == 2:
            email = f"b{i - 2}"
        batch[key] = {"email": email}
        if email in occupied:
            rejected.append(key)
        else:
            stored[key] = {"email": email}
            occupied.add(email)
    return batch, stored, rejected


def trial(nana, batch, stored, rejected):
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "one.db")
        with nana.NanaSQLite(path, cache_strategy="lru", cache_size=16, json_backend="json") as db:
            for pragma in ("synchronous=FULL", "cache_size=-4096", "mmap_size=0", "max_page_count=2048"):
                db.fetch_all(f"PRAGMA {pragma}")
            for name, expected in {
                "journal_mode": "wal",
                "synchronous": 2,
                "cache_size": -4096,
                "mmap_size": 0,
                "page_size": 4096,
                "max_page_count": 2048,
            }.items():
                if db.fetch_one(f"PRAGMA {name}")[0] != expected:
                    raise RuntimeError(name)
            db.batch_update(BASE)
            db.fetch_all("PRAGMA wal_checkpoint(TRUNCATE)")
            db.add_hook(nana.UniqueHook("email", use_index=True))
            start = time.perf_counter_ns()
            errors = db.batch_update_partial(batch)
            elapsed = time.perf_counter_ns() - start
            if list(errors) != rejected or dict(db.iter_items()) != stored:
                raise AssertionError("rejection order or contents differ")
        with nana.NanaSQLite(path, json_backend="json") as reader:
            if dict(reader.iter_items()) != stored:
                raise AssertionError("reopen differs")
        return elapsed, list(errors.items())


def stats(values):
    q1, med, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {
        "median_ms": round(med / 1e6, 4),
        "q1_ms": round(q1 / 1e6, 4),
        "q3_ms": round(q3 / 1e6, 4),
        "samples_ns": values,
    }


def run():
    roots = [Path(path).resolve() / "nanasqlite" for path in sys.argv[1:]]
    if len(roots) != 2:
        raise SystemExit(__doc__)
    hashes = [source_digest(root) for root in roots]
    builds = [load(root, f"_nana_{i}", VERSIONS[i]) for i, root in enumerate(roots)]
    report = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": platform.system(),
            "arch": platform.machine(),
            "python": platform.python_version(),
            "apsw": apsw.apswversion(),
            "sqlite": apsw.sqlitelibversion(),
            "lru-dict": version("lru-dict"),
            "nana_python_sha256": dict(zip(VERSIONS, hashes)),
        },
        "operation": "V1 batch_update_partial, one indexed UniqueHook(email), plain strings, fresh keys, stdlib json",
        "database": "fresh temporary WAL/FULL file, 500 initial rows, LRU 16, SQLite cache 4096 KiB, mmap off, checkpoint before hook",
        "timing": "perf_counter_ns, one call including lazy index build and COMMIT if accepted, GC default",
        "checks": "independent expected rows before and after reopening, exact ordered error messages across builds",
        "mixed": "In each block of eight, #2 collides with a0, #3 repeats #1. Separate 1-row rejected-only control.",
        "order": "alternating RC1-first and RC2-first per pair",
        "warmup_pairs": WARMUPS,
        "measured_pairs": ROUNDS,
        "cases": [],
    }
    for size in (1, 32, 128):
        for collisions in (False, True):
            batch, stored, rejected = fixture(size, collisions)
            samples = [[], []]
            for r in range(-WARMUPS, ROUNDS):
                outcomes = []
                for i in (r % 2, 1 - r % 2):
                    elapsed, errors = trial(builds[i], batch, stored, rejected)
                    outcomes.append(errors)
                    if r >= 0:
                        samples[i].append(elapsed)
                if outcomes[0] != outcomes[1]:
                    raise AssertionError("ordered errors differ between builds")
            report["cases"].append(
                {
                    "size": size,
                    "case": ("duplicate" if size == 1 else "mixed") if collisions else "clean",
                    "rejected": len(rejected),
                    "stored": len(stored),
                    "equal": True,
                    "rc1": stats(samples[0]),
                    "rc2": stats(samples[1]),
                    "rc1_over_rc2": round(statistics.median(samples[0]) / statistics.median(samples[1]), 3),
                }
            )
    if hashes != [source_digest(root) for root in roots]:
        raise RuntimeError("Source changed while running. Retry with a stable build.")
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
