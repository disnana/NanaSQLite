# NanaSQLite API リファレンス

同期版 `NanaSQLite` の主要なメソッドとオプションを紹介します。

## クラス: `NanaSQLite`

```python
class NanaSQLite(MutableMapping)
```

SQLiteを使用した、dict互換のラッパーです。即時永続化とインテリジェントなキャッシュを提供します。
辞書のシンプルさとSQLiteの永続性・クエリ能力を両立させたい用途に最適です。

---

## コンストラクタ

### `__init__`

```python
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
)
```

NanaSQLiteデータベース接続を初期化します。

`json_backend`、`temp_store`、`ttl_scope` はキーワード専用です。`cache_strategy` など、署名にない設定は `**kwargs` で受け取ります。

**パラメータ:**

- `db_path` (str): SQLiteデータベースファイルのパス。
- `table` (str, 任意): ストレージに使用するテーブル名。デフォルトは `"data"`。
- `json_backend`（キーワード専用、1.8.0rc2）— 既定の `"auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を明示できます。
- [1.8.0rc3 の `temp_store`](../../site/scale_options.md) は `"default"`（SQLite のビルド時の既定）、`"file"`、`"memory"` を指定できます。既定の `None` は主接続で `optimize=True` なら MEMORY、`False` なら設定を変更しません。復元時も新しい接続に適用します。未知の値は `NanaSQLiteValidationError` になります。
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

### `json_backend`

```python
db.json_backend
```

**読み取り専用（1.8.0rc2）**。選択された `"json"` または `"orjson"` を返します。`table()` で作った子テーブルも親の選択を継承します。`HAS_ORJSON` はインポート可否だけを示します。作成時に指定した `"orjson"` を利用できない場合は `ImportError`、無効な指定なら `NanaSQLiteValidationError` が発生します。標準の `json` の使用例とセキュリティ勧告は [JSON バックエンドの選択](../../site/json_compatibility.md)を参照してください。

---

## コアメソッド

### `close`

```python
def close(self) -> None
```

データベース接続を閉じます。

**例外:**
- `NanaSQLiteTransactionError`: トランザクション中に呼び出された場合。

**注意:** `.table()` で作成されたインスタンスの場合、元の接続所有者のみがデータベースを閉じます。

### `table`

```python
def table(
    self,
    table_name: str,
    cache_strategy: CacheType | Literal["unbounded", "lru", "ttl"] | None = None,
    cache_size: int | None = None,
    cache_ttl: float | None = None,
    cache_persistence_ttl: bool | None = None,
    validator: Any | None = ...,
    coerce: bool = ...,
    hooks: list[NanaHook] | None = ...,
    v2_enable_metrics: bool = ...,
    memory_first: bool = ...,
    warn_duplicate_table_instance: bool = ...,
    *,
    ttl_scope: Literal["cache", "database"] | None = None,
) -> NanaSQLite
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

NanaSQLiteは `MutableMapping` を実装しているため、標準のPython `dict` のように動作します。

### `__getitem__`
```python
db["key"]
```
値を取得します。遅延ロード（メモリにない場合はDBから読み込み）を使用します。

### `__setitem__`
```python
db["key"] = value
```
値を設定します。即座にSQLiteに永続化し、メモリキャッシュを更新します。

### `__delitem__`
```python
del db["key"]
```
キーを削除します。メモリとSQLiteの両方から即座に削除されます。

### `__contains__`
```python
"key" in db
```
存在確認を行います。メモリにない場合は最適化された `SELECT 1` クエリを使用します。

### `__len__`
```python
len(db)
```
データベース内の総キー数を返します。

### `get`
```python
def get(self, key: str, default: Any = None) -> Any
```
キーが存在すればその値を、なければ `default` を返します。

### `setdefault`
```python
def setdefault(self, key: str, default: Any = None) -> Any
```
キーが存在すればその値を返します。なければ `default` で挿入し、その値を返します。

### `pop`
```python
def pop(self, key: str, *args) -> Any
```
キーを削除してその値を返します。キーがない場合、`default` があればそれを返し、なければ `KeyError` を発生させます。

