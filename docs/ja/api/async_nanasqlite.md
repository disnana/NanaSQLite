# AsyncNanaSQLite API リファレンス

非同期版 `AsyncNanaSQLite` クラスの完全なドキュメントです。

## クラス: `AsyncNanaSQLite`

```python
class AsyncNanaSQLite
```

`NanaSQLite` の非ブロッキング非同期ラッパーです。
すべてのデータベース操作をスレッドプールエグゼキュータに委譲し、メインの `asyncio` イベントループが決してブロックされないようにします。これはFastAPIやdiscord.pyボットのような高並行性アプリケーションに不可欠です。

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
    max_workers: int = 5,
    thread_name_prefix: str = "AsyncNanaSQLite",
    strict_sql_validation: bool = True,
    allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None,
    max_clause_length: int | None = 1000,
    read_pool_size: int = 0,
    lock_timeout: float | None = None,
    validator: Any | None = None,
    coerce: bool = False,
    *,
    json_backend: Literal["auto", "json", "orjson"] = "auto",
)
```

AsyncNanaSQLiteインターフェースを初期化します。

**パラメータ:**

- `db_path` (str): SQLiteデータベースファイルのパス。
- `table` (str, 任意): ストレージに使用するテーブル名。デフォルトは `"data"`。
- `json_backend`（キーワード専用、1.8.0.dev0）— 既定の `"auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を明示できます。
- `max_workers` (int, 任意): スレッドプールの最大スレッド数。デフォルトは `5`。
  - 読み取り負荷が高い並行処理の場合、この値を増やします。
- `read_pool_size` (int, 任意): 専用の読み取り専用接続プールのサイズ。デフォルトは `0`（無効）。
  - これを有効にする（例: `read_pool_size=4`）と、書き込みロックをバイパスして並列読み取りが可能になります。
- `lock_timeout` (float | None, 任意): 内部ロック取得の最大待機秒数。指定時間内にロックを取得できない場合は `NanaSQLiteLockError` を送出します。`None`（デフォルト）は無制限待機。サブテーブルは親の設定を継承します。
- `strict_sql_validation` など: `NanaSQLite` と同じセキュリティパラメータ。
- `validator` (dict | Schema | None, 任意): validkit-py のバリデーションスキーマ。`NanaSQLite` の `validator` と同じ動作をします。書き込み時にスキーマ検証を行い、違反時は `NanaSQLiteValidationError` を送出します。使用には `pip install nanasqlite[validation]` が必要です。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、validkit-py の変換済みの値をDBに保存します。**注意**: スキーマの各フィールドバリデーターに `.coerce()` が必要です（例: `v.int().coerce()`）。`validator` が設定されている場合のみ有効。デフォルトは `False`。(v1.3.4b2以降)

### `json_backend`

```python
db.json_backend
```

**読み取り専用（1.8.0.dev0）**。選択された `"json"` または `"orjson"` を返します。`table()` で作った子テーブルも親の選択を継承します。`HAS_ORJSON` はインポート可否だけを示します。作成時に指定した `"orjson"` を利用できない場合は `ImportError`、無効な指定なら `NanaSQLiteValidationError` が発生します。標準の `json` の使用例とセキュリティ勧告は [JSON バックエンドの選択](../../site/json_compatibility.md)を参照してください。

---

## コアメソッド

### `close`

```python
async def close(self) -> None
```

データベース接続を閉じ、スレッドプールをシャットダウンします。

### `table`

```python
async def table(self, table_name: str,
                validator: Any | None = ...,
                coerce: bool = ...,
                warn_duplicate_table_instance: bool | None = ...) -> AsyncNanaSQLite
```

サブテーブル用の新しい `AsyncNanaSQLite` インスタンスを非同期に作成します。
スレッドプールと接続は親と共有されます。

**パラメータ:**
- `table_name` (str): サブテーブルの名前。
- `validator` (dict | Schema | None, 任意): このサブテーブル用の validkit-py スキーマ。省略時は親インスタンスのスキーマを自動継承。`None` を明示すると無効化。(v1.3.4b2以降)
- `coerce` (bool, 任意): `True` の場合、このサブテーブルで自動変換を有効にします。省略時は親インスタンスの設定を引き継ぎます。(v1.3.4b2以降)
- `warn_duplicate_table_instance` (bool | None, 任意): 同じDB・同じテーブルを指す生存中の `table()` インスタンスがある場合に警告します。意図的な場合は `False` を渡します。(v1.5.8以降)

