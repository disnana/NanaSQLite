# 保存状態・高負荷制御・分割読み取り

再試行の前に取引の所有者と V2 の書き戻し結果を確認してください。[RC2 から RC3 への移行](./rc3.md)

v1.6.1 で保存状態の確認、受付上限、分割読み取りが加わりました。RC3 では出力の再開や混雑時の即時拒否も選べます。

v1.6.2では `table()` の子・孫に親の暗号化設定と SQL 検証設定を継承します。以前のバージョンで子テーブルに保存された平文は、自動変換しません。移行する場合はバックアップを取得し、旧設定で読み出した値を暗号化した設定で書き直して、保存内容と復号を確認してください。

### 既存の子テーブルを暗号化する

1. アプリの書き込みを停止し、保存待ちのフラッシュとDLQの解消後に `backup()` で検証済みバックアップを作ります。移行はその作業用コピーで行います。
2. 対象の子・孫テーブルを列挙します。各テーブルを `NanaSQLite(作業用DB, table=対象名)` で直接開き、暗号化キーなしで旧平文のキーと値を読み出して接続を閉じます。親テーブルが暗号化済みでも、対象の旧平文テーブルだけを開きます。
3. 同じテーブルを正しい `encryption_key` と `encryption_mode`、即時保存の設定で直接開き、読み出した全件を `batch_update()` で書き直して閉じます。一度に保持できない場合は、別の移行先DBへ `iter_items()` で少量ずつ移してください。
4. キーを指定した新しい接続で件数と全キー・値を照合します。標準 `sqlite3` でも対象テーブルの `value` が暗号文のBLOBになっていることを確認してから、アプリを作業用DBへ切り替えます。

この手順は対象テーブルがすべて旧平文である場合のものです。平文と暗号文が混在するテーブルをキーなしで読み出さないでください。AEADの `allow_legacy_plaintext=True` は明示的な移行時だけ使い、通常運用では無効に戻します。Fernetへ同じ移行オプションを適用することはできません。移行用の接続にはフックを付けず、検証後にアプリのテーブル設定・フックを再適用します。失敗した場合はバックアップから作業をやり直してください。

書き直しても元DB、バックアップ、WALや空きページに旧平文が残る場合があります。既存ファイルの平文消去を保証する手順ではありません。別DBへ移行する場合は、他の必要なテーブルやスキーマも移し、バックアップを含む旧ファイルの保管・廃棄を管理してください。

即時保存の `batch_update_partial()` のロックは、同じインスタンスとその共有接続を使う処理が対象です。別接続・別プロセスやv2の保存待ち書き込みに対する厳密な一意性保証は追加しません。標準 `re` の危険パターン検査も、すべてのパターンの実行時間を保証するものではありません。線形時間の照合が必要なら `nanasqlite[re2]` を利用してください。

## 保存状態を確認する

```python
from nanasqlite import NanaSQLite

with NanaSQLite("app.db", v2_mode=True, flush_mode="manual") as db:
    db["settings"] = {"theme": "dark"}
    print(db.get_status())
    db.flush(wait=True)
    if db.get_status()["failed_count"]:
        print(db.get_dlq_summary())  # 固定コードと時刻のみ
        # 障害原因を解消してから再投入する
        db.retry_dlq()
        db.flush(wait=True)
```

`get_status()` はメトリクスを有効にしなくても使用できます。`table()` の子では、共有エンジン全体の状態を返します。

| フィールド | 意味 |
| --- | --- |
| `mode` | `immediate` または `write_back` |
| `pending_kvs_count` | 保存待ちの異なるテーブル・キー組の数。同一キーの上書きは集約 |
| `flushing_kvs_count` | 処理中のKVSバッチに含まれるキー数 |
| `pending_sql_count` | キュー内のSQLタスク数。実行中タスクは含まない |
| `oldest_pending_age_seconds` | 待ちキュー内で最も古い項目の経過秒数。空なら `None`。再投入時にリセット |
| `flush_active` | フラッシュ処理が実行中か |
| `failed_count` | 現在の失敗キュー（DLQ）の件数 |
| `failure_count` | エンジン開始後の累積失敗件数 |
| `dropped_failure_count` | DLQ上限によって破棄した失敗項目の累積件数 |
| `last_failure_time` | 最終失敗のUNIX時刻、未発生なら `None` |
| `last_successful_flush_time` | 作業を含むフラッシュが新しい失敗なく終了したUNIX時刻 |

状態は複数のロックで順に採取する診断用の概況です。保存完了の同期バリアではありません。処理中の件数はバッチ全体を表し、一部コミット済みの行を含む場合があります。即時保存モードはキューを持たず、件数は0、時刻は `None` です。キャッシュ自動整合性と同様、状態APIは閉じたインスタンスでは例外になります。

