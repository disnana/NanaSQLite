# AsyncNanaSQLite API リファレンス

非同期版 `AsyncNanaSQLite` の主要なメソッドとオプションを紹介します。

## クラス: `AsyncNanaSQLite`

```python
class AsyncNanaSQLite
```

`NanaSQLite` の非同期ラッパーです。SQLite の操作をワーカーに委ね、条件を満たすキャッシュヒットは直接返します。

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
    strict_sql_validation: bool = True,
    validator: Any | None = None,
    coerce: bool = False,
    v2_mode: bool = False,
    v2_config: V2Config | None = None,
    *,
    json_backend: Literal["auto", "json", "orjson"] = "auto",
    temp_store: Literal["default", "file", "memory"] | None = None,
    **kwargs: Any,
) -> None
```

AsyncNanaSQLiteインターフェースを初期化します。

`json_backend` と `temp_store` はキーワード専用です。`ttl_scope` や `cache_strategy` などのキャッシュ設定は `**kwargs` で受け取ります。

**パラメータ:**

- `db_path` (str): SQLiteデータベースファイルのパス。
- `table` (str, 任意): ストレージに使用するテーブル名。デフォルトは `"data"`。
- `json_backend`（キーワード専用、1.8.0rc2）— 既定の `"auto"` は `orjson` をインポートできればそれを使い、なければ標準の `json` を使います。`"json"` と `"orjson"` を明示できます。
- [1.8.0rc3 の `temp_store`](../../site/scale_options.md) は `"default"`（SQLite のビルド時の既定）、`"file"`、`"memory"` を指定できます。既定の `None` は主接続で `optimize=True` なら MEMORY、`False` なら設定を変更しません。非同期の読み取りプールでは `None` の場合に常に MEMORY、明示時には主接続と同じ値を使います。復元時も新しい接続に適用します。未知の値は `NanaSQLiteValidationError` になります。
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

### `json_backend`

```python
db.json_backend
```

**読み取り専用（1.8.0rc2）**。選択された `"json"` または `"orjson"` を返します。`table()` で作った子テーブルも親の選択を継承します。`HAS_ORJSON` はインポート可否だけを示します。作成時に指定した `"orjson"` を利用できない場合は `ImportError`、無効な指定なら `NanaSQLiteValidationError` が発生します。標準の `json` の使用例とセキュリティ勧告は [JSON バックエンドの選択](../../site/json_compatibility.md)を参照してください。

---

## コアメソッド

### `close`

```python
async def close(self) -> None
```

データベース接続を閉じ、スレッドプールをシャットダウンします。

### `table`

```python
async def table(
    self,
    table_name: str,
    validator: Any | None = ...,
    coerce: bool = ...,
    hooks: list[NanaHook] | None = ...,
    warn_duplicate_table_instance: bool = ...,
    *,
    ttl_scope: Literal["cache", "database"] | None = None,
) -> AsyncNanaSQLite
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

### `avalues`

```python
async def avalues(self) -> list[Any]
```

全件の値をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `values` でも呼べます。

### `aitems`

```python
async def aitems(self) -> list[tuple[str, Any]]
```

全件のキーと値の組をリストで返します。各値に `after_read` を適用します。変換前の値は `await db.to_dict()` または `await db.copy()` で取得できます。 `items` でも呼べます。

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
async def refresh(self, key: str | None = None) -> None
```

`key` を指定すると、そのキーのキャッシュを更新します。`memory_first` では保留中の書き込みを反映してから再取得します。引数を省略するとキャッシュをクリアします。

### `get_fresh`

```python
async def get_fresh(self, key: str, default: Any = None) -> Any
```
非同期でDBから最新データを取得します。

### `put_if_absent`

```python
async def put_if_absent(self, key: str, value: Any) -> bool
```

キーがなければ SQLite で原子的に挿入して `True` を返します。既存キーには `False` を返し、保存済みの `None` も保持します。候補値は衝突時も事前にシリアライズします。キー以外の制約違反はエラーです。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。 投入後にキャンセルしても書き込みが完了する場合があるため、再送前に結果を確認してください。

```python
created = await db.put_if_absent("job:01", {"state": "ready"})
```

非同期版は `aput_if_absent` でも呼び出せます。

### `count_present`

```python
async def count_present(self, keys: list[str], *, chunk_size: int = 900) -> int
```

同じ読み取り時点で、保存済みのキーに一致する異なる入力文字列の数を返します。空なら 0、重複は 1 回、保存済み `None` も 1 件です。`NOCASE` で `"Alice"` と `"alice"` が同じ行に一致すると 2 件です。`chunk_size` は 1〜900 の整数で、接続の変数上限に合わせて縮小します。値のデコード、結果辞書の作成、キャッシュ更新を省きます。暗号化 DB でも使えます。

即時保存の V1 で、無制限キャッシュまたは LRU を使います。TTL、フック、`validator`、V2、`memory_first` では `NanaSQLiteValidationError`、同じ接続に進行中の取引や読み取り中のカーソルがある場合は `NanaSQLiteTransactionError` になります。

```python
present = await db.count_present(["job:01", "job:01", "job:02"])
```

非同期版は `acount_present` でも呼び出せます。

### `find_items_by`

```python
async def find_items_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[tuple[str, Any]]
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

