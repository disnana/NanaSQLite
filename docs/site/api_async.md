---
outline: [2, 3]
---

# 非同期 API リファレンス

AsyncNanaSQLiteクラスの非同期メソッド一覧です。

## AsyncNanaSQLite

```python
class AsyncNanaSQLite(db_path: str, table: str = 'data', bulk_load: bool = False, optimize: bool = True, cache_size_mb: int = 64, max_workers: int = 5, strict_sql_validation: bool = True, validator: Any | None = None, coerce: bool = False, v2_mode: bool = False, v2_config: V2Config | None = None, *, json_backend: Literal['auto', 'json', 'orjson'] = 'auto', temp_store: Literal['default', 'file', 'memory'] | None = None, **kwargs: Any) -> None
```

AsyncNanaSQLiteインターフェースを初期化します。

`json_backend` と `temp_store` はキーワード専用です。`ttl_scope` や `cache_strategy` などのキャッシュ設定は `**kwargs` で受け取ります。

**パラメータ:**

- `db_path` (str): SQLiteデータベースファイルのパス。
- `table` (str, 任意): ストレージに使用するテーブル名。デフォルトは `"data"`。
- `json_backend`（キーワード専用、1.8.0rc2）— 既定の `"auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を明示できます。
- [1.8.0rc3 の `temp_store`](/scale_options.md) は `"default"`（SQLite のビルド時の既定）、`"file"`、`"memory"` を指定できます。既定の `None` は主接続で `optimize=True` なら MEMORY、`False` なら設定を変更しません。非同期の読み取りプールでは `None` の場合に常に MEMORY、明示時には主接続と同じ値を使います。復元時も新しい接続に適用します。未知の値は `NanaSQLiteValidationError` になります。
- `cache_strategy` は `"unbounded"`（既定）、`"lru"`、`"ttl"` から選びます。`cache_size` はキャッシュの件数、`cache_ttl` は TTL の秒数です。
- `ttl_scope` は `cache_strategy="ttl", cache_ttl=60` などで使います。`"cache"` はキャッシュだけを失効させます。`"database"` は期限切れを検出した時に保存行が変わっていないかを確認し、削除を試みます。欠損の記録、容量による追い出し、キャッシュのクリアでは保存行を削除しません。
- `ttl_scope=None`（既定）は従来の `cache_persistence_ttl` に従います。`False`（既定）は `"cache"`、`True` は `"database"` と同じです。両指定の矛盾、未知の値、TTL 以外での明示指定は `NanaSQLiteValidationError` になります。
- 期限はメモリ上にのみ存在します。再起動や別接続の更新によって削除を見送る場合があります。SQLite に変更が記録されない同一内容の再保存は検出できないことがあります。期限を厳守するには SQL 表に期限を保存し、取得・削除の両方で照合してください。
- `max_workers` (int, 任意): スレッドプールの最大スレッド数。デフォルトは `5`。
- `max_pending_operations` に正の整数を指定すると、親子で共有する投入済みの実行待ち・実行中の件数を制限します。既定の `None` は無制限です。
- `admission_timeout` は受付枠の待機や取引開始・復元前の先行処理待ちを制限します。既定の `None` は無期限です。それ以外の指定には `max_pending_operations` が必要です。正の有限秒数を指定できます。RC3 では `0` を指定すると満杯時に即座に `asyncio.TimeoutError` が発生します。SQL の実行時間は制限しません。
- `read_pool_size` の既定は `0`（無効）です。正の値はファイル DB 専用です。RC3 ではメモリ DB や空パスと正のプールサイズを組み合わせると作成時に `ValueError` が発生します。
  - 明示取引の外で親が呼ぶ `fetch_one`、`fetch_all`、`query`、`query_with_pagination` だけがプールを使います。子テーブル、取引内の SQL、スナップショット読み取りは主接続を使い、`aget` はキャッシュか主接続を使います。
- `lock_timeout` (float | None, 任意): 内部ロック取得の最大待機秒数。指定時間内にロックを取得できない場合は `NanaSQLiteLockError` を送出します。`None`（デフォルト）は無制限待機。サブテーブルは親の設定を継承します。
- `strict_sql_validation` など: `NanaSQLite` と同じセキュリティパラメータ。
- `validator` (dict | Schema | None, 任意): validkit-py のバリデーションスキーマ。`NanaSQLite` の `validator` と同じ動作をします。書き込み時にスキーマ検証を行い、違反時は `NanaSQLiteValidationError` を送出します。使用には `pip install nanasqlite[validation]` が必要です。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、validkit-py の変換済みの値をDBに保存します。**注意**: スキーマの各フィールドバリデーターに `.coerce()` が必要です（例: `v.int().coerce()`）。`validator` が設定されている場合のみ有効。デフォルトは `False`。(v1.3.4b2以降)

---

## コンストラクタ

### `json_backend`

```python
db.json_backend
```

**読み取り専用（1.8.0rc2）**。選択された `"json"` または `"orjson"` を返します。`table()` で作った子テーブルも親の選択を継承します。`HAS_ORJSON` はインポート可否だけを示します。作成時に指定した `"orjson"` を利用できない場合は `ImportError`、無効な指定なら `NanaSQLiteValidationError` が発生します。標準の `json` の使用例とセキュリティ勧告は [JSON バックエンドの選択](/json_compatibility.md)を参照してください。

---

## コアメソッド

### `get_admission_stats`

```python
def get_admission_stats() -> dict[str, int | float | None]
```

[1.8.0rc3 で追加](/scale_options.md)。親子で共有する実行枠の統計を、所有イベントループから `await` なしで取得します。戻り値は辞書のコピーです。

- `max_pending_operations` と `admission_timeout` は設定値、`waiting` は枠待ち、`active` は投入済みで未完了の現在数です。
- `admitted` は投入累計、`timed_out` は受付枠の期限切れ累計です。即時拒否を含み、取引開始・復元前の先行処理待ちは除きます。
- `cancelled_waiting` と `cancelled_active` は受付待ち中・投入後の呼び出し元のキャンセル累計です。投入後は処理が続く場合があります。

取引や復元を含め、ワーカーに渡す仕事を一つずつ数えます。初期化、終了、キャッシュだけの読み取りは除きます。


---

### `close`

```python
async def close() -> None
```




---

### `table`

```python
async def table(table_name: str, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis, *, ttl_scope: Literal['cache', 'database'] | None = None) -> AsyncNanaSQLite
```

サブテーブル用の新しい `AsyncNanaSQLite` インスタンスを非同期に作成します。
スレッドプールと接続は親と共有されます。

**パラメータ:**
- `table_name` (str): サブテーブルの名前。
- `ttl_scope` はキーワード専用で、省略時は親の設定を継承します。TTL を使う親で `await db.table("events", ttl_scope="cache")` とすると子の保存行を保持します。`"database"` では期限切れ時に保存行の削除も試みます。TTL 以外での指定は `NanaSQLiteValidationError` になります。
- `validator` (dict | Schema | None, 任意): このサブテーブル用の validkit-py スキーマ。省略時は親インスタンスのスキーマを自動継承。`None` を明示すると無効化。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、このサブテーブルで自動変換を有効にします。省略時は親インスタンスの設定を引き継ぎます。(v1.3.4b2以降)
- `warn_duplicate_table_instance` (bool | None, 任意): 同じDB・同じテーブルを指す生存中の `table()` インスタンスがある場合に警告します。意図的な場合は `False` を渡します。(v1.5.8以降)

**キャッシュ整合性の注意:** 同じサブテーブルに対する複数の生存中インスタンスは独立したキャッシュを持つため、古い値を観測する可能性があります。可能な限り1つのテーブルインスタンスを再利用してください。


---

## 辞書インターフェース

### `get`

```python
async def get(key: str, default: Any = None) -> Any
```

非同期でキーの値を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `default` |  | キーが存在しない場合のデフォルト値 |

#### 戻り値

キーの値（存在しない場合はdefault）

::: tip 使用例
```python
    user = await db.aget("user")
    config = await db.aget("config", {})
