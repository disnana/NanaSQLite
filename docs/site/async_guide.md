# 非同期サポート クイックガイド

明示的な取引は親子とも開始したタスクで実行します。[RC2 から 1.8.0 への移行](./upgrade_1_8.md)

## なぜ非同期が必要なのか？

従来の同期版`NanaSQLite`は、データベース操作が完了するまで処理をブロックします。これは通常のPythonアプリケーションでは問題ありませんが、以下のような非同期アプリケーションでは問題になります：

- **FastAPI, Quart, Sanic**: 非同期Webフレームワーク
- **aiohttp**: 非同期HTTPクライアント/サーバー
- **Discord.py, Telegram Bot API**: 非同期ボット
- **その他asyncioベースのアプリケーション**

これらのアプリケーションでは、ブロッキング操作がイベントループを停止させ、全体のパフォーマンスを低下させます。

## AsyncNanaSQLiteの解決策

`AsyncNanaSQLite`は、専用の**スレッドプールエグゼキューター**を使用してすべてのデータベース操作を実行することで、イベントループをブロックしません。

### 主な特徴

- **専用スレッドプール**: 設定可能なワーカー数（デフォルト5）
- **高性能**: APSWベースで最適化
- **並行処理**: 複数の操作を同時に実行可能
- **リソース管理**: 自動的にスレッドプールをクリーンアップ

```python
# ❌ 同期版（非同期アプリでブロッキング発生）
from nanasqlite import NanaSQLite
db = NanaSQLite("app.db")
user = db["user"]  # イベントループをブロック！

# ✅ 非同期版（ブロッキングなし、スレッドプール使用）
from nanasqlite import AsyncNanaSQLite
# KV 読み取りはキャッシュまたは主接続を使う
async with AsyncNanaSQLite("app.db", max_workers=5, max_pending_operations=8) as db:
    user = await db.aget("user")  # イベントループをブロックしない
```

## 基本的な使い方

### 1. インポートと初期化

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    # コンテキストマネージャを使用（推奨）
    # max_workers: 一般的なタスク用のスレッド数
    # lock_timeout: ロック取得の最大待機秒数。None は無制限待機
    async with AsyncNanaSQLite("mydata.db", max_workers=5, lock_timeout=2.0) as db:
        # データベース操作
        await db.aset("key", "value")
        value = await db.aget("key")
        print(value)

asyncio.run(main())
```

### スレッドプール設定のガイドライン

| シナリオ | 推奨max_workers | 理由 |
|---------|----------------|------|
| 低負荷（数個の同時接続） | 3-5 | リソース節約 |
| 中負荷（数十の同時接続） | 5-10 | バランス型 |
| 高負荷（100+の同時接続） | 10-20 | 高並行性 |
| 超高負荷（1000+の同時接続） | 20-50 | 最大パフォーマンス |

### 2. CRUD操作

```python
async with AsyncNanaSQLite("mydata.db") as db:
    # Create
    await db.aset("user_1", {"name": "Alice", "age": 25})
    
    # Read
    user = await db.aget("user_1")
    
    # Update
    user["age"] = 26
    await db.aset("user_1", user)
    
    # Delete
    await db.adelete("user_1")
```

### 3. バッチ操作

大量のデータを扱う場合は、バッチ操作が高速です：

```python
async with AsyncNanaSQLite("mydata.db") as db:
    # バッチ書き込み
    data = {f"user_{i}": {"name": f"User{i}"} for i in range(1000)}
    await db.batch_update(data)
    
    # バッチ削除
    keys = [f"user_{i}" for i in range(500)]
    await db.batch_delete(keys)
```

### 4. 並行操作

複数の操作を同時に実行：

```python
import asyncio

async with AsyncNanaSQLite("mydata.db") as db:
    # 並行読み込み
    users = await asyncio.gather(
        db.aget("user_1"),
        db.aget("user_2"),
        db.aget("user_3")
    )