### `find_by`

```python
async def find_by(self, path: str, value: str | int | float | None, *, limit: int = 100, after_key: str | None = None) -> list[str]
```

平文 JSON の条件に一致するキーを昇順で返します。文書が必要なら `find_items_by` で同じ時点の値も取得できます。書き戻し中の値を含めるには、先に `await db.flush(wait=True, check_errors=True)` を呼びます。

`None` は JSON の `null` とパス欠落の両方に一致し、真偽値と数値の 0/1 は区別します。`limit` は 0 以上の整数で、0 なら空リストです。`after_key` 自体は含みません。ページ間の更新は結果に影響します。

### `create_json_index`

```python
async def create_json_index(self, path: str, *, order_by_key: bool = True, include_type: bool = False) -> str
```

平文 JSON のパス（例 `"$.state"`）に式インデックスを作成し、名前を返します。`order_by_key=True` でキーの順序も、`include_type=True` で JSON 型も索引に含めます。頻繁に同じパスで絞り込む場合は、読み取り時間と索引の容量・書き込み費用を比べてください。

### `iter_keys`

```python
async def iter_keys(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[str]
```

保存済みのキーを昇順で返します。`batch_size` は正の整数です。再開するには最後に処理したキーを `after_key` に渡します。そのキーは含みません。値の取得・復号、読み取りフック、キャッシュ登録を省きます。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。 `aiter_keys` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。

```python
async for key in db.iter_keys(batch_size=250, after_key="job:01"):
    print(key)
```

### `aiter_items`

```python
async def aiter_items(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[tuple[str, Any]]
```

キーと値をキー昇順でページごとに読み取ります。値を復号し、`after_read` を適用します。キャッシュには登録しません。

V2 では開始時に書き戻し、未解決の失敗が残ると `NanaSQLiteDatabaseError` になります。ページ間で更新が見えるため、時点を固定した出力には検証済みのバックアップを使います。

1.8.0rc3 では `after_key` に最後に処理したキーを渡すと、その次から再開できます。既定の `None` は先頭です。 `iter_items` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。

### `aiter_values`

```python
async def aiter_values(self, batch_size: int = 1000, *, after_key: str | None = None) -> AsyncIterator[Any]
```

[1.8.0rc3 で追加](../../site/scale_options.md)。ページ単位で読み込み、復号と `after_read` を適用した値をキー昇順で一つずつ返します。重複も保持します。キャッシュに追加しません。`after_key` は境界のキーを含みません。再開位置を記録するときは `aiter_items` を使います。V2 では開始時に書き戻します。ページの間に変更が見える場合があります。 `iter_values` も同じ非同期イテレーターを返します。`await` を付けずに `async for` で使います。

### `get_admission_stats`

```python
def get_admission_stats(self) -> dict[str, int | float | None]
```

[1.8.0rc3 で追加](../../site/scale_options.md)。親子で共有する実行枠の統計を、所有イベントループから `await` なしで取得します。戻り値は辞書のコピーです。

- `max_pending_operations` と `admission_timeout` は設定値、`waiting` は枠待ち、`active` は投入済みで未完了の現在数です。
- `admitted` は投入累計、`timed_out` は受付枠の期限切れ累計です。即時拒否を含み、取引開始・復元前の先行処理待ちは除きます。
- `cancelled_waiting` と `cancelled_active` は受付待ち中・投入後の呼び出し元のキャンセル累計です。投入後は処理が続く場合があります。

取引や復元を含め、ワーカーに渡す仕事を一つずつ数えます。初期化、終了、キャッシュだけの読み取りは除きます。

### `get_cache_stats`

```python
async def get_cache_stats(self) -> dict[str, Any]
```

このインスタンスで現在有効なキャッシュの件数を返します。キーや値、累積ヒット率は含みません。SQLite の保存行を読み込まず、キャッシュ内容や LRU 順も変えません。TTL と LRU では件数に比例した走査が発生する場合があります。 初回呼び出しでは通常の初期化が行われます。

