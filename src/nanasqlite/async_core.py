"""
NanaSQLite Async Wrapper: Non-blocking async interface for NanaSQLite.
(NanaSQLite 非同期ラッパー: NanaSQLiteのための非ブロッキング非同期インターフェース)

Provides async/await support for all NanaSQLite operations, preventing blocking
in async applications by running database operations in a thread pool.

データベース操作をスレッドプールで実行することにより、非同期アプリケーションでのブロッキングを防ぎ、
すべてのNanaSQLite操作に対してasync/awaitサポートを提供します。

Example:
    >>> import asyncio
    >>> from nanasqlite import AsyncNanaSQLite
    >>>
    >>> async def main():
    ...     async with AsyncNanaSQLite("mydata.db") as db:
    ...         await db.aset("user", {"name": "Nana", "age": 20})
    ...         user = await db.aget("user")
    ...         print(user)
    >>>
    >>> asyncio.run(main())
"""

from __future__ import annotations

import asyncio
import functools
import logging
import math
import queue
import weakref
from collections import OrderedDict
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
from typing import Any, Literal

import apsw

from .cache import CacheType
from .compat import (
    HAS_ORJSON as HAS_ORJSON,  # noqa: F401
)
from .compat import HAS_VALIDKIT as HAS_VALIDKIT
from .compat import (
    EllipsisType as EllipsisType,  # noqa: F401
)
from .compat import (
    validkit_validate as validkit_validate,  # noqa: F401
)
from .core import (
    _BATCH_GET_CHUNK_SIZE,
    _TEMP_STORE_PRAGMAS,
    _UNSET,
    IDENTIFIER_PATTERN,
    NanaSQLite,
    V2Config,
    _is_read_sql,
    _resolve_json_backend,
    _resolve_ttl_scope,
    _validate_temp_store,
)
from .exceptions import (
    NanaSQLiteClosedError,
    NanaSQLiteConnectionError,
    NanaSQLiteDatabaseError,
    NanaSQLiteTransactionError,
)
from .protocols import NanaHook


class _Admission:
    """Shared across wrappers using the same executor; event-loop owned."""

    def __init__(self, limit: int | None, timeout: float | None) -> None:
        self.limit = limit
        self.timeout = timeout
        self._reserved = 0
        self._queue: OrderedDict[asyncio.Future[bool], float | None] = OrderedDict()
        self.waiting = 0
        self.admitted = 0
        self.timed_out = 0
        self.cancelled_waiting = 0
        self.cancelled_active = 0
        self.active: set[asyncio.Future] = set()
        self.closing = False
        self.transaction_owner: asyncio.Task | None = None
        self.restore_done: asyncio.Future | None = None
        self.pool_failed = False

    @staticmethod
    def _expire(ticket: asyncio.Future[bool]) -> None:
        if not ticket.done():
            ticket.set_result(False)

    async def _wait_for_slot(self) -> bool:
        # A single loop-owned future avoids a separate wait_for(acquire()) task.
        # On older Python versions that task could absorb caller cancellation.
        loop = asyncio.get_running_loop()
        ticket: asyncio.Future[bool] = loop.create_future()
        deadline = loop.time() + self.timeout if self.timeout is not None else None
        timer = loop.call_at(deadline, self._expire, ticket) if deadline is not None else None
        self._queue[ticket] = deadline
        self.waiting += 1
        try:
            return await ticket
        except asyncio.CancelledError:
            self.cancelled_waiting += 1
            # Cancellation after a direct grant but before task resumption must
            # transfer that reservation, even when this was the last waiter.
            if ticket.done() and not ticket.cancelled() and ticket.result():
                self.release()
            raise
        finally:
            self.waiting -= 1
            self._queue.pop(ticket, None)
            if timer is not None:
                timer.cancel()

    async def acquire(self) -> None:
        if self.limit is None:
            return
        if self._reserved < self.limit:
            self._reserved += 1
        elif self.timeout == 0 or not await self._wait_for_slot():
            self.timed_out += 1
            raise asyncio.TimeoutError("No admission slot available")

    def release(self) -> None:
        if self.limit is None:
            return
        while self._queue:
            ticket, deadline = self._queue.popitem(last=False)
            if ticket.done():
                continue
            if deadline is not None and ticket.get_loop().time() >= deadline:
                ticket.set_result(False)
                continue
            # Keep the slot reserved until this waiter submits work or cancels.
            ticket.set_result(True)
            return
        self._reserved -= 1

    def check_owner(self) -> None:
        if self.restore_done is not None:
            raise NanaSQLiteTransactionError("Database restore in progress. Wait for arestore() to finish.")
        if self.pool_failed:
            raise NanaSQLiteConnectionError("Read pool unavailable after restore. Close and reopen the database.")
        if self.transaction_owner is None:
            return
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None  # sync_db accessed from a thread without an event loop
        if self.transaction_owner is not task:
            raise NanaSQLiteTransactionError(
                "Another task owns this transaction. Use the opening task or a separate connection."
            )

    async def run_owned(self, future: asyncio.Future) -> Any:
        """Drain the exclusive worker before delivering even repeated cancellation."""
        self.admitted += 1
        self.active.add(future)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            self.cancelled_active += 1
            # A second cancellation must not allow rollback to race the worker.
            # wait() does not cancel its input, nor does it propagate its error.
            while not future.done():
                with suppress(asyncio.CancelledError):
                    await asyncio.wait((future,))
            if not future.cancelled():
                future.exception()
            raise
        finally:
            self.active.discard(future)

    def completed(self, future: asyncio.Future) -> None:
        # The awaiter may already have observed completion before this callback.
        if future not in self.active:
            return
        self.active.remove(future)
        self.release()
        # A cancelled caller cannot observe the worker's eventual exception.
        if not future.cancelled():
            future.exception()