```

`asyncio.gather()` は独立したキーの読み取りに使います。関連するキーの読み取り時点を揃えるには `await db.abatch_get_snapshot(keys)`、存在だけを確認するには `await db.abatch_contains_snapshot(keys)` を使います。制約とキャンセル時の動作は[スナップショット読み取り](./snapshot_reads.md)を参照してください。

## Webフレームワークでの使用

### FastAPIの例

```python
from fastapi import FastAPI
from nanasqlite import AsyncNanaSQLite
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 起動時にデータベース接続を作成
    app.state.db = AsyncNanaSQLite("app.db")
    yield
    # シャットダウン時にデータベースをクローズ
    await app.state.db.close()

app = FastAPI(lifespan=lifespan)

# エンドポイント
@app.get("/users/{user_id}")
async def get_user(user_id: str):
    user = await app.state.db.aget(f"user_{user_id}")
    if user is None:
        return {"error": "User not found"}
    return user

@app.post("/users")
async def create_user(user: dict):
    await app.state.db.aset(f"user_{user['id']}", user)
    return {"status": "created", "id": user['id']}
```

### Quartsの例

```python
from quart import Quart, request, jsonify
from nanasqlite import AsyncNanaSQLite

app = Quart(__name__)
db = None

@app.before_serving
async def startup():
    global db
    db = AsyncNanaSQLite("app.db")

@app.after_serving
async def shutdown():
    await db.close()

@app.route("/users/<user_id>")
async def get_user(user_id):
    user = await db.aget(f"user_{user_id}")
    return jsonify(user)
```

## SQL操作

非同期でSQLも実行可能：

```python
async with AsyncNanaSQLite("mydata.db") as db:
    # テーブル作成
    await db.create_table("users", {
        "id": "INTEGER PRIMARY KEY",
        "name": "TEXT",
        "email": "TEXT UNIQUE"
    })
    
    # データ挿入
    await db.sql_insert("users", {
        "name": "Alice",
        "email": "alice@example.com"
    })
    
    # クエリ実行
    users = await db.query(
        table_name="users",
        where="name LIKE ?",
        parameters=("A%",)
    )
```

## パフォーマンスのヒント

### 1. 同時に投げる仕事を制限する

`max_workers`（既定 5）はワーカースレッドの上限です。一つの接続への書き込みは順に進みます。ワーカーを増やす前に、`max_pending_operations` で実行中・投入済みの仕事を制限し、アプリ側でも待機列の長さを制限してください。読み書き別に受付から完了までの p95・p99、拒否数、処理量を比較します。多数のキーを一度に取得できる場合は `abatch_get` や `abatch_get_snapshot` も候補です。

[1.8.0 の受付制御](./scale_options.md)では、上限を設定して `admission_timeout=0` を指定すると、枠が埋まっている場合に直ちに `asyncio.TimeoutError` が発生します。`db.get_admission_stats()` は `await` なしで親子共通の待機数・実行状況・拒否数を確認できます。キャッシュだけで完了する取得は数えません。RC2 で期限を指定する場合は正の秒数を使います。

### 2. 読み取り専用接続プールを使う

ファイル DB で複数の SQL 読み取りが重なる場合に `read_pool_size` を試してください。既定の 0 は主接続だけを使います。親の `query`、`query_with_pagination`、`fetch_one`、`fetch_all` は明示的な取引の外でプールを使えます。`aget` はキャッシュまたは主接続を使います。子テーブルと明示的な取引内の SQL も主接続です。プールを有効にすると各接続にキャッシュが必要です。

```python
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from nanasqlite import AsyncNanaSQLite


async def main():
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "orders.db")
        async with AsyncNanaSQLite(
            path, max_workers=5, read_pool_size=2, max_pending_operations=8
        ) as db:
            await db.abatch_update({"order-1": 10, "order-2": 20})
            results = await asyncio.gather(*(
                db.query(columns=["key"], where="key = ?", parameters=(key,))
                for key in ("order-1", "order-2")
            ))
            assert results == [[{"key": "order-1"}], [{"key": "order-2"}]]