- `strategy` は `"unbounded"`、`"lru"`、`"ttl"` のいずれかで、`capacity` は設定した件数上限です。上限未指定は `None` です。
- `entries` は、`None` を含む保存値の件数 `positive_entries` と、欠損を記憶した件数 `negative_entries` の合計です。期限切れは除きます。`"unbounded"` に `cache_size` を設定した場合、欠損の記録には別の上限があります。
- `ttl_seconds` は秒数、`ttl_scope` は `"cache"` または `"database"` です。TTL 以外では両方 `None` です。

非同期版は `aget_cache_stats` でも呼び出せます。

### `batch_update`

```python
async def batch_update(self, mapping: dict[str, Any]) -> None
```

全件を検証・変換した後、V1 では一つの取引で保存します。[1.8.0rc3](../../site/scale_options.md)では `transaction()` 内でセーブポイントを使い、親子の変更を外側の取引で確定できます。RC2 では明示取引の外で呼びます。V2 と `memory_first` では一括で書き戻しを受け付けますが、ディスクへの保存は複数回のコミットに分かれたり、失敗したりすることがあります。`await db.flush(wait=True, check_errors=True)` で結果を確認します。

非同期版は `abatch_update` でも呼び出せます。

### `batch_update_partial`

```python
async def batch_update_partial(self, mapping: dict[str, Any]) -> dict[str, str]
```

検証やシリアライズに失敗したキーを除外し、受け付けた分を一括処理します。拒否したキーと理由の辞書を返します。V2 の書き戻し結果は別途 `flush` で確認します。

[1.8.0rc3 の V1](../../site/scale_options.md) では `transaction()` 内でも採用分をセーブポイントで処理します。拒否だけでは外側の取引は取り消されません。RC2 では明示取引の外で呼びます。

TTL なしで組み込みの `UniqueHook("email", use_index=True)` だけを使う場合、新規の文字列キーに文字列の `email` を含む辞書を複数登録すると、既存値を一度集計して重複検査に再利用できます。先に受け付けた値が優先されます。既存キーの更新や型が混在する場合は通常の検査を使います。別接続も含めて一意性を保証するには SQL の `UNIQUE` 制約を使います。

非同期版は `abatch_update_partial` でも呼び出せます。

### `flush`

```python
async def flush(self, wait: bool = False, *, check_errors: bool = False) -> None
```

V2 の書き戻しを要求します。終了前に `wait=True, check_errors=True` を指定すると処理の完了を待ち、未解決の失敗を検出できます。

非同期版は `aflush` でも呼び出せます。

### `batch_delete`

```python
async def batch_delete(self, keys: list[str]) -> None
```

V1 の単独呼び出しでは確定後にキャッシュへ反映します。[1.8.0rc3](../../site/scale_options.md)では `transaction()` 内でセーブポイントを使い、外側の取引で確定します。RC2 では明示取引の外で呼びます。V2 では削除の書き戻しを予約します。

非同期版は `abatch_delete` でも呼び出せます。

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

数値または辞書のトップレベルの数値フィールドに原子的に加算します。`default` に初期値を指定せず、キーやフィールドがない場合は `KeyError` になります。

`increment` と `patch` は、親子で共有する明示トランザクションがあればその取引に参加します。V2 と `memory_first` では先に書き戻しを待ち、未解決の失敗があると更新を拒否します。

### `apatch`（エイリアス: `patch`）

```python
async def apatch(self, key: str, changes: dict[str, Any], *, create: bool = False) -> Any
```

辞書に浅いマージを原子的に適用します。キーがない場合は `create=True` を指定しなければ `KeyError` になります。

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

データベースのバックアップを作成します。既定では保留分の書き戻しを待ち、未解決の失敗がないこととバックアップの整合性を確認してから出力先ファイルを置換します。

### `arestore`

```python
async def arestore(self, source_path: str) -> None
```

`source_path` のバックアップからファイル DB を復元します。取引と走査を終了して他のクライアントを閉じ、親で `await db.arestore(source_path)` を実行します。子・孫も新しい接続を使い、キャッシュをクリアします。[1.8.0rc3](../../site/rc3.md) では受付済みの処理が終わってから読み取りプールを閉じ、復元後に作り直します。

- 子での呼び出しは `NanaSQLiteConnectionError`、取引中の呼び出しと復元中の新規操作は `NanaSQLiteTransactionError` になります。
- 投入前に `admission_timeout` が切れると `asyncio.TimeoutError` が発生し、復元は始まりません。投入後のキャンセルでは処理の終了を待ちます。再試行の前に復元結果を確認してください。
- プールの再作成に失敗して `NanaSQLiteConnectionError` が発生したらクライアントを閉じて開き直してください。RC2 の回避策は[非同期ガイド](../../site/async_guide.md)を参照してください。

