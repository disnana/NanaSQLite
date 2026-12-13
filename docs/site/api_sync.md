---
outline: [2, 3]
---

# 同期 API リファレンス

NanaSQLiteクラスの同期メソッド一覧です。

## NanaSQLite

```python
class NanaSQLite(db_path: str, table: str = 'data', bulk_load: bool = False, optimize: bool = True, cache_size_mb: int = 64, strict_sql_validation: bool = True, validator: Any | None = None, coerce: bool = False, v2_mode: bool = False, v2_config: V2Config | None = None, *, json_backend: Literal['auto', 'json', 'orjson'] = 'auto', temp_store: Literal['default', 'file', 'memory'] | None = None, ttl_scope: Literal['cache', 'database'] | None = None, **kwargs: Any)
```

NanaSQLiteデータベース接続を初期化します。

`json_backend`、`temp_store`、`ttl_scope` はキーワード専用です。`cache_strategy` など、署名にない設定は `**kwargs` で受け取ります。

**パラメータ:**

- `db_path` (str): SQLiteデータベースファイルのパス。
- `table` (str, 任意): ストレージに使用するテーブル名。デフォルトは `"data"`。
- `json_backend`（キーワード専用、1.8.0rc2）— 既定の `"auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を明示できます。
- [1.8.0rc3 の `temp_store`](/scale_options.md) は `"default"`（SQLite のビルド時の既定）、`"file"`、`"memory"` を指定できます。既定の `None` は主接続で `optimize=True` なら MEMORY、`False` なら設定を変更しません。復元時も新しい接続に適用します。未知の値は `NanaSQLiteValidationError` になります。
- `cache_strategy` は `"unbounded"`（既定）、`"lru"`、`"ttl"` から選びます。`cache_size` はキャッシュの件数、`cache_ttl` は TTL の秒数です。
- `ttl_scope` は `cache_strategy="ttl", cache_ttl=60` などで使います。`"cache"` はキャッシュだけを失効させます。`"database"` は期限切れを検出した時に保存行が変わっていないかを確認し、削除を試みます。欠損の記録、容量による追い出し、キャッシュのクリアでは保存行を削除しません。
- `ttl_scope=None`（既定）は従来の `cache_persistence_ttl` に従います。`False`（既定）は `"cache"`、`True` は `"database"` と同じです。両指定の矛盾、未知の値、TTL 以外での明示指定は `NanaSQLiteValidationError` になります。
- 期限はメモリ上にのみ存在します。再起動や別接続の更新によって削除を見送る場合があります。SQLite に変更が記録されない同一内容の再保存は検出できないことがあります。期限を厳守するには SQL 表に期限を保存し、取得・削除の両方で照合してください。
- `bulk_load` (bool, 任意): `True` の場合、初期化時に全データをメモリに読み込みます。高速な読み込みが必要な小規模データセット向け。デフォルトは `False`。
- `optimize` (bool, 任意): `True` の場合、WALモードやメモリマップドI/Oなどの最適化を適用します。デフォルトは `True`。
- `cache_size_mb` (int, 任意): SQLiteキャッシュサイズ（MB）。デフォルトは `64`。
- `strict_sql_validation` (bool, 任意): `True` の場合、未知のSQL関数を含むクエリを拒否し、インジェクションを防ぎます。デフォルトは `True` (v1.2.0以降)。
- `allowed_sql_functions` (list[str], 任意): 追加で許可するSQL関数のリスト。
- `forbidden_sql_functions` (list[str], 任意): 明示的に禁止するSQL関数のリスト。
- `max_clause_length` (int, 任意): SQL句の最大長（ReDoS対策）。デフォルトは `1000`。
- `lock_timeout` (float | None, 任意): 内部ロック取得の最大待機秒数。指定時間内にロックを取得できない場合は `NanaSQLiteLockError` を送出します。`None`（デフォルト）は無制限待機。(v1.3.4b1以降)
- `validator` (dict | Schema | None, 任意): validkit-py のバリデーションスキーマ（辞書または `Schema` オブジェクト）。指定すると `__setitem__` （`db["key"] = value`）の実行時にスキーマ検証を実行します。スキーマ違反の場合は `NanaSQLiteValidationError` を送出します。使用には `pip install nanasqlite[validation]` が必要です。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、validkit-py が返す変換済みの値をDBに保存します。
  **重要**: 型変換が実際に行われるためには、スキーマの各フィールドバリデーターに `.coerce()` を呼び出す必要があります（例: `v.int().coerce()`）。フィールドに `.coerce()` がない場合、型が一致しない値は `coerce=True` が設定されていてもバリデーションエラーになります。このパラメータは「変換済みの値を保存するか」を制御するだけです。`validator` が設定されている場合のみ有効。デフォルトは `False`。(v1.3.4b2以降)
- `memory_first` (bool, 任意): CRUD 速度特化のメモリ優先モードを有効化します。KVS 全体をメモリへ読み込み、CRUD 操作をメモリ上で処理し、変更差分を v2 エンジンでバックグラウンドフラッシュします。デフォルトの無制限キャッシュが必要で、シングルプロセス専用です。デフォルトは `False`。(v1.5.7以降)
- `memory_flush_interval` (float, 任意): `memory_first=True` の差分フラッシュ間隔（秒）。デフォルトは `5.0`。(v1.5.7以降)

---

## コンストラクタ

### `json_backend`

```python
db.json_backend
```

**読み取り専用（1.8.0rc2）**。選択された `"json"` または `"orjson"` を返します。`table()` で作った子テーブルも親の選択を継承します。`HAS_ORJSON` はインポート可否だけを示します。作成時に指定した `"orjson"` を利用できない場合は `ImportError`、無効な指定なら `NanaSQLiteValidationError` が発生します。標準の `json` の使用例とセキュリティ勧告は [JSON バックエンドの選択](/json_compatibility.md)を参照してください。

---

## コアメソッド

### `close`

```python
def close() -> None
```

データベース接続を閉じる

注意: table()メソッドで作成されたインスタンスは接続を共有しているため、
接続の所有者（最初に作成されたインスタンス）のみが接続を閉じます。

::: warning 例外
- NanaSQLiteTransactionError: トランザクション中にクローズを試みた場合
:::


---

### `table`

```python
def table(table_name: str, cache_strategy: CacheType | Literal['unbounded', 'lru', 'ttl'] | None = None, cache_size: int | None = None, cache_ttl: float | None = None, cache_persistence_ttl: bool | None = None, validator: Any | None | EllipsisType = Ellipsis, coerce: bool | EllipsisType = Ellipsis, hooks: list[NanaHook] | None | EllipsisType = Ellipsis, v2_enable_metrics: bool | EllipsisType = Ellipsis, memory_first: bool | EllipsisType = Ellipsis, warn_duplicate_table_instance: bool | EllipsisType = Ellipsis, *, ttl_scope: Literal['cache', 'database'] | None = None)
```

指定したサブテーブル用の新しい `NanaSQLite` インスタンスを返します。

親と接続・ロックを共有し、明示トランザクションにも参加します。別接続とのロック競合は起こり得ます。

**パラメータ:**
- `table_name` (str): サブテーブルの名前。
- `ttl_scope` はキーワード専用で、省略時は親の設定を継承します。TTL を使う親で `db.table("events", ttl_scope="cache")` とすると子の保存行を保持します。`"database"` では期限切れ時に保存行の削除も試みます。TTL 以外での指定は `NanaSQLiteValidationError` になります。
- `cache_strategy` (CacheType | str | None, 任意): このテーブル用のキャッシュ戦略。省略時は親と同じ設定を使用。
- `cache_size` (int | None, 任意): このテーブル用のキャッシュサイズ。省略時は親と同じ設定を使用。
- `cache_ttl` (float | None, 任意): このテーブル用のキャッシュ TTL（秒）。`cache_strategy` が `CacheType.TTL` で親が非TTLの場合は必須。省略時は親の TTL を継承。(v1.3.4b2以降)
- `cache_persistence_ttl` は旧指定です。`True` は期限切れ時に保存行の削除も試み、`False` では保存行を保持します。
- `validator` (dict | Schema | None, 任意): このサブテーブル用の validkit-py スキーマ。省略時は親インスタンスのスキーマを自動継承します。`None` を明示的に渡すとバリデーションを無効化できます。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、このサブテーブルで validkit-py の変換済みの値を保存します。スキーマのフィールドバリデーターに `.coerce()` が必要です。省略時は親インスタンスの設定を引き継ぎます。(v1.3.4b2以降)
- `memory_first` は親から継承します。即時保存 V1 の親で子だけを `True` にすると `NanaSQLiteValidationError` になります。親で `memory_first=True` または `v2_mode=True` を指定して書き戻しエンジンを共有します。
- `warn_duplicate_table_instance` (bool | None, 任意): 同じDB・同じテーブルを指す生存中の `table()` インスタンスがある場合に警告します。このチェックはテーブルインスタンス作成時のみ実行され、読み書きのホットパスには影響しません。意図的な場合は `False` を渡します。(v1.5.8以降)

**キャッシュ整合性の注意:** 同じサブテーブルに対する複数の生存中インスタンスは独立したキャッシュを持つため、古い値を観測する可能性があります。可能な限り1つのテーブルインスタンスを再利用してください。

**戻り値:**
- `NanaSQLite`: 指定したテーブルを操作する新しいインスタンス。

**使用例:**
```python
from validkit import v

