"""
NanaSQLite: APSW SQLite-backed dict wrapper with memory caching.

通常のPython dictをラップし、操作時にSQLite永続化処理を行う。
- 書き込み: 即時SQLiteへ永続化
- 読み込み: デフォルトは遅延ロード（使用時）、一度読み込んだらメモリ管理
- 一括ロード: bulk_load=Trueで起動時に全データをメモリに展開
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import stat
import tempfile
import threading
import warnings
import weakref
from collections.abc import Callable, Iterator, MutableMapping
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from functools import lru_cache, wraps
from types import MethodType
from typing import TYPE_CHECKING, Any, Literal, overload

import apsw

from .cache import MISSING, CacheStrategy, CacheType, TTLCache, create_cache
from .compat import (
    _UNSET,
    IDENTIFIER_PATTERN,
    EllipsisType,
)
from .compat import (
    HAS_ORJSON as HAS_ORJSON,
)
from .compat import (
    HAS_VALIDKIT as HAS_VALIDKIT,
)
from .compat import (
    orjson as orjson,
)
from .compat import (
    validkit_validate as validkit_validate,
)
from .exceptions import (
    NanaSQLiteClosedError,
    NanaSQLiteConnectionError,
    NanaSQLiteDatabaseError,
    NanaSQLiteLockError,
    NanaSQLiteTransactionError,
    NanaSQLiteValidationError,
)
from .hooks import BaseHook, UniqueHook
from .sql_utils import fast_validate_sql_chars, find_sql_functions, kvs_upsert_sql, sanitize_sql_for_function_scan
from .v2_engine import V2Engine

try:
    from cryptography.exceptions import InvalidTag  # noqa: F401
    from cryptography.fernet import Fernet  # noqa: F401
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305  # noqa: F401

    HAS_CRYPTOGRAPHY = True
except ImportError:
    HAS_CRYPTOGRAPHY = False

# Hooks type stub for type checking only
if TYPE_CHECKING:
    from .hooks import ValidkitHook  # noqa: F401
    from .protocols import NanaHook

logger = logging.getLogger(__name__)

# Sentinel object for missing keys in DB
_NOT_FOUND = object()
_DEFAULT_BATCH_VALIDATOR = BaseHook.validate_batch_write

# SQL literals to avoid duplication
_BEGIN_IMMEDIATE = "BEGIN IMMEDIATE"
_NEGATIVE_CACHE_LIMIT = 4096
_BATCH_GET_CHUNK_SIZE = 900
_SNAPSHOT_SAMPLE_SIZE = 64
_BATCH_GET_FULL_PLACEHOLDERS = ",".join("?" for _ in range(_BATCH_GET_CHUNK_SIZE))
_SNAPSHOT_VALUES = ",".join("(?)" for _ in range(_BATCH_GET_CHUNK_SIZE))
_JSON_PATH_STEP = re.compile(r'\.(?:"(?:[^"\\]|\\.)*"|[^".\[][^.\[]*)|\[(?:[0-9]+|#(?:-[0-9]+)?)\]', re.DOTALL)


def _new_snapshot_keys(chunk: tuple[str, ...], seen: dict[str, None]) -> tuple[str, ...]:
    """Filter repeated bindings without moving keys between input chunks."""
    distinct = dict.fromkeys(chunk)
    fresh = tuple(key for key in distinct if key not in seen)
    if fresh:
        seen.update(distinct)
    return fresh


def _resolve_json_backend(name: str) -> Literal["json", "orjson"]:
    if not isinstance(name, str) or name not in ("auto", "json", "orjson"):
        raise NanaSQLiteValidationError("json_backend must be 'auto', 'json' or 'orjson'")
    if name == "orjson" and not HAS_ORJSON:
        raise ImportError("json_backend='orjson' requires the optional orjson package")
    return "orjson" if name == "orjson" or (name == "auto" and HAS_ORJSON) else "json"


_TEMP_STORE_PRAGMAS = {
    "default": "PRAGMA temp_store = DEFAULT",
    "file": "PRAGMA temp_store = FILE",
    "memory": "PRAGMA temp_store = MEMORY",
}


def _validate_temp_store(name: str | None) -> None:
    if name is not None and (not isinstance(name, str) or name not in _TEMP_STORE_PRAGMAS):
        raise NanaSQLiteValidationError("temp_store must be None, 'default', 'file' or 'memory'")


def _resolve_ttl_scope(strategy: CacheType | str, scope: str | None, persistence: bool | None) -> bool:
    if scope is None:
        return bool(persistence)
    if strategy != CacheType.TTL or scope not in ("cache", "database"):
        raise NanaSQLiteValidationError("ttl_scope must be 'cache' or 'database' with cache_strategy='ttl'")
    if persistence is not None and persistence != (scope == "database"):
        raise NanaSQLiteValidationError("ttl_scope conflicts with cache_persistence_ttl")
    return scope == "database"


@dataclass(frozen=True)
class _Expiry:
    connection: apsw.Connection
    version: int
    digest: bytes


def _quote_json_path(path: str) -> str:
    # SQLite stops walking a path at the first missing member. An invalid suffix
    # can otherwise survive CREATE INDEX and break a later insert or update.
    if not path.startswith("$") or "\x00" in path:
        raise NanaSQLiteValidationError("path must be a SQLite JSON path starting with '$'")
    offset = 1
    while offset < len(path):
        step = _JSON_PATH_STEP.match(path, offset)
        if step is None:
            raise NanaSQLiteValidationError("invalid SQLite JSON path")
        offset = step.end()
    return "'" + path.replace("'", "''") + "'"


_cached_json_path = lru_cache(maxsize=128)(_quote_json_path)


def _integrity_check_ok(rows: Any) -> bool:
    """Return True only when SQLite's integrity_check reports exactly ``ok``."""
    normalized = [str(row[0]).strip().lower() for row in rows if row]
    return normalized == ["ok"]


