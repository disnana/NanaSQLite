# キャッシュ戦略ガイド

NanaSQLite は複数のキャッシュ戦略を提供し、ユースケースに応じた最適なパフォーマンスを実現します。

## キャッシュタイプ一覧

| 戦略 | `CacheType` | 特徴 | 推奨用途 |
|------|-------------|------|----------|
| **無制限** | `UNBOUNDED` | 全データをメモリに保持 | 小〜中規模DB（デフォルト） |
| **LRU** | `LRU` | 最近使われていないデータを自動削除 | 大規模DB・メモリ制限あり |
| **TTL** | `TTL` | 一定時間経過後にデータを自動失効 | セッション・一時データ |

## 無制限キャッシュ（UNBOUNDED）

デフォルトのキャッシュ戦略です。全データをメモリ上に保持し、最速のアクセスを実現します。

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("app.db")  # デフォルト: 無制限
db = NanaSQLite("app.db", cache_strategy="unbounded")  # 明示的
```

## LRU キャッシュ

最近最も使われていないデータを自動的に削除するキャッシュです。

```python
from nanasqlite import NanaSQLite, CacheType

db = NanaSQLite("app.db", cache_strategy=CacheType.LRU, cache_size=1000)
```

`lru-dict` がインストールされている場合、C 拡張による高速 LRU が自動使用されます:

```bash
pip install "nanasqlite[speed]"  # orjson + lru-dict + nanalib
```

## TTL キャッシュ

一定時間経過後にデータが自動失効するキャッシュです。

```python
from nanasqlite import NanaSQLite, CacheType

db = NanaSQLite("app.db", cache_strategy=CacheType.TTL, cache_ttl=60.0)
```

## キャッシュ永続化 TTL

既定の `ttl_scope="cache"` 相当ではキャッシュの失効後も保存行が残ります。`cache_strategy="ttl"` で `ttl_scope="database"` または従来の `cache_persistence_ttl=True` を指定すると、期限切れの検出時に保存行の**削除**も試みます。厳密な期限の保証はありません。詳しくは[RC2 の使い分けと移行](../../site/rc2.md)を参照してください。

```python
with NanaSQLite("app.db", cache_strategy="ttl", cache_ttl=60, ttl_scope="cache") as db:
    print(db.get_cache_stats())
```

## キャッシュ管理メソッド

```python
db.is_cached("key1")           # キャッシュ存在確認
db.clear_cache()               # キャッシュ全クリア
db.load_all()                  # 全データをキャッシュにロード
db.refresh("key1")             # 特定キーのキャッシュ更新
value = db.get_fresh("key1")   # キャッシュバイパスしてDB取得
```

1.8.0rc2 の[スナップショット読み取り](../../site/snapshot_reads.md)は、キャッシュ済みの値と欠損情報をどちらも変更しません。外部からの書き込みをキャッシュにも反映したい場合は `get_fresh()` または `refresh()` を使います。

## パフォーマンス比較

| 操作 | UNBOUNDED | LRU | TTL |
|------|-----------|-----|-----|
| 読み取り（ヒット） | O(1) | O(1) | O(1) |
| 読み取り（ミス） | O(DB) | O(DB) | O(DB) |
| 書き込み | O(1) | O(1) | O(1) |
| メモリ使用量 | 高 | 制限付き | 制限付き |