class AsyncNanaSQLite:
    """
    Async wrapper for NanaSQLite with optimized thread pool executor.
    (最適化されたスレッドプールを使用するNanaSQLiteの非同期ラッパー)

    All database operations are executed in a dedicated thread pool executor to prevent
    blocking the async event loop. This allows NanaSQLite to be used safely
    in async applications like FastAPI, aiohttp, etc.

    データベース操作はすべて専用のスレッドプール内で実行され、非同期イベントループのブロックを防ぎます。
    これにより、FastAPIやaiohttpなどの非同期アプリケーションで安全に使用できます。

    The implementation uses a configurable thread pool for optimal concurrency
    and performance in high-load scenarios.

    高負荷なシナリオにおいて最適な並行性とパフォーマンスを実現するため、
    カスタマイズ可能なスレッドプールを使用しています。

    Args:
        db_path: SQLiteデータベースファイルのパス
        table: 使用するテーブル名 (デフォルト: "data")
        bulk_load: Trueの場合、初期化時に全データをメモリに読み込む
        optimize: Trueの場合、WALモードなど高速化設定を適用
        cache_size_mb: SQLiteキャッシュサイズ（MB）、デフォルト64MB
        strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否 (v1.2.0)
        max_clause_length: SQL句の最大長（ReDoS対策、v1.2.0）
        max_workers: スレッドプール内の最大ワーカー数（デフォルト: 5）
        thread_name_prefix: スレッド名のプレフィックス（デフォルト: "AsyncNanaSQLite"）

    Example:
        >>> async with AsyncNanaSQLite("mydata.db") as db:
        ...     await db.aset("config", {"theme": "dark"})
        ...     config = await db.aget("config")
        ...     print(config)

        >>> # 高負荷環境向けの設定
        >>> async with AsyncNanaSQLite("mydata.db", max_workers=10) as db:
        ...     # 並行処理が多い場合に最適化
        ...     results = await asyncio.gather(*[db.aget(f"key_{i}") for i in range(100)])
    """

    def __init__(
        self,
        db_path: str,
        table: str = "data",
        bulk_load: bool = False,
        optimize: bool = True,
        cache_size_mb: int = 64,
        max_workers: int = 5,
        strict_sql_validation: bool = True,
        validator: Any | None = None,
        coerce: bool = False,
        v2_mode: bool = False,
        v2_config: V2Config | None = None,
        *,
        json_backend: Literal["auto", "json", "orjson"] = "auto",
        temp_store: Literal["default", "file", "memory"] | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Args:
            db_path: SQLiteデータベースファイルのパス
            ttl_scope: TTL の失効対象。"cache" keeps SQLite rows (default), "database"
                also attempts to delete the unchanged row. Not a durable deadline.
            json_backend: "auto" (default) uses orjson when available, otherwise json.
                Select "json" for the standard library or "orjson" to require the optional package.
            table: 使用するテーブル名 (デフォルト: "data")
            bulk_load: Trueの場合、初期化時に全データをメモリに読み込む
            optimize: Trueの場合、WALモードなど高速化設定を適用
            cache_size_mb: SQLiteキャッシュサイズ（MB）、デフォルト64MB
            temp_store: Temporary storage preference ("default", "file" or "memory") for the
                main connection and every SQL reader. None keeps readers on MEMORY and
                uses MEMORY on the main connection only with optimize=True.
                一時領域の指定は読取プールにも適用します。None のときプールは従来どおり MEMORY です。
            max_workers: スレッドプール内の最大ワーカー数（デフォルト: 5）
            read_pool_size: File-backed read-only SQL connections (default 0). Only fetch_one, fetch_all,
                query and query_with_pagination use the pool outside transactions. KV reads and children do not.
                ファイル DB の読取専用接続数（既定は 0）。メモリ DB・空パスでの正の指定は ValueError。
                取引外の親の SQL 読取で使います。aget や子テーブルでは使いません。
            thread_name_prefix: スレッド名のプレフィックス（デフォルト: "AsyncNanaSQLite"）
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否 (v1.2.0)
            cache_strategy: キャッシュ戦略 (v1.1.0)
            encryption_key: 暗号化キー (v1.3.1)
            lock_timeout: ロック取得のタイムアウト秒数。Noneで無制限待機。
            max_pending_operations: Optional positive bound on submitted executor
                jobs (running plus queued), shared by table children.
            admission_timeout: Non-negative seconds for admission, zero fails fast;
                None waits indefinitely. Requires max_pending_operations.
            cache_consistency: "manual" (default) or "auto", inherited by children.
            validator: バリデーション用スキーマ
            v2_mode: Trueの場合、新しいV2エンジンの試験的機能を使用する
            v2_config: V2エンジンの構成オブジェクト
            **kwargs: その他の設定項目のための可変引数 (allowed_sql_functions, cache_ttl 等)
        """
        self._json_backend = _resolve_json_backend(json_backend)
        _validate_temp_store(temp_store)
        self._temp_store = temp_store
        # Match the sync constructor before allocating the executor or deferring I/O.
        if validator is not None and not HAS_VALIDKIT:
            raise ImportError(
                "The 'validkit-py' library is required for validation. "
                "Install it with: pip install nanasqlite[validation]"
            )
        # Extract parameters from kwargs for backward compatibility and internal use
        thread_name_prefix = kwargs.get("thread_name_prefix", "AsyncNanaSQLite")
        cache_strategy = kwargs.get("cache_strategy", CacheType.UNBOUNDED)
        encryption_key = kwargs.get("encryption_key")
        allow_legacy_plaintext = bool(kwargs.get("allow_legacy_plaintext", False))
        allowed_sql_functions = kwargs.get("allowed_sql_functions")
        forbidden_sql_functions = kwargs.get("forbidden_sql_functions")
        max_clause_length = kwargs.get("max_clause_length", 1000)
        read_pool_size = kwargs.get("read_pool_size", 0)
        if read_pool_size > 0 and (not db_path or NanaSQLite._is_in_memory_path(str(db_path))):
            raise ValueError("read_pool_size requires a file-backed database. Use read_pool_size=0 for :memory:.")
        cache_size = kwargs.get("cache_size")
        cache_ttl = kwargs.get("cache_ttl")
        cache_persistence_ttl = _resolve_ttl_scope(
            cache_strategy, kwargs.get("ttl_scope"), kwargs.get("cache_persistence_ttl")
        )
        encryption_mode = kwargs.get("encryption_mode", "aes-gcm")
        lock_timeout = kwargs.get("lock_timeout")
        # override coerce from kwargs if provided (v1 signature compatibility)
        coerce = kwargs.get("coerce", coerce)
        hooks = kwargs.get("hooks")
        memory_first = bool(kwargs.get("memory_first", False))
        flush_mode = kwargs.get("flush_mode", "time" if memory_first else "immediate")
        flush_interval = kwargs.get("flush_interval", kwargs.get("memory_flush_interval", 5.0) if memory_first else 3.0)
        flush_count = kwargs.get("flush_count", 100)
        v2_chunk_size = kwargs.get("v2_chunk_size", 1000)
        v2_max_dlq_size = kwargs.get("v2_max_dlq_size", 1000)
        v2_enable_metrics = kwargs.get("v2_enable_metrics", False)
        warn_duplicate_table_instance = kwargs.get("warn_duplicate_table_instance", True)
        self._cache_consistency = kwargs.get("cache_consistency", "manual")
        self._memory_first = bool(kwargs.get("memory_first", False))
        max_pending = kwargs.get("max_pending_operations")
        admission_timeout = kwargs.get("admission_timeout")
        if max_pending is not None and (
            isinstance(max_pending, bool) or not isinstance(max_pending, int) or max_pending <= 0
        ):
            raise ValueError("max_pending_operations must be a positive integer or None")
        if admission_timeout is not None and (
            isinstance(admission_timeout, bool)
            or not isinstance(admission_timeout, (int, float))
            or not math.isfinite(admission_timeout)
            or admission_timeout < 0
        ):
            raise ValueError("admission_timeout must be a non-negative finite number or None")
        if admission_timeout is not None and max_pending is None:
            raise ValueError("admission_timeout requires max_pending_operations")
        # Unbounded jobs must be drained too, including cancelled callers.
        self._admission = _Admission(max_pending, admission_timeout)
        self._closing = False
        self._close_task: asyncio.Task | None = None
        self._initialization_task: asyncio.Task | None = None

        self._db_path = db_path
        self._table = table
        self._bulk_load = bulk_load
        self._optimize = optimize
        self._cache_size_mb = cache_size_mb
        self._max_workers = max_workers
        self._thread_name_prefix = thread_name_prefix
        self._read_pool_size = read_pool_size
        self._read_pool: queue.Queue | None = None
        self._strict_sql_validation = strict_sql_validation
        self._allowed_sql_functions = allowed_sql_functions
        self._forbidden_sql_functions = forbidden_sql_functions
        self._max_clause_length = max_clause_length
        self._cache_strategy = cache_strategy
        self._cache_size = cache_size
        self._cache_ttl = cache_ttl
        self._cache_persistence_ttl = cache_persistence_ttl
        self._encryption_key = encryption_key
        self._encryption_mode = encryption_mode
        self._allow_legacy_plaintext = allow_legacy_plaintext
        self._lock_timeout = lock_timeout
        self._warn_duplicate_table_instance = bool(warn_duplicate_table_instance)
        self._validator_raw = validator
        self._coerce_raw: bool = bool(coerce)
        self._hooks_raw: list[NanaHook] = hooks or []

        # v2 Architecture Setup
        # v2_config が渡された場合はその値を優先し、個別パラメータより上書きする（後方互換のため個別引数も維持）
        if v2_config is not None:
            flush_mode = v2_config.flush_mode
            flush_interval = v2_config.flush_interval
            flush_count = v2_config.flush_count
            v2_chunk_size = v2_config.chunk_size
            v2_max_dlq_size = v2_config.max_dlq_size
            v2_enable_metrics = v2_config.enable_metrics

        self._v2_mode = v2_mode
        self._flush_mode = flush_mode
        self._flush_interval = flush_interval
        self._flush_count = flush_count
        self._v2_chunk_size = v2_chunk_size
        self._v2_max_dlq_size = v2_max_dlq_size
        self._v2_enable_metrics = v2_enable_metrics

        self._closed = False
        self._table_parent: AsyncNanaSQLite | None = None
        self._child_instances = weakref.WeakSet()  # WeakSetによる弱参照追跡（死んだ参照は自動的にクリーンアップ）
        self._is_connection_owner = True

        # 専用スレッドプールエグゼキューターを作成
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=thread_name_prefix)
        self._db: NanaSQLite | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._owns_executor = True  # このインスタンスがエグゼキューターを所有
        # _init_lock はイベントループ内で初めて使われる時に生成する（__init__はループ外から呼ばれる可能性があるため）
        self._init_lock: asyncio.Lock | None = None

    @property
    def json_backend(self) -> Literal["json", "orjson"]:
        """Return the JSON codec selected at construction, including for child tables."""
        return self._json_backend

    @property
    def _validator(self) -> Any:
        """後方互換性とテストのためのプロパティ"""
        if self._db is not None:
            return self._db._validator
        return getattr(self, "_validator_raw", None)

    @property
    def _coerce(self) -> bool:
        """後方互換性とテストのためのプロパティ"""
        if self._db is not None:
            return self._db._coerce
        return getattr(self, "_coerce_raw", False)

    @property
    def _hooks(self) -> list[NanaHook]:
        """設定されているフックのリストを返します。"""
        if self._db is not None:
            return self._db._hooks
        return getattr(self, "_hooks_raw", [])

    async def add_hook(self, hook: NanaHook) -> None:
        """
        [v1.5.0 Feature] Add a hook/constraint to intercept read, write, and delete operations.

        Args:
            hook: Any object implementing the NanaHook protocol.
        """
        if self._db is not None:
            await self._run_in_executor(self._db.add_hook, hook)
        else:
            if not hasattr(self, "_hooks_raw"):
                self._hooks_raw = []
            self._hooks_raw.append(hook)

    async def _ensure_initialized(self) -> None:
        """Shield lazy connection creation from cancellation of the first caller."""
        if self._closed or self._closing:
            if not getattr(self, "_is_connection_owner", True):
                raise NanaSQLiteClosedError(f"Parent database connection is closed (table: {self._table!r})")
            raise NanaSQLiteClosedError("Database connection is closing or closed")
        if self._admission.closing:
            raise NanaSQLiteClosedError("Parent database connection is closing or closed")
        # Cache hits bypass the executor. Check again after a shared initialization.
        self._admission.check_owner()
        task = self._initialization_task
        if task is not None and not task.done():
            await asyncio.shield(task)
            self._admission.check_owner()
            return
        if self._db is not None:
            return
        task = asyncio.create_task(self._initialize())
        self._initialization_task = task
        # Observe failure even if every waiting caller has been cancelled.
        task.add_done_callback(self._initialization_completed)
        await asyncio.shield(task)
        self._admission.check_owner()

    def _initialization_completed(self, task: asyncio.Task) -> None:
        if not task.cancelled():
            task.exception()
        if self._initialization_task is task:
            self._initialization_task = None

    async def _initialize(self) -> None:
        """Ensure the underlying sync database is initialized"""
        if self._closed or self._closing:
            if not getattr(self, "_is_connection_owner", True):
                raise NanaSQLiteClosedError(f"Parent database connection is closed (table: {self._table!r})")
            raise NanaSQLiteClosedError("Database connection is closed")

        if self._db is not None:
            return

        # _init_lock はイベントループ内で最初に呼ばれた時に生成する（イベントループ安全）
        if self._init_lock is None:
            self._init_lock = asyncio.Lock()

        async with self._init_lock:
            # Check again inside lock
            if self._closed or self._closing:
                raise NanaSQLiteClosedError("Database is closing or closed")
            if self._db is not None:
                return

            # Initialize in thread pool to avoid blocking
            loop = asyncio.get_running_loop()
            self._loop = loop
            self._db = await loop.run_in_executor(
                self._executor,
                lambda: NanaSQLite(
                    self._db_path,
                    table=self._table,
                    json_backend=self._json_backend,
                    temp_store=self._temp_store,
                    bulk_load=self._bulk_load,
                    optimize=self._optimize,
                    cache_size_mb=self._cache_size_mb,
                    strict_sql_validation=self._strict_sql_validation,
                    allowed_sql_functions=self._allowed_sql_functions,
                    forbidden_sql_functions=self._forbidden_sql_functions,
                    max_clause_length=self._max_clause_length,
                    cache_strategy=self._cache_strategy,
                    cache_size=self._cache_size,
                    cache_ttl=self._cache_ttl,
                    cache_persistence_ttl=self._cache_persistence_ttl,
                    encryption_key=self._encryption_key,
                    encryption_mode=self._encryption_mode,
                    allow_legacy_plaintext=self._allow_legacy_plaintext,
                    lock_timeout=self._lock_timeout,
                    validator=self._validator,
                    coerce=self._coerce,
                    hooks=self._hooks,
                    v2_mode=self._v2_mode,
                    flush_mode=self._flush_mode,
                    flush_interval=self._flush_interval,
                    flush_count=self._flush_count,
                    v2_chunk_size=self._v2_chunk_size,
                    v2_max_dlq_size=self._v2_max_dlq_size,
                    v2_enable_metrics=self._v2_enable_metrics,
                    warn_duplicate_table_instance=self._warn_duplicate_table_instance,
                    cache_consistency=self._cache_consistency,
                    memory_first=self._memory_first,
                ),
            )

            if self._read_pool_size > 0:
                try:
                    self._read_pool = await loop.run_in_executor(self._executor, self._open_read_pool)
                except BaseException:
                    # A failed attempt must never publish a partial pool or a writable fallback.
                    db, self._db = self._db, None
                    await loop.run_in_executor(self._executor, db.close)
                    raise

    def _open_read_pool(self) -> queue.Queue:
        """Build privately, closing every new handle if any step fails."""
        pool: queue.Queue = queue.Queue(maxsize=self._read_pool_size)
        with ExitStack() as cleanup:
            for _ in range(self._read_pool_size):
                # Match the main handle's exact filename, including literal URI punctuation.
                # The main connection owns journal mode. Readers must not change it.
                conn = apsw.Connection(self._db._connection.filename, flags=apsw.SQLITE_OPEN_READONLY)
                cleanup.callback(conn.close)
                conn.execute("PRAGMA synchronous = NORMAL")
                conn.execute("PRAGMA mmap_size = 268435456")
                conn.execute("PRAGMA cache_size = -2000")
                # Readers historically use MEMORY even with an unoptimized main handle.
                conn.execute(_TEMP_STORE_PRAGMAS[self._temp_store or "memory"])
                pool.put_nowait(conn)
            cleanup.pop_all()
        return pool

    def _close_read_pool(self) -> None:
        """All borrowers have returned their handles before this runs."""
        pool, self._read_pool = self._read_pool, None
        if pool is not None:
            with ExitStack() as cleanup:
                while not pool.empty():
                    cleanup.callback(pool.get_nowait().close)

    @contextmanager
    def _read_connection(self):
        """
        Context manager to yield a connection for read-only operations.
        Read uncommitted changes on the main connection during an explicit transaction.
        """
        if self._read_pool is None or self._db.in_transaction():
            with self._db._lock:
                yield self._db._connection
            return

        # Capture reference locally to ensure safety even if self._read_pool is set to None elsewhere
        pool = self._read_pool
        conn = pool.get()
        try:
            yield conn
        finally:
            pool.put(conn)

    async def _drain_admitted(self, operation: str) -> None:
        """Wait for accepted jobs before starting an exclusive operation."""
        active = tuple(self._admission.active)
        if not active:
            return
        # asyncio.wait leaves workers running on timeout or caller cancellation,
        # including on Python 3.9 and 3.10 where asyncio.timeout is unavailable.
        _, pending = await asyncio.wait(active, timeout=self._admission.timeout)
        if pending:
            raise asyncio.TimeoutError(f"Timed out waiting for pending work before {operation}")

    async def _run_in_executor(self, func, *args):
        """Bound submitted work; cancellation never frees a running worker slot.

        Admission timeout means no work was submitted. After submission,
        cancellation does not undo a write: inspect its result before retrying.
        The bound covers executor jobs, not user-created waiting coroutines or
        the separate v2 write-back buffer.
        """
        # Public operations already initialize before resolving the bound DB
        # method. Avoid a second coroutine round-trip on every executor call.
        if self._db is None or self._initialization_task is not None:
            await self._ensure_initialized()
        loop = asyncio.get_running_loop()
        admission = self._admission
        if admission.transaction_owner is not None:
            admission.check_owner()
            if self._closed or self._closing or admission.closing:
                raise NanaSQLiteClosedError("Database is closing or closed")
            # BEGIN drained all accepted jobs. The owner submits at most one job at
            # a time, so even a rollback is within the bound without re-admission.
            return await admission.run_owned(loop.run_in_executor(self._executor, func, *args))
        if admission.limit is not None:
            await admission.acquire()
        try:
            if self._closed or self._closing or admission.closing:
                raise NanaSQLiteClosedError("Database is closing or closed")
            # A transaction may have started while we waited for a slot.
            admission.check_owner()
            future = loop.run_in_executor(self._executor, func, *args)
        except BaseException:
            admission.release()
            raise
        admission.admitted += 1
        admission.active.add(future)
        future.add_done_callback(admission.completed)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            admission.cancelled_active += 1
            raise
        finally:
            # shield() can return inline for a completed future. A subsequent
            # fail-fast call must see the free slot without another loop turn.
            # A cancelled caller still leaves unfinished work to its callback.
            if future.done():
                admission.completed(future)

    def get_admission_stats(self) -> dict[str, int | float | None]:
        """Read a copy of the shared executor counters on the owning event loop.

        親子テーブル共通の受付状況を待たずに取得します。初期化と終了処理を除き、
        受付後のキャンセルでも実行が終わるまでは active に含めます。
        Counts individual jobs, including exclusive transaction and restore jobs.
        timed_out counts slot timeouts only. A cancelled caller may have written data.
        """
        admission = self._admission
        return {
            "max_pending_operations": admission.limit,
            "admission_timeout": self._admission.timeout,
            "waiting": admission.waiting,
            "active": len(admission.active),
            "admitted": admission.admitted,
            "timed_out": admission.timed_out,
            "cancelled_waiting": admission.cancelled_waiting,
            "cancelled_active": admission.cancelled_active,
        }

    async def aget_status(self) -> dict[str, Any]:
        """Return payload-free persistence diagnostics."""
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_status)

    async def aget_dlq_summary(self) -> list[dict[str, Any]]:
        """Return redacted failure codes and timestamps."""
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_dlq_summary)

    async def aiter_items(
        self, batch_size: int = 1000, *, after_key: str | None = None
    ) -> AsyncIterator[tuple[str, Any]]:
        """Yield pairs strictly after after_key, using NanaSQLite.iter_items consistency rules.

        Save the last processed key for resumption. Later pages may see new commits.
        """
        # Preserve the original async ValueError for invalid batch sizes.
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
            raise ValueError("batch_size must be a positive integer")
        NanaSQLite._validate_key_page(batch_size, after_key)
        await self._ensure_initialized()
        await self._run_in_executor(self._db._prepare_iteration)
        while True:
            page = await self._run_in_executor(self._db._iter_items_page, after_key, batch_size)
            if not page:
                return
            after_key = page[-1][0]
            for item in page:
                self._admission.check_owner()
                yield item
            if len(page) < batch_size:
                return
            del item, page  # Release the consumed page before the next executor call.

    async def aiter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[Any]:
        """Yield values in key order from bounded pages, strictly after after_key.

        Use aiter_items instead when a key is needed for resumption.
        """
        async for _, value in self.aiter_items(batch_size, after_key=after_key):
            yield value
            del value

    async def aiter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[str]:
        """Read persisted keys one page at a time, strictly after after_key.

        保存済みキーを昇順で分割取得し、ページを返す前に接続を解放します。
        Later pages may see new commits. Values are never decoded.
        """
        NanaSQLite._validate_key_page(batch_size, after_key)
        await self._ensure_initialized()
        await self._run_in_executor(self._db._prepare_iteration)
        while True:
            page = await self._run_in_executor(self._db._iter_keys_page, after_key, batch_size)
            for key in page:
                self._admission.check_owner()
                yield key
            if len(page) < batch_size:
                return
            after_key = page[-1]
            del page

    def _try_get_unbounded_cache_hit(self, key: str, default: Any = None) -> tuple[bool, Any]:
        """Return a cached unbounded value without crossing the executor boundary."""
        db = self._db
        if db is None or db._cache_consistency == "auto" or db._lru_mode or db._has_hooks:
            return False, None
        try:
            return True, db._data[key]
        except KeyError:
            if key in db._absent_keys:
                return True, default
            return False, None

    def _try_contains_unbounded_cache_hit(self, key: str) -> tuple[bool, bool]:
        """Return cached unbounded containment knowledge when available."""
        db = self._db
        if db is None or db._cache_consistency == "auto" or db._lru_mode:
            return False, False
        try:
            _ = db._data[key]
            return True, True
        except KeyError:
            if key in db._absent_keys:
                return True, False
            return False, False

    def _try_batch_get_unbounded_cache_hit(self, keys: list[str]) -> tuple[bool, dict[str, Any]]:
        """Return batch_get results without executor when every key is cache-known."""
        db = self._db
        if db is None or db._cache_consistency == "auto" or db._lru_mode or db._has_hooks:
            return False, {}

        cache_data = db._data
        absent = db._absent_keys
        if not absent:
            try:
                return True, {key: cache_data[key] for key in keys}
            except KeyError:
                return False, {}
        results = {}
        for key in keys:
            try:
                results[key] = cache_data[key]
            except KeyError:
                if key not in absent:
                    return False, {}
        return True, results

    # ==================== Async Dict-like Interface ====================

    async def aget(self, key: str, default: Any = None) -> Any:
        """
        非同期でキーの値を取得

        Args:
            key: 取得するキー
            default: キーが存在しない場合のデフォルト値

        Returns:
            キーの値（存在しない場合はdefault）

        Example:
            >>> user = await db.aget("user")
            >>> config = await db.aget("config", {})
        """
        await self._ensure_initialized()
        db = self._db
        if db._cache_consistency == "manual" and not db._lru_mode and not db._has_hooks:
            try:
                return db._data[key]
            except KeyError:
                if key in db._absent_keys:
                    return default
        return await self._run_in_executor(db.get, key, default)

    async def aset(self, key: str, value: Any) -> None:
        """
        非同期でキーに値を設定

        Args:
            key: 設定するキー
            value: 設定する値

        Example:
            >>> await db.aset("user", {"name": "Nana", "age": 20})
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.__setitem__, key, value)

    async def adelete(self, key: str) -> None:
        """
        非同期でキーを削除

        Args:
            key: 削除するキー

        Raises:
            KeyError: キーが存在しない場合

        Example:
            >>> await db.adelete("old_data")
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.__delitem__, key)

    async def acontains(self, key: str) -> bool:
        """
        非同期でキーの存在確認

        Args:
            key: 確認するキー

        Returns:
            キーが存在する場合True

        Example:
            >>> if await db.acontains("user"):
            ...     print("User exists")
        """
        await self._ensure_initialized()
        if self._db is None:
            raise RuntimeError("Database not initialized")
        cache_hit, exists = self._try_contains_unbounded_cache_hit(key)
        if cache_hit:
            return exists
        return await self._run_in_executor(self._db.__contains__, key)

    async def alen(self) -> int:
        """
        非同期でデータベースの件数を取得

        Returns:
            データベース内のキーの数

        Example:
            >>> count = await db.alen()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.__len__)

    async def akeys(self) -> list[str]:
        """
        非同期で全キーを取得

        Returns:
            全キーのリスト

        Example:
            >>> keys = await db.akeys()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.keys)

    async def avalues(self) -> list[Any]:
        """
        非同期で全値を取得

        Returns:
            全値のリスト

        Example:
            >>> values = await db.avalues()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.values)

    async def aitems(self) -> list[tuple[str, Any]]:
        """
        非同期で全アイテムを取得

        Returns:
            全アイテムのリスト（キーと値のタプル）

        Example:
            >>> items = await db.aitems()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.items)

    async def apop(self, key: str, *args) -> Any:
        """
        非同期でキーを削除して値を返す

        Args:
            key: 削除するキー
            *args: デフォルト値（オプション）

        Returns:
            削除されたキーの値

        Example:
            >>> value = await db.apop("temp_data")
            >>> value = await db.apop("maybe_missing", "default")
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.pop, key, *args)

    async def aupdate(self, mapping: dict | None = None, **kwargs) -> None:
        """
        非同期で複数のキーを更新

        Args:
            mapping: 更新するキーと値のdict
            **kwargs: キーワード引数として渡す更新

        Example:
            >>> await db.aupdate({"key1": "value1", "key2": "value2"})
            >>> await db.aupdate(key3="value3", key4="value4")
        """
        await self._ensure_initialized()

        # Create a wrapper function that captures kwargs
        def update_wrapper():
            self._db.update(mapping, **kwargs)

        await self._run_in_executor(update_wrapper)

    async def aflush(self, wait: bool = False, *, check_errors: bool = False) -> None:
        """
        [v2 Feature] 非同期でv2エンジンのバックグラウンドバッファとキューをSQLiteに明示的にフラッシュする。
        v2_modeがFalseの場合は何もしない。

        Example:
            >>> await db.aflush(wait=True)
        """
        await self._ensure_initialized()

        # Create a tiny closure to pass the keyword argument to flush
        def _flush_wrapper():
            self._db.flush(wait=wait, check_errors=check_errors)

        await self._run_in_executor(_flush_wrapper)

    async def aclear(self) -> None:
        """
        非同期で全データを削除

        Example:
            >>> await db.aclear()
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.clear)

    # ==================== v2 DLQ / Metrics API ====================

    async def aget_dlq(self) -> list[dict[str, Any]]:
        """
        [v2 Feature] 非同期でデッドレターキュー（DLQ）の内容を取得します。
        v2モードが無効な場合は空のリストを返します。

        Example:
            >>> failed = await db.aget_dlq()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_dlq)

    async def aretry_dlq(self) -> None:
        """
        [v2 Feature] 非同期でDLQ内の全アイテムを再試行キューに戻します。
        v2モードが無効な場合は何もしません。

        Example:
            >>> await db.aretry_dlq()
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.retry_dlq)

    async def aclear_dlq(self) -> None:
        """
        [v2 Feature] 非同期でDLQの内容をクリアします。
        v2モードが無効な場合は何もしません。

        Example:
            >>> await db.aclear_dlq()
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.clear_dlq)

    async def aget_v2_metrics(self) -> dict[str, Any]:
        """
        [v2 Feature] 非同期でメトリクス情報を取得します( v2_enable_metrics=True 時のみ有効)。
        v2モード自体またはメトリクスが無効な場合は空の辞書を返します。

        Example:
            >>> metrics = await db.aget_v2_metrics()
            >>> print(metrics["flush_count"])
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_v2_metrics)

    async def asetdefault(self, key: str, default: Any = None) -> Any:
        """
        非同期でキーが存在しない場合のみ値を設定

        Args:
            key: キー
            default: デフォルト値

        Returns:
            キーの値（既存または新規設定した値）

        Example:
            >>> value = await db.asetdefault("config", {})
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.setdefault, key, default)

    # ==================== Async Special Methods ====================

    async def load_all(self) -> None:
        """
        非同期で全データを一括ロード

        Example:
            >>> await db.load_all()
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.load_all)

    async def refresh(self, key: str | None = None) -> None:
        """
        非同期でキャッシュを更新

        Args:
            key: 更新するキー（Noneの場合は全キャッシュ）

        Example:
            >>> await db.refresh("user")
            >>> await db.refresh()  # 全キャッシュ更新
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.refresh, key)

    async def is_cached(self, key: str) -> bool:
        """
        非同期でキーがキャッシュ済みか確認

        Args:
            key: 確認するキー

        Returns:
            キャッシュ済みの場合True

        Example:
            >>> cached = await db.is_cached("user")
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.is_cached, key)

    async def get_cache_stats(self) -> dict[str, Any]:
        """キャッシュ件数を取得。Return the same occupancy counts as NanaSQLite.get_cache_stats()."""
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_cache_stats)

    async def batch_update(self, mapping: dict[str, Any]) -> None:
        """
        非同期で一括書き込み（高速）

        Args:
            mapping: 書き込むキーと値のdict

        Example:
            >>> await db.batch_update({
            ...     "key1": "value1",
            ...     "key2": "value2",
            ...     "key3": {"nested": "data"}
            ... })
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.batch_update, mapping)

    async def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]:
        """
        非同期で一括書き込み（部分成功モード）

        バリデーションまたはシリアライズに失敗したキーだけを拒否し、
        正常なキーは一括で保存する。返り値は拒否されたキーと理由の辞書。

        Args:
            mapping: 書き込むキーと値のdict

        Returns:
            拒否されたキー -> エラーメッセージ のdict
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.batch_update_partial, mapping)

    async def aincrement(
        self,
        key: str,
        amount: int | float = 1,
        *,
        field: str | None = None,
        default: int | float | None = None,
    ) -> Any:
        """Atomically increment a numeric value or top-level numeric dict field."""
        await self._ensure_initialized()
        operation = functools.partial(
            self._db.increment,
            key,
            amount,
            field=field,
            default=default,
        )
        return await self._run_in_executor(operation)

    async def apatch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any:
        """Atomically apply a shallow dictionary merge and return the stored value."""
        await self._ensure_initialized()
        operation = functools.partial(self._db.patch, key, changes, create=create)
        return await self._run_in_executor(operation)

    async def batch_delete(self, keys: list[str]) -> None:
        """
        非同期で一括削除（高速）

        Args:
            keys: 削除するキーのリスト

        Example:
            >>> await db.batch_delete(["key1", "key2", "key3"])
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.batch_delete, keys)

    async def to_dict(self) -> dict:
        """
        非同期で全データをPython dictとして取得

        Returns:
            全データを含むdict

        Example:
            >>> data = await db.to_dict()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.to_dict)

    async def copy(self) -> dict:
        """
        非同期で浅いコピーを作成

        Returns:
            全データのコピー

        Example:
            >>> data_copy = await db.copy()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.copy)

    async def get_fresh(self, key: str, default: Any = None) -> Any:
        """
        非同期でDBから直接読み込み、キャッシュを更新

        Args:
            key: 取得するキー
            default: キーが存在しない場合のデフォルト値

        Returns:
            DBから取得した最新の値

        Example:
            >>> value = await db.get_fresh("key")
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_fresh, key, default)

    async def abatch_get(self, keys: list[str]) -> dict[str, Any]:
        """
        非同期で複数のキーを一度に取得

        Args:
            keys: 取得するキーのリスト

        Returns:
            取得に成功したキーと値の dict

        Example:
            >>> results = await db.abatch_get(["key1", "key2"])
        """
        await self._ensure_initialized()
        cache_hit, results = self._try_batch_get_unbounded_cache_hit(keys)
        if cache_hit:
            return results
        return await self._run_in_executor(self._db.batch_get, keys)

    async def abatch_get_snapshot(
        self, keys: list[str], *, require_all: bool = False, chunk_size: int = _BATCH_GET_CHUNK_SIZE
    ) -> dict[str, Any]:
        """batch_get_snapshot と同じ読み取りを一つのワーカーで行う。

        キャンセルしても実行中の処理は終了まで接続と実行枠を利用できる。
        """
        # The caller may reuse the list while waiting for admission or after cancellation.
        keys = list.copy(keys) if isinstance(keys, list) else keys
        await self._ensure_initialized()
        read = functools.partial(self._db.batch_get_snapshot, require_all=require_all, chunk_size=chunk_size)
        return await self._run_in_executor(read, keys)

    async def abatch_contains_snapshot(
        self, keys: list[str], *, chunk_size: int = _BATCH_GET_CHUNK_SIZE
    ) -> dict[str, bool]:
        """batch_contains_snapshot と同じ存在判定を一つのワーカーで行う。"""
        keys = list.copy(keys) if isinstance(keys, list) else keys
        await self._ensure_initialized()
        read = functools.partial(self._db.batch_contains_snapshot, chunk_size=chunk_size)
        return await self._run_in_executor(read, keys)

    async def acount_present(self, keys: list[str], *, chunk_size: int = _BATCH_GET_CHUNK_SIZE) -> int:
        """Count distinct present keys at one snapshot without decoding values.

        1 時点で存在する入力キーの種類数を、デコードなしで数えます。
        """
        keys = list.copy(keys) if isinstance(keys, list) else keys
        await self._ensure_initialized()
        read = functools.partial(self._db.count_present, chunk_size=chunk_size)
        return await self._run_in_executor(read, keys)

    async def aput_if_absent(self, key: str, value: Any) -> bool:
        """Insert only if absent. Cancellation after submission cannot undo a write.

        キーが未登録なら保存します。投入後のキャンセルで書き込みは取り消せません。
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.put_if_absent, key, value)

    # ==================== Async Pydantic Support ====================

    async def set_model(self, key: str, model: Any) -> None:
        """
        非同期でPydanticモデルを保存

        Args:
            key: 保存するキー
            model: Pydanticモデルのインスタンス

        Example:
            >>> from pydantic import BaseModel
            >>> class User(BaseModel):
            ...     name: str
            ...     age: int
            >>> user = User(name="Nana", age=20)
            >>> await db.set_model("user", user)
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.set_model, key, model)

    async def get_model(self, key: str, model_class: type = None) -> Any:
        """
        非同期でPydanticモデルを取得

        Args:
            key: 取得するキー
            model_class: Pydanticモデルのクラス

        Returns:
            Pydanticモデルのインスタンス

        Example:
            >>> user = await db.get_model("user", User)
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_model, key, model_class)

    # ==================== Async SQL Execution ====================

    async def execute(self, sql: str, parameters: tuple | None = None) -> Any:
        """
        非同期でSQLを直接実行

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ

        Returns:
            APSWのCursorオブジェクト

        Example:
            >>> cursor = await db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.execute, sql, parameters)

    async def execute_many(self, sql: str, parameters_list: list[tuple]) -> None:
        """
        非同期でSQLを複数のパラメータで一括実行

        Args:
            sql: 実行するSQL文
            parameters_list: パラメータのリスト

        Example:
            >>> await db.execute_many(
            ...     "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
            ...     [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
            ... )
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.execute_many, sql, parameters_list)

    async def fetch_one(self, sql: str, parameters: tuple | None = None) -> tuple | None:
        """
        非同期でSQLを実行して1行取得

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ

        Returns:
            1行の結果（tuple）

        Example:
            >>> row = await db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
        """
        await self._ensure_initialized()

        def _fetch_one_impl():
            if self._db._v2_engine and _is_read_sql(sql):
                self._db._v2_engine.flush(wait=True, skip_if_idle=True)
            with self._read_connection() as conn:
                cursor = conn.execute(sql, parameters)
                return cursor.fetchone()

        return await self._run_in_executor(_fetch_one_impl)

    async def fetch_all(self, sql: str, parameters: tuple | None = None) -> list[tuple]:
        """
        非同期でSQLを実行して全行取得

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ

        Returns:
            全行の結果（tupleのリスト）

        Example:
            >>> rows = await db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
        """
        await self._ensure_initialized()

        def _fetch_all_impl():
            if self._db._v2_engine and _is_read_sql(sql):
                self._db._v2_engine.flush(wait=True, skip_if_idle=True)
            with self._read_connection() as conn:
                cursor = conn.execute(sql, parameters)
                return list(cursor)

        return await self._run_in_executor(_fetch_all_impl)

    # ==================== Async SQLite Wrapper Functions ====================

    async def create_table(
        self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None
    ) -> None:
        """
        非同期でテーブルを作成

        Args:
            table_name: テーブル名
            columns: カラム定義のdict
            if_not_exists: Trueの場合、存在しない場合のみ作成
            primary_key: プライマリキーのカラム名

        Example:
            >>> await db.create_table("users", {
            ...     "id": "INTEGER PRIMARY KEY",
            ...     "name": "TEXT NOT NULL",
            ...     "email": "TEXT UNIQUE"
            ... })
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.create_table, table_name, columns, if_not_exists, primary_key)

    async def create_index(
        self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True
    ) -> None:
        """
        非同期でインデックスを作成

        Args:
            index_name: インデックス名
            table_name: テーブル名
            columns: インデックスを作成するカラムのリスト
            unique: Trueの場合、ユニークインデックスを作成
            if_not_exists: Trueの場合、存在しない場合のみ作成

        Example:
            >>> await db.create_index("idx_users_email", "users", ["email"], unique=True)
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.create_index, index_name, table_name, columns, unique, if_not_exists)

    async def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str:
        """Create an opt-in JSON expression index in the executor."""
        await self._ensure_initialized()
        return await self._run_in_executor(
            functools.partial(self._db.create_json_index, path, order_by_key=order_by_key, include_type=include_type)
        )

    async def find_by(
        self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None
    ) -> list[str]:
        """Find matching keys in ascending order after an optional exclusive boundary.

        JSON のスカラー値で絞り込み、指定キーより後のキーを昇順で返します。
        """
        await self._ensure_initialized()
        run = functools.partial(self._db.find_by, path, value, limit=limit, after_key=after_key)
        return await self._run_in_executor(run)

    async def find_items_by(
        self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None
    ) -> list[tuple[str, Any]]:
        """Filter and read one ordered page of plaintext JSON in a single worker.

        平文 JSON の絞り込みと文書取得を 1 回の SELECT で行います。
        Each page sees its own snapshot. Resume strictly after the last key.
        """
        await self._ensure_initialized()
        run = functools.partial(self._db.find_items_by, path, value, limit=limit, after_key=after_key)
        return await self._run_in_executor(run)

    async def query(
        self,
        table_name: str | None = None,
        columns: list[str] | None = None,
        where: str | None = None,
        parameters: tuple | None = None,
        order_by: str | None = None,
        limit: int | None = None,
        strict_sql_validation: bool | None = None,
        allowed_sql_functions: list[str] | None = None,
        forbidden_sql_functions: list[str] | None = None,
        override_allowed: bool = False,
    ) -> list[dict]:
        """
        非同期でSELECTクエリを実行

        Args:
            table_name: テーブル名
            columns: 取得するカラムのリスト
            where: WHERE句の条件
            parameters: WHERE句のパラメータ
            order_by: ORDER BY句
            limit: LIMIT句
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: このクエリで一時的に許可するSQL関数のリスト
            forbidden_sql_functions: このクエリで一時的に禁止するSQL関数のリスト
            override_allowed: Trueの場合、インスタンス許可設定を無視

        Returns:
            結果のリスト（各行はdict）

        Example:
            >>> results = await db.query(
            ...     table_name="users",
            ...     columns=["id", "name", "email"],
            ...     where="age > ?",
            ...     parameters=(20,),
            ...     order_by="name ASC",
            ...     limit=10
            ... )
        """
        await self._ensure_initialized()

        return await self._run_in_executor(
            self._shared_query_impl,
            table_name,
            columns,
            where,
            parameters,
            order_by,
            limit,
            None,  # offset
            None,  # group_by
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
        )

    async def query_with_pagination(
        self,
        table_name: str | None = None,
        columns: list[str] | None = None,
        where: str | None = None,
        parameters: tuple | None = None,
        order_by: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
        group_by: str | None = None,
        strict_sql_validation: bool | None = None,
        allowed_sql_functions: list[str] | None = None,
        forbidden_sql_functions: list[str] | None = None,
        override_allowed: bool = False,
    ) -> list[dict]:
        """
        非同期で拡張されたクエリを実行

        Args:
            table_name: テーブル名
            columns: 取得するカラム
            where: WHERE句
            parameters: パラメータ
            order_by: ORDER BY句
            limit: LIMIT句
            offset: OFFSET句
            group_by: GROUP BY句
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: このクエリで一時的に許可するSQL関数のリスト
            forbidden_sql_functions: このクエリで一時的に禁止するSQL関数のリスト
            override_allowed: Trueの場合、インスタンス許可設定を無視

        Returns:
            結果のリスト（各行はdict）

        Example:
            >>> results = await db.query_with_pagination(
            ...     table_name="users",
            ...     columns=["id", "name", "email"],
            ...     where="age > ?",
            ...     parameters=(20,),
            ...     order_by="name ASC",
            ...     limit=10,
            ...     offset=0
            ... )
        """
        await self._ensure_initialized()

        return await self._run_in_executor(
            self._shared_query_impl,
            table_name,
            columns,
            where,
            parameters,
            order_by,
            limit,
            offset,
            group_by,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
        )

    async def table_exists(self, table_name: str) -> bool:
        """
        非同期でテーブルの存在確認

        Args:
            table_name: テーブル名

        Returns:
            存在する場合True

        Example:
            >>> exists = await db.table_exists("users")
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.table_exists, table_name)

    async def list_tables(self) -> list[str]:
        """
        非同期でデータベース内の全テーブル一覧を取得

        Returns:
            テーブル名のリスト

        Example:
            >>> tables = await db.list_tables()
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.list_tables)

    async def drop_table(self, table_name: str, if_exists: bool = True) -> None:
        """
        非同期でテーブルを削除

        Args:
            table_name: テーブル名
            if_exists: Trueの場合、存在する場合のみ削除

        Example:
            >>> await db.drop_table("old_table")
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.drop_table, table_name, if_exists)

    async def drop_index(self, index_name: str, if_exists: bool = True) -> None:
        """
        非同期でインデックスを削除

        Args:
            index_name: インデックス名
            if_exists: Trueの場合、存在する場合のみ削除

        Example:
            >>> await db.drop_index("idx_users_email")
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.drop_index, index_name, if_exists)

    async def sql_insert(self, table_name: str, data: dict) -> int:
        """
        非同期でdictから直接INSERT

        Args:
            table_name: テーブル名
            data: カラム名と値のdict

        Returns:
            挿入されたROWID

        Example:
            >>> rowid = await db.sql_insert("users", {
            ...     "name": "Alice",
            ...     "email": "alice@example.com",
            ...     "age": 25
            ... })
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.sql_insert, table_name, data)

    async def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int:
        """
        非同期でdictとwhere条件でUPDATE

        Args:
            table_name: テーブル名
            data: 更新するカラム名と値のdict
            where: WHERE句の条件
            parameters: WHERE句のパラメータ

        Returns:
            更新された行数

        Example:
            >>> count = await db.sql_update("users",
            ...     {"age": 26, "status": "active"},
            ...     "name = ?",
            ...     ("Alice",)
            ... )
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.sql_update, table_name, data, where, parameters)

    async def sql_delete(self, table_name: str, where: str, parameters: tuple | None = None) -> int:
        """
        非同期でwhere条件でDELETE

        Args:
            table_name: テーブル名
            where: WHERE句の条件
            parameters: WHERE句のパラメータ

        Returns:
            削除された行数

        Example:
            >>> count = await db.sql_delete("users", "age < ?", (18,))
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.sql_delete, table_name, where, parameters)

    async def count(
        self,
        table_name: str | None = None,
        where: str | None = None,
        parameters: tuple | None = None,
        strict_sql_validation: bool | None = None,
        allowed_sql_functions: list[str] | None = None,
        forbidden_sql_functions: list[str] | None = None,
        override_allowed: bool = False,
    ) -> int:
        """
        非同期でレコード数を取得

        Args:
            table_name: テーブル名
            where: WHERE句の条件
            parameters: WHERE句のパラメータ
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: このクエリで一時的に許可するSQL関数のリスト
            forbidden_sql_functions: このクエリで一時的に禁止するSQL関数のリスト
            override_allowed: Trueの場合、インスタンス許可設定を無視

        Returns:
            レコード数

        Example:
            >>> count = await db.count("users", "age < ?", (18,))
        """
        await self._ensure_initialized()
        return await self._run_in_executor(
            self._db.count,
            table_name,
            where,
            parameters,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
        )

    async def vacuum(self) -> None:
        """
        非同期でデータベースを最適化（VACUUM実行）

        Example:
            >>> await db.vacuum()
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.vacuum)

    # ==================== Transaction Control ====================

    async def begin_transaction(self) -> None:
        """
        非同期でトランザクションを開始
        開始したタスクだけが、この接続の親子テーブルを利用できます。
        Reserve all tables on this connection for the current task.

        Example:
            >>> await db.begin_transaction()
            >>> try:
            ...     await db.sql_insert("users", {"name": "Alice"})
            ...     await db.sql_insert("users", {"name": "Bob"})
            ...     await db.commit()
            ... except:
            ...     await db.rollback()
        """
        await self._ensure_initialized()
        admission = self._admission
        if admission.transaction_owner is not None:
            raise NanaSQLiteTransactionError("Transaction already in progress")
        admission.transaction_owner = asyncio.current_task()
        started = False

        def begin() -> None:
            nonlocal started
            self._db.begin_transaction()
            started = True

        try:
            # Reserve first. Already accepted work must finish outside our transaction.
            await self._drain_admitted("BEGIN")
            await self._run_in_executor(begin)
        except BaseException:
            if started:
                # __aexit__ is not called when cancellation interrupts __aenter__.
                await self.rollback()
            else:
                admission.transaction_owner = None
            raise

    async def _finish_transaction(self, *, commit: bool) -> None:
        # A manual BEGIN can outlive its task. Permit explicit recovery only on
        # the opening wrapper, only after that task (and its worker) has finished.
        owner = self._admission.transaction_owner
        if not commit and owner is not None and owner.done() and self._db is not None:
            self._db._require_transaction_owner()
            self._admission.transaction_owner = asyncio.current_task()
        await self._ensure_initialized()
        db = self._db
        db._require_transaction_owner()
        try:
            await self._run_in_executor(db.commit if commit else db.rollback)
        except asyncio.CancelledError:
            # COMMIT may have completed successfully despite cancellation.
            if commit and db.in_transaction():
                await self._run_in_executor(db.rollback)
            raise
        finally:
            if not db.in_transaction():
                self._admission.transaction_owner = None

    async def commit(self) -> None:
        """
        非同期でトランザクションをコミット
        キャンセル時もコミット済みの場合があります。再試行前に結果を確認してください。
        A cancelled await may still have committed. Check before retrying.

        Example:
            >>> await db.commit()
        """
        await self._finish_transaction(commit=True)

    async def rollback(self) -> None:
        """
        非同期でトランザクションをロールバック
        手動で開始したタスクが終了した場合は、開始元で別タスクから取り消せます。
        If the owner task has exited, another task may roll back on the opening wrapper.

        Example:
            >>> await db.rollback()
        """
        await self._finish_transaction(commit=False)

    async def in_transaction(self) -> bool:
        """
        非同期でトランザクション状態を確認

        Returns:
            bool: トランザクション中の場合True

        Example:
            >>> status = await db.in_transaction()
            >>> print(f"In transaction: {status}")
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.in_transaction)

    def transaction(self):
        """
        非同期トランザクションのコンテキストマネージャ
        親子の読み書きは同じタスクで直接 await してください。別タスクには
        NanaSQLiteTransactionError を返します。取消処理は受付期限に制限されません。
        Await calls directly in the opening task. Other tasks get NanaSQLiteTransactionError.
        Cleanup waits for submitted work even after cancellation and ignores admission_timeout.

        Example:
            >>> async with db.transaction():
            ...     await db.sql_insert("users", {"name": "Alice"})
            ...     await db.sql_insert("users", {"name": "Bob"})
            ...     # 自動的にコミット、例外時はロールバック
        """
        return _AsyncTransactionContext(self)

    # ==================== Context Manager Support ====================

    async def __aenter__(self):
        """Async context manager entry"""
        await self._ensure_initialized()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close()
        return False

    async def aclear_cache(self) -> None:
        """
        メモリキャッシュをクリア (非同期)

        DBのデータは削除せず、メモリ上のキャッシュのみ破棄します。
        """
        if self._db is None:
            return
        await self._run_in_executor(self._db.clear_cache)

    async def clear_cache(self) -> None:
        """aclear_cache のエイリアス"""
        await self.aclear_cache()

    async def close(self) -> None:
        """Drain accepted work and close; caller cancellation is shielded."""
        if self._close_task is None:
            if self._admission is not None and self._admission.transaction_owner is not None:
                self._admission.check_owner()
                if self._db is not None and self._db._would_close_transaction():
                    raise NanaSQLiteTransactionError("Cannot close connection while transaction is in progress.")
            self._closing = True
            if self._owns_executor and self._admission is not None:
                self._admission.closing = True
            self._close_task = asyncio.create_task(self._close_recoverable())
        await asyncio.shield(self._close_task)

    async def _close_recoverable(self) -> None:
        try:
            await self._close_impl()
        except BaseException:
            if not self._closed:
                self._closing = False
                if self._owns_executor:
                    self._admission.closing = False
                self._close_task = None
            raise

    async def _close_impl(self) -> None:
        """
        非同期でデータベース接続を閉じる

        スレッドプールエグゼキューターもシャットダウンします。

        Example:
            >>> await db.close()
        """
        if self._closed:
            return

        if self._initialization_task is not None:
            await asyncio.gather(asyncio.shield(self._initialization_task), return_exceptions=True)
        if self._init_lock is not None:
            async with self._init_lock:
                pass
        if self._admission is not None:
            if self._admission.restore_done is not None:
                await asyncio.shield(self._admission.restore_done)
            active = tuple(self._admission.active)
            if active:
                await asyncio.gather(*(asyncio.shield(f) for f in active), return_exceptions=True)

        if self._db is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(self._executor, self._db.close)
            self._db = None

        self._closed = True
        self._table_parent = None

        # 子インスタンスに通知
        for child in self._child_instances:
            child._mark_parent_closed()
        self._child_instances.clear()

        try:
            self._close_read_pool()
        except (AttributeError, apsw.Error) as error:
            logging.getLogger(__name__).warning("Error closing read-only pool: %s", error)

        # 所有しているエグゼキューターをシャットダウン（ノンブロッキング）
        if self._owns_executor and self._executor is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._executor.shutdown, True)
            self._executor = None

    def _mark_parent_closed(self) -> None:
        """親インスタンスが閉じられた際に呼ばれる"""
        self._closed = True
        self._table_parent = None
        self._db = None
        # 子がさらに子を持っている場合も再帰的に閉じる
        for child in self._child_instances:
            child._mark_parent_closed()
        self._child_instances.clear()

    def __repr__(self) -> str:
        status = "initialized=True" if self._db is not None else "initialized=False"
        return f"AsyncNanaSQLite({self._db_path!r}, table={self._table!r}, max_workers={self._max_workers}, {status})"

    # ==================== Sync DB Access (for advanced use) ====================

    @property
    def sync_db(self) -> NanaSQLite | None:
        """
        同期DBインスタンスへのアクセス（上級者向け）

        Warning:
            このプロパティは上級者向けです。
            非同期コンテキストで同期操作を行うとイベントループがブロックされる可能性があります。
            通常は非同期メソッドを使用してください。
            取得済みの同期インスタンスを別タスクや別スレッドと共有しないでください。
            Do not pass the raw synchronous handle to another task or thread.

        Returns:
            内部のNanaSQLiteインスタンス
        """
        self._admission.check_owner()
        return self._db

    async def table(
        self,
        table_name: str,
        validator: Any | None | EllipsisType = _UNSET,
        coerce: bool | EllipsisType = _UNSET,
        hooks: list[NanaHook] | None | EllipsisType = _UNSET,
        warn_duplicate_table_instance: bool | EllipsisType = _UNSET,
        *,
        ttl_scope: Literal["cache", "database"] | None = None,
    ) -> AsyncNanaSQLite:
        """
        非同期でサブテーブルのAsyncNanaSQLiteインスタンスを取得

        既に初期化済みの親インスタンスから呼ばれることを想定しています。
        接続とエグゼキューターは親インスタンスと共有されます。

        ⚠️ 重要な注意事項:
        - 同じテーブルに対して複数のインスタンスを作成しないでください
          各インスタンスは独立したキャッシュを持つため、キャッシュ不整合が発生します
        - 推奨: テーブルインスタンスを変数に保存して再利用してください

        非推奨:
            sub1 = await db.table("users")
            sub2 = await db.table("users")  # キャッシュ不整合の原因

        推奨:
            users_db = await db.table("users")
            # users_dbを使い回す

        Args:
            table_name: 取得するサブテーブル名
            ttl_scope: TTL の失効対象。Override the parent TTL scope for this child only.
            validator: このテーブル用の validkit-py スキーマ。
                       指定しない場合は親インスタンスのスキーマを引き継ぐ。
                       ``None`` を明示的に渡すとバリデーションなしで使用できる。
            coerce: ``True`` の場合、validkit-py の自動変換機能を有効にする。
                    指定しない場合は親インスタンスの設定を引き継ぐ。
            hooks: このテーブル用のフックのリスト。
                   指定しない場合は親インスタンスのフックを引き継ぐ。
                   ``None`` を明示的に渡すとフックなしで使用できる。
            warn_duplicate_table_instance: 同じDB・同じテーブルの既存 table() インスタンスがある場合に警告する。
                                           指定しない場合は親インスタンスの設定を引き継ぐ。

        Returns:
            AsyncNanaSQLite: 指定したテーブルを操作するAsyncNanaSQLiteインスタンス

        Example:
            >>> async with AsyncNanaSQLite("mydata.db", table="main") as db:
            ...     users_db = await db.table("users")
            ...     products_db = await db.table("products")
            ...     await users_db.aset("user1", {"name": "Alice"})
            ...     await products_db.aset("prod1", {"name": "Laptop"})
        """
        # 親インスタンスが初期化済みであることを確認
        await self._ensure_initialized()

        loop = asyncio.get_running_loop()
        sub_db = await self._run_in_executor(
            lambda: self._db.table(
                table_name,
                ttl_scope=ttl_scope,
                validator=validator,
                coerce=coerce,
                hooks=hooks,
                warn_duplicate_table_instance=warn_duplicate_table_instance,
            ),
        )

        # 新しいAsyncNanaSQLiteラッパーを作成（__init__をバイパス）
        async_sub_db: AsyncNanaSQLite = object.__new__(AsyncNanaSQLite)
        async_sub_db._db_path = self._db_path
        async_sub_db._table = table_name
        async_sub_db._json_backend = sub_db.json_backend
        async_sub_db._temp_store = self._temp_store
        async_sub_db._bulk_load = self._bulk_load
        async_sub_db._optimize = self._optimize
        async_sub_db._cache_size_mb = self._cache_size_mb
        async_sub_db._max_workers = self._max_workers
        async_sub_db._thread_name_prefix = self._thread_name_prefix + f"_{table_name}"
        async_sub_db._db = sub_db  # 接続を共有した同期版DBを設定
        async_sub_db._closed = False  # クローズ状態を初期化
        async_sub_db._closing = False
        async_sub_db._close_task = None
        async_sub_db._initialization_task = None
        async_sub_db._admission = self._admission
        async_sub_db._cache_consistency = self._cache_consistency
        async_sub_db._memory_first = sub_db._memory_first
        async_sub_db._init_lock = None
        async_sub_db._loop = loop  # イベントループを共有
        async_sub_db._executor = self._executor  # 同じエグゼキューターを共有
        async_sub_db._owns_executor = False  # エグゼキューターは所有しない
        async_sub_db._is_connection_owner = False  # 接続の所有権はない
        # セキュリティ関連の設定も親インスタンスから継承する
        async_sub_db._strict_sql_validation = self._strict_sql_validation
        async_sub_db._allowed_sql_functions = self._allowed_sql_functions
        async_sub_db._forbidden_sql_functions = self._forbidden_sql_functions
        async_sub_db._max_clause_length = self._max_clause_length
        # バリデーションスキーマを引き継ぐ
        async_sub_db._validator_raw = self._validator if validator is _UNSET else validator
        # coerce 設定を引き継ぐ
        async_sub_db._coerce_raw = self._coerce if coerce is _UNSET else bool(coerce)
        async_sub_db._hooks_raw = self._hooks if hooks is _UNSET else hooks
        # キャッシュ関連の設定を親インスタンスから継承する
        async_sub_db._cache_strategy = self._cache_strategy
        async_sub_db._cache_size = self._cache_size
        async_sub_db._cache_ttl = self._cache_ttl
        async_sub_db._cache_persistence_ttl = sub_db._cache_persistence_ttl_raw
        # 暗号化関連の設定を親インスタンスから継承する
        async_sub_db._encryption_key = self._encryption_key
        async_sub_db._encryption_mode = self._encryption_mode
        async_sub_db._allow_legacy_plaintext = self._allow_legacy_plaintext
        async_sub_db._lock_timeout = self._lock_timeout
        async_sub_db._warn_duplicate_table_instance = (
            self._warn_duplicate_table_instance
            if warn_duplicate_table_instance is _UNSET
            else bool(warn_duplicate_table_instance)
        )
        # v2アーキテクチャ関連の設定を親インスタンスから継承する
        async_sub_db._v2_mode = getattr(self, "_v2_mode", False)
        async_sub_db._flush_mode = getattr(self, "_flush_mode", "immediate")
        async_sub_db._flush_interval = getattr(self, "_flush_interval", 3.0)
        async_sub_db._flush_count = getattr(self, "_flush_count", 100)
        async_sub_db._v2_chunk_size = getattr(self, "_v2_chunk_size", 1000)
        async_sub_db._v2_max_dlq_size = getattr(self, "_v2_max_dlq_size", 1000)
        async_sub_db._v2_enable_metrics = getattr(self, "_v2_enable_metrics", False)
        # 子インスタンス管理
        async_sub_db._child_instances = weakref.WeakSet()
        async_sub_db._table_parent = self
        self._child_instances.add(async_sub_db)

        # Read-Only Pool は sub-instance では使用しない (シンプルさと後方互換性のため)
        async_sub_db._read_pool_size = 0
        async_sub_db._read_pool = None
        return async_sub_db

    # ==================== Async Method Aliases (Consistency & Stability) ====================
    # For a fully 'a'-prefixed API and compatibility with all tests/benchmarks

    aload_all = load_all
    arefresh = refresh
    ais_cached = is_cached
    abatch_update = batch_update
    abatch_update_partial = batch_update_partial
    abatch_delete = batch_delete
    ato_dict = to_dict
    acopy = copy
    aget_fresh = get_fresh
    aset_model = set_model
    aget_model = get_model
    aexecute = execute
    aexecute_many = execute_many
    afetch_one = fetch_one
    afetch_all = fetch_all

    async def abackup(
        self,
        target_path: str,
        *,
        verify: bool = True,
        flush: bool = True,
        allow_incomplete: bool = False,
    ) -> None:
        """
        非同期でデータベースを指定のパスにバックアップします。

        Args:
            target_path: バックアップ先のファイルパス
            verify: バックアップ作成後に整合性を検証する
            flush: v2/memory_first の保留書き込みを先に同期フラッシュする
            allow_incomplete: DLQ が残る状態でのバックアップを許可する
        """
        await self._ensure_initialized()
        operation = functools.partial(
            self._db.backup,
            target_path,
            verify=verify,
            flush=flush,
            allow_incomplete=allow_incomplete,
        )
        await self._run_in_executor(operation)

    def _restore_exclusive(self, source_path: str) -> None:
        # File replacement leaves old readers on a detached database on POSIX
        # and can fail outright on Windows. Release every reader before restore.
        self._close_read_pool()
        try:
            self._db.restore(source_path)
        finally:
            if self._read_pool_size > 0 and not self._db._is_closed:
                try:
                    self._read_pool = self._open_read_pool()
                except Exception as error:
                    raise NanaSQLiteConnectionError(
                        "Could not reopen the read pool. Close and reopen the database to check the restore result."
                    ) from error

    async def arestore(self, source_path: str) -> None:
        """Restore a file backup on the primary instance with other connections closed.
        Use arestore() to rebuild the SQL read pool after replacing the file.
        Pending work drains within admission_timeout. New parent and child operations raise
        NanaSQLiteTransactionError until completion. Cancellation after submission waits for the
        worker and may leave the restored file in place. Check the result before retrying.
        If the pool cannot reopen, close and reopen the client after NanaSQLiteConnectionError.

        他の接続を閉じてから親の arestore() で復元し、SQL 読取プールを再作成します。
        受付済み処理の完了を admission_timeout まで待ちます。復元中の親子の新規操作は
        NanaSQLiteTransactionError になります。投入後に取り消しても復元は完了し得ます。
        処理終了を待ってから結果を確認してください。プール再作成失敗による
        NanaSQLiteConnectionError が出た場合は接続を閉じて開き直してください。

        Args:
            source_path: Path to the backup file.
            source_path: リストア元のファイルパス
        """
        await self._ensure_initialized()
        if not self._is_connection_owner:
            raise NanaSQLiteConnectionError("Call arestore() on the primary instance, not a table().")
        admission = self._admission
        if admission.transaction_owner is not None:
            raise NanaSQLiteTransactionError("Cannot restore while a transaction is in progress.")
        loop = asyncio.get_running_loop()
        done = loop.create_future()
        admission.restore_done = done
        try:
            await self._drain_admitted("restore")
            await admission.run_owned(loop.run_in_executor(self._executor, self._restore_exclusive, source_path))
        finally:
            # If the rebuild failed, block parent and child operations even if
            # cancellation masked the worker's exception. close() still works.
            admission.pool_failed = self._read_pool_size > 0 and self._read_pool is None
            admission.restore_done = None
            done.set_result(None)

    async def apragma(self, pragma_name: str, value: Any = None) -> Any:
        """
        非同期で PRAGMA を実行します。

        Args:
            pragma_name: PRAGMA名
            value: 設定する値（Noneの場合は取得）

        Returns:
            PRAGMAの結果
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.pragma, pragma_name, value)

    async def aget_table_schema(self, table_name: str | None = None) -> list[dict]:
        """
        非同期でテーブルのスキーマ情報を取得します。

        Args:
            table_name: 対象のテーブル名（Noneの場合は自身のテーブル）

        Returns:
            スキーマ情報のリスト
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.get_table_schema, table_name)

    async def alist_indexes(self, table_name: str | None = None) -> list[dict[str, Any]]:
        """
        非同期で明示的なインデックス一覧を取得します。
        List explicit indexes across all tables unless a table name is supplied.

        Args:
            table_name: 対象のテーブル名（Noneの場合は全テーブル）

        Returns:
            name、table、sql を含む辞書のリスト。
            A list of dictionaries containing name, table and sql.
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.list_indexes, table_name)

    async def aalter_table_add_column(self, table_name: str, column_name: str, column_type: str) -> None:
        """
        非同期でテーブルにカラムを追加します。

        Args:
            table_name: テーブル名
            column_name: カラム名
            column_type: カラムの型定義
        """
        await self._ensure_initialized()
        await self._run_in_executor(self._db.alter_table_add_column, table_name, column_name, column_type)

    async def aupsert(
        self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None
    ) -> int | None:
        """
        非同期で UPSERT 操作を実行します。

        Args:
            table_name: テーブル名、または第2引数がNoneの場合はキー名
            data: カラム名と値のdict、または第1引数がキー名の場合は値
            conflict_columns: 競合判定に使用するカラム（Noneの場合はINSERT OR REPLACE）

        Returns:
            挿入・更新した行の ROWID。変更なしは 0、行 ID が参照できない表と KV 保存は None。
            Returns the affected rowid before AFTER triggers, 0 for no change, or None for KV writes
            and tables without an accessible rowid.
        """
        await self._ensure_initialized()
        return await self._run_in_executor(self._db.upsert, table_name, data, conflict_columns)

    upsert = aupsert
    acreate_table = create_table
    acreate_index = create_index
    aquery = query
    aquery_with_pagination = query_with_pagination
    atable = table
    atable_exists = table_exists
    alist_tables = list_tables
    adrop_table = drop_table
    asql_insert = sql_insert
    asql_update = sql_update
    asql_delete = sql_delete
    acount = count
    avacuum = vacuum

    def _shared_query_impl(
        self,
        table_name: str,
        columns: list[str],
        where: str,
        parameters: tuple | None,
        order_by: str,
        limit: int,
        offset: int | None = None,
        group_by: str | None = None,
        strict_sql_validation: bool | None = None,
        allowed_sql_functions: list[str] | None = None,
        forbidden_sql_functions: list[str] | None = None,
        override_allowed: bool = False,
    ) -> list[dict]:
        """Internal shared implementation for query execution"""
        target_table = self._db._safe_table if table_name is None else self._db._sanitize_identifier(table_name)

        # Validation (Delegated to Main Instance logic)
        v_args = {
            "strict": strict_sql_validation,
            "allowed": allowed_sql_functions,
            "forbidden": forbidden_sql_functions,
            "override_allowed": override_allowed,
        }

        # table_name is already validated via _sanitize_identifier above
        self._db._validate_expression(where, **v_args, context="where")
        self._db._validate_expression(order_by, **v_args, context="order_by")
        self._db._validate_expression(group_by, **v_args, context="group_by")
        if columns:
            for col in columns:
                self._db._validate_expression(col, **v_args, context="column")

        # Column handling
        if columns is None:
            columns_sql = "*"
        else:
            safe_cols = []
            for col in columns:
                if IDENTIFIER_PATTERN.match(col):
                    safe_cols.append(self._db._sanitize_identifier(col))
                else:
                    safe_cols.append(col)
            columns_sql = ", ".join(safe_cols)

        # Validate limit
        if limit is not None:
            if not isinstance(limit, int):
                raise ValueError(f"limit must be an integer, got {type(limit).__name__}")
            if limit < 0:
                raise ValueError("limit must be non-negative")

        if offset is not None:
            if not isinstance(offset, int):
                raise ValueError(f"offset must be an integer, got {type(offset).__name__}")
            if offset < 0:
                raise ValueError("offset must be non-negative")

        # SQL Construction
        sql = f"SELECT {columns_sql} FROM {target_table}"  # nosec
        if where:
            sql += f" WHERE {where}"
        if group_by:
            sql += f" GROUP BY {group_by}"
        if order_by:
            sql += f" ORDER BY {order_by}"
        if limit is not None:
            sql += f" LIMIT {limit}"
        if offset is not None:
            if limit is None:
                sql += " LIMIT -1"
            sql += f" OFFSET {offset}"

        # Match the synchronous query's write-back barrier before using the pool.
        if self._db._v2_engine:
            self._db._v2_engine.flush(wait=True, skip_if_idle=True)
        try:
            with self._read_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(sql, parameters)

                return NanaSQLite._query_rows(cursor)
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(f"Failed to execute query: {e}", original_error=e) from e

    aget_cache_stats = get_cache_stats
    get = aget
    count_present = acount_present
    put_if_absent = aput_if_absent
    iter_keys = aiter_keys
    iter_items = aiter_items
    iter_values = aiter_values
    afind_items_by = find_items_by
    contains = acontains
    keys = akeys
    values = avalues
    items = aitems
    flush = aflush
    increment = aincrement
    patch = apatch
    get_dlq = aget_dlq
    retry_dlq = aretry_dlq
    clear_dlq = aclear_dlq
    get_v2_metrics = aget_v2_metrics


class _AsyncTransactionContext:
    """非同期トランザクションのコンテキストマネージャ"""

    def __init__(self, db: AsyncNanaSQLite):
        self.db = db

    async def __aenter__(self):
        await self.db.begin_transaction()
        return self.db

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            try:
                await self.db.commit()
            except BaseException:
                # A failed COMMIT (e.g. SQLITE_BUSY) can leave a live transaction.
                if self.db._admission.transaction_owner is asyncio.current_task():
                    await self.db.rollback()
                raise
        else:
            await self.db.rollback()
        return False