**キャッシュ整合性の注意:** 同じサブテーブルに対する複数の生存中インスタンスは独立したキャッシュを持つため、古い値を観測する可能性があります。可能な限り1つのテーブルインスタンスを再利用してください。

---

## 非同期辞書インターフェース

これらのメソッドは標準の辞書操作をミラーリングしていますが、`async` です。

### `aget` (エイリアス: `get`)
```python
async def aget(self, key: str, default: Any = None) -> Any
```
非同期で値を取得します。

### `aset`
```python
async def aset(self, key: str, value: Any) -> None
```
非同期で値を設定します。

### `adelete`
```python
async def adelete(self, key: str) -> None
```
非同期でキーを削除します。

### `acontains` (エイリアス: `contains`)
```python
async def acontains(self, key: str) -> bool
```
非同期で存在確認を行います。

### `alen`
```python
async def alen(self) -> int
```
非同期でアイテム数を返します。

### `akeys` (エイリアス: `keys`)
```python
async def akeys(self) -> list[str]
```
非同期で全キーを返します。

### `avalues` (エイリアス: `values`)
```python
async def avalues(self) -> list[Any]
```
非同期で全値を返します。

### `aitems` (エイリアス: `items`)
```python
async def aitems(self) -> list[tuple[str, Any]]
```
非同期で全アイテムを返します。

### `aupdate`
```python
async def aupdate(self, mapping: dict = None, **kwargs) -> None
```
非同期で複数キーを更新します。

### `aclear`
```python
async def aclear(self) -> None
```
非同期でデータベースを実質的に空にします。

### `apop`
```python
async def apop(self, key: str, *args) -> Any
```
非同期で値をポップします。

### `asetdefault`
```python
async def asetdefault(self, key: str, default: Any = None) -> Any
```
非同期でデフォルト値を設定します。

---

## データ管理

### `load_all`

```python
async def load_all(self) -> None
```
非同期で全データをメモリに読み込みます。

### `refresh`

```python
async def refresh(self, key: str = None) -> None
```
非同期でキャッシュをリフレッシュします。

### `get_fresh`

```python
async def get_fresh(self, key: str, default: Any = None) -> Any
```
非同期でDBから最新データを取得します。

### `batch_update`

```python
async def batch_update(self, mapping: dict[str, Any]) -> None
```
非同期の一括更新。バリデーターが設定されている場合、全値を事前検証し、1件でも失敗すると全件が拒否されます。

### `batch_update_partial`

```python
async def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```
非同期の一括更新（部分成功モード）。バリデーションまたはシリアライズに失敗したキーのみを拒否し、正常なキーは保存します。

**戻り値:** 拒否されたキーとエラーメッセージの辞書

### `batch_delete`

```python
async def batch_delete(self, keys: list[str]) -> None
```
非同期の一括削除。

### `aincrement`（エイリアス: `increment`）

```python
async def aincrement(
    self,
    key: str,
    amount: int | float = 1,
    *,
    field: str | None = None,
    default: int | float | None = None,
) -> Any
```

同期版 `increment()` と同じ原子的更新をexecutor上で実行します。

### `apatch`（エイリアス: `patch`）