```
:::


---

### `keys`

```python
async def keys() -> list[str]
```

非同期で全キーを取得

#### 戻り値

**Type:** `list[str]`

全キーのリスト

::: tip 使用例
```python
    keys = await db.akeys()
```
:::


---

### `values`

```python
async def values() -> list[Any]
```

全件の値をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `values` でも呼べます。


---

### `items`

```python
async def items() -> list[tuple[str, Any]]
```

全件のキーと値の組をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `items` でも呼べます。


---

### `to_dict`

```python
async def to_dict() -> dict
```

非同期で全データをPython dictとして取得

#### 戻り値

**Type:** `dict`

全データを含むdict

::: tip 使用例
```python
    data = await db.to_dict()
```
:::


---

### `copy`

```python
async def copy() -> dict
```

非同期で浅いコピーを作成

#### 戻り値

**Type:** `dict`

全データのコピー

::: tip 使用例
```python
    data_copy = await db.copy()
```
:::


---

### `clear_cache`

```python
async def clear_cache() -> None
```

aclear_cache のエイリアス


---

## データ管理

### `aiter_items`

```python
async def aiter_items(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[tuple[str, Any]]
```

キーと値をキー昇順でページごとに読み取ります。値を復号し、`after_read` を適用します。キャッシュには登録しません。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

1.8.0rc3 では `after_key` に最後に処理したキーを渡すと、その次から再開できます。既定の `None` は先頭です。 `iter_items` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。


---

### `iter_items`

```python
async def iter_items(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[tuple[str, Any]]
```

キーと値をキー昇順でページごとに読み取ります。値を復号し、`after_read` を適用します。キャッシュには登録しません。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

1.8.0rc3 では `after_key` に最後に処理したキーを渡すと、その次から再開できます。既定の `None` は先頭です。 `iter_items` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。


---

### `aiter_values`

```python
async def aiter_values(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[Any]
```

[1.8.0rc3 で追加](/scale_options.md)。ページ単位で読み込み、復号と `after_read` を適用した値をキー昇順で一つずつ返します。重複も保持します。キャッシュに追加しません。`after_key` は境界のキーを含みません。再開位置を記録するときは `aiter_items` を使います。V2 では開始時に書き戻します。ページの間に変更が見える場合があります。 `iter_values` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。


---

### `iter_values`

```python
async def iter_values(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[Any]
```

[1.8.0rc3 で追加](/scale_options.md)。ページ単位で読み込み、復号と `after_read` を適用した値をキー昇順で一つずつ返します。重複も保持します。キャッシュに追加しません。`after_key` は境界のキーを含みません。再開位置を記録するときは `aiter_items` を使います。V2 では開始時に書き戻します。ページの間に変更が見える場合があります。 `iter_values` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。


---

### `aiter_keys`

```python
async def aiter_keys(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[str]
```

保存済みのキーを昇順で返します。`batch_size` は正の整数です。再開するには最後に処理したキーを `after_key` に渡します。そのキーは含みません。値の取得・復号、読み取りフック、キャッシュ登録を省きます。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。 `aiter_keys` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。

```python
async for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```


---

### `iter_keys`

```python
async def iter_keys(batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[str]
```

保存済みのキーを昇順で返します。`batch_size` は正の整数です。再開するには最後に処理したキーを `after_key` に渡します。そのキーは含みません。値の取得・復号、読み取りフック、キャッシュ登録を省きます。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。 `aiter_keys` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。

```python
async for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```


---

### `aflush`

```python
async def aflush(wait: bool = False, *, check_errors: bool = False) -> None
```

[v2 Feature] 非同期でv2エンジンのバックグラウンドバッファとキューをSQLiteに明示的にフラッシュする。
v2_modeがFalseの場合は何もしない。

::: tip 使用例
```python
    await db.aflush(wait=True)
```
:::


---

### `flush`

```python
async def flush(wait: bool = False, *, check_errors: bool = False) -> None
```

[v2 Feature] 非同期でv2エンジンのバックグラウンドバッファとキューをSQLiteに明示的にフラッシュする。
v2_modeがFalseの場合は何もしない。

::: tip 使用例
```python
    await db.aflush(wait=True)
```
:::


---

### `aget_dlq`

```python
async def aget_dlq() -> list[dict[str, Any]]
```

[v2 Feature] 非同期でデッドレターキュー（DLQ）の内容を取得します。
v2モードが無効な場合は空のリストを返します。

::: tip 使用例
```python
    failed = await db.aget_dlq()
```
:::


---

### `get_dlq`

```python
async def get_dlq() -> list[dict[str, Any]]
```

[v2 Feature] 非同期でデッドレターキュー（DLQ）の内容を取得します。
v2モードが無効な場合は空のリストを返します。

::: tip 使用例
```python
    failed = await db.aget_dlq()
```
:::


---

### `aretry_dlq`

```python
async def aretry_dlq() -> None
```

[v2 Feature] 非同期でDLQ内の全アイテムを再試行キューに戻します。
v2モードが無効な場合は何もしません。

::: tip 使用例
```python
    await db.aretry_dlq()
```
:::


---

### `retry_dlq`

```python
async def retry_dlq() -> None
```

[v2 Feature] 非同期でDLQ内の全アイテムを再試行キューに戻します。
v2モードが無効な場合は何もしません。

::: tip 使用例
```python
    await db.aretry_dlq()
```
:::


---

### `aclear_dlq`

```python
async def aclear_dlq() -> None
```

[v2 Feature] 非同期でDLQの内容をクリアします。
v2モードが無効な場合は何もしません。

::: tip 使用例
```python
    await db.aclear_dlq()
```
:::


---

### `clear_dlq`

```python
async def clear_dlq() -> None
```

[v2 Feature] 非同期でDLQの内容をクリアします。
v2モードが無効な場合は何もしません。

::: tip 使用例
```python
    await db.aclear_dlq()
```
:::


---

### `aget_v2_metrics`

```python
async def aget_v2_metrics() -> dict[str, Any]
```

[v2 Feature] 非同期でメトリクス情報を取得します( v2_enable_metrics=True 時のみ有効)。
v2モード自体またはメトリクスが無効な場合は空の辞書を返します。

::: tip 使用例
```python
    metrics = await db.aget_v2_metrics()
    print(metrics["flush_count"])
```
:::


---

### `get_v2_metrics`

```python
async def get_v2_metrics() -> dict[str, Any]
```

[v2 Feature] 非同期でメトリクス情報を取得します( v2_enable_metrics=True 時のみ有効)。
v2モード自体またはメトリクスが無効な場合は空の辞書を返します。

::: tip 使用例
```python
    metrics = await db.aget_v2_metrics()
    print(metrics["flush_count"])
```
:::


---

### `load_all`

```python
async def load_all() -> None
```

非同期で全データを一括ロード

::: tip 使用例
```python
    await db.load_all()
```
:::


---

### `refresh`

```python
async def refresh(key: str | None = None) -> None
```

非同期でキャッシュを更新

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str \| None` | 更新するキー（Noneの場合は全キャッシュ） |

::: tip 使用例
```python
    await db.refresh("user")
    await db.refresh()  # 全キャッシュ更新
```
:::


---

### `is_cached`

```python
async def is_cached(key: str) -> bool
```

非同期でキーがキャッシュ済みか確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 確認するキー |

#### 戻り値

**Type:** `bool`

キャッシュ済みの場合True

::: tip 使用例
```python
    cached = await db.is_cached("user")
```
:::


---

### `aget_cache_stats`

```python
async def aget_cache_stats() -> dict[str, Any]
```

このインスタンスで現在有効なキャッシュの件数を返します。キーや値、累積ヒット率は含みません。SQLite の保存行を読み込まず、キャッシュ内容や LRU 順も変えません。TTL と LRU では件数に比例した走査が発生する場合があります。 初回呼び出しでは通常の初期化が行われます。

- `strategy` は `"unbounded"`、`"lru"`、`"ttl"` のいずれかで、`capacity` は設定した件数上限です。上限未指定は `None` です。
- `entries` は、`None` を含む保存値の件数 `positive_entries` と、欠損を記憶した件数 `negative_entries` の合計です。期限切れは除きます。`"unbounded"` に `cache_size` を設定した場合、欠損の記録には別の上限があります。
- `ttl_seconds` は秒数、`ttl_scope` は `"cache"` または `"database"` です。TTL 以外では両方 `None` です。

非同期版は `aget_cache_stats` でも呼び出せます。


---

### `get_cache_stats`

```python
async def get_cache_stats() -> dict[str, Any]
```

このインスタンスで現在有効なキャッシュの件数を返します。キーや値、累積ヒット率は含みません。SQLite の保存行を読み込まず、キャッシュ内容や LRU 順も変えません。TTL と LRU では件数に比例した走査が発生する場合があります。 初回呼び出しでは通常の初期化が行われます。

- `strategy` は `"unbounded"`、`"lru"`、`"ttl"` のいずれかで、`capacity` は設定した件数上限です。上限未指定は `None` です。
- `entries` は、`None` を含む保存値の件数 `positive_entries` と、欠損を記憶した件数 `negative_entries` の合計です。期限切れは除きます。`"unbounded"` に `cache_size` を設定した場合、欠損の記録には別の上限があります。
- `ttl_seconds` は秒数、`ttl_scope` は `"cache"` または `"database"` です。TTL 以外では両方 `None` です。

非同期版は `aget_cache_stats` でも呼び出せます。


---

### `batch_update`

```python
async def batch_update(mapping: dict[str, Any]) -> None
```

全件を検証・変換した後、V1 では一つの取引で保存します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、親子の変更を外側の取引で確定できます。RC2 では明示取引の外で呼びます。V2 と `memory_first` では一括で書き戻しを受け付けますが、ディスクへの保存は複数回のコミットに分かれたり、失敗したりすることがあります。`await db.flush(wait=True, check_errors=True)` で結果を確認します。

非同期版は `abatch_update` でも呼び出せます。


---

### `batch_update_partial`

```python
async def batch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

検証やシリアライズに失敗したキーを除外し、受け付けた分を一括処理します。拒否したキーと理由の辞書を返します。V2 の書き戻し結果は別途 `flush` で確認します。

[1.8.0rc3 の V1](/scale_options.md) では `transaction()` 内でも採用分をセーブポイントで処理します。拒否だけでは外側の取引は取り消されません。RC2 では明示取引の外で呼びます。

TTL なしで組み込みの `UniqueHook("email", use_index=True)` だけを使う場合、新規の文字列キーに文字列の `email` を含む辞書を複数登録すると、既存値を一度集計して重複検査に再利用できます。先に受け付けた値が優先されます。既存キーの更新や型が混在する場合は通常の検査を使います。別接続も含めて一意性を保証するには SQL の `UNIQUE` 制約を使います。

非同期版は `abatch_update_partial` でも呼び出せます。


---

### `aincrement`

```python
async def aincrement(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```




---

### `increment`

```python
async def increment(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```




---

### `apatch`

```python
async def apatch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```




---

### `patch`

```python
async def patch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```




---

### `batch_delete`

```python
async def batch_delete(keys: list[str]) -> None
```

V1 の単独呼び出しでは確定後にキャッシュへ反映します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、外側の取引で確定します。RC2 では明示取引の外で呼びます。V2 では削除の書き戻しを予約します。

非同期版は `abatch_delete` でも呼び出せます。


---

### `get_fresh`

```python
async def get_fresh(key: str, default: Any = None) -> Any
```

非同期でDBから直接読み込み、キャッシュを更新

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `default` |  | キーが存在しない場合のデフォルト値 |

#### 戻り値

DBから取得した最新の値

::: tip 使用例
```python
    value = await db.get_fresh("key")
```
:::


---

### `abatch_get`

```python
async def abatch_get(keys: list[str]) -> dict[str, Any]
```

キャッシュを優先し、不足分をまとめて取得します。1 回の呼び出しでも異なる時点の値が混ざる場合があります。


---

### `abatch_get_snapshot`

```python
async def abatch_get_snapshot(keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2（リリース候補）**。SQL が複数に分かれても、最初の読み取り時点の値を返します。アプリケーションのキャッシュは参照も更新もしません。結果の辞書には存在するキーだけが 1 回ずつ入ります。キーの順序は保証されません。保存した JSON の `null` は `None` になります。`require_all=True` を指定すると、入力順で最初の欠損キーに対して `KeyError` が発生します。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。


---

### `abatch_contains_snapshot`

```python
async def abatch_contains_snapshot(keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2（リリース候補）**。値のデコードとキャッシュ操作を省き、同じ読み取り時点でのキーの有無を返します。重複は 1 件にまとまり、キーの順序は保証されません。保存した `None` は `True`、欠損は `False` です。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
flags = await db.abatch_contains_snapshot(["tax", "discount"])
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。


---

### `acount_present`

```python
async def acount_present(keys: list[str], *, chunk_size: int = 900) -> int
```

同じ読み取り時点で、保存済みのキーに一致する異なる入力文字列の数を返します。空なら 0、重複は 1 回、保存済み `None` も 1 件です。`NOCASE` で `"Alice"` と `"alice"` が同じ行に一致すると 2 件です。`chunk_size` は 1〜900 の整数で、接続の変数上限に合わせて縮小します。値のデコード、結果辞書の作成、キャッシュ更新を省きます。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
present = await db.count_present(["job:01", "job:01", "job:02"])
```

非同期版は `acount_present` でも呼び出せます。


---

### `count_present`

```python
async def count_present(keys: list[str], *, chunk_size: int = 900) -> int
```

同じ読み取り時点で、保存済みのキーに一致する異なる入力文字列の数を返します。空なら 0、重複は 1 回、保存済み `None` も 1 件です。`NOCASE` で `"Alice"` と `"alice"` が同じ行に一致すると 2 件です。`chunk_size` は 1〜900 の整数で、接続の変数上限に合わせて縮小します。値のデコード、結果辞書の作成、キャッシュ更新を省きます。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
present = await db.count_present(["job:01", "job:01", "job:02"])
```

非同期版は `acount_present` でも呼び出せます。


---

### `aput_if_absent`

```python
async def aput_if_absent(key: str, value: Any) -> bool
```

キーがなければ SQLite で原子的に挿入して `True` を返します。既存キーには `False` を返し、保存済みの `None` も保持します。候補値は衝突時も事前にシリアライズします。キー以外の制約違反はエラーです。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。 投入後にキャンセルしても書き込みが完了する場合があるため、再送前に結果を確認してください。

```python
created = await db.put_if_absent("job:01", {"state": "ready"})
```

非同期版は `aput_if_absent` でも呼び出せます。


---

### `put_if_absent`

```python
async def put_if_absent(key: str, value: Any) -> bool
```

キーがなければ SQLite で原子的に挿入して `True` を返します。既存キーには `False` を返し、保存済みの `None` も保持します。候補値は衝突時も事前にシリアライズします。キー以外の制約違反はエラーです。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。 投入後にキャンセルしても書き込みが完了する場合があるため、再送前に結果を確認してください。

```python
created = await db.put_if_absent("job:01", {"state": "ready"})
```

非同期版は `aput_if_absent` でも呼び出せます。


---

### `afind_items_by`

```python
async def afind_items_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

平文 JSON の条件判定と文書取得を 1 回の SELECT で行い、キーと値の組をキー昇順で返します。キーだけなら `find_by` を使います。暗号化 DB では `NanaSQLiteDatabaseError` になります。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
page = await db.find_items_by("$.state", "ready", limit=25)
if page:
    more = await db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```

非同期版は `afind_items_by` でも呼び出せます。


---

### `find_items_by`

```python
async def find_items_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

平文 JSON の条件判定と文書取得を 1 回の SELECT で行い、キーと値の組をキー昇順で返します。キーだけなら `find_by` を使います。暗号化 DB では `NanaSQLiteDatabaseError` になります。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
page = await db.find_items_by("$.state", "ready", limit=25)
if page:
    more = await db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```

非同期版は `afind_items_by` でも呼び出せます。


---

## トランザクション制御

### `begin_transaction`

```python
async def begin_transaction() -> None
```

非同期でトランザクションを開始
開始したタスクだけが、この接続の親子テーブルを利用できます。

::: tip 使用例
```python
    await db.begin_transaction()
    try:
        await db.sql_insert("users", {"name": "Alice"})
        await db.sql_insert("users", {"name": "Bob"})
        await db.commit()
    except:
        await db.rollback()
```
:::


---

### `commit`

```python
async def commit() -> None
```

非同期でトランザクションをコミット
キャンセル時もコミット済みの場合があります。再試行前に結果を確認してください。

::: tip 使用例
```python
    await db.commit()
```
:::


---

### `rollback`

```python
async def rollback() -> None
```

非同期でトランザクションをロールバック
手動で開始したタスクが終了した場合は、開始元で別タスクから取り消せます。

::: tip 使用例
```python
    await db.rollback()
```
:::


---

### `in_transaction`

```python
async def in_transaction() -> bool
```

非同期でトランザクション状態を確認

#### 戻り値

**Type:** `bool`

bool: トランザクション中の場合True

::: tip 使用例
```python
    status = await db.in_transaction()
    print(f"In transaction: {status}")
```
:::


---

### `transaction`

```python
def transaction()
```

非同期トランザクションのコンテキストマネージャ
親子の読み書きは同じタスクで直接 await してください。別タスクには
NanaSQLiteTransactionError を返します。取消処理は受付期限に制限されません。

::: tip 使用例
```python
    async with db.transaction():
        await db.sql_insert("users", {"name": "Alice"})
        await db.sql_insert("users", {"name": "Bob"})
        # 自動的にコミット、例外時はロールバック
```
:::


---

## SQLラッパー (CRUD)

### `sql_insert`

```python
async def sql_insert(table_name: str, data: dict) -> int
```

非同期でdictから直接INSERT

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `data` | `dict` | カラム名と値のdict |

#### 戻り値

**Type:** `int`

挿入されたROWID

::: tip 使用例
```python
    rowid = await db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `sql_update`

```python
async def sql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

非同期でdictとwhere条件でUPDATE

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `data` | `dict` | 更新するカラム名と値のdict |
| `where` | `str` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |

#### 戻り値

**Type:** `int`

更新された行数

::: tip 使用例
```python
    count = await db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `sql_delete`

```python
async def sql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

非同期でwhere条件でDELETE

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `where` | `str` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |

#### 戻り値

**Type:** `int`

削除された行数

::: tip 使用例
```python
    count = await db.sql_delete("users", "age < ?", (18,))
```
:::


---

### `upsert`

```python
async def upsert(table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

既存の SQL 表名と列の辞書を渡すと、`conflict_columns` 指定時には対象の一意制約に対して他の列を更新します。更新列がなければ衝突時は `DO NOTHING` です。指定を省略すると `INSERT OR REPLACE` を使うため、既存行が置き換わり ROWID が変わる場合があります。

挿入・更新した行の ROWID（AFTER トリガー実行前）を返します。`DO NOTHING` では 0、`WITHOUT ROWID` など行 ID を参照できない表では `None` です。既存の表名と辞書の組に該当しない 2 引数の呼び出しは、値が `None` 以外なら KV 保存になり `None` を返します。KV に明示的に保存するには `await db.aset(key, value)` を使います。

```python
await db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = await db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```

非同期版は `aupsert` でも呼び出せます。


---

## クエリ

### `query`

```python
async def query(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

非同期でSELECTクエリを実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `columns` | `list[str] \| None` | 取得するカラムのリスト |
| `where` | `str \| None` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |
| `order_by` | `str \| None` | ORDER BY句 |
| `limit` | `int \| None` | LIMIT句 |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `list[dict]`

結果のリスト（各行はdict）

::: tip 使用例
```python
    results = await db.query(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10
    )
```
:::


---

### `query_with_pagination`

```python
async def query_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

非同期で拡張されたクエリを実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `columns` | `list[str] \| None` | 取得するカラム |
| `where` | `str \| None` | WHERE句 |
| `parameters` | `tuple \| None` | パラメータ |
| `order_by` | `str \| None` | ORDER BY句 |
| `limit` | `int \| None` | LIMIT句 |
| `offset` | `int \| None` | OFFSET句 |
| `group_by` | `str \| None` | GROUP BY句 |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `list[dict]`

結果のリスト（各行はdict）

::: tip 使用例
```python
    results = await db.query_with_pagination(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10,
        offset=0
    )
```
:::


---

### `count`

```python
async def count(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

非同期でレコード数を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `where` | `str \| None` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `int`

レコード数

::: tip 使用例
```python
    count = await db.count("users", "age < ?", (18,))
```
:::


---

## 直接SQL実行

### `execute`

```python
async def execute(sql: str, parameters: tuple | None = None) -> Any
```

非同期でSQLを直接実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

APSWのCursorオブジェクト

::: tip 使用例
```python
    cursor = await db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `execute_many`

```python
async def execute_many(sql: str, parameters_list: list[tuple]) -> None
```

非同期でSQLを複数のパラメータで一括実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters_list` | `list[tuple]` | パラメータのリスト |

::: tip 使用例
```python
    await db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `fetch_one`

```python
async def fetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

非同期でSQLを実行して1行取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

**Type:** `tuple | None`

1行の結果（tuple）

::: tip 使用例
```python
    row = await db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
```
:::


---

### `fetch_all`

```python
async def fetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

非同期でSQLを実行して全行取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

**Type:** `list[tuple]`

全行の結果（tupleのリスト）

::: tip 使用例
```python
    rows = await db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

## スキーマ管理

### `create_table`

```python
async def create_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

非同期でテーブルを作成

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `columns` | `dict` | カラム定義のdict |
| `if_not_exists` | `bool` | Trueの場合、存在しない場合のみ作成 |
| `primary_key` | `str \| None` | プライマリキーのカラム名 |

::: tip 使用例
```python
    await db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE"
    })
```
:::


---

### `create_index`

```python
async def create_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

非同期でインデックスを作成

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `index_name` | `str` | インデックス名 |
| `table_name` | `str` | テーブル名 |
| `columns` | `list[str]` | インデックスを作成するカラムのリスト |
| `unique` | `bool` | Trueの場合、ユニークインデックスを作成 |
| `if_not_exists` | `bool` | Trueの場合、存在しない場合のみ作成 |

::: tip 使用例
```python
    await db.create_index("idx_users_email", "users", ["email"], unique=True)
```
:::


---

### `table_exists`

```python
async def table_exists(table_name: str) -> bool
```

非同期でテーブルの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |

#### 戻り値

**Type:** `bool`

存在する場合True

::: tip 使用例
```python
    exists = await db.table_exists("users")
```
:::


---

### `list_tables`

```python
async def list_tables() -> list[str]
```

非同期でデータベース内の全テーブル一覧を取得

#### 戻り値

**Type:** `list[str]`

テーブル名のリスト

::: tip 使用例
```python
    tables = await db.list_tables()
```
:::


---

### `drop_table`

```python
async def drop_table(table_name: str, if_exists: bool = True) -> None
```

非同期でテーブルを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `if_exists` | `bool` | Trueの場合、存在する場合のみ削除 |

::: tip 使用例
```python
    await db.drop_table("old_table")
```
:::


---

### `drop_index`

```python
async def drop_index(index_name: str, if_exists: bool = True) -> None
```

非同期でインデックスを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `index_name` | `str` | インデックス名 |
| `if_exists` | `bool` | Trueの場合、存在する場合のみ削除 |

::: tip 使用例
```python
    await db.drop_index("idx_users_email")
```
:::


---

## ユーティリティ関数

### `vacuum`

```python
async def vacuum() -> None
```

非同期でデータベースを最適化（VACUUM実行）

::: tip 使用例
```python
    await db.vacuum()
```
:::


---

## Pydantic サポート

### `set_model`

```python
async def set_model(key: str, model: Any) -> None
```

非同期でPydanticモデルを保存

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 保存するキー |
| `model` |  | Pydanticモデルのインスタンス |

::: tip 使用例
```python
    from pydantic import BaseModel
    class User(BaseModel):
        name: str
        age: int
    user = User(name="Nana", age=20)
    await db.set_model("user", user)
```
:::


---

### `get_model`

```python
async def get_model(key: str, model_class: type = None) -> Any
```

非同期でPydanticモデルを取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `model_class` | `type` | Pydanticモデルのクラス |

#### 戻り値

Pydanticモデルのインスタンス

::: tip 使用例
```python
    user = await db.get_model("user", User)
```
:::


---

## その他のメソッド

### `add_hook`

```python
async def add_hook(hook: NanaHook) -> None
```

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `hook` | `NanaHook` | Any object implementing the NanaHook protocol. |



---

### `aget_status`

```python
async def aget_status() -> dict[str, Any]
```




---

### `aget_dlq_summary`

```python
async def aget_dlq_summary() -> list[dict[str, Any]]
```




---

### `aget`

```python
async def aget(key: str, default: Any = None) -> Any
```

非同期でキーの値を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `default` |  | キーが存在しない場合のデフォルト値 |

#### 戻り値

キーの値（存在しない場合はdefault）

::: tip 使用例
```python
    user = await db.aget("user")
    config = await db.aget("config", {})
```
:::


---

### `aset`

```python
async def aset(key: str, value: Any) -> None
```

非同期でキーに値を設定

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 設定するキー |
| `value` |  | 設定する値 |

::: tip 使用例
```python
    await db.aset("user", {"name": "Nana", "age": 20})
```
:::


---

### `adelete`

```python
async def adelete(key: str) -> None
```

非同期でキーを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 削除するキー |

::: warning 例外
- KeyError: キーが存在しない場合
:::

::: tip 使用例
```python
    await db.adelete("old_data")
```
:::


---

### `acontains`

```python
async def acontains(key: str) -> bool
```

非同期でキーの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 確認するキー |

#### 戻り値

**Type:** `bool`

キーが存在する場合True

::: tip 使用例
```python
    if await db.acontains("user"):
        print("User exists")
```
:::


---

### `contains`

```python
async def contains(key: str) -> bool
```

非同期でキーの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 確認するキー |

#### 戻り値

**Type:** `bool`

キーが存在する場合True

::: tip 使用例
```python
    if await db.acontains("user"):
        print("User exists")
```
:::


---

### `alen`

```python
async def alen() -> int
```

非同期でデータベースの件数を取得

#### 戻り値

**Type:** `int`

データベース内のキーの数

::: tip 使用例
```python
    count = await db.alen()
```
:::


---

### `akeys`

```python
async def akeys() -> list[str]
```

非同期で全キーを取得

#### 戻り値

**Type:** `list[str]`

全キーのリスト

::: tip 使用例
```python
    keys = await db.akeys()
```
:::


---

### `avalues`

```python
async def avalues() -> list[Any]
```

全件の値をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `values` でも呼べます。


---

### `aitems`

```python
async def aitems() -> list[tuple[str, Any]]
```

全件のキーと値の組をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `items` でも呼べます。


---

### `apop`

```python
async def apop(key: str, *args) -> Any
```

非同期でキーを削除して値を返す

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 削除するキー *args: デフォルト値（オプション） |

#### 戻り値

削除されたキーの値

::: tip 使用例
```python
    value = await db.apop("temp_data")
    value = await db.apop("maybe_missing", "default")
```
:::


---

### `aupdate`

```python
async def aupdate(mapping: dict | None = None, **kwargs) -> None
```

非同期で複数のキーを更新

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `mapping` | `dict \| None` | 更新するキーと値のdict **kwargs: キーワード引数として渡す更新 |

::: tip 使用例
```python
    await db.aupdate({"key1": "value1", "key2": "value2"})
    await db.aupdate(key3="value3", key4="value4")
```
:::


---

### `aclear`

```python
async def aclear() -> None
```

非同期で全データを削除

::: tip 使用例
```python
    await db.aclear()
```
:::


---

### `asetdefault`

```python
async def asetdefault(key: str, default: Any = None) -> Any
```

非同期でキーが存在しない場合のみ値を設定

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | キー |
| `default` |  | デフォルト値 |

#### 戻り値

キーの値（既存または新規設定した値）

::: tip 使用例
```python
    value = await db.asetdefault("config", {})
```
:::


---

### `aload_all`

```python
async def aload_all() -> None
```

非同期で全データを一括ロード

::: tip 使用例
```python
    await db.load_all()
```
:::


---

### `arefresh`

```python
async def arefresh(key: str | None = None) -> None
```

非同期でキャッシュを更新

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str \| None` | 更新するキー（Noneの場合は全キャッシュ） |

::: tip 使用例
```python
    await db.refresh("user")
    await db.refresh()  # 全キャッシュ更新
```
:::


---

### `ais_cached`

```python
async def ais_cached(key: str) -> bool
```

非同期でキーがキャッシュ済みか確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 確認するキー |

#### 戻り値

**Type:** `bool`

キャッシュ済みの場合True

::: tip 使用例
```python
    cached = await db.is_cached("user")
```
:::


---

### `abatch_update`

```python
async def abatch_update(mapping: dict[str, Any]) -> None
```

全件を検証・変換した後、V1 では一つの取引で保存します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、親子の変更を外側の取引で確定できます。RC2 では明示取引の外で呼びます。V2 と `memory_first` では一括で書き戻しを受け付けますが、ディスクへの保存は複数回のコミットに分かれたり、失敗したりすることがあります。`await db.flush(wait=True, check_errors=True)` で結果を確認します。

非同期版は `abatch_update` でも呼び出せます。


---

### `abatch_update_partial`

```python
async def abatch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

検証やシリアライズに失敗したキーを除外し、受け付けた分を一括処理します。拒否したキーと理由の辞書を返します。V2 の書き戻し結果は別途 `flush` で確認します。

[1.8.0rc3 の V1](/scale_options.md) では `transaction()` 内でも採用分をセーブポイントで処理します。拒否だけでは外側の取引は取り消されません。RC2 では明示取引の外で呼びます。

TTL なしで組み込みの `UniqueHook("email", use_index=True)` だけを使う場合、新規の文字列キーに文字列の `email` を含む辞書を複数登録すると、既存値を一度集計して重複検査に再利用できます。先に受け付けた値が優先されます。既存キーの更新や型が混在する場合は通常の検査を使います。別接続も含めて一意性を保証するには SQL の `UNIQUE` 制約を使います。

非同期版は `abatch_update_partial` でも呼び出せます。


---

### `abatch_delete`

```python
async def abatch_delete(keys: list[str]) -> None
```

V1 の単独呼び出しでは確定後にキャッシュへ反映します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、外側の取引で確定します。RC2 では明示取引の外で呼びます。V2 では削除の書き戻しを予約します。

非同期版は `abatch_delete` でも呼び出せます。


---

### `ato_dict`

```python
async def ato_dict() -> dict
```

非同期で全データをPython dictとして取得

#### 戻り値

**Type:** `dict`

全データを含むdict

::: tip 使用例
```python
    data = await db.to_dict()
```
:::


---

### `acopy`

```python
async def acopy() -> dict
```

非同期で浅いコピーを作成

#### 戻り値

**Type:** `dict`

全データのコピー

::: tip 使用例
```python
    data_copy = await db.copy()
```
:::


---

### `aget_fresh`

```python
async def aget_fresh(key: str, default: Any = None) -> Any
```

非同期でDBから直接読み込み、キャッシュを更新

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `default` |  | キーが存在しない場合のデフォルト値 |

#### 戻り値

DBから取得した最新の値

::: tip 使用例
```python
    value = await db.get_fresh("key")
```
:::


---

### `aset_model`

```python
async def aset_model(key: str, model: Any) -> None
```

非同期でPydanticモデルを保存

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 保存するキー |
| `model` |  | Pydanticモデルのインスタンス |

::: tip 使用例
```python
    from pydantic import BaseModel
    class User(BaseModel):
        name: str
        age: int
    user = User(name="Nana", age=20)
    await db.set_model("user", user)
```
:::


---

### `aget_model`

```python
async def aget_model(key: str, model_class: type = None) -> Any
```

非同期でPydanticモデルを取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `model_class` | `type` | Pydanticモデルのクラス |

#### 戻り値

Pydanticモデルのインスタンス

::: tip 使用例
```python
    user = await db.get_model("user", User)
```
:::


---

### `aexecute`

```python
async def aexecute(sql: str, parameters: tuple | None = None) -> Any
```

非同期でSQLを直接実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

APSWのCursorオブジェクト

::: tip 使用例
```python
    cursor = await db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `aexecute_many`

```python
async def aexecute_many(sql: str, parameters_list: list[tuple]) -> None
```

非同期でSQLを複数のパラメータで一括実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters_list` | `list[tuple]` | パラメータのリスト |

::: tip 使用例
```python
    await db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `afetch_one`

```python
async def afetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

非同期でSQLを実行して1行取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

**Type:** `tuple | None`

1行の結果（tuple）

::: tip 使用例
```python
    row = await db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
```
:::


---

### `afetch_all`

```python
async def afetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

非同期でSQLを実行して全行取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

**Type:** `list[tuple]`

全行の結果（tupleのリスト）

::: tip 使用例
```python
    rows = await db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
```
:::


---

### `acreate_table`

```python
async def acreate_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

非同期でテーブルを作成

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `columns` | `dict` | カラム定義のdict |
| `if_not_exists` | `bool` | Trueの場合、存在しない場合のみ作成 |
| `primary_key` | `str \| None` | プライマリキーのカラム名 |

::: tip 使用例
```python
    await db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE"
    })
```
:::


---

### `acreate_index`

```python
async def acreate_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

非同期でインデックスを作成

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `index_name` | `str` | インデックス名 |
| `table_name` | `str` | テーブル名 |
| `columns` | `list[str]` | インデックスを作成するカラムのリスト |
| `unique` | `bool` | Trueの場合、ユニークインデックスを作成 |
| `if_not_exists` | `bool` | Trueの場合、存在しない場合のみ作成 |

::: tip 使用例
```python
    await db.create_index("idx_users_email", "users", ["email"], unique=True)
```
:::


---

### `create_json_index`

```python
async def create_json_index(path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```




---

### `find_by`

```python
async def find_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

平文 JSON の条件に一致するキーを昇順で返します。文書が必要なら `find_items_by` で同じ時点の値も取得できます。書き戻し中の値を含めるには、先に `await db.flush(wait=True, check_errors=True)` を呼びます。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。


---

### `aquery`

```python
async def aquery(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

非同期でSELECTクエリを実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `columns` | `list[str] \| None` | 取得するカラムのリスト |
| `where` | `str \| None` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |
| `order_by` | `str \| None` | ORDER BY句 |
| `limit` | `int \| None` | LIMIT句 |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `list[dict]`

結果のリスト（各行はdict）

::: tip 使用例
```python
    results = await db.query(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10
    )
```
:::


---

### `aquery_with_pagination`

```python
async def aquery_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

非同期で拡張されたクエリを実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `columns` | `list[str] \| None` | 取得するカラム |
| `where` | `str \| None` | WHERE句 |
| `parameters` | `tuple \| None` | パラメータ |
| `order_by` | `str \| None` | ORDER BY句 |
| `limit` | `int \| None` | LIMIT句 |
| `offset` | `int \| None` | OFFSET句 |
| `group_by` | `str \| None` | GROUP BY句 |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `list[dict]`

結果のリスト（各行はdict）

::: tip 使用例
```python
    results = await db.query_with_pagination(
        table_name="users",
        columns=["id", "name", "email"],
        where="age > ?",
        parameters=(20,),
        order_by="name ASC",
        limit=10,
        offset=0
    )
```
:::


---

### `atable_exists`

```python
async def atable_exists(table_name: str) -> bool
```

非同期でテーブルの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |

#### 戻り値

**Type:** `bool`

存在する場合True

::: tip 使用例
```python
    exists = await db.table_exists("users")
```
:::


---

### `alist_tables`

```python
async def alist_tables() -> list[str]
```

非同期でデータベース内の全テーブル一覧を取得

#### 戻り値

**Type:** `list[str]`

テーブル名のリスト

::: tip 使用例
```python
    tables = await db.list_tables()
```
:::


---

### `adrop_table`

```python
async def adrop_table(table_name: str, if_exists: bool = True) -> None
```

非同期でテーブルを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `if_exists` | `bool` | Trueの場合、存在する場合のみ削除 |

::: tip 使用例
```python
    await db.drop_table("old_table")
```
:::


---

### `asql_insert`

```python
async def asql_insert(table_name: str, data: dict) -> int
```

非同期でdictから直接INSERT

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `data` | `dict` | カラム名と値のdict |

#### 戻り値

**Type:** `int`

挿入されたROWID

::: tip 使用例
```python
    rowid = await db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `asql_update`

```python
async def asql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

非同期でdictとwhere条件でUPDATE

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `data` | `dict` | 更新するカラム名と値のdict |
| `where` | `str` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |

#### 戻り値

**Type:** `int`

更新された行数

::: tip 使用例
```python
    count = await db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `asql_delete`

```python
async def asql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

非同期でwhere条件でDELETE

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `where` | `str` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |

#### 戻り値

**Type:** `int`

削除された行数

::: tip 使用例
```python
    count = await db.sql_delete("users", "age < ?", (18,))
```
:::


---

### `acount`

```python
async def acount(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

非同期でレコード数を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `where` | `str \| None` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `int`

レコード数

::: tip 使用例
```python
    count = await db.count("users", "age < ?", (18,))
```
:::


---

### `avacuum`

```python
async def avacuum() -> None
```

非同期でデータベースを最適化（VACUUM実行）

::: tip 使用例
```python
    await db.vacuum()
```
:::


---

### `aclear_cache`

```python
async def aclear_cache() -> None
```

メモリキャッシュをクリア (非同期)

DBのデータは削除せず、メモリ上のキャッシュのみ破棄します。


---

### `atable`

```python
async def atable(table_name: str, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis, *, ttl_scope: Literal['cache', 'database'] | None = None) -> AsyncNanaSQLite
```

非同期でサブテーブルのAsyncNanaSQLiteインスタンスを取得

既に初期化済みの親インスタンスから呼ばれることを想定しています。
接続とエグゼキューターは親インスタンスと共有されます。

⚠️ 重要な注意事項:
- 同じテーブルに対して複数のインスタンスを作成しないでください
  各インスタンスは独立したキャッシュを持つため、キャッシュ不整合が発生します
- 推奨: テーブルインスタンスを変数に保存して再利用してください

非推奨:
    sub2 = await db.table("users")  # キャッシュ不整合の原因

推奨:
    # users_dbを使い回す

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | 取得するサブテーブル名 |
| `validator` | `Any \| None \| EllipsisType` | このテーブル用の validkit-py スキーマ。 指定しない場合は親インスタンスのスキーマを引き継ぐ。 ``None`` を明示的に渡すとバリデーションなしで使用できる。 |
| `coerce` | `bool \| EllipsisType` | ``True`` の場合、validkit-py の自動変換機能を有効にする。 指定しない場合は親インスタンスの設定を引き継ぐ。 |
| `hooks` | `list[NanaHook] \| None \| EllipsisType` | このテーブル用のフックのリスト。 指定しない場合は親インスタンスのフックを引き継ぐ。 ``None`` を明示的に渡すとフックなしで使用できる。 |
| `warn_duplicate_table_instance` | `bool \| EllipsisType` | 同じDB・同じテーブルの既存 table() インスタンスがある場合に警告する。 指定しない場合は親インスタンスの設定を引き継ぐ。 |
| `ttl_scope` | `Literal[cache, database] \| None` | TTL の失効対象。Override the parent TTL scope for this child only. |

#### 戻り値

**Type:** `AsyncNanaSQLite`

AsyncNanaSQLite: 指定したテーブルを操作するAsyncNanaSQLiteインスタンス

::: tip 使用例
```python
    async with AsyncNanaSQLite("mydata.db", table="main") as db:
        users_db = await db.table("users")
        products_db = await db.table("products")
        await users_db.aset("user1", {"name": "Alice"})
        await products_db.aset("prod1", {"name": "Laptop"})
```
:::


---

### `abackup`

```python
async def abackup(target_path: str, *, verify: bool = True, flush: bool = True, allow_incomplete: bool = False) -> None
```

非同期でデータベースを指定のパスにバックアップします。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `target_path` | `str` | バックアップ先のファイルパス |
| `verify` | `bool` | バックアップ作成後に整合性を検証する |
| `flush` | `bool` | v2/memory_first の保留書き込みを先に同期フラッシュする |
| `allow_incomplete` | `bool` | DLQ が残る状態でのバックアップを許可する |



---

### `arestore`

```python
async def arestore(source_path: str) -> None
```

`source_path` のバックアップからファイル DB を復元します。取引と走査を終了して他のクライアントを閉じ、親で `await db.arestore(source_path)` を実行します。子・孫も新しい接続を使い、キャッシュをクリアします。[1.8.0rc3](/rc3.md) では受付済みの処理が終わってから読み取りプールを閉じ、復元後に作り直します。

- 子での呼び出しは `NanaSQLiteConnectionError`、取引中の呼び出しと復元中の新規操作は `NanaSQLiteTransactionError` になります。
- 投入前に `admission_timeout` が切れると `asyncio.TimeoutError` が発生し、復元は始まりません。投入後のキャンセルでは処理の終了を待ちます。再試行の前に復元結果を確認してください。
- プールの再作成に失敗して `NanaSQLiteConnectionError` が発生したらクライアントを閉じて開き直してください。RC2 の回避策は[非同期ガイド](/async_guide.md)を参照してください。


---

### `apragma`

```python
async def apragma(pragma_name: str, value: Any = None) -> Any
```

非同期で PRAGMA を実行します。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `pragma_name` | `str` | PRAGMA名 |
| `value` |  | 設定する値（Noneの場合は取得） |

#### 戻り値

PRAGMAの結果


---

### `aget_table_schema`

```python
async def aget_table_schema(table_name: str | None = None) -> list[dict]
```

非同期でテーブルのスキーマ情報を取得します。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | 対象のテーブル名（Noneの場合は自身のテーブル） |

#### 戻り値

**Type:** `list[dict]`

スキーマ情報のリスト


---

### `alist_indexes`

```python
async def alist_indexes(table_name: str | None = None) -> list[dict[str, Any]]
```

全テーブルの明示的なインデックスを名前順で返します。`table_name` を渡すとその表に限定します。各要素は `name`（索引名）、`table`（表名）、`sql`（定義文）の辞書です。SQLite が自動作成した索引は除きます。

```python
indexes = await db.alist_indexes("users")
```


---

### `aalter_table_add_column`

```python
async def aalter_table_add_column(table_name: str, column_name: str, column_type: str) -> None
```

非同期でテーブルにカラムを追加します。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `column_name` | `str` | カラム名 |
| `column_type` | `str` | カラムの型定義 |



---

### `aupsert`

```python
async def aupsert(table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

既存の SQL 表名と列の辞書を渡すと、`conflict_columns` 指定時には対象の一意制約に対して他の列を更新します。更新列がなければ衝突時は `DO NOTHING` です。指定を省略すると `INSERT OR REPLACE` を使うため、既存行が置き換わり ROWID が変わる場合があります。

挿入・更新した行の ROWID（AFTER トリガー実行前）を返します。`DO NOTHING` では 0、`WITHOUT ROWID` など行 ID を参照できない表では `None` です。既存の表名と辞書の組に該当しない 2 引数の呼び出しは、値が `None` 以外なら KV 保存になり `None` を返します。KV に明示的に保存するには `await db.aset(key, value)` を使います。

```python
await db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = await db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```

非同期版は `aupsert` でも呼び出せます。


---