def _validate_finite_number(value: Any, name: str) -> int | float:
    """Validate public numeric inputs without accepting bool or non-finite floats."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NanaSQLiteValidationError(f"{name} must be an int or float, not {type(value).__name__}")
    if not math.isfinite(value):
        raise NanaSQLiteValidationError(f"{name} must be finite")
    return value


def _skip_sql_prefix(sql: str, start: int = 0) -> int:
    """Skip whitespace and SQL comments before the first statement token."""
    length = len(sql)
    index = start
    while index < length:
        while index < length and sql[index].isspace():
            index += 1
        if sql.startswith("--", index):
            newline = sql.find("\n", index + 2)
            index = length if newline < 0 else newline + 1
            continue
        if sql.startswith("/*", index):
            comment_end = sql.find("*/", index + 2)
            index = length if comment_end < 0 else comment_end + 2
            continue
        break
    return index


def _sql_statement_keyword(sql: str) -> str:
    """Return the effective top-level SQL keyword.

    A simple ``startswith`` check is not sufficient here: callers may put
    comments before a statement, and a read-only CTE starts with ``WITH``.
    The scanner deliberately understands only SQL quoting/comments and
    parentheses; it does not attempt to validate the complete SQL grammar.
    """
    index = _skip_sql_prefix(sql)
    word_match = re.match(r"[A-Za-z_]\w*", sql[index:])
    if word_match is None:
        return ""
    first_word = word_match.group(0).upper()
    if first_word != "WITH":
        return first_word

    index += word_match.end()
    depth = 0
    cte_body_closed = False
    length = len(sql)
    while index < length:
        index = _skip_sql_prefix(sql, index)
        if index >= length:
            break

        char = sql[index]
        if char in ("'", '"', "`", "["):
            closing = "]" if char == "[" else char
            index += 1
            while index < length:
                if sql[index] == closing:
                    # SQL escapes quote characters by doubling them.
                    if index + 1 < length and sql[index + 1] == closing and closing != "]":
                        index += 2
                        continue
                    index += 1
                    break
                index += 1
            continue
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")":
            if depth > 0:
                depth -= 1
                if depth == 0:
                    cte_body_closed = True
            index += 1
            continue
        word_match = re.match(r"[A-Za-z_]\w*", sql[index:])
        if word_match is not None:
            word = word_match.group(0).upper()
            if depth == 0 and cte_body_closed and word in {
                "SELECT",
                "INSERT",
                "UPDATE",
                "DELETE",
                "REPLACE",
                "VALUES",
            }:
                return word
            index += word_match.end()
            continue
        index += 1
    return first_word


def _is_read_sql(sql: str) -> bool:
    """Return whether *sql* is a statement whose rows can be read directly."""
    return _sql_statement_keyword(sql) in {"SELECT", "PRAGMA", "EXPLAIN", "VALUES"}


def _apply_increment_value(
    current: Any,
    amount: int | float,
    *,
    field: str | None,
    default: int | float | None,
) -> Any:
    """Pure implementation used by increment() and development specifications."""
    amount = _validate_finite_number(amount, "amount")
    if default is not None:
        default = _validate_finite_number(default, "default")

    if field is None:
        if current is _NOT_FOUND:
            if default is None:
                raise KeyError("value")
            base = default
        else:
            base = current
        if base is None:
            raise NanaSQLiteValidationError("stored value must be an int or float, not NoneType")
        base = _validate_finite_number(base, "stored value")
        result = base + amount
        return _validate_finite_number(result, "increment result")

    if not isinstance(field, str) or not field:
        raise NanaSQLiteValidationError("field must be a non-empty string or None")
    if current is _NOT_FOUND:
        if default is None:
            raise KeyError(field)
        value: dict[str, Any] = {}
    elif not isinstance(current, dict):
        raise NanaSQLiteValidationError("stored value must be a dict when field is specified")
    else:
        value = dict(current)

    if field in value:
        base = _validate_finite_number(value[field], f"field '{field}'")
    elif default is not None:
        base = default
    else:
        raise KeyError(field)
    result = base + amount
    value[field] = _validate_finite_number(result, "increment result")
    return value


def _apply_shallow_patch(current: Any, changes: Any, *, create: bool) -> dict[str, Any]:
    """Pure shallow-merge implementation used by patch() and development specs."""
    if not isinstance(changes, dict):
        raise NanaSQLiteValidationError("changes must be a dict")
    if current is _NOT_FOUND:
        if not create:
            raise KeyError("value")
        current = {}
    if not isinstance(current, dict):
        raise NanaSQLiteValidationError("stored value must be a dict")
    result = dict(current)
    result.update(changes)
    return result

# PERF-10: Pre-compile combined dangerous-SQL-patterns regex at module level.
# Combining 4 separate re.search() calls into one avoids redundant scanning
# and Python regex compilation overhead on every _validate_expression() call.
_DANGEROUS_SQL_RE = re.compile(
    r";|--|/\*|\b(?:DROP|DELETE|UPDATE|INSERT|TRUNCATE|ALTER|ATTACH|DETACH|CREATE|REINDEX|REPLACE)\b",
    re.IGNORECASE,
)
# Structural injection patterns (comment markers and semicolons) that
# sanitize_sql_for_function_scan() strips before the main dangerous-pattern check.
# We must detect these on the *raw* expression before sanitization.
_STRUCTURAL_INJECTION_RE = re.compile(r";|--|/\*")
# SEC-01 hardening: block subquery / DML keywords inside ORDER BY and GROUP BY.
# SELECT is intentionally absent from _DANGEROUS_SQL_RE (which covers DDL only),
# so we need a dedicated pattern for read-only subquery exfiltration via ordering.
_ORDERBY_SUBQUERY_KEYWORDS_RE = re.compile(
    r"\b(?:SELECT|FROM|JOIN|UNION|WHERE|HAVING|LIMIT|OFFSET|EXCEPT|INTERSECT)\b",
    re.IGNORECASE,
)
_COLUMN_SUBQUERY_KEYWORDS_RE = re.compile(
    r"\b(?:SELECT|FROM|JOIN|UNION|EXCEPT|INTERSECT)\b",
    re.IGNORECASE,
)


@dataclass
class V2Config:
    """
    v2エンジンの設定をまとめたコンフィグクラス。
    NanaSQLite と AsyncNanaSQLite の ``v2_config`` 引数に渡すことで、
    v2 関連のパラメータをひとまとめにできます。

    Example:
        >>> from nanasqlite import NanaSQLite, V2Config
        >>> cfg = V2Config(flush_mode="time", flush_interval=5.0, max_dlq_size=1000, enable_metrics=True)
        >>> db = NanaSQLite("mydata.db", v2_mode=True, v2_config=cfg)
    """

    flush_mode: Literal["immediate", "count", "time", "manual"] = "immediate"
    flush_interval: float = 3.0
    flush_count: int = 100
    chunk_size: int = 1000
    max_dlq_size: int | None = 1000
    enable_metrics: bool = False

    def __post_init__(self) -> None:
        """Reject invalid scheduling values before an engine is created."""
        if self.flush_mode not in ("immediate", "count", "time", "manual"):
            raise ValueError(f"Invalid flush_mode: {self.flush_mode}")
        if (
            isinstance(self.flush_interval, bool)
            or not isinstance(self.flush_interval, (int, float))
            or not math.isfinite(self.flush_interval)
            or self.flush_interval <= 0
        ):
            raise ValueError("flush_interval must be a positive finite number")
        if isinstance(self.flush_count, bool) or not isinstance(self.flush_count, int) or self.flush_count <= 0:
            raise ValueError("flush_count must be a positive integer")
        if isinstance(self.chunk_size, bool) or not isinstance(self.chunk_size, int) or self.chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer")
        if self.max_dlq_size is not None and (
            isinstance(self.max_dlq_size, bool)
            or not isinstance(self.max_dlq_size, int)
            or self.max_dlq_size <= 0
        ):
            raise ValueError("max_dlq_size must be None or a positive integer")


class _ConnectionState:
    """One transaction and a weak registry of caches per shared SQLite connection."""

    def __init__(self) -> None:
        self.owner: NanaSQLite | None = None
        self.rollback_only = False
        self.batch_depth = 0
        self.tables: weakref.WeakSet[NanaSQLite] = weakref.WeakSet()


class _TimedLockContext:
    """
    PERF-04: Lightweight context manager for timed RLock acquisition.
    Used only when lock_timeout is set; the common case (no timeout) returns
    the RLock directly to avoid @contextmanager generator overhead.
    """

    __slots__ = ("_lock", "_timeout")

    def __init__(self, lock: threading.RLock, timeout: float) -> None:
        self._lock = lock
        self._timeout = timeout

    def __enter__(self) -> _TimedLockContext:
        if not self._lock.acquire(timeout=self._timeout):
            raise NanaSQLiteLockError(f"Failed to acquire lock within {self._timeout}s")
        return self

    def __exit__(self, *args: object) -> None:
        self._lock.release()


def _coherent_cache(method):
    """Keep freshness checks and cache use in one shared-connection lock."""
    # Avoid allocating *args/**kwargs on the default dict hot paths.
    if method.__name__ == "__getitem__":
        @wraps(method)
        def read(self, key):
            if self._is_closed or self._parent_closed:
                self._check_connection()
            if self._cache_consistency == "auto":
                with self._acquire_lock():
                    self._sync_cache_version()
                    return method(self, key)
            # Preserve the pre-feature positive-cache hot path without an
            # extra function call. Misses and all hook/eviction semantics stay
            # in the original implementation.
            if not self._lru_mode and not self._has_hooks:
                try:
                    return self._data[key]
                except KeyError:
                    pass
            return method(self, key)
        return read
    if method.__name__ == "__setitem__":
        @wraps(method)
        def write(self, key, value):
            if self._cache_consistency != "auto":
                return method(self, key, value)
            with self._acquire_lock():
                self._sync_cache_version()
                return method(self, key, value)
        return write
    if method.__name__ in ("__getitem__", "__contains__", "__delitem__"):
        @wraps(method)
        def keyed(self, key):
            if self._cache_consistency != "auto":
                return method(self, key)
            with self._acquire_lock():
                self._sync_cache_version()
                return method(self, key)
        return keyed

    @wraps(method)
    def wrapped(self, *args, **kwargs):
        if self._cache_consistency != "auto":
            return method(self, *args, **kwargs)
        with self._acquire_lock():
            self._sync_cache_version()
            return method(self, *args, **kwargs)
    return wrapped


class NanaSQLite(MutableMapping):
    """
    APSW SQLite-backed dict wrapper with Security and Connection Enhancements (v1.2.0).
    (APSW SQLiteをバックエンドとした、セキュリティ・接続管理強化版の辞書型ラッパー (v1.2.0))

    Internally maintains a Python dict and synchronizes with SQLite during operations.
    In v1.2.0, enhanced dynamic SQL validation, ReDoS protection, and strict connection management are introduced.

    内部でPython dictを保持し、操作時にSQLiteとの同期を行います。
    v1.2.0では、動的SQLのバリデーション強化、ReDoS対策、および厳格な接続管理が導入されています。

    Args:
        db_path: SQLiteデータベースファイルのパス
        table: 使用するテーブル名 (デフォルト: "data")
        bulk_load: Trueの場合、初期化時に全データをメモリに読み込む
        strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否 (v1.2.0)
        max_clause_length: SQL句の最大長（ReDoS対策、v1.2.0）
        validator: validkit-py のスキーマ。指定すると値の書き込み時にバリデーションを実行 (オプション)
        coerce: True の場合、validator に基づいて値を型変換してから永続化する (オプション)
    """

    _table_instance_registry: dict[tuple[str, str], weakref.ReferenceType[NanaSQLite]] = {}
    _table_instance_registry_lock = threading.Lock()

    def __init__(
        self,
        db_path: str,
        table: str = "data",
        bulk_load: bool = False,
        optimize: bool = True,
        cache_size_mb: int = 64,
        strict_sql_validation: bool = True,
        validator: Any | None = None,
        coerce: bool = False,
        v2_mode: bool = False,
        v2_config: V2Config | None = None,
        *,
        json_backend: Literal["auto", "json", "orjson"] = "auto",
        temp_store: Literal["default", "file", "memory"] | None = None,
        ttl_scope: Literal["cache", "database"] | None = None,
        **kwargs: Any,
    ):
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
            temp_store: SQLite temporary storage preference ("default", "file" or "memory").
                None preserves MEMORY with optimize=True and SQLite's setting otherwise.
                一時領域の設定。実際の配置は SQLite のビルドにも依存します。
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: 追加で許可するSQL関数のリスト
            forbidden_sql_functions: 明示的に禁止するSQL関数のリスト
            max_clause_length: SQL句の最大長（ReDoS対策）。Noneで制限なし
            lock_timeout: ロック取得のタイムアウト秒数。Noneで無制限待機
            validator: validkit-py のスキーマ（辞書または Schema オブジェクト）。
            coerce: ``True`` の場合、validkit-py の自動変換（コアース）機能を有効にする。
            v2_mode: True の場合、新アーキテクチャ（バックグラウンド非同期書き込み）を有効化
            flush_mode: v2のフラッシュモード (immediate, count, time, manual)
            flush_interval: v2のtimeモード時の秒数
            flush_count: v2のcountモード時の書き込み閾値
            v2_chunk_size: v2フラッシュ時のトランザクション最大件数
            v2_enable_metrics: True の場合、v2エンジンのフラッシュメトリクスを収集する（オプション）
            allow_legacy_plaintext: AEAD有効時に旧平文行の読み込みを許可する（移行時のみ）
            cache_consistency: "manual" (default) or "auto". Auto polls for
                external/shared-connection changes and requires immediate persistence.
            _shared_connection: 内部用：共有する接続
            _shared_lock: 内部用：共有するロック
        """
        self._json_backend = _resolve_json_backend(json_backend)
        _validate_temp_store(temp_store)
        self._temp_store = temp_store
        self._json_loads = orjson.loads if self._json_backend == "orjson" else json.loads
        self._db_path: str = db_path
        # Extract parameters from kwargs for backward compatibility and internal use
        encryption_key = kwargs.get("encryption_key")
        encryption_mode = kwargs.get("encryption_mode", "aes-gcm")
        allow_legacy_plaintext = bool(kwargs.get("allow_legacy_plaintext", False))
        hooks = kwargs.get("hooks")
        cache_strategy = kwargs.get("cache_strategy", CacheType.UNBOUNDED)
        lock_timeout = kwargs.get("lock_timeout")
        flush_mode = kwargs.get("flush_mode", "immediate")
        flush_interval = kwargs.get("flush_interval", 3.0)
        flush_count = kwargs.get("flush_count", 100)
        v2_chunk_size = kwargs.get("v2_chunk_size", 1000)
        v2_max_dlq_size = kwargs.get("v2_max_dlq_size", 1000)
        v2_enable_metrics = kwargs.get("v2_enable_metrics", False)
        cache_size = kwargs.get("cache_size")
        cache_ttl = kwargs.get("cache_ttl")
        cache_persistence_ttl = _resolve_ttl_scope(cache_strategy, ttl_scope, kwargs.get("cache_persistence_ttl"))
        warn_duplicate_table_instance = kwargs.get("warn_duplicate_table_instance", True)
        allowed_sql_functions = kwargs.get("allowed_sql_functions")
        forbidden_sql_functions = kwargs.get("forbidden_sql_functions")
        max_clause_length = kwargs.get("max_clause_length", 1000)
        memory_first = bool(kwargs.get("memory_first", False))
        self._cache_consistency = kwargs.get("cache_consistency", "manual")
        if self._cache_consistency not in ("manual", "auto"):
            raise NanaSQLiteValidationError("cache_consistency must be 'manual' or 'auto'")
        if self._cache_consistency == "auto" and (v2_mode or memory_first or cache_persistence_ttl):
            raise NanaSQLiteValidationError(
                "Automatic cache consistency requires immediate persistence without persistence TTL"
            )
        self._cache_version: tuple[int, int, bool] | None = None
        memory_flush_interval = kwargs.get("memory_flush_interval", 5.0)
        _shared_connection = kwargs.get("_shared_connection")
        _shared_lock = kwargs.get("_shared_lock")
        _shared_v2_engine = kwargs.get("_shared_v2_engine")

        if memory_first:
            if cache_strategy not in (CacheType.UNBOUNDED, "unbounded") or cache_size is not None:
                raise NanaSQLiteValidationError(
                    "memory_first=True requires the default unbounded cache without cache_size"
                )
            if cache_persistence_ttl:
                raise NanaSQLiteValidationError("memory_first=True cannot be combined with cache_persistence_ttl")
            v2_mode = True
            bulk_load = True
            if "flush_mode" not in kwargs:
                flush_mode = "time"
            if "flush_interval" not in kwargs:
                flush_interval = memory_flush_interval

        # Sanitize and quote table name once; reuse the result for all SQL
        sanitized_table = NanaSQLite._sanitize_identifier(table)
        # Preserve the original name for informational / debugging purposes
        self._raw_table: str = table
        # _table keeps the raw name for backward compatibility (repr, etc.)
        self._table: str = table
        # Use the sanitized/quoted form for all SQL to avoid keyword/name edge cases
        self._safe_table: str = sanitized_table

        # PERF-07: Pre-compute the most-frequently used SQL strings once at init
        # time.  These strings include the (constant) quoted table name and are
        # reconstructed on every call as f-strings otherwise, adding measurable
        # overhead to the write/read/delete/contains hot paths.
        self._sql_kv_insert = kvs_upsert_sql(sanitized_table)
        self._sql_kv_delete: str = f"DELETE FROM {sanitized_table} WHERE key = ?"  # nosec
        self._sql_kv_select: str = f"SELECT value FROM {sanitized_table} WHERE key = ?"  # nosec
        self._sql_kv_contains: str = f"SELECT 1 FROM {sanitized_table} WHERE key = ? LIMIT 1"  # nosec
        self._sql_kv_select_all: str = f"SELECT key, value FROM {sanitized_table}"  # nosec
        self._sql_kv_count: str = f"SELECT COUNT(*) FROM {sanitized_table}"  # nosec
        # PERF-E: Pre-compute SELECT key query used by _get_all_keys_from_db() (keys() / __iter__).
        self._sql_kv_select_keys: str = f"SELECT key FROM {sanitized_table}"  # nosec
        # ``sanitized_table`` is produced by _sanitize_identifier() and is quoted
        # exactly once above. JSON paths and keys remain bound parameters.
        self._sql_kv_json_extract: str = (
            f"SELECT json_type(value, ?1), json_extract(value, ?1) FROM {sanitized_table} WHERE key = ?2"  # nosec B608
        )
        # lock_timeout を __init__ で一度だけ検証・正規化する（_acquire_lock の高頻度パスでの検証を省く）
        if lock_timeout is not None:
            invalid = (
                isinstance(lock_timeout, bool)
                or not isinstance(lock_timeout, (int, float))
                or lock_timeout < 0
                or not math.isfinite(lock_timeout)
            )
            if invalid:
                raise NanaSQLiteValidationError(
                    f"Invalid lock_timeout '{lock_timeout}': must be None or a non-negative finite number"
                )
            lock_timeout = float(lock_timeout)
        self._lock_timeout: float | None = lock_timeout
        self._optimize: bool = optimize
        self._cache_size_mb: int = cache_size_mb

        # Encryption setup
        self._encryption_key = encryption_key
        self._encryption_mode = encryption_mode
        self._allow_legacy_plaintext = allow_legacy_plaintext
        self._fernet: Fernet | None = None
        self._aead: AESGCM | ChaCha20Poly1305 | None = None

        if encryption_key is not None:
            if not isinstance(encryption_key, (str, bytes)) or not encryption_key:
                raise NanaSQLiteValidationError("encryption_key must be a non-empty str or bytes value")
            if not HAS_CRYPTOGRAPHY:
                raise ImportError(
                    "Encryption requires the 'cryptography' library. "
                    "Install it with: pip install nanasqlite[encryption]"
                )
            # Support both str (base64) and bytes
            key_bytes: bytes = encryption_key.encode("utf-8") if isinstance(encryption_key, str) else encryption_key

            if encryption_mode == "fernet":
                self._fernet = Fernet(key_bytes)
            elif encryption_mode == "aes-gcm":
                self._aead = AESGCM(key_bytes)
            elif encryption_mode == "chacha20":
                self._aead = ChaCha20Poly1305(key_bytes)
            else:
                raise ValueError(f"Unsupported encryption_mode: {encryption_mode}")

        # PERF-29: Pre-compute a single bool that indicates "no encryption is active"
        # so _serialize() can return on the very first check instead of testing both
        # _fernet and _aead (which are None-falsy attribute lookups) on every call.
        # QUAL-04: _fernet / _aead must NOT be mutated after __init__; if they were,
        # _no_encrypt would become stale and serialization would behave incorrectly.
        self._no_encrypt: bool = not bool(self._fernet or self._aead)

        # Hooks setup (including legacy validkit support)
        self._validator_raw = validator
        self._coerce_raw: bool = bool(coerce)
        self._hooks: list[NanaHook] = []

        if hooks:
            self._hooks.extend(hooks)

        if self._validator_raw is not None:
            # We import here to avoid circular dependencies and only if needed
            from .hooks import ValidkitHook

            self._hooks.append(ValidkitHook(self._validator_raw, self._coerce_raw))

        # PERF-20: Pre-compute a single bool so hot-path read/write code avoids
        # the cost of checking ``bool(self._hooks)`` (which must call __len__ on
        # the list) on every operation.  Once set to True via add_hook(), this
        # flag is never reset to False within the same instance lifetime.
        self._has_hooks: bool = bool(self._hooks)

        # v2 Architecture Setup
        # v2_config が渡された場合はその値を優先し、個別パラメータより上書きする（後方互換のため個別引数も維持）
        if v2_config is not None:
            flush_mode = v2_config.flush_mode
            flush_interval = v2_config.flush_interval
            flush_count = v2_config.flush_count
            v2_chunk_size = v2_config.chunk_size
            v2_max_dlq_size = v2_config.max_dlq_size
            v2_enable_metrics = v2_config.enable_metrics

        # Validate before opening a SQLite connection so invalid direct v2
        # arguments cannot leave a partially initialized connection behind.
        if v2_mode:
            V2Config(
                flush_mode=flush_mode,
                flush_interval=flush_interval,
                flush_count=flush_count,
                chunk_size=v2_chunk_size,
                max_dlq_size=v2_max_dlq_size,
                enable_metrics=v2_enable_metrics,
            )

        self._v2_mode = v2_mode
        self._v2_enable_metrics_raw = v2_enable_metrics
        self._v2_flush_mode = flush_mode
        self._v2_flush_interval = flush_interval
        self._v2_flush_count = flush_count
        self._v2_chunk_size = v2_chunk_size
        self._v2_max_dlq_size = v2_max_dlq_size
        self._memory_first: bool = memory_first
        self._memory_flush_interval_raw: float = float(memory_flush_interval)
        self._v2_engine: V2Engine | None = None

        if self._v2_mode:
            # Check for multiprocess environment to emit warning (Gunicorn, Uvicorn workers etc)
            import multiprocessing

            current_proc = multiprocessing.current_process()
            proc_name = getattr(current_proc, "name", "")
            pid = os.getpid()
            ppid = getattr(os, "getppid", lambda: None)()

            # Heuristic detection for common multi-process web servers running under a master process
            # E.g. gunicorn workers, uvicorn workers, celery workers
            is_worker_heuristic = (
                "worker" in proc_name.lower()
                or "spawnProcess" in proc_name
                or "ForkProcess" in proc_name
                or (ppid is not None and ppid != 1 and ppid != 0)
            )

            # We warn if we suspect it's a multiprocess environment and v2 is explicitly enabled
            if is_worker_heuristic and os.environ.get("NANASQLITE_SUPPRESS_MP_WARNING") != "1":
                warning_msg = (
                    f"NanaSQLite v2 mode is enabled in a multi-process environment (PID: {pid}, PPID: {ppid}, Name: {proc_name}). "
                    "NanaSQLite v2 is an in-memory Write-Back Cache architecture designed for SINGLE-PROCESS systems. "
                    "Using it in a multi-process system without an external message broker can cause critical data corruption "
                    "due to parallel processes overwriting the SQLite file with divergent memory states. "
                    "If you are using FastAPI/Uvicorn/Gunicorn, please run with a single worker, "
                    "or set env var NANASQLITE_SUPPRESS_MP_WARNING=1 to hide this message."
                )
                warnings.warn(warning_msg, UserWarning, stacklevel=2)

        self._persistent_ttl = cache_strategy == CacheType.TTL and cache_persistence_ttl
        self._ttl_version: int | None = None
        # A dispatched expiry may arrive after the replacement itself has
        # been evicted. Weak values do not retain evicted keys or deadlines.
        self._ttl_claims: weakref.WeakValueDictionary[str, _Expiry] | None = (
            weakref.WeakValueDictionary() if self._persistent_ttl else None
        )
        on_expire = self._delete_from_db_on_expire if self._persistent_ttl else None

        # キャッシュ設定の生値を保持（table() での子インスタンスへの継承に使用）
        self._cache_strategy_raw: CacheType | str = cache_strategy
        self._cache_size_raw: int | None = cache_size
        self._cache_ttl_raw: float | None = cache_ttl
        self._cache_persistence_ttl_raw: bool = cache_persistence_ttl
        self._warn_duplicate_table_instance: bool = bool(warn_duplicate_table_instance)
        self._cache: CacheStrategy = create_cache(cache_strategy, cache_size, ttl=cache_ttl, on_expire=on_expire)
        self._data = self._cache.get_data()
        self._lru_mode = cache_strategy in (CacheType.LRU, "lru", CacheType.TTL, "ttl")
        # PERF-03: Pre-compute cache-dispatch flag once at init time to avoid repeated
        # hasattr() calls in the _update_cache hot path.
        self._use_cache_set: bool = bool(
            self._lru_mode or (hasattr(self._cache, "_max_size") and self._cache._max_size)
        )

        if not self._lru_mode:
            # Breaking change (v1.5.2): keep "known-absent" metadata separately
            # from positive cache data to simplify and speed up read hot paths.
            self._absent_keys: set[str] = set()

        self._all_loaded: bool = False  # 全データ読み込み済みフラグ

        # セキュリティ設定
        self.strict_sql_validation = strict_sql_validation
        self.allowed_sql_functions = set(allowed_sql_functions or [])
        self.forbidden_sql_functions = set(forbidden_sql_functions or [])
        self.max_clause_length = max_clause_length

        # デフォルトで許可されるSQL関数
        self._default_allowed_functions = {
            "COUNT",
            "SUM",
            "AVG",
            "MIN",
            "MAX",
            "ABS",
            "UPPER",
            "LOWER",
            "LENGTH",
            "ROUND",
            "COALESCE",
            "IFNULL",
            "NULLIF",
            "STRFTIME",
            "DATE",
            "TIME",
            "DATETIME",
            "JULIANDAY",
        }

        # Keep grandchildren visible even when their intermediate wrapper is collected.
        self._connection_state: _ConnectionState = kwargs.get("_shared_state") or _ConnectionState()

        # 子インスタンスの追跡（リソース管理用）
        self._table_parent: NanaSQLite | None = None
        self._child_instances = weakref.WeakSet()  # WeakSetによる弱参照追跡（死んだ参照は自動的にクリーンアップ）
        self._is_closed: bool = False  # 接続が閉じられたか
        self._parent_closed: bool = False  # 親接続が閉じられたか
        self._table_instance_registry_key_value: tuple[str, str] | None = None

        # 接続とロックの共有または新規作成
        if _shared_connection is not None:
            # 接続を共有（table()メソッドから呼ばれた場合）
            self._connection: apsw.Connection = _shared_connection
            self._lock = _shared_lock if _shared_lock is not None else threading.RLock()
            self._is_connection_owner = False  # 接続の所有者ではない
        else:
            # 新規接続を作成（通常の初期化）
            try:
                self._connection: apsw.Connection = apsw.Connection(db_path)
            except apsw.Error as e:
                raise NanaSQLiteConnectionError(f"Failed to connect to database: {e}") from e
            self._lock = threading.RLock()
            self._is_connection_owner = True  # 接続の所有者

            self._configure_new_connection()

        # テーブル作成
        with self._acquire_lock():
            self._connection.execute(f"""
                CREATE TABLE IF NOT EXISTS {self._safe_table} (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

        # PERF-D: Pre-cache the (st_dev, st_ino) pair for _db_path so that
        # backup() can avoid stat-ing the source file on every call.  This
        # is only meaningful for file-backed databases; skip for in-memory.
        self._db_stat_key: tuple[int, int] | None = None
        if not self._is_in_memory_path(db_path):
            try:
                _st = os.stat(db_path)
                self._db_stat_key = (_st.st_dev, _st.st_ino)
            except OSError:
                # The file may not exist yet (new database) or be on a filesystem
                # that does not support stat.  Treat as unknown and fall back to
                # the os.path.samefile() path in backup().  nosec B110
                pass  # nosec B110

        # Initialize V2 Engine if enabled and we own the connection (or even if shared, engine owns the queue)
        # Note: We now share the V2Engine instance if provided (from table() call)
        # to avoid thread/atexit leaks.
        self._v2_engine = None
        if self._v2_mode:
            if _shared_v2_engine is not None:
                self._v2_engine = _shared_v2_engine
            else:
                self._v2_engine = self._create_v2_engine()

        # Bind coherence only for opted-in ordinary methods, preserving the
        # default cached get/batch hot paths. Python special methods are
        # dispatched on the class and use the decorator directly.
        if self._cache_consistency == "auto":
            for name in (
                "get", "_get_raw", "setdefault", "batch_get", "load_all", "is_cached",
                "batch_update", "batch_update_partial", "batch_delete", "pop", "popitem",
            ):
                method = getattr(self, name)
                setattr(self, name, _coherent_cache(method.__func__).__get__(self, type(self)))

        # 一括ロード
        if bulk_load:
            self.load_all()
        self._connection_state.tables.add(self)

    def _open_tables(self) -> list[NanaSQLite]:
        """Return all live wrappers, including this one, with the shared lock held."""
        return [table for table in self._connection_state.tables if not table._is_closed and not table._parent_closed]

    def _invalidate_transaction_caches(self) -> None:
        tables = self._open_tables()
        for table in tables:
            table.clear_cache()
        for table in tables:
            table._invalidate_hook_indexes()

    def _would_close_transaction(self) -> bool:
        """Permit a temporary child to close inside its parent's transaction."""
        if not self._in_transaction:
            return False
        if self._is_connection_owner or self._connection_state.owner is self:
            return True
        return any(child._would_close_transaction() for child in self._child_instances)

    @property
    def _in_transaction(self) -> bool:
        return self._connection_state.owner is not None

    @_in_transaction.setter
    def _in_transaction(self, active: bool) -> None:
        self._connection_state.owner = self if active else None

    def _configure_new_connection(self) -> None:
        """Configure only newly opened handles. Changing temp_store drops existing TEMP objects."""
        if self._optimize:
            self._apply_optimizations(self._cache_size_mb)
        if self._temp_store is not None or self._optimize:
            self._connection.execute(_TEMP_STORE_PRAGMAS[self._temp_store or "memory"])

    def _apply_optimizations(self, cache_size_mb: int = 64) -> None:
        """
        APSWの高速化設定を適用

        - WALモード: 書き込み並行性向上、30ms+ -> 1ms以下に改善
        - synchronous=NORMAL: 安全性を保ちつつ高速化
        - mmap: メモリマップドI/Oで読み込み高速化
        - cache_size: SQLiteのメモリキャッシュ増加
        """
        cursor = self._connection.cursor()

        # WALモード（Write-Ahead Logging）- 書き込み高速化の核心
        cursor.execute("PRAGMA journal_mode = WAL")

        # synchronous=NORMAL: WALモードでは安全かつ高速
        cursor.execute("PRAGMA synchronous = NORMAL")

        # メモリマップドI/O（256MB）- 読み込み高速化
        cursor.execute("PRAGMA mmap_size = 268435456")

        # キャッシュサイズ（負の値=KB単位）
        cache_kb = cache_size_mb * 1024
        cursor.execute(f"PRAGMA cache_size = -{cache_kb}")

        # ページサイズ最適化（新規DBのみ効果あり）
        cursor.execute("PRAGMA page_size = 4096")

    @staticmethod
    @lru_cache(maxsize=256)
    def _sanitize_identifier(identifier: str) -> str:
        """
        SQLiteの識別子（テーブル名、カラム名など）を検証

        PERF-A: Results are cached (lru_cache, 256 entries) because the same
        table/column names are sanitized repeatedly across the lifetime of a
        connection.  This avoids the regex compile+match overhead on each call.

        Args:
            identifier: 検証する識別子

        Returns:
            検証済み識別子（ダブルクォートで囲まれる）

        Raises:
            NanaSQLiteValidationError: 識別子が無効な場合

        Note:
            SQLiteの識別子は以下をサポート:
            - 英数字とアンダースコア
            - 数字で開始しない
            - SQLキーワードも引用符で囲めば使用可能
        """
        if not identifier:
            raise NanaSQLiteValidationError("Identifier cannot be empty")

        # 既にダブルクォートで囲まれている場合は中身だけを検証
        if identifier.startswith('"') and identifier.endswith('"') and len(identifier) >= 2:
            inner_identifier = identifier[1:-1]
        else:
            inner_identifier = identifier

        # 基本的な検証: 英数字とアンダースコアのみ許可
        if not IDENTIFIER_PATTERN.match(inner_identifier):
            raise NanaSQLiteValidationError(
                f"Invalid identifier '{inner_identifier}': must start with letter or underscore "
                "and contain only alphanumeric characters and underscores"
            )

        # SQLiteではダブルクォートで囲むことで識別子をエスケープ
        return f'"{inner_identifier}"'

    def add_hook(self, hook: NanaHook) -> None:
        """
        [v1.5.0 Feature] Add a hook/constraint to intercept read, write, and delete operations.

        Args:
            hook: Instantiated hook (e.g., CheckHook, UniqueHook, PydanticHook).
        """
        if not hasattr(self, "_hooks"):
            self._hooks = []
        self._hooks.append(hook)
        # Keep the pre-computed flag in sync (PERF-20).
        self._has_hooks = True

    def _invalidate_hook_indexes(self) -> None:
        """Invalidate optional hook indexes after rollback or database replacement."""
        for hook in self._hooks:
            invalidate = getattr(hook, "invalidate_index", None)
            if callable(invalidate):
                invalidate()

    # ==================== Private Methods ====================

    def _create_v2_engine(self) -> V2Engine:
        """Create a v2 engine from the normalized instance configuration."""
        return V2Engine(
            connection=self._connection,
            table_name=self._safe_table,
            flush_mode=self._v2_flush_mode,
            flush_interval=self._v2_flush_interval,
            flush_count=self._v2_flush_count,
            max_chunk_size=self._v2_chunk_size,
            max_dlq_size=self._v2_max_dlq_size,
            serialize_func=self._serialize,
            enable_metrics=self._v2_enable_metrics_raw,
            shared_lock=self._lock,
        )

    @staticmethod
    def _is_in_memory_path(path: str) -> bool:
        """パスがインメモリDB文字列（':memory:' または 'file::memory:...'）かどうかを返す。"""
        return path == ":memory:" or path.startswith("file::memory:")

    @staticmethod
    def _extract_column_aliases(columns: list[str]) -> list[str]:
        """カラムリストからAS句のエイリアスを抽出する。

        例: ["col1", "col2 AS alias2"] → ["col1", "alias2"]
        """
        col_names: list[str] = []
        for col in columns:
            # Robust and ReDoS-safe extraction of aliases.
            # Splitting by whitespace and looking for 'as' handles multiple spaces/tabs safely.
            parts = col.split()
            if len(parts) >= 3 and parts[-2].lower() == "as":
                alias = parts[-1].strip().strip('"').strip("'")
                col_names.append(alias)
            else:
                col_names.append(col.strip().strip('"').strip("'"))
        return col_names

    @contextmanager
    def _ttl_lock(self) -> Iterator[None]:
        # Sample *before* reading or writing. A foreign commit between SQL
        # and cache publication must not authorize deleting the newer row.
        lock = self._lock if self._lock_timeout is None else _TimedLockContext(self._lock, self._lock_timeout)
        with lock:
            self._check_connection()
            previous = self._ttl_version
            if previous is None:
                self._ttl_version = self._connection.execute("PRAGMA data_version").fetchone()[0]
            try:
                yield
            finally:
                self._ttl_version = previous

    def _acquire_lock(self) -> threading.RLock | _TimedLockContext | AbstractContextManager[None]:
        """
        PERF-04: Return an appropriate context manager for lock acquisition.

        Common case (no timeout): returns ``self._lock`` directly.
        ``threading.RLock`` is itself a context manager with highly optimized
        C-level ``__enter__``/``__exit__``, avoiding the overhead of the
        ``@contextmanager`` generator machinery (~6-7% per write op on ARM).

        Timeout case: returns a ``_TimedLockContext`` instance.
        """
        if self._persistent_ttl:
            return self._ttl_lock()
        if self._lock_timeout is None:
            return self._lock  # RLock is a CM: fastest path
        return _TimedLockContext(self._lock, self._lock_timeout)

    def __hash__(self):
        # MutableMapping inhibits hashing by default because it's mutable.
        # However, we need identity-based hashing to track instances in WeakSet.
        # This is safe as long as we don't rely on content-based hashing in sets.
        # NOTE: This technically violates the rule that a==b implies hash(a)==hash(b),
        # because __eq__ implements content equivalence while __hash__ implements identity.
        # This is an intentional design choice to support WeakSet management while providing
        # convenient dict-like equality comparisons.
        return id(self)

    def __eq__(self, other):
        """
        辞書のような等価性比較を実装

        他のマッピング（dictやMutableMapping）との比較では内容ベースの比較を行い、
        それ以外では同一性（is）での比較を行う。

        Args:
            other: 比較対象のオブジェクト

        Returns:
            bool: 等価な場合True、そうでない場合False

        Raises:
            NanaSQLiteClosedError: 接続が閉じられている場合
        """
        if isinstance(other, (dict, MutableMapping)):
            # Ensure the connection is open; propagate NanaSQLiteClosedError if not.
            self._check_connection()
            return dict(self.items()) == dict(other.items())
        return self is other

    @property
    def json_backend(self) -> Literal["json", "orjson"]:
        """Return the JSON codec selected at construction, including for child tables."""
        return self._json_backend

    @property
    def _validator(self) -> Any:
        """後方互換性とテストのためのプロパティ。ValidkitHookからスキーマを返します"""
        for hook in self._hooks:
            if getattr(hook, "_is_validkit_hook", False):
                return getattr(hook, "schema", None)
        return self._validator_raw

    @property
    def _coerce(self) -> bool:
        """後方互換性とテストのためのプロパティ。ValidkitHookからcoerce設定を返します"""
        for hook in self._hooks:
            if getattr(hook, "_is_validkit_hook", False):
                return getattr(hook, "coerce", False)
        return self._coerce_raw

    def _check_connection(self) -> None:
        """
        接続が有効かチェック

        Raises:
            NanaSQLiteClosedError: 接続が閉じられている、または親が閉じられている場合
        """
        if self._is_closed:
            raise NanaSQLiteClosedError(f"Database connection is closed (table: '{self._table}').")
        if self._parent_closed:
            raise NanaSQLiteClosedError(
                f"Parent database connection is closed (table: '{self._table}'). "
                "If you obtained this instance via .table(), ensure the primary "
                "NanaSQLite instance remains open during usage."
            )

        if self._connection_state.rollback_only:
            raise NanaSQLiteTransactionError("Batch aborted the transaction. Roll back on the opening table.")

    def _format_key_validation_error_message(self, key: str, exc: Exception) -> str:
        """Build a standard bilingual validation message for a specific key."""
        return (
            f"Value for key '{key}' failed schema validation: {exc} "
            f"/ キー '{key}' の値がスキーマに違反しています: {exc}"
        )

    def _format_partial_batch_error_message(self, key: str, exc: Exception) -> str:
        """Build a standard bilingual partial-batch rejection message for a specific key."""
        return (
            f"Skipped key '{key}' during partial batch update: {exc} "
            f"/ 部分一括更新でキー '{key}' をスキップしました: {exc}"
        )

    def _raise_key_validation_error(self, key: str, exc: Exception) -> None:
        """Raise NanaSQLiteValidationError for a specific key with a standard bilingual message."""
        raise NanaSQLiteValidationError(self._format_key_validation_error_message(key, exc)) from exc

    def _validate_expression(
        self,
        expr: str | None,
        strict: bool | None = None,
        allowed: list[str] | None = None,
        forbidden: list[str] | None = None,
        override_allowed: bool = False,
        context: Literal["order_by", "group_by", "where", "column"] | None = None,
    ) -> None:
        """
        SQL表現（ORDER BY, GROUP BY, 列名等）を検証。

        Args:
            expr: 検証するSQL表現
            strict: 強制停止モード。Noneの場合はインスタンス設定を使用。
            allowed: 今回のクエリで追加/置換して許可する関数。
            forbidden: 今回のクエリで明示的に禁止する関数。
            override_allowed: Trueの場合、インスタンス許可設定を無視して今回のallowedのみ参照。
            context: エラーメッセージのコンテキスト ("order_by", "group_by", "where", "column")

        Raises:
            NanaSQLiteValidationError: strict=True かつ不適切な表現の場合
            UserWarning: strict=False かつ不適切な表現の場合（実行は許可）
        """
        if not expr:
            return

        max_len = self.max_clause_length
        if max_len and len(expr) > max_len:
            msg = f"SQL expression exceeds maximum length of {max_len} characters."
            if strict or (strict is None and self.strict_sql_validation):
                raise NanaSQLiteValidationError(msg)
            warnings.warn(msg, UserWarning, stacklevel=2)

        # 0.5. Strict identifier validation for ORDER BY and GROUP BY (F-003)
        # These clauses do not support parameters (?) for column names, so we must
        # strictly validate that the input contains only allowed characters for
        # identifiers and sorting keywords. This prevents subqueries and complex
        # injections while maintaining high performance.
        if context in ("order_by", "group_by"):
            # Allow: alphanumeric, underscore, dot (table.col), comma (multi-col),
            # spaces (for ASC/DESC), parentheses (for functions), and quotes/brackets.
            if not re.match(r'^[a-zA-Z0-9_.,\s\(\)\"\'\`\[\]]+$', str(expr)):
                msg = f"Invalid {context} clause: contains forbidden characters."
                if strict or (strict is None and self.strict_sql_validation):
                    raise ValueError(msg)
                warnings.warn(msg, UserWarning, stacklevel=2)

        # SEC-01: block subquery/DML keywords in expression contexts that are
        # spliced into SELECT without parameter binding.  Column expressions also
        # need this check because aliases/functions are allowed there.
        subquery_pattern = _COLUMN_SUBQUERY_KEYWORDS_RE if context == "column" else _ORDERBY_SUBQUERY_KEYWORDS_RE
        if context in ("order_by", "group_by", "column") and subquery_pattern.search(str(expr)):
            msg = f"Invalid {context} clause: subquery keywords are not permitted."
            if strict or (strict is None and self.strict_sql_validation):
                raise ValueError(msg)
            warnings.warn(msg, UserWarning, stacklevel=2)

        # 0. legacy check for SQL injection patterns
        # test_security.py compatibility: raise ValueError for strictly dangerous patterns
        # We use a combined message to satisfy both test_security.py ("Potentially dangerous...")
        # and test_security_additions.py ("Invalid...")
        warning_text = "Potentially dangerous SQL pattern"

        context_labels = {
            "order_by": "order_by clause",
            "group_by": "group_by clause",
            "where": "where clause",
            "column": "column name",
        }
        label = context_labels.get(context)

        # Standardize format: "Invalid [label]: [warning_text]" (or "Invalid: [warning_text]" if no label)
        # This satisfies both legacy and new security tests.
        if label:
            full_msg = f"Invalid {label}: {warning_text}"
        else:
            full_msg = f"Invalid: {warning_text}"

        # 0.5. Fast character-set validation (ReDoS countermeasure)
        if not fast_validate_sql_chars(str(expr)):
            # If invalid characters are found, we apply strict or warning
            # Note: This is a preventative layer.
            # We use full_msg to maintain compatibility with existing tests expecting "Invalid [label]: ..."
            msg = f"{full_msg} or invalid characters detected."
            if strict or (strict is None and self.strict_sql_validation):
                raise ValueError(msg)
            warnings.warn(msg, UserWarning, stacklevel=2)

        # PERF-10: Use the module-level pre-compiled combined regex instead of
        # four separate re.search() calls.  A single pass over the expression
        # string is faster and avoids rebuilding the pattern list per call.
        # First check the raw expression for structural injection patterns (--, /*, ;)
        # before sanitization.  sanitize_sql_for_function_scan() only blanks out
        # string literals and comments, so these markers survive sanitization; checking
        # the raw text here provides an explicit early-exit guard.
        raw_expr = str(expr)
        structural_marker = _STRUCTURAL_INJECTION_RE.search(raw_expr)
        if structural_marker:
            if strict or (strict is None and self.strict_sql_validation):
                raise ValueError(full_msg)
            warnings.warn(full_msg, UserWarning, stacklevel=2)
        # Mask string literals before searching to avoid false positives on words
        # like DELETE inside a legitimate data value.
        sanitized_for_dangerous = (
            sanitize_sql_for_function_scan(raw_expr) if structural_marker or "'" in raw_expr or '"' in raw_expr else raw_expr
        )
        if _DANGEROUS_SQL_RE.search(sanitized_for_dangerous):
            if strict or (strict is None and self.strict_sql_validation):
                raise ValueError(full_msg)
            warnings.warn(full_msg, UserWarning, stacklevel=2)

        # 2. 禁止リストの整理 (メソッド指定を優先、なければインスタンス設定)
        forbidden_list = set(forbidden) if forbidden is not None else self.forbidden_sql_functions
        if "*" in forbidden_list:
            msg = "All SQL functions are forbidden for this expression."
            if strict or (strict is None and self.strict_sql_validation):
                raise NanaSQLiteValidationError(msg)
            warnings.warn(msg, UserWarning, stacklevel=2)
            return

        if "(" not in expr:
            return

        # 3. 許可リストの整理
        effective_allowed = set()
        if not override_allowed:
            effective_allowed.update(self._default_allowed_functions)
            effective_allowed.update(self.allowed_sql_functions)

        if allowed:
            effective_allowed.update(allowed)

        # 禁止リストに含まれるものは許可から削除
        effective_allowed -= forbidden_list

        # 4. 関数呼び出しの抽出
        # 文字列リテラルやコメントをマスクした上で関数呼び出しを検索
        # これにより、SELECT 'COUNT(' ... のようなパターンでの誤検知を防ぐ
        # Note: sanitize_sql_for_function_scan() preserves double-quoted identifier
        # content so that "FUNC"() patterns are detected.
        matches = find_sql_functions(expr)

        for func in matches:
            func_upper = func.upper()

            # 明示的に禁止されている場合
            if func_upper in forbidden_list:
                msg = f"SQL function '{func_upper}' is explicitly forbidden."
                if strict or (strict is None and self.strict_sql_validation):
                    raise NanaSQLiteValidationError(msg)
                warnings.warn(msg, UserWarning, stacklevel=2)
                continue

            # 許可リストにない場合
            if func_upper not in effective_allowed:
                msg = (
                    f"SQL function '{func_upper}' is not in the allowed list. "
                    "Use 'allowed_sql_functions' to permit it if you trust this function."
                )
                if strict or (strict is None and self.strict_sql_validation):
                    raise NanaSQLiteValidationError(msg)
                warnings.warn(msg, UserWarning, stacklevel=2)

    def _mark_parent_closed(self) -> None:
        """
        親インスタンスから呼ばれ、親が閉じられたことをマークする
        """
        self._parent_closed = True
        self._table_parent = None
        for child in self._child_instances:
            child._mark_parent_closed()
        self._child_instances.clear()
        self._unregister_table_instance()
        close_cache = getattr(self._cache, "close", None)
        if close_cache is not None:
            close_cache()
        else:
            self._cache.clear()

    def _serialize(self, value: Any) -> bytes | str:
        """シリアライズ (JSON -> Encryption if enabled)"""
        if self._json_backend == "orjson":
            # orjson returns bytes
            data = orjson.dumps(value)
            # PERF-29: fast-path for the common no-encryption case: skip the
            # two None-attribute checks (_fernet / _aead) with a single bool flag.
            if self._no_encrypt:
                return data.decode("utf-8")
        else:
            json_str = json.dumps(value, ensure_ascii=False)
            # PERF-29: same fast-path for stdlib path
            if self._no_encrypt:
                return json_str  # type: ignore[return-value]
            data = json_str.encode("utf-8")

        if self._fernet:
            return self._fernet.encrypt(data)

        if self._aead:
            # Generate 12 bytes nonce
            nonce = os.urandom(12)
            ciphertext = self._aead.encrypt(nonce, data, None)
            # Combine nonce + ciphertext
            return nonce + ciphertext

        # Fallback: no encryption, no fast-path (should not normally be reached)  # pragma: no cover
        return data.decode("utf-8")

    def _deserialize(self, value: bytes | str) -> Any:
        """デシリアライズ (Decryption if enabled -> JSON)"""
        if self._fernet:
            decoded = self._fernet.decrypt(value).decode("utf-8")
            return self._json_loads(decoded)

        if self._aead:
            if not isinstance(value, bytes):
                if not self._allow_legacy_plaintext:
                    raise NanaSQLiteDatabaseError(
                        "AEAD encryption is enabled but the database contains a legacy plaintext value. "
                        "Use allow_legacy_plaintext=True only during an explicit migration."
                    )
                logger.warning(
                    "AEAD encryption is enabled but received non-bytes data; treating it as an explicitly allowed "
                    "unencrypted legacy value"
                )
                return self._json_loads(value)

            # Validate minimum size:
            # 12-byte nonce + 16-byte AES-GCM/ChaCha20-Poly1305 auth tag = 28 bytes minimum.
            # Shorter payloads are always corrupted; reject early with a clear error
            # rather than propagating a low-level InvalidTag from the crypto library.
            _NONCE_LEN = 12
            _TAG_LEN = 16
            if len(value) < _NONCE_LEN + _TAG_LEN:
                raise NanaSQLiteDatabaseError(
                    "Corrupted encrypted data: payload too short "
                    f"(expected >= {_NONCE_LEN + _TAG_LEN} bytes, got {len(value)})"
                )

            # Split nonce (12B) and ciphertext
            nonce = value[:12]
            ciphertext = value[12:]
            try:
                decoded = self._aead.decrypt(nonce, ciphertext, None).decode("utf-8")
            except InvalidTag as exc:
                raise NanaSQLiteDatabaseError(
                    "Failed to decrypt value: authentication tag mismatch or corrupted data"
                ) from exc
            return self._json_loads(decoded)

        # No encryption path
        return self._json_loads(value)

    def _write_to_db(self, key: str, value: Any) -> None:
        """即時書き込み: SQLiteに値を保存"""
        serialized = self._serialize(value)
        with self._acquire_lock():
            self._connection.execute(self._sql_kv_insert, (key, serialized))

    def _read_from_db(self, key: str, *, cache_result: bool = False, mark_missing: bool = False) -> Any:
        """Read and optionally publish the value under the same connection lock."""
        with self._acquire_lock():
            row = self._connection.execute(self._sql_kv_select, (key,)).fetchone()
            value = self._deserialize(row[0]) if row is not None else _NOT_FOUND
            if cache_result:
                if self._v2_engine:
                    self._v2_engine.publish_cache_read(
                        self._safe_table, key, None, self._cache_read_result, value, mark_missing
                    )
                else:
                    self._cache_read_result(key, value, mark_missing)
            return value

    def _cache_read_result(self, key: str, value: Any, mark_missing: bool) -> None:
        if value is not _NOT_FOUND:
            self._update_cache(key, value)
        elif self._lru_mode and mark_missing:
            self._cache.mark_cached(key)
        else:
            self._delete_cached_value(key)

    def _update_cache_batch(self, values: dict[str, Any]) -> None:
        if self._use_cache_set:
            if self._persistent_ttl:
                # SQLite already contains the whole batch. An eviction while
                # publishing its first key must not expire a later replacement.
                for key in values:
                    self._cache.invalidate(key)
            for key, value in values.items():
                self._update_cache(key, value)
        else:
            self._data.update(values)
            if self._absent_keys:
                self._absent_keys.difference_update(values)

    def _mark_cached_missing(self, key: str) -> None:
        if self._lru_mode:
            self._cache.mark_cached(key)
        else:
            self._delete_cached_value(key)

    def _delete_from_db(self, key: str) -> None:
        """SQLiteから値を削除"""
        with self._acquire_lock():
            self._connection.execute(self._sql_kv_delete, (key,))

    def _get_all_keys_from_db(self) -> list[str]:
        """SQLiteから全キーを取得"""
        with self._acquire_lock():
            # PERF-E: use pre-computed SQL string (set in __init__) instead of
            # building an f-string on every keys() / __iter__ call.
            cursor = self._connection.execute(self._sql_kv_select_keys)
            return [row[0] for row in cursor]

    def _ttl_digest(self, value: Any) -> bytes:
        # Match the selected codec's conversions. Comparing Python objects
        # would silently equate 1 and True or follow a mutable caller's edits.
        if self._json_backend == "orjson":
            encoded = orjson.dumps(value)
        else:
            encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).digest()

    def _update_cache(self, key: str, value: Any) -> None:
        """キャッシュメモリを同期的に更新（呼び出し元でロック取得推奨）"""
        if self._use_cache_set:
            if self._ttl_version is not None and isinstance(self._cache, TTLCache):
                try:
                    claim = _Expiry(self._connection, self._ttl_version, self._ttl_digest(value))
                except (ValueError, TypeError, OverflowError):
                    # A custom decoder may yield a value outside this JSON
                    # codec's domain. Without evidence expire only the cache.
                    claim = None
                if self._ttl_claims is not None:
                    if claim is None:
                        self._ttl_claims.pop(key, None)
                    else:
                        self._ttl_claims[key] = claim
                self._cache.set(key, value, expiry_data=claim)
            else:
                self._cache.set(key, value)
            # PERF-17: skip the hash + set-operation overhead when the absent set
            # is empty — the common case for write-heavy workloads where reads have
            # not yet generated any known-absent entries.
            if not self._lru_mode and self._absent_keys:
                self._absent_keys.discard(key)
        else:
            self._data[key] = value
            # PERF-17: same guard as above.
            if self._absent_keys:
                self._absent_keys.discard(key)

    def _delete_cached_value(self, key: str) -> None:
        if self._lru_mode:
            self._cache.delete(key)
        else:
            self._data.pop(key, None)
            self._remember_absent(key)

    def _stage_cached_set(self, key: str, value: Any) -> None:
        if self._cache_persistence_ttl_raw:
            # Lazy TTL expiration may issue SQL. Acquire the connection lock
            # before entering the staging lock, in the worker's lock order.
            with self._acquire_lock():
                self._v2_engine.kvs_set(self._safe_table, key, value, publish=self._update_cache)
        else:
            self._v2_engine.kvs_set(self._safe_table, key, value, publish=self._update_cache)

    def _stage_prepared_batch(self, params: list[tuple[str, str | bytes]], values: dict[str, Any]) -> None:
        # Match the single-write lock order when TTL eviction can issue SQL.
        with self._acquire_lock() if self._cache_persistence_ttl_raw else nullcontext():
            self._v2_engine.kvs_set_prepared(self._safe_table, params, values, publish=self._update_cache)

    def _stage_cached_delete(self, key: str) -> None:
        if self._cache_persistence_ttl_raw:
            with self._acquire_lock():
                self._v2_engine.kvs_delete(self._safe_table, key, publish=self._delete_cached_value)
        else:
            self._v2_engine.kvs_delete(self._safe_table, key, publish=self._delete_cached_value)

    def _remember_absent(self, key: str) -> None:
        if self._memory_first and self._all_loaded:
            return
        if len(self._absent_keys) >= _NEGATIVE_CACHE_LIMIT:
            self._absent_keys.clear()
        self._absent_keys.add(key)

    def _remember_absences(self, keys: list[str]) -> None:
        if self._memory_first and self._all_loaded:
            return
        if len(self._absent_keys) + len(keys) > _NEGATIVE_CACHE_LIMIT:
            self._absent_keys.clear()
        self._absent_keys.update(keys[-_NEGATIVE_CACHE_LIMIT:])

    def _sync_cache_version(self) -> None:
        """Invalidate on other-connection commits and shared-connection writes.

        Polls on access, not in a background thread. This provides freshness at
        the check, not a snapshot spanning concurrent reads and writes.
        """
        self._check_connection()
        with self._acquire_lock():
            version = (
                self._connection.execute("PRAGMA data_version").fetchone()[0],
                self._connection.totalchanges(),  # Name shared by APSW 3.40 and current versions.
                self._connection.getautocommit(),
            )
            # Do not reuse transactional cache entries: a shared wrapper may
            # roll back and begin another transaction without changing totals.
            if version != self._cache_version or not version[2]:
                self.clear_cache()
                self._cache_version = version
                self._invalidate_hook_indexes()

    def _iter_items_page(self, after: str | None, batch_size: int) -> list[tuple[str, Any]]:
        """Read and decode one bounded page without populating the cache."""
        self._check_connection()
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
            raise NanaSQLiteValidationError("batch_size must be a positive integer")
        with self._acquire_lock():
            cursor = self._connection.cursor()
            try:
                if after is None:
                    cursor.execute(f"SELECT key, value FROM {self._safe_table} ORDER BY key LIMIT ?", (batch_size,))
                else:
                    cursor.execute(
                        f"SELECT key, value FROM {self._safe_table} WHERE key > ? ORDER BY key LIMIT ?",
                        (after, batch_size),
                    )
                rows = list(cursor)
            finally:
                cursor.close()
            # Release each serialized value as its decoded pair takes its place.
            # The cursor is closed before any decoder or hook can run user code.
            for index, (key, raw) in enumerate(rows):
                value = self._deserialize(raw)
                if self._hooks:
                    for hook in self._hooks:
                        value = hook.after_read(self, key, value)
                rows[index] = (key, value)
            return rows

    def _prepare_iteration(self) -> None:
        self._check_connection()
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)
            if self._v2_engine.get_status()["failed_count"]:
                raise NanaSQLiteDatabaseError("Cannot iterate with unresolved failed writes")

    def iter_items(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[tuple[str, Any]]:
        """Yield persisted KVS pairs in key order using bounded keyset pages.

        Resume strictly after after_key using the table's key order. None
        starts at the beginning, while "" skips an empty key. To resume a
        partial page, pass the last successfully processed key.
        Flushes write-back data first and rejects unresolved failed writes.
        Applies decryption and read hooks without filling the cache. No cursor
        or lock survives a yield. Concurrent changes may affect later pages;
        use a verified backup when a stable export snapshot is required.
        """
        self._validate_key_page(batch_size, after_key)
        self._prepare_iteration()
        while True:
            page = self._iter_items_page(after_key, batch_size)
            if not page:
                return
            after_key = page[-1][0]
            yield from page
            if len(page) < batch_size:
                return
            del page  # Release the consumed page before reading its successor.

    def iter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[Any]:
        """Yield decoded values in key order, strictly after after_key.

        Uses the bounded pages and read hooks of iter_items. Values may
        repeat. Use iter_items to keep a key for resuming a later scan.
        """
        for _, value in self.iter_items(batch_size, after_key=after_key):
            yield value
            del value

    @staticmethod
    def _validate_key_page(batch_size: int, after_key: str | None) -> None:
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size < 2**63:
            raise NanaSQLiteValidationError("batch_size must be a positive SQLite integer")
        if after_key is not None and not isinstance(after_key, str):
            raise NanaSQLiteValidationError("after_key must be a string or None")

    def _iter_keys_page(self, after: str | None, batch_size: int) -> list[str]:
        with self._acquire_lock():
            self._check_connection()
            sql = f"SELECT key FROM {self._safe_table}"  # nosec B608
            params: tuple = (batch_size,)
            if after is not None:
                sql += " WHERE key > ?"
                params = (after, batch_size)
            return [row[0] for row in self._connection.execute(sql + " ORDER BY key LIMIT ?", params)]

    def iter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[str]:
        """Yield persisted keys in ascending pages, starting strictly after after_key.

        保存済みキーを昇順で分割走査します。after_key 自体は含みません。
        値の復号・フック・キャッシュ登録を省き、後のページには更新が反映され得ます。
        Like iter_items, flushes v2 first. Each page can see later commits.
        No values are decoded and no cursor or connection lock survives a yield.
        """
        self._validate_key_page(batch_size, after_key)
        self._prepare_iteration()
        while True:
            page = self._iter_keys_page(after_key, batch_size)
            yield from page
            if len(page) < batch_size:
                return
            after_key = page[-1]
            del page

    def _ensure_cached(self, key: str) -> bool:
        """
        キーがキャッシュにない場合、DBから読み込む（遅延ロード）
        Returns: キーが存在するかどうか
        """
        # FAST PATH for default Unbounded mode
        if not self._lru_mode:
            # PERF-14: Use try/except instead of .get(key, sentinel) + identity
            # check.  Direct dict access is ~1.9x faster for the common cache-hit
            # case because it avoids sentinel object allocation + identity compare.
            try:
                _ = self._data[key]
                return True
            except KeyError:
                pass
            if key in self._absent_keys:
                return False
        else:
            if key in self._data:
                # Check for negative cache (known to be missing from DB)
                return self._cache.get(key) is not MISSING

        engine = self._v2_engine
        if engine and (operation := engine.kvs_get_staging(self._safe_table, key)) is not None:
            with self._acquire_lock():
                while operation is not None:
                    value = self._deserialize(operation["value"]) if operation["action"] == "set" else _NOT_FOUND
                    if engine.publish_cache_read(self._safe_table, key, operation, self._cache_read_result, value, True):
                        return value is not _NOT_FOUND
                    operation = engine.kvs_get_staging(self._safe_table, key)

        # DBから読み込み
        if self._memory_first and self._all_loaded:
            return False

        return self._read_from_db(key, cache_result=True, mark_missing=True) is not _NOT_FOUND

    # ==================== Dict Interface ====================

    @_coherent_cache
    def __getitem__(self, key: str) -> Any:
        """dict[key] - 遅延ロード後、メモリから取得"""
        if not self._lru_mode:
            # PERF-14: Direct dict access is ~1.9x faster than .get(sentinel)
            # for the hot cache-hit path (avoids sentinel creation + identity
            # compare).  KeyError is handled inline to fall through to the slow
            # path (DB load).
            try:
                val = self._data[key]
            except KeyError:
                if key in self._absent_keys:
                    raise
                if not self._ensure_cached(key):
                    raise KeyError(key)
                val = self._data[key]
        else:
            # PERF-09: Avoid calling _cache.get() twice on a cache hit.
            # _ensure_cached() for LRU mode calls self._cache.get() internally
            # (which moves the key to MRU position).  If we then call
            # self._cache.get() again here, we pay the move_to_end cost twice
            # for the same lookup.
            # Optimised path: check _data membership first (O(1), no LRU side
            # effect), then do a single self._cache.get() to obtain the value
            # *and* update LRU order in one call.  Fall back to _ensure_cached
            # only when the key is not yet in the cache.
            if key in self._data:
                val = self._cache.get(key)
                if val is MISSING:
                    raise KeyError(key)
            else:
                if not self._ensure_cached(key):
                    raise KeyError(key)
                val = self._cache.get(key)
        # PERF-20: use pre-computed flag instead of bool(self._hooks)
        if self._has_hooks:
            for hook in self._hooks:
                val = hook.after_read(self, key, val)
        return val

    @_coherent_cache
    def __setitem__(self, key: str, value: Any) -> None:
        """dict[key] = value - 即時書き込み + メモリ更新"""
        self._check_connection()

        # PERF-30: old_value is only observable by hooks.  Avoid a cache/DB
        # lookup on the no-hook write hot path.
        old_value = None
        if self._has_hooks:
            _missing = object()
            old_value = self._get_raw(key, _missing)
            if old_value is _missing:
                old_value = None

        # v2 Architecture: Route to background staging buffer instead of blocking DB write
        if self._v2_mode and self._v2_engine:
            # PERF-20: use pre-computed flag
            if self._has_hooks:
                for hook in self._hooks:
                    value = hook.before_write(self, key, value)
            self._stage_cached_set(key, value)

            # Step 2: Call success hooks.
            # NOTE (v2): the write is staged in the in-memory buffer (kvs_set), not yet
            # flushed to SQLite.  on_write_success signals that staging was accepted;
            # hooks must not assume durable persistence at this point.
            if self._has_hooks:
                for hook in self._hooks:
                    if hasattr(hook, "on_write_success"):
                        hook.on_write_success(self, key, value, old_value)
        else:
            with self._acquire_lock():
                # PERF-20: use pre-computed flag
                if self._has_hooks:
                    for hook in self._hooks:
                        value = hook.before_write(self, key, value)
                # DB書き込みとキャッシュ更新をアトミックに実行
                serialized = self._serialize(value)
                self._connection.execute(self._sql_kv_insert, (key, serialized))

                # Step 2: Call success hooks
                if self._has_hooks:
                    for hook in self._hooks:
                        if hasattr(hook, "on_write_success"):
                            hook.on_write_success(self, key, value, old_value)

                self._update_cache(key, value)

    @_coherent_cache
    def __delitem__(self, key: str) -> None:
        """del dict[key] - 即時削除"""
        self._check_connection()
        # Fetch old value before delete
        _missing = object()
        old_value = self._get_raw(key, _missing)
        if old_value is _missing:
            raise KeyError(key)

        if self._v2_mode and self._v2_engine:
            # PERF-20: use pre-computed flag
            if self._has_hooks:
                for hook in self._hooks:
                    hook.before_delete(self, key)
            self._stage_cached_delete(key)

            # Step 2: Success hooks.
            # NOTE (v2): the delete is staged, not yet persisted.  on_delete_success
            # signals staging acceptance; hooks must not assume durable persistence.
            if self._has_hooks:
                for hook in self._hooks:
                    if hasattr(hook, "on_delete_success"):
                        hook.on_delete_success(self, key, old_value)
        else:
            with self._acquire_lock():
                # PERF-20: use pre-computed flag
                if self._has_hooks:
                    for hook in self._hooks:
                        hook.before_delete(self, key)
                self._connection.execute(self._sql_kv_delete, (key,))

                # Step 2: Success hooks
                if self._has_hooks:
                    for hook in self._hooks:
                        if hasattr(hook, "on_delete_success"):
                            hook.on_delete_success(self, key, old_value)

                if self._lru_mode:
                    self._cache.delete(key)
                else:
                    self._data.pop(key, None)
                    self._remember_absent(key)

    @_coherent_cache
    def __contains__(self, key: str) -> bool:
        """
        key in dict - キーの存在確認

        軽量な SELECT 1 ... LIMIT 1 クエリで存在確認を行う。
        値の読み込みは __getitem__ の _ensure_cached に委譲する。
        """
        if self._is_closed or self._parent_closed:
            self._check_connection()
        # FAST PATH: already cached
        if not self._lru_mode:
            # PERF-16: direct dict access + try/except is faster than
            # .get(sentinel) for the common cache-hit case.
            try:
                _ = self._data[key]
                return True
            except KeyError:
                pass
            if key in self._absent_keys:
                return False
        else:
            if key in self._data:
                # Value might be MISSING sentinel
                return self._cache.get(key) is not MISSING

        if self._memory_first and self._all_loaded:
            return False

        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)

        # Lightweight existence check against DB
        with self._acquire_lock():
            cursor = self._connection.execute(self._sql_kv_contains, (key,))
            exists = cursor.fetchone() is not None
            # In unbounded mode, remember negative lookups so repeated
            # "key in dict" checks for missing keys don't keep hitting the DB.
            if not self._lru_mode and not exists:
                self._remember_absent(key)
            return exists

    def __len__(self) -> int:
        """len(dict) - DBの実際の件数を返す"""
        self._check_connection()
        if self._memory_first and self._all_loaded and not self._lru_mode:
            return len(self._data)
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)
        with self._acquire_lock():
            cursor = self._connection.execute(self._sql_kv_count)
            return cursor.fetchone()[0]

    def __iter__(self) -> Iterator[str]:
        """for key in dict"""
        return iter(self.keys())

    def __repr__(self) -> str:
        return f"NanaSQLite({self._db_path!r}, table={self._table!r}, cached={self._cache.size})"

    # ==================== Dict Methods ====================

    def keys(self) -> list:
        """全キーを取得（DBから）"""
        self._check_connection()
        if self._memory_first and self._all_loaded and not self._lru_mode:
            return list(self._data.keys())
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)
        return self._get_all_keys_from_db()

    def _mapping_data(self) -> MutableMapping[str, Any]:
        """Return all raw KVS values, even when the cache can evict entries."""
        self._check_connection()
        if not self._use_cache_set:
            self.load_all()
            return self._data
        return self._read_all_values()

    def _bulk_decoder(self) -> Callable[[bytes | str], Any]:
        """Choose the default plaintext parser once, preserving custom and encrypted decoding."""
        decode = self._deserialize
        if self._no_encrypt and getattr(decode, "__func__", None) is NanaSQLite._deserialize:
            return self._json_loads
        return decode

    def _read_all_values(self) -> dict[str, Any]:
        engine = self._v2_engine
        if engine and not self._all_loaded:
            engine.flush(wait=True, skip_if_idle=True)
        with self._acquire_lock():
            if self._cache_persistence_ttl_raw and self._cache_strategy_raw == CacheType.TTL:
                # Honor due persistent expirations before reading the backing rows.
                list(self._data)
            decode = self._bulk_decoder()
            values = {key: decode(raw) for key, raw in self._connection.execute(self._sql_kv_select_all)}
            if engine:
                for key, op in engine.pending_table_operations(self._safe_table).items():
                    if op["action"] == "set":
                        values[key] = decode(op["value"])
                    else:
                        values.pop(key, None)
            if not self._all_loaded:
                if engine:
                    # Subsequent staging can race the read above. Only publish rows
                    # with no newer or in-flight operation, just like batch_get.
                    engine.publish_cache_reads(self._safe_table, values.keys(), values, self._update_cache_batch,
                                               self._mark_cached_missing)
                else:
                    self._update_cache_batch(values)
                if not self._lru_mode:
                    self._absent_keys.clear()
                self._all_loaded = True
            return values

    def _raw_items(self) -> list[tuple[str, Any]]:
        """Snapshot stored values for validation hooks before public read conversions."""
        return list(self._mapping_data().items())

    def values(self) -> list:
        """読み取りフック適用後の全値。Return all values after read hooks."""
        if self._has_hooks:
            return [value for _, value in self.items()]
        return list(self._mapping_data().values())

    def items(self) -> list:
        """全項目を取得。Apply after_read once per item, like iter_items()."""
        pairs = self._raw_items()
        if self._has_hooks:
            for index, (key, value) in enumerate(pairs):
                for hook in self._hooks:
                    value = hook.after_read(self, key, value)
                pairs[index] = (key, value)
        return pairs

    def get(self, key: str, default: Any = None) -> Any:
        """dict.get(key, default)"""
        if self._is_closed or self._parent_closed:
            self._check_connection()
        if not self._lru_mode:
            # PERF-15: same try/except optimisation as __getitem__ (PERF-14).
            try:
                val = self._data[key]
            except KeyError:
                if key in self._absent_keys:
                    return default
                if not self._ensure_cached(key):
                    return default
                val = self._data[key]
        else:
            # PERF-12: Same optimisation as PERF-09 in __getitem__.
            # _ensure_cached() calls cache.get() internally (move_to_end for LRU),
            # and the caller would call cache.get() again to retrieve the value —
            # two move_to_end() for one cache hit.  Check _data membership first
            # (O(1), no LRU side effect), then do a single cache.get().
            if key in self._data:
                val = self._cache.get(key)
                if val is MISSING:
                    return default
            else:
                if not self._ensure_cached(key):
                    return default
                val = self._cache.get(key)
        # PERF-20: use pre-computed flag instead of bool(self._hooks)
        if self._has_hooks:
            for hook in self._hooks:
                val = hook.after_read(self, key, val)
        return val

    def _get_raw(self, key: str, default: Any = None) -> Any:
        """after_read フックを適用せずに生の格納値を返す内部メソッド。

        UniqueHook などのインデックス管理フックが、フック変換後の値ではなく
        実際に DB に格納されているデータ構造を参照する必要がある場合に使用する。
        通常の get() と同一のキャッシュ読み込みロジックを使用するが、
        after_read フックチェーンを通さない点が異なる。
        """
        if not self._lru_mode:
            try:
                return self._data[key]
            except KeyError:
                pass
            if key in self._absent_keys:
                return default
            if not self._ensure_cached(key):
                return default
            return self._data.get(key, default)
        else:
            if key in self._data:
                val = self._cache.get(key)
                return default if val is MISSING else val
            if not self._ensure_cached(key):
                return default
            val = self._cache.get(key)
            return default if val is MISSING else val

    def get_fresh(self, key: str, default: Any = None) -> Any:
        """
        DBから直接読み込み、キャッシュを更新して値を返す

        キャッシュをバイパスしてDBから最新の値を取得する。
        `execute()`でDBを直接変更した後などに使用。

        通常の`get()`よりオーバーヘッドがあるため、
        キャッシュとDBの不整合が想定される場合のみ使用推奨。

        Args:
            key: 取得するキー
            default: キーが存在しない場合のデフォルト値

        Returns:
            DBから取得した最新の値（存在しない場合はdefault）

        Example:
            >>> db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
            >>> value = db.get_fresh("key")  # DBから最新値を取得
        """
        self._check_connection()
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)

        value = self._read_from_db(key, cache_result=True)
        if value is _NOT_FOUND:
            return default
        if self._has_hooks:
            for hook in self._hooks:
                value = hook.after_read(self, key, value)
        return value

    def batch_get(self, keys: list[str]) -> dict[str, Any]:
        """
        複数のキーを一度に取得（効率的な一括ロード）

        キャッシュなどで解決できないキーを分割し、必要な分だけ DB に問い合わせる。
        取得した値はキャッシュに保存される。同一時点の値が必要なら batch_get_snapshot を使う。

        Args:
            keys: 取得するキーのリスト

        Returns:
            取得に成功したキーと値の dict

        Example:
            >>> results = db.batch_get(["user1", "user2", "user3"])
            >>> print(results)  # {"user1": {...}, "user2": {...}}
        """
        self._check_connection()
        if not keys:
            return {}

        if not self._lru_mode and not self._has_hooks:
            cache_data = self._data
            absent = self._absent_keys
            try:
                if not absent:
                    return {key: cache_data[key] for key in keys}
                # Preserve positive-cache precedence, including mixed known
                # absences. Unknown keys still fall through to DB/staging.
                return {key: cache_data[key] for key in keys
                        if key in cache_data or key not in absent}
            except KeyError:
                # Mixed/cold batches still use the existing DB/staging path.
                pass

        results = {}
        missing_keys = []
        engine = self._v2_engine

        # 1. キャッシュから取得可能なものをチェック
        # `cache_data` はライブデータそのもの（ExpiringDict 等）を指すため、
        # TTL 期限切れで実データから削除されたキーは False になり、
        # 正しく missing_keys に回される
        cache_data = self._cache.get_data()
        for key in keys:
            if key in cache_data:
                val = cache_data[key]
                if val is not MISSING:
                    results[key] = val
            elif not self._lru_mode and key in self._absent_keys:
                # BUG-02 fix: key is "known absent"
                pass
            else:
                # V2 staging buffer check (Stale Read prevention)
                if engine:
                    staging = engine.kvs_get_staging(self._safe_table, key)
                    if staging is not None:
                        if staging["action"] == "set":
                            val = self._deserialize(staging["value"])
                            results[key] = val
                            # Update cache for faster subsequent reads
                            with self._acquire_lock():
                                engine.publish_cache_read(self._safe_table, key, staging, self._update_cache, val)
                            continue
                        elif staging["action"] == "delete":
                            continue
                missing_keys.append(key)

        if not missing_keys:
            if self._has_hooks:
                for key, value in results.items():
                    for hook in self._hooks:
                        value = hook.after_read(self, key, value)
                    results[key] = value
            return results

        if self._memory_first and self._all_loaded:
            if self._has_hooks:
                for key, val in results.items():
                    for hook in self._hooks:
                        val = hook.after_read(self, key, val)
                    results[key] = val
            return results

        # 2. DBから足りない分を一括取得
        # SQLite has a limit on the number of variables (parameters) in a single query.
        # Default is usually 999. We chunk the query to stay well under this limit.

        absent_from_db: list[str] = []
        with self._acquire_lock():
            decode = self._bulk_decoder()
            for i in range(0, len(missing_keys), _BATCH_GET_CHUNK_SIZE):
                chunk = missing_keys[i : i + _BATCH_GET_CHUNK_SIZE]
                placeholders = _BATCH_GET_FULL_PLACEHOLDERS[: 2 * len(chunk) - 1]
                sql = f"SELECT key, value FROM {self._safe_table} WHERE key IN ({placeholders})"  # nosec

                cursor = self._connection.execute(sql, tuple(chunk))
                values = {key: decode(raw) for key, raw in cursor}
                if engine:
                    engine.publish_cache_reads(self._safe_table, chunk, values, self._update_cache_batch,
                                               self._mark_cached_missing)
                else:
                    self._update_cache_batch(values)
                    if len(values) < len(chunk):
                        absent_from_db.extend(key for key in chunk if key not in values)
                results.update(values)

            for key in absent_from_db:
                self._mark_cached_missing(key)

        # Apply after_read hooks
        if self._has_hooks:
            for key, val in results.items():
                for hook in self._hooks:
                    val = hook.after_read(self, key, val)
                results[key] = val

        return results

    def batch_get_snapshot(
        self, keys: list[str], *, require_all: bool = False, chunk_size: int = _BATCH_GET_CHUNK_SIZE
    ) -> dict[str, Any]:
        """最初の読み取り時点で確定済みの値を、キャッシュに触れず一括取得する。

        分割しても読み取り時点は共通。欠損キーは省き、JSON null は None として返す。
        require_all=True では入力順で最初の欠損キーに対して KeyError を送出する。
        chunk_size は 1〜900。接続の変数上限が小さければ自動的に縮小する。
        即時書き込みの V1 用で、TTL、フック、既存トランザクションとは併用できない。
        NOCASE 等で保存時と表記が異なる場合も、入力されたキーの表記を保ちます。
        A single committed view, keyed by the original requested spellings even with NOCASE.
        """
        return self._read_snapshot(keys, chunk_size, values=True, require_all=require_all)

    def batch_contains_snapshot(
        self, keys: list[str], *, chunk_size: int = _BATCH_GET_CHUNK_SIZE
    ) -> dict[str, bool]:
        """値を読み出したり復号したりせず、各キーの存在を同一時点で判定する。

        欠損は False、JSON null を含む保存済みキーは True。重複は一つにまとめる。
        制約、キーの表記、chunk_size の扱いは batch_get_snapshot と同じ。
        Return presence for each requested spelling without fetching or decoding values.
        """
        return self._read_snapshot(keys, chunk_size, values=False, require_all=False)

    def count_present(self, keys: list[str], *, chunk_size: int = _BATCH_GET_CHUNK_SIZE) -> int:
        """Count distinct requested strings that exist at one SQLite snapshot.

        同じ入力文字列は分割をまたいでも一度だけ数え、保存済み null も含めます。
        存在確認と同じ制約で、値のデコードと結果辞書の作成を省きます。
        Stored null counts as present. Distinct input spellings count separately even under NOCASE.
        Uses the same limits as batch_contains_snapshot.
        """
        return self._read_snapshot(keys, chunk_size, values=False, require_all=False, count_only=True)

    def _idle_v1_connection(self) -> apsw.Connection:
        """Check under the connection lock before owning a read or write boundary."""
        self._check_connection()
        if self._v2_mode or self._memory_first or self._has_hooks:
            raise NanaSQLiteValidationError("This operation requires immediate V1 writes without hooks")
        if self._cache_strategy_raw == CacheType.TTL or self._cache_persistence_ttl_raw:
            raise NanaSQLiteValidationError("This operation does not support TTL")
        conn = self._connection
        if self._in_transaction or not conn.getautocommit() or conn.txn_state() != apsw.SQLITE_TXN_NONE:
            raise NanaSQLiteTransactionError("This operation requires an idle connection")
        return conn

    @overload
    def _read_snapshot(
        self, keys: list[str], chunk_size: int, *, values: bool, require_all: bool, count_only: Literal[True]
    ) -> int:
        """Return a scalar count of distinct matching input keys."""

    @overload
    def _read_snapshot(
        self, keys: list[str], chunk_size: int, *, values: bool, require_all: bool, count_only: Literal[False] = False
    ) -> dict[str, Any]:
        """Return values or presence flags keyed by the requested spelling."""

    def _read_snapshot(
        self, keys: list[str], chunk_size: int, *, values: bool, require_all: bool, count_only: bool = False
    ) -> dict[str, Any] | int:
        # Freeze the request before checking it. A later mutation must not change
        # subsequent chunks or the order in which missing keys are reported.
        if not isinstance(keys, list):
            raise NanaSQLiteValidationError("keys must be a list of strings")
        requested = tuple(keys)
        plain_keys = True
        for key in requested:
            if type(key) is not str:
                if not isinstance(key, str):
                    raise NanaSQLiteValidationError("keys must be a list of strings")
                plain_keys = False
        if not isinstance(require_all, bool):
            raise NanaSQLiteValidationError("require_all must be a bool")
        if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or not 1 <= chunk_size <= _BATCH_GET_CHUNK_SIZE:
            raise NanaSQLiteValidationError(f"chunk_size must be an integer in 1..{_BATCH_GET_CHUNK_SIZE}")

        if count_only:
            # Deduplicate before chunking, matching sum(batch_contains_snapshot(...).values()).
            requested = tuple(dict.fromkeys(requested))
        result: dict[str, Any] = {}
        count = 0
        with self._acquire_lock():
            conn = self._idle_v1_connection()
            size = min(chunk_size, conn.limit(apsw.SQLITE_LIMIT_VARIABLE_NUMBER))
            if size < 1:
                raise NanaSQLiteValidationError("The connection must allow at least one SQL variable")
            if not requested:
                return 0 if count_only else {}

            # transaction() reserves a writer. DEFERRED starts a read snapshot
            # only on the first SELECT, without taking the WAL writer slot.
            # The left operand keeps the stored key's SQLite collation. Project
            # the requested spelling so NOCASE never manufactures extra keys.
            columns = "req.column1, kv.value" if values else "req.column1"
            if count_only:
                columns = "count(*)"
            prefix = f"SELECT {columns} FROM (VALUES "  # nosec B608
            suffix = f") AS req CROSS JOIN {self._safe_table} AS kv WHERE kv.key = req.column1"
            seen: dict[str, None] | None = None
            # Only track duplicates when a small prefix shows repetition. Subclasses
            # may customize equality or hashing, so keep their original bindings.
            if (
                plain_keys
                and not count_only
                and len(requested) >= _SNAPSHOT_SAMPLE_SIZE
                and (not values or len(requested) > size)
                and len(set(requested[:_SNAPSHOT_SAMPLE_SIZE])) < _SNAPSHOT_SAMPLE_SIZE
            ):
                # Shorter statements must not mask a user-specified SQL length limit.
                max_sql_bytes = len(prefix) + 4 * min(size, len(requested)) - 1 + len(suffix.encode("utf-8"))
                if max_sql_bytes <= conn.limit(apsw.SQLITE_LIMIT_SQL_LENGTH):
                    seen = {}
            try:
                # BEGIN can be interrupted after SQLite disables autocommit.
                conn.execute("BEGIN DEFERRED")
                cursor = conn.cursor()
                try:
                    for start in range(0, len(requested), size):
                        chunk = requested[start : start + size]
                        if seen is not None:
                            chunk = _new_snapshot_keys(chunk, seen)
                            if not chunk:
                                continue
                            # Bound temporary storage if a repetitive prefix is misleading.
                            if len(seen) >= _BATCH_GET_CHUNK_SIZE:
                                seen = None
                        elif values and len(chunk) > 1:
                            # A repeated key must not copy a large value for every occurrence.
                            chunk = tuple(dict.fromkeys(chunk))
                        marks = _SNAPSHOT_VALUES[: 4 * len(chunk) - 1]
                        cursor.execute(f"{prefix}{marks}{suffix}", chunk)
                        if count_only:
                            count += next(cursor)[0]
                        elif values:
                            result.update(cursor)
                        else:
                            for (key,) in cursor:
                                result[key] = True
                finally:
                    cursor.close()
            finally:
                if not conn.getautocommit():
                    try:
                        conn.execute("ROLLBACK")
                    except (apsw.InterruptError, KeyboardInterrupt):
                        # Retry cleanup once if the interruption left our
                        # transaction open. The caller still sees the error.
                        if not conn.getautocommit():
                            conn.execute("ROLLBACK")
                        raise

        # Release the reader before running custom decoders or decryption.
        if count_only:
            return count
        checked_keys = seen if seen is not None else requested
        if not values:
            for key in checked_keys:
                result.setdefault(key, False)
        else:
            if require_all:
                for key in checked_keys:
                    if key not in result:
                        raise KeyError(key)
            decode = self._bulk_decoder()
            for key, raw in result.items():
                result[key] = decode(raw)
        return result

    def put_if_absent(self, key: str, value: Any) -> bool:
        """Insert a missing key atomically. Return True only for a new row.

        キーが存在しないときだけ保存し、登録できた場合に True を返します。
        保存済み null も上書きしません。既存キーでも候補値は事前にシリアライズします。
        Requires idle immediate v1 without TTL or hooks. Stored null counts as present.
        The candidate must be serializable even on conflict. Other constraints still apply.
        """
        if not isinstance(key, str):
            raise NanaSQLiteValidationError("key must be a string")
        with self._acquire_lock():
            conn = self._idle_v1_connection()
            serialized = self._serialize(value)
            # Use SQLite's own conflict decision even for cached absences. A
            # simultaneous writer can hold the write lock briefly, as in increment().
            sql = (  # nosec B608
                f"INSERT OR ABORT INTO {self._safe_table} (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO NOTHING"
            )
            timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            if not timeout:
                timeout_ms = 5000 if self._lock_timeout is None else max(1, int(self._lock_timeout * 1000))
                conn.execute(f"PRAGMA busy_timeout = {timeout_ms}")
            try:
                conn.execute(sql, (key, serialized))
                inserted = bool(conn.changes())
            finally:
                if not timeout:
                    try:
                        conn.execute("PRAGMA busy_timeout = 0")
                    except apsw.Error as exc:
                        logger.warning("Failed to restore SQLite busy_timeout after put_if_absent: %s", exc)
            if inserted:
                self._update_cache(key, value)
            else:
                # A different connection may have won after a cached miss, or
                # replaced a cached value. Read it from SQLite on next access.
                self._cache.invalidate(key)
                if not self._lru_mode:
                    self._absent_keys.discard(key)
                self._all_loaded = False
            return inserted

    def pop(self, key: str, *args) -> Any:
        """dict.pop(key[, default])"""
        self._check_connection()
        if self._ensure_cached(key):
            # PERF-19: In Unbounded mode _data holds the real value directly;
            # use direct dict access instead of the polymorphic self._cache.get()
            # call (which adds a method-dispatch + possible LRU move_to_end).
            if not self._lru_mode:
                value = self._data[key]
            else:
                value = self._cache.get(key)
            # BUG-01 fix: route through v2 engine in v2 mode to avoid bypassing
            # the staging buffer.  _delete_from_db() issues a direct DELETE on the
            # connection; in v2 mode that can race with a concurrent background flush
            # or leave a pending SET in the staging buffer that will later resurrect
            # the key after flush().
            if self._v2_mode and self._v2_engine:
                # v2 mode: hooks run outside the lock (same as __delitem__ v2 path).
                # PERF-20: use pre-computed flag
                if self._has_hooks:
                    for hook in self._hooks:
                        hook.before_delete(self, key)
                self._stage_cached_delete(key)

                # Success hooks.
                # NOTE (v2): the delete is staged, not yet persisted.  on_delete_success
                # signals staging acceptance; hooks must not assume durable persistence.
                if self._has_hooks:
                    for hook in self._hooks:
                        if hasattr(hook, "on_delete_success"):
                            hook.on_delete_success(self, key, value)
            else:
                # SEC-05 (BUG-01 pop fix): hooks are called inside the lock.
                with self._acquire_lock():
                    if self._has_hooks:
                        for hook in self._hooks:
                            hook.before_delete(self, key)
                    self._connection.execute(self._sql_kv_delete, (key,))

                    # Success hooks
                    if self._has_hooks:
                        for hook in self._hooks:
                            if hasattr(hook, "on_delete_success"):
                                hook.on_delete_success(self, key, value)

                    if self._lru_mode:
                        self._cache.delete(key)
                    else:
                        self._data.pop(key, None)
                        self._remember_absent(key)

            # PERF-20: use pre-computed flag
            if self._has_hooks:
                for hook in self._hooks:
                    value = hook.after_read(self, key, value)
            return value
        if args:
            return args[0]
        raise KeyError(key)

    def update(self, mapping: dict | None = None, **kwargs) -> None:
        """dict.update(mapping) - 一括更新"""
        if mapping:
            for key, value in mapping.items():
                self[key] = value
        for key, value in kwargs.items():
            self[key] = value

    def _atomic_transform(self, key: str, transform: Callable[[Any], Any]) -> Any:
        """Atomically read, transform, persist, and cache one KVS value."""
        self._check_connection()

        # v2/memory_first may have a newer staged value than SQLite.  Make it
        # durable before opening the explicit transaction used by this operation.
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)
            if self._v2_engine.get_dlq():
                raise NanaSQLiteDatabaseError(
                    "Atomic update refused because the v2 dead-letter queue is not empty"
                )

        with self._acquire_lock():
            cursor = self._connection.cursor()
            owns_transaction = not self._in_transaction
            started = False
            previous_busy_timeout = None
            if owns_transaction:
                timeout_row = cursor.execute("PRAGMA busy_timeout").fetchone()
                previous_busy_timeout = int(timeout_row[0]) if timeout_row else 0
                if previous_busy_timeout == 0:
                    timeout_ms = 5000 if self._lock_timeout is None else max(1, int(self._lock_timeout * 1000))
                    cursor.execute(f"PRAGMA busy_timeout = {timeout_ms}")
            try:
                if owns_transaction:
                    cursor.execute(_BEGIN_IMMEDIATE)
                    started = True
                row = cursor.execute(self._sql_kv_select, (key,)).fetchone()
                old_value = _NOT_FOUND if row is None else self._deserialize(row[0])
                value = transform(old_value)
                if self._has_hooks:
                    for hook in self._hooks:
                        value = hook.before_write(self, key, value)
                serialized = self._serialize(value)
                cursor.execute(self._sql_kv_insert, (key, serialized))
                if owns_transaction:
                    cursor.execute("COMMIT")
            except BaseException:
                if started and not self._connection.getautocommit():
                    try:
                        cursor.execute("ROLLBACK")
                    except apsw.Error:
                        logger.exception("Failed to roll back atomic update for key %r", key)
                raise
            finally:
                if owns_transaction and previous_busy_timeout == 0:
                    try:
                        cursor.execute("PRAGMA busy_timeout = 0")
                    except apsw.Error as exc:
                        logger.warning("Failed to restore SQLite busy_timeout after atomic update: %s", exc)

            previous = None if old_value is _NOT_FOUND else old_value
            if self._v2_engine:
                self._v2_engine.publish_cache_read(self._safe_table, key, None, self._update_cache, value)
            else:
                if self._has_hooks:
                    for hook in self._hooks:
                        if hasattr(hook, "on_write_success"):
                            hook.on_write_success(self, key, value, previous)
                self._update_cache(key, value)
                return value

        if self._has_hooks:
            for hook in self._hooks:
                if hasattr(hook, "on_write_success"):
                    hook.on_write_success(self, key, value, previous)
        return value

    def increment(
        self,
        key: str,
        amount: int | float = 1,
        *,
        field: str | None = None,
        default: int | float | None = None,
    ) -> Any:
        """Atomically increment a numeric value or a top-level numeric dict field.

        Join an explicit transaction on the same connection, including a parent's.
        親子が共有する接続で明示トランザクション中は、その取引に参加します。
        A missing key or field raises ``KeyError`` unless ``default`` is given.
        Boolean and non-finite numeric values are rejected.
        """

        def transform(current: Any) -> Any:
            try:
                return _apply_increment_value(current, amount, field=field, default=default)
            except KeyError:
                if current is _NOT_FOUND:
                    raise KeyError(key) from None
                raise

        return self._atomic_transform(key, transform)

    def patch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any:
        """Apply a shallow merge, joining any explicit transaction on this connection.
        親子で共有中の取引があれば、その中で辞書を更新し結果を返します。
        """

        def transform(current: Any) -> dict[str, Any]:
            try:
                return _apply_shallow_patch(current, changes, create=create)
            except KeyError:
                raise KeyError(key) from None

        return self._atomic_transform(key, transform)

    def flush(self, wait: bool = False, *, check_errors: bool = False) -> None:
        """
        [v2 Feature] Explicitly flush the v2 engine's background buffer and queue to SQLite.
        With wait=True, pass check_errors=True to raise on unresolved failures.
        If v2_mode is False, this operates as a no-op.
        """
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=wait, check_errors=check_errors)

    def get_dlq(self) -> list[dict[str, Any]]:
        """
        [v2 Feature] 現在のデッドレターキュー（DLQ）の内容を取得します。
        v2モードが無効な場合は空のリストを返します。
        """
        if self._v2_mode and self._v2_engine:
            return self._v2_engine.get_dlq()
        return []

    def get_dlq_summary(self) -> list[dict[str, Any]]:
        """Return failure codes and timestamps, excluding payloads and error text."""
        self._check_connection()
        return self._v2_engine.get_dlq_summary() if self._v2_engine else []

    def get_status(self) -> dict[str, Any]:
        """Return a payload-free engine-wide snapshot (shared by table children).

        Immediate mode has no write-back queue; flush timestamps are None.
        This is diagnostic information, not proof that a transaction committed.
        """
        self._check_connection()
        if self._v2_engine:
            return self._v2_engine.get_status()
        return {
            "mode": "immediate",
            "oldest_pending_age_seconds": None,
            "pending_kvs_count": 0,
            "flushing_kvs_count": 0,
            "pending_sql_count": 0,
            "flush_active": False,
            "failed_count": 0,
            "failure_count": 0,
            "dropped_failure_count": 0,
            "last_failure_time": None,
            "last_successful_flush_time": None,
        }

    def retry_dlq(self) -> None:
        """
        [v2 Feature] デッドレターキュー（DLQ）内の全アイテムを再試行キューに戻します。
        v2モードが無効な場合は何もしません。
        """
        if self._v2_mode and self._v2_engine:
            self._v2_engine.retry_dlq()

    def clear_dlq(self) -> None:
        """
        [v2 Feature] デッドレターキュー（DLQ）の内容をクリアします。
        v2モードが無効な場合は何もしません。
        """
        if self._v2_mode and self._v2_engine:
            self._v2_engine.clear_dlq()

    def get_v2_metrics(self) -> dict[str, Any]:
        """
        [v2 Feature] 現在のメトリクス情報を取得します（有効な場合）。
        v2モード自体またはメトリクスが無効な場合は空の辞書を返します。
        """
        if self._v2_mode and self._v2_engine:
            return self._v2_engine.get_metrics()
        return {}

    def clear(self) -> None:
        """dict.clear() - 全削除"""
        self._check_connection()

        # v2 Architecture: Flush background buffer before clearing to prevent "ghost" re-inserts
        if self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)

        # DBから先に削除し、ロックタイムアウト時のキャッシュ不整合を防止
        with self._acquire_lock():
            self._connection.execute(f"DELETE FROM {self._safe_table}")  # nosec
            self.clear_cache()
            self._all_loaded = bool(self._memory_first)
            self._invalidate_hook_indexes()

    def setdefault(self, key: str, default: Any = None) -> Any:
        """dict.setdefault(key, default)"""
        self._check_connection()
        if self._ensure_cached(key):
            # PERF-19 / PERF-18: In Unbounded mode, retrieve directly from _data
            # instead of going through the polymorphic _cache.get() dispatch.
            if not self._lru_mode:
                val = self._data[key]
            else:
                val = self._cache.get(key)
            # PERF-20: use pre-computed flag
            if self._has_hooks:
                for hook in self._hooks:
                    val = hook.after_read(self, key, val)
            return val
        # PERF-18: After writing the default value, return it directly instead of
        # calling self[key] again (which would re-enter __getitem__ and perform
        # another cache lookup).
        # However, if before_write hooks transform the value (e.g. coerce=True),
        # we must read from cache to get the stored value -- not the original default.
        self[key] = default
        if self._has_hooks:
            # before_write may have transformed the value; read what was stored.
            if not self._lru_mode:
                val = self._data[key]
            else:
                val = self._cache.get(key)
            for hook in self._hooks:
                val = hook.after_read(self, key, val)
            return val
        return default

    # ==================== Special Methods ====================

    def load_all(self) -> None:
        """一括読み込み: 全データをメモリに展開"""
        self._check_connection()
        if not self._all_loaded:
            self._read_all_values()

    def refresh(self, key: str | None = None) -> None:
        """
        キャッシュを更新（DBから再読み込み）

        Args:
            key: 特定のキーのみ更新。Noneの場合は全キャッシュをクリアして再読み込み
        """
        self._check_connection()
        if key is not None:
            if self._memory_first:
                # A full cache means an ordinary miss is conclusive. An
                # explicit refresh must still reload the persisted row.
                self._prepare_iteration()
                self._read_from_db(key, cache_result=True)
                return
            # FAST PATH for performance
            if not self._lru_mode:
                self._data.pop(key, None)
                self._absent_keys.discard(key)
            else:
                self._cache.invalidate(key)
            self._ensure_cached(key)
        else:
            self.clear_cache()

    def is_cached(self, key: str) -> bool:
        """キーがキャッシュ済みかどうか"""
        self._check_connection()
        # FAST PATH for performance
        if not self._lru_mode:
            return key in self._data or key in self._absent_keys
        return self._cache.is_cached(key)

    def get_cache_stats(self) -> dict[str, Any]:
        """キャッシュの現在の件数。Count live values and known misses, without reading SQLite.

        Returns strategy, capacity, entries, positive_entries, negative_entries,
        ttl_seconds and ttl_scope. TTL and LRU counting may scan cached entries.
        The unbounded/FIFO negative cache has a separate limit.
        """
        self._check_connection()
        lock = self._lock if self._lock_timeout is None else _TimedLockContext(self._lock, self._lock_timeout)
        with lock:
            scope = None
            if isinstance(self._cache, TTLCache):
                strategy = "ttl"
                positive, negative = self._cache.live_counts()
                scope = "database" if self._persistent_ttl else "cache"
            elif self._lru_mode:
                strategy = "lru"
                values = self._data.values()
                if not isinstance(values, list):
                    values = tuple(values)
                negative = sum(value is MISSING for value in values)
                positive = len(values) - negative
            else:
                strategy = "unbounded"
                positive = len(self._data)
                negative = len(self._absent_keys)
            return {
                "strategy": strategy,
                "capacity": self._cache_size_raw,
                "entries": positive + negative,
                "positive_entries": positive,
                "negative_entries": negative,
                "ttl_seconds": self._cache_ttl_raw if scope else None,
                "ttl_scope": scope,
            }

    def _batch_old_values(self, keys: Iterator[str]) -> dict[str, Any]:
        """Return existing values for hook callbacks, excluding missing keys."""
        if not self._has_hooks:
            return {}
        missing = object()
        old_values: dict[str, Any] = {}
        for key in keys:
            value = self._get_raw(key, missing)
            if value is not missing:
                old_values[key] = value
        return old_values

    def _validate_batch_hooks(self, mapping: dict[str, Any], next_item: tuple[str, Any] | None = None) -> None:
        """Run optional cross-item validation hooks for an already transformed batch."""
        if not self._has_hooks:
            return
        for hook in self._hooks:
            validator = getattr(hook, "validate_batch_write", None)
            if validator is None:
                continue
            if next_item is not None:
                # Per-key hooks inherit a no-op here. Only build the partial
                # prefix when a real batch validator needs its own snapshot.
                if isinstance(validator, MethodType) and validator.__func__ is _DEFAULT_BATCH_VALIDATOR:
                    continue
                mapping = mapping.copy()
                key, value = next_item
                mapping[key] = value
                next_item = None
            validator(self, mapping)

    def _notify_batch_write_success(self, mapping: dict[str, Any], old_values: dict[str, Any]) -> None:
        """Notify hooks after a batch write has been accepted/committed."""
        if not self._has_hooks:
            return
        for key, value in mapping.items():
            old_value = old_values.get(key)
            for hook in self._hooks:
                callback = getattr(hook, "on_write_success", None)
                if callback is not None:
                    callback(self, key, value, old_value)

    def _notify_batch_delete_success(self, old_values: dict[str, Any]) -> None:
        """Notify hooks for keys that actually existed and were deleted."""
        if not self._has_hooks:
            return
        for key, old_value in old_values.items():
            for hook in self._hooks:
                callback = getattr(hook, "on_delete_success", None)
                if callback is not None:
                    callback(self, key, old_value)

    @contextmanager
    def _batch_scope(self) -> Iterator[None]:
        """Enclose V1 hooks, SQL and cache publication when joining a managed transaction."""
        with self._acquire_lock():
            conn = self._connection
            state = self._connection_state
            if state.owner is None:
                if not conn.getautocommit():
                    raise NanaSQLiteTransactionError("Batch refused inside an unmanaged SQLite transaction.")
                yield
                return
            if conn.getautocommit():
                state.rollback_only = True
                self._invalidate_transaction_caches()
                raise NanaSQLiteTransactionError("The SQLite transaction has already ended.")

            # SQLite resolves repeated names from the innermost savepoint.
            conn.execute("SAVEPOINT nanasqlite_batch")
            state.batch_depth += 1
            try:
                yield
                conn.execute("RELEASE nanasqlite_batch")
            except BaseException:
                self._rollback_batch()
                raise
            finally:
                state.batch_depth -= 1

    def _rollback_batch(self) -> None:
        """Undo the innermost batch, or require outer rollback after a fatal SQLite error."""
        conn = self._connection
        try:
            # RAISE(ROLLBACK) and some I/O errors can end the outer transaction.
            # Keep ownership until rollback() so catching the error cannot turn
            # subsequent writes into accidental autocommits.
            if conn.getautocommit():
                self._connection_state.rollback_only = True
            else:
                conn.execute("ROLLBACK TO nanasqlite_batch")
                conn.execute("RELEASE nanasqlite_batch")
        except BaseException:
            self._connection_state.rollback_only = True
            raise
        finally:
            self._invalidate_transaction_caches()

    def _execute_batch(self, sql: str, params: list[tuple[str, str | bytes]] | list[tuple[str]]) -> None:
        """Run prepared V1 changes with the shared lock held."""
        conn = self._connection
        if self._connection_state.batch_depth:
            # A partial validator may have caught an exception from a nested hook.
            self._check_connection()
            if conn.getautocommit():
                raise NanaSQLiteTransactionError("The SQLite transaction has already ended.")
            conn.executemany(sql, params)
            return

        # Standalone calls acquire the writer only after preparing all values.
        # A failed BEGIN never grants ownership of an existing transaction.
        conn.execute(_BEGIN_IMMEDIATE)
        try:
            conn.executemany(sql, params)
            conn.execute("COMMIT")
        except BaseException:
            try:
                if not conn.getautocommit():
                    conn.execute("ROLLBACK")
            finally:
                self._invalidate_transaction_caches()
            raise

    def batch_update(self, mapping: dict[str, Any]) -> None:
        """
        一括書き込み（トランザクション + executemany使用で超高速）

        V1 は全件を準備し、一つのトランザクションで保存します。
        明示取引中はセーブポイントを使い、確定は外側の取引に委ねます。
        V2 は全件の変換成功後に一括で書き戻しキューへ渡します。ディスクへの
        反映は別処理で、複数チャンクの確定や失敗があり得ます。
        個別に不正な値を除外する場合は batch_update_partial() を使ってください。

        Args:
            mapping: 書き込むキーと値のdict

        Returns:
            None

        Example:
            >>> db.batch_update({"key1": "value1", "key2": "value2", ...})
        """
        if not mapping:
            return  # 空の場合は何もしない

        self._check_connection()

        hooks = self._hooks

        # v2 Architecture: Route to background staging buffer instead of blocking DB write.
        # In v2 mode, hooks run outside the lock (v2 uses its own concurrency model, same
        # as __setitem__ v2 path).
        if self._v2_mode and self._v2_engine:
            old_values = self._batch_old_values(iter(mapping))
            if hooks:
                # BUG-02 fix: コピーオンライトでフック変換を確実に適用する。
                # 等値比較 (!=) ではなく同一性比較 (is not) を使用することで、
                # カスタム __eq__ を持つオブジェクトや Decimal の精度違いを保持する。
                processed_mapping: dict[str, Any] | None = None
                for k, v in mapping.items():
                    new_v = v
                    for hook in hooks:
                        new_v = hook.before_write(self, k, new_v)
                    if processed_mapping is not None:
                        processed_mapping[k] = new_v
                    elif new_v is not v:
                        processed_mapping = dict(mapping)
                        processed_mapping[k] = new_v
                if processed_mapping is not None:
                    mapping = processed_mapping
            self._validate_batch_hooks(mapping)
            # Serialization can fail on the very last item. Do not expose an
            # earlier prefix to cache readers, automatic flushes or shutdown.
            prepared = [(key, self._serialize(value)) for key, value in mapping.items()]
            self._stage_prepared_batch(prepared, mapping)
            self._notify_batch_write_success(mapping, old_values)
            return

        # non-v2 path: SEC-05 consistency — hooks run inside the lock so that uniqueness
        # checks (UniqueHook etc.) and the subsequent DB write are atomic, preventing the
        # TOCTOU race where two concurrent threads both pass before_write and write
        # conflicting values.  Serialization also happens inside the lock because it must
        # follow hook transformations (e.g. PydanticHook may change the value type).
        with self._batch_scope():
            # BUG-02 fix: always use hook-returned values regardless of self._coerce.
            if hooks:
                # コピーオンライト: 変更が検出された場合のみ新しい dict を割り当てる。
                nv2_processed: dict[str, Any] | None = None
                for k, v in mapping.items():
                    new_v = v
                    for hook in hooks:
                        new_v = hook.before_write(self, k, new_v)
                    if nv2_processed is not None:
                        nv2_processed[k] = new_v
                    elif new_v is not v:
                        nv2_processed = dict(mapping)
                        nv2_processed[k] = new_v
                if nv2_processed is not None:
                    mapping = nv2_processed
            old_values = self._batch_old_values(iter(mapping))
            self._validate_batch_hooks(mapping)
            params = [(key, self._serialize(value)) for key, value in mapping.items()]
            self._execute_batch(self._sql_kv_insert, params)
            self._notify_batch_write_success(mapping, old_values)
            self._update_cache_batch(mapping)

    def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]:
        """
        一括書き込み（部分成功モード）

        `batch_update()` のアトミック契約は維持したまま、各キーを個別に準備し、
        バリデーションまたはシリアライズに失敗したキーだけをスキップして残りを書き込む。
        返り値は、拒否されたキーとその理由の辞書。
        V1 の明示取引中、SQL 失敗時は受理したキーをまとめて取り消します。

        Args:
            mapping: 書き込むキーと値のdict

        Returns:
            拒否されたキー -> エラーメッセージ のdict

        Example:
            >>> failed = db.batch_update_partial({"ok": 1, "bad": object()})
            >>> print(failed)
        """
        # 検証から保存まで同じロックを保持し、他の writer による競合を防ぐ。
        # v2 retains its existing staged-write / non-strict uniqueness contract.
        if not mapping:
            return {}
        self._check_connection()
        with nullcontext() if self._v2_mode else self._batch_scope():
            return self._batch_update_partial_impl(mapping)

    def _partial_unique_state(self, mapping: dict[str, Any]) -> tuple[str, set[str]] | None:
        """Snapshot existing string values once for simple insert-only partial imports.

        The caller holds the V1 writer lock. Keep before_write and success callbacks
        in their usual positions. Replacements, custom comparisons and transforms
        need the full per-prefix validator because accepted keys can mask old values.
        """
        if (self._v2_mode or len(self._hooks) != 1 or type(mapping) is not dict or len(mapping) < 2
                or self._cache_strategy_raw == CacheType.TTL or self._cache_persistence_ttl_raw):
            return None
        hook = self._hooks[0]
        if (type(hook) is not UniqueHook or not hook.use_index or type(hook.field) is not str
                or hook._key_regex is not None or hook._key_filter is not None):
            return None
        field = hook.field
        if any(type(k) is not str or type(v) is not dict or type(v.get(field)) is not str for k, v in mapping.items()):
            return None
        occupied: set[str] = set()
        try:
            existing = self._mapping_data()
        except Exception:
            # Preserve per-key error reporting if the ordinary hook cannot read the table.
            return None
        for key, value in existing.items():
            if type(key) is not str or key in mapping or type(value) is not dict:
                return None
            item = value.get(field)
            if item is not None:
                if type(item) is not str:
                    return None
                occupied.add(item)
        return field, occupied

    def _batch_update_partial_impl(self, mapping: dict[str, Any]) -> dict[str, str]:
        params: list[tuple[str, str | bytes]] = []
        accepted_values: dict[str, Any] = {}
        failed: dict[str, str] = {}
        unique = self._partial_unique_state(mapping) if self._has_hooks else None

        for key, original_value in mapping.items():
            value = original_value

            try:
                # PERF-20: use pre-computed flag
                if self._has_hooks:
                    for hook in self._hooks:
                        value = hook.before_write(self, key, value)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                failed[key] = self._format_key_validation_error_message(key, exc)
                continue

            try:
                serialized = self._serialize(value)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                failed[key] = self._format_partial_batch_error_message(key, exc)
                continue

            # Validate against values accepted earlier in this same partial
            # batch.  A failing key is isolated and does not invalidate the
            # other accepted entries.
            try:
                if unique is not None:
                    field, occupied = unique
                    candidate = value[field]
                    if candidate in occupied:
                        raise NanaSQLiteValidationError("Unique constraint violation: duplicate value detected")
                    # Only successfully serialized candidates reserve a value.
                    occupied.add(candidate)
                elif self._has_hooks:
                    self._validate_batch_hooks(accepted_values, (key, value))
            except Exception as exc:  # pylint: disable=broad-exception-caught
                failed[key] = self._format_key_validation_error_message(key, exc)
                continue

            params.append((key, serialized))
            accepted_values[key] = value

        if not params:
            return failed

        # v2 Architecture: Route to background staging buffer instead of blocking DB write
        if self._v2_mode and self._v2_engine:
            old_values = self._batch_old_values(iter(accepted_values))
            self._stage_prepared_batch(params, accepted_values)
            self._notify_batch_write_success(accepted_values, old_values)
            return failed

        old_values = self._batch_old_values(iter(accepted_values))
        self._execute_batch(self._sql_kv_insert, params)
        self._notify_batch_write_success(accepted_values, old_values)
        self._update_cache_batch(accepted_values)

        return failed

    def batch_delete(self, keys: list[str]) -> None:
        """
        一括削除（トランザクション + executemany使用で高速）

        v1.0.3rc5でexecutemanyによる最適化を追加。
        V1 の明示取引中はセーブポイントを使い、確定は外側の取引に委ねます。

        Args:
            keys: 削除するキーのリスト

        Returns:
            None
        """
        self._check_connection()
        if not keys:
            return  # 空の場合は何もしない

        # v2 Architecture: Route to background staging buffer instead of blocking DB write
        if self._v2_mode and self._v2_engine:
            old_values = self._batch_old_values(iter(keys))
            # v2 mode: hooks run outside the lock (same as __delitem__ v2 path).
            # PERF-22: Only iterate keys for before_delete hooks; skip entirely when
            # no hooks are registered (the common case).
            if self._has_hooks:
                for key in old_values:
                    for hook in self._hooks:
                        hook.before_delete(self, key)
            for key in keys:
                self._stage_cached_delete(key)
            self._notify_batch_delete_success(old_values)
            return

        # SEC-05 (BUG-03 batch_delete fix): hooks are called inside the lock for
        # consistency with __delitem__ non-v2 path.  self._lock is a threading.RLock
        # so reentrant calls from hooks succeed without deadlock.
        with self._batch_scope():
            old_values = self._batch_old_values(iter(keys))
            # PERF-22: Only iterate keys for before_delete hooks; skip entirely when
            # no hooks are registered (the common case).  This avoids O(n) Python
            # function-call overhead per key when hooks are absent.
            if self._has_hooks:
                for key in old_values:
                    for hook in self._hooks:
                        hook.before_delete(self, key)
            self._execute_batch(self._sql_kv_delete, [(key,) for key in keys])
            # A busy COMMIT can still fail after every DELETE has succeeded.
            if self._lru_mode:
                for key in keys:
                    self._cache.delete(key)
            else:
                for key in keys:
                    self._data.pop(key, None)
                self._remember_absences(keys)
            self._notify_batch_delete_success(old_values)

    def to_dict(self) -> dict:
        """格納値を辞書で取得。Return stored values before after_read conversions."""
        if self._use_cache_set:
            self._check_connection()
            # This read already returns a new dict independent of the cache.
            return self._read_all_values()
        return dict(self._mapping_data())

    def copy(self) -> dict:
        """浅いコピーを作成（標準dictを返す）"""
        return self.to_dict()

    def clear_cache(self) -> None:
        """
        メモリキャッシュをクリア

        DBのデータは削除せず、メモリ上のキャッシュのみ破棄します。
        """
        if self._ttl_claims is not None:
            with self._lock:
                self._ttl_claims.clear()
                self._cache.clear()
        else:
            self._cache.clear()
        if not self._lru_mode:
            self._absent_keys.clear()
        self._all_loaded = False

    def _delete_from_db_on_expire(self, key: str, expired: Any) -> None:
        """Delete only the observed generation. Missing entries never authorize DELETE."""
        if not isinstance(expired, _Expiry):
            return
        with self._lock:
            if self._ttl_claims is None or self._ttl_claims.get(key) is not expired:
                return
            del self._ttl_claims[key]
            conn = self._connection
            if self._is_closed or self._parent_closed or conn is not expired.connection:
                return
            if not isinstance(self._cache, TTLCache) or not conn.getautocommit() or self._cache.has_entry(key):
                return
            row = conn.execute(self._sql_kv_select, (key,)).fetchone()
            if row is None:
                return
            if self._ttl_digest(self._deserialize(row[0])) != expired.digest:
                return
            # The version check and byte comparison must be IN the write
            # statement. A second connection can commit after our SELECT.
            # Unrelated foreign commits conservatively skip persistent expiry.
            conn.execute(
                f"DELETE FROM {self._safe_table} WHERE key = ? AND value IS ? COLLATE BINARY "  # nosec B608
                "AND ? = (SELECT data_version FROM pragma_data_version)",
                (key, row[0], expired.version),
            )
            if conn.changes():
                self._invalidate_hook_indexes()

    @staticmethod
    def _verify_connection_integrity(connection: apsw.Connection, label: str) -> None:
        rows = list(connection.execute("PRAGMA integrity_check"))
        if not _integrity_check_ok(rows):
            details = "; ".join(str(row[0]) for row in rows if row) or "no result"
            raise NanaSQLiteDatabaseError(f"Integrity check failed for {label}: {details}")

    @classmethod
    def _verify_database_file(cls, path: str, label: str) -> None:
        connection = None
        try:
            connection = apsw.Connection(path, flags=apsw.SQLITE_OPEN_READONLY)
            cls._verify_connection_integrity(connection, label)
        except NanaSQLiteDatabaseError:
            raise
        except (apsw.Error, OSError) as exc:
            raise NanaSQLiteDatabaseError(f"Could not verify {label}: {exc}", exc) from exc
        finally:
            if connection is not None:
                try:
                    connection.close()
                except apsw.Error:
                    logger.warning("Failed to close integrity-check connection for %r", path)

    def backup(
        self,
        dest_path: str,
        *,
        verify: bool = True,
        flush: bool = True,
        allow_incomplete: bool = False,
    ) -> None:
        """
        データベースをファイルにバックアップする

        APSW の SQLite バックアップ API を使用して、現在の DB 全体を dest_path に書き出します。
        SQLite のトランザクション機構により、他の SQLite 接続が同時に読み書きしていても
        データの整合性を保ったままバックアップできます。
        NanaSQLite の内部ロックはバックアップ中に保持しないため、同一プロセス内の
        他の NanaSQLite 操作をブロックしません。

        Args:
            dest_path: バックアップ先ファイルパス
            verify: 作成したバックアップに ``PRAGMA integrity_check`` を実行する
            flush: v2/memory_first の保留書き込みを先に同期フラッシュする
            allow_incomplete: DLQ が残る不完全な状態のバックアップを許可する

        Raises:
            NanaSQLiteClosedError: 接続が閉じられている場合
            NanaSQLiteValidationError: dest_path が現在のDBファイルと同一の場合（自己コピー防止）、または
                dest_path がインメモリDB文字列（':memory:' など）の場合（永続化されないため）
            NanaSQLiteDatabaseError: バックアップ中にエラーが発生した場合
            NanaSQLiteLockError: lock_timeout 設定によりロック取得に失敗した場合
        """
        self._check_connection()
        # dest_path がインメモリDB文字列の場合、バックアップが永続化されないため拒否する
        if self._is_in_memory_path(dest_path):
            raise NanaSQLiteValidationError("dest_path must be a file path, not an in-memory database string")
        # dest_path が DB ファイル自身と同一の場合は自己コピーになり破損する恐れがあるため拒否する
        # PERF-D: Use the pre-cached (st_dev, st_ino) pair for the source database
        # to avoid stat-ing it on every backup call.  Only stat dest_path (which
        # is new/different each call) and compare against the cached key.
        try:
            dest_stat = os.stat(dest_path)
            dest_key = (dest_stat.st_dev, dest_stat.st_ino)
            if self._db_stat_key is not None and dest_key == self._db_stat_key:
                raise NanaSQLiteValidationError("dest_path must not be the same as the current database file")
            elif self._db_stat_key is None:
                # Fallback for in-memory or stat-failed source: check via samefile
                if os.path.samefile(dest_path, self._db_path):
                    raise NanaSQLiteValidationError("dest_path must not be the same as the current database file")
        except FileNotFoundError:
            pass  # dest_path がまだ存在しない場合は問題なし
        except NanaSQLiteValidationError:
            raise
        except OSError as e:
            # パスの同一性チェックに失敗した場合は、自己コピー防止チェックをスキップし、
            # 実際のバックアップ処理側での失敗として扱う
            logger.warning(
                "Could not verify whether backup destination %r is the same as database file %r: %s",
                dest_path,
                self._db_path,
                e,
            )

        if flush and self._v2_mode and self._v2_engine:
            self._v2_engine.flush(wait=True)
        if not allow_incomplete and self._v2_mode and self._v2_engine and self._v2_engine.get_dlq():
            raise NanaSQLiteDatabaseError(
                "Backup refused because the v2 dead-letter queue is not empty; "
                "retry or clear failed writes, or pass allow_incomplete=True"
            )

        # ロックは接続参照の取得のみに限定する。
        # 実際のバックアップ処理は SQLite のオンラインバックアップ API に委ねるため
        # NanaSQLite のロックを保持し続ける必要がない。
        # これにより backup() 実行中も他の NanaSQLite 操作をブロックしない。
        with self._acquire_lock():
            conn_ref = self._connection

        destination = os.path.abspath(os.fspath(dest_path))
        destination_dir = os.path.dirname(destination)
        destination_name = os.path.basename(destination)
        temp_path: str | None = None
        dest_conn = None
        try:
            fd, temp_path = tempfile.mkstemp(
                prefix=f".{destination_name}.", suffix=".tmp", dir=destination_dir
            )
            os.close(fd)
            dest_conn = apsw.Connection(temp_path)
            with dest_conn.backup("main", conn_ref, "main") as b:
                while not b.done:
                    b.step(100)
            if verify:
                self._verify_connection_integrity(dest_conn, "backup")
            dest_conn.close()
            dest_conn = None

            # Preserve existing destination permissions where possible.
            try:
                existing_mode = stat.S_IMODE(os.stat(destination).st_mode)
            except OSError:
                existing_mode = None
            if existing_mode is not None:
                os.chmod(temp_path, existing_mode)
            with open(temp_path, "r+b") as temp_file:
                os.fsync(temp_file.fileno())
            os.replace(temp_path, destination)
            temp_path = None
        except NanaSQLiteDatabaseError:
            raise
        except (apsw.Error, OSError) as e:
            raise NanaSQLiteDatabaseError(f"Backup failed: {e}", e) from e
        finally:
            if dest_conn is not None:
                try:
                    dest_conn.close()
                except apsw.Error as close_err:
                    logger.error("Error closing destination connection after backup: %s", close_err)
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass
                except OSError as cleanup_err:
                    logger.warning("Failed to remove temporary backup file %r: %s", temp_path, cleanup_err)

    def restore(self, src_path: str) -> None:
        """
        バックアップファイルからデータベースをリストアする

        現在の接続を一時的に閉じ、src_path のファイルを DB パスにコピーし、
        stale な WAL/SHM/journal サイドカーファイル（-wal/-shm/-journal）を
        削除してから再接続します。
        リストア後はメモリキャッシュがクリアされ、DB の内容が反映されます。

        Args:
            src_path: リストア元バックアップファイルパス

        Raises:
            NanaSQLiteClosedError: 接続が閉じられている場合
            NanaSQLiteConnectionError: 接続を所有していない (table() で取得した) インスタンスから呼ばれた場合
            NanaSQLiteValidationError: 現在のDBがインメモリDB（':memory:' など）の場合（ファイル置換が不可能なため）
            NanaSQLiteTransactionError: トランザクション中に呼ばれた場合
            NanaSQLiteDatabaseError: リストア中にエラーが発生した場合
            NanaSQLiteLockError: lock_timeout 設定によりロック取得に失敗した場合
        """
        self._check_connection()
        # DB がインメモリの場合はファイル置換ができないため拒否する（早期失敗）
        if self._is_in_memory_path(self._db_path):
            raise NanaSQLiteValidationError("restore() cannot be used with an in-memory database")
        if not self._is_connection_owner:
            raise NanaSQLiteConnectionError(
                "restore() can only be called on the primary (connection-owning) instance. "
                "Use the original NanaSQLite instance, not one obtained via table()."
            )
        if self._in_transaction:
            raise NanaSQLiteTransactionError(
                "Cannot restore while a transaction is in progress. Please commit or rollback first."
            )

        # Validate before shutting down v2 or closing the live connection.  A
        # corrupt or non-SQLite source therefore leaves the current DB usable.
        self._verify_database_file(src_path, "restore source")

        # v2 Architecture: Shutdown background engine before acquiring lock
        # to prevent deadlock with background flush thread (which also needs the lock).
        if self._v2_mode and getattr(self, "_v2_engine", None):
            self._v2_engine.shutdown()

        with self._acquire_lock():
            # ロック取得後にトランザクション中かを再チェック（ロック外チェックとの競合を防ぐ）
            if self._in_transaction:
                raise NanaSQLiteTransactionError(
                    "Cannot restore while a transaction is in progress. Please commit or rollback first."
                )
            # ロック内でスナップショットを取得し、table() と競合しないようにする
            children = [table for table in self._open_tables() if table is not self]
            tmp_path = None
            source_conn = None
            temp_conn = None
            live_connection_closed = False
            try:
                # 元DBのパーミッションを先に取得しておく（接続クローズ後も stat は可能だがここで取る）
                try:
                    original_mode = os.stat(self._db_path).st_mode
                except OSError:
                    original_mode = None
                # Materialize a consistent SQLite snapshot into a temporary DB.
                # Using the backup API includes committed WAL contents from a live source.
                db_dir = os.path.dirname(os.path.abspath(self._db_path))
                fd, tmp_path = tempfile.mkstemp(prefix=".nanasqlite-restore-", suffix=".tmp", dir=db_dir)
                os.close(fd)
                source_conn = apsw.Connection(src_path, flags=apsw.SQLITE_OPEN_READONLY)
                temp_conn = apsw.Connection(tmp_path)
                with temp_conn.backup("main", source_conn, "main") as backup:
                    while not backup.done:
                        backup.step(100)
                self._verify_connection_integrity(temp_conn, "restore snapshot")
                temp_conn.close()
                temp_conn = None
                source_conn.close()
                source_conn = None
                with open(tmp_path, "r+b") as tmp_file:
                    os.fsync(tmp_file.fileno())

                # 元DBのパーミッションを一時ファイルに適用してから原子的に置き換える
                if original_mode is not None:
                    try:
                        os.chmod(tmp_path, stat.S_IMODE(original_mode))
                    except OSError as chmod_err:
                        logger.warning(
                            "Could not apply original file mode %r to temporary DB file %r during restore: %s",
                            stat.S_IMODE(original_mode),
                            tmp_path,
                            chmod_err,
                        )
                self._connection.close()
                live_connection_closed = True
                os.replace(tmp_path, self._db_path)
                tmp_path = None  # replace 成功したので cleanup 不要
                # WAL モード使用時に残る可能性のあるサイドカーファイルを削除する。
                # 古い -wal/-shm/-journal が残っていると、再接続時に SQLite が
                # stale な WAL 内容を再生して不整合な状態になり得る。
                # WAL 整合性に直接影響する -wal/-shm は削除またはリネームで隔離する。
                # 削除もリネームも失敗した場合は restore 失敗として扱う。
                for suffix in ("-wal", "-shm"):
                    sidecar = self._db_path + suffix
                    try:
                        os.unlink(sidecar)
                    except FileNotFoundError:
                        pass  # サイドカーファイルが存在しない場合は問題ないため無視する
                    except OSError:
                        # 削除できない場合はリネームで隔離を試みる
                        renamed = sidecar + ".bak"
                        try:
                            os.rename(sidecar, renamed)
                            logger.warning(
                                "Could not remove stale sidecar %r; renamed to %r to prevent WAL replay",
                                sidecar,
                                renamed,
                            )
                        except OSError as rename_err:
                            raise OSError(
                                f"Could not remove or rename stale WAL sidecar file {sidecar!r}: {rename_err}"
                            ) from rename_err
                # -journal は整合性への影響が小さいため、削除失敗は警告のみに留める
                sidecar = self._db_path + "-journal"
                try:
                    os.unlink(sidecar)
                except FileNotFoundError:
                    pass  # サイドカーファイルが存在しない場合は問題ないため無視する
                except OSError as sidecar_err:
                    logger.warning(
                        "Could not remove stale sidecar file %r during restore: %s",
                        sidecar,
                        sidecar_err,
                    )
                self._connection = apsw.Connection(self._db_path)
                self._configure_new_connection()

                # PERF-D: Refresh the pre-cached stat key after restore since
                # the database file has been replaced.
                try:
                    _st = os.stat(self._db_path)
                    self._db_stat_key = (_st.st_dev, _st.st_ino)
                except OSError:
                    self._db_stat_key = None

                # v2 Architecture: Re-initialize one shared engine for parent/children.
                if self._v2_mode:
                    self._v2_engine = self._create_v2_engine()
                for child in children:
                    child._connection = self._connection
                    if child._v2_mode:
                        child._v2_engine = self._v2_engine

                self.clear_cache()
                self._invalidate_hook_indexes()
                for child in children:
                    child.clear_cache()
                    child._invalidate_hook_indexes()
            except (apsw.Error, OSError, NanaSQLiteDatabaseError) as e:
                for connection in (temp_conn, source_conn):
                    if connection is not None:
                        try:
                            connection.close()
                        except apsw.Error as cleanup_err:
                            logger.debug("Failed to close restore cleanup connection: %s", cleanup_err)
                if tmp_path is not None:
                    try:
                        os.unlink(tmp_path)
                    except OSError as cleanup_err:
                        logger.debug("Failed to remove temporary restore file %r: %s", tmp_path, cleanup_err)
                try:
                    if live_connection_closed:
                        self._connection = apsw.Connection(self._db_path)
                        self._configure_new_connection()
                    for child in children:
                        child._connection = self._connection
                    if self._v2_mode:
                        self._v2_engine = self._create_v2_engine()
                        for child in children:
                            if child._v2_mode:
                                child._v2_engine = self._v2_engine
                    self.clear_cache()
                    self._invalidate_hook_indexes()
                    for child in children:
                        child.clear_cache()
                        child._invalidate_hook_indexes()
                except apsw.Error:
                    self._is_closed = True
                    for child in children:
                        child._mark_parent_closed()
                    self._child_instances.clear()
                if isinstance(e, NanaSQLiteDatabaseError):
                    raise
                raise NanaSQLiteDatabaseError(f"Restore failed: {e}", e) from e

    def close(self) -> None:
        """
        データベース接続を閉じる

        注意: table()メソッドで作成されたインスタンスは接続を共有しているため、
        接続の所有者（最初に作成されたインスタンス）のみが接続を閉じます。

        Raises:
            NanaSQLiteTransactionError: トランザクション中にクローズを試みた場合
        """
        if self._is_closed:
            return  # 既に閉じられている場合は何もしない

        if self._would_close_transaction():
            raise NanaSQLiteTransactionError(
                "Cannot close connection while transaction is in progress. Please commit or rollback first."
            )

        self._unregister_table_instance()
        self._table_parent = None

        # 子インスタンスに通知
        for child in self._child_instances:
            child._mark_parent_closed()

        self._child_instances.clear()

        # Children share the engine and only close their own cache.
        if self._is_connection_owner and self._v2_engine:
            try:
                self._v2_engine.shutdown()
            except Exception as e:
                warnings.warn(f"Error shutting down v2 engine: {e}", stacklevel=2)

        self._is_closed = True

        # Stop background cache threads (e.g., ExpiringDict scheduler for TTL cache)
        close_cache = getattr(self._cache, "close", None)
        if close_cache is not None:
            close_cache()
        else:
            self._cache.clear()

        if self._is_connection_owner:
            try:
                self._connection.close()
            except apsw.Error as e:
                # 接続クローズの失敗は警告に留める

                warnings.warn(f"Failed to close database connection: {e}", stacklevel=2)

    def __enter__(self):
        """コンテキストマネージャ対応"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """コンテキストマネージャ対応"""
        self.close()
        return False

    # ==================== Pydantic Support ====================

    def set_model(self, key: str, model: Any) -> None:
        """
        Pydanticモデルを保存

        Pydanticモデル（BaseModelを継承したクラス）をシリアライズして保存。
        model_dump()メソッドを使用してdictに変換し、モデルのクラス情報も保存。

        Args:
            key: 保存するキー
            model: Pydanticモデルのインスタンス

        Example:
            >>> from pydantic import BaseModel
            >>> class User(BaseModel):
            ...     name: str
            ...     age: int
            >>> user = User(name="Nana", age=20)
            >>> db.set_model("user", user)
        """
        try:
            # Pydanticモデルかチェック (model_dump メソッドの存在で判定)
            if hasattr(model, "model_dump"):
                data = {
                    "__pydantic_model__": f"{model.__class__.__module__}.{model.__class__.__qualname__}",
                    "__pydantic_data__": model.model_dump(),
                }
                self[key] = data
            else:
                raise TypeError(f"Object of type {type(model)} is not a Pydantic model")
        except Exception as e:
            raise TypeError(f"Failed to serialize Pydantic model: {e}") from e

    def get_model(self, key: str, model_class: type | None = None) -> Any:
        """
        Pydanticモデルを取得

        保存されたPydanticモデルをデシリアライズして復元。
        model_classが指定されていない場合は、保存時のクラス情報を使用。

        Args:
            key: 取得するキー
            model_class: Pydanticモデルのクラス（Noneの場合は自動検出を試みる）

        Returns:
            Pydanticモデルのインスタンス

        Example:
            >>> user = db.get_model("user", User)
            >>> print(user.name)  # "Nana"
        """
        data = self[key]

        if isinstance(data, dict) and "__pydantic_model__" in data and "__pydantic_data__" in data:
            if model_class is None:
                # 自動検出は複雑なため、model_classを推奨
                raise ValueError("model_class must be provided for get_model()")

            # Pydanticモデルとして復元
            try:
                return model_class(**data["__pydantic_data__"])
            except Exception as e:
                raise ValueError(f"Failed to deserialize Pydantic model: {e}") from e
        elif model_class is not None:
            # 通常のdictをPydanticモデルに変換
            try:
                return model_class(**data)
            except Exception as e:
                raise ValueError(f"Failed to create Pydantic model from data: {e}") from e
        else:
            raise ValueError("Data is not a Pydantic model and no model_class provided")

    # ==================== Direct SQL Execution ====================

    def execute(self, sql: str, parameters: tuple | None = None) -> apsw.Cursor:
        """
        SQLを直接実行

        任意のSQL文を実行できる。SELECT、INSERT、UPDATE、DELETEなど。
        パラメータバインディングをサポート（SQLインジェクション対策）。

        .. warning::
            このメソッドで直接デフォルトテーブル（data）を操作した場合、
            内部キャッシュ（_data）と不整合が発生する可能性があります。
            キャッシュを更新するには `refresh()` を呼び出してください。

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ（?プレースホルダー用）

        Returns:
            APSWのCursorオブジェクト（結果の取得に使用）

        Raises:
            NanaSQLiteConnectionError: 接続が閉じられている場合
            NanaSQLiteDatabaseError: SQL実行エラー

        Example:
            >>> cursor = db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
            >>> for row in cursor:
            ...     print(row)

            # キャッシュ更新が必要な場合:
            >>> db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
            >>> db.refresh("key")  # キャッシュを更新
        """
        self._check_connection()

        # v2 Architecture: Route write operations to the strict lane queue.
        # Read queries (SELECT, PRAGMA, EXPLAIN) bypass the background queue
        # and execute directly on the main connection so that results are
        # immediately available to the caller.
        if self._v2_mode and self._v2_engine:
            if not _is_read_sql(sql):
                event = threading.Event()
                exception = None

                def _on_error(e: Exception) -> None:
                    nonlocal exception
                    exception = e
                    event.set()

                def _on_success() -> None:
                    event.set()

                self._v2_engine.enqueue_strict_task(
                    task_type="execute", sql=sql, parameters=parameters, on_success=_on_success, on_error=_on_error
                )
                event.wait()
                if exception:
                    raise NanaSQLiteDatabaseError(
                        f"Failed to execute SQL in background: {exception}", original_error=exception
                    ) from exception

                with self._acquire_lock():
                    return self._connection.cursor()
            self._v2_engine.flush(wait=True)

        try:
            with self._acquire_lock():
                if parameters is None:
                    return self._connection.execute(sql)
                return self._connection.execute(sql, parameters)
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(f"Failed to execute SQL: {e}", original_error=e) from e

    def _execute_and_capture(
        self,
        sql: str,
        parameters: tuple | None,
        capture: Callable[[], Any],
        *,
        returning_rows: list[tuple] | None = None,
    ) -> Any:
        """Execute SQL and read connection-local state while it is protected.

        SQLite's ``changes()`` and ``last_insert_rowid()`` are connection-local
        values.  Reading them after releasing NanaSQLite's lock lets another
        thread overwrite the value before the caller observes it.  In v2 the
        capture callback runs inside the strict-lane worker while its shared
        lock is still held.
        """
        self._check_connection()

        if self._v2_mode and self._v2_engine:
            event = threading.Event()
            result: list[Any] = []
            exception: list[Exception] = []

            def _on_error(error: Exception) -> None:
                exception.append(error)
                event.set()

            def _on_success() -> None:
                try:
                    result.append(capture())
                except Exception as error:  # pragma: no cover - connection errors are environment-specific
                    exception.append(error)
                finally:
                    event.set()

            self._v2_engine.enqueue_strict_task(
                task_type="execute",
                sql=sql,
                parameters=parameters,
                on_success=_on_success,
                on_error=_on_error,
                returning_rows=returning_rows,
            )
            event.wait()
            if exception:
                error = exception[0]
                raise NanaSQLiteDatabaseError(
                    f"Failed to execute SQL and capture its result: {error}", original_error=error
                ) from error
            return result[0]

        try:
            with self._acquire_lock():
                cursor = self._connection.execute(sql) if parameters is None else self._connection.execute(sql, parameters)
                if returning_rows is not None:
                    returning_rows.extend(cursor.fetchall())
                return capture()
        except apsw.Error as error:
            raise NanaSQLiteDatabaseError(f"Failed to execute SQL: {error}", original_error=error) from error

    def execute_many(self, sql: str, parameters_list: list[tuple]) -> None:
        """
        SQLを複数のパラメータで一括実行

        同じSQL文を複数のパラメータセットで実行（トランザクション使用）。
        大量のINSERTやUPDATEを高速に実行できる。

        Args:
            sql: 実行するSQL文
            parameters_list: パラメータのリスト

        Example:
            >>> db.execute_many(
            ...     "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
            ...     [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
            ... )
        """
        self._check_connection()

        # v2 Architecture: Route to strict lane
        if self._v2_mode and self._v2_engine:
            event = threading.Event()
            exception = None

            def _on_error(e: Exception) -> None:
                nonlocal exception
                exception = e
                event.set()

            def _on_success() -> None:
                event.set()

            self._v2_engine.enqueue_strict_task(
                task_type="executemany", sql=sql, parameters=parameters_list, on_success=_on_success, on_error=_on_error
            )
            event.wait()
            if exception:
                raise NanaSQLiteDatabaseError(
                    f"Failed to execute_many in background: {exception}", original_error=exception
                ) from exception
            return

        with self._acquire_lock():
            cursor = self._connection.cursor()
            cursor.execute(_BEGIN_IMMEDIATE)
            try:
                # PERF-21: use APSW's executemany instead of a Python-level loop.
                # This eliminates per-parameter Python call overhead while keeping
                # the same transactional semantics.
                cursor.executemany(sql, parameters_list)
                cursor.execute("COMMIT")
            except Exception:
                cursor.execute("ROLLBACK")
                raise

    def fetch_one(self, sql: str, parameters: tuple | None = None) -> tuple | None:
        """
        SQLを実行して1行取得

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ

        Returns:
            1行の結果（tuple）、結果がない場合はNone

        Example:
            >>> row = db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
            >>> print(row[0])
        """
        cursor = self.execute(sql, parameters)
        return cursor.fetchone()

    def fetch_all(self, sql: str, parameters: tuple | None = None) -> list[tuple]:
        """
        SQLを実行して全行取得

        Args:
            sql: 実行するSQL文
            parameters: SQLのパラメータ

        Returns:
            全行の結果（tupleのリスト）

        Example:
            >>> rows = db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
            >>> for key, value in rows:
            ...     print(key, value)
        """
        cursor = self.execute(sql, parameters)
        return cursor.fetchall()

    # ==================== SQLite Wrapper Functions ====================

    def create_table(self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None:
        """
        テーブルを作成

        Args:
            table_name: テーブル名
            columns: カラム定義のdict（カラム名: SQL型）
            if_not_exists: Trueの場合、存在しない場合のみ作成
            primary_key: プライマリキーのカラム名（Noneの場合は指定なし）

        Example:
            >>> db.create_table("users", {
            ...     "id": "INTEGER PRIMARY KEY",
            ...     "name": "TEXT NOT NULL",
            ...     "email": "TEXT UNIQUE",
            ...     "age": "INTEGER"
            ... })
            >>> db.create_table("posts", {
            ...     "id": "INTEGER",
            ...     "title": "TEXT",
            ...     "content": "TEXT"
            ... }, primary_key="id")
        """
        if_not_exists_clause = "IF NOT EXISTS " if if_not_exists else ""
        safe_table_name = self._sanitize_identifier(table_name)

        column_defs = []
        for col_name, col_type in columns.items():
            safe_col_name = self._sanitize_identifier(col_name)
            # SEC-02 fix: Remove quote characters from the allowed set.
            # The original regex r"^[\w\s(),.+*'\"]+$" admitted single/double
            # quotes, enabling injections like: TEXT DEFAULT 'x') --
            # The new regex keeps all reasonable column-type characters (including
            # SQL constraint keywords, numeric defaults, REFERENCES, etc.) but
            # explicitly excludes ' and " which have no safe use in type strings.
            if not isinstance(col_type, str):
                raise NanaSQLiteValidationError(
                    f"Column type for '{col_name}' must be a string, not {type(col_type).__name__}"
                )
            _col_type_str = col_type
            if not re.match(r"^[\w\s(),=<>!@#%.]+$", _col_type_str):
                raise NanaSQLiteValidationError(
                    f"Invalid or dangerous column type for '{col_name}': "
                    "contains unauthorized characters. Quote characters and semicolons are not permitted."
                )
            paren_depth = 0
            for char in _col_type_str:
                if char == "(":
                    paren_depth += 1
                elif char == ")":
                    paren_depth -= 1
                    if paren_depth < 0:
                        break
                elif char == "," and paren_depth == 0:
                    raise NanaSQLiteValidationError(
                        f"Invalid or dangerous column type for '{col_name}': "
                        "commas are permitted only inside balanced parentheses."
                    )
            if paren_depth != 0:
                raise NanaSQLiteValidationError(
                    f"Invalid or dangerous column type for '{col_name}': parentheses are not balanced."
                )
            column_defs.append(f"{safe_col_name} {_col_type_str}")

        if primary_key:
            safe_pk = self._sanitize_identifier(primary_key)
            if not any(primary_key.upper() in col.upper() and "PRIMARY KEY" in col.upper() for col in column_defs):
                column_defs.append(f"PRIMARY KEY ({safe_pk})")

        columns_sql = ", ".join(column_defs)
        sql = f"CREATE TABLE {if_not_exists_clause}{safe_table_name} ({columns_sql})"

        self.execute(sql)

    def create_index(
        self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True
    ) -> None:
        """
        インデックスを作成

        Args:
            index_name: インデックス名
            table_name: テーブル名
            columns: インデックスを作成するカラムのリスト
            unique: Trueの場合、ユニークインデックスを作成
            if_not_exists: Trueの場合、存在しない場合のみ作成

        Example:
            >>> db.create_index("idx_users_email", "users", ["email"], unique=True)
            >>> db.create_index("idx_posts_user", "posts", ["user_id", "created_at"])
        """
        unique_clause = "UNIQUE " if unique else ""
        if_not_exists_clause = "IF NOT EXISTS " if if_not_exists else ""
        safe_index_name = self._sanitize_identifier(index_name)
        safe_table_name = self._sanitize_identifier(table_name)
        safe_columns = [self._sanitize_identifier(col) for col in columns]
        columns_sql = ", ".join(safe_columns)

        sql = (
            f"CREATE {unique_clause}INDEX {if_not_exists_clause}{safe_index_name} ON {safe_table_name} ({columns_sql})"
        )
        self.execute(sql)

    @staticmethod
    def _query_rows(cursor: apsw.Cursor) -> list[dict[str, Any]]:
        # PRAGMA table_info omits generated columns, including ones in the
        # middle of SELECT *. The prepared SELECT defines the mapping.
        try:
            names = [column[0] for column in cursor.getdescription()]
        except apsw.ExecutionCompleteError:
            return []
        return [dict(zip(names, row)) for row in cursor]

    def query(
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
        シンプルなSELECTクエリを実行

        Args:
            table_name: テーブル名（Noneの場合はデフォルトテーブル）
            columns: 取得するカラムのリスト（Noneの場合は全カラム）
            where: WHERE句の条件（パラメータバインディング使用推奨）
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
            >>> # デフォルトテーブルから全データ取得
            >>> results = db.query()

            >>> # 条件付き検索
            >>> results = db.query(
            ...     table_name="users",
            ...     columns=["id", "name", "email"],
            ...     where="age > ?",
            ...     parameters=(20,),
            ...     order_by="name ASC",
            ...     limit=10
            ... )
        """
        if table_name is None:
            safe_table_name = self._safe_table
        else:
            safe_table_name = self._sanitize_identifier(table_name)

        # バリデーション
        self._validate_expression(
            where,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
            context="where",
        )
        self._validate_expression(
            order_by,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
            context="order_by",
        )
        if columns:
            for col in columns:
                # 関数使用の可能性を考慮して識別子サニタイズは行わないがバリデーションは行う
                self._validate_expression(
                    col,
                    strict_sql_validation,
                    allowed_sql_functions,
                    forbidden_sql_functions,
                    override_allowed,
                    context="column",
                )

        # カラム指定
        if columns is None:
            columns_sql = "*"
        else:
            # 識別子（カラム名のみ）の場合はサニタイズ、式の場合はそのまま（バリデーション済み）
            safe_cols = []
            for col in columns:
                if IDENTIFIER_PATTERN.match(col):
                    safe_cols.append(self._sanitize_identifier(col))
                else:
                    safe_cols.append(col)
            columns_sql = ", ".join(safe_cols)

        # Validate limit is an integer and non-negative if provided
        if limit is not None:
            if not isinstance(limit, int):
                raise ValueError(f"limit must be an integer, got {type(limit).__name__}")
            if limit < 0:
                raise ValueError("limit must be non-negative")

        # SQL構築
        sql = f"SELECT {columns_sql} FROM {safe_table_name}"  # nosec

        if where:
            sql += f" WHERE {where}"

        if order_by:
            sql += f" ORDER BY {order_by}"

        if limit is not None:
            sql += f" LIMIT {limit}"

        return self._query_rows(self.execute(sql, parameters))

    def table_exists(self, table_name: str) -> bool:
        """
        テーブルの存在確認

        Args:
            table_name: テーブル名

        Returns:
            存在する場合True、しない場合False

        Example:
            >>> if db.table_exists("users"):
            ...     print("users table exists")
        """
        cursor = self.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        return cursor.fetchone() is not None

    def list_tables(self) -> list[str]:
        """
        データベース内の全テーブル一覧を取得

        Returns:
            テーブル名のリスト

        Example:
            >>> tables = db.list_tables()
            >>> print(tables)  # ['data', 'users', 'posts']
        """
        cursor = self.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        return [row[0] for row in cursor]

    def drop_table(self, table_name: str, if_exists: bool = True) -> None:
        """
        テーブルを削除

        Args:
            table_name: テーブル名
            if_exists: Trueの場合、存在する場合のみ削除（エラーを防ぐ）

        Example:
            >>> db.drop_table("old_table")
            >>> db.drop_table("temp", if_exists=True)
        """
        if_exists_clause = "IF EXISTS " if if_exists else ""
        safe_table_name = self._sanitize_identifier(table_name)
        sql = f"DROP TABLE {if_exists_clause}{safe_table_name}"
        self.execute(sql)

    def drop_index(self, index_name: str, if_exists: bool = True) -> None:
        """
        インデックスを削除

        Args:
            index_name: インデックス名
            if_exists: Trueの場合、存在する場合のみ削除

        Example:
            >>> db.drop_index("idx_users_email")
        """
        if_exists_clause = "IF EXISTS " if if_exists else ""
        safe_index_name = self._sanitize_identifier(index_name)
        sql = f"DROP INDEX {if_exists_clause}{safe_index_name}"
        self.execute(sql)

    def alter_table_add_column(self, table_name: str, column_name: str, column_type: str, default: Any = None) -> None:
        """
        既存テーブルにカラムを追加

        Args:
            table_name: テーブル名
            column_name: カラム名
            column_type: カラムの型（SQL型）
            default: デフォルト値（Noneの場合は指定なし）

        Example:
            >>> db.alter_table_add_column("users", "phone", "TEXT")
            >>> db.alter_table_add_column("users", "status", "TEXT", default="'active'")
        """
        safe_table_name = self._sanitize_identifier(table_name)
        safe_column_name = self._sanitize_identifier(column_name)
        # Whitelist-based validation for column_type to prevent SQL injection.
        # Allows standard SQLite type names with optional length/precision specifiers.
        # e.g. "TEXT", "INTEGER", "VARCHAR(255)", "DECIMAL(10,2)", "DOUBLE PRECISION"
        if not isinstance(column_type, str) or not re.match(
            r"^[A-Za-z]\w*(?:\s+\w+)*(\s*\([\d,\s]+\))?$", column_type
        ):
            raise ValueError(f"Invalid or dangerous column type: {column_type}")

        sql = f"ALTER TABLE {safe_table_name} ADD COLUMN {safe_column_name} {column_type}"
        if default is not None:
            # For default values: if it's a string, ensure it's properly quoted and escaped
            if isinstance(default, str):
                # Strip leading/trailing single quotes if present, then escape and re-quote
                stripped = default
                if stripped.startswith("'") and stripped.endswith("'") and len(stripped) >= 2:
                    stripped = stripped[1:-1]
                # Escape single quotes for SQL string literal (double them: ' becomes '')
                escaped_default = stripped.replace("'", "''")
                default_sql = f"'{escaped_default}'"
            elif isinstance(default, bool):
                default_sql = "1" if default else "0"
            elif isinstance(default, (int, float)):
                if isinstance(default, float) and not math.isfinite(default):
                    raise NanaSQLiteValidationError("default must be a finite number")
                default_sql = str(default)
            else:
                raise NanaSQLiteValidationError(
                    "default must be a string, bool, int, or finite float; "
                    f"arbitrary {type(default).__name__} objects are not accepted"
                )
            sql += f" DEFAULT {default_sql}"
        self.execute(sql)

    def get_table_schema(self, table_name: str | None = None) -> list[dict]:
        """
        テーブル構造を取得

        Args:
            table_name: テーブル名 (Noneの場合は自身のテーブル)

        Returns:
            カラム情報のリスト（各カラムはdict）

        Example:
            >>> schema = db.get_table_schema("users")
            >>> for col in schema:
            ...     print(f"{col['name']}: {col['type']}")
        """
        target = table_name if table_name is not None else self._table
        safe_table_name = self._sanitize_identifier(target)
        cursor = self.execute(f"PRAGMA table_info({safe_table_name})")
        columns = []
        for row in cursor:
            columns.append(
                {
                    "cid": row[0],
                    "name": row[1],
                    "type": row[2],
                    "notnull": bool(row[3]),
                    "default_value": row[4],
                    "pk": bool(row[5]),
                }
            )
        return columns

    def list_indexes(self, table_name: str | None = None) -> list[dict]:
        """
        インデックス一覧を取得

        Args:
            table_name: テーブル名（Noneの場合は全インデックス）

        Returns:
            name、table、sql を含む辞書のリスト。
            List explicit indexes with name, table and sql across all or one table.

        Example:
            >>> indexes = db.list_indexes("users")
            >>> for idx in indexes:
            ...     print(f"{idx['name']}: {idx['sql']}")
        """
        if table_name:
            cursor = self.execute(
                "SELECT name, tbl_name, sql FROM sqlite_master WHERE type='index' AND tbl_name=? ORDER BY name",
                (table_name,),
            )
        else:
            cursor = self.execute("SELECT name, tbl_name, sql FROM sqlite_master WHERE type='index' ORDER BY name")

        indexes = []
        for row in cursor:
            if row[0] and not row[0].startswith("sqlite_"):  # Skip auto-created indexes
                indexes.append({"name": row[0], "table": row[1], "sql": row[2]})
        return indexes

    # ==================== Data Operation Wrappers ====================

    def sql_insert(self, table_name: str, data: dict) -> int:
        """
        dictから直接INSERT

        Args:
            table_name: テーブル名
            data: カラム名と値のdict

        Returns:
            挿入されたROWID

        Example:
            >>> rowid = db.sql_insert("users", {
            ...     "name": "Alice",
            ...     "email": "alice@example.com",
            ...     "age": 25
            ... })
        """
        safe_table_name = self._sanitize_identifier(table_name)
        safe_columns = [self._sanitize_identifier(col) for col in data.keys()]
        values = list(data.values())
        placeholders = ", ".join(["?"] * len(values))
        columns_sql = ", ".join(safe_columns)

        sql = f"INSERT INTO {safe_table_name} ({columns_sql}) VALUES ({placeholders})"  # nosec
        return int(self._execute_and_capture(sql, tuple(values), self._connection.last_insert_rowid))

    def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int:
        """
        dictとwhere条件でUPDATE

        Args:
            table_name: テーブル名
            data: 更新するカラム名と値のdict
            where: WHERE句の条件
            parameters: WHERE句のパラメータ

        Returns:
            更新された行数

        Example:
            >>> count = db.sql_update("users",
            ...     {"age": 26, "status": "active"},
            ...     "name = ?",
            ...     ("Alice",)
            ... )
        """
        safe_table_name = self._sanitize_identifier(table_name)
        safe_set_items = [f"{self._sanitize_identifier(col)} = ?" for col in data.keys()]
        set_clause = ", ".join(safe_set_items)
        values = list(data.values())

        # SEC-02 fix: validate WHERE clause for consistency with count() / query() which
        # both apply _validate_expression() in strict_sql_validation mode.
        self._validate_expression(where, context="where")
        sql = f"UPDATE {safe_table_name} SET {set_clause} WHERE {where}"  # nosec

        if parameters:
            values.extend(parameters)

        return int(self._execute_and_capture(sql, tuple(values), self._connection.changes))

    def sql_delete(self, table_name: str, where: str, parameters: tuple | None = None) -> int:
        """
        where条件でDELETE

        Args:
            table_name: テーブル名
            where: WHERE句の条件
            parameters: WHERE句のパラメータ

        Returns:
            削除された行数

        Example:
            >>> count = db.sql_delete("users", "age < ?", (18,))
        """
        safe_table_name = self._sanitize_identifier(table_name)
        # SEC-02 fix: validate WHERE clause for consistency with other query methods.
        self._validate_expression(where, context="where")
        sql = f"DELETE FROM {safe_table_name} WHERE {where}"  # nosec
        return int(self._execute_and_capture(sql, parameters, self._connection.changes))

    def _returning_rowid(self, safe_table: str) -> str:
        """Choose an unshadowed rowid alias or NULL for tables without an accessible rowid."""
        with self._acquire_lock():
            self._check_connection()
            # table_list includes attached schemas. TEMP has name precedence.
            tables = self._connection.execute(f"PRAGMA table_list({safe_table})").fetchall()
            if not tables:
                return "NULL"
            target = next((row for row in tables if row[0] == "temp"), tables[0])
            if target[4] or target[2] == "view":
                return "NULL"
            columns = {row[1].lower() for row in self._connection.execute(f"PRAGMA table_xinfo({safe_table})")}
            return next((alias for alias in ("rowid", "_rowid_", "oid") if alias not in columns), "NULL")

    def upsert(self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None:
        """
        INSERT OR REPLACE の簡易版（upsert）
        v2モードが有効で、キー/値のペアとして呼び出された場合はバックグラウンドキューに送られます。

        Args:
            table_name: テーブル名、または第2引数がNoneの場合はキー名
            data: カラム名と値のdict、または第1引数がキー名の場合は値
            conflict_columns: 競合判定に使用するカラム（Noneの場合はINSERT OR REPLACE）。
                              キー/値のペア指定時は無視されます。

        Returns:
            挿入・更新した行の ROWID。変更なしは 0、行 ID が参照できない表と KV 保存は None。
            Returns the affected rowid before AFTER triggers, 0 for no change, or None for KV writes
            and tables without an accessible rowid.

        Example:
            >>> # テーブル指定（標準）
            >>> db.upsert("users", {"id": 1, "name": "Alice", "age": 25})
            >>> # キー/値指定 (v2互換)
            >>> db.upsert("user:1", {"name": "Nana"})
        """
        # 引数のパターン判定
        is_standard_table_pattern = False
        if table_name is not None and data is not None and isinstance(data, dict):
            # 第一引数が有効なテーブル識別子であり、かつ第二引数がdictの場合のみ標準パターンとする
            # キー（例："user:1"）にコロンなどが含まれている場合は(key, value)パターンとみなす
            try:
                self._sanitize_identifier(table_name)
                is_standard_table_pattern = self.table_exists(table_name)
            except NanaSQLiteValidationError:
                is_standard_table_pattern = False

        if is_standard_table_pattern:
            # 標準的な (table, data_dict) パターン
            target_table = table_name
            target_data = data
        elif table_name is not None and data is not None:
            # (key, value) パターン (v2互換)
            self[table_name] = data
            return None
        elif table_name is not None and data is None:
            # table_name に dict が渡された場合の安全策
            if isinstance(table_name, dict):
                target_table = self._table
                target_data = table_name
            else:
                raise ValueError("Invalid arguments for upsert")
        else:
            raise ValueError("upsert requires at least table_name and data")

        safe_table_name = self._sanitize_identifier(target_table)
        safe_columns = [self._sanitize_identifier(col) for col in target_data.keys()]
        values = list(target_data.values())
        placeholders = ", ".join(["?"] * len(values))
        columns_sql = ", ".join(safe_columns)

        if conflict_columns:
            # ON CONFLICT を使用
            safe_conflict_cols = [self._sanitize_identifier(col) for col in conflict_columns]
            conflict_cols_sql = ", ".join(safe_conflict_cols)

            update_items = [
                f"{self._sanitize_identifier(col)} = excluded.{self._sanitize_identifier(col)}"
                for col in target_data.keys()
                if col not in conflict_columns
            ]

            action = "DO UPDATE SET " + ", ".join(update_items) if update_items else "DO NOTHING"
            sql = f"INSERT INTO {safe_table_name} ({columns_sql}) VALUES ({placeholders}) "  # nosec
            sql += f"ON CONFLICT({conflict_cols_sql}) {action}"
        else:
            sql = f"INSERT OR REPLACE INTO {safe_table_name} ({columns_sql}) VALUES ({placeholders})"  # nosec

        # last_insert_rowid() would point at a different row after DO UPDATE.
        # Consume RETURNING before commit, including in the v2 strict lane.
        rows: list[tuple] = []
        return self._execute_and_capture(
            sql + " RETURNING " + self._returning_rowid(safe_table_name),
            tuple(values),
            lambda: rows[0][0] if rows else 0,
            returning_rows=rows,
        )

    def count(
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
        レコード数を取得

        Args:
            table_name: テーブル名（Noneの場合はデフォルトテーブル）
            where: WHERE句の条件（オプション）
            parameters: WHERE句のパラメータ
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: このクエリで一時的に許可するSQL関数のリスト
            forbidden_sql_functions: このクエリで一時的に禁止するSQL関数のリスト
            override_allowed: Trueの場合、インスタンス許可設定を無視

        Example:
            >>> total = db.count("users")
            >>> adults = db.count("users", "age >= ?", (18,))
        """
        if table_name is None:
            safe_table_name = self._safe_table
        else:
            safe_table_name = self._sanitize_identifier(table_name)

        # バリデーション
        self._validate_expression(
            where, strict_sql_validation, allowed_sql_functions, forbidden_sql_functions, override_allowed
        )

        sql = f"SELECT COUNT(*) FROM {safe_table_name}"  # nosec
        if where:
            sql += f" WHERE {where}"

        cursor = self.execute(sql, parameters)
        return cursor.fetchone()[0]

    def exists(self, table_name: str, where: str, parameters: tuple | None = None) -> bool:
        """
        レコードの存在確認

        Args:
            table_name: テーブル名
            where: WHERE句の条件
            parameters: WHERE句のパラメータ

        Returns:
            存在する場合True

        Example:
            >>> if db.exists("users", "email = ?", ("alice@example.com",)):
            ...     print("User exists")
        """
        safe_table_name = self._sanitize_identifier(table_name)
        # SEC-01 fix: validate the WHERE clause through _validate_expression() for
        # consistency with count() / query() / query_with_pagination() which all
        # reject forbidden functions and dangerous patterns in strict mode.
        self._validate_expression(where, context="where")
        sql = f"SELECT EXISTS(SELECT 1 FROM {safe_table_name} WHERE {where})"  # nosec
        cursor = self.execute(sql, parameters)
        return bool(cursor.fetchone()[0])

    # ==================== Query Extensions ====================

    def query_with_pagination(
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
        拡張されたクエリ（offset、group_by対応）

        Args:
            table_name: テーブル名
            columns: 取得するカラム
            where: WHERE句
            parameters: パラメータ
            order_by: ORDER BY句
            limit: LIMIT句
            offset: OFFSET句（ページネーション用）
            group_by: GROUP BY句
            strict_sql_validation: Trueの場合、未許可の関数等を含むクエリを拒否
            allowed_sql_functions: このクエリで一時的に許可するSQL関数のリスト
            forbidden_sql_functions: このクエリで一時的に禁止するSQL関数のリスト
            override_allowed: Trueの場合、インスタンス許可設定を無視

        Returns:
            結果のリスト

        Example:
            >>> # ページネーション
            >>> page2 = db.query_with_pagination("users",
            ...     limit=10, offset=10, order_by="id ASC")

            >>> # グループ集計
            >>> stats = db.query_with_pagination("orders",
            ...     columns=["user_id", "COUNT(*) as order_count"],
            ...     group_by="user_id"
            ... )
        """
        if table_name is None:
            safe_table_name = self._safe_table
        else:
            safe_table_name = self._sanitize_identifier(table_name)

        # バリデーション
        self._validate_expression(
            where,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
            context="where",
        )
        self._validate_expression(
            order_by,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
            context="order_by",
        )
        self._validate_expression(
            group_by,
            strict_sql_validation,
            allowed_sql_functions,
            forbidden_sql_functions,
            override_allowed,
            context="group_by",
        )
        if columns:
            for col in columns:
                self._validate_expression(
                    col,
                    strict_sql_validation,
                    allowed_sql_functions,
                    forbidden_sql_functions,
                    override_allowed,
                    context="column",
                )

        # Validate limit and offset are non-negative integers if provided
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

        # カラム指定
        if columns is None:
            columns_sql = "*"
        else:
            # 識別子（カラム名のみ）の場合はサニタイズ、式の場合はそのまま（バリデーション済み）
            safe_cols = []
            for col in columns:
                if IDENTIFIER_PATTERN.match(col):
                    safe_cols.append(self._sanitize_identifier(col))
                else:
                    safe_cols.append(col)
            columns_sql = ", ".join(safe_cols)

        # SQL構築
        sql = f"SELECT {columns_sql} FROM {safe_table_name}"  # nosec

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

        return self._query_rows(self.execute(sql, parameters))

    # ==================== Utility Functions ====================

    def vacuum(self) -> None:
        """
        データベースを最適化（VACUUM実行）

        削除されたレコードの領域を回収し、データベースファイルを最適化。

        Example:
            >>> db.vacuum()
        """
        # PERF-C: Bypass the full execute() dispatch (v2 check, _check_connection
        # duplicate, try/except wrapping) and use the lock + connection directly,
        # identical to the PERF-26 pattern used in begin_transaction/commit/rollback.
        self._check_connection()
        try:
            with self._acquire_lock():
                self._connection.execute("VACUUM")
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(f"Failed to execute SQL: {e}", original_error=e) from e

    def get_db_size(self) -> int:
        """
        データベースファイルのサイズを取得（バイト単位）

        Returns:
            データベースファイルのサイズ

        Example:
            >>> size = db.get_db_size()
            >>> print(f"DB size: {size / 1024 / 1024:.2f} MB")
        """
        # BUG-02: in-memory databases have no file on disk; return 0 instead of
        # raising FileNotFoundError from os.path.getsize(":memory:").
        if self._db_path in (":memory:", ""):
            return 0
        return os.path.getsize(self._db_path)

    def export_table_to_dict(self, table_name: str) -> list[dict]:
        """
        テーブル全体をdictのリストとして取得

        Args:
            table_name: テーブル名

        Returns:
            全レコードのリスト

        Example:
            >>> all_users = db.export_table_to_dict("users")
        """
        return self.query_with_pagination(table_name=table_name)

    def import_from_dict_list(self, table_name: str, data_list: list[dict]) -> int:
        """
        辞書のリストを一括登録。列集合が異なる場合は保存前に拒否し、列順の違いは許可します。
        Insert dictionaries with the same non-empty set of columns in any order.

        Args:
            table_name: テーブル名
            data_list: 挿入するデータのリスト

        Returns:
            挿入された行数

        Example:
            >>> users = [
            ...     {"name": "Alice", "age": 25},
            ...     {"name": "Bob", "age": 30}
            ... ]
            >>> count = db.import_from_dict_list("users", users)
        """
        if not data_list:
            return 0

        safe_table_name = self._sanitize_identifier(table_name)

        # Validate the whole batch before the first insert. Otherwise the
        # first dictionary would silently discard later columns or add NULL.
        first = data_list[0]
        if not isinstance(first, dict) or not first:
            raise NanaSQLiteValidationError("Each row must be a non-empty dictionary")
        fields = first.keys()
        if not all(isinstance(name, str) for name in fields):
            raise NanaSQLiteValidationError("Column names must be strings")
        for index, row in enumerate(data_list, start=1):
            if not isinstance(row, dict) or row.keys() != fields:
                raise NanaSQLiteValidationError(f"Row {index} must have the same columns as the first row")
        columns = list(fields)
        safe_columns = [self._sanitize_identifier(col) for col in columns]
        # SQLite silently drops a repeated assignment such as name and "NAME".
        # Like SQLite, fold ASCII only. Unicode identifiers remain case sensitive.
        if len({column.encode().lower() for column in safe_columns}) != len(safe_columns):
            raise NanaSQLiteValidationError("Column names must be distinct SQLite identifiers")
        placeholders = ", ".join(["?"] * len(columns))
        columns_sql = ", ".join(safe_columns)
        sql = f"INSERT INTO {safe_table_name} ({columns_sql}) VALUES ({placeholders})"  # nosec

        parameters_list = [tuple(row[col] for col in columns) for row in data_list]

        self.execute_many(sql, parameters_list)
        return len(data_list)

    def get_last_insert_rowid(self) -> int:
        """
        最後に挿入されたROWIDを取得

        Returns:
            最後に挿入されたROWID

        Example:
            >>> db.sql_insert("users", {"name": "Alice"})
            >>> rowid = db.get_last_insert_rowid()
        """
        self._check_connection()
        with self._acquire_lock():
            return self._connection.last_insert_rowid()

    def pragma(self, pragma_name: str, value: Any = None) -> Any:
        """
        PRAGMA設定の取得/設定

        Args:
            pragma_name: PRAGMA名
            value: 設定値（Noneの場合は取得のみ）

        Returns:
            valueがNoneの場合は現在の値、そうでない場合はNone

        Example:
            >>> # 取得
            >>> mode = db.pragma("journal_mode")

            >>> # 設定
            >>> db.pragma("foreign_keys", 1)
        """
        # Whitelist of allowed PRAGMA commands for security
        allowed_pragmas = {
            "foreign_keys",
            "journal_mode",
            "synchronous",
            "cache_size",
            "temp_store",
            "locking_mode",
            "auto_vacuum",
            "page_size",
            "encoding",
            "user_version",
            "schema_version",
            "wal_autocheckpoint",
            "busy_timeout",
            "query_only",
            "recursive_triggers",
            "secure_delete",
            "table_info",
            "index_list",
            "index_info",
            "database_list",
        }
        writable_pragmas = {
            "foreign_keys",
            "journal_mode",
            "synchronous",
            "cache_size",
            "temp_store",
            "locking_mode",
            "auto_vacuum",
            "page_size",
            "encoding",
            "user_version",
            "wal_autocheckpoint",
            "busy_timeout",
            "query_only",
            "recursive_triggers",
            "secure_delete",
        }

        if pragma_name not in allowed_pragmas:
            raise ValueError(f"PRAGMA '{pragma_name}' is not allowed. Allowed: {', '.join(sorted(allowed_pragmas))}")

        if value is None:
            cursor = self.execute(f"PRAGMA {pragma_name}")
            result = cursor.fetchone()
            return result[0] if result else None

        if pragma_name not in writable_pragmas:
            raise ValueError(
                f"PRAGMA '{pragma_name}' is read-only or unsafe to set through NanaSQLite. "
                f"Writable: {', '.join(sorted(writable_pragmas))}"
            )

        # Validate value is safe (int, float, or simple string)
        if not isinstance(value, (int, float, str)):
            raise ValueError(f"PRAGMA value must be int, float, or str, got {type(value).__name__}")

        # For string values, validate to prevent SQL injection
        if isinstance(value, str):
            # Only allow alphanumeric, underscore, dash, and dots for string values
            if not re.match(r"^[\w\-\.]+$", value):
                raise ValueError(
                    "PRAGMA string value must contain only alphanumeric, underscore, dash, or dot characters"
                )
            value_str = f"'{value}'"
        else:
            value_str = str(value)

        self.execute(f"PRAGMA {pragma_name} = {value_str}")
        return None

    # ==================== Transaction Control ====================

    def begin_transaction(self) -> None:
        """
        トランザクションを開始
        親子テーブルで一つの取引を共有し、開始元だけが確定・取消できます。
        All tables on this connection participate. Only the opening wrapper can end it.

        Note:
            SQLiteはネストされたトランザクションをサポートしていません。
            既にトランザクション中の場合、NanaSQLiteTransactionErrorが発生します。

        Raises:
            NanaSQLiteTransactionError: 既にトランザクション中の場合
            NanaSQLiteConnectionError: 接続が閉じられている場合
            NanaSQLiteDatabaseError: トランザクション開始に失敗した場合

        Example:
            >>> db.begin_transaction()
            >>> try:
            ...     db.sql_insert("users", {"name": "Alice"})
            ...     db.sql_insert("users", {"name": "Bob"})
            ...     db.commit()
            ... except:
            ...     db.rollback()
        """
        self._check_connection()

        if self._v2_mode:
            raise NanaSQLiteTransactionError(
                "Explicit transactions (begin_transaction/commit/rollback) are not supported in V2 mode. "
                "The V2 Engine automatically manages transactional flushing."
            )

        try:
            with self._acquire_lock():
                if self._in_transaction or not self._connection.getautocommit():
                    raise NanaSQLiteTransactionError(
                        "Transaction already in progress. Please commit or rollback the current transaction first."
                    )
                self._connection.execute(_BEGIN_IMMEDIATE)
                self._in_transaction = True
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(
                f"Failed to begin transaction: {e}", original_error=e
            ) from e

    def _require_transaction_owner(self) -> None:
        if self._connection_state.batch_depth:
            raise NanaSQLiteTransactionError("Cannot end the outer transaction from a batch hook.")
        if not self._in_transaction:
            raise NanaSQLiteTransactionError(
                "No transaction in progress. Call begin_transaction() first or use the transaction() context manager."
            )
        if self._connection_state.owner is not self:
            raise NanaSQLiteTransactionError("End the transaction on the table that started it.")

    def commit(self) -> None:
        """
        トランザクションをコミット

        Raises:
            NanaSQLiteTransactionError: トランザクション外でコミットを試みた場合
            NanaSQLiteConnectionError: 接続が閉じられている場合
            NanaSQLiteDatabaseError: コミットに失敗した場合
        """
        self._check_connection()

        try:
            with self._acquire_lock():
                self._require_transaction_owner()
                try:
                    self._connection.execute("COMMIT")
                except BaseException:
                    if self._connection.getautocommit():
                        self._in_transaction = False
                        self._invalidate_transaction_caches()
                    raise
                self._in_transaction = False
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(
                f"Failed to commit transaction: {e}", original_error=e
            ) from e

    def rollback(self) -> None:
        """
        トランザクションをロールバック
        接続を共有する全テーブルのキャッシュとフック索引を失効させます。
        Invalidate cached reads and hook indexes on all tables sharing this connection.

        Raises:
            NanaSQLiteTransactionError: トランザクション外でロールバックを試みた場合
            NanaSQLiteConnectionError: 接続が閉じられている場合
            NanaSQLiteDatabaseError: ロールバックに失敗した場合
        """
        if not self._connection_state.rollback_only:
            self._check_connection()

        try:
            with self._acquire_lock():
                self._require_transaction_owner()
                try:
                    if not (self._connection_state.rollback_only and self._connection.getautocommit()):
                        self._connection.execute("ROLLBACK")
                finally:
                    # Preserve ownership if SQLite still needs an explicit rollback.
                    if self._connection.getautocommit():
                        self._in_transaction = False
                        self._connection_state.rollback_only = False
                    self._invalidate_transaction_caches()
        except apsw.Error as e:
            raise NanaSQLiteDatabaseError(
                f"Failed to rollback transaction: {e}", original_error=e
            ) from e

    def in_transaction(self) -> bool:
        """
        この接続の親子いずれかが明示トランザクション中かを返します。
        Return whether any table on this connection has an explicit transaction.

        Returns:
            bool: トランザクション中の場合True

        Example:
            >>> db.begin_transaction()
            >>> print(db.in_transaction())  # True
            >>> db.commit()
            >>> print(db.in_transaction())  # False
        """
        return self._in_transaction

    def transaction(self):
        """
        トランザクションのコンテキストマネージャ

        コンテキストマネージャ内で例外が発生しない場合は自動的にコミット、
        例外が発生した場合は自動的にロールバックします。

        Raises:
            NanaSQLiteTransactionError: 既にトランザクション中の場合

        Example:
            >>> with db.transaction():
            ...     db.sql_insert("users", {"name": "Alice"})
            ...     db.sql_insert("users", {"name": "Bob"})
            ...     # 自動的にコミット、例外時はロールバック
        """
        return _TransactionContext(self)

    def get_by_path(self, key: str, path: str):
        """
        パスから値を取得

        :param key:
        :param path:
        :return:

        Raises:
            NanaSQLiteDatabaseError: 暗号化モードが有効な場合

        Example:
            >>> # 例: JSON列から特定のフィールドを取得
            ... db.get_by_path("Alice", "$.age")
            ... db.get_by_path("Bob", "$.score")
        """
        if not self._no_encrypt:
            raise NanaSQLiteDatabaseError(
                "get_by_path is unavailable because encryption mode is enabled."
            )
        if not path.startswith("$"):
            path = f"$.{path.lstrip('.')}"
        self._check_connection()
        if self._v2_engine:
            self.flush(wait=True)
        try:
            with self._acquire_lock():
                result = self._connection.execute(self._sql_kv_json_extract, (path, key)).fetchone()
        except apsw.Error as exc:
            raise NanaSQLiteDatabaseError(f"Failed to extract JSON field: {exc}", exc) from exc
        if result is None:
            return None
        json_type, value = result
        if json_type in ("object", "array"):
            return self._deserialize(value)
        if json_type in ("true", "false"):
            return json_type == "true"
        return value

    def _json_path_literal(self, path: str) -> str:
        if not self._no_encrypt:
            raise NanaSQLiteDatabaseError("JSON field search is unavailable with encryption")
        if not isinstance(path, str):
            raise NanaSQLiteValidationError("path must be a SQLite JSON path starting with '$'")
        # Long user-supplied paths remain valid without occupying the shared cache.
        return _cached_json_path(path) if len(path) <= 256 else _quote_json_path(path)

    def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str:
        """Index a JSON field. Include its type to cover searches with ambiguous SQLite scalar values."""
        path_literal = self._json_path_literal(path)
        expression = f"json_extract(value, {path_literal})"
        index_columns = f"{expression}, key" if order_by_key else expression
        if include_type:
            index_columns += f", json_type(value, {path_literal})"
        digest = hashlib.sha256(f"{self._safe_table}:{index_columns}".encode()).hexdigest()[:24]
        name = f"nanasqlite_json_{digest}"
        self.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {self._safe_table} ({index_columns})")
        return name

    def _json_search(
        self, path: str, value: str | int | float | None, limit: int, after_key: str | None, *, items: bool
    ) -> list[tuple]:
        self._check_connection()
        if after_key is not None and not isinstance(after_key, str):
            raise NanaSQLiteValidationError("after_key must be a string or None")
        path_literal = self._json_path_literal(path)
        expression = f"json_extract(value, {path_literal})"
        if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit < 2**63:
            raise NanaSQLiteValidationError("limit must be a non-negative integer in the SQLite range")
        if value is not None and not isinstance(value, (str, int, float)):
            raise NanaSQLiteValidationError("value must be a scalar JSON value")
        predicate = f"{expression} IS ?"
        if isinstance(value, str):
            # JSON arrays/objects are the only other text results of json_extract.
            # Regular strings can use the covering index without loading the JSON.
            if value.startswith(("[", "{")):
                predicate += f" AND json_type(value, {path_literal}) = 'text'"
        elif isinstance(value, bool):
            boolean_type = "true" if value else "false"
            predicate += f" AND json_type(value, {path_literal}) = '{boolean_type}'"
        elif value is not None:
            if isinstance(value, float) and not math.isfinite(value):
                raise NanaSQLiteValidationError("value must be finite")
            if value in (0, 1):
                predicate += f" AND json_type(value, {path_literal}) IN ('integer', 'real')"
        params: tuple = (value, limit)
        if after_key is not None:
            predicate += " AND key > ?"
            params = (value, after_key, limit)
        columns = "key, value" if items else "key"
        sql = f"SELECT {columns} FROM {self._safe_table} WHERE {predicate} ORDER BY key LIMIT ?"  # nosec B608
        try:
            with self._acquire_lock():
                conn = self._idle_v1_connection() if items else self._connection
                return conn.execute(sql, params).fetchall()
        except (apsw.Error, OverflowError, TypeError) as exc:
            raise NanaSQLiteDatabaseError("JSON field search failed", exc) from exc

    def find_by(
        self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None
    ) -> list[str]:
        """Find keys by scalar JSON value in key order, strictly after after_key.

        JSON のスカラー値で検索し、after_key を除く続きのキーを昇順で返します。
        None は JSON null とパス欠損の両方に一致し、真偽値と数値は区別します。
        Booleans match only JSON booleans. Integer and real values compare numerically.
        None matches JSON null and missing paths. Non-finite filters are rejected.
        Reads SQLite rows visible to this connection.
        Call flush(wait=True, check_errors=True) first to include buffered writes.
        """
        return [key for (key,) in self._json_search(path, value, limit, after_key, items=False)]

    def find_items_by(
        self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None
    ) -> list[tuple[str, Any]]:
        """Filter and read one page of plaintext JSON documents in one SELECT.

        find_by と同じ条件で、キーと文書の組をキー昇順で取得します。
        次ページは最後のキーを after_key に指定します。ページ間の更新は見えます。
        Pass the last key as the exclusive after_key to resume in ascending order.
        Each page sees its own snapshot. Requires idle immediate v1 without TTL or hooks.
        """
        rows = self._json_search(path, value, limit, after_key, items=True)
        decode = self._bulk_decoder()
        for index, (key, raw) in enumerate(rows):
            rows[index] = (key, decode(raw))
        return rows

    @classmethod
    def _table_instance_registry_key(cls, db_path: str, safe_table: str) -> tuple[str, str]:
        if cls._is_in_memory_path(db_path):
            return (db_path, safe_table)
        return (os.path.abspath(db_path), safe_table)

    @classmethod
    def _register_table_instance(cls, key: tuple[str, str], instance: NanaSQLite) -> bool:
        with cls._table_instance_registry_lock:
            existing_ref = cls._table_instance_registry.get(key)
            existing = existing_ref() if existing_ref is not None else None
            cls._table_instance_registry[key] = weakref.ref(instance)
            return existing is not None and existing is not instance

    def _unregister_table_instance(self) -> None:
        key = self._table_instance_registry_key_value
        if key is None:
            return
        with self._table_instance_registry_lock:
            existing_ref = self._table_instance_registry.get(key)
            if existing_ref is not None and existing_ref() is self:
                del self._table_instance_registry[key]
        self._table_instance_registry_key_value = None

    def table(
        self,
        table_name: str,
        cache_strategy: CacheType | Literal["unbounded", "lru", "ttl"] | None = None,
        cache_size: int | None = None,
        cache_ttl: float | None = None,
        cache_persistence_ttl: bool | None = None,
        validator: Any | None | EllipsisType = _UNSET,
        coerce: bool | EllipsisType = _UNSET,
        hooks: list[NanaHook] | None | EllipsisType = _UNSET,
        v2_enable_metrics: bool | EllipsisType = _UNSET,
        memory_first: bool | EllipsisType = _UNSET,
        warn_duplicate_table_instance: bool | EllipsisType = _UNSET,
        *,
        ttl_scope: Literal["cache", "database"] | None = None,
    ):
        """
        新しいインスタンスを作成しますが、SQLite接続とロックは共有します。
        これにより、複数のテーブルインスタンスが同じ接続を使用して
        スレッドセーフに動作します。

        Args:
            table_name: テーブル名
            cache_strategy: このテーブル用のキャッシュ戦略 (デフォルト: 親と同じ)
            cache_size: このテーブル用のキャッシュサイズ (デフォルト: 親と同じ)
            cache_ttl: TTL 戦略使用時のキャッシュ有効期限（秒）。省略時は親の設定を継承する。
                       親が非TTLの場合に TTL 戦略を指定する際は必須。
            ttl_scope: "cache" ではキャッシュのみ失効。"database" also attempts to delete the unchanged row.
            cache_persistence_ttl: TTL 戦略使用時に期限切れキーを DB からも削除するか。
                                   省略時は親の設定を継承する。
            validator: このテーブル用の validkit-py スキーマ。
                       指定しない場合は親インスタンスのスキーマを引き継ぐ。
                       ``None`` を明示的に渡すとバリデーションなしで使用できる。
            coerce: ``True`` の場合、validkit-py の自動変換機能を有効にする。
                    指定しない場合は親インスタンスの設定を引き継ぐ。
            hooks: このテーブル用のフックのリスト。
                   指定しない場合は親インスタンスのフックを引き継ぐ。
                   ``None`` を明示的に渡すとフックなしで使用できる。
            v2_enable_metrics: ``True`` の場合、V2 エンジンのメトリクス収集を有効にする。
                               指定しない場合は親インスタンスの設定を引き継ぐ。
            memory_first: ``True`` の場合、起動時に全件ロードし、KVS CRUD をメモリ優先で処理する。
                          指定しない場合は親インスタンスの設定を引き継ぐ。
            warn_duplicate_table_instance: 同じDB・同じテーブルの既存 table() インスタンスがある場合に警告する。
                                           指定しない場合は親インスタンスの設定を引き継ぐ。

        ⚠️ 重要な注意事項:
        - 同じテーブルに対して複数のインスタンスを作成しないでください
          各インスタンスは独立したキャッシュを持つため、キャッシュ不整合が発生します
        - 推奨: テーブルインスタンスを変数に保存して再利用してください

        非推奨:
            sub1 = db.table("users")
            sub2 = db.table("users")  # キャッシュ不整合の原因

        推奨:
            users_db = db.table("users")
            # users_dbを使い回す

        :param table_name: テーブル名
        :return NanaSQLite: 新しいテーブルインスタンス

        Raises:
            NanaSQLiteConnectionError: 接続が閉じられている場合

        Example:
            >>> from validkit import v
            >>> with NanaSQLite("app.db", table="main") as main_db:
            ...     users_schema = {"name": v.str(), "age": v.int()}
            ...     users_db = main_db.table("users", validator=users_schema)
            ...     products_db = main_db.table("products")
            ...     users_db["user1"] = {"name": "Alice", "age": 30}
            ...     products_db["prod1"] = {"name": "Laptop"}
        """
        self._check_connection()

        # キャッシュ設定が省略された場合は親インスタンスの設定を継承する
        strat = cache_strategy if cache_strategy is not None else self._cache_strategy_raw
        size = cache_size if cache_size is not None else self._cache_size_raw
        # TTL 戦略の場合は cache_ttl と cache_persistence_ttl も継承する（省略時）
        ttl = cache_ttl if cache_ttl is not None else self._cache_ttl_raw
        persist_ttl = (
            self._cache_persistence_ttl_raw if cache_persistence_ttl is None and ttl_scope is None
            else _resolve_ttl_scope(strat, ttl_scope, cache_persistence_ttl)
        )
        # validator が省略された場合は親のスキーマを継承し、None 明示指定は無効化とする
        # hooksと併用時の多重登録を防ぐため、フック継承を調整する
        if hooks is _UNSET:
            resolved_hooks = list(self._hooks)
            if validator is _UNSET and coerce is _UNSET:
                # 両方省略：親の全て（_hooks）をそのまま引継ぎ、__init__側でのValidator追加はスキップさせる
                resolved_validator = None
            else:
                # いずれかが明示：親の_hooksから古いValidkitHookを除去し、新しい値で__init__に処理させる
                resolved_hooks = [h for h in resolved_hooks if not getattr(h, "_is_validkit_hook", False)]
                resolved_validator = self._validator if validator is _UNSET else validator
        else:
            resolved_hooks = hooks
            resolved_validator = self._validator if validator is _UNSET else validator

        # coerce が省略された場合は親の設定を継承する
        resolved_coerce = self._coerce if coerce is _UNSET else bool(coerce)
        # v2_enable_metrics が省略された場合は親の設定を継承する
        resolved_v2_enable_metrics = (
            self._v2_enable_metrics_raw if v2_enable_metrics is _UNSET else bool(v2_enable_metrics)
        )
        resolved_memory_first = self._memory_first if memory_first is _UNSET else bool(memory_first)
        if resolved_memory_first and self._v2_engine is None:
            raise NanaSQLiteValidationError("memory_first on a child requires a parent with a write-back engine")
        resolved_warn_duplicate = (
            self._warn_duplicate_table_instance
            if warn_duplicate_table_instance is _UNSET
            else bool(warn_duplicate_table_instance)
        )

        # 子インスタンス生成〜WeakSet追加をロックで保護し、
        # restore() の接続差し替えと競合しないようにする
        with self._acquire_lock():
            child = NanaSQLite(
                self._db_path,
                table=table_name,
                json_backend=self._json_backend,
                temp_store=self._temp_store,
                cache_strategy=strat,
                cache_size=size,
                cache_ttl=ttl,
                cache_persistence_ttl=persist_ttl,
                lock_timeout=self._lock_timeout,
                encryption_key=self._encryption_key,
                encryption_mode=self._encryption_mode,
                allow_legacy_plaintext=self._allow_legacy_plaintext,
                strict_sql_validation=self.strict_sql_validation,
                allowed_sql_functions=set(self.allowed_sql_functions),
                forbidden_sql_functions=set(self.forbidden_sql_functions),
                max_clause_length=self.max_clause_length,
                validator=resolved_validator,
                coerce=resolved_coerce,
                hooks=resolved_hooks,
                v2_mode=self._v2_mode,
                v2_enable_metrics=resolved_v2_enable_metrics,
                v2_max_dlq_size=self._v2_max_dlq_size,
                memory_first=resolved_memory_first,
                memory_flush_interval=self._memory_flush_interval_raw,
                warn_duplicate_table_instance=resolved_warn_duplicate,
                cache_consistency=self._cache_consistency,
                _shared_connection=self._connection,
                _shared_lock=self._lock,
                _shared_state=self._connection_state,
                _shared_v2_engine=self._v2_engine,
            )

            # If the parent is the connection owner, the child is not.
            # This ensures only one instance (the owner) attempts to close the connection.
            if self._is_connection_owner:
                child._is_connection_owner = False

            # 子インスタンスを追跡 (WeakSetに直接オブジェクトを追加すると、WeakSetが弱参照を保持する)
            # Keep the intermediate wrapper alive for db.table("a").table("b").
            # The reverse link is weak, so closing or dropping the child releases it.
            child._table_parent = self
            self._child_instances.add(child)

        if resolved_warn_duplicate:
            registry_key = self._table_instance_registry_key(self._db_path, child._safe_table)
            if self._register_table_instance(registry_key, child):
                warnings.warn(
                    f"Table '{table_name}' already has an active NanaSQLite table() instance for this database. "
                    "Multiple live instances keep independent caches and may observe stale values. "
                    "Reuse the first table instance, call close(), or pass warn_duplicate_table_instance=False "
                    "when this is intentional.",
                    UserWarning,
                    stacklevel=2,
                )
            child._table_instance_registry_key_value = registry_key

        return child


class _TransactionContext:
    """トランザクションのコンテキストマネージャ"""

    def __init__(self, db: NanaSQLite):
        self.db = db

    def __enter__(self):
        self.db.begin_transaction()
        return self.db

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            try:
                self.db.commit()
            except BaseException:
                if self.db._connection_state.owner is self.db:
                    self.db.rollback()
                raise
        else:
            self.db.rollback()
        return False
