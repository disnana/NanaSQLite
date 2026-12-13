# バリデーションガイド

[validkit-py](https://github.com/disnana/Validkit) と組み合わせることで、NanaSQLite は SQLite に書き込む前にすべての値をスキーマ検証できます。

::: tip 推奨
v1.5.0 以降、より柔軟な **[Ultimate Hooks](./hooks.md)** が導入されました。独自のバリデーションロジックや Pydantic との統合が必要な場合は、Ultimate Hooks の使用を検討してください。
:::

このガイドでは、最近追加された `validator` / `coerce` 機能の実践的な使い方をまとめます。パラメータの完全な仕様は [NanaSQLite API ドキュメント](../api/nanasqlite.md) を参照してください。

## どんなときに使うか

バリデーションは次のようなケースで役立ちます。

- 不正なレコードを保存前に弾きたい
- テーブルごとのデータ構造を一貫させたい
- `"42"` のような文字列入力を型付きの値へ安全に変換したい
- サブテーブルごとに異なるスキーマを適用したい

## インストール

入力検証を有効にするには、利用する版に合わせて次のいずれかを実行します。

```bash
# 安定版
python -m pip install "nanasqlite[validation]"

# 未公開の 1.8.0rc3 は RC3 のソースツリーのルートで実行
python -m pip install ".[validation]"
```

zsh などでは `pip install nanasqlite[validation]` の角括弧がファイル名のパターンとして解釈されることがあります。上の例のように引用符で囲んでください。

`validator` に `None` 以外を指定すると、作成時に `validkit-py` が使えるかを確認します。1.8.0rc2 以降は `AsyncNanaSQLite` も同期版と同じく、利用できなければ最初の操作を待たずに `ImportError` を送出します。既定の `validator=None` では追加のインストールは不要です。

実行時には、オプション依存が利用可能かどうかを確認できます。

```python
from nanasqlite import HAS_VALIDKIT

if HAS_VALIDKIT:
    print("validkit-py が利用可能です")
else:
    print("nanasqlite[validation] をインストールしてください")
```

## 基本的なスキーマ検証

`validator` に validkit のスキーマを渡します。

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {
    "name": v.str(),
    "age": v.int().range(0, 150),
    "active": v.bool(),
}

db = NanaSQLite("users.db", validator=schema)

db["alice"] = {"name": "Alice", "age": 30, "active": True}  # OK

try:
    db["bob"] = {"name": "Bob", "age": "invalid", "active": True}
except NanaSQLiteValidationError as exc:
    print(f"バリデーション失敗: {exc}")
    print("DB には何も書き込まれていません")
```

## `coerce` による自動変換

`coerce=True` を指定すると、validkit-py が返した変換済みの値を NanaSQLite が保存します。ただし、実際に変換を行うにはフィールド側でも `.coerce()` を指定する必要があります。

```python
from validkit import v
from nanasqlite import NanaSQLite

schema = {
    "age": v.int().coerce(),
    "score": v.float().coerce(),
}

db = NanaSQLite("scores.db", validator=schema, coerce=True)
db["player1"] = {"age": "20", "score": "9.5"}

print(db["player1"])  # {"age": 20, "score": 9.5}
```

フィールド側で `.coerce()` を指定していない場合、`coerce=True` だけでは変換されません。

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"age": v.int()}
db = NanaSQLite("bad.db", validator=schema, coerce=True)

try:
    db["player1"] = {"age": "20"}
except NanaSQLiteValidationError:
    print("フィールドバリデーターが文字列入力を拒否します")
```

## テーブルごとのバリデーション

サブテーブルごとに別々のスキーマを適用できます。子テーブルは親のスキーマを自動継承することも可能です。

```python
from validkit import v
from nanasqlite import NanaSQLite

user_schema = {"name": v.str(), "age": v.int()}
score_schema = {"player": v.str(), "score": v.float().range(0.0, 100.0)}

db = NanaSQLite("app.db", validator=user_schema)

users_db = db.table("users")  # user_schema を継承
scores_db = db.table("scores", validator=score_schema)
cache_db = db.table("cache", validator=None)  # ここでは無効化

users_db["u1"] = {"name": "Alice", "age": 30}
scores_db["s1"] = {"player": "Alice", "score": 98.5}
cache_db["raw"] = {"anything": "goes"}
```

テーブル単位の `coerce` も同じ考え方です。

```python
from validkit import v
from nanasqlite import NanaSQLite

db = NanaSQLite("app.db")
coerce_schema = {"age": v.int().coerce()}
coerce_db = db.table("users_import", validator=coerce_schema, coerce=True)
coerce_db["u2"] = {"age": "31"}  # {"age": 31} として保存
```

## `batch_update()` とバリデーション

`validator` が設定されている場合、`batch_update()` は書き込み前にバッチ全体を検証します。1件でも失敗すると、全件が拒否されます。**アトミック性を優先する既定の挙動**です。

```python
from validkit import v
from nanasqlite import NanaSQLite, NanaSQLiteValidationError

schema = {"name": v.str(), "age": v.int()}
db = NanaSQLite("batch.db", validator=schema)

try:
    db.batch_update({
        "u1": {"name": "Alice", "age": 30},
        "u2": {"name": "Bob", "age": "bad"},
    })
except NanaSQLiteValidationError:
    print("アトミックに失敗し、何も書き込まれません")
```

一方、**失敗したキーだけを拒否して、通ったものだけ保存したい**場合は `batch_update_partial()` を使えます。

```python
from validkit import v
from nanasqlite import NanaSQLite

schema = {"name": v.str(), "age": v.int()}
db = NanaSQLite("batch.db", validator=schema)

failed = db.batch_update_partial({
    "u1": {"name": "Alice", "age": 30},
    "u2": {"name": "Bob", "age": "bad"},
})

print(failed)   # {"u2": "...validation..."}
print(db["u1"])  # 保存される
```

- `batch_update()` : 全件成功か全件失敗のどちらかにしたいとき
- `batch_update_partial()` : ベストエフォートで通ったものだけ取り込みたいとき

## エラーハンドリングのポイント

- ユーザー入力を扱う箇所では `NanaSQLiteValidationError` を捕捉する
- スキーマはそのテーブルを所有するコードの近くに置く
- 構造の決まらないテーブルでは `validator=None` を明示する
- 自動変換は、意図的に正規化したい入力形式にだけ使う

例外処理のパターンは [エラーハンドリングガイド](error_handling.md) を参照してください。

## 関連リファレンス

- [NanaSQLite API リファレンス](../api/nanasqlite.md)
- [AsyncNanaSQLite API リファレンス](../api/async_nanasqlite.md)
