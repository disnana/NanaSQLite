"""
NanaSQLite v2 Engine: Background worker for high-performance, non-blocking SQLite persistence.

This module implements the core "hybrid lane" architecture for v2:
- Lane 1 (KVS Normal Lane): A staging dictionary for write coalescing.
- Lane 2 (Strict Lane): A priority queue for explicitly ordered SQL tasks.

Features:
- 4 Flush Modes: immediate, count, time, manual.
- Write Coalescing: Multiple writes to the same key are merged before hitting the disk.
- Sequence ID: Prevents priority queue crashes when timestamps collide.
- Chunk Flushing: Breaks down large buffers into smaller transactions.
- Dead Letter Queue (DLQ): Isolates corrupt data to prevent poison pill scenarios.
- Graceful Shutdown: Ensures data is flushed via atexit.
"""

from __future__ import annotations

import atexit
import contextlib
import itertools
import logging
import math
import queue
import re
import threading
import time
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Literal

import apsw

from .exceptions import NanaSQLiteClosedError, NanaSQLiteDatabaseError
from .sql_utils import kvs_upsert_sql

logger = logging.getLogger(__name__)

# SEC-02: Module-level pre-compiled regex patterns for table name validation.
# Quoted form   e.g. "data"  — inner name must be a strict SQL identifier.
# Unquoted form e.g.  data   — same constraint, no surrounding quotes.
_QUOTED_TABLE_NAME_RE = re.compile(r'^"[a-zA-Z_][a-zA-Z0-9_]*"$')
_UNQUOTED_TABLE_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

# Task types for the strict lane
TASK_EXECUTE = "execute"
TASK_EXECUTEMANY = "executemany"


def _is_safe_table_name(table_name: str) -> bool:
    """Return True when table_name is a sanitized quoted or plain identifier."""
    return bool(_QUOTED_TABLE_NAME_RE.fullmatch(table_name) or _UNQUOTED_TABLE_NAME_RE.fullmatch(table_name))


_cached_safe_table_name = lru_cache(maxsize=128)(_is_safe_table_name)


def _validate_table_name(table_name: str) -> None:
    """Validate table_name before it is interpolated into v2 SQL fragments."""
    # Repeated writes normally share a short, immutable table identifier.
    check = _cached_safe_table_name if type(table_name) is str and len(table_name) <= 128 else _is_safe_table_name
    if not check(table_name):
        raise ValueError(f"Invalid or unsafe table name: {table_name}")


@dataclass(order=True)
class StrictTask:
    """A single task for the strict/raw SQL lane (Lane 2)."""

    priority: int
    sequence_id: int
    task_type: str = field(compare=False)
    sql: str = field(compare=False)
    parameters: tuple | list | dict | None = field(compare=False)
    # Future-proof: Callback for when the task is successfully executed in the background
    on_success: Callable | None = field(compare=False, default=None)
    on_error: Callable[[Exception], None] | None = field(compare=False, default=None)
    queued_at: float = field(compare=False, default_factory=time.monotonic)
    returning_rows: list[tuple] | None = field(compare=False, default=None)


@dataclass
class DLQEntry:
    """A single entry in the Dead Letter Queue (DLQ).

    QUAL-02: typed dataclass replaces the untyped ``tuple[str, Any, float]``
    with a typed container, so mypy can check the DLQ structure and metadata
    fields. The payload field ``item`` remains intentionally typed as ``Any``
    because DLQ entries may contain heterogeneous values.

    .. warning:: **SEC-01: DLQ payload exposure risk**

        ``item`` may contain serialised KVS values (``op["value"]``).  For
        databases that are **not** encrypted, calling :meth:`V2Engine.get_dlq`
        exposes plaintext values to any code that receives the returned list.
        Be careful when forwarding DLQ entries to logging systems, monitoring
        pipelines, or external error trackers:

        * Do **not** log the full ``item`` field in production when the database
          is unencrypted.
        * Prefer logging only ``error_msg`` and ``timestamp`` for observability,
          and process ``item`` separately in a trusted context if retry is
          needed.
    """

    error_msg: str
    item: Any
    timestamp: float


