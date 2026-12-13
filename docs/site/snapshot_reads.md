# スナップショット読み取り

NOCASE 表でも要求した綴りごとに結果を返します。件数だけなら `count_present` が使えます。[RC2 の使い分けと移行](./rc2)

**このページの例は 1.8.0rc2 と 1.8.0rc3 の両方で使えます。** 価格と通貨をまとめて更新するアプリで、古い価格と新しい通貨を組み合わせると、存在したことのない見積もりができます。書き込み側は関連する値を一度の `batch_update()` で保存し、読み取り側は一度の `batch_get_snapshot()` で取得します。

## 読み取り方法の選び方

| 目的 | 使うもの | キャッシュと読み取り時点 |
| --- | --- | --- |
| 同じキーを繰り返し取得する | `batch_get(keys)` | キャッシュを使い、不足分をまとめて取得します。値は異なる時点に由来する場合があります。 |
| 別接続の変更を通常の参照にも反映する | `cache_consistency="auto"` | 変更を検知した時点でキャッシュを無効化します。確認後にコミットが入る可能性があります。 |
| 1 件を読み直してキャッシュも更新する | `get_fresh(key)` | DB を直接参照します。複数回呼ぶと途中の更新が見える場合があります。 |
| 関連する複数キーを同じ時点に揃える | `batch_get_snapshot(keys)` | 最初の読み取りで SQLite のスナップショットが決まります。値と欠損のキャッシュは参照も更新もしません。 |
| 値のデコードを省いて存在だけを調べる | `batch_contains_snapshot(keys)` | 同じ時点での有無をキーごとに真偽値で返します。 |

## 別接続から更新された価格を読む

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from nanasqlite import NanaSQLite

with TemporaryDirectory() as folder:
    path = str(Path(folder) / "quotes.db")
    with NanaSQLite(path) as writer, NanaSQLite(path) as reader:
        writer.batch_update({"price": 120, "currency": "JPY", "tax": None})
        assert reader.batch_get(["price"]) == {"price": 120}
        writer.batch_update({"price": 2, "currency": "USD"})

        keys = ["currency", "tax", "price", "discount", "price"]
        quote = reader.batch_get_snapshot(keys)
        ordered = [quote[key] for key in keys if key in quote]
        assert ordered == ["USD", None, 2, 2]
        assert quote == {"currency": "USD", "tax": None, "price": 2}
        assert "tax" in quote and "discount" not in quote

        assert reader["price"] == 120
        assert reader.get_fresh("price") == 2
```

既定の `manual` では、最後の `reader["price"]` は以前のキャッシュ値を返します。通常の参照にも変更を反映したい場合は、`get_fresh()`、`refresh()` または[キャッシュの自動整合性](./operations.md)を使います。

- 結果は存在するキーだけを含む辞書です。重複は 1 件にまとまり、辞書のキー順は保証されません。入力順や重複が必要な場合は、例の `ordered` のように元のリストをたどります。空リストの結果は `{}` です。
- 保存した JSON の `null` は `None` です。欠損と区別するには `key in quote` を使います。`quote.get(key)` だけでは区別できません。

## 全キーが必要な場合と存在だけを知りたい場合

価格か通貨が欠けると見積もりが作れない場合、`batch_get_snapshot()` に `require_all=True` を指定すると欠損時に `KeyError` が発生します。存在だけを調べる `batch_contains_snapshot()` は SQL でキーだけを取得し、値のデコードと復号を省きます。`True` の場合でも、値を正常に読み出せるかどうかは別途確認が必要です。

```python
from nanasqlite import NanaSQLite

with NanaSQLite(":memory:") as db:
    db.batch_update({"price": 120, "currency": "JPY", "tax": None})
    keys = ["tax", "discount", "tax", "fee"]
    flags = db.batch_contains_snapshot(keys, chunk_size=2)
    assert flags == {"tax": True, "discount": False, "fee": False}
    try:
        db.batch_get_snapshot(keys, require_all=True, chunk_size=2)
    except KeyError as exc:
        assert exc.args == ("discount",)
```

呼び出しごとに読み取り時点が決まります。存在と値を同時点で知りたいときは `batch_get_snapshot(keys)` の結果でキーの有無を確認してください。存在確認後に別の処理が同じキーを書き換える可能性もあります。

### 同じキーが何度も現れる場合

`NOCASE` の表に `Alice` がある場合、`batch_contains_snapshot()` に `["Alice", "alice", "Alice"]` を渡すと `{"Alice": True, "alice": True}` が返ります。一致した入力の表記が何種類あるかだけを知りたい場合は `count_present()` を使います。この例では `2` です。

**RC3 後の変更（未リリース）**　同期・非同期とも、入力を分割したときに前のチャンクで調べたキーの再照会を省く場合があります。SQL の実行回数は入力によって変わります。読み取り時点を揃えるには、関連するキーを 1 回の呼び出しにまとめてください。

## 非同期で取得する

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:") as db:
        await db.batch_update({"price": 120, "currency": "JPY"})
        quote = await db.abatch_get_snapshot(["price", "currency"], require_all=True)
        assert quote == {"price": 120, "currency": "JPY"}
        flags = await db.abatch_contains_snapshot(["tax", "price"])
        assert flags == {"tax": False, "price": True}

asyncio.run(main())
```