db = NanaSQLite("app.db", validator={"name": v.str(), "age": v.int()})

# validator を省略 → 親のスキーマを継承
users_db = db.table("users")
users_db["u1"] = {"name": "Alice", "age": 30}  # OK

# validator を上書き → テーブル専用スキーマ
scores_db = db.table("scores", validator={"score": v.float()})
scores_db["s1"] = {"score": 9.5}  # OK

# validator=None → バリデーションを無効化
cache_db = db.table("cache", validator=None)
cache_db["k"] = {"anything": True}  # OK（スキーマ検証なし）

# coerce=True → 自動変換を有効化
coerce_db = db.table("users2", validator={"age": v.int().coerce()}, coerce=True)
coerce_db["u1"] = {"age": "30"}  # {"age": 30} として保存
```


---

## 辞書インターフェース

### `__getitem__`

```python
def __getitem__(key: str) -> Any
```

dict[key] - 遅延ロード後、メモリから取得


---

### `__setitem__`

```python
def __setitem__(key: str, value: Any) -> None
```

dict[key] = value - 即時書き込み + メモリ更新


---

### `__delitem__`

```python
def __delitem__(key: str) -> None
```

del dict[key] - 即時削除


---

### `__contains__`

```python
def __contains__(key: str) -> bool
```

key in dict - キーの存在確認

軽量な SELECT 1 ... LIMIT 1 クエリで存在確認を行う。
値の読み込みは __getitem__ の _ensure_cached に委譲する。


---

### `__len__`

```python
def __len__() -> int
```

len(dict) - DBの実際の件数を返す


---

### `__iter__`

```python
def __iter__() -> Iterator[str]
```




---

### `keys`

```python
def keys() -> list
```

全キーを取得（DBから）


---

### `values`

```python
def values() -> list
```

全件の値をリストで返します。各値に `after_read` を適用します。変換前の値は `db.to_dict()` または `db.copy()` で取得できます。


---

### `items`

```python
def items() -> list
```

全件のキーと値の組をリストで返します。各値に `after_read` を適用します。変換前の値は `db.to_dict()` または `db.copy()` で取得できます。


---

### `get`

```python
def get(key: str, default: Any = None) -> Any
```




---

### `pop`

```python
def pop(key: str, *args) -> Any
```




---

### `update`

```python
def update(mapping: dict | None = None, **kwargs) -> None
```

dict.update(mapping) - 一括更新


---

### `clear`

```python
def clear() -> None
```

dict.clear() - 全削除


---

### `setdefault`

```python
def setdefault(key: str, default: Any = None) -> Any
```




---

### `to_dict`

```python
def to_dict() -> dict
```

格納値を辞書で取得。Return stored values before after_read conversions.


---

### `copy`

```python
def copy() -> dict
```

浅いコピーを作成（標準dictを返す）


---

### `clear_cache`

```python
def clear_cache() -> None
```

メモリキャッシュをクリア

DBのデータは削除せず、メモリ上のキャッシュのみ破棄します。


---

## データ管理

### `iter_items`

```python
def iter_items(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[tuple[str, Any]]
```

キーと値をキー昇順でページごとに読み取ります。値を復号し、`after_read` を適用します。キャッシュには登録しません。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

1.8.0rc3 では `after_key` に最後に処理したキーを渡すと、その次から再開できます。既定の `None` は先頭です。


---

### `iter_values`

```python
def iter_values(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[Any]
```

[1.8.0rc3 で追加](/scale_options.md)。ページ単位で読み込み、復号と `after_read` を適用した値をキー昇順で一つずつ返します。重複も保持します。キャッシュに追加しません。`after_key` は境界のキーを含みません。再開位置を記録するときは `iter_items` を使います。V2 では開始時に書き戻します。ページの間に変更が見える場合があります。


---

### `iter_keys`

```python
def iter_keys(batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[str]
```

保存済みのキーを昇順で返します。`batch_size` は正の整数です。再開するには最後に処理したキーを `after_key` に渡します。そのキーは含みません。値の取得・復号、読み取りフック、キャッシュ登録を省きます。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

```python
for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```


---

### `get_fresh`

```python
def get_fresh(key: str, default: Any = None) -> Any
```

DBから直接読み込み、キャッシュを更新して値を返す

キャッシュをバイパスしてDBから最新の値を取得する。
`execute()`でDBを直接変更した後などに使用。

通常の`get()`よりオーバーヘッドがあるため、
キャッシュとDBの不整合が想定される場合のみ使用推奨。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `default` |  | キーが存在しない場合のデフォルト値 |

#### 戻り値

DBから取得した最新の値（存在しない場合はdefault）

::: tip 使用例
```python
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
    value = db.get_fresh("key")  # DBから最新値を取得
```
:::


---

### `batch_get`

```python
def batch_get(keys: list[str]) -> dict[str, Any]
```

キャッシュを優先し、不足分をまとめて取得します。1 回の呼び出しでも異なる時点の値が混ざる場合があります。


---

### `batch_get_snapshot`

```python
def batch_get_snapshot(keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2（リリース候補）**。SQL が複数に分かれても、最初の読み取り時点の値を返します。アプリケーションのキャッシュは参照も更新もしません。結果の辞書には存在するキーだけが 1 回ずつ入ります。キーの順序は保証されません。保存した JSON の `null` は `None` になります。`require_all=True` を指定すると、入力順で最初の欠損キーに対して `KeyError` が発生します。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。


---

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2（リリース候補）**。値のデコードとキャッシュ操作を省き、同じ読み取り時点でのキーの有無を返します。重複は 1 件にまとまり、キーの順序は保証されません。保存した `None` は `True`、欠損は `False` です。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。


---

### `count_present`

```python
def count_present(keys: list[str], *, chunk_size: int = 900) -> int
```

同じ読み取り時点で、保存済みのキーに一致する異なる入力文字列の数を返します。空なら 0、重複は 1 回、保存済み `None` も 1 件です。`NOCASE` で `"Alice"` と `"alice"` が同じ行に一致すると 2 件です。`chunk_size` は 1〜900 の整数で、接続の変数上限に合わせて縮小します。値のデコード、結果辞書の作成、キャッシュ更新を省きます。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
present = db.count_present(["job:01", "job:01", "job:02"])
```


---

### `put_if_absent`

```python
def put_if_absent(key: str, value: Any) -> bool
```

キーがなければ SQLite で原子的に挿入して `True` を返します。既存キーには `False` を返し、保存済みの `None` も保持します。候補値は衝突時も事前にシリアライズします。キー以外の制約違反はエラーです。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
created = db.put_if_absent("job:01", {"state": "ready"})
```


---

### `increment`

```python
def increment(key: str, amount: int | float = 1, *, field: str | None = None, default: int | float | None = None) -> Any
```

親子が共有する接続で明示トランザクション中は、その取引に参加します。
A missing key or field raises ``KeyError`` unless ``default`` is given.


---

### `patch`

```python
def patch(key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

親子で共有中の取引があれば、その中で辞書を更新し結果を返します。


---

### `flush`

```python
def flush(wait: bool = False, *, check_errors: bool = False) -> None
```




---

### `get_dlq`

```python
def get_dlq() -> list[dict[str, Any]]
```

[v2 Feature] 現在のデッドレターキュー（DLQ）の内容を取得します。
v2モードが無効な場合は空のリストを返します。


---

### `retry_dlq`

```python
def retry_dlq() -> None
```

[v2 Feature] デッドレターキュー（DLQ）内の全アイテムを再試行キューに戻します。
v2モードが無効な場合は何もしません。


---

### `clear_dlq`

```python
def clear_dlq() -> None
```

[v2 Feature] デッドレターキュー（DLQ）の内容をクリアします。
v2モードが無効な場合は何もしません。


---

### `get_v2_metrics`

```python
def get_v2_metrics() -> dict[str, Any]
```

[v2 Feature] 現在のメトリクス情報を取得します（有効な場合）。
v2モード自体またはメトリクスが無効な場合は空の辞書を返します。


---

### `load_all`

```python
def load_all() -> None
```

一括読み込み: 全データをメモリに展開


---

### `refresh`

```python
def refresh(key: str | None = None) -> None
```

キャッシュを更新（DBから再読み込み）

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str \| None` | 特定のキーのみ更新。Noneの場合は全キャッシュをクリアして再読み込み |



---

### `is_cached`

```python
def is_cached(key: str) -> bool
```

キーがキャッシュ済みかどうか


---

### `get_cache_stats`

```python
def get_cache_stats() -> dict[str, Any]
```

このインスタンスで現在有効なキャッシュの件数を返します。キーや値、累積ヒット率は含みません。SQLite の保存行を読み込まず、キャッシュ内容や LRU 順も変えません。TTL と LRU では件数に比例した走査が発生する場合があります。

- `strategy` は `"unbounded"`、`"lru"`、`"ttl"` のいずれかで、`capacity` は設定した件数上限です。上限未指定は `None` です。
- `entries` は、`None` を含む保存値の件数 `positive_entries` と、欠損を記憶した件数 `negative_entries` の合計です。期限切れは除きます。`"unbounded"` に `cache_size` を設定した場合、欠損の記録には別の上限があります。
- `ttl_seconds` は秒数、`ttl_scope` は `"cache"` または `"database"` です。TTL 以外では両方 `None` です。


---

### `batch_update`

```python
def batch_update(mapping: dict[str, Any]) -> None
```

全件を検証・変換した後、V1 では一つの取引で保存します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、親子の変更を外側の取引で確定できます。RC2 では明示取引の外で呼びます。V2 と `memory_first` では一括で書き戻しを受け付けますが、ディスクへの保存は複数回のコミットに分かれたり、失敗したりすることがあります。`db.flush(wait=True, check_errors=True)` で結果を確認します。


---

### `batch_update_partial`

```python
def batch_update_partial(mapping: dict[str, Any]) -> dict[str, str]
```

検証やシリアライズに失敗したキーを除外し、受け付けた分を一括処理します。拒否したキーと理由の辞書を返します。V2 の書き戻し結果は別途 `flush` で確認します。

[1.8.0rc3 の V1](/scale_options.md) では `transaction()` 内でも採用分をセーブポイントで処理します。拒否だけでは外側の取引は取り消されません。RC2 では明示取引の外で呼びます。

TTL なしで組み込みの `UniqueHook("email", use_index=True)` だけを使う場合、新規の文字列キーに文字列の `email` を含む辞書を複数登録すると、既存値を一度集計して重複検査に再利用できます。先に受け付けた値が優先されます。既存キーの更新や型が混在する場合は通常の検査を使います。別接続も含めて一意性を保証するには SQL の `UNIQUE` 制約を使います。


---

### `batch_delete`

```python
def batch_delete(keys: list[str]) -> None
```

V1 の単独呼び出しでは確定後にキャッシュへ反映します。[1.8.0rc3](/scale_options.md)では `transaction()` 内でセーブポイントを使い、外側の取引で確定します。RC2 では明示取引の外で呼びます。V2 では削除の書き戻しを予約します。


---

### `find_items_by`

```python
def find_items_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

平文 JSON の条件判定と文書取得を 1 回の SELECT で行い、キーと値の組をキー昇順で返します。キーだけなら `find_by` を使います。暗号化 DB では `NanaSQLiteDatabaseError` になります。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
page = db.find_items_by("$.state", "ready", limit=25)
if page:
    more = db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```


---

## トランザクション制御

### `begin_transaction`

```python
def begin_transaction() -> None
```

トランザクションを開始
親子テーブルで一つの取引を共有し、開始元だけが確定・取消できます。

Note:
    SQLiteはネストされたトランザクションをサポートしていません。
    既にトランザクション中の場合、NanaSQLiteTransactionErrorが発生します。

::: warning 例外
- NanaSQLiteTransactionError: 既にトランザクション中の場合
- NanaSQLiteConnectionError: 接続が閉じられている場合
- NanaSQLiteDatabaseError: トランザクション開始に失敗した場合
:::

::: tip 使用例
```python
    db.begin_transaction()
    try:
        db.sql_insert("users", {"name": "Alice"})
        db.sql_insert("users", {"name": "Bob"})
        db.commit()
    except:
        db.rollback()
```
:::


---

### `commit`

```python
def commit() -> None
```

トランザクションをコミット

::: warning 例外
- NanaSQLiteTransactionError: トランザクション外でコミットを試みた場合
- NanaSQLiteConnectionError: 接続が閉じられている場合
- NanaSQLiteDatabaseError: コミットに失敗した場合
:::


---

### `rollback`

```python
def rollback() -> None
```

トランザクションをロールバック
接続を共有する全テーブルのキャッシュとフック索引を失効させます。

::: warning 例外
- NanaSQLiteTransactionError: トランザクション外でロールバックを試みた場合
- NanaSQLiteConnectionError: 接続が閉じられている場合
- NanaSQLiteDatabaseError: ロールバックに失敗した場合
:::


---

### `in_transaction`

```python
def in_transaction() -> bool
```

この接続の親子いずれかが明示トランザクション中かを返します。

#### 戻り値

**Type:** `bool`

bool: トランザクション中の場合True

::: tip 使用例
```python
    db.begin_transaction()
    print(db.in_transaction())  # True
    db.commit()
    print(db.in_transaction())  # False
```
:::


---

### `transaction`

```python
def transaction()
```

トランザクションのコンテキストマネージャ

コンテキストマネージャ内で例外が発生しない場合は自動的にコミット、
例外が発生した場合は自動的にロールバックします。

::: warning 例外
- NanaSQLiteTransactionError: 既にトランザクション中の場合
:::

::: tip 使用例
```python
    with db.transaction():
        db.sql_insert("users", {"name": "Alice"})
        db.sql_insert("users", {"name": "Bob"})
        # 自動的にコミット、例外時はロールバック
```
:::


---

## SQLラッパー (CRUD)

### `sql_insert`

```python
def sql_insert(table_name: str, data: dict) -> int
```

dictから直接INSERT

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
    rowid = db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com",
        "age": 25
    })
```
:::


---

### `sql_update`

```python
def sql_update(table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

dictとwhere条件でUPDATE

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
    count = db.sql_update("users",
        {"age": 26, "status": "active"},
        "name = ?",
        ("Alice",)
    )
```
:::


---

### `sql_delete`

```python
def sql_delete(table_name: str, where: str, parameters: tuple | None = None) -> int
```

where条件でDELETE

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
    count = db.sql_delete("users", "age < ?", (18,))
```
:::


---

### `upsert`

```python
def upsert(table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

既存の SQL 表名と列の辞書を渡すと、`conflict_columns` 指定時には対象の一意制約に対して他の列を更新します。更新列がなければ衝突時は `DO NOTHING` です。指定を省略すると `INSERT OR REPLACE` を使うため、既存行が置き換わり ROWID が変わる場合があります。

挿入・更新した行の ROWID（AFTER トリガー実行前）を返します。`DO NOTHING` では 0、`WITHOUT ROWID` など行 ID を参照できない表では `None` です。既存の表名と辞書の組に該当しない 2 引数の呼び出しは、値が `None` 以外なら KV 保存になり `None` を返します。KV に明示的に保存するには `db[key] = value` を使います。

```python
db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```


---

## クエリ

### `query`

```python
def query(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

シンプルなSELECTクエリを実行

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名（Noneの場合はデフォルトテーブル） |
| `columns` | `list[str] \| None` | 取得するカラムのリスト（Noneの場合は全カラム） |
| `where` | `str \| None` | WHERE句の条件（パラメータバインディング使用推奨） |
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
    # デフォルトテーブルから全データ取得
    results = db.query()
```

```python
    # 条件付き検索
    results = db.query(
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

### `count`

```python
def count(table_name: str | None = None, where: str | None = None, parameters: tuple | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> int
```

レコード数を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名（Noneの場合はデフォルトテーブル） |
| `where` | `str \| None` | WHERE句の条件（オプション） |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

::: tip 使用例
```python
    total = db.count("users")
    adults = db.count("users", "age >= ?", (18,))
```
:::


---

### `exists`

```python
def exists(table_name: str, where: str, parameters: tuple | None = None) -> bool
```

レコードの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `where` | `str` | WHERE句の条件 |
| `parameters` | `tuple \| None` | WHERE句のパラメータ |

#### 戻り値

**Type:** `bool`

存在する場合True

::: tip 使用例
```python
    if db.exists("users", "email = ?", ("alice@example.com",)):
        print("User exists")
```
:::


---

### `query_with_pagination`

```python
def query_with_pagination(table_name: str | None = None, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None, offset: int | None = None, group_by: str | None = None, strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None, forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False) -> list[dict]
```

拡張されたクエリ（offset、group_by対応）

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 |
| `columns` | `list[str] \| None` | 取得するカラム |
| `where` | `str \| None` | WHERE句 |
| `parameters` | `tuple \| None` | パラメータ |
| `order_by` | `str \| None` | ORDER BY句 |
| `limit` | `int \| None` | LIMIT句 |
| `offset` | `int \| None` | OFFSET句（ページネーション用） |
| `group_by` | `str \| None` | GROUP BY句 |
| `strict_sql_validation` | `bool \| None` | Trueの場合、未許可の関数等を含むクエリを拒否 |
| `allowed_sql_functions` | `list[str] \| None` | このクエリで一時的に許可するSQL関数のリスト |
| `forbidden_sql_functions` | `list[str] \| None` | このクエリで一時的に禁止するSQL関数のリスト |
| `override_allowed` | `bool` | Trueの場合、インスタンス許可設定を無視 |

#### 戻り値

**Type:** `list[dict]`

結果のリスト

::: tip 使用例
```python
    # ページネーション
    page2 = db.query_with_pagination("users",
        limit=10, offset=10, order_by="id ASC")
```

```python
    # グループ集計
    stats = db.query_with_pagination("orders",
        columns=["user_id", "COUNT(*) as order_count"],
        group_by="user_id"
    )
```
:::


---

## 直接SQL実行

### `execute`

```python
def execute(sql: str, parameters: tuple | None = None) -> apsw.Cursor
```

SQLを直接実行

任意のSQL文を実行できる。SELECT、INSERT、UPDATE、DELETEなど。
パラメータバインディングをサポート（SQLインジェクション対策）。

    このメソッドで直接デフォルトテーブル（data）を操作した場合、
    内部キャッシュ（_data）と不整合が発生する可能性があります。
    キャッシュを更新するには `refresh()` を呼び出してください。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ（?プレースホルダー用） |

#### 戻り値

**Type:** `apsw.Cursor`

APSWのCursorオブジェクト（結果の取得に使用）

::: warning 例外
- NanaSQLiteConnectionError: 接続が閉じられている場合
- NanaSQLiteDatabaseError: SQL実行エラー
:::

::: tip 使用例
```python
    cursor = db.execute("SELECT * FROM data WHERE key LIKE ?", ("user%",))
    for row in cursor:
        print(row)
```

    # キャッシュ更新が必要な場合:
```python
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new"', "key"))
    db.refresh("key")  # キャッシュを更新
```
:::


---

### `execute_many`

```python
def execute_many(sql: str, parameters_list: list[tuple]) -> None
```

SQLを複数のパラメータで一括実行

同じSQL文を複数のパラメータセットで実行（トランザクション使用）。
大量のINSERTやUPDATEを高速に実行できる。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters_list` | `list[tuple]` | パラメータのリスト |

::: tip 使用例
```python
    db.execute_many(
        "INSERT OR REPLACE INTO custom (id, name) VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Charlie")]
    )
```
:::


---

### `fetch_one`

```python
def fetch_one(sql: str, parameters: tuple | None = None) -> tuple | None
```

SQLを実行して1行取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `sql` | `str` | 実行するSQL文 |
| `parameters` | `tuple \| None` | SQLのパラメータ |

#### 戻り値

**Type:** `tuple | None`

1行の結果（tuple）、結果がない場合はNone

::: tip 使用例
```python
    row = db.fetch_one("SELECT value FROM data WHERE key = ?", ("user",))
    print(row[0])
```
:::


---

### `fetch_all`

```python
def fetch_all(sql: str, parameters: tuple | None = None) -> list[tuple]
```

SQLを実行して全行取得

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
    rows = db.fetch_all("SELECT key, value FROM data WHERE key LIKE ?", ("user%",))
    for key, value in rows:
        print(key, value)
```
:::


---

## スキーマ管理

### `create_table`

```python
def create_table(table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

テーブルを作成

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `columns` | `dict` | カラム定義のdict（カラム名: SQL型） |
| `if_not_exists` | `bool` | Trueの場合、存在しない場合のみ作成 |
| `primary_key` | `str \| None` | プライマリキーのカラム名（Noneの場合は指定なし） |

::: tip 使用例
```python
    db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT NOT NULL",
        "email": "TEXT UNIQUE",
        "age": "INTEGER"
    })
    db.create_table("posts", {
        "id": "INTEGER",
        "title": "TEXT",
        "content": "TEXT"
    }, primary_key="id")
```
:::


---

### `create_index`

```python
def create_index(index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

インデックスを作成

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
    db.create_index("idx_users_email", "users", ["email"], unique=True)
    db.create_index("idx_posts_user", "posts", ["user_id", "created_at"])
```
:::


---

### `table_exists`

```python
def table_exists(table_name: str) -> bool
```

テーブルの存在確認

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |

#### 戻り値

**Type:** `bool`

存在する場合True、しない場合False

::: tip 使用例
```python
    if db.table_exists("users"):
        print("users table exists")
```
:::


---

### `list_tables`

```python
def list_tables() -> list[str]
```

データベース内の全テーブル一覧を取得

#### 戻り値

**Type:** `list[str]`

テーブル名のリスト

::: tip 使用例
```python
    tables = db.list_tables()
    print(tables)  # ['data', 'users', 'posts']
```
:::


---

### `drop_table`

```python
def drop_table(table_name: str, if_exists: bool = True) -> None
```

テーブルを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `if_exists` | `bool` | Trueの場合、存在する場合のみ削除（エラーを防ぐ） |

::: tip 使用例
```python
    db.drop_table("old_table")
    db.drop_table("temp", if_exists=True)
```
:::


---

### `drop_index`

```python
def drop_index(index_name: str, if_exists: bool = True) -> None
```

インデックスを削除

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `index_name` | `str` | インデックス名 |
| `if_exists` | `bool` | Trueの場合、存在する場合のみ削除 |

::: tip 使用例
```python
    db.drop_index("idx_users_email")
```
:::


---

### `alter_table_add_column`

```python
def alter_table_add_column(table_name: str, column_name: str, column_type: str, default: Any = None) -> None
```

既存テーブルにカラムを追加

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `column_name` | `str` | カラム名 |
| `column_type` | `str` | カラムの型（SQL型） |
| `default` |  | デフォルト値（Noneの場合は指定なし） |

::: tip 使用例
```python
    db.alter_table_add_column("users", "phone", "TEXT")
    db.alter_table_add_column("users", "status", "TEXT", default="'active'")
```
:::


---

### `get_table_schema`

```python
def get_table_schema(table_name: str | None = None) -> list[dict]
```

テーブル構造を取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str \| None` | テーブル名 (Noneの場合は自身のテーブル) |

#### 戻り値

**Type:** `list[dict]`

カラム情報のリスト（各カラムはdict）

::: tip 使用例
```python
    schema = db.get_table_schema("users")
    for col in schema:
        print(f"{col['name']}: {col['type']}")
```
:::


---

### `list_indexes`

```python
def list_indexes(table_name: str | None = None) -> list[dict]
```

全テーブルの明示的なインデックスを名前順で返します。`table_name` を渡すとその表に限定します。各要素は `name`（索引名）、`table`（表名）、`sql`（定義文）の辞書です。SQLite が自動作成した索引は除きます。

```python
indexes = db.list_indexes("users")
```


---

## ユーティリティ関数

### `vacuum`

```python
def vacuum() -> None
```

データベースを最適化（VACUUM実行）

削除されたレコードの領域を回収し、データベースファイルを最適化。

::: tip 使用例
```python
    db.vacuum()
```
:::


---

### `get_db_size`

```python
def get_db_size() -> int
```

データベースファイルのサイズを取得（バイト単位）

#### 戻り値

**Type:** `int`

データベースファイルのサイズ

::: tip 使用例
```python
    size = db.get_db_size()
    print(f"DB size: {size / 1024 / 1024:.2f} MB")
```
:::


---

### `get_last_insert_rowid`

```python
def get_last_insert_rowid() -> int
```

最後に挿入されたROWIDを取得

#### 戻り値

**Type:** `int`

最後に挿入されたROWID

::: tip 使用例
```python
    db.sql_insert("users", {"name": "Alice"})
    rowid = db.get_last_insert_rowid()
```
:::


---

### `pragma`

```python
def pragma(pragma_name: str, value: Any = None) -> Any
```

PRAGMA設定の取得/設定

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `pragma_name` | `str` | PRAGMA名 |
| `value` |  | 設定値（Noneの場合は取得のみ） |

#### 戻り値

valueがNoneの場合は現在の値、そうでない場合はNone

::: tip 使用例
```python
    # 取得
    mode = db.pragma("journal_mode")
```

```python
    # 設定
    db.pragma("foreign_keys", 1)
```
:::


---

## バックアップ & リストア

### `backup`

```python
def backup(dest_path: str, *, verify: bool = True, flush: bool = True, allow_incomplete: bool = False) -> None
```

データベースをファイルにバックアップする

APSW の SQLite バックアップ API を使用して、現在の DB 全体を dest_path に書き出します。
SQLite のトランザクション機構により、他の SQLite 接続が同時に読み書きしていても
データの整合性を保ったままバックアップできます。
NanaSQLite の内部ロックはバックアップ中に保持しないため、同一プロセス内の
他の NanaSQLite 操作をブロックしません。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `dest_path` | `str` | バックアップ先ファイルパス |
| `verify` | `bool` | 作成したバックアップに ``PRAGMA integrity_check`` を実行する |
| `flush` | `bool` | v2/memory_first の保留書き込みを先に同期フラッシュする |
| `allow_incomplete` | `bool` | DLQ が残る不完全な状態のバックアップを許可する |

::: warning 例外
- NanaSQLiteClosedError: 接続が閉じられている場合
- NanaSQLiteValidationError: dest_path が現在のDBファイルと同一の場合（自己コピー防止）、または
- dest_path がインメモリDB文字列（':memory:' など）の場合（永続化されないため）
- NanaSQLiteDatabaseError: バックアップ中にエラーが発生した場合
- NanaSQLiteLockError: lock_timeout 設定によりロック取得に失敗した場合
:::


---

### `restore`

```python
def restore(src_path: str) -> None
```

バックアップファイルからデータベースをリストアする

現在の接続を一時的に閉じ、src_path のファイルを DB パスにコピーし、
stale な WAL/SHM/journal サイドカーファイル（-wal/-shm/-journal）を
削除してから再接続します。
リストア後はメモリキャッシュがクリアされ、DB の内容が反映されます。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `src_path` | `str` | リストア元バックアップファイルパス |

::: warning 例外
- NanaSQLiteClosedError: 接続が閉じられている場合
- NanaSQLiteConnectionError: 接続を所有していない (table() で取得した) インスタンスから呼ばれた場合
- NanaSQLiteValidationError: 現在のDBがインメモリDB（':memory:' など）の場合（ファイル置換が不可能なため）
- NanaSQLiteTransactionError: トランザクション中に呼ばれた場合
- NanaSQLiteDatabaseError: リストア中にエラーが発生した場合
- NanaSQLiteLockError: lock_timeout 設定によりロック取得に失敗した場合
:::


---

## Pydantic サポート

### `set_model`

```python
def set_model(key: str, model: Any) -> None
```

Pydanticモデルを保存

Pydanticモデル（BaseModelを継承したクラス）をシリアライズして保存。
model_dump()メソッドを使用してdictに変換し、モデルのクラス情報も保存。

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
    db.set_model("user", user)
```
:::


---

### `get_model`

```python
def get_model(key: str, model_class: type | None = None) -> Any
```

Pydanticモデルを取得

保存されたPydanticモデルをデシリアライズして復元。
model_classが指定されていない場合は、保存時のクラス情報を使用。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `key` | `str` | 取得するキー |
| `model_class` | `type \| None` | Pydanticモデルのクラス（Noneの場合は自動検出を試みる） |

#### 戻り値

Pydanticモデルのインスタンス

::: tip 使用例
```python
    user = db.get_model("user", User)
    print(user.name)  # "Nana"
```
:::


---

## その他のメソッド

### `add_hook`

```python
def add_hook(hook: NanaHook) -> None
```

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `hook` | `NanaHook` | Instantiated hook (e.g., CheckHook, UniqueHook, PydanticHook). |



---

### `get_dlq_summary`

```python
def get_dlq_summary() -> list[dict[str, Any]]
```




---

### `get_status`

```python
def get_status() -> dict[str, Any]
```




---

### `export_table_to_dict`

```python
def export_table_to_dict(table_name: str) -> list[dict]
```

テーブル全体をdictのリストとして取得

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |

#### 戻り値

**Type:** `list[dict]`

全レコードのリスト

::: tip 使用例
```python
    all_users = db.export_table_to_dict("users")
```
:::


---

### `import_from_dict_list`

```python
def import_from_dict_list(table_name: str, data_list: list[dict]) -> int
```

辞書のリストを一括登録。列集合が異なる場合は保存前に拒否し、列順の違いは許可します。

#### 引数名

| 引数名 | 型 | 説明 |
|---|---|---|
| `table_name` | `str` | テーブル名 |
| `data_list` | `list[dict]` | 挿入するデータのリスト |

#### 戻り値

**Type:** `int`

挿入された行数

::: tip 使用例
```python
    users = [
        {"name": "Alice", "age": 25},
        {"name": "Bob", "age": 30}
    ]
    count = db.import_from_dict_list("users", users)
```
:::


---

### `get_by_path`

```python
def get_by_path(key: str, path: str)
```

パスから値を取得

::: warning 例外
- NanaSQLiteDatabaseError: 暗号化モードが有効な場合
:::

::: tip 使用例
```python
    # 例: JSON列から特定のフィールドを取得
    db.get_by_path("Alice", "$.age")
    db.get_by_path("Bob", "$.score")
```
:::


---

### `create_json_index`

```python
def create_json_index(path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```




---

### `find_by`

```python
def find_by(path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

平文 JSON の条件に一致するキーを昇順で返します。文書が必要なら `find_items_by` で同じ時点の値も取得できます。書き戻し中の値を含めるには、先に `db.flush(wait=True, check_errors=True)` を呼びます。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。


---

### `popitem`

```python
def popitem()
```




---

