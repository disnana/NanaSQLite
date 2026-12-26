# クイックリファレンス

更新時の注意点と使用例は [RC2 から 1.8.0 への移行](./upgrade_1_8.md)と[変更履歴](./changelog.md)をご覧ください。

## クラス: NanaSQLite

```python
class NanaSQLite(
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
)
```

`json_backend`、`temp_store`、`ttl_scope` はキーワード専用です。下記のうち署名にない項目（`cache_consistency` など）は `**kwargs` にキーワード引数として渡します。

### コンストラクタ引数

| 引数 | 型 | デフォルト | 説明 |
|-----------|------|---------|-------------|
| `db_path` | `str` | *必須* | SQLite データベースファイルへのパス |
| `table` | `str` | `"data"` | ストレージに使用するテーブル名 |
| `json_backend` | `str` | `"auto"` | `orjson` を利用できればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を指定でき、結果は [`db.json_backend`](./json_compatibility.md) で確認できます（1.8.0）。 |
| [`temp_store`](./scale_options.md) | `str \| None` | `None` | 既定は従来どおり。主接続とプールの新規接続に `"default"`、`"file"`、`"memory"` を指定可能 |
| [`ttl_scope`](./cache_strategies.md) | `str \| None` | `None` | TTL 専用。`"cache"` または `"database"`。省略時は `cache_persistence_ttl` に従う |
| `cache_consistency` | `str` | `"manual"` | 即時保存で別接続の変更を検知するには [`"auto"`](./operations.md) を使用 |
| `bulk_load` | `bool` | `False` | 初期化時に全データをメモリにロード |
| `optimize` | `bool` | `True` | パフォーマンス最適化を適用 |
| `cache_size_mb` | `int` | `64` | SQLiteのキャッシュサイズ (MB) |
| `strict_sql_validation` | `bool` | `True` | 厳格なSQLバリデーションを有効にする (v1.2.0+) |
| `allowed_sql_functions` | `list` | `None` | 許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list` | `None` | 禁止するSQL関数のリスト |
| `max_clause_length` | `int` | `1000` | WHERE句などの最大文字数制限 |
| `cache_strategy` | `CacheType`| `UNBOUNDED` | キャッシュ戦略（`UNBOUNDED`, `LRU`, `TTL`） (v1.3.0+) |
| `cache_size` | `int` | `None` | LRU等のキャッシュ最大件数 |
| `cache_ttl` | `float`| `None` | TTLキャッシュ時の有効期限（秒） |
| `cache_persistence_ttl`| `bool` | `False` | 失効時にSQLiteからも削除するか |
| `encryption_key` | `str/bytes`| `None` | 暗号化キー。指定時に KVS の値を暗号化します (v1.3.1+) |
| `encryption_mode`| `str` | `"aes-gcm"` | `"aes-gcm"`, `"chacha20"`, `"fernet"` から選択 |
| `validator` | `Any` | `None` | validkit-pyのスキーマ。書き込み時のバリデーション用 (v1.3.4b2+) |
| `coerce` | `bool` | `False` | バリデーション後に変換済みの値で書き込むか |
| `hooks` | `list` | `None` | 読み書きをインターセプトするフック。Pydantic統合などに使用。(v1.5.0+) |
| `v2_mode` | `bool` | `False` | v2アーキテクチャ(非同期バックグラウンド書き込み)を有効にする (v1.4.0+) |
| `v2_config` | `V2Config` | `None` | v2モードの詳細設定をひとまとめにしたオブジェクト |
| `flush_mode` | `str` | `"immediate"` | v2のフラッシュモード (`immediate`, `count`, `time`, `manual`) |
| `flush_interval` | `float` | `3.0` | `time` モード時のフラッシュ間隔（秒） |
| `flush_count` | `int` | `100` | `count` モード時のフラッシュ閾値 |
| `v2_chunk_size` | `int` | `1000` | v2フラッシュ時のトランザクション最大件数 |
| `v2_max_dlq_size` | `int \| None` | `1000` | DLQ の最大保持件数。None で無制限 |
| `v2_enable_metrics` | `bool` | `False` | v2エンジンのフラッシュメトリクスを収集する |

### 1.8.0 の非同期オプション

- `read_pool_size=0` では SQL の読み取りに主接続を使います。ファイル DB の並行読み取りは[読み取りプールと復元](./async_guide.md)を参照してください。
- `max_pending_operations` に正の整数を指定します。`admission_timeout` の既定の `None` は無期限待機、正の秒数は期限付き待機、`0` は満杯時の即時拒否です。[`db.get_admission_stats()`](./scale_options.md) は `await` なしで呼びます。

### 使用例

```python
# 基本的な使用方法
db = NanaSQLite("mydata.db")