### `abatch_get`

```python
async def abatch_get(self, keys: list[str]) -> dict[str, Any]
```

キャッシュを優先し、不足分をまとめて取得します。1 回の呼び出しでも異なる時点の値が混ざる場合があります。

### `abatch_get_snapshot`

```python
async def abatch_get_snapshot(self, keys: list[str], *, require_all: bool = False, chunk_size: int = 900) -> dict[str, Any]
```

**1.8.0rc2（リリース候補）**。SQL が複数に分かれても、最初の読み取り時点の値を返します。アプリケーションのキャッシュは参照も更新もしません。結果の辞書には存在するキーだけが 1 回ずつ入ります。キーの順序は保証されません。保存した JSON の `null` は `None` になります。`require_all=True` を指定すると、入力順で最初の欠損キーに対して `KeyError` が発生します。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。

### `abatch_contains_snapshot`

```python
async def abatch_contains_snapshot(self, keys: list[str], *, chunk_size: int = 900) -> dict[str, bool]
```

**1.8.0rc2（リリース候補）**。値のデコードとキャッシュ操作を省き、同じ読み取り時点でのキーの有無を返します。重複は 1 件にまとまり、キーの順序は保証されません。保存した `None` は `True`、欠損は `False` です。`chunk_size`（1〜900 の整数）でクエリごとのキー数を制限できます。

```python
flags = await db.abatch_contains_snapshot(["tax", "discount"])
```

v1 の即時保存を使い、同じ接続でのトランザクションとカーソルの読み取りを終了してから呼び出してください。対応する設定、例外、使用例は[スナップショット読み取り](../../site/snapshot_reads.md)を参照してください。

照合順序が `NOCASE` の場合も、結果のキーには入力した表記を使います。`"Alice"` と `"alice"` が同じ保存行に一致しても、結果は 2 件です。

---

## トランザクション制御

### `begin_transaction`

```python
async def begin_transaction(self) -> None
```

V1 の `BEGIN IMMEDIATE` で、親子・孫を含む同じ接続の全テーブルが参加します。入れ子の開始、開始元以外のインスタンスからの確定・取り消し、V2 での開始は `NanaSQLiteTransactionError` になります。

開始前に受付済みの処理を待ちます。開始中と取引中は開始タスクから直接 `await` します。`gather` や `create_task` による別タスクから同じ接続を使うと、キャッシュヒットでも `NanaSQLiteTransactionError` になります。並行実行には別接続を使います。

### `commit`

```python
async def commit(self) -> None
```

取引を開始したインスタンスで確定します。手動の確定で失敗したら `in_transaction()` を確認し、取引が続いていれば再試行または `rollback()` します。 キャンセル時も確定済みの場合があります。再送前に結果を確認します。

### `rollback`

```python
async def rollback(self) -> None
```

取引を取り消し、同じ接続の全テーブルで値・欠損のキャッシュとフック索引を無効にします。 手動で開始したタスクが取引を残して終了した場合は、別タスクから開始元のインスタンスで取り消せます。

### `in_transaction`

```python
async def in_transaction(self) -> bool
```

明示トランザクション中なら、同じ接続の親・子・孫のいずれでも `True` を返します。

### `transaction`

```python
def transaction(self)
```

正常終了時に確定し、例外が外に出たときは取り消します。確定に失敗して取引が残った場合も、取り消しを試みます。 キャンセルがブロックから外に出た場合も、受付済みの処理を待ってから取り消します。後始末は `admission_timeout` の対象外です。開始したタスクで直接 `await` してください。

```python
async with db.transaction():
    await db.aset("a", 1)
    await db.aset("b", 2)
```

---

## クエリ & SQL

以下は非同期で直接使える SQL 操作です。存在確認には `await db.fetch_one("SELECT 1 FROM users WHERE id = ?", (1,))` の結果が `None` かどうかを確認します。表全体は `await db.query("users")` で取得できます。

### `query`

