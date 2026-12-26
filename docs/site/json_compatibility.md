# JSON バックエンドの選択

**NanaSQLite 1.8.0** では、`NanaSQLite` と `AsyncNanaSQLite` の作成時に `json_backend` を選べます。従来の自動選択が既定です。環境をまたいで読み書きの挙動を揃えたい場合は、各インスタンスで同じバックエンドを明示します。

| 設定 | 選択される処理系 | 用途 |
| --- | --- | --- |
| `"auto"`（既定） | `orjson` をインポートできれば `orjson`、それ以外は標準の `json` | 既存アプリの自動選択を維持する |
| `"json"` | Python 標準の `json` | オプションの有無にかかわらず標準の変換規則を使う |
| `"orjson"` | `orjson` | `orjson` の型変換や測定済みの特性を前提とし、未導入を検出する |

実際に選ばれた処理系は読み取り専用の `db.json_backend`（`"json"` または `"orjson"`）で確認します。`table()` で作成した子テーブルも親の選択を引き継ぎます。`nanasqlite.HAS_ORJSON` はインポート可否だけを示すため、`True` でも `json_backend="json"` を指定できます。明示した `"orjson"` を読み込めない場合は `ImportError`、指定値が不正な場合は `NanaSQLiteValidationError` が発生します。

```python
from nanasqlite import HAS_ORJSON, NanaSQLite

with NanaSQLite(":memory:") as db:
    assert db.json_backend == ("orjson" if HAS_ORJSON else "json")

if HAS_ORJSON:
    with NanaSQLite(":memory:", json_backend="orjson") as db:
        assert db.json_backend == "orjson"
```

## 依存関係とセキュリティ勧告

`[speed]`・`[dev]`・`[all]` は引き続き `orjson` を含みます。他の依存パッケージから導入される場合もあり、`"auto"` の選択は環境に左右されます。`json_backend="json"` はそのインスタンスの読み書きの選択です。インストール済みのパッケージや他のアプリでの利用には影響しません。

NanaSQLite 1.8.0 の `[speed]`・`[dev]`・`[all]` extras は `orjson` 3.13.0 を含みます。この版を対象とする既知の OSV 勧告 4 件は次のとおりです。信頼できない JSON を扱う場合は、既定の `"auto"` に任せず `json_backend="json"` を指定してください。標準 `json` は `datetime` などを自動変換しないため、保存前に値を変換します。修正版が公開された際は、対象勧告への対応を確認してから依存関係を更新し、読み書きの互換性と性能を再検証してください。

[PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) · [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) · [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) · [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406)

## 標準の json を使う

次の例では日時と大きな ID を文字列にし、保存前に非有限数を検出します。`get_fresh()` で DB から読み直すと、キャッシュに残った入力オブジェクトに頼らず、復元後の型を確認できます。

```python
from datetime import datetime, timezone
import json

from nanasqlite import NanaSQLite

event = {
    "at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
    "id": str(2**64),
    "amount": 12.5,
}
json.dumps(event, allow_nan=False)

with NanaSQLite(":memory:", json_backend="json") as db:
    assert db.json_backend == "json"
    events = db.table("events")
    assert events.json_backend == db.json_backend
    events["first"] = event
    saved = events.get_fresh("first")
    assert saved == event
    assert datetime.fromisoformat(saved["at"]).tzinfo == timezone.utc
```

### 非同期での指定

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite(":memory:", json_backend="json") as db:
        events = await db.table("events")
        assert events.json_backend == db.json_backend == "json"
        await events.aset("first", {"amount": 12.5})
        assert await events.get_fresh("first") == {"amount": 12.5}

asyncio.run(main())
```

## バックエンドを切り替える前に

選択を変えても、既存の DB ファイルを書き換える移行処理はありません。両方の処理系で表現できる標準 JSON はそのまま読み取れます。暗号化した値には同じ暗号方式と鍵が必要です。保存した日時の文字列や `null` から、変換前の Python の型や値が自動復元されることはありません。

| 対象 | 相違点と対応 |
| --- | --- |
| 日時、UUID、データクラス | `orjson` が自動変換できる値でも、標準側では `datetime.isoformat()`、`str(uuid)`、`dataclasses.asdict()` などで事前変換が必要です。入れ子の値も確認します。 |
| 空白とバイト列 | 標準側の `json.dumps(value, ensure_ascii=False)` は `,` と `:` の後に空白を入れます。`orjson` は空白を省くため、再保存でバイト長やハッシュが変わる可能性があります。 |
| `NaN`、正負の無限大 | `orjson` は `null`、標準側は `NaN`、`Infinity`、`-Infinity` と出力します。厳密な JSON や SQLite の JSON 関数との互換性が必要なら、例のように `allow_nan=False` で検証するか明示的に `None` へ変換します。 |
| 大きな整数 | `orjson` の整数書き込みには 64 ビットの範囲制限があります。標準の `json` はそれを超える整数も扱えますが、Python の桁数制限や読み手の精度に注意してください。識別子には文字列が適しています。 |
| 値の中の辞書キー | `orjson` の既定では文字列が必要です。標準の `json` は整数などのキーを文字列に変換するため、`1` と `"1"` が衝突し、読み戻すと片方が失われます。変換前にキーの型と衝突を確認してください。 |

### 1.7.1 から移行するときの確認手順

1. 現在のアプリで `orjson` の有無と版を記録し、[バックアップ](./operations.md)を作成します。依存関係が変わると `"auto"` の選択結果も変わることがあります。
2. コピーを 1.8.0 で開き、`db.json_backend` を確認します。`get_fresh()` で代表的な既存値を読み、型と値を比較します。v1 の即時保存で対応する設定なら、[スナップショット](./snapshot_reads.md)でも複数キーをまとめて確認できます。
3. コピーにテスト用の値を書き、閉じて開き直します。以前のアプリも読み続ける場合は、そちらでも同じ値を読み戻せるか確認します。

## 容量と性能の比較

利用する版と `db.json_backend` を記録し、代表的なデータで書き込み、再読み込み、保存サイズを測定します。Python・APSW のバージョン、暗号化、キャッシュの状態、トランザクション単位を揃え、通常のキャッシュヒットと DB からの読み直しを分けて比較してください。以前の環境で得た速度差は、新しい版でも再測定します。

[Python 標準の json](https://docs.python.org/ja/3/library/json.html) · [性能・最適化](./performance_tuning.md) · [変更履歴](./changelog.md)