### `update`
```python
def update(self, mapping: dict = None, **kwargs) -> None
```
辞書やキーワード引数でデータベースを更新します。大量の更新には `batch_update()` を推奨します。

### `clear`
```python
def clear(self) -> None
```
データベースから全アイテムを削除（テーブルを空にする）し、メモリキャッシュもクリアします。

### `keys`
```python
def keys(self) -> list[str]
```
全キーのリストを返します。

### `values`

```python
def values(self) -> list[Any]
```

全件の値をリストで返します。各値に `after_read` を適用します。変換前の値は `db.to_dict()` または `db.copy()` で取得できます。

### `items`

```python
def items(self) -> list[tuple[str, Any]]
```

全件のキーと値の組をリストで返します。各値に `after_read` を適用します。変換前の値は `db.to_dict()` または `db.copy()` で取得できます。

### `to_dict`

```python
def to_dict(self) -> dict
```

対象テーブル全体を `after_read` 適用前の値で辞書に変換します。

### `copy`
```python
def copy(self) -> dict
```
`to_dict()` のエイリアスです。

---

## データ管理

### `load_all`

```python
def load_all(self) -> None
```

データベースの全データをメモリキャッシュに読み込みます。以降の読み込みはメモリのみとなるため高速です。

### `refresh`

```python
def refresh(self, key: str | None = None) -> None
```

`key` を指定すると、そのキーのキャッシュを更新します。`memory_first` では保留中の書き込みを反映してから再取得します。引数を省略するとキャッシュをクリアします。

### `get_fresh`

```python
def get_fresh(self, key: str, default: Any = None) -> Any
```

キャッシュをバイパスしてDBから最新の値を直接取得し、キャッシュを更新します。

### `batch_get`

```python
def batch_get(self, keys: list[str]) -> dict[str, Any]
```

キャッシュを優先し、不足分をまとめて取得します。1 回の呼び出しでも異なる時点の値が混ざる場合があります。

### `batch_get_snapshot`

```python
def batch_get_snapshot(self, keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2（リリース候補）**。SQL が複数に分かれても、最初の読み取り時点の値を返します。アプリケーションのキャッシュは参照も更新もしません。結果の辞書には存在するキーだけが 1 回ずつ入ります。キーの順序は保証されません。保存した JSON の `null` は `None` になります。`require_all=True` を指定すると、入力順で最初の欠損キーに対して `KeyError` が発生します。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
quote = db.batch_get_snapshot(["price", "currency"], require_all=True)
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。

### `batch_contains_snapshot`

```python
def batch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2（リリース候補）**。値のデコードとキャッシュ操作を省き、同じ読み取り時点でのキーの有無を返します。重複は 1 件にまとまり、キーの順序は保証されません。保存した `None` は `True`、欠損は `False` です。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
flags = db.batch_contains_snapshot(["tax", "discount"])
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。

### `put_if_absent`

```python
def put_if_absent(self, key: str, value: Any) -> bool
```

キーがなければ SQLite で原子的に挿入して `True` を返します。既存キーには `False` を返し、保存済みの `None` も保持します。候補値は衝突時も事前にシリアライズします。キー以外の制約違反はエラーです。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
created = db.put_if_absent("job:01", {"state": "ready"})
```

### `count_present`

```python
def count_present(self, keys: list[str], *, chunk_size: int = 900) -> int
```

同じ読み取り時点で、保存済みのキーに一致する異なる入力文字列の数を返します。空なら 0、重複は 1 回、保存済み `None` も 1 件です。`NOCASE` で `"Alice"` と `"alice"` が同じ行に一致すると 2 件です。`chunk_size` は 1〜900 の整数で、接続の変数上限に合わせて縮小します。値のデコード、結果辞書の作成、キャッシュ更新を省きます。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
present = db.count_present(["job:01", "job:01", "job:02"])
```

### `find_items_by`

```python
def find_items_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
```