どちらの非同期メソッドも、コルーチンが実行を始めてから内部で最初に `await` するまでに、入力リストをコピーします。コルーチンオブジェクトを作っただけではコピーされません。DB の読み取り時点は、その後ワーカーが最初に SQL で読み取るときに決まります。

同期版と同じ保証を得るには、関連するキーを 1 回の `await` にまとめます。`asyncio.gather()` で複数の読み取りを並べると、呼び出しごとに読み取り時点が決まります。待機をキャンセルしても、実行中のワーカーは処理を続けます。受付上限がある場合、その枠は処理が完了するまで解放されません。

## 保証の範囲と制約

- 1 回の呼び出しで現在の接続をロックし、`BEGIN DEFERRED` で読み取りトランザクションを開始します。対象は 1 テーブルで、最初の読み取り時点に揃います。SQL を分割しても、途中で別接続がコミットした変更は混ざりません。結果を受け取るまでに新しい変更がコミットされることはあります。
- キーワード引数 `chunk_size`（既定 900）は、重複を含めた入力の分割幅の上限です。接続の変数上限が小さければそちらを優先します。小さくするとクエリ数が増える場合があります。
- 書き込み側が価格と通貨を個別にコミットすると、その中間状態も読み取り対象です。関連する変更は[同じトランザクション](./transaction_guide.md)にまとめます。
- v1 の即時保存で、既定の無制限キャッシュまたは LRU を使います。暗号化に対応し、キャッシュの整合性設定は `manual` と `auto` のどちらでも利用できます。
- SQL の結果を取得し終えた時点でトランザクションを終了して接続ロックを解放し、その後で復号と JSON デコードを行います。
- キャッシュが温まっていても DB を読み、結果全体をメモリに保持します。WAL モードでは長時間の読み取りがチェックポイントの進行を妨げる場合があります。必要なキーだけを指定してください。全件の一貫したエクスポートには[バックアップ](./operations.md)を使います。

## エラー時の対応

トランザクション開始直後やロールバック中に一度だけ中断が入っても、読み取りトランザクションを解放して例外を返します。中断されたロールバックの後にまだトランザクションが残っている場合は、解放を一度再試行します。

空リスト `[]` でも検証を行います。失敗した場合は呼び出し元に例外が届き、通常の一括取得への自動切り替えは起きません。

| 例外 | 原因と対応 |
| --- | --- |
| `KeyError(key)` | `require_all=True` でキーが欠損しています。例外には入力順で最初の欠損キーが入ります。保存した `None` は存在する値です。 |
| `NanaSQLiteValidationError` | キーは文字列のリスト、`require_all` は真偽値、`chunk_size` は 1〜900 の整数（真偽値を除く）を指定します。v2、`memory_first=True`、TTL（永続化を含む）、フック、validkit の `validator` を使う場合は通常の参照を選んでください。接続の SQL 変数上限は 1 以上が必要です。 |
| `NanaSQLiteTransactionError` | 同じ接続でトランザクションを開始済み（直接 SQL を含む）か、読み取りトランザクションを保持するカーソルがあります。先にトランザクションを終了し、カーソルは最後まで読むか閉じます。 |
| `NanaSQLiteClosedError` | 開いている DB を使ってください。 |

## 自分の環境で比較する

開発用の依存関係を入れた環境で、リポジトリ直下から実行してください。

```sh
python -m pytest tests/test_benchmark.py -k snapshot_membership --benchmark-only
```

1,024 キーのうち半分が存在し、各値に 1,024 文字の文字列がある条件で、存在件数を数えます。値も返す方法と存在だけを返す方法を、分割幅 128 と 900 で比較します。比較する各呼び出しは独立したスナップショットを使います。SQLite や OS のページキャッシュは初期化しません。

[値の取得](./api_sync.md#batch-get-snapshot) · [存在確認](./api_sync.md#batch-contains-snapshot) · [非同期の値の取得](./api_async.md#abatch-get-snapshot) · [非同期の存在確認](./api_async.md#abatch-contains-snapshot) · [SQLite の分離レベル](https://sqlite.org/isolation.html)