asyncio.run(main())
```

#### 復元とメモリ DB

- `:memory:`、`file::memory:…`、空パス `""` では `read_pool_size=0` を使います。正の値を指定すると RC2 では別の空の DB を読む場合があります。1.8.0 では作成時に `ValueError` が発生します。
- **1.8.0rc2 を利用中の場合**は、プール経由で復元前の行が見える場合があります。全クライアントを閉じてからプールなしの専用接続で復元し、それも閉じて、利用側を開き直してください。
- **1.8.0** では取引を終えて他のクライアントを閉じ、親の `await db.arestore(path)` を使います。`db.sync_db.restore(...)` は非同期プールを管理できません。親子の受付済み処理が終わってから読取接続を閉じ、復元後に作り直します。復元中の新しい操作は `NanaSQLiteTransactionError` になります。
- 復元前に走査を終了してください。すでに取得したページは復元後も手元に残ります。復元後はイテレーターを作り直します。バックアップにない子テーブルの旧ハンドルは閉じ、必要な場合だけ `table()` で新しく作成してください。
- ワーカーへ渡す前に `admission_timeout` が切れると復元は始まりません。渡した後のキャンセルでは完了を待ち、データを確認してから再試行してください。プールの再作成に失敗した場合は閉じて開き直します。

### 3. バッチ操作を使用

```python
# ❌ 遅い（1000回のDB操作）
for i in range(1000):
    await db.aset(f"key_{i}", f"value_{i}")

# ✅ 速い（1回のトランザクション）
data = {f"key_{i}": f"value_{i}" for i in range(1000)}
await db.batch_update(data)
```

### 3. 並行操作を活用

```python
# ❌ 順次実行（遅い）
user1 = await db.aget("user_1")
user2 = await db.aget("user_2")
user3 = await db.aget("user_3")

# ✅ 並行実行（速い、スレッドプールで処理）
users = await asyncio.gather(
    db.aget("user_1"),
    db.aget("user_2"),
    db.aget("user_3")
)
```

### 4. bulk_loadを適切に使用

頻繁にアクセスするデータがある場合：

```python
# 起動時に全データをロード（読み込み重視）
db = AsyncNanaSQLite("mydata.db", bulk_load=True, max_workers=10)
```

### 5. 接続とスレッドプールの再利用

```python
# ❌ 毎回新しいインスタンスを作成（遅い）
async def handler():
    async with AsyncNanaSQLite("app.db") as db:
        return await db.aget("data")

# ✅ インスタンスを再利用（速い）
db = None

async def startup():
    global db
    db = AsyncNanaSQLite("app.db", max_workers=15)

async def handler():
    return await db.aget("data")

async def shutdown():
    await db.close()  # スレッドプールも自動クリーンアップ
```

## 同期版との使い分け

| 使用ケース | 推奨クラス |
|----------|----------|
| FastAPI, aiohttp等の非同期フレームワーク | `AsyncNanaSQLite` |
| Discord.py, Telegram Bot等の非同期ボット | `AsyncNanaSQLite` |
| 通常のPythonスクリプト | `NanaSQLite` |
| Django（同期フレームワーク） | `NanaSQLite` |
| コマンドラインツール | `NanaSQLite` |

## トラブルシューティング

### RuntimeError: Event loop is closed

コンテキストマネージャを使用してください：

```python
# ❌ 手動クローズ（エラーになる可能性）
db = AsyncNanaSQLite("app.db")
await db.aset("key", "value")
await db.close()

# ✅ コンテキストマネージャ（推奨）
async with AsyncNanaSQLite("app.db") as db:
    await db.aset("key", "value")
```

### 既存の同期コードを非同期に移行

メソッド名の対応表：

| 同期版 | 非同期版 |
|-------|---------|
| `db[key]` または `db.get(key)` | `await db.aget(key)` |
| `db[key] = value` | `await db.aset(key, value)` |
| `del db[key]` | `await db.adelete(key)` |
| `key in db` | `await db.acontains(key)` |
| `len(db)` | `await db.alen()` |
| `db.keys()` | `await db.akeys()` |
| `db.batch_update(data)` | `await db.abatch_update(data)` |
| `db.batch_delete(keys)` | `await db.abatch_delete(keys)` |
| `db.to_dict()` | `await db.ato_dict()` |

## まとめ

- `AsyncNanaSQLite`は非同期アプリケーションでのブロッキングを防ぐ
- すべての操作は`await`が必要
- 並行操作で高速化が可能
- FastAPI等の非同期フレームワークに最適
- 同期版との互換性を保ちながら使用可能

詳細な使用例は[async_demo.py](https://github.com/disnana/nanasqlite/blob/main/examples/async_demo.py)を参照してください。