class V2Engine:
    """
    Background flush engine for NanaSQLite v2 mode.
    Handles offloading I/O to a single dedicated thread.
    """

    def __init__(
        self,
        connection: apsw.Connection,
        table_name: str,
        flush_mode: Literal["immediate", "count", "time", "manual"] = "immediate",
        flush_interval: float = 3.0,
        flush_count: int = 100,
        max_chunk_size: int = 1000,
        max_dlq_size: int | None = 1000,
        serialize_func: Callable[[Any], str | bytes] | None = None,
        enable_metrics: bool = False,
        shared_lock: threading.RLock | None = None,
    ):
        self._connection = connection

        # SEC-02: Ensure table_name is a valid SQL identifier to prevent SQL injection.
        # core.py always passes a double-quoted identifier (e.g. '"data"') produced by
        # _sanitize_identifier().  We accept the quoted form and validate the inner name
        # strictly (alphanumeric + underscore, no embedded quotes).  Unquoted identifiers
        # are also accepted for direct V2Engine usage in tests / external callers.
        _validate_table_name(table_name)

        self._table_name = table_name

        # Serialization function injected from core.py
        self._serialize = serialize_func if serialize_func else str
        self._shared_lock = shared_lock

        # Flush Settings
        if flush_mode not in ("immediate", "count", "time", "manual"):
            raise ValueError(f"Invalid flush_mode: {flush_mode}")
        if (
            isinstance(flush_interval, bool)
            or not isinstance(flush_interval, (int, float))
            or not math.isfinite(flush_interval)
            or flush_interval <= 0
        ):
            raise ValueError("flush_interval must be a positive finite number")
        if isinstance(flush_count, bool) or not isinstance(flush_count, int) or flush_count <= 0:
            raise ValueError("flush_count must be a positive integer")
        if isinstance(max_chunk_size, bool) or not isinstance(max_chunk_size, int) or max_chunk_size <= 0:
            raise ValueError("max_chunk_size must be a positive integer")
        self._flush_mode = flush_mode
        self._flush_on_write = flush_mode in ("immediate", "count")
        self._flush_interval = flush_interval
        self._flush_count = flush_count
        self._max_chunk_size = max_chunk_size
        if max_dlq_size is not None and (
            isinstance(max_dlq_size, bool) or not isinstance(max_dlq_size, int) or max_dlq_size <= 0
        ):
            raise ValueError("max_dlq_size must be None or a positive integer")
        self._max_dlq_size = max_dlq_size

        # Lane 1: KVS Normal Lane (Staging Buffer)
        # Structure: {(table_name, key): {"action": "set"|"delete", "value": ...}}
        self._staging_lock = threading.Lock()
        self._staging_buffer: dict[tuple[str, str], dict[str, Any]] = {}
        self._staging_changes = 0  # Track number of mutations since last flush
        self._staging_since: float | None = None
        # F-002 fix: flushing buffer holds items that have been moved out of
        # staging but not yet committed to the DB.  kvs_get_staging() consults
        # both buffers so that readers never see a "gap" between the two states.
        self._flushing_buffer: dict[tuple[str, str], dict[str, Any]] = {}

        # Lane 2: Strict / Raw SQL Lane (Priority Queue)
        self._strict_queue: queue.PriorityQueue[StrictTask] = queue.PriorityQueue()
        self._sequence_counter = itertools.count()

        # Dead Letter Queue (DLQ)
        # Stores keys that poisoned the batch, or StrictTasks that failed.
        # See DLQEntry for the payload shape and the SEC-01 security notice.
        self.dlq: list[DLQEntry] = []
        self._dlq_lock = threading.Lock()
        self._dlq_dropped = 0
        self._failure_count = 0
        self._last_failure_time: float | None = None
        self._last_success_time: float | None = None
        self._flush_active = False

        # Threading/Worker state
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="NanaSQLite-v2Engine")
        self._running = True
        self._shutdown_complete = threading.Event()
        self._flush_event = threading.Event()
        self._timer_thread: threading.Thread | None = None

        # Metrics
        self._enable_metrics = enable_metrics
        self._metrics_lock = threading.Lock()
        self._metrics: dict[str, Any] = {
            "flush_count": 0,
            "kvs_items_flushed": 0,
            "strict_tasks_executed": 0,
            "dlq_errors": 0,
            "last_flush_time": None,
            "total_flush_time_ms": 0.0,
        }
        # Guard against unbounded queue growth: only one _perform_flush may be
        # pending in the executor at any time.  flush() is called on the hot
        # path (every write in "immediate" mode), so submitting one future per
        # write would pile up thousands of queued tasks and make
        # shutdown(wait=True) block for a long time.
        self._flush_pending = threading.Lock()
        # Serialize a manual caller doing its own KVS flush with the executor and shutdown.
        self._drain_lock = threading.Lock()

        # Start timer if time mode
        if self._flush_mode == "time":
            self._start_timer()

        # Register cleanup on exit
        atexit.register(self.shutdown)

    def _start_timer(self) -> None:
        """Starts the background timer thread for 'time' mode."""

        def _timer_loop() -> None:
            while self._running:
                # wait returns True if event is set, False if timeout.
                # If we timeout, it means it's time to flush.
                interrupted = self._flush_event.wait(self._flush_interval)
                if not self._running:
                    break
                if not interrupted:
                    self.flush()
                else:
                    self._flush_event.clear()

        self._timer_thread = threading.Thread(target=_timer_loop, daemon=True, name="NanaSQLite-v2Timer")
        self._timer_thread.start()

    def _add_to_dlq(self, error_msg: str, item: Any) -> None:
        """Adds a failed item to the Dead Letter Queue.

        .. warning:: **SEC-01 — payload exposure**
            ``item`` for KVS failures contains ``((table_name, key), op)`` where
            ``op["value"]`` is the *serialised* (but not necessarily encrypted)
            value.  Do not log ``item`` in production for unencrypted databases.
            See :class:`DLQEntry` for the full security notice.
        """
        # Serialize failure publication with new writes and retries. A newer
        # staged operation must win even if it arrived while this row failed.
        with self._staging_lock, self._dlq_lock:
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], dict):
                table_key, op = item
                newer = self._staging_buffer.get(table_key)
                if newer is not None and newer is not op:
                    op["superseded"] = True
            self._failure_count += 1
            self._last_failure_time = time.time()
            if self._max_dlq_size is not None and len(self.dlq) >= self._max_dlq_size:
                self.dlq.pop(0)
                self._dlq_dropped += 1
                logger.warning(
                    "NanaSQLite DLQ full (max=%d); evicting oldest entry",
                    self._max_dlq_size,
                )
            self.dlq.append(DLQEntry(error_msg=error_msg, item=item, timestamp=time.time()))
        if self._enable_metrics:
            with self._metrics_lock:
                self._metrics["dlq_errors"] += 1
        logger.error("NanaSQLite write failed; inspect get_dlq() in a trusted context")

    # ==================== KVS Lane (Lane 1) Public API ====================

    def _supersede_failed_write(self, table_key: tuple[str, str]) -> None:
        """Called under staging lock; only the failure path scans the bounded DLQ."""
        in_flight = self._flushing_buffer.get(table_key)
        if in_flight is not None:
            in_flight["superseded"] = True
        if self.dlq:
            with self._dlq_lock:
                for entry in self.dlq:
                    item = entry.item
                    if isinstance(item, tuple) and len(item) == 2 and item[0] == table_key:
                        item[1]["superseded"] = True

    def kvs_set(
        self, table_name: str, key: str, value: Any, *, publish: Callable[[str, Any], None] | None = None
    ) -> None:
        """Queue a set operation in the staging buffer."""
        _validate_table_name(table_name)
        # Serialize immediately on the calling thread to catch type errors early
        # and prevent slow serialization during the flush transaction.
        serialized_value = self._serialize(value)

        with self._staging_lock:
            self._check_running()
            self._stage_encoded(table_name, key, serialized_value)
            if publish is not None:
                publish(key, value)

        if self._flush_on_write:
            self._check_auto_flush()

    def _stage_encoded(self, table_name: str, key: str, encoded: str | bytes) -> None:
        """Called under the staging lock for both single and bulk writes."""
        if self._flushing_buffer or self.dlq:
            self._supersede_failed_write((table_name, key))
        if not self._staging_buffer:
            self._staging_since = time.monotonic()
        self._staging_buffer[(table_name, key)] = {"action": "set", "value": encoded}
        self._staging_changes += 1

    def kvs_set_prepared(
        self, table_name: str, params: list[tuple[str, str | bytes]], values: dict[str, Any],
        *, publish: Callable[[str, Any], None] | None = None,
    ) -> None:
        """Stage a fully serialized batch before permitting a flush to take it."""
        _validate_table_name(table_name)
        with self._staging_lock:
            self._check_running()
            for key, encoded in params:
                self._stage_encoded(table_name, key, encoded)
                if publish is not None:
                    publish(key, values[key])

        if self._flush_on_write:
            self._check_auto_flush()

    def kvs_delete(
        self, table_name: str, key: str, *, publish: Callable[[str], None] | None = None
    ) -> None:
        """Queue a delete operation in the staging buffer."""
        _validate_table_name(table_name)
        with self._staging_lock:
            self._check_running()
            if self._flushing_buffer or self.dlq:
                self._supersede_failed_write((table_name, key))
            if not self._staging_buffer:
                self._staging_since = time.monotonic()
            self._staging_buffer[(table_name, key)] = {"action": "delete"}
            self._staging_changes += 1
            if publish is not None:
                publish(key)

        if self._flush_on_write:
            self._check_auto_flush()

    def kvs_get_staging(self, table_name: str, key: str) -> dict[str, Any] | None:
        """Read a single item from the staging buffer or the flushing buffer.

        F-002 fix: also checks _flushing_buffer so that callers see a
        consistent view of the data even while a flush is in progress
        (i.e. after _staging_buffer has been swapped out but before the
        DB transaction commits).
        """
        _validate_table_name(table_name)
        with self._staging_lock:
            return self._current_kvs_operation((table_name, key))

    def _current_kvs_operation(self, table_key: tuple[str, str]) -> dict[str, Any] | None:
        operation = self._staging_buffer.get(table_key)
        return operation if operation is not None else self._flushing_buffer.get(table_key)

    def pending_table_operations(self, table_name: str) -> dict[str, dict[str, Any]]:
        """Snapshot accepted KVS changes while the caller holds the connection lock."""
        with self._staging_lock:
            return {
                key: operation
                for buffer in (self._flushing_buffer, self._staging_buffer)
                for (table, key), operation in buffer.items() if table == table_name
            }

    def publish_cache_read(
        self,
        table_name: str,
        key: str,
        operation: dict[str, Any] | None,
        publish: Callable[..., None],
        *args: Any,
    ) -> bool:
        """Publish a read only if the staging entry it observed is still current.

        The caller holds the connection lock, keeping committed data stable
        until the cache update. None represents a read from SQLite.
        """
        with self._staging_lock:
            if self._current_kvs_operation((table_name, key)) is not operation:
                return False
            publish(key, *args)
            return True

    def publish_cache_reads(
        self,
        table_name: str,
        keys: Collection[str],
        values: dict[str, Any],
        publish: Callable[[dict[str, Any]], None],
        mark_missing: Callable[[str], None],
    ) -> None:
        """Publish a chunk of SQLite results under one acquisition of the staging lock."""
        with self._staging_lock:
            if not self._staging_buffer and not self._flushing_buffer:
                publish(values)
                if len(values) != len(keys):
                    for key in keys:
                        if key not in values:
                            mark_missing(key)
                return

            current = self._current_kvs_operation
            publish({key: value for key, value in values.items() if current((table_name, key)) is None})
            for key in keys:
                if key not in values and current((table_name, key)) is None:
                    mark_missing(key)

    def _check_auto_flush(self) -> None:
        """Trigger auto-flush based on the current mode."""
        if self._flush_mode == "immediate":
            self.flush()
        elif self._flush_mode == "count":
            with self._staging_lock:
                current_count = self._staging_changes
            if current_count >= self._flush_count:
                self.flush()

    # ==================== Strict Lane (Lane 2) Public API ====================

    def enqueue_strict_task(
        self,
        task_type: Literal["execute", "executemany"],
        sql: str,
        parameters: tuple | list | dict | None = None,
        priority: int = 10,
        on_success: Callable | None = None,
        on_error: Callable[[Exception], None] | None = None,
        returning_rows: list[tuple] | None = None,
    ) -> None:
        """
        Enqueue a strict ordering task (raw SQL or strict insert/delete).
        priority: lower number = higher priority. Default 10.
        """
        task = StrictTask(
            priority=priority,
            sequence_id=next(self._sequence_counter),
            task_type=task_type,
            sql=sql,
            parameters=parameters,
            on_success=on_success,
            on_error=on_error,
            returning_rows=returning_rows,
        )
        with self._staging_lock:
            self._check_running()
            self._strict_queue.put(task)

        # Strict tasks must always trigger a flush immediately, regardless of
        # the configured flush_mode.  Both execute() and execute_many() use
        # event.wait() (with no timeout) to synchronously await the task's
        # completion callback; if we skip the flush here the caller hangs
        # forever in count/time/manual modes.
        self.flush()

    # ==================== Flush / Sync API ====================

    def _check_running(self) -> None:
        if not self._running:
            raise NanaSQLiteClosedError("V2 engine is closed")

    def flush(self, wait: bool = False, *, check_errors: bool = False, skip_if_idle: bool = False) -> None:
        """Schedule a flush and optionally wait for successful persistence."""
        if check_errors and not wait:
            raise ValueError("check_errors requires wait=True")

        with self._staging_lock:
            if not wait and not self._running:
                return
            self._check_running()
            if skip_if_idle and not check_errors and not self._staging_buffer and self._strict_queue.empty():
                # The worker marks itself active before removing any staged
                # work; a task already taken from either lane is still covered.
                with self._dlq_lock:
                    if not self._flush_active:
                        return
            if check_errors:
                with self._dlq_lock:
                    failures_before = self._failure_count
            if self._flush_mode == "time":
                self._flush_event.set()
                if not wait and not self._staging_buffer and self._strict_queue.empty():
                    return

            # A manual caller already waiting for persistence can do its own
            # KVS I/O. Never overtake queued work or run strict SQL callbacks
            # on the caller. All waits for the drain lock happen outside staging.
            inline = (
                wait and self._flush_mode == "manual" and bool(self._staging_buffer)
                and self._strict_queue.empty() and not self._flush_pending.locked()
                and self._drain_lock.acquire(blocking=False)
            )
            future = None
            if not inline:
                if self._flush_pending.acquire(blocking=False):
                    try:
                        self._queued_flush = self._worker.submit(self._run_flush)
                    except BaseException:
                        self._flush_pending.release()
                        raise
                future = self._queued_flush

        if inline:
            try:
                self._flush_with_status(background=False)
            finally:
                self._drain_lock.release()
        elif wait and future is not None:
            future.result()
        if check_errors:
            with self._dlq_lock:
                unresolved = any(
                    isinstance(entry.item, StrictTask) or not entry.item[1].get("superseded", False)
                    for entry in self.dlq
                )
                if self._failure_count != failures_before or unresolved or self._dlq_dropped:
                    raise NanaSQLiteDatabaseError("v2 flush has unresolved write failures")

    def _run_flush(self) -> None:
        with self._drain_lock:
            self._flush_with_status(background=True)

    def _flush_with_status(self, *, background: bool) -> None:
        with self._staging_lock:
            if background:
                # Subsequent writes can now schedule one follow-up flush.
                self._flush_pending.release()
            had_work = bool(self._staging_buffer)
        had_work = had_work or not self._strict_queue.empty()
        with self._dlq_lock:
            failures_before = self._failure_count
            self._flush_active = True
        try:
            self._perform_flush(process_strict=background)
        except Exception:
            with self._dlq_lock:
                self._failure_count += 1
                self._last_failure_time = time.time()
            raise
        else:
            with self._dlq_lock:
                if had_work and self._failure_count == failures_before:
                    self._last_success_time = time.time()
        finally:
            with self._dlq_lock:
                self._flush_active = False

    def _perform_flush(self, *, process_strict: bool = True) -> None:
        """Persist a KVS snapshot in chunks, then optionally drain the strict SQL queue."""
        start_time = time.time() if self._enable_metrics else 0.0

        # 1. Capture current snapshot of staging buffer and move it to
        # _flushing_buffer so that kvs_get_staging() can still serve reads
        # while the DB transaction is in progress (F-002 fix).
        with self._staging_lock:
            current_buffer = self._staging_buffer
            self._staging_buffer = {}
            self._staging_changes = 0
            self._staging_since = None
            # Publish as flushing_buffer while the DB write is in flight.
            self._flushing_buffer = current_buffer

        # The detached buffer's keys are stable while concurrent writes go to
        # staging. Materialize entries by transaction instead of copying the buffer.
        kvs_items = iter(current_buffer.items())
        chunk_size = min(self._max_chunk_size, len(current_buffer))
        while chunk := list(itertools.islice(kvs_items, chunk_size)):
            # Create a localized transaction per chunk
            try:
                try:
                    self._process_kvs_chunk(chunk)
                except apsw.BusyError:
                    time.sleep(0.005)
                    self._process_kvs_chunk(chunk)
            except apsw.BusyError as e:
                for item in chunk:
                    self._add_to_dlq(f"KVS chunk remained busy: {e}", item)
            except Exception as e:
                # If a chunk fails, we enter a recovery mode for that specific chunk
                logger.warning(
                    "NanaSQLite v2 Engine: Chunk transaction failed, entering DLQ recovery. Error type: %s",
                    type(e).__name__,
                )
                self._recover_chunk_via_dlq(chunk)

        # F-002 fix: all chunks have been committed (or sent to DLQ).
        # Clear the flushing buffer so stale entries do not shadow future reads.
        with self._staging_lock:
            self._flushing_buffer = {}

        if process_strict:
            self._process_all_strict_tasks()

        if self._enable_metrics:
            flush_duration_ms = (time.time() - start_time) * 1000
            current_time = time.time()
            with self._metrics_lock:
                self._metrics["flush_count"] += 1
                self._metrics["last_flush_time"] = current_time
                self._metrics["total_flush_time_ms"] += flush_duration_ms

    def _process_kvs_chunk(self, kvs_chunk: list[tuple[tuple[str, str], dict[str, Any]]]) -> None:
        """Process a single KVS chunk in its own transaction."""
        table_ops: dict[str, dict[str, list]] = {}

        for (table_name, key), op in kvs_chunk:
            ops = table_ops.get(table_name)
            if ops is None:
                _validate_table_name(table_name)
                ops = {"sets": [], "deletes": []}
                table_ops[table_name] = ops
            if op["action"] == "set":
                ops["sets"].append((key, op["value"]))
            elif op["action"] == "delete":
                ops["deletes"].append((key,))

        cursor = self._connection.cursor()
        lock_acquired = False
        if self._shared_lock is not None:
            self._shared_lock.acquire()
            lock_acquired = True

        try:
            cursor.execute("BEGIN IMMEDIATE TRANSACTION;")
            try:
                flushed_count = 0
                for table_name, ops in table_ops.items():
                    sets = ops["sets"]
                    deletes = ops["deletes"]
                    if sets:
                        cursor.executemany(kvs_upsert_sql(table_name), sets)
                    if deletes:
                        cursor.executemany(
                            f"DELETE FROM {table_name} WHERE key = ?",  # nosec
                            deletes,
                        )
                    flushed_count += len(sets) + len(deletes)

                cursor.execute("COMMIT;")
                if self._enable_metrics:
                    with self._metrics_lock:
                        self._metrics["kvs_items_flushed"] += flushed_count
            except Exception:
                if not self._connection.getautocommit():
                    with contextlib.suppress(apsw.Error):
                        cursor.execute("ROLLBACK;")
                raise
        finally:
            if lock_acquired and self._shared_lock is not None:
                self._shared_lock.release()

    def _process_all_strict_tasks(self) -> None:
        """Process all pending tasks in the strict priority queue. Each task gets its own transaction."""
        cursor = self._connection.cursor()
        while not self._strict_queue.empty():
            try:
                task: StrictTask = self._strict_queue.get_nowait()
            except queue.Empty:
                break

            lock_acquired = False
            if self._shared_lock is not None:
                self._shared_lock.acquire()
                lock_acquired = True

            try:
                cursor.execute("BEGIN IMMEDIATE TRANSACTION;")
                try:
                    if task.task_type == TASK_EXECUTE:
                        if task.parameters:
                            cursor.execute(task.sql, task.parameters)
                        else:
                            cursor.execute(task.sql)
                        if task.returning_rows is not None:
                            # Finish RETURNING before COMMIT. Replace rows on DLQ retry.
                            task.returning_rows[:] = cursor.fetchall()
                    elif task.task_type == TASK_EXECUTEMANY:
                        cursor.executemany(task.sql, task.parameters)  # type: ignore

                    cursor.execute("COMMIT;")
                    if self._enable_metrics:
                        with self._metrics_lock:
                            self._metrics["strict_tasks_executed"] += 1

                    if task.on_success:
                        try:
                            task.on_success()
                        except Exception as cb_err:
                            logger.error("Error in on_success callback: %s", type(cb_err).__name__)

                except Exception as e:
                    cursor.execute("ROLLBACK;")
                    if task.on_error:
                        try:
                            task.on_error(e)
                        except Exception as handler_err:
                            logger.error("Error in on_error callback: %s", type(handler_err).__name__)
                    self._add_to_dlq(f"StrictTask failed: {e}", task)

            except Exception as e:
                # BEGIN IMMEDIATE TRANSACTION failed (e.g., BusyError)
                if task.on_error:
                    try:
                        task.on_error(e)
                    except Exception as handler_err:
                        logger.error("Error in on_error callback: %s", type(handler_err).__name__)
                self._add_to_dlq(f"StrictTask transaction start failed: {e}", task)

            finally:
                if lock_acquired and self._shared_lock is not None:
                    self._shared_lock.release()

    def _recover_chunk_via_dlq(self, failed_kvs_chunk: list[tuple[tuple[str, str], dict[str, Any]]]) -> None:
        """
        When a chunk flush fails (due to a poison pill in KVS data), process it row-by-row.
        If a row fails, put it in the DLQ and continue.
        """
        cursor = self._connection.cursor()
        lock_acquired = False
        if self._shared_lock is not None:
            self._shared_lock.acquire()
            lock_acquired = True

        try:
            for (table_name, key), op in failed_kvs_chunk:
                if not _is_safe_table_name(table_name):
                    self._add_to_dlq(
                        f"KVS Poison Pill row '{key}' has unsafe table name: {table_name}",
                        ((table_name, key), op),
                    )
                    continue
                started = False
                try:
                    cursor.execute("BEGIN IMMEDIATE TRANSACTION;")
                    started = True
                    if op["action"] == "set":
                        cursor.execute(kvs_upsert_sql(table_name), (key, op["value"]))
                    elif op["action"] == "delete":
                        cursor.execute(f"DELETE FROM {table_name} WHERE key = ?", (key,))  # nosec

                    cursor.execute("COMMIT;")
                    if self._enable_metrics:
                        with self._metrics_lock:
                            self._metrics["kvs_items_flushed"] += 1
                except Exception as e:
                    # BEGIN can fail under a real writer lock. Rolling back a
                    # transaction that never started hides the original error
                    # and prevents the remaining failed rows reaching the DLQ.
                    if started and not self._connection.getautocommit():
                        with contextlib.suppress(apsw.Error):
                            cursor.execute("ROLLBACK;")
                    self._add_to_dlq(f"KVS Poison Pill row '{key}' failed: {e}", ((table_name, key), op))
        finally:
            if lock_acquired and self._shared_lock is not None:
                self._shared_lock.release()

    def get_dlq(self) -> list[dict[str, Any]]:
        """Return a copy of the Dead Letter Queue for inspection.

        Each entry is a dict with the following keys:

        - ``"error"`` (*str*): human-readable error description (may contain secrets).
        - ``"item"`` (*Any*): the failed payload.  For KVS failures this is
          ``((table_name, key), op)`` where ``op["value"]`` is the serialised
          (possibly plaintext) database value.  See :class:`DLQEntry` for the
          full **SEC-01** security notice before forwarding this data to logs
          or monitoring systems.
        - ``"timestamp"`` (*float*): ``time.time()`` at the time of failure.
        """
        with self._dlq_lock:
            return [{"error": e.error_msg, "item": e.item, "timestamp": e.timestamp} for e in self.dlq]

    def get_dlq_summary(self) -> list[dict[str, Any]]:
        """Return a **safe** summary of the Dead Letter Queue without payload data.

        Unlike :meth:`get_dlq`, this method omits the ``"item"`` field, making
        it safe to pass to logging systems, monitoring pipelines, or external
        APIs without risking exposure of plaintext database values.

        Each entry contains only:

        - ``"error"`` (*str*): fixed code ``write_failed``, never raw exception text.
        - ``"timestamp"`` (*float*): ``time.time()`` at the time of failure.

        .. note:: **B6 — DLQ payload exposure fix**
            Use this method instead of :meth:`get_dlq` in any context where
            the output may be forwarded to untrusted consumers.
        """
        with self._dlq_lock:
            # Exception text can contain SQL, keys or application values too.
            return [{"error": "write_failed", "timestamp": e.timestamp} for e in self.dlq]

    def get_status(self) -> dict[str, Any]:
        """Payload-free, best-effort engine snapshot, independent of metrics.

        Counts describe distinct staged KVS keys and queued SQL tasks. A running
        flush may include SQL work already removed from the queue. Components
        are sampled under separate locks; this is not a durability barrier.
        """
        with self._staging_lock:
            pending = len(self._staging_buffer)
            flushing = len(self._flushing_buffer)
            oldest = self._staging_since
        # Only diagnostics traverse the priority queue; enqueue stays O(log n).
        with self._strict_queue.mutex:
            queued_sql = len(self._strict_queue.queue)
            for task in self._strict_queue.queue:
                oldest = task.queued_at if oldest is None else min(oldest, task.queued_at)
        age = max(0.0, time.monotonic() - oldest) if oldest is not None else None
        with self._dlq_lock:
            return {
                "mode": "write_back",
                "pending_kvs_count": pending,
                "flushing_kvs_count": flushing,
                "pending_sql_count": queued_sql,
                "oldest_pending_age_seconds": age,
                "flush_active": self._flush_active,
                "failed_count": len(self.dlq),
                "failure_count": self._failure_count,
                "dropped_failure_count": self._dlq_dropped,
                "last_failure_time": self._last_failure_time,
                "last_successful_flush_time": self._last_success_time,
            }

    def retry_dlq(self) -> None:
        """
        Move all items from DLQ back to their respective lanes for retry.
        Note: KVS items are moved back to the staging buffer,
        and StrictTasks are re-enqueued.
        """
        with self._staging_lock, self._dlq_lock:
            self._check_running()
            items = list(self.dlq)
            self.dlq.clear()

            for entry in items:
                item = entry.item
                if isinstance(item, StrictTask):
                    item.queued_at = time.monotonic()
                    self._strict_queue.put(item)
                elif isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], dict) and "action" in item[1]:
                    # It's a KVS row ((table_name, key), op)
                    table_key, op = item
                    if op.get("superseded"):
                        continue
                    if not self._staging_buffer:
                        self._staging_since = time.monotonic()
                    self._staging_buffer[table_key] = op
                    self._staging_changes += 1
                else:
                    logger.warning("NanaSQLite v2 Engine: Unknown item type in DLQ, cannot retry")

        self._check_auto_flush()

    def clear_dlq(self) -> None:
        """Clear all items from the Dead Letter Queue."""
        with self._dlq_lock:
            self.dlq.clear()

    def get_metrics(self) -> dict[str, Any]:
        """Return the current metrics if enabled."""
        if not self._enable_metrics:
            return {}
        with self._metrics_lock:
            metrics = self._metrics.copy()
            # Dynamic metrics
            with self._staging_lock:
                metrics["current_staging_count"] = self._staging_changes
            metrics["current_strict_queue_size"] = self._strict_queue.qsize()
            return metrics

    def shutdown(self) -> None:
        """Gracefully shutdown the engine, forcing a synchronous final flush."""
        with self._staging_lock:
            first = self._running
            self._running = False
        if not first:
            # Another close must not close the shared connection mid-flush.
            self._shutdown_complete.wait()
            return
        try:
            self._finish_shutdown()
        finally:
            self._shutdown_complete.set()

    def _finish_shutdown(self) -> None:
        # Wake up the timer thread to let it exit
        if self._timer_thread:
            self._flush_event.set()
            # Do not join timer thread here to avoid deadlocks in atexit, let it die daemonically if needed

        # Unregister to avoid multiple calls from atexit and manual close()
        with contextlib.suppress(Exception):  # pragma: no cover
            atexit.unregister(self.shutdown)

        # Shutdown worker executor.
        # Drain scheduled flushes before the final synchronous flush so their
        # waiting callers receive the corresponding result.
        try:
            self._worker.shutdown(wait=True)
        except Exception as e:
            logger.warning("NanaSQLite v2 Engine: Error during worker shutdown: %s", type(e).__name__)

        # Also wait for any manual caller still writing on this connection.
        try:
            with self._drain_lock:
                self._perform_flush()
        except Exception as e:
            logger.error("NanaSQLite v2 Engine: Final flush failed during shutdown: %s", type(e).__name__)

        # Clear any remaining strict tasks to prevent deadlocks (e.g., if _perform_flush failed entirely)
        if not self._strict_queue.empty():
            shutdown_err = NanaSQLiteClosedError("V2Engine shut down before task could complete.")
            while not self._strict_queue.empty():
                try:
                    task = self._strict_queue.get_nowait()
                    if task.on_error:
                        try:
                            task.on_error(shutdown_err)
                        except Exception as callback_exc:
                            # Do not let a buggy on_error callback break shutdown, but log it for observability.
                            logger.warning(
                                "NanaSQLite v2 Engine: on_error callback failed during shutdown: %s",
                                type(callback_exc).__name__,
                            )
                except queue.Empty:
                    break