```python
async def query(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

対象表（省略時は現在の表）の行を辞書のリストで返します。`where` は `WHERE` を除く条件式、`parameters` はプレースホルダーに対応するタプルです。

列名には SQLite の結果メタデータを使います。生成列が途中にある場合も列の位置を保ちます。出力名を固定するには `AS` で別名を指定します。

非同期版は `aquery` でも呼び出せます。

### `query_with_pagination`

```python
async def query_with_pagination(
    self, table_name: str | None = None, columns: list[str] | None = None,
    where: str | None = None, parameters: tuple | None = None,
    order_by: str | None = None, limit: int | None = None,
    offset: int | None = None, group_by: str | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> list[dict]
```

`query` に `offset` と `group_by` を追加します。`limit` を省いて `offset` だけを指定すると先頭の指定行数を飛ばして残りの全件を返します。ページ順を安定させるには一意に並ぶ `order_by` を指定します。

非同期版は `aquery_with_pagination` でも呼び出せます。

### `execute` (エイリアス: `aexecute`)
```python
async def execute(self, sql: str, parameters: tuple | None = None) -> Any
```

### `execute_many` (エイリアス: `aexecute_many`)
```python
async def execute_many(self, sql: str, parameters_list: list[tuple]) -> None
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
async def sql_update(self, table_name: str, data: dict, where: str, parameters: tuple | None = None) -> int
```

### `sql_delete` (エイリアス: `asql_delete`)
```python
async def sql_delete(self, table_name: str, where: str, parameters: tuple | None = None) -> int
```

### `upsert`

```python
async def upsert(self, table_name: str | Any = None, data: Any = None, conflict_columns: list[str] | None = None) -> int | None
```

既存の SQL 表名と列の辞書を渡すと、`conflict_columns` 指定時には対象の一意制約に対して他の列を更新します。更新列がなければ衝突時は `DO NOTHING` です。指定を省略すると `INSERT OR REPLACE` を使うため、既存行が置き換わり ROWID が変わる場合があります。

挿入・更新した行の ROWID（AFTER トリガー実行前）を返します。`DO NOTHING` では 0、`WITHOUT ROWID` など行 ID を参照できない表では `None` です。既存の表名と辞書の組に該当しない 2 引数の呼び出しは、値が `None` 以外なら KV 保存になり `None` を返します。KV に明示的に保存するには `await db.aset(key, value)` を使います。

```python
await db.create_table("users", {"id": "INTEGER", "name": "TEXT"}, primary_key="id")
rowid = await db.upsert("users", {"id": 1, "name": "Nana"}, conflict_columns=["id"])
```

非同期版は `aupsert` でも呼び出せます。

### `count`

```python
async def count(
    self, table_name: str | None = None, where: str | None = None, parameters: tuple | None = None,
    strict_sql_validation: bool | None = None, allowed_sql_functions: list[str] | None = None,
    forbidden_sql_functions: list[str] | None = None, override_allowed: bool = False,
) -> int
```

条件に一致する行数を返します。入力した複数の KV キーのうち存在する数を求めるには `count_present` を使います。

非同期版は `acount` でも呼び出せます。

### `create_table`
```python
async def create_table(self, table_name: str, columns: dict, if_not_exists: bool = True, primary_key: str | None = None) -> None
```

### `drop_table`
```python
async def drop_table(self, table_name: str, if_exists: bool = True) -> None
```

### `create_index`
```python
async def create_index(self, index_name: str, table_name: str, columns: list[str], unique: bool = False, if_not_exists: bool = True) -> None
```

### `drop_index`
```python
async def drop_index(self, index_name: str, if_exists: bool = True) -> None
```

### `aalter_table_add_column`

```python
async def aalter_table_add_column(self, table_name: str, column_name: str, column_type: str) -> None
```

既存の表に列を追加します。

### `aget_table_schema`

```python
async def aget_table_schema(self, table_name: str | None = None) -> list[dict]
```

省略時は現在の表について `PRAGMA table_info` の列情報を返します。生成列を含む情報には `PRAGMA table_xinfo` を使います。

### `list_tables`
```python
async def list_tables(self) -> list[str]
```

### `table_exists`
```python
async def table_exists(self, table_name: str) -> bool
```

### `alist_indexes`

```python
async def alist_indexes(self, table_name: str | None = None) -> list[dict[str, Any]]
```

全テーブルの明示的なインデックスを名前順で返します。`table_name` を渡すとその表に限定します。各要素は `name`（索引名）、`table`（表名）、`sql`（定義文）の辞書です。SQLite が自動作成した索引は除きます。

```python
indexes = await db.alist_indexes("users")
```

### `vacuum`
```python
async def vacuum(self) -> None
```

### `apragma`

```python
async def apragma(self, pragma_name: str, value: Any = None) -> Any
```

SQLite の PRAGMA を読み書きします。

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

取得した同期インスタンスを別タスクや別スレッドと共有しないでください。明示トランザクションのタスク管理は、この同期ハンドルを直接使う処理には適用されません。
