# NanaSQLite

[![PyPI version](https://img.shields.io/pypi/v/nanasqlite.svg)](https://pypi.org/project/nanasqlite/)
[![Python versions](https://img.shields.io/pypi/pyversions/nanasqlite.svg)](https://pypi.org/project/nanasqlite/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Downloads](https://static.pepy.tech/badge/nanasqlite)](https://pepy.tech/project/nanasqlite)
[![Tests](https://github.com/disnana/nanasqlite/actions/workflows/ci.yml/badge.svg)](https://github.com/disnana/nanasqlite/actions/workflows/ci.yml)

**A dict-like SQLite wrapper with instant persistence and intelligent caching.**

[English](#english) | [日本語](#日本語)

---

## English

### NanaSQLite 1.8.0

**NanaSQLite 1.8.0 is the stable release.** Back up your database and verify the upgrade on a copy. The [upgrade guide](docs/site/en/upgrade_1_8.md) includes a runnable backup and restore check.

| Change since RC2 | When to use it |
| --- | --- |
| [Restore with a read pool](docs/site/en/async_guide.md) | Close other clients and call `await db.arestore(path)` on the parent to refresh pooled SQL reads. Keep `read_pool_size=0` for in-memory databases and empty paths. |
| [Resume a scan](docs/site/en/scale_options.md) | Pass the last processed key as `after_key` to `iter_items`. Use `iter_values` for values alone. Later pages may see new writes. |
| [Group V1 batches](docs/site/en/transaction_guide.md) | Commit parent and child batches together inside `transaction()`. Check rejections from `batch_update_partial`. |
| [Configure temporary storage](docs/site/en/scale_options.md) | Set `temp_store` for the main connection and pooled readers. The default `None` preserves prior behavior. |
| [Reject excess async work](docs/site/en/scale_options.md) | With `max_pending_operations` set, `admission_timeout=0` raises `asyncio.TimeoutError` when full. Inspect `get_admission_stats()` without `await`. |

### Earlier changes from 1.7.1 through 1.8.0

See the [RC2 upgrade guide](docs/site/en/rc2.md) for examples and compatibility checks.

| Task | API or fix | Options and behavior |
| --- | --- | --- |
| [Deduplicate jobs](docs/site/en/rc2.md) | `put_if_absent()` | Atomic insert, preserves an existing `None`. |
| Count or export keys | `count_present()` / `iter_keys()` | Distinct matching inputs in one snapshot, or a paged scan using `after_key`. |
| Retrieve matching JSON documents | `find_items_by()` | Returns key/value pairs in one SELECT. Both search methods accept `after_key`. |
| Monitor cache occupancy | `get_cache_stats()` / `ttl_scope` | Inspect positive and negative entries. Choose cache-only expiry or best-effort row deletion. |
| Protect pending writes | V2 batches and async transactions | Prepare the whole batch first. The owner task controls the transaction across child tables. |
| [Read related values together](docs/site/en/snapshot_reads.md) | `batch_get_snapshot()` / `abatch_get_snapshot()` | `require_all=False` skips missing keys. `True` raises `KeyError` for the first one. |
| [Check presence only](docs/site/en/snapshot_reads.md) | `batch_contains_snapshot()` / `abatch_contains_snapshot()` | One boolean per distinct key. Both snapshot APIs accept `chunk_size=900` (1–900). |
| [Choose a JSON backend](docs/site/en/json_compatibility.md) | `json_backend` on both constructors | `"auto"` (default), `"json"` or `"orjson"`. Check `db.json_backend` for the backend in use. |
| [Validate async writes](docs/site/en/validation_guide.md) | Earlier `ImportError` | If you supply a validator, install `[validation]` before creating the async client. |
| [Detect changes on APSW 3.40](docs/site/en/operations.md) | Fixed an `AttributeError` | `cache_consistency="auto"` works on 3.40. The default remains `"manual"`. |

Snapshots require idle v1 connections with immediate persistence, without TTL or hooks. Keep `batch_get()` for cached reads. [Full changelog and upgrade notes](CHANGELOG.md#english)

### 🚀 Features

- **Dict-like Interface**: Use familiar `db["key"] = value` syntax
- **Instant Persistence**: Writes go directly to SQLite in the default mode
- **Smart Caching**: Lazy load (on-access) or bulk load (all at once)
- **Nested Structures**: Full support for nested dicts and lists (up to 30+ levels)
- **Performance options**: WAL mode, mmap, and batch operations
- **Security & Stability (v1.2.0)**: SQL validation, ReDoS protection, and strict connection management
- **Zero Configuration**: Works out of the box with sensible defaults

### 📦 Installation

Choose a command in a fresh virtual environment. The standard install does not add optional JSON or speed dependencies.

| Version | Installation |
| --- | --- |
| NanaSQLite 1.8.0 | `python -m pip install "nanasqlite==1.8.0"` |
| 1.8.0 with the speed extra | `python -m pip install "nanasqlite[speed]==1.8.0"` |

For another optional extra, replace `speed` with its name. The `[speed]`, `[dev]` and `[all]` extras include `orjson` 3.13.0, which is affected by four known OSV advisories: [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403), [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404), [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) and [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406). For workloads that process untrusted JSON, use `json_backend="json"`; the standard backend requires values such as `datetime` and UUIDs to be converted before writing. See [JSON backend compatibility](docs/site/en/json_compatibility.md) for the differences and examples.

```bash
# Optional dependencies (orjson, lru-dict, nanalib)
pip install "nanasqlite[speed]"

# Enable encryption features (AES-GCM/ChaCha20/Fernet)
pip install "nanasqlite[encryption]"

# orjson, LRU, encryption, validation, Pydantic and RE2
pip install "nanasqlite[all]"

# Development tools (pytest, ruff, mypy, tox, etc.)
pip install -e ".[dev]"

# Focused executable specifications (development only, Python 3.10+)
uv sync --group spec
tox -e spec
```

**Choosing a JSON backend.** Both sync and async constructors keep `json_backend="auto"` by default. This selects `orjson` when importable, otherwise standard `json`. Set `"json"` to use the standard library or `"orjson"` to require the optional package. See the advisory note above before using `orjson` with untrusted JSON.

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:", json_backend="json") as db:
    assert db.json_backend == "json"
```

The `[speed]`, `[dev]` and `[all]` extras include `orjson`. Check [the advisories and compatibility guide](docs/site/en/json_compatibility.md) against your installed version and retest after updates.

### ⚡ Quick Start

```python
from nanasqlite import NanaSQLite

# Create or open a database
db = NanaSQLite("mydata.db")

# Use it like a dict
db["user"] = {"name": "Nana", "age": 20, "tags": ["admin", "active"]}
print(db["user"])  # {'name': 'Nana', 'age': 20, 'tags': ['admin', 'active']}

# Data persists automatically
db.close()

# Reopen later - data is still there!
db = NanaSQLite("mydata.db")
print(db["user"]["name"])  # 'Nana'
db.close()
```

### 🔧 Advanced Usage

```python
# Bulk load for faster repeated access
db = NanaSQLite("mydata.db", bulk_load=True)

# Batch operations for high-speed reads/writes
db.batch_update({"k1": "v1", "k2": "v2"})
results = db.batch_get(["k1", "k2"])
db.close()

# Context manager support
with NanaSQLite("mydata.db") as db:
    db["temp"] = "value"
```

From v1.7.0, you can create an index for a JSON field you search repeatedly. SQLite maintains it on writes.

```python
with NanaSQLite("mydata.db") as db:
    db.create_json_index("$.status")
    keys = db.find_by("$.status", "active", limit=20)
```

Results are ordered by key. Booleans are distinct from numbers. `None` matches both JSON null and an absent field. For boolean-heavy searches or text that looks like a JSON container, `include_type=True` stores the JSON type in the index at extra write and storage cost. With v2 buffered writes, call `db.flush(wait=True, check_errors=True)` before searching for pending changes.

### Snapshot reads

Use `batch_get()` for repeated lookups. To get related values at one point in time, use `batch_get_snapshot()`. All queries share the same SQLite snapshot. It leaves the application cache untouched.

```python
from nanasqlite import NanaSQLite

with NanaSQLite("mydata.db") as db:
    db.batch_update({"price": 120, "currency": "JPY"})
    quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
    print(quote["price"], quote["currency"])  # 120 JPY
```

Set `require_all=True` to raise `KeyError` for a missing key. Use `batch_contains_snapshot(keys)` when you only need to know which keys exist. Both methods require immediate persistence. See [snapshot reads](docs/site/en/snapshot_reads.md) for the async example, unsupported settings and when to use `cache_consistency="auto"`.

### 📚 Documentation

- **[Official Documentation Website ↗](https://nanasqlite.disnana.com/)** (Best Experience)
- [English Guide](https://nanasqlite.disnana.com/en/guide)
- [API Reference (Sync)](https://nanasqlite.disnana.com/en/api_sync)
- [API Reference (Async)](https://nanasqlite.disnana.com/en/api_async)
- [Benchmark Trends 📊](https://nanasqlite.disnana.com/dev/bench/)
- [Changelog](CHANGELOG.md#english)
- [Migration Guide (v1.1.x to v1.2.0)](guides/MIGRATION_GUIDE.md)

### ✨ v1.5.x New Features (Ultimate Hooks)

**Ultimate Hooks: Flexible Validation & External Constraints**
Intercept database operations with custom hooks or built-in constraints. Easily validate data, enforce uniqueness, check foreign keys, or flawlessly integrate with Pydantic.

```python
from nanasqlite import NanaSQLite
from nanasqlite.hooks import UniqueHook, CheckHook, PydanticHook
from pydantic import BaseModel

class UserConfig(BaseModel):
    version: int
    theme: str

db = NanaSQLite("config.db")
db.add_hook(UniqueHook("email"))
db.add_hook(CheckHook(lambda k, v: v.get("age", 0) >= 18, "Age must be >= 18"))
db.add_hook(PydanticHook(UserConfig))

# Write a dict, reads back as a Pydantic Model automatically!
db["user_conf"] = {"version": 1, "theme": "dark", "email": "test@example.com", "age": 20}
config = db["user_conf"]
print(config.theme)  # 'dark'
```

### ✨ v1.4.x New Features (v2 Architecture)
Introduced an optional "Write-Back Cache" architecture where all KVS writes are instantly available in memory but saved to SQLite asynchronously in the background. Read latency remains exactly zero.

```python
# Enable v2 mode with automatic background flushing
db = NanaSQLite("high_load.db", v2_mode=True, flush_mode="time", flush_interval=1.0)

# Optional: Use V2Config for cleaner initialization (v1.4.1+)
from nanasqlite import V2Config
cfg = V2Config(flush_mode="time", flush_interval=5.0, max_dlq_size=1000, enable_metrics=True)
db = NanaSQLite("mydata.db", v2_mode=True, v2_config=cfg)

# The main thread is NEVER blocked by disk I/O!
db["heavy_key"] = validate_and_compute_data()
```

> ⚠️ **WARNING**: v2 mode is built for SINGLE-PROCESS systems. Do not use it with multi-worker setups (e.g., Gunicorn with multiple workers) as parallel background threads will corrupt the SQLite file.
>
> 🛡️ **Reliability Note**: While v2 mode uses `atexit` to flush data on normal shutdown, it cannot guarantee persistence if the OS kills the process (e.g., `SIGKILL`). For mission-critical data in v2 mode, use `db.flush(wait=True)` or stick to the default `immediate` mode.

### v1.6 atomic updates and verified backups

```python
# Atomic across threads/processes; also supported by AsyncNanaSQLite.
db["counter"] = 0
db.increment("counter", 1)

db["user"] = {"score": 10, "active": False}
db.increment("user", 5, field="score")
db.patch("user", {"active": True})

# By default this flushes v2/memory_first, rejects a non-empty DLQ,
# verifies the new database, and atomically replaces the destination.
db.backup("snapshot.db")
```

### ✨ v1.3.x New Features

- **Advanced Cache Strategies**: LRU and TTL support. [Learn more](https://nanasqlite.disnana.com/en/cache_strategies)
- **Data Encryption**: Secure storage with AES-GCM (default), ChaCha20, or Fernet. [Learn more](https://nanasqlite.disnana.com/en/encryption_guide)
- **Persistence TTL**: Self-expiring data for sessions and temporary storage.
- **Lock Timeout** (v1.3.4b1): Raise `NanaSQLiteLockError` if the lock is held too long, preventing indefinite hangs in multi-threaded apps.
- **Backup & Restore** (v1.3.4b1): Online backup via APSW's SQLite backup API and one-call restore from any backup file.
- **Security Audit & Hardening** (v1.3.4): Whitelist-based column type validation, AEAD nonce validation, closed-instance safety on all dict methods. See [CHANGELOG](CHANGELOG.md) for full details.
- **Security Audit & v2 Bug Fixes** (v1.4.0): Fixed SQL injection in `create_table()` column types, V2Engine callback ordering, async child attribute inheritance, and v2 mode read-query bypass. See [CHANGELOG](CHANGELOG.md) for full details.
- **Critical Bug Fix** (v1.4.1): Fixed `AttributeError` in `upsert()` / `aupsert()` when using specific call patterns with `conflict_columns`. Added negative caching for LRU/TTL to improve performance.
- **Refactoring & Quality** (v1.4.1): Introduced `V2Config` to group engine parameters and resolve SonarCloud warnings. Improved Docker CI robustness. See [CHANGELOG](CHANGELOG.md) for full details.

```python
# Lock Timeout
db = NanaSQLite("app.db", lock_timeout=2.0)

# Backup
db.backup("snapshot.db")

# Restore
db.restore("snapshot.db")
```

### ✨ v1.2.0 New Features

**Security Enhancements & Strict Connection Management:**

```python
# v1.2.0 Security Features
db = NanaSQLite("mydata.db", 
    strict_sql_validation=True,  # Disallow unauthorized SQL functions
    max_clause_length=500        # Limit SQL length to prevent ReDoS
)

# v1.2.0 Read-Only Connection Pool (Async only)
async with AsyncNanaSQLite("mydata.db", read_pool_size=5) as db:
    # The parent can use pooled SQL reads outside explicit transactions.
    results = await asyncio.gather(
        db.query("logs", where="level=?", parameters=("ERROR",)),
        db.query("logs", where="level=?", parameters=("INFO",)),
        db.query("logs", where="level=?", parameters=("WARN",))
    )

# Strict Connection Management
with db.transaction():
    sub_db = db.table("sub")
    # ... operations ...
db.close()
# Accessing sub_db now raises NanaSQLiteClosedError for safety!
```

**[Read Secure Development Guide ↗](https://nanasqlite.disnana.com/en/best_practices#security-guidelines)**

### ✨ v1.1.0 New Features

**Safely operate multiple tables in the same database with shared connections:**

```python
from nanasqlite import NanaSQLite

# Create main table instance
main_db = NanaSQLite("mydata.db", table="users")

# Get another table instance sharing the same connection
products_db = main_db.table("products")
orders_db = main_db.table("orders")

# Each table has isolated cache and operations
main_db["user1"] = {"name": "Alice", "email": "alice@example.com"}
products_db["prod1"] = {"name": "Laptop", "price": 999}
orders_db["order1"] = {"user": "user1", "product": "prod1"}
```


**Transaction Support & Error Handling (v1.1.0+):**

```python
from nanasqlite import NanaSQLite, NanaSQLiteTransactionError

with db.transaction():
    db["key1"] = "value1"
    db["key2"] = "value2"
```

**[Explore Transactions ↗](https://nanasqlite.disnana.com/en/transaction_guide)**

### ✨ v1.0.3+ Legacy Features

**Pydantic Support & Direct SQL:**

```python
# Pydantic support
db.set_model("user", User(name="Nana", age=20))

# Direct SQL execution
db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))

# 22 new SQLite wrapper functions (sql_insert, sql_update, count, etc.)
db.sql_insert("users", {"name": "Alice", "age": 25})
```

---

## 日本語

### NanaSQLite 1.8.0

**NanaSQLite 1.8.0 は正式版です。** DB をバックアップし、コピーで更新を確認してください。[移行ガイド](docs/site/upgrade_1_8.md)にバックアップと復元の実行例があります。

| RC2 からの変更点 | 使いどころ |
| --- | --- |
| [読み取りプールを使った復元](docs/site/async_guide.md) | 他のクライアントを閉じ、親の `await db.arestore(path)` で復元後にプールを再作成します。メモリ DB と空パスでは `read_pool_size=0` を使います。 |
| [走査の再開](docs/site/scale_options.md) | `iter_items` の `after_key` に処理済みの最後のキーを指定します。値だけなら `iter_values` を使います。ページ間に更新が見える場合があります。 |
| [V1 バッチの一括確定](docs/site/transaction_guide.md) | `transaction()` 内で親子のバッチをまとめます。`batch_update_partial` の拒否結果を確認してください。 |
| [一時領域の選択](docs/site/scale_options.md) | 主接続とプールの一時領域を `temp_store` で指定します。既定の `None` は従来の設定を維持します。 |
| [非同期の受付制御](docs/site/scale_options.md) | `max_pending_operations` と `admission_timeout=0` を指定すると満杯時に即座に `asyncio.TimeoutError` が発生します。`get_admission_stats()` は `await` なしで呼びます。 |

### 1.7.1 から 1.8.0 までの変更点

使用例と互換性については [RC2 の使い分けと移行](docs/site/rc2.md)をご確認ください。

| 目的 | API・修正 | オプションと動作 |
| --- | --- | --- |
| [ジョブの二重登録を防ぐ](docs/site/rc2.md) | `put_if_absent()` | SQLite で原子的に挿入。既存の `None` も維持。 |
| キーを数える・出力する | `count_present()` / `iter_keys()` | 同一時点の存在件数を取得。または `after_key` で走査を再開。 |
| 一致する JSON 文書を読む | `find_items_by()` | キーと値を 1 回の SELECT で取得。`find_by` も `after_key` に対応。 |
| キャッシュの内訳を確認する | `get_cache_stats()` / `ttl_scope` | 実値と欠損の占有数を取得。失効対象を選択。 |
| 未確定の書き込みを守る | V2 一括処理・非同期取引 | 全件変換後に受け付け。子テーブルを含めて取引の開始タスクを確認。 |
| [関連する値を同じ時点で読む](docs/site/snapshot_reads.md) | `batch_get_snapshot()` / `abatch_get_snapshot()` | 既定の `require_all=False` は欠損を省略。`True` で最初の欠損に `KeyError`。 |
| [存在だけを調べる](docs/site/snapshot_reads.md) | `batch_contains_snapshot()` / `abatch_contains_snapshot()` | 重複をまとめてキーごとに真偽値を返す。両 API とも `chunk_size=900`（1〜900）。 |
| [JSON の処理系を選ぶ](docs/site/json_compatibility.md) | 同期・非同期共通の `json_backend` | `"auto"`（既定）、`"json"`、`"orjson"`。`db.json_backend` で選択結果を確認。 |
| [非同期の入力検証](docs/site/validation_guide.md) | 依存不足を作成時に検出 | `validator` を使う場合は `[validation]` が必要。未導入なら作成時に `ImportError`。 |
| [APSW 3.40 で変更を検知する](docs/site/operations.md) | `AttributeError` を修正 | `cache_consistency="auto"` が 3.40 でも動作。既定は `"manual"`。 |

スナップショットは v1 の即時保存で、TTL・フックを使わず、同じ接続のトランザクションを終了してから利用します。キャッシュを使う場合は従来の `batch_get()` が適しています。[変更履歴と移行時の注意](CHANGELOG.md#日本語)

### 🚀 特徴

- **dict風インターフェース**: おなじみの `db["key"] = value` 構文で操作
- **即時永続化**: 既定のモードでは書き込みをその場で SQLite に保存
- **スマートキャッシュ**: 遅延ロード（アクセス時）または一括ロード（起動時）
- **ネスト構造対応**: 30階層以上のネストしたdict/listをサポート
- **性能の調整**: WAL モード、mmap、バッチ操作を利用可能
- **セキュリティと安定性 (v1.2.0)**: SQL検証、ReDoS対策、厳格な接続管理を導入
- **設定不要**: 合理的なデフォルト設定でそのまま動作

### 📦 インストール

新しい仮想環境で、次のいずれかを実行してください。通常のインストールでは JSON や高速化用のオプション依存を追加しません。

| バージョン | インストール |
| --- | --- |
| NanaSQLite 1.8.0 | `python -m pip install "nanasqlite==1.8.0"` |
| 高速化用の依存関係を含める | `python -m pip install "nanasqlite[speed]==1.8.0"` |

ほかのオプションを追加する場合は `[speed]` の `speed` を希望のオプション名に置き換えます。`[speed]`・`[dev]`・`[all]` には `orjson` 3.13.0 が含まれます。この版には既知の OSV 勧告 4 件があります：[PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403)、[PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404)、[PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405)、[PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406)。信頼できない JSON を扱う場合は `json_backend="json"` を指定してください。標準バックエンドでは `datetime` や UUID などを保存前に変換する必要があります。違いと例は[JSON バックエンドの互換性](docs/site/json_compatibility.md)をご覧ください。

```bash
# 高速化オプション（orjson、lru-dict、nanalib）
pip install "nanasqlite[speed]"

# 暗号化機能（AES-GCM/ChaCha20/Fernet）
pip install "nanasqlite[encryption]"

# orjson・LRU・暗号化・検証・Pydantic・RE2 を一括インストール
pip install "nanasqlite[all]"

# 開発用ツール（pytest, ruff, mypy, tox等）
pip install -e ".[dev]"

# 限定的な実行可能仕様（開発専用、Python 3.10以上）
uv sync --group spec
tox -e spec
```

**JSON バックエンドの選択**　同期・非同期とも既定の `json_backend="auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。標準に固定するには `"json"`、`orjson` を必須にするには `"orjson"` を指定します。

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:", json_backend="json") as db:
    assert db.json_backend == "json"
```

`[speed]`・`[dev]`・`[all]` は引き続き `orjson` を含みます。[セキュリティ勧告と互換性ガイド](docs/site/json_compatibility.md)で利用中の版を確認し、更新時には再検証してください。

### ⚡ クイックスタート

```python
from nanasqlite import NanaSQLite

# データベースを作成または開く
db = NanaSQLite("mydata.db")

# dictのように使う
db["user"] = {"name": "Nana", "age": 20, "tags": ["admin", "active"]}
print(db["user"])  # {'name': 'Nana', 'age': 20, 'tags': ['admin', 'active']}

# データは自動的に永続化
db.close()

# 後で再度開いても、データはそのまま！
db = NanaSQLite("mydata.db")
print(db["user"]["name"])  # 'Nana'
db.close()
```

### 🔧 高度な使い方

```python
# 一括ロードで繰り返しアクセスを高速化
db = NanaSQLite("mydata.db", bulk_load=True)

# バッチ操作で高速な読み書き
db.batch_update({"k1": "v1", "k2": "v2"})
results = db.batch_get(["k1", "k2"])
db.close()

# コンテキストマネージャ対応
with NanaSQLite("mydata.db") as db:
    db["temp"] = "value"
```

v1.7.0 から、繰り返し検索する JSON フィールドに索引を作れます。以後の更新と削除は SQLite が索引に反映します。

```python
with NanaSQLite("mydata.db") as db:
    db.create_json_index("$.status")
    keys = db.find_by("$.status", "active", limit=20)
```

結果はキー順です。真偽値と数値は区別し、`None` は JSON の null とフィールド未設定の両方に一致します。真偽値や JSON の配列・オブジェクトに似た文字列を頻繁に検索する場合は、`include_type=True` で型も索引に保存できます。その分、書き込み時間と容量が増えます。v2 の保存待ちの変更を検索する場合は、先に `db.flush(wait=True, check_errors=True)` を呼びます。

### スナップショット読み取り

繰り返しの参照には `batch_get()` が便利です。価格と通貨のように値を同じ時点に揃えたいときは、`batch_get_snapshot()` を使います。複数のクエリに分かれても SQLite の読み取り時点は同じで、アプリケーションのキャッシュはそのままです。

```python
from nanasqlite import NanaSQLite

with NanaSQLite("mydata.db") as db:
    db.batch_update({"price": 120, "currency": "JPY"})
    quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
    print(quote["price"], quote["currency"])  # 120 JPY
```

`require_all=True` を指定すると欠損時に `KeyError` になります。存在だけを知りたいときは `batch_contains_snapshot(keys)` で確認できます。どちらも即時保存が必要です。非同期の例、非対応の設定、`cache_consistency="auto"` との使い分けは[スナップショット読み取り](docs/site/snapshot_reads.md)を参照してください。

### 📚 ドキュメント

- **[公式サイト ↗](https://nanasqlite.disnana.com/)** (推奨)
- [スタートアップガイド](https://nanasqlite.disnana.com/guide)
- [APIリファレンス (同期)](https://nanasqlite.disnana.com/api_sync)
- [APIリファレンス (非同期)](https://nanasqlite.disnana.com/api_async)
- [ベンチマーク履歴 📊](https://nanasqlite.disnana.com/dev/bench/)
- [変更履歴](CHANGELOG.md#日本語)
- [移行ガイド (v1.1.x から v1.2.0)](guides/MIGRATION_GUIDE.md)

### ✨ v1.5.x 新機能 (Ultimate Hooks)

**Ultimate Hooks: 柔軟なバリデーションと外部制約アーキテクチャ**
データベースの読み書き・削除をカスタムフックや組み込み制約でインターセプトできます。データの検証、一意性の保証、外部キー制約のチェック、Pydantic とのシームレスな統合などが容易に行えます。

```python
from nanasqlite import NanaSQLite
from nanasqlite.hooks import UniqueHook, CheckHook, PydanticHook
from pydantic import BaseModel

class UserConfig(BaseModel):
    version: int
    theme: str

db = NanaSQLite("config.db")
db.add_hook(UniqueHook("email"))
db.add_hook(CheckHook(lambda k, v: v.get("age", 0) >= 18, "Age must be >= 18"))
db.add_hook(PydanticHook(UserConfig))

# dict を書き込むと、自動的に検証され Pydantic モデルとして読み出せます！
db["user_conf"] = {"version": 1, "theme": "dark", "email": "test@example.com", "age": 20}
config = db["user_conf"]
print(config.theme)  # 'dark'
```

### ✨ v1.4.x 新機能 (v2 アーキテクチャ)

**v2 アーキテクチャ: ノンブロッキング・バックグラウンド永続化**
KVSの書き込みをすべて「Write-Back Cache（メモリ優先更新）」として処理し、SQLiteへの保存をバックグラウンドスレッドで非同期に行うオプションアーキテクチャを導入しました。読み込みレイテンシも引き続きゼロコストです。

```python
# v2モードを有効化（1秒ごとのバックグラウンドフラッシュ）
db = NanaSQLite("high_load.db", v2_mode=True, flush_mode="time", flush_interval=1.0)

# オプション: V2Configを使用して設定をひとまとめに（v1.4.1+）
from nanasqlite import V2Config
cfg = V2Config(flush_mode="time", flush_interval=5.0, max_dlq_size=1000, enable_metrics=True)
db = NanaSQLite("mydata.db", v2_mode=True, v2_config=cfg)

# どんなに重いI/Oが発生しても、メインスレッドは一切ブロックされません！
db["heavy_key"] = validate_and_compute_data()
```

> ⚠️ **警告**: v2モードは「単一プロセス」システム専用に設計されています。Gunicornの複数ワーカー構成などでv2モードを使用すると、複数のバックグラウンドスレッドが同時にSQLiteファイルを上書きし、致命的なデータ破損を引き起こします。
>
> 🛡️ **信頼性に関する注意**: v2モードは `atexit` を使用して終了時にデータを保存しますが、OSによる強制終了（`SIGKILL` 等）が発生した場合は永続化を保証できません。重要なデータは `db.flush(wait=True)` を明示的に呼ぶか、デフォルトの `immediate` モードでの運用を推奨します。

### v1.6 原子的更新と検証付きバックアップ

```python
# スレッド・プロセス間で原子的に更新。AsyncNanaSQLiteにも対応。
db["counter"] = 0
db.increment("counter", 1)

db["user"] = {"score": 10, "active": False}
db.increment("user", 5, field="score")
db.patch("user", {"active": True})

# 既定でv2/memory_firstのflush、DLQ検査、整合性検証、原子的置換を実行。
db.backup("snapshot.db")
```

### ✨ v1.3.x 新機能

- **キャッシュ戦略**: LRU / TTL サポート ([ドキュメント](https://nanasqlite.disnana.com/cache_strategies))
- **データ暗号化**: AES-GCM / ChaCha20 / Fernet ([ドキュメント](https://nanasqlite.disnana.com/encryption_guide))
- **永続化 TTL**: SQLite上のデータの自動消去。
- **ロックタイムアウト** (v1.3.4b1): ロックが一定時間内に取得できない場合に `NanaSQLiteLockError` を送出。マルチスレッドでのハング防止に最適。
- **バックアップ / リストア** (v1.3.4b1): APSW の SQLite バックアップ API によるオンラインバックアップと、一発でのリストアをサポート。
- **セキュリティ監査・強化** (v1.3.4): column_type ホワイトリスト検証、AEAD nonce 検証、全 dict メソッドのクローズ済みインスタンス安全性。詳細は [CHANGELOG](CHANGELOG.md) を参照。
- **セキュリティ監査・v2 バグ修正** (v1.4.0): `create_table()` カラム型SQLインジェクション修正、V2Engineコールバック順序修正、非同期子インスタンス属性継承修正、v2モード読み取りクエリバイパス修正。詳細は [CHANGELOG](CHANGELOG.md) を参照。
- **致命的バグ修正・性能向上** (v1.4.1): `upsert()` / `aupsert()` における `AttributeError` を修正。LRU/TTL キャッシュへのネガティブキャッシュ導入による性能向上。詳細は [CHANGELOG](CHANGELOG.md) を参照。
- **リファクタリング・品質向上** (v1.4.1): `V2Config` の導入による引数管理の整理と、Docker CI環境の安定化を実施。

```python
# ロックタイムアウト
db = NanaSQLite("app.db", lock_timeout=2.0)

# バックアップ
db.backup("snapshot.db")

# リストア
db.restore("snapshot.db")
```

### ✨ v1.2.0 新機能

**セキュリティ強化と厳格な接続管理:**

```python
# v1.2.0 セキュリティ機能
db = NanaSQLite("mydata.db", 
    strict_sql_validation=True,  # 未許可のSQL関数を禁止
    max_clause_length=500        # SQLの長さを制限してReDoSを防止
)

# v1.2.0 読み取り専用接続プール（非同期のみ）
async with AsyncNanaSQLite("mydata.db", read_pool_size=5) as db:
    # 明示取引の外で親の SQL 読み取りにプールを利用
    results = await asyncio.gather(
        db.query("logs", where="level=?", parameters=("ERROR",)),
        db.query("logs", where="level=?", parameters=("INFO",))
    )

# 厳格な接続管理
db.close()
# 無効化されたインスタンスへのアクセスは NanaSQLiteClosedError を送出します。
```

**[セキュリティ詳細を見る ↗](https://nanasqlite.disnana.com/best_practices#セキュリティガイドライン)**

### ✨ v1.1.0 新機能

**同一データベース内の複数テーブルを接続共有で安全に操作:**

```python
from nanasqlite import NanaSQLite

# メインテーブルインスタンスを作成
main_db = NanaSQLite("mydata.db", table="users")

# 同じ接続を共有する別のテーブルインスタンスを取得
products_db = main_db.table("products")
orders_db = main_db.table("orders")

# 各テーブルは独立したキャッシュと操作を持つ
main_db["user1"] = {"name": "Alice"}
products_db["prod1"] = {"name": "Laptop"}
```

**オプションのデータ暗号化 (v1.3.1a1+):**

```python
from nanasqlite import NanaSQLite

# 事前にインストール: pip install nanasqlite[encryption]
db = NanaSQLite("secure.db", encryption_key=b"your-32-byte-key") # デフォルトで AES-GCM

# モードを明示的に指定する場合
db_chacha = NanaSQLite("secure_cc.db", 
    encryption_key=b"your-32-byte-key", 
    encryption_mode="chacha20"
)

# SQLite内では暗号化されますが、メモリ上（キャッシュ）では平文で高速に扱えます
db["secret"] = {"password": "123"}
```

**トランザクションサポートとエラーハンドリング (v1.1.0+):**

```python
from nanasqlite import NanaSQLite, NanaSQLiteTransactionError

with db.transaction():
    db["key1"] = "value1"
    db["key2"] = "value2"
```

**[トランザクションの使い方を詳しく ↗](https://nanasqlite.disnana.com/transaction_guide)**

### ✨ v1.0.3+ レガシー機能

**Pydantic互換性と直接SQL実行:**

```python
# Pydantic互換性
db.set_model("user", User(name="Nana", age=20))

# 直接SQL実行
db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))

# 22種類のSQLiteラッパー関数 (sql_insert, sql_update, count等)
db.sql_insert("users", {"name": "Alice", "age": 25})
```

---

---

## License

MIT License - see [LICENSE](.github/LICENSE) for details.
