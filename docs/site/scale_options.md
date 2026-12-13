# 大量データの処理と非同期の受付制御

::: tip 1.8.0rc3（未公開のリリース候補）
ソースからのインストールと読み取りプールを使った復元の確認は [RC2 から RC3 への移行](./rc3.md)を参照してください。
:::

| 目的 | 選択肢 | 判断の目安 |
| --- | --- | --- |
| 途中で止めた出力を再開する | `iter_items(after_key=...)` | 出力先が受理した最後のキーを保存する |
| 値だけを順番に処理する | `iter_values()` | 値の重複を保持。処理の進捗をキーで管理する場合は `iter_items` |
| 親子テーブルを一度に確定する | V1 の `transaction()` とバッチ | 入力を小分けにしても外側の取引が確定するまで書き手を占有し得る |
| 大きな並べ替えで一時領域を調整する | `temp_store="file"` | メモリ、空き容量、応答時間を併せて確認する |
| 受付待ちを避ける | `max_pending_operations` と `admission_timeout=0` | 受付枠がなければその場で拒否。受付状況は `get_admission_stats()` で確認する |

## キー順の出力を再開する

`iter_items` と `iter_values` の `after_key` はキーワード専用です。既定の `None` なら先頭から、文字列なら SQLite のキー列の照合順序でその文字列より後から読みます。境界のキー自体が削除されていても再開できます。`""` は空文字のキーを除外します。数値の順序が必要ならキーの桁数を揃えます。

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db:
    db.batch_update({"job:01": 4, "job:02": 7, "job:03": 7})
    last_saved = "job:01"
    for key, value in db.iter_items(batch_size=1, after_key=last_saved):
        print(key, value)
        last_saved = key
    print(sum(db.iter_values(after_key="job:01")))  # 14
```

非同期では `async for` で `aiter_items` / `aiter_values` を使います。`iter_items` / `iter_values` も同じ非同期イテレーターを返します。呼び出しに `await` は付けません。キーだけなら `iter_keys` / `aiter_keys` で値の復号を省けます。

- `batch_size` は 1 ページあたりの件数です。`2**63` 未満の正の整数で、既定は 1,000 件です。値を含む走査では復号と `after_read` を適用し、キャッシュには追加しません。大きな値では件数を下げてください。
- V2 は開始時に書き戻し、未解決の失敗があれば停止します。ページの間に別の書き込みが入ると、通過済みの位置への追加を取りこぼす場合があります。
- 固定された内容を出力するには、検証済みのバックアップを開いて走査します。出力と進捗の保存を別々に行う場合は、再送を許容できる出力先を使ってください。

## 親子のバッチを一つの取引にまとめる

即時保存の V1 で、同じ接続の `batch_update`、`batch_delete`、`batch_update_partial` を `transaction()` 内で呼べます。各バッチが内部でセーブポイントを使い、最終的な確定は外側の取引が行います。明示取引の外では各バッチが個別に確定します。

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db, db.table("orders") as orders:
    with db.transaction():
        orders.batch_update({"order:01": {"total": 1200}})
        orders.batch_delete(["draft:01"])
        rejected = db.batch_update_partial({"last_order": "order:01"})
        if rejected:
            raise ValueError("Import rejected")
    print(db["last_order"], orders["order:01"])
```

- `batch_update_partial` は検証・変換で拒否したキーと理由を返します。採用分も取り消したいときは、上の例のように例外をブロックの外へ伝えます。
- 通常のバッチ例外で外側の取引が有効なら、そのバッチ内の変更だけが取り消されます。フックから送った通知など、外部への副作用は戻せません。
- トリガーの `RAISE(ROLLBACK)` などで取引全体が取り消された場合は処理を止めます。例外を `transaction()` の外へ伝えて後始末を行い、手動で開始した場合は開始したインスタンスで `rollback()` してください。先行分も含めてやり直します。
- 非同期では `async with db.transaction():` の中で開始タスクから順に `await` します。`transaction()` の入れ子、直接 SQL の `BEGIN`、V2 と `memory_first` はこの使い方の対象外です。RC2 で親子をまとめる場合は個別の代入・削除を使います。

## SQLite の一時領域を選ぶ

`temp_store` は両クライアントのキーワード専用引数です。大きな並べ替えや一時表の処理で、SQLite が使う一時領域の方針を指定します。

| 設定 | 主接続 | 非同期の読み取りプール |
| --- | --- | --- |
| `None`（既定） | `optimize=True` なら MEMORY。`False` なら接続時の設定を維持 | どちらでも従来どおり MEMORY |
| `"default"` | SQLite のビルド時の既定（0） | 同じ |
| `"file"` | ファイルを使う設定（1） | 同じ |
| `"memory"` | メモリを使う設定（2） | 同じ |

例えば `NanaSQLite("app.db", optimize=False, temp_store="file")` で一時領域だけを指定できます。主接続の設定値は `db.pragma("temp_store")` または `await db.apragma("temp_store")` で確認できます。実際の配置は [SQLite のビルド設定](https://www.sqlite.org/pragma.html#pragma_temp_store)にも依存し、`"file"` でもメモリを使います。RSS の上限、WAL の容量、永続性は制御しません。

設定は新しく開く接続に適用し、復元時の再接続にも引き継ぎます。`table()` の子は主接続を共有し、設定を再適用しません。実行中に `PRAGMA temp_store` を変更すると既存の TEMP オブジェクトが消えるため、接続を開くときに選びます。

## 受付枠がないときの動作を決める

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(
        ":memory:", max_workers=2, max_pending_operations=4, admission_timeout=0
    ) as db:
        try:
            await db.batch_update({"a": 1, "b": 2})
        except asyncio.TimeoutError:
            print("Busy")
            return
        async for value in db.aiter_values(batch_size=1, after_key="a"):
            print(value)  # 2
        print(db.get_admission_stats())

asyncio.run(main())
```

`max_pending_operations` はワーカーに渡した実行待ち・実行中の仕事の合計上限です。上限を正の整数に設定すると、`admission_timeout` に `None`（枠が空くまで待機）、正の有限秒数、または `0`（空きがなければ直ちに `asyncio.TimeoutError`）を指定できます。取引開始や復元の前に先行処理を待つ場合もこの期限を使います。SQL の実行時間は制限しません。上限を設定せずに `admission_timeout` に `None` 以外を指定すると `ValueError` が発生します。

`get_admission_stats()` は同じイベントループから `await` なしで呼び、親子で共有する現在値と累計を辞書で取得します。

| キー | 意味 |
| --- | --- |
| `max_pending_operations` / `admission_timeout` | 設定した受付上限と待機期限 |
| `waiting` / `active` | 受付待ちの現在数と、投入済みで未完了の仕事の現在数 |
| `admitted` / `timed_out` | 投入した仕事の累計と、枠の待機期限切れの累計。後者には即時拒否も含み、取引開始・復元前の先行処理待ちは除く |
| `cancelled_waiting` / `cancelled_active` | 受付待ち中と投入後に呼び出し元が取り消された回数の累計 |

統計はワーカーへ渡す仕事を単位に集計します。取引や復元の専用処理は個々に数えます。初期化、終了処理、キャッシュだけで返せる取得は除きます。投入後のキャンセルでも処理が続く場合があり、枠は実際に終了するまで残ります。再試行の前に保存結果を確認してください。利用側の待機列や V2 の書き戻し量は別に制限します。