平文 JSON の条件判定と文書取得を 1 回の SELECT で行い、キーと値の組をキー昇順で返します。キーだけなら `find_by` を使います。暗号化 DB では `NanaSQLiteDatabaseError` になります。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
page = db.find_items_by("$.state", "ready", limit=25)
if page:
    more = db.find_items_by("$.state", "ready", limit=25, after_key=page[-1][0])
```

### `find_by`

```python
def find_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

平文 JSON の条件に一致するキーを昇順で返します。文書が必要なら `find_items_by` で同じ時点の値も取得できます。書き戻し中の値を含めるには、先に `db.flush(wait=True, check_errors=True)` を呼びます。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

### `create_json_index`

```python
def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

平文 JSON のパス（例 `"$.state"`）に式インデックスを作成し、名前を返します。`order_by_key=True` でキーの順序も、`include_type=True` で JSON 型も索引に含めます。頻繁に同じパスで絞り込む場合は、読み取り時間と索引の容量・書き込み費用を比べてください。

### `iter_keys`

```python
def iter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[str]
```

保存済みのキーを昇順で返します。`batch_size` は正の整数です。再開するには最後に処理したキーを `after_key` に渡します。そのキーは含みません。値の取得・復号、読み取りフック、キャッシュ登録を省きます。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

```python
for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```

### `iter_items`

```python
def iter_items(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[tuple[str, Any]]
```

キーと値をキー昇順でページごとに読み取ります。値を復号し、`after_read` を適用します。キャッシュには登録しません。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

1.8.0rc3 では `after_key` に最後に処理したキーを渡すと、その次から再開できます。既定の `None` は先頭です。

### `iter_values`

```python
def iter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> Iterator[Any]
```

[1.8.0rc3 で追加](../../site/scale_options.md)。ページ単位で読み込み、復号と `after_read` を適用した値をキー昇順で一つずつ返します。重複も保持します。キャッシュに追加しません。`after_key` は境界のキーを含みません。再開位置を記録するときは `iter_items` を使います。V2 では開始時に書き戻します。ページの間に変更が見える場合があります。

### `get_cache_stats`

```python
def get_cache_stats(self) -> dict[str, Any]
```

このインスタンスで現在有効なキャッシュの件数を返します。キーや値、累積ヒット率は含みません。SQLite の保存行を読み込まず、キャッシュ内容や LRU 順も変えません。TTL と LRU では件数に比例した走査が発生する場合があります。

- `strategy` は `"unbounded"`、`"lru"`、`"ttl"` のいずれかで、`capacity` は設定した件数上限です。上限未指定は `None` です。
- `entries` は、`None` を含む保存値の件数 `positive_entries` と、欠損を記憶した件数 `negative_entries` の合計です。期限切れは除きます。`"unbounded"` に `cache_size` を設定した場合、欠損の記録には別の上限があります。
- `ttl_seconds` は秒数、`ttl_scope` は `"cache"` または `"database"` です。TTL 以外では両方 `None` です。

### `batch_update`

```python
def batch_update(self, mapping: dict[str, Any]) -> None
```

全件を検証・変換した後、V1 では一つの取引で保存します。[1.8.0rc3](../../site/scale_options.md)では `transaction()` 内でセーブポイントを使い、親子の変更を外側の取引で確定できます。RC2 では明示取引の外で呼びます。V2 と `memory_first` では一括で書き戻しを受け付けますが、ディスクへの保存は複数回のコミットに分かれたり、失敗したりすることがあります。`db.flush(wait=True, check_errors=True)` で結果を確認します。

### `batch_update_partial`

```python
def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```

検証やシリアライズに失敗したキーを除外し、受け付けた分を一括処理します。拒否したキーと理由の辞書を返します。V2 の書き戻し結果は別途 `flush` で確認します。

[1.8.0rc3 の V1](../../site/scale_options.md) では `transaction()` 内でも採用分をセーブポイントで処理します。拒否だけでは外側の取引は取り消されません。RC2 では明示取引の外で呼びます。

TTL なしで組み込みの `UniqueHook("email", use_index=True)` だけを使う場合、新規の文字列キーに文字列の `email` を含む辞書を複数登録すると、既存値を一度集計して重複検査に再利用できます。先に受け付けた値が優先されます。既存キーの更新や型が混在する場合は通常の検査を使います。別接続も含めて一意性を保証するには SQL の `UNIQUE` 制約を使います。

### `flush`

```python
def flush(self, wait: bool = False, *, check_errors: bool = False) -> None
```

V2 の書き戻しを要求します。終了前に `wait=True, check_errors=True` を指定すると処理の完了を待ち、未解決の失敗を検出できます。

### `batch_delete`

```python
def batch_delete(self, keys: list[str]) -> None
```

V1 の単独呼び出しでは確定後にキャッシュへ反映します。[1.8.0rc3](../../site/scale_options.md)では `transaction()` 内でセーブポイントを使い、外側の取引で確定します。RC2 では明示取引の外で呼びます。V2 では削除の書き戻しを予約します。

### `is_cached`

```python
def is_cached(self, key: str) -> bool
```

キーが現在メモリキャッシュに読み込まれているかを確認します。

---

## トランザクション制御

### `begin_transaction`

```python
def begin_transaction(self) -> None
```

V1 の `BEGIN IMMEDIATE` で、親子・孫を含む同じ接続の全テーブルが参加します。入れ子の開始、開始元以外のインスタンスからの確定・取り消し、V2 での開始は `NanaSQLiteTransactionError` になります。

### `commit`

```python
def commit(self) -> None
```

取引を開始したインスタンスで確定します。手動の確定で失敗したら `in_transaction()` を確認し、取引が続いていれば再試行または `rollback()` します。

### `rollback`

```python
def rollback(self) -> None
```

取引を取り消し、同じ接続の全テーブルで値・欠損のキャッシュとフック索引を無効にします。

### `in_transaction`

```python
def in_transaction(self) -> bool
```

明示トランザクション中なら、同じ接続の親・子・孫のいずれでも `True` を返します。

### `transaction`

```python
def transaction(self)
```

正常終了時に確定し、例外が外に出たときは取り消します。確定に失敗して取引が残った場合も、取り消しを試みます。

```python
with db.transaction():
    db["a"] = 1
    db["b"] = 2
```

---

## SQLラッパー (CRUD)

生のSQLを書かずに一般的なSQL操作を安全に行うためのヘルパーメソッドです。

### `sql_insert`

```python
def sql_insert(self, table_name: str, data: dict) -> int
```
指定したテーブルに行を挿入します。
**戻り値:** 挿入された行の `ROWID`。

### `sql_update`

```python
def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple = None) -> int
```
`where` 条件に一致する行を更新します。
**戻り値:** 影響を受けた行数。

### `sql_delete`

```python
def sql_delete(self, table_name: str, where: str, parameters: tuple = None) -> int
```
`where` 条件に一致する行を削除します。
**戻り値:** 影響を受けた行数。

### `upsert`

```python
def upsert(self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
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
def query(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

対象表（省略時は現在の表）の行を辞書のリストで返します。`where` は `WHERE` を除く条件式、`parameters` はプレースホルダーに対応するタプルです。

列名には SQLite の結果メタデータを使います。生成列が途中にある場合も列の位置を保ちます。出力名を固定するには `AS` で別名を指定します。

### `query_with_pagination`

```python
def query_with_pagination(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    offset: int | None = None, group_by: str | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

`query` に `offset` と `group_by` を追加します。`limit` を省いて `offset` だけを指定すると先頭の指定行数を飛ばして残りの全件を返します。ページ順を安定させるには一意に並ぶ `order_by` を指定します。

### `count`

```python
def count(
    self, table_name: str | None = None, where: str | None = None, parameters: tuple | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> int
```

条件に一致する行数を返します。入力した複数の KV キーのうち存在する数を求めるには `count_present` を使います。

### `exists`

```python
def exists(self, table_name: str, where: str, parameters: tuple = None) -> bool
```
条件に一致する行が存在するか効率的に確認します（`SELECT 1 ... LIMIT 1` を使用）。

---

## 直接SQL実行

### `execute`

```python
def execute(self, sql: str, parameters: tuple | None = None) -> apsw.Cursor
```
生のSQLステートメントを実行します。
**戻り値:** `apsw.Cursor` オブジェクト。

### `execute_many`

```python
def execute_many(self, sql: str, parameters_list: list[tuple]) -> None
```
同じSQLステートメントを異なるパラメータで複数回実行します（一括実行）。

### `fetch_one`

```python
def fetch_one(self, sql: str, parameters: tuple = None) -> tuple | None
```
SQLを実行し、最初の行（または `None`）を返します。

### `fetch_all`

```python
def fetch_all(self, sql: str, parameters: tuple = None) -> list[tuple]
```
SQLを実行し、全行を返します。

---

## スキーマ管理

### `create_table`

```python
def create_table(self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str = None) -> None
```
新しいテーブルを作成します。
**例:** `db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")`

### `create_index`

```python
def create_index(self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```
テーブルにインデックスを作成します。

### `alter_table_add_column`

```python
def alter_table_add_column(self, table_name: str, column_name: str, column_type: str, default: Any = None) -> None
```
既存のテーブルにカラムを追加します。

### `drop_table`

```python
def drop_table(self, table_name: str, if_exists: bool = True) -> None
```
テーブルを削除します。

### `drop_index`

```python
def drop_index(self, index_name: str, if_exists: bool = True) -> None
```
インデックスを削除します。

### `list_tables`

```python
def list_tables(self) -> list[str]
```
データベース内の全テーブルのリストを返します。

### `list_indexes`

```python
def list_indexes(self, table_name: str | None = None) -> list[dict]
```

全テーブルの明示的なインデックスを名前順で返します。`table_name` を渡すとその表に限定します。各要素は `name`（索引名）、`table`（表名）、`sql`（定義文）の辞書です。SQLite が自動作成した索引は除きます。

```python
indexes = db.list_indexes("users")
```

### `get_table_schema`

```python
def get_table_schema(self, table_name: str | None = None) -> list[dict]
```

省略時は現在の表について `PRAGMA table_info` の列情報を返します。生成列を含む情報には `PRAGMA table_xinfo` を使います。

### `table_exists`

```python
def table_exists(self, table_name: str) -> bool
```
テーブルが存在するか確認します。

---

## ユーティリティ関数

### `export_table_to_dict`

```python
def export_table_to_dict(self, table_name: str) -> list[dict]
```

生成列も含めて全行を辞書のリストで返します。生成列は挿入時に値を指定できないため、再取り込み前に除いてください。

### `import_from_dict_list`

```python
def import_from_dict_list(self, table_name: str, data_list: list[dict]) -> int
```

挿入した件数を返します。空リストなら 0 です。列順が違っても、全行で同じ列名の集合を使います。空の辞書、列の過不足、`name` と `NAME` のような重複列は書き込み前に `NanaSQLiteValidationError` になります。

### `vacuum`

```python
def vacuum(self) -> None
```
データベースファイルを最適化し、サイズを縮小します（`VACUUM` を実行）。

### `get_db_size`

```python
def get_db_size(self) -> int
```
データベースファイルのサイズをバイト単位で返します。

### `pragma`

```python
def pragma(self, pragma_name: str, value: Any = None) -> Any
```
SQLiteのPRAGMA値を取得または設定します。

### `get_last_insert_rowid`

```python
def get_last_insert_rowid(self) -> int
```
最後に挿入された行の `ROWID` を返します。

---

## 原子的更新 (v1.6.0以降)

`increment` と `patch` は、親子で共有する明示トランザクションがあればその取引に参加します。V2 と `memory_first` では先に書き戻しを待ち、未解決の失敗があると更新を拒否します。

### `increment`

```python
def increment(
    self,
    key: str,
    amount: int | float = 1,
    *,
    field: str | None = None,
    default: int | float | None = None,
) -> Any
```

数値、または辞書のトップレベル数値フィールドを原子的に加算します。キーやフィールドが存在しない場合は `KeyError`、`default` 指定時はその値を初期値として使用します。暗号化、hooks、v2、`memory_first` に対応します。

```python
db["counter"] = 10
db.increment("counter", -1)  # 9

db["user"] = {"score": 5}
db.increment("user", 2, field="score")  # {"score": 7}
```

### `patch`

```python
def patch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

既存の辞書値へ浅いマージを原子的に適用します。キーが存在しない場合は `KeyError` となり、`create=True` の場合だけ新規辞書を作成します。

```python
db["user"] = {"name": "Nana", "active": False}
db.patch("user", {"active": True})
```

## バックアップ & リストア (v1.3.4b1以降)

### `backup`

```python
def backup(
    self,
    dest_path: str,
    *,
    verify: bool = True,
    flush: bool = True,
    allow_incomplete: bool = False,
) -> None
```

APSW の SQLite オンラインバックアップ API を使用して、現在のデータベースをファイルにバックアップします。
バックアップは一時DBに作成され、整合性検証に成功した場合だけ出力先へ原子的に置換されます。
既定では v2 / `memory_first` の保留書き込みを同期flushし、DLQが空であることも確認します。

**パラメータ:**
- `dest_path` (str): バックアップ先のファイルパス。
- `verify` (bool): `PRAGMA integrity_check` を実行する。既定値 `True`。
- `flush` (bool): v2 / `memory_first` の保留書き込みを同期flushする。既定値 `True`。
- `allow_incomplete` (bool): DLQが残る状態のバックアップを許可する。既定値 `False`。

**例外:**
- `NanaSQLiteClosedError`: 接続が閉じられている場合。
- `NanaSQLiteValidationError`: `dest_path` が DB ファイル自身と同一である場合（自己コピー防止）、または `':memory:'` / `'file::memory:...'` などインメモリDB文字列が指定された場合（永続化されないため）。
- `NanaSQLiteDatabaseError`: バックアップ中にエラーが発生した場合。
- `NanaSQLiteLockError`: `lock_timeout` 設定によりロック取得がタイムアウトした場合。

**使用例:**
```python
db = NanaSQLite("app.db")
db["user"] = {"name": "Nana"}
db.backup("app_backup.db")
# app_backup.db に app.db の完全なコピーが保存されます
```

### `restore`

```python
def restore(self, src_path: str) -> None
```

バックアップファイルからデータベースをリストアします。
入力DBを検証してlive WALを含む一貫したスナップショットを作成後、現在の接続を閉じてDBファイルを置換し、
stale な WAL/SHM/journal サイドカーファイル（`-wal`/`-shm`/`-journal`）を削除してから接続を再確立します。
リストア後は子・孫を含めて接続を更新し、キャッシュをクリアします。

**パラメータ:**
- `src_path` (str): リストア元のバックアップファイルパス。

**例外:**
- `NanaSQLiteClosedError`: 接続が閉じられている場合。
- `NanaSQLiteConnectionError`: `.table()` で取得した（接続を所有しない）インスタンスから呼び出した場合。
- `NanaSQLiteTransactionError`: トランザクション中に呼び出した場合。`restore()` を呼ぶ前にコミットまたはロールバックしてください。
- `NanaSQLiteValidationError`: 現在の DB が `':memory:'` または `'file::memory:...'` などのインメモリDBの場合（ファイルによるリストアが不可能なため）。
- `NanaSQLiteDatabaseError`: リストア中にエラーが発生した場合（例：ファイルが存在しない、stale な WAL サイドカーファイルを削除できない場合）。
- `NanaSQLiteLockError`: `lock_timeout` 設定によりロック取得がタイムアウトした場合。

**使用例:**
```python
db = NanaSQLite("app.db")
db["user"] = {"name": "Nana"}
db.backup("snapshot.db")

db["user"] = {"name": "変更後"}
db.restore("snapshot.db")
print(db["user"])  # {'name': 'Nana'}
```

---

## Validkit バリデーション (v1.3.4b2以降)

[validkit-py](https://github.com/disnana/Validkit) を使用したスキーマベースの書き込みバリデーション機能です。

**インストール:**
```bash
pip install nanasqlite[validation]
```

### 基本的な使い方

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"name": v.str(), "age": v.int().range(0, 150)}
db = NanaSQLite("mydata.db", validator=schema)

db["user"] = {"name": "Alice", "age": 30}        # OK
db["user"] = {"name": "Bob", "age": "invalid"}   # → NanaSQLiteValidationError
```

### 自動変換（coerce）

`coerce=True` を指定すると、validkit-py が変換した値（例: `"42"` → `42`）がDBに保存されます。

> **重要 — 2つの設定が必要**: 自動変換を機能させるには以下の両方が必要です。
> 1. スキーマの各フィールドバリデーターに `.coerce()` を呼び出す（例: `v.int().coerce()`）。これにより validkit-py がバリデーション中に型変換を試みます。
> 2. `NanaSQLite`（または `table()`）に `coerce=True` を渡す。これにより NanaSQLite が変換済みの値をDBに保存します。
>
> フィールドに `.coerce()` がない場合、`coerce=True` が設定されていても型が一致しない値はバリデーションエラーになります。

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

# 正しい使い方: フィールドに .coerce() + NanaSQLite に coerce=True
schema = {"age": v.int().coerce(), "score": v.float().coerce()}
db = NanaSQLite("mydata.db", validator=schema, coerce=True)

db["user"] = {"age": "30", "score": "9.5"}
print(db["user"])  # {"age": 30, "score": 9.5}  ← 変換済み

# 誤った使い方: フィールドに .coerce() がない場合は変換されない
schema_bad = {"age": v.int()}  # .coerce() なし
db_bad = NanaSQLite("bad.db", validator=schema_bad, coerce=True)
db_bad["user"] = {"age": "30"}  # → NanaSQLiteValidationError（型不一致）
```

### テーブルごとのバリデーション

```python
from validkit import v
from nanasqlite import NanaSQLite

user_schema = {"name": v.str(), "age": v.int()}
score_schema = {"player": v.str(), "score": v.float().range(0.0, 100.0)}

db = NanaSQLite("app.db")

# テーブルごとに異なるスキーマを適用
users_db = db.table("users", validator=user_schema)
scores_db = db.table("scores", validator=score_schema)

# 親からスキーマを継承したい場合
db2 = NanaSQLite("app2.db", validator=user_schema)
child_db = db2.table("users2")         # 親のスキーマを自動継承
free_db  = db2.table("cache", validator=None)  # バリデーション無効化

# テーブルごとに coerce を設定（フィールドに .coerce() が必要）
coerce_schema = {"age": v.int().coerce()}
coerce_db = db2.table("users3", validator=coerce_schema, coerce=True)
coerce_db["u1"] = {"age": "30"}  # {"age": 30} として保存
```

### batch_update のバリデーション

`validator` を設定している場合、`batch_update()` はDBに触れる前に**全値を一括バリデーション**します。1件でも違反があれば何も書き込まれません（アトミックな失敗保証）。

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"name": v.str(), "age": v.int()}
db = NanaSQLite("batch.db", validator=schema)

try:
    db.batch_update({
        "u1": {"name": "Alice", "age": 30},
        "u2": {"name": "Bob", "age": "bad"},  # スキーマ違反
    })
except NanaSQLiteValidationError:
    print("u1" in db)  # False — 何も書き込まれていない
```

### 機能フラグの確認

```python
from nanasqlite import HAS_VALIDKIT

if HAS_VALIDKIT:
    print("validkit-py が利用可能です")
else:
    print("validkit-py は未インストールです")
```

### バリデーションエラーの処理

```python
from nanasqlite import NanaSQLite, NanaSQLiteValidationError
from validkit import v

schema = {"name": v.str(), "score": v.int().range(0, 100)}
db = NanaSQLite("game.db", validator=schema)

try:
    db["player1"] = {"name": "Alice", "score": 150}  # range 違反
except NanaSQLiteValidationError as e:
    print(f"バリデーションエラー: {e}")
    # DB には書き込まれていない
```

---

## Pydantic サポート

### `set_model`

```python
def set_model(self, key: str, model: Any) -> None
```
Pydanticモデルをシリアライズして保存します。

### `get_model`

```python
def get_model(self, key: str, model_class: type = None) -> Any
```
Pydanticモデルを取得してデシリアライズします。
