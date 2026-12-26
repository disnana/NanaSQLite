# 1.8.0rc2 の使い分けと移行

新しい仮想環境で `python -m pip install "nanasqlite==1.8.0rc2"` を実行します。安定版や RC1 のファイルは事前にバックアップし、コピーで読み書きと再オープンを確認してください。

値を含む走査の再開、明示取引内の V1 バッチ、復元後の読み取りプールの修正については [RC2 から 1.8.0 への移行](./upgrade_1_8.md)をご覧ください。

## 必要な結果から選ぶ

| 作りたい処理 | 呼び出し | 境界と費用 |
| --- | --- | --- |
| 同じジョブの二重登録を避ける | `put_if_absent(key, value)` | SQLite が挿入したときだけ `True`。保存済みの `None` も保持。既存キーでも候補値は変換する |
| 既に保存したキーの件数だけ表示する | `count_present(keys, chunk_size=900)` | 異なる入力文字列を同一時点で数える。空なら 0。1〜900 件単位で分割し、値の復号とキャッシュ更新を省く |
| 条件に一致する文書を表示する | `find_items_by(path, value, limit=100, after_key=None)` | 平文 JSON 限定。1 回の SELECT でキーと値の組をキー昇順で取得。キーだけなら `find_by` |
| キーを順に出力する | `iter_keys(batch_size=1000, after_key=None)` | 正のページ幅。値を取得せず、フックとキャッシュ更新を省く。V2 は開始時に flush し、未解決の失敗があれば停止 |
| キャッシュの内訳を確認する | `get_cache_stats()` | 現在の占有数を取得。キー・値は返さず、LRU 順を変更しない。ヒット率の累計とは別の指標 |

最初の 3 操作は即時保存 V1 の空いている接続で利用します。無制限キャッシュと LRU、`cache_consistency="manual"` と `"auto"` で使えます。TTL、フックや validator、V2、`memory_first` は `NanaSQLiteValidationError`、進行中の取引や読取カーソルは `NanaSQLiteTransactionError` の対象です。挿入と存在件数は暗号化 DB に対応します。JSON 検索は暗号化 DB で `NanaSQLiteDatabaseError` になります。

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:", cache_strategy="lru", cache_size=32) as db:
    created = db.put_if_absent("job:01", {"state": "ready"})
    duplicate = db.put_if_absent("job:01", {"state": "done"})
    db["job:02"] = {"state": "ready"}
    assert created and not duplicate
    assert db.count_present(["job:01", "job:01", "missing"]) == 1
    db.create_json_index("$.state")
    after = None
    while True:
        page = db.find_items_by("$.state", "ready", limit=1, after_key=after)
        if not page:
            break
        for key, row in page:
            print(key, row)
        after = page[-1][0]
    print(list(db.iter_keys(batch_size=1)), db.get_cache_stats())
```

`after_key` は境界自身を含みません。`find_by` も同じ指定ができます。`limit=0` は空、`None` による検索は JSON の null とパス欠落に一致し、真偽値と数値の 0/1 は区別します。頻繁に同じパスで探す場合は索引の作成・書き込み費用も比較してください。ページ間で更新が見えるので、一貫した全件出力にはバックアップのコピーを使います。キーごとに結果が必要なら[スナップショット読み取り](./snapshot_reads)を選びます。NOCASE 表で `Alice` と `alice` を両方要求すると、同じ保存行に一致しても異なる入力として扱います。

## 非同期と書き戻し

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:") as db:
        await db.aput_if_absent("job:01", {"state": "ready"})
        print(await db.acount_present(["job:01"]))
        print(await db.find_items_by("$.state", "ready"))
        async for key in db.aiter_keys(batch_size=10):
            print(key)
        print(await db.get_cache_stats())

asyncio.run(main())
```

新しい KV 操作は同期版と同じ名前でも呼べます。`iter_keys` は非同期イテレーターです。明示的な取引中は親子とも開始タスクから直接 await してください。別タスクで同じ接続を使うと `NanaSQLiteTransactionError` になります。取引内の読み取りは主接続を使います。キャンセル時に受付済みの処理と後始末を待つことがあります。確定済みの書き込みは取り消せないため、再送前に結果を確認してください。

V2 の `batch_update` は全件の変換成功後にまとめて受け付けます。ディスクへの書き戻しは複数チャンクに分かれ得ます。終了前に `flush(wait=True, check_errors=True)` で確認します。全件を同じ確定単位で保存するなら V1 を選びます。`batch_update_partial` は拒否キーと理由を返します。即時保存の V1 で、組み込みの `UniqueHook("email", use_index=True)` を単独で使い、新規キーと一意フィールドが文字列の辞書を取り込むと、保存値の繰り返し走査を省けます。先に受理された値が優先されます。更新・独自フック・混在型は従来の検査を使います。別接続も含めて一意性が必要なら SQL の UNIQUE 制約を使います。

## TTL とアップグレード時の確認

- `cache_strategy="ttl"` と `cache_ttl=60` で、既定の `ttl_scope="cache"` 相当はキャッシュだけを失効させます。`ttl_scope="database"` は期限切れを検出した時点で、保存行の削除も試みます。旧指定 `cache_persistence_ttl=True` に対応し、矛盾指定はエラーです。親の設定は子に継承されます。
- 欠損の記録や古い期限通知で新しい値を消さないよう照合します。他接続の変更で削除を見送ることがあります。同じバイト列の再保存を検出できない場合もあります。期限をディスク上に保存する仕組みや定刻実行はありません。厳密な期限には有効期限列を持ち、検索と削除の両方で条件を指定してください。
- `get_cache_stats()` は `strategy`、`capacity`、`entries`、`positive_entries`、`negative_entries`、`ttl_seconds`、`ttl_scope` を返します。LRU や TTL では走査コストがあるため、毎回の読み取りより定期的な確認に向きます。
- V1 の親で子だけに `memory_first=True` を指定すると作成時に拒否します。書き戻しが必要なら親で有効にします。`items()` にも `after_read` が適用されるため、利用側で同じ変換を重ねていないか確認してください。
- SQL の `upsert` は更新した行の ROWID を返します。変更なしは 0、参照できる ROWID がない場合や KV 保存では `None` です。`import_from_dict_list` では全行の列集合を揃えてください。生成列を含む取得・出力や `offset` 単独の結果も確認してください。
- 以前の版で失われた値は更新だけでは復元できません。保存済みのキー・値と元データを照合してください。[変更履歴](./changelog)と [JSON の互換性](./json_compatibility)も参照してください。
