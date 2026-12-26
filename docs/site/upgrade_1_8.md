# NanaSQLite 1.8.0 への移行

**NanaSQLite 1.8.0 は正式版です。** 新しい仮想環境に PyPI からインストールします。既存の DB はバックアップし、コピーで読み書きと再オープンを確認してください。

```bash
python -m pip install "nanasqlite==1.8.0"
python -c "import nanasqlite; print(nanasqlite.__version__)"
```

上の通常のインストールでは APSW だけが実行時の必須依存です。`orjson` がすでにインストールされている環境では、既定の `json_backend="auto"` がそれを選択します。`orjson` 3.13.0 は既知の OSV 勧告 4 件の対象です。信頼できない JSON を扱う場合は `json_backend="json"` を指定してください。標準バックエンドでは `datetime` などを保存前に変換します。勧告と互換性の詳細は[JSON バックエンドと依存関係](./json_compatibility.md)をご覧ください。

## RC2 からの変更点

| 目的 | RC2 | 1.8.0 |
| --- | --- | --- |
| [非同期の復元](./async_guide.md) | 全クライアントを閉じ、プールなしの専用接続で復元 | 他の接続を閉じて親で `await db.arestore(path)`。読み取りプールを作り直す |
| メモリ DB や空パスでの利用 | プールを有効にすると別の空 DB を読む可能性がある | 正の `read_pool_size` は作成時に `ValueError`。既定の `0` を使う |
| [出力の再開](./scale_options.md) | `iter_keys` でキーだけを再開 | `iter_items` と新しい `iter_values` も `after_key` の次から再開。ページ間には更新が見える |
| [複数テーブルの一括確定](./transaction_guide.md) | 取引内で個別に代入・削除 | 即時保存の V1 では `batch_update`、`batch_update_partial`、`batch_delete` を同じ取引にまとめられる |
| [一時領域の選択](./scale_options.md) | 接続の最適化設定に従う | `temp_store=None` は従来どおり。主接続とプールに `"default"`、`"file"`、`"memory"` を指定可能 |
| [混雑時の受付](./scale_options.md) | 上限を指定し、空くまで待つか正の秒数を指定 | `max_pending_operations` を設定して `admission_timeout=0` で即時拒否。`get_admission_stats()` で待機数や拒否数を確認 |

## 復元後の読み取りを試す

一時ディレクトリに DB とバックアップを作ります。注文を 1 件削除してから復元し、プール経由の SQL で件数が 2 から 3 に戻ることを確かめます。続いて、親で保存した最後の注文番号と、既存の子テーブルで 2 件目以降の金額を確認します。

```python
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from nanasqlite import AsyncNanaSQLite


async def main():
    with TemporaryDirectory() as tmp:
        live = str(Path(tmp) / "orders.db")
        backup = str(Path(tmp) / "backup.db")
        async with AsyncNanaSQLite(
            live, read_pool_size=2, temp_store="file",
            max_pending_operations=4, admission_timeout=0,
        ) as db:
            orders = await db.table("orders")
            async with db.transaction():
                await orders.abatch_update({"o:01": 10, "o:02": 20, "o:03": 20})
                await db.abatch_update({"last_order": "o:03"})
            await db.abackup(backup)

            await orders.abatch_delete(["o:02"])
            await db.aset("last_order", "o:04")
            print(await db.fetch_one("SELECT count(*) FROM orders"))  # (2,)

            await db.arestore(backup)
            print(await db.fetch_one("SELECT count(*) FROM orders"))  # (3,)
            print(await db.aget("last_order"))  # o:03
            values = [v async for v in orders.aiter_values(1, after_key="o:01")]
            print(values)  # [20, 20]
            print(await db.apragma("temp_store"))  # 1
            print(db.get_admission_stats()["active"])  # 0


asyncio.run(main())
```

## 運用前の確認

- 読み取りプールを使うのは、明示取引の外で親が呼ぶ `query`、`query_with_pagination`、`fetch_one`、`fetch_all` です。子テーブルや取引内の SQL は主接続、`aget` はキャッシュか主接続を使います。
- 復元前に取引と走査を終え、復元後は新しいイテレーターで読み始めてください。以前のイテレーターには取得済みの行が残り得ます。`db.sync_db.restore(path)` はプールを管理できません。
- 親の `arestore` が受付済みの処理を待つ間も、親子への新しい操作は `NanaSQLiteTransactionError` になります。待機期限切れなら復元は始まりません。投入後にキャンセルした場合は処理が終わってから復元結果を確認してください。プールの再作成に失敗した場合はクライアントを閉じて開き直し、保存内容を確認します。
- 非同期の明示取引は開始タスクから順に `await` します。`batch_update_partial` に拒否された行があり、採用分も取り消す場合は例外をブロック外に伝えます。V2 と `memory_first` の書き戻し単位は従来どおりです。

1.7.1 や RC1 から移る場合は [RC2 の使い分けと移行](./rc2.md)も参照してください。[変更履歴](./changelog.md)に修正内容をまとめています。