`get_dlq_summary()` の `error` は `write_failed` という固定コードです。従来の内部エンジンAPIが返していた生の例外文も、値・キー・SQLを含む可能性があるため伏せます。詳細が必要な信頼できるコードでのみ既存の `get_dlq()` を利用してください。`clear_dlq()`・`retry_dlq()` は累積失敗・破棄件数をリセットしません。破棄済みの項目は再試行できません。同じテーブル・キーに新しいKVS書込みや削除を受け付けた場合、古い失敗項目は再試行時に除外し、新しい値を上書きしません。任意SQLの再試行にはこのキー単位の保護は適用されません。

非同期版は `await db.aget_status()`、`await db.aget_dlq_summary()` です。SQL待ち時間の集計は状態取得時だけキューを走査し、通常の読み書きには走査を追加しません。

## 非同期処理の受付上限

```python
from nanasqlite import AsyncNanaSQLite

async def save():
    async with AsyncNanaSQLite(
        "app.db", max_workers=5,
        max_pending_operations=100, admission_timeout=2.0,
    ) as db:
        await db.aset("settings", {"theme": "dark"})
```

- `max_pending_operations` はexecutorに投入済みの「実行中＋待機中」の合計上限です。既定の `None` は従来通り上限なしです。
- `admission_timeout` は受付枠の待機秒数です。超過すると `asyncio.TimeoutError` が発生し、その操作は投入されません。`None` は枠が空くまで待機します。
- [1.8.0rc3](./scale_options.md)では `admission_timeout=0` を設定して受付枠がなければ直ちに拒否できます。`db.get_admission_stats()` で現在の待機数と累積の期限切れ回数を確認します。
- `table()` の子は親と同じ受付枠を共有します。キャッシュだけで完了する読み取りはexecutor枠を使用しません。
- 投入後のキャンセルはSQLite処理を取り消しません。実際の処理が終了するまで枠を保持します。キャンセルされた書き込みを再試行する前に、結果を確認してください。
- 終了開始後は新規受付を拒否し、受付済みの処理を待ちます。`close()` の呼び出し元がキャンセルされても終了処理は続きます。再度 `await db.close()` で完了を待てます。これは受付上限なしの場合も同じです。未完了トランザクションのため終了に失敗した場合は、ロールバックまたはコミット後に終了を再試行できます。

この上限は利用側が作った待機コルーチンの数や、v2の保存待ちバッファのサイズを制限しません。大量投入するアプリ側でも入力を少量ずつ処理してください。タイムアウトはSQLの実行時間制限ではありません。

## 大量データの分割読み取り

[1.8.0rc3 の走査と一時領域](./scale_options.md)では `after_key` でキーと値の出力を再開でき、値だけなら `iter_values` / `aiter_values` を使えます。SQL の一時領域は `temp_store` で選べます。

```python
with NanaSQLite("app.db") as db:
    for key, value in db.iter_items(batch_size=256):
        process(key, value)

async def export():
    async with AsyncNanaSQLite("app.db") as db:
        async for key, value in db.aiter_items(batch_size=256):
            process(key, value)
```

`process` は利用側の処理関数です。APIはキー昇順でバッチを取得し、キャッシュに全件を読み込みません。メモリ量は件数だけでなく各値の大きさにも依存します。復号・`after_read` フックを適用し、各バッチのカーソルは返却前に閉じます。呼び出し元が値を受け取っている間、接続ロックを保持しません。

v2 / `memory_first` では開始時にフラッシュし、未解決のDLQがあれば例外になります。走査は全体を通したスナップショットではなく、後続バッチに更新が反映される場合があります。既に通過したキーより小さい位置への挿入は取得されません。一貫したエクスポートが必要なら `backup()` で作ったDBを走査してください。

## キャッシュの自動整合性

```python
with NanaSQLite("app.db", cache_consistency="auto") as db:
    print(db.get("settings"))
```

既定の `manual` は従来通り、必要に応じて `refresh()` を呼びます。`auto` はキャッシュ利用時に別接続のコミットと同一接続の変更を確認し、変更時に値・未存在キャッシュ・フックのインデックスを無効化します。子テーブルにも継承し、同期・非同期の両方で使えます。

確認とキャッシュ利用は共有ロック内で実行します。トランザクション中はロールバック後の古い値を残さないため、キャッシュを再利用しません。別接続の変更検知は [SQLiteの `PRAGMA data_version`](https://www.sqlite.org/pragma.html#pragma_data_version) を使用します。同一接続の更新確認は `totalchanges()` とトランザクション状態を併用します。読み取り全体のスナップショット保証や、外部プロセスに対するフック制約の原子性を追加する機能ではありません。

`auto` は即時保存限定です。`v2_mode`・`memory_first`・永続化TTLとの組み合わせは、未保存データや期限管理との衝突を避けるため初期化時に拒否します。通常キャッシュTTL・LRU・暗号化は使用できます。確認処理のため読み取りコストが増え、同じ接続での自身の書き込み後にもキャッシュを無効化します。キャッシュ最速経路が必要なら既定設定を利用してください。

複数キーの値を同じ時点に揃えたい場合は[スナップショット読み取り](./snapshot_reads.md)を使います。SQL が分割されても最初の読み取り時点に揃い、その後の通常の参照では従来どおり `auto` の確認が働きます。