```python
async def apatch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

同期版 `patch()` と同じ浅い辞書マージをexecutor上で実行します。

### `abackup`

```python
async def abackup(
    self,
    target_path: str,
    *,
    verify: bool = True,
    flush: bool = True,
    allow_incomplete: bool = False,
) -> None
```

同期版 `backup()` と同じ安全なバックアップ処理を非同期で実行します。

### `abatch_get`

```python
async def abatch_get(self, keys: list[str]) -> dict[str, Any]
```

キャッシュを優先し、不足分をまとめて取得します。1 回の呼び出しでも異なる時点の値が混ざる場合があります。

### `abatch_get_snapshot`

```python
async def abatch_get_snapshot(self, keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0.dev0（未リリース）**。SQL が複数に分かれても、最初の読み取り時点の値を返します。アプリケーションのキャッシュは参照も更新もしません。結果の辞書には存在するキーだけが 1 回ずつ入ります。キーの順序は保証されません。保存した JSON の `null` は `None` になります。`require_all=True` を指定すると、入力順で最初の欠損キーに対して `KeyError` が発生します。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

### `abatch_contains_snapshot`

```python
async def abatch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0.dev0（未リリース）**。値のデコードとキャッシュ操作を省き、同じ読み取り時点でのキーの有無を返します。重複は 1 件にまとまり、キーの順序は保証されません。保存した `None` は `True`、欠損は `False` です。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
flags = await db.abatch_contains_snapshot(["tax", "discount"])
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

---

## トランザクション制御

### `begin_transaction`

```python
async def begin_transaction(self) -> None
```
トランザクションを開始します。

### `commit`

```python
async def commit(self) -> None
```
トランザクションをコミットします。

### `rollback`

```python
async def rollback(self) -> None
```
トランザクションをロールバックします。

### `in_transaction`

```python
async def in_transaction(self) -> bool
```
トランザクション状態を確認します。

### `transaction`

```python
def transaction(self)
```
トランザクション用の非同期コンテキストマネージャです。

```python
async with db.transaction():
    await db.aset("a", 1)
```

---

## クエリ & SQL

`NanaSQLite` で利用可能なすべてのSQLおよびクエリメソッドは、ここで `async` メソッドとして利用可能です。

### `query` (エイリアス: `aquery`)
```python
async def query(self, table_name: str, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int | None = None) -> list[dict]
```

### `query_with_pagination` (エイリアス: `aquery_with_pagination`)
```python
async def query_with_pagination(self, table_name: str, columns: list[str] | None = None, where: str | None = None, parameters: tuple | None = None, order_by: str | None = None, limit: int = 20, offset: int = 0, group_by: str | None = None) -> list[dict]
```

### `execute` (エイリアス: `aexecute`)
```python
async def execute(self, sql: str, parameters: tuple | None = None) -> Any
```

### `execute_many` (エイリアス: `aexecute_many`)
```python
async def execute_many(self, sql: str, parameters: list[tuple]) -> None
```

### `fetch_all` (エイリアス: `afetch_all`)
```python
async def fetch_all(self, sql: str, parameters: tuple | None = None) -> list[tuple]
```

### `fetch_one` (エイリアス: `afetch_one`)
```python
async def fetch_one(self, sql: str, parameters: tuple | None = None) -> tuple | None
```

### `sql_insert` (エイリアス: `asql_insert`)
```python
async def sql_insert(self, table_name: str, data: dict) -> int
```

### `sql_update` (エイリアス: `asql_update`)
```python
async def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple | None = None) -> None
```

### `sql_delete` (エイリアス: `asql_delete`)
```python
async def sql_delete(self, table_name: str, where: str, parameters: tuple | None = None) -> None
```

### `upsert` (エイリアス: `aupsert`)
```python
async def upsert(self, table_name: str, data: dict, unique_keys: list[str]) -> None
```

### `count` (エイリアス: `acount`)
```python
async def count(self, table_name: str, where: str | None = None, parameters: tuple | None = None) -> int
```

### `exists` (エイリアス: `aexists`)
```python
async def exists(self, table_name: str, where: str, parameters: tuple | None = None) -> bool
```

### `create_table`
```python
async def create_table(self, table_name: str, schema: dict[str, str]) -> None
```

### `drop_table`
```python
async def drop_table(self, table_name: str) -> None
```

### `create_index`
```python
async def create_index(self, index_name: str, table_name: str, columns: list[str], unique: bool = False) -> None
```

### `drop_index`
```python
async def drop_index(self, index_name: str) -> None
```

### `alter_table_add_column`
```python
async def alter_table_add_column(self, table_name: str, column_name: str, column_type: str) -> None
```

### `get_table_schema`
```python
async def get_table_schema(self, table_name: str) -> list[dict]
```

### `list_tables`
```python
async def list_tables(self) -> list[str]
```

### `table_exists`
```python
async def table_exists(self, table_name: str) -> bool
```

### `list_indexes`
```python
async def list_indexes(self, table_name: str | None = None) -> list[dict]
```

### `vacuum`
```python
async def vacuum(self) -> None
```

### `get_db_size`
```python
async def get_db_size(self) -> int
```

### `export_table_to_dict`
```python
async def export_table_to_dict(self, table_name: str) -> dict[str, Any]
```

### `import_from_dict_list`
```python
async def import_from_dict_list(self, table_name: str, data: list[dict], unique_keys: list[str] = None) -> None
```

### `get_last_insert_rowid`
```python
async def get_last_insert_rowid(self) -> int
```

### `pragma`
```python
async def pragma(self, name: str, value: Any = None) -> Any
```

---

## Pydantic サポート

### `set_model`

```python
async def set_model(self, key: str, model: Any) -> None
```

### `get_model`

```python
async def get_model(self, key: str, model_class: type = None) -> Any
```

---

## 上級者向け

### `sync_db`

```python
@property
def sync_db(self) -> NanaSQLite | None
```
内部の同期 `NanaSQLite` インスタンスへのアクセス。
**警告**: 非同期関数から `sync_db` のメソッドを呼び出すと、イベントループがブロックされます。注意して使用してください。