# 一括ロードを有効化
db = NanaSQLite("mydata.db", bulk_load=True)

# カスタムテーブル名の指定
db = NanaSQLite("app.db", table="users")

# キャッシュサイズの変更
db = NanaSQLite("mydata.db", cache_size_mb=128)
```

## Dictインターフェース

### `__getitem__(key: str) -> Any`

キーで値を取得します。

```python
value = db["key"]
```

**例外:** キーが存在しない場合は `KeyError`。

---

### `__setitem__(key: str, value: Any) -> None`

キーで値を設定します。SQLiteに即座に永続化されます。

```python
db["key"] = {"data": "value"}
```

**サポート型:** `str`, `int`, `float`, `bool`, `None`, `list`, `dict`

---

### `__delitem__(key: str) -> None`

キーを削除します。SQLiteから即座に削除されます。

```python
del db["key"]
```

**例外:** キーが存在しない場合は `KeyError`。

---

### `__contains__(key: str) -> bool`

キーの存在を確認します。

```python
if "key" in db:
    print("存在します！")
```

---

### `__len__() -> int`

キーの総数を取得します。

```python
count = len(db)
```

---

### `__iter__() -> Iterator[str]`

キーを反復処理します。

```python
for key in db:
    print(key)
```

## Dictメソッド

### `keys() -> list[str]`

すべてのキーを取得します。

```python
all_keys = db.keys()
# ['key1', 'key2', 'key3']
```

---

### `values() -> list[Any]`

すべての値を取得します。一括ロードがトリガーされます。

```python
all_values = db.values()
# [value1, value2, value3]
```

---

### `items() -> list[tuple[str, Any]]`

すべてのキーと値のペアを取得します。一括ロードがトリガーされます。

```python
all_items = db.items()
# [('key1', value1), ('key2', value2)]

# 標準の dict に変換する場合
data = dict(db.items())
```

---

### `get(key: str, default: Any = None) -> Any`

デフォルト値付きで値を取得します。

```python
value = db.get("key")  # 見つからない場合は None
value = db.get("key", "default")  # 見つからない場合は "default"
```

---

### `pop(key: str, *default) -> Any`

値を取得し、同時に削除します。

```python
value = db.pop("key")  # 見つからない場合は KeyError
value = db.pop("key", "default")  # 見つからない場合は "default"
```

---

### `update(mapping: dict = None, **kwargs) -> None`

複数のキーを一度に更新します。

```python
db.update({"a": 1, "b": 2})
db.update(c=3, d=4)
```

::: warning 注意
大量更新には `batch_update()` を推奨します。
:::

---

### `setdefault(key: str, default: Any = None) -> Any`

値を取得します。キーが存在しない場合はデフォルト値を設定して返します。

```python
value = db.setdefault("key", "default")
```

---

### `clear() -> None`

すべてのキーを削除します。

```python
db.clear()
assert len(db) == 0
```

## 特殊メソッド

### `load_all() -> None`

すべてのデータをSQLiteからメモリキャッシュへロードします。

```python
db.load_all()
# 通常の参照でキャッシュがヒットすればメモリから取得
```

---

### `refresh(key: str = None) -> None`

データベースの内容でキャッシュを更新します。

```python
db.refresh("key")  # 特定のキーを更新
db.refresh()       # キャッシュ全体をクリア（再読み込み待ち状態へ）
```

---

### `is_cached(key: str) -> bool`

キーがメモリキャッシュに存在するか確認します。

```python
if db.is_cached("key"):
    print("ロード済みです！")
```

---

### `flush() -> None` *(v1.4.0+)*

[v2 Feature] バックグラウンドバッファのデータを強制的にSQLiteへ書き出します。v2モードが無効な場合は何もしません。

```python
db.flush()
```


---

### `to_dict() -> dict`

データベース全体の内容を標準の Python dict として返します。

```python
data = db.to_dict()
# {'key1': value1, 'key2': value2, ...}
```

---

### `close() -> None`

データベース接続を閉じます。

```python
db.close()
```

::: warning 注意
`table()` メソッドで作成されたサブテーブルインスタンスは接続を共有しているため、最初に作成されたインスタンス（オーナー）のみが実際に接続を閉じます。
:::

---

### `table(table_name: str) -> NanaSQLite` *(v1.1.0+)*

サブテーブル用のインスタンスを取得します。接続とロックを共有します。

```python
# メインインスタンスの作成
db = NanaSQLite("app.db", table="main")

# サブテーブル用インスタンスの取得（接続を共有）
users_db = db.table("users")
config_db = db.table("config")

# 各テーブルに独立して保存
users_db["alice"] = {"name": "Alice", "age": 30}
config_db["theme"] = "dark"
```

**引数:**
- `table_name` (str): 取得するテーブル名

**戻り値:**
- `NanaSQLite`: 指定されたテーブルを操作する新しいインスタンス

**メリット:**
- **スレッドセーフ**: 複数のスレッドからの並行書き込みに対応
- **メモリ効率**: SQLiteの接続を再利用
- **キャッシュの分離**: テーブルごとに独立したメモリキャッシュを保持

## 一括操作 (Batch Operations)

### 複数キーの読み取り

| 同期 | 非同期 | 用途 |
| --- | --- | --- |
| `batch_get(keys)` | `await db.abatch_get(keys)` | キャッシュを使った繰り返しの参照 |
| `batch_get_snapshot(keys, require_all=True)` | `await db.abatch_get_snapshot(keys, require_all=True)` | 関連するキーを同時点で取得し、欠損時は `KeyError` を送出 |
| `batch_contains_snapshot(keys)` | `await db.abatch_contains_snapshot(keys)` | 値をデコードせず、キーごとに有無を真偽値で取得 |
| `iter_items(after_key=k)` | `db.aiter_items(after_key=k)` | `k` の次からキー順でキーと値を取得。非同期では `async for` を使用 |
| `iter_values(after_key=k)` | `db.aiter_values(after_key=k)` | 重複を保ったまま復号した値だけを取得 |

1.8.0 の[分割走査](./scale_options.md)ではページ間に更新が見える場合があります。[スナップショット読み取り](./snapshot_reads.md)は V1 の即時保存が対象です。既定の `require_all=False` では欠損キーを省きます。両メソッドとも `chunk_size`（1〜900、既定 900）を指定できます。

### `batch_update(mapping: dict) -> None`

V1 即時保存の単独呼び出しは 1 トランザクションで確定します。1.8.0 は `transaction()` 内で `batch_update`、`batch_update_partial`、`batch_delete` を使い、[複数テーブルのバッチを一括確定](./transaction_guide.md)できます。

バリデーターが設定されている場合、全値を事前検証し、1件でも失敗すると全件が拒否されます（アトミック動作）。

```python
db.batch_update({
    "key1": "value1",
    "key2": "value2",
    "key3": {"nested": "data"}
})
```

### `batch_update_partial(mapping: dict) -> dict[str, str]`

一括書き込み（部分成功モード）。バリデーションまたはシリアライズに失敗したキーのみを拒否し、正常なキーは保存します。

```python
failed = db.batch_update_partial({
    "key1": {"valid": "data"},
    "key2": "invalid data"
})
print(failed)  # {"key2": "Validation error: ..."}
```

**戻り値:** 拒否されたキーとエラーメッセージの辞書

---

### `batch_delete(keys: list[str]) -> None`

トランザクション内で一括削除を行います。

```python
db.batch_delete(["key1", "key2", "key3"])
```

## コンテキストマネージャ

### `__enter__() / __exit__()`

`with` 文による自動的なクリーンアップをサポートします。

```python
with NanaSQLite("mydata.db") as db:
    db["key"] = "value"
# 自動的に close() が呼ばれます
```

## パフォーマンス

### 書き込み速度

| メソッド | 速度 | 用途 |
|--------|-------|----------|
| `db[key] = value` | 高速 | 単一書き込み |
| `db.update({...})` | 高速 | 数個のキー |
| `db.batch_update({...})` | **最速** | 大量書き込み (100個〜) |

### 読み込み速度

| モード | 初期化時間 | 読み込み時間 | メモリ |
|------|-----------|-----------|--------|
| 遅延ロード (デフォルト) | **高速** | 低速 (初回のみ) | 低 |
| 一括ロード (Bulk) | 低速 | **高速** | 高 |

### 推奨事項

1. 頻繁に多くのキーを読み込む場合は `bulk_load=True` を使用する
2. 一括書き込みには `batch_update()` を使用する
3. 最善のパフォーマンスのために `optimize=True` (デフォルト) を維持する
4. 大規模なデータベースでは `cache_size_mb` を増やす
