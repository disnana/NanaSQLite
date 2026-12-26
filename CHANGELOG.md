# 変更履歴 / Changelog

[日本語](#日本語) | [English](#english)

---

## 日本語

### [1.8.0] - 2026-12-26

**正式版です。** 1.7.1 や 1.8.0rc2 からの更新前にバックアップし、コピーで読み書きと復元を確認してください。[1.8.0 への移行ガイド](docs/site/upgrade_1_8.md)と[大量データの処理・非同期受付制御](docs/site/scale_options.md)をご覧ください。

#### 走査・一時領域・バッチ

- `iter_items` / `aiter_items` にキーワード専用の `after_key` を追加しました。値だけをキー順で処理する `iter_values` / `aiter_values` も同じ境界から再開できます。ページ間には別の変更が見える場合があります。
- `temp_store` に `"default"`・`"file"`・`"memory"` を指定すると、主接続と非同期読取プールの各接続を開くときに適用します。既定の `None` は従来の設定を維持します。
- V1 の明示取引内で `batch_update`・`batch_delete`・`batch_update_partial` がセーブポイントを使い、親子をまとめて確定できます。セーブポイントから復帰できないエラーが発生した場合は取引をロールバックしてください。データベース TTL を使う場合もロールバックで復帰できます。V2 の書き戻し単位は変わりません。

#### 非同期の受付制御と復元

- 非同期の受付上限を指定すると `admission_timeout=0` で満杯時に即座に拒否できます。`get_admission_stats()` は親子で共有する受付状況とキャンセル数を `await` なしで返します。
- Python 3.9 で受付枠の受け渡しとキャンセルが重なると、待機中に取り消した仕事を投入したり、空いた枠を失ったりする問題を修正しました。投入後のキャンセルでは書き込みが完了する場合があります。再試行の前に保存結果を確認してください。
- 非同期の親で `arestore` するとき、受付済みの仕事を待ち、読み取りプールを閉じてから復元し、開き直します。復元前の行が `query`・`fetch_all` などに残る問題を修正しました。復元の投入後はキャンセルしても完了する場合があります。プールの再作成に失敗したときは、クライアントを閉じて開き直してください。RC2 の回避手順は[非同期ガイド](docs/site/async_guide.md)にあります。
- `:memory:` や空の一時パスと読み取りプールを組み合わせた場合、作成時に `ValueError` を返します。`read_pool_size=0` を使ってください。KV 読み取りと SQL 読み取りの使い分け、バッチの確定単位を補足しました。

#### 依存関係とセキュリティ勧告

- `[speed]`・`[dev]`・`[all]` はオプション依存 `orjson` 3.13.0 を含みます。この版を対象とする既知の OSV 勧告は [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403)、[PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404)、[PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405)、[PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406) です。信頼できない JSON を扱う場合は `json_backend="json"` を指定してください。標準 `json` では `datetime` などの変換を保存前に行う必要があります。詳しくは[JSON バックエンドの互換性](docs/site/json_compatibility.md)をご覧ください。

### [1.8.0rc2] - 2026-12-13

**リリース候補**。安定版 1.7.1 や RC1 の DB はバックアップしてから、別環境で `python -m pip install "nanasqlite==1.8.0rc2"` を実行してください。[使い分けと移行例](docs/site/rc2.md)もご確認ください。

#### 新機能とオプション

| 用途 | 同期 / 非同期 | 選択条件 |
| --- | --- | --- |
| 未登録時だけ保存 | `put_if_absent` / `aput_if_absent` | 挿入成功時のみ True。保存済みの null も維持 |
| 存在する件数を確認 | `count_present` / `acount_present` | `chunk_size=900`。同じ時点で異なる入力キーを数え、値は復号しない |
| JSON の一致文書を取得 | `find_items_by` / `afind_items_by` | `limit=100`。平文 JSON でキーと値をまとめて取得。`find_by` も `after_key` に対応 |
| キーだけを走査 | `iter_keys` / `aiter_keys` | `batch_size=1000`。`after_key` の次から再開。ページ間に変更が見える |
| キャッシュを調べる | `get_cache_stats` / `aget_cache_stats` | 実値・欠損の件数、容量、TTL の設定を確認 |
| 失効対象を選ぶ | `ttl_scope` | TTL 専用。`"cache"` 相当が既定。`"database"` は保存行の削除も試みる。旧 `cache_persistence_ttl` と矛盾する指定は拒否 |

先頭 3 操作は取引・読み取りが進行していない V1 即時保存専用で、TTL・フック・validator には対応しません。非同期版は同期版と同じ名前でも利用できます。

#### 保存と整合性

- TTL の欠損記録や遅れて届いた失効通知が新しい保存値を削除する問題と、全枠失効時の例外や管理情報の蓄積を修正しました。別接続の変更がある場合は削除を見送ることがあります。厳密な期限には明示的な期限列を使ってください。
- V2 の `batch_update` は全件を変換した後にまとめて受け付けます。書き戻し時の確定はチャンク単位です。V1 親で子だけに `memory_first=True` を指定すると作成時に拒否します。`refresh`、親の復元後の子孫の接続とキャッシュも修正しました。
- 同じ接続の子テーブルの `increment` や `patch` が外側の取引を巻き戻す問題を修正しました。rollback 時は全テーブルのキャッシュを失効させ、`batch_delete` は確定後に反映します。
- 非同期の明示取引中は開始タスクから直接 await してください。別タスクは `NanaSQLiteTransactionError` になります。取引中の SQL 読み取りはプール利用時も主接続です。キャンセル後の後始末は受付期限に妨げられません。確定中に取り消した場合は保存状況を確認してください。

#### 結果・速度・互換性

- 生成列を含む取得・出力、`offset` 単独、SQL `upsert` の更新行 ID、`alist_indexes` の辞書形式の説明を訂正しました。取込時に列集合の異なる行があれば保存前にエラーにします。スナップショットは NOCASE の既存表でも要求したキー表記で返します。
- `items` と `values` も `after_read` を通ります。`to_dict` と `copy` は変換前の値を維持します。`clear` 時に一意性索引を無効化します。V1 の新規文字列キーと単独の組み込み `UniqueHook` などの条件が揃うと、`batch_update_partial` の反復走査を省きます。
- 既存の JSON バックエンド選択と保存形式は維持します。過去の欠落は更新では復元できません。コピーで再オープン後のキーと値を照合してください。

### [1.8.0rc1] - 2026-12-13

**リリース候補**。安定版と分けて試すには、新しい仮想環境で `python -m pip install "nanasqlite==1.8.0rc1"` を実行してください。

#### 1.7.1 からの変更点

| 機能 | 同期 / 非同期 | オプションと動作 |
| --- | --- | --- |
| [同じ時点の値を一括取得](docs/site/snapshot_reads.md) | `batch_get_snapshot()` / `abatch_get_snapshot()` | `require_all=False` は存在するキーだけを返します。`True` は入力順で最初の欠損に `KeyError` を送出します。 |
| [同じ時点で存在確認](docs/site/snapshot_reads.md) | `batch_contains_snapshot()` / `abatch_contains_snapshot()` | 復号やデコードを省き、重複をまとめてキーごとに真偽値を返します。保存した `null` は `True` です。 |
| SQL の分割 | 両スナップショット API | `chunk_size` は 1〜900 の整数（既定 900）。接続の変数上限が小さい場合はその上限まで自動で縮小します。 |
| [JSON の処理系を選択](docs/site/json_compatibility.md) | `NanaSQLite` / `AsyncNanaSQLite` | `json_backend="auto"`（既定）は従来どおり `orjson` をインポートできれば使い、なければ標準の `json` を使います。`"json"` と `"orjson"` に固定できます。 |

- `require_all`、`chunk_size`、`json_backend` はキーワード専用です。読み取り専用の `db.json_backend` で選択結果を確認できます。`table()` の子テーブルも選択を継承します。指定した `"orjson"` が利用できなければ `ImportError`、指定値が不正なら `NanaSQLiteValidationError` が発生します。
- スナップショットの読み取り時点は、分割数にかかわらず 1 回の呼び出しで最初に SQL がデータを読んだ時点です。非同期版はコルーチンの実行開始時にキーをコピーし、受付待ち中のリスト変更の影響を受けません。

#### 修正と移行時の注意

- `validator` に `None` 以外を指定して `validkit-py` が未導入の場合、`AsyncNanaSQLite` は初回操作を待たず、同期版と同じく作成時に `ImportError` を送出します。[導入方法](docs/site/validation_guide.md)
- APSW 3.40 で `cache_consistency="auto"` の変更検知時に `AttributeError` が発生する問題を修正しました。既定は引き続き `"manual"` です。
- スナップショットの開始直後や終了処理中に一度だけ中断が入っても、読み取りトランザクションを解放して例外を返します。後続の書き込みは通常どおり自動コミットされます。
- 従来の `batch_get()` はキャッシュを使います。新 API はキャッシュを参照・更新しません。v1 の即時保存専用です。v2、`memory_first`、TTL、フックには対応しません。同じ接続で開始済みのトランザクションを終了し、読み取り中のカーソルは先に閉じてください。
- JSON の処理系を変えても既存データは自動変換されません。切り替え前に DB のコピーで日時、大きな整数、非有限数などの読み書きを確認してください。暗号化済みの値には従来と同じ方式と鍵が必要です。
- `[speed]`・`[dev]`・`[all]` は引き続き `orjson` を含みます。利用中の版と以下の勧告を照合し、更新時は互換性を再検証してください。[PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) · [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) · [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) · [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406)

### [1.7.1] - 2026-12-09

- `batch_update_partial()` は、行間検証が必要な場合にだけ受理済み行の辞書をコピーします。フックがない場合や行単位の検証だけの場合は、このコピーを省きます。
- インデックス付き `UniqueHook` のバッチ検証で、組み込みの文字列は辞書で重複を照合します。ほかの型は従来と同じ順序で等価比較します。
- v2 フラッシュは既存のトランザクション単位で一時リストを作ります。容量制限付きキャッシュの `to_dict()` と同期・非同期のイテレーターでも、一時オブジェクトの保持量を削減しました。

### [1.7.0] - 2026-11-18

- JSON フィールドに索引を作る `create_json_index()` と、一致するキーをキー順に返す `find_by()` を同期・非同期 API に追加しました。索引は任意で、更新と削除は SQLite が反映します。真偽値と数値を区別し、`include_type=True` で JSON 型も索引に記録できます。
- KVS で追加の `UNIQUE` 制約に抵触したとき、別のキーの既存行が削除される不具合を修正しました。同じキーへの再代入は SQLite の UPDATE として処理し、rowid を保持します。独自のトリガーで上書きを監視する場合は UPDATE を対象にしてください。
- v2 の手動モードでは、競合のない KVS の `flush(wait=True)` を呼び出し元で完了できるようにし、初回保存のワーカー起動待ちを省きました。`check_errors=True` を指定すると未解決の保存失敗を例外で確認できます。複数の呼び出し元が同時に閉じる場合も、保存完了まで接続を保持します。
- v2 の子テーブルを閉じると親の保存が止まる問題、並行読み書きで古い値がキャッシュに戻る問題、非同期 SQL 読み取りで保存待ちの変更が見えない問題を修正しました。JSON パス取得でも真偽値・文字列・配列・オブジェクトの型を保持します。
- 容量制限付きキャッシュでも `items()`、`values()`、`to_dict()` が全件を返し、`UniqueHook` がキャッシュから外れた行の重複を検出します。平文の一括読み取りと全件列挙では JSON デコーダーを走査ごとに選択し、`batch_get()` は SQLite から読んだ行をまとめてキャッシュに反映します。
- 不正な JSON パスは索引の作成前に拒否し、strict モードの SQL 句長制限は式の走査前に適用します。ドキュメント生成で使う picomatch では繰り返し extglob を無効化しました。

### [1.6.2] - 2026-10-19

- 子・孫テーブルでも親の暗号化と SQL 検証設定が適用されるよう修正しました。既存の平文データの移行方法は[運用ガイド](docs/site/operations.md)を参照してください。自動変換は行いません。
- 引用符付き SQL 関数でも関数制限を適用し、正規表現フックでは繰り返しや条件分岐を組み合わせた危険なパターンの検出を強化しました。
- 即時保存の部分更新で、一意性の検証から保存までを同じロックで保護します。別接続・別プロセスやv2の保存待ち書き込みへの保証は追加しません。
- RPI の self-hosted ベンチマークを main の push・手動実行に限定しました。PR のベンチマークは既存の hosted ワークフローで実行します。
- ソース配布からのビルドに必要な setuptools の下限を修正し、READMEの公開済み機能の案内を更新しました。
- ドキュメント生成で使うVueとsource-map-jsを修正版へ更新し、依存関係監査の指摘を解消しました。

### [1.6.1] - 2026-09-05

- docsのPostCSS・nanoid・Browserslistを修正版へ更新し、Bun Auditの指摘を解消しました。 / Update vulnerable docs dependencies and pass Bun Audit.

- 通常の一括読取りを追加最適化しました。同期版は既知の未存在キーを含む場合も辞書の高速経路を使い、非同期版は全件ヒットで辞書内包表記、混在時は局所変数を使います。

- 実DBの書込みロック後に一部の失敗行が復旧対象から漏れる問題と、古いDLQの再試行が新しいKVS更新・削除を上書きする問題を修正しました。
- 全件キャッシュヒット時の `batch_get()` にも読み取りフックを適用します。既定のフックなし一括読取りは辞書の高速経路を使います。
- 上限なしの非同期処理も、呼出元のキャンセル後に終了を待つようにしました。トランザクションによる終了失敗からの復旧も可能です。
- ベンチマークを実ファイルDB・別プロセス・時間とメモリの分離・保存値照合で再構成しました。Actionsは同一ジョブで旧版と変更版を交互に測定します。

- 保存状態を取得する `get_status()` / `aget_status()` と、例外文・値を伏せる `get_dlq_summary()` / `aget_dlq_summary()` を追加しました。待ち件数・待ち時間・処理中状態・累積失敗・DLQ破棄件数を確認できます。
- `AsyncNanaSQLite` に `max_pending_operations` と `admission_timeout` を追加しました。子テーブルで枠を共有し、投入後のキャンセルでは実処理終了まで枠を保持します。初期化と終了処理も呼び出し元のキャンセルから保護します。
- `iter_items()` / `aiter_items()` を追加しました。キャッシュを全件ロードせず、復号・読み取りフックを適用したキー順の分割走査ができます。
- 即時保存向けの `cache_consistency="auto"` を追加しました。別接続のコミット・共有接続の変更・ロールバックを考慮し、古い値・未存在キャッシュ・フックインデックスを無効化します。既定は従来の `manual` です。
- 内部エンジンの `get_dlq_summary()` は `error` に固定コード `write_failed` を返します。詳細は信頼されたコードで既存の `get_dlq()` を使用してください。
- 利用方法・一貫性の範囲・キャンセルの契約は [運用ガイド](docs/site/operations.md) を参照してください。

### [1.6.0] - 2026-07-22

#### 安定性・データ保護

- `backup()` を安全な既定動作へ更新しました。v2 / `memory_first` の同期フラッシュ、DLQ検査、同一ディレクトリの一時DB作成、`PRAGMA integrity_check`、原子的置換を行います。
- `backup(..., verify=False, flush=False, allow_incomplete=True)` により、必要な場合だけ各安全機構を明示的に緩和できます。
- `restore()` は置換前に入力DBを検証し、SQLiteオンラインバックアップAPIでlive WALを含む一貫したスナップショットを作成します。
- restore失敗時にv2エンジンを復旧し、親と `table()` 子インスタンスが単一のエンジンを共有するよう修正しました。
- トランザクションのrollbackとrestore後にキャッシュおよびフックの逆引きインデックスを無効化し、古い値の観測を防ぎます。

#### 新機能

- `increment()` / `aincrement()` を追加しました。数値または辞書のトップレベル数値フィールドをSQLiteトランザクション内で原子的に更新します。
- `patch()` / `apatch()` を追加しました。辞書値を浅くマージし、暗号化・hooks・LRU/TTL・v2・`memory_first`の全モードで同じ契約を提供します。

#### 開発・品質

- `niltest==1.2.1` をPython 3.10以上限定の開発dependency groupとして追加し、決定的な内部ロジックだけを専用specで検証します。
- 配布物検査を追加し、niltestが通常依存・製品コード・wheel/sdistへ混入しないことをCIで確認します。
- 原子的更新、検証付きバックアップ、非同期APIの回帰テストとベンチマークを追加しました。

### [1.5.8] - 2026-07-04

#### 品質改善

- **QUAL-01: `table()` の重複インスタンス警告を追加**（`core.py`, `async_core.py`）
  - 同じDB・同じテーブルに対して複数の `table()` インスタンスが生きている場合、独立キャッシュによる古い値の観測リスクを `UserWarning` で知らせるようにしました。
  - チェックは `table()` 生成時のみ実行し、通常の読み書き・一括取得などのホットパスには処理を追加していません。
  - 同期・非同期 API ともに、意図的に複数インスタンスを使う場合は `warn_duplicate_table_instance=False` で抑制できます。
  - API ドキュメントにキャッシュ整合性の注意と抑制オプションを追記しました。

### [1.5.7] - 2026-06-22

#### パフォーマンス改善

- **PERF-30: フック無し `__setitem__` の不要な旧値取得を省略**（`core.py`）
  - `on_write_success` 用の `old_value` はフックが登録されている場合だけ取得するようにしました。
  - デフォルト構成の単体書き込みで、余分なキャッシュ/DB 確認を避けます。
- **PERF-31 / PERF-32: `batch_get()` の一括取得ホットパスを軽量化**（`core.py`）
  - DB 未取得キー判定を、結果全体ではなく DB に問い合わせたキーだけに限定しました。
  - フルチャンク用の `IN (...)` プレースホルダー文字列を事前計算し、大量キー取得時の文字列生成を減らしました。
- **PERF-33: `AsyncNanaSQLite.abatch_get()` の全件キャッシュ既知パスを高速化**（`async_core.py`）
  - デフォルトの unbounded キャッシュかつフック無しで、要求キーがすべてキャッシュ済みまたは既知の未存在キーの場合、executor 往復なしで返します。
- **PERF-34: `load_all()` のデフォルトキャッシュ投入を一括化**（`core.py`）
  - サイズ制限なし unbounded キャッシュでは、1件ずつ `cache.set()` せず背後の dict をまとめて更新します。
- **PERF-35: `memory_first=True` を追加**（`core.py`）
  - KVS CRUD を全件ロード済みメモリ上で完結させ、差分は v2 engine の time flush でバックグラウンド永続化します。
  - デフォルトでは `flush_interval=5.0` 相当で、`close()` 時は v2 engine の最終 flush により永続化されます。
  - 既存挙動には影響しない明示オプションです。全件メモリ保持が前提のため、LRU/TTL や `cache_size` 付きキャッシュとは併用できません。
  - v2 engine の time flush は、変更が無い場合に空 flush をワーカーへ投げないようにしました。
  - pytest-benchmark と Actions のベンチ集計に memory-first CRUD ベンチを追加しました。

### [1.5.6b1] - 2026-05-24

#### セキュリティ修正

- **SEC-01: `query(..., columns=[...])` のサブクエリ拒否を強化**（`core.py`）
  - `ORDER BY` / `GROUP BY` と同様に、列式でも `SELECT` / `FROM` などのサブクエリ系キーワードを strict モードで拒否するようにしました。`COUNT(*) AS total` などの通常の集計式は引き続き利用できます。
- **SEC-02: `create_table()` の列型定義でトップレベルのカンマ注入を拒否**（`core.py`）
  - `DECIMAL(10,2)` のような括弧内カンマは許可しつつ、`TEXT, injected INTEGER` のような列定義割り込みを拒否します。
- **BUG-02: V2 デッドレターキュー (DLQ) の無制限成長を抑制**（`v2_engine.py`）
  - DLQ にデフォルト上限 `1000` を追加し、上限到達時は最古エントリを破棄して新しい失敗を保持します。`V2Config(max_dlq_size=...)` または `v2_max_dlq_size=...` で調整でき、`None` を指定すると従来通り無制限にできます。
- **SEC-03: `V2Engine` の KVS / DLQ 復旧経路で unsafe table_name を拒否**（`v2_engine.py`）
  - `V2Engine` を直接利用した場合でも、`kvs_set()` / `kvs_delete()` / `kvs_get_staging()` と DLQ 復旧処理でテーブル名を検証し、SQL 断片へ unsafe な名前を連結しないようにしました。
- **SEC-04: `pragma()` の書き込み可能 PRAGMA を制限**（`core.py`）
  - `schema_version` や `table_info` などの情報取得系 / 危険な PRAGMA は読み取りのみ許可し、設定できる PRAGMA を明示的な allowlist に分離しました。

#### バグ修正

- **QUAL-01: `AsyncNanaSQLite` の `lock_timeout` 転送漏れを修正**（`async_core.py`）
  - `AsyncNanaSQLite(..., lock_timeout=...)` で指定した値が内部の `NanaSQLite` インスタンスに渡されず、非同期 API ではロック取得タイムアウトが実質的に無効になっていた問題を修正しました。
  - `AsyncNanaSQLite.table()` で作成したサブテーブルも、親インスタンスの `lock_timeout` を継承することを回帰テストで確認しました。

#### パフォーマンス改善

- **PERF-01: `AsyncNanaSQLite.aget()` / `acontains()` のキャッシュ済みホットパスを高速化**（`async_core.py`）
  - デフォルトの unbounded キャッシュで、キャッシュ済みキーおよび既知の未存在キーを executor 往復なしで返すようにしました。キャッシュミス、LRU/TTL、フック付き読み取りは従来通り同期 DB 側へ委譲します。
  - 非同期ベンチマークにキャッシュ済み読み取りと既知未存在キー読み取りのケースを追加しました。

#### ドキュメント

- 非同期 API ドキュメントに `lock_timeout` の説明を追加しました。

### [1.5.5] - 2026-04-30

#### セキュリティ修正 (Security Remediation)

- **F-002: UniqueHook における状態不整合の解消**（`core.py`, `hooks.py`, `protocols.py`）
  - DB 書き込み失敗時にメモリ上のインデックスのみが更新される不整合を修正しました。`NanaHook` に `on_write_success` / `on_delete_success` コールバックを追加し、DB への書き込みが確定したタイミングでインデックスを更新する「確定後反映モデル」に移行しました。
- **F-003: ORDER BY / GROUP BY 句への SQL 注入脆弱性の強化**（`core.py`）
  - プレースホルダが使用できない `ORDER BY` / `GROUP BY` 句に対して、英数字・アンダースコア・スペース・カンマ・ドット・括弧・比較演算子・引用符類（`'`, `"`, `` ` ``, `[`, `]`）などの安全な文字のみを許可するホワイトリスト検証を導入しました。また、サブクエリキーワード（`SELECT`、`FROM` 等）の検出と構造的インジェクションパターン（`--`、`/*`、`;`）の事前チェックを追加しました。
- **F-004: デッドレターキュー (DLQ) における機密情報露出の防止**（`v2_engine.py`）
  - 背景フラッシュ失敗時のログ出力において、ペイロードデータがログに露出しないことを確認・強化しました。`get_dlq()` の docstring にセキュリティ警告を追加しました。
- **F-005: ExpiringDict (TTL キャッシュ) におけるレースコンディションの修正**（`utils.py`）
  - キャッシュ期限切れ処理中にキーが更新された場合、新しい値が誤って削除されるレースコンディションを修正しました。**Compare-and-Delete (CAS)** パターンを導入し、削除実行時に検出時の expiry タイムスタンプを照合するようにしました。

#### ドキュメントの改善

- **F-001 (atexit) の制限事項に関する明文化**（`README.md`, `v2_architecture.md`）
  - v2 モードにおいて、OS による強制終了 (`SIGKILL`) 時にデータが消失するリスクと、重要データに対する `flush(wait=True)` または `immediate` モードの利用推奨を明記しました。

---

### [1.5.4] - 2026-04-19

#### バグ修正

- **BUG-01 (pop hook lock): `pop()` の `before_delete` フックをロック内へ移動**（`core.py`）
  - `pop()` の非 v2 モードで `before_delete` フックがロック外で呼ばれていたため、`__delitem__` の SEC-05 修正との一貫性が失われていました。
  - 非 v2 パスで `before_delete` の呼び出しを `_acquire_lock()` ブロック内に移動し、フック実行と DB 削除をアトミックに実行するよう修正しました。`self._lock` は `threading.RLock` のため同一スレッドからの再入呼び出しもデッドロックしません。
  - また、フックが例外を送出した場合に DB 削除が実行されず、キーが保持されることを確認しました。

- **BUG-02 (batch_update hook result): `batch_update()` でフック変換値を常に適用**（`core.py`）
  - `batch_update()` の非 coerce パスにおいて `before_write` フックの返り値が無視されていたため、`PydanticHook` などの変換フックが `__setitem__` では機能するのに `batch_update()` では機能しないサイレントな不整合が発生していました。
  - `if self._coerce:` の 2 分岐構造を廃止し、統一された copy-on-write パターンに変更しました。フックが値を変更しない場合は新しい dict は生成されません（メモリ効率を維持）。
  - `ValidkitHook` は `coerce=False` 時に自身でフック内部で変換を行わないため、既存の coerce=False テストとの後方互換性は維持されています。

- **BUG-03 (batch_delete hook lock): `batch_delete()` の `before_delete` フックをロック内へ移動**（`core.py`）
  - `batch_delete()` の非 v2 モードで `before_delete` フックがロック外で呼ばれていました。
  - v2 モードではフックはロック外（`__delitem__` v2 パスと同様）、非 v2 モードではロック内で実行するよう修正しました。

#### セキュリティ修正

- **SEC-05: `UniqueHook` TOCTOU 競合状態の修正**（`core.py`, `hooks.py`）
  - `__setitem__` において `before_write` フックの呼び出しをロックの外側で行っていたため、マルチスレッド環境で UniqueHook の一意性チェックと DB 書き込みの間に別スレッドが割り込む TOCTOU 競合が発生していました。
  - 非 v2 モードでは `__setitem__` の `before_write` および `__delitem__` の `before_delete` の呼び出しを `_acquire_lock()` の内側に移動し、一意性チェック・削除前チェックと DB 更新をアトミックに実行するよう修正しました。`self._lock` は `threading.RLock` のためフックからの再入呼び出しでもデッドロックは発生しません。
  - UniqueHook の docstring を更新し「WARNING」を削除して修正済みの動作を記載しました（SEC-03 → SEC-05）。
  - v2 モードでは非同期フラッシュ構造上の制約があるため、v2 モードでの厳格な一意制約には SQLite UNIQUE 制約の使用を推奨します。

#### セキュリティ強化

- **SEC-06 opt-in: `google-re2` による ReDoS 対策強化**（`compat.py`, `hooks.py`, `pyproject.toml`）
  - `pip install nanasqlite[re2]` で `google-re2`（RE2 エンジン）をインストールすると、`BaseHook` のすべての正規表現コンパイルおよびマッチングに RE2 エンジンが使用されます。
  - RE2 エンジンは線形時間計算量を保証するため、どんなパターンでも ReDoS 攻撃が不可能になります。
  - RE2 利用時は `logging.debug` でメッセージを出力します（`nanasqlite.compat` ロガー）。
  - RE2 非インストール時は従来通りの危険パターンブラックリスト検証が機能します。
  - `pyproject.toml` に `re2 = ["google-re2>=1.1"]` オプション依存と `all` extras への追加。
  - `dev` extras にも `google-re2>=1.1` を追加し、CI テストで実際の RE2 エンジンを使用するよう変更。
  - エラーメッセージを更新し `pip install nanasqlite[re2]` への案内を追記。
  - **`re_fallback` パラメータを `BaseHook` に追加**: RE2 が対応していないパターン（後方参照 `(\w)\1`、先読み `(?=...)` 等）を使用した場合のフォールバック動作を制御。
    - `re_fallback=False`（デフォルト）: RE2 の `re2.Error` をそのまま伝播させ、ReDoS 保護を維持。
    - `re_fallback=True`: `warnings.warn` を出力した上で標準 `re` エンジンにフォールバック。このパターンでは ReDoS 保護が無効になります。

#### パフォーマンス改善

- **PERF-01: `UniqueHook` — `use_index=True` opt-in 逆引きインデックス**（`hooks.py`）
  - 従来 `before_write` のたびに `db.items()` で全件スキャン（O(N)）していたため、大規模テーブルで著しいボトルネックになっていました。
  - `UniqueHook("email", use_index=True)` を指定すると、最初の書き込み時にのみ O(N) の逆引きインデックスを構築し、以降の一意性チェックを O(1) で実行します。
  - インデックスは `before_write`・`before_delete` コールバックで自動更新されます。フックライフサイクル外でDBを変更した場合は `hook.invalidate_index()` でインデックスを再構築できます。
  - 後方互換: `use_index=False`（デフォルト）では従来の O(N) 動作が維持されます。

- **PERF-02: `BaseHook.__init__` — コンパイル済み `Pattern` 型の再コンパイル省略**（`hooks.py`）
  - 非 RE2 モードで既コンパイル済みの `re.Pattern` オブジェクトを渡した場合、`re.compile()` による再コンパイルを省略してコンパイル済みオブジェクトをそのまま利用します。
  - セキュリティ上の要件として、`pattern.pattern` テキストに対する `_validate_regex_pattern` の ReDoS バリデーションは引き続き実行されます（コンパイル済み Pattern を経由してブラックリストを迂回できないよう保証）。
  - これにより安全性を維持したままフック初期化時のオーバーヘッドを削減しました。

#### セキュリティ強化（前倒し）

- **SEC-01: DLQ ペイロード漏洩リスクのドキュメント化**（`v2_engine.py`）
  - DLQ エントリには KVS の `op["value"]`（シリアライズ済み値）が含まれるため、非暗号化DBでは `get_dlq()` 経由でプレーンテキスト値が外部に漏洩するリスクがあります。
  - `DLQEntry` dataclass・`_add_to_dlq()`・`get_dlq()` の各 docstring に **SEC-01** セキュリティ注記を追加し、本番環境でのロギング・モニタリング連携時の注意点を明記しました。

#### コード品質改善（前倒し）

- **QUAL-01: `compat.py` — `re2_module` 型アノテーション改善**（`compat.py`）
  - `re2_module = None  # type: ignore[assignment]` を `re2_module: types.ModuleType | None = None` に変更し、mypy が使用箇所で型を追跡できるようにしました。

- **QUAL-02: `v2_engine.py` — `DLQEntry` dataclass 導入**（`v2_engine.py`）
  - DLQ の内部表現を `list[tuple[str, Any, float]]` から `list[DLQEntry]` に変更しました。`DLQEntry` は `dataclass` で定義された明示的な型です。`get_dlq()` の戻り値（`list[dict]`）は後方互換を維持します。


---

### [1.5.3rc3] - 2026-04-07

#### パフォーマンス改善

- **PERF-21: `execute_many()` — Python ループ → `cursor.executemany()` に変更**（`core.py`）
  - `execute_many()` の実装がバインドパラメータのリストを Python の `for` ループで一件ずつ `cursor.execute()` していました。APSW 組み込みの `cursor.executemany()` を使うことで Python 側の関数呼び出しオーバーヘッドを排除しました。
  - 影響テスト: `test_execute_many`・`test_import_from_dict_list` で約 15% 高速化。

- **PERF-22: `batch_delete()` — フック未登録時の事前チェックループを省略**（`core.py`）
  - `batch_delete()` は削除前に全キーに対して `_ensure_cached()` を呼び出していましたが、その唯一の目的は `before_delete` フックの呼び出しでした。`_has_hooks` が `False` の場合（デフォルト）にはこのループ全体を完全にスキップするよう変更しました。
  - 影響テスト: `test_batch_delete` でフックなし時のオーバーヘッドを削減。

- **PERF-23: `batch_update()` — シリアライズをロック外へ移動・`dict.update()` 使用・`_absent_keys` ガード追加**（`core.py`）
  - シリアライズ（`_serialize()` 呼び出し）は SQLite 接続に触れない純粋な Python/JSON 処理であるため、`_acquire_lock()` の外に移動しました（`__setitem__` と同様の方針）。
  - Unbounded モードのキャッシュ更新を per-key 代入ループから `dict.update()` に変更しました。`dict.update()` は C レベルで実装されており、Python ループの約 6 倍高速です。
  - v2 パスも同様に `dict.update()` + ガードを適用。
  - `_absent_keys.discard()` の per-key 呼び出しを `if self._absent_keys: self._absent_keys.difference_update(mapping.keys())` に置き換え、空セット時のハッシュ計算を完全に排除しました。
  - 影響テスト: `test_batch_write_100`・`test_batch_update_partial_100` で約 9% 高速化。

- **PERF-24: `batch_update_partial()` — `dict.update()` + `_absent_keys` ガード適用**（`core.py`）
  - `batch_update()` (PERF-23) と同様の最適化を `batch_update_partial()` の v1 / v2 両パスに適用しました。

- **PERF-25: `batch_delete()` — `_absent_keys.add()` per-key → `_absent_keys.update(keys)` に変更**（`core.py`）
  - 削除後のキャッシュ更新で、キーごとに `_absent_keys.add(key)` を呼び出していたものを `_absent_keys.update(keys)` の一括呼び出しに変更しました。ハッシュ計算コストとセット内部の再割り当て回数を削減します。
  - v2 パスも同様に変更。

- **PERF-26: `begin_transaction()` / `commit()` / `rollback()` — `execute()` オーバーヘッドをバイパス**（`core.py`）
  - これらのメソッドは内部で `self.execute("BEGIN IMMEDIATE")` 等を呼び出していましたが、`execute()` には v2 モード判定・SQL 文字列の `strip().upper()` 処理・追加の `_check_connection()` 呼び出しが含まれます。`with self._acquire_lock(): self._connection.execute(...)` を直接使うことでこれらのオーバーヘッドを排除しました。
  - 影響テスト: `test_context_manager_transaction`・`test_begin_commit`・`test_begin_rollback` で高速化。

- **PERF-29: `_serialize()` — 暗号化なし時の早期リターン**（`core.py`）
  - `__init__` 時に `_no_encrypt: bool` フラグを事前計算し、暗号化が無効な場合（デフォルト）は `if self._fernet:` / `if self._aead:` の 2 回の属性ルックアップをスキップして即座に返すようにしました（PERF-20 と同様の手法）。
  - 影響テスト: `test_nested_write`・`test_write_encryption[plaintext]`・その他全書き込みパスで微小な高速化。

---

### [1.5.3rc2] - 2026-04-07

#### バグ修正

- **[Medium] BUG-01: `setdefault()` + `before_write` 変換フック組み合わせ時の返値誤り**（`core.py`）
  - PERF-18 最適化で `self[key] = default` 後に `self[key]` を再読み込みせず直接 `default` を `after_read` フックに渡す実装としましたが、`ValidkitHook(coerce=True)` や `PydanticHook` のように `before_write` フックが値を変換する場合に誤った値を返す問題がありました（例: `"hello"` → `"HELLO"` と変換されるフックがあっても `"hello"` を返してしまう）。
  - **修正**: `self[key] = default` の後、`_has_hooks` が True の場合はキャッシュから実際に格納された値を読み直してから `after_read` フックを適用するよう変更しました。フックがない場合は従来どおり `default` を直接返します（パフォーマンス最適化を維持）。
  - 対応する POC: `etc/poc/poc_bug01_setdefault_coerce_hook.py`

#### パフォーマンス修正（v1.5.3rc2 ベンチマーク低下対応）

- **[High] PERF-14: Unbounded モード `__getitem__` の try/except 高速パス**（`core.py`）
  - キャッシュヒット時のホットパスで `.get(key, _NOT_FOUND)` + センチネル同一性比較を使用していました。Python の辞書直接アクセス `d[key]` は `try/except KeyError` パターンで呼び出すと、センチネルオブジェクト生成・キーワード引数処理・同一性比較が不要になり約 1.9 倍高速になります。`test_single_read_cached` で **-15%** の改善を確認。
  - `_ensure_cached()`・`__getitem__`・`get()` のすべての Unbounded ホットパスに適用しました。

- **[High] PERF-15: Unbounded モード `get()` の try/except 高速パス**（`core.py`）
  - PERF-14 と同様の最適化を `get()` メソッドに適用しました。`test_read_encryption[fernet]` で **-11.6%** の改善を確認。

- **[High] PERF-16: Unbounded モード `__contains__` の try/except 高速パス**（`core.py`）
  - PERF-14 と同様の最適化を `__contains__` メソッドに適用しました。

- **[Medium] PERF-17: `_update_cache` での空セット `discard()` 呼び出し省略**（`core.py`）
  - v1.5.2 の `_absent_keys` 導入以降、`_update_cache()` は毎回 `self._absent_keys.discard(key)` を呼んでいました。書き込み中心のワークロードでは `_absent_keys` は空のままのため、無駄なハッシュ計算が発生していました。`if self._absent_keys:` ガードを追加し、空セットの場合はスキップするよう変更しました。

- **[Medium] PERF-18: `setdefault()` の冗長な `self[key]` 呼び出し省略**（`core.py`）
  - `setdefault()` はキーが存在しない場合に `self[key] = default` で書き込み後、さらに `self[key]` で読み戻していました。書き込み後の値はすでに既知であるため、再度の `__getitem__` 呼び出しを省略してデフォルト値を直接返すよう変更しました。また Unbounded モードでは `_cache.get()` のポリモーフィックな呼び出しを `_data[key]` 直接アクセスに置き換えました。

- **[Medium] PERF-19: `pop()` の Unbounded モードでの直接 `_data` アクセス**（`core.py`）
  - `pop()` は値の取得に `self._cache.get(key)` を使用していました。Unbounded モードでは `_data` に実値が直接格納されているため、`self._data[key]` で取得することでポリモーフィックなメソッドディスパッチ（LRU では `move_to_end()` を伴う）を回避できます。

- **[Medium] PERF-20: `_has_hooks` 事前計算フラグによる全ホットパスの高速化**（`core.py`）
  - `__getitem__`・`__setitem__`・`__delitem__`・`get()`・`get_fresh()`・`batch_get()`・`pop()`・`setdefault()`・`batch_update_partial()`・`batch_delete()` のすべてのホットパスで `if self._hooks:` を使用していました。これは毎回リストの `__len__` を呼び出すオーバーヘッドがあります。`__init__` 時に `self._has_hooks: bool = bool(self._hooks)` を事前計算し、`add_hook()` 時も更新するよう変更しました。

#### テスト

- `tests/test_v153_perf_fixes.py` に以下を追加（PERF-14〜20 の動作検証 および BUG-01 回帰テスト）:
  - キャッシュヒット時の `__getitem__` / `get()` / `__contains__` の正確性
  - `_update_cache` の空 `_absent_keys` 時のスキップ動作
  - `setdefault()` の新キー・既存キーの返値（フックあり・なし）
  - `pop()` の Unbounded モードでの正確性
  - `_has_hooks` の初期化・`add_hook()` 後の更新確認
  - BUG-01: `before_write` 変換フック付き `setdefault()` の正確な返値検証

### [1.5.3rc1] - 2026-04-07

#### パフォーマンス修正（v1.5.3 プレリリース監査）

- **[High] PERF-07: 共通 SQL 文字列の `__init__` 時事前計算**（`core.py`）
  - `__setitem__`・`__delitem__`・`__contains__`・`__len__`・`_write_to_db`・`_read_from_db`・`_delete_from_db`・`load_all`・`batch_update`・`batch_delete` の全ホットパスで、毎呼び出し f-string によって同一の SQL 文字列（テーブル名を含む INSERT / DELETE / SELECT 等）を再構築していました。`__init__` 時に 6 種類の SQL テンプレートを事前計算してインスタンス変数に保持し、ホットパスでは直接参照するよう変更しました。
  - **効果**: 書き込み・読み込み・削除・カウント等の全 KV 操作で文字列構築コストを排除。`test_single_write` / `test_execute_raw` / `test_sql_insert_single` の改善に寄与。

- **[Medium] PERF-08: Unbounded モードでの `to_dict()` / `copy()` MISSING フィルタ省略**（`core.py`）
  - Unbounded モードでは `_data` に MISSING センチネルが格納されることはないため、毎回 `{k: v for k, v in _data.items() if v is not MISSING}` で全要素の同一性比較を行う必要はありませんでした。Unbounded モードでは `dict(self._data)` を直接返すよう変更し、LRU/TTL モードでのみフィルタを適用します。
  - **効果**: `test_to_dict_1000` / `test_copy` の改善に寄与。

- **[Medium] PERF-09: LRU `__getitem__` での二重キャッシュルックアップ排除**（`core.py`）
  - LRU/TTL モードの `__getitem__` は `_ensure_cached()` 内部で `self._cache.get()`（LRU では `move_to_end()` を伴う）を 1 回呼び、さらに戻り値取得のために同じキーで `self._cache.get()` を再度呼んでいました。キャッシュヒット時の `_data` 在籍確認を先行させ、`self._cache.get()` を 1 回の呼び出しで完結するよう変更しました。
  - **効果**: LRU/TTL キャッシュヒット時の `move_to_end()` 冗長呼び出しを排除。`test_cache_hit[lru]` / `test_cache_hit[ttl]` の改善に寄与。

- **[Medium] PERF-10: `_validate_expression()` の正規表現最適化と関数スキャン早期スキップ**（`core.py`）
  - `_validate_expression()` が毎呼び出し 4 つの危険パターン文字列を `re.search()` で個別にスキャンしていました。4 パターンをモジュールレベルで事前コンパイルした単一正規表現 `_DANGEROUS_SQL_RE` に統合し、1 回のスキャンで検出するよう変更しました。また、式に `(` が含まれない場合（典型的な `id = ?` 等）は高コストな `sanitize_sql_for_function_scan()` + `re.findall()` の実行を完全にスキップします。
  - **注意**: 非 strict モードでは、複数の危険パターンが同時にマッチしても警告は 1 件のみ発行されます（以前は複数件）。strict モード（例外発生）の挙動は変わりません。
  - **効果**: `exists()` / `sql_update()` / `sql_delete()` のホットパスで複数のシングルパターン regex 走査を排除。`test_sql_update_single` / `test_exists_check` / `test_execute_raw` の改善に寄与。

- **[Medium] PERF-11: `ExpiringDict._check_expiry()` のロックフリー早期リターン最適化**（`utils.py`）
  - `_check_expiry()` は毎呼び出し `threading.RLock` を取得していました。TTL キャッシュのヒットパスでは 1 回のキーアクセスにつき複数回 `_check_expiry()` が呼ばれるため、このロック取得コストが積み重なっていました。CPython の GIL 下では `dict.get()` はアトミックであるため、ロックなしで `_exptimes.get(key)` を読み取り、期限切れでない場合は即座に `False` を返す楽観的プレチェックを追加しました。
  - **効果**: TTL キャッシュのキャッシュヒット時のロック取得回数を削減。`test_cache_hit[ttl]` / `test_ttl_expiry_check` の改善に寄与。

- **[High] PERF-12: LRU/TTL モードの `get()` における二重キャッシュルックアップ排除**（`core.py`）（v1.5.3 監査で発見）
  - PERF-09 で `__getitem__` を最適化した際、同じ二重ルックアップ問題が `get()` メソッドに残存していました。`get()` は `to_dict()` / `items()` のホットパスでも利用されるため影響が大きい問題です。`__getitem__` と同じパターン（`_data` 在籍確認 → `cache.get()` 1 回）を適用しました。
  - **効果**: LRU/TTL キャッシュヒット時の `move_to_end()` 冗長呼び出しを `get()` でも排除。`test_cache_hit[lru]` / `test_cache_hit[ttl]` のさらなる改善に寄与。

- **[Medium] PERF-13: Unbounded モードの `values()` / `items()` における MISSING フィルタ省略**（`core.py`）（v1.5.3 監査で発見）
  - PERF-08 で `to_dict()` を最適化した際、同じ最適化が `values()` と `items()` に適用されていませんでした。Unbounded モードではこれらも `list(self._data.values())` / `list(self._data.items())` を直接返すよう変更しました。
  - **効果**: `test_to_dict_1000` / 全データ取得系ホットパスのさらなる改善に寄与。

#### 新規ベンチマークテスト追加

- `tests/test_benchmark.py` に `test_cache_hit[lru]` / `test_cache_hit[ttl]` を追加。単一キーへの繰り返しアクセスによるキャッシュヒットパスのオーバーヘッドを計測する。

#### テスト

- `tests/test_v153_perf_fixes.py` を追加し、以下を検証:
  - PERF-07: `_sql_kv_*` 事前計算属性の存在と正確性
  - PERF-08: `to_dict()` / `copy()` が Unbounded / LRU 両モードで MISSING を含まないこと
  - PERF-09: LRU / TTL `__getitem__` がキャッシュヒット・不在キーで正しく動作すること
  - PERF-10: 単純な WHERE 句・関数付き WHERE 句・危険パターンの検出が正しく機能すること
  - PERF-11: `ExpiringDict._check_expiry()` の有効期限前後の挙動が正しいこと
- `tests/test_audit_poc.py` に `TestPerf12GetDoubleLookup` / `TestPerf13ValuesItemsFilter` を追加:
  - PERF-12: LRU/TTL `get()` がキャッシュヒット・不在キーで正しく動作すること
  - PERF-13: `values()` / `items()` が Unbounded / LRU 両モードで MISSING を含まないこと


### [1.5.2] - 2026-04-06

#### パフォーマンス修正（v1.5.0dev1 以降の性能低下 継続対応）

- **[High] PERF-06: Unbounded キャッシュ読み取りホットパスの分岐最適化**（`core.py`）
  - `__getitem__` / `get` / `__contains__` / `_ensure_cached` の Unbounded モードで、内部メタデータ参照を優先してから `_data` を確認する経路が残っており、正のキャッシュヒット時にも不要な membership 判定が追加され、キャッシュ済み読み取りで無視できないオーバーヘッドになっていました。
  - 1. `_data` を先に確認する fast-path に変更（ヒット時は即 return）
  - 2. known-absent の早期 return は `_absent_keys` に限定
  - 3. `__getitem__` / `get` でも同様の fast-path を適用し、不要な `_ensure_cached()` 呼び出しを回避
  - **効果**: キャッシュ済み読み取り・存在確認の追加オーバーヘッドを削減（既存 API/挙動は維持）。

#### 破壊的変更（許可済み対応）

- Unbounded モードの内部メタデータを `_cached_keys` から `_absent_keys`（known-absent 専用）へ分離しました。
  - 公開 API への影響はありませんが、内部属性 `_cached_keys` に依存するコードは互換性がありません。
  - 移行: `in` / `get` / `is_cached` 等の公開 API を利用してください。

#### テスト

- `tests/test_v152_perf_fastpath.py` を追加し、以下を検証:
  - Unbounded モードで `_data` 優先 fast-path が機能すること
  - 既知の不在キー（negative cache）挙動が維持されること

#### 監査（`etc/audit/audit_prompt.md` 準拠）

- フェーズ1〜6の観点で差分監査を実施し、今回の修正範囲（read/contains ホットパス）において:
  - 後方互換性を壊す変更なし
  - 新規セキュリティ問題の導入なし
  - 既存の negative cache セマンティクス維持を確認

### [1.5.1] - 2026-04-05

#### セキュリティ修正（v1.5.1 プレリリース監査）

- **[Medium] SEC-01: `exists()` の WHERE 句に `_validate_expression()` 未適用を修正**（`core.py`）
  - `query()` / `count()` / `query_with_pagination()` は WHERE 句を `_validate_expression()` で検証して `forbidden_sql_functions` などのポリシーを適用していましたが、`exists()` はこの検証を行っていませんでした。アプリケーションが `forbidden_sql_functions` を設定していても `exists()` のみポリシーが無視されるという不整合を修正しました。
  - `exists()` を呼び出す前に `_validate_expression(where, context="where")` を実行するよう変更しました。

- **[Medium] SEC-02: `sql_update()` / `sql_delete()` の WHERE 句に `_validate_expression()` 未適用を修正**（`core.py`）
  - `sql_update()` と `sql_delete()` の WHERE 句も同様に `_validate_expression()` が呼ばれていませんでした。`strict_sql_validation=True` / `forbidden_sql_functions` の設定がこれらのメソッドでは機能しない不整合を修正しました。

#### バグ修正（v1.5.1 プレリリース監査）

- **[High] BUG-01: `pop()` が v2 モードで v2 エンジンをバイパスする問題を修正**（`core.py`）
  - v2 モードで `pop()` を呼ぶと `_delete_from_db()` が直接 DB へ DELETE を発行し、v2 staging buffer を完全にバイパスしていました。staging buffer に SET 操作が残留している状態でこの直接 DELETE が実行されると、その後の `flush()` で staging の SET が DB に書き込まれてキーが「復活」するデータ整合性バグが発生していました。`__delitem__` と同様に v2 モードでは `v2_engine.kvs_delete()` を経由するよう修正しました。

- **[Medium] BUG-02: `batch_get()` が `_cached_keys` の「存在しない」ステータスを尊重しない問題を修正**（`core.py`）
  - `__delitem__` 実行後、キーは `_cached_keys` に「存在しない」として記録されますが、`batch_get()` は `_data` のみを確認して `_cached_keys` を参照しないため、v2 non-immediate モードでは staging の DELETE がまだ DB に反映されていない状態で `batch_get()` が DB の旧値を返してしまう不整合がありました。`batch_get()` でも `_cached_keys` を確認して「既知の不在キー」をスキップするよう修正しました。

- **[Low] BUG-03: `to_dict()` が LRU/TTL モードで `MISSING` センチネル値を含む問題を修正**（`core.py`）
  - LRU/TTL キャッシュモードでは、存在しないキーへのアクセス時に `MISSING` センチネルがキャッシュに書き込まれます（負キャッシュ）。`to_dict()` がこれをフィルタリングせずに返していたため、結果に `{key: <MISSING sentinel>}` が混入する可能性がありました。`items()` と同様に `MISSING` をフィルタリングするよう修正しました。

#### パフォーマンス修正（v1.5.1 プレリリース監査）

- **[Low] PERF-05: `fast_validate_sql_chars()` のホットパス最適化**（`sql_utils.py`）
  - `fast_validate_sql_chars()` が呼び出しごとに `set(...)` で文字セットオブジェクトを新規生成していました。この関数は全てのクエリメソッドのバリデーション経路（ホットパス）から呼ばれるため、モジュールレベルの `frozenset` 定数 `_SAFE_SQL_CHARS` として事前計算するよう変更しました。約 200–300 ns / 呼び出しのオーバーヘッドを削減します。

#### パフォーマンス修正（v1.5.0dev1 以降の性能低下対応）

ベンチマーク（RPI 実機）で確認された v1.5.0dev1 以降の性能低下を修正しました。

- **[Critical] PERF-01: フックホットパスのオーバーヘッド除去**（`core.py`）
  - `__getitem__`・`__setitem__`・`__delitem__`・`get`・`batch_get`・`setdefault`・`pop`・`batch_update_partial`・`batch_delete` の全ての読み書き操作で、毎呼び出し `getattr(self, "_hooks", [])` を実行していたため、フックが未設定の場合でも無視できないオーバーヘッドが発生していました。`self._hooks`（常に初期化済み）への直接アクセスと `if self._hooks:` による早期スキップに変更しました。
  - **効果**: キャッシュ済みキーの読み込み速度が約 30% 向上（実機 RPI: ~1.74M → ~2.3M ops/sec 相当）。

- **[Critical] PERF-02: v2 モードにおける共有ロック競合の解消**（`core.py`）
  - `__setitem__`・`__delitem__`・`batch_update`・`batch_delete` の v2 モードパスで、インメモリキャッシュの更新（`_data[key] = value` 等）に対して DB フラッシュスレッドと共有するロックを使用していました。このため、バックグラウンドフラッシュスレッドが DB トランザクションのためにロックを保持している間、メインスレッドのキャッシュ更新がブロックされ、特に低速 CPU（Raspberry Pi 等）で深刻なスループット低下を引き起こしていました。
  - v2 モードにおいてインメモリのみの更新操作は Python の GIL によるアトミック性が保証されており、バックグラウンドフラッシュスレッドは `_data` / `_cached_keys` に直接アクセスしないため、これらの操作に対する明示的なロック取得は不要です。
  - **効果**: v2 immediate モードの書き込みスループットが約 3.7 倍向上（実機 RPI: ~169 → ~600+ calls/sec 相当）。

- **[Medium] PERF-03: `_update_cache` 内の `hasattr()` 呼び出しを事前計算に変更**（`core.py`）
  - `_update_cache()` が毎呼び出し `hasattr(self._cache, "_max_size")` を実行していたため、書き込みパスで不要なオーバーヘッドが発生していました。`__init__` 時に `_use_cache_set` フラグとして事前計算するように変更し、ホットパスから `hasattr()` 呼び出しを除去しました。
  - **効果**: 書き込みパスで約 2-3% の速度改善。

- **[Medium] PERF-04: `_acquire_lock()` を `@contextmanager` ジェネレータから直接 RLock 返却に変更**（`core.py`）
  - `_acquire_lock()` が `@contextmanager` デコレータを使用していたため、毎呼び出しでジェネレータオブジェクトの生成・`next()` 呼び出し・`contextlib` のオーバーヘッドが発生していました。タイムアウト未設定（共通ケース）の場合は `threading.RLock` オブジェクトをそのまま返し、タイムアウト設定時のみ新設の `_TimedLockContext` を返すよう変更しました。`RLock` は C レベルの `__enter__`/`__exit__` を持つため、ジェネレータより大幅に高速です。
  - **効果**: 非 v2 書き込みで約 7% の速度改善。

### [1.5.0] - 2026-04-04

#### セキュリティ修正（v1.5.0 プレリリース監査）

- **[Critical] SEC-03**: `UniqueHook` における TOCTOU (Time-of-check/Time-of-use) 競合状態を文書化・警告追加。ユニーク制約チェックが DB 書き込みの外側で行われるため、マルチスレッド環境では制約をバイパスされる可能性があることをクラス docstring に明記しました。本質的な修正には SQLite ネイティブ制約 (`UNIQUE`) または排他ロックの適用を推奨します。
- **[Critical] SEC-04**: `ForeignKeyHook` における TOCTOU 競合状態を同様に文書化・警告追加。参照整合性制約チェックとDB書き込みの間に参照先キーが削除される可能性を docstring に明記。本質的な修正には `PRAGMA foreign_keys=ON` の使用を推奨します。
- **[High] SEC-05**: `BaseHook` の `key_pattern` 正規表現パターンに ReDoS (正規表現によるサービス拒否) 脆弱性が存在しました。悪意ある正規表現パターンにより CPU 負荷を引き起こす可能性があったため、コンストラクト時にパターン検証を行うよう修正しました。
- **[High] SEC-06**: フック制約違反時のエラーメッセージに詳細なフィールド名・値が含まれ、情報漏洩の恐れがありました。エラーメッセージを汎用化し、詳細情報はサーバーサイドのログのみに記録するように修正しました。

#### バグ修正（v1.5.0 プレリリース監査）

- **[Critical] BUG-05**: `PydanticHook` が全ての例外を `ValidationError` として一律に変換・抑制していた問題を修正。`ConnectionError`, `MemoryError` 等のシステムエラーは正しく再送出されるようになりました。
- **[High] BUG-06**: フック処理において値が変更されない場合も不要な辞書コピーを行っていた問題を修正。変更検出ロジックを導入し、実際に値が変更された場合のみ新しい辞書を生成するようにしました（バッチ処理でのメモリ効率改善）。

#### コード品質修正（PR レビュー指摘対応）

- **[Low] BANDIT-B110**: `v2_engine.py` にて Bandit が指摘した `try/except/pass` パターン（`atexit.unregister` の空キャッチ）を `contextlib.suppress(Exception)` に置き換え。
- **[Low] POC クリーンアップ**: CodeQL・Bandit が指摘した POC スクリプト内の問題（未使用インポート、未使用変数、bare `except`、ReDoS パターンのリテラル埋め込み）をすべて修正。テストファイル内の重複 `import sqlite3` も解消。

#### パッケージングとIDE支援の改善

- **[High] PEP 561 準拠と型補完の修正**:
  - `pyproject.toml` の `tool.setuptools` 設定を標準的な `src-layout` 用に刷新。これまで PyPI 配布版で `import nanasqlite` した際に型補完（IntelliSense）が効かなかった問題を修正しました。
  - `include-package-data = true` を有効化し、`MANIFEST.in` を追加することで、ビルドされたパッケージ (.whl, sdist) に確実に `py.typed` ファイルが含まれるようにしました。
  - これにより、VS Code (Pylance) や PyCharm 等の主要な IDE で、インストール直後から `NanaSQLite` や `PydanticHook` などの完全な型補完が利用可能になりました。

#### リリース品質監査 (Release Audit) による改善

- **[Critical] BUG-01**: `batch_update`, `batch_update_partial`, `batch_delete` メソッドにおいて V2 モードをバイパスして直接 DB を書き換えていた不具合を修正。V2 エンジンのステージングバッファを経由するようにルーティングし、データの整合性と順序を保証しました。
- **[Critical] BUG-02**: `clear()` および `load_all()` メソッドにおいて、V2 エンジンの `flush()` が完了する前に DB 操作が実行され、古いデータが再挿入される「幽霊書き込み（Ghost Re-inserts）」が発生する問題を修正。`flush(wait=True)` による同期的待機を導入しました。
- **[High] QUAL-01**: `AsyncNanaSQLite.add_hook()` の実装を整理。ベース DB 初期化前後のフック登録処理を堅牢化し、非同期実行時の安定性を向上させました。
- **[Non-Breaking] API 拡張**: `flush()` (同期) および `aflush()` (非同期) に `wait` 引数を追加。バックグラウンド処理の完了を待機できるようになりました。
- **[High] Python 3.9 互換性の完全復旧**:
  - 全てのソースファイルに `from __future__ import annotations` を追加し、Python 3.10+ の `|` (Union) 演算子を型ヒントで使用していても Python 3.9 で動作するように修正しました。
  - `compat.py` に `EllipsisType` の互換レイヤーを導入し、Python 3.9 環境での `mypy` チェックと実行時の型検証の安定性を向上させました。
  - `pyproject.toml` の `mypy` 設定を `3.9` に更新し、継続的な互換性を保証しました。

#### 新機能: Ultimate Hooks (汎用フック＆制約アーキテクチャ)

- **強力なフック機構の導入**:
  - `NanaHook` プロトコルを新設し、`before_write`, `after_read`, `before_delete` の3つのライフサイクルイベントをフック可能にしました。
  - カスタムフックを自作することで、データの検証、暗号化の拡張、ロギング、他システムへの通知などを自由に実装できます。
- **標準制約（Standard Constraints）の組み込み**:
  - `CheckHook`: SQLite の `CHECK` 制約のような関数ベースの検証を提供。
  - `UniqueHook`: 指定したキー（またはフィールド）の値の一意性を保証（TOCTOU 警告あり、詳細は SEC-03 参照）。
  - `ForeignKeyHook`: 他の `NanaSQLite` テーブルのキーに対する参照整合性を保証（TOCTOU 警告あり、詳細は SEC-04 参照）。
- **外部ライブラリ統合の透過的サポート**:
  - `ValidkitHook`: 従来の `validator` 引数と互換性を持ち、`validkit-py` による高性能バリデーションを提供。
  - `PydanticHook`: `Pydantic` モデルを直接フックに登録することで、読み書き時の自動シリアライズ/デシリアライズおよび厳格な型検証を実現。
- **メソッドの拡張**:
  - `NanaSQLite.add_hook()` および `AsyncNanaSQLite.add_hook()` を追加しました。

#### アーキテクチャ強化と後方互換性

- 従来の `validator` パラメータは内部的に `ValidkitHook` へと自動変換されるようになり、後方互換性が100%維持されています。
- `batch_update`, `get`, `batch_get`, `setdefault`, `pop` など、あらゆるアクセス経路でフックが等しく適用されるように内部ロジックを統合・堅牢化しました。

#### 監査・テスト

- プレリリース監査レポート (`audit.md`) を更新 — v1.5.0 向け 12 件の発見事項を文書化。
- POC スクリプト 5 件を `etc/poc/` に追加。
- POC 検証テスト 14 件を `tests/test_audit_poc.py` に追加。

### [1.5.0dev2] - 2026-03-28 *(リリース済みバージョン — v1.5.0 に統合)*

#### パッケージングとIDE支援の改善
- **[High] PEP 561 準拠と型補完の修正**:
  - `pyproject.toml` の `tool.setuptools` 設定を標準的な `src-layout` 用に刷新。これまで PyPI 配布版で `import nanasqlite` した際に型補完（IntelliSense）が効かなかった問題を修正しました。
  - `include-package-data = true` を有効化し、`MANIFEST.in` を追加することで、ビルドされたパッケージ (.whl, sdist) に確実に `py.typed` ファイルが含まれるようにしました。
  - これにより、VS Code (Pylance) や PyCharm 等の主要な IDE で、インストール直後から `NanaSQLite` や `PydanticHook` などの完全な型補完が利用可能になりました。

### [1.5.0dev1] - 2026-03-28

#### リリース品質監査 (Release Audit) による改善
- **[Critical] BUG-01**: `batch_update`, `batch_update_partial`, `batch_delete` メソッドにおいて V2 モードをバイパスして直接 DB を書き換えていた不具合を修正。V2 エンジンのステージングバッファを経由するようにルーティングし、データの整合性と順序を保証しました。
- **[Critical] BUG-02**: `clear()` および `load_all()` メソッドにおいて、V2 エンジンの `flush()` が完了する前に DB 操作が実行され、古いデータが再挿入される「幽霊書き込み（Ghost Re-inserts）」が発生する問題を修正。`flush(wait=True)` による同期的待機を導入しました。
- **[High] QUAL-01**: `AsyncNanaSQLite.add_hook()` の実装を整理。ベース DB 初期化前後のフック登録処理を堅牢化し、非同期実行時の安定性を向上させました。
- **[Non-Breaking] API 拡張**: `flush()` (同期) および `aflush()` (非同期) に `wait` 引数を追加。バックグラウンド処理の完了を待機できるようになりました。
- **[High] Python 3.9 互換性の完全復旧**:
  - 全てのソースファイルに `from __future__ import annotations` を追加し、Python 3.10+ の `|` (Union) 演算子を型ヒントで使用していても Python 3.9 で動作するように修正しました。
  - `compat.py` に `EllipsisType` の互換レイヤーを導入し、Python 3.9 環境での `mypy` チェックと実行時の型検証の安定性を向上させました。
  - `pyproject.toml` の `mypy` 設定を `3.9` に更新し、継続的な互換性を保証しました。

#### 新機能: Ultimate Hooks (汎用フック＆制約アーキテクチャ)
- **強力なフック機構の導入**:
  - `NanaHook` プロトコルを新設し、`before_write`, `after_read`, `before_delete` の3つのライフサイクルイベントをフック可能にしました。
  - カスタムフックを自作することで、データの検証、暗号化の拡張、ロギング、他システムへの通知などを自由に実装できます。
- **標準制約（Standard Constraints）の組み込み**:
  - `CheckHook`: SQLite の `CHECK` 制約のような関数ベースの検証を提供。
  - `UniqueHook`: 指定したキー（またはフィールド）の値の一意性を保証。
  - `ForeignKeyHook`: 他の `NanaSQLite` テーブルのキーに対する参照整合性を保証。
- **外部ライブラリ統合の透過的サポート**:
  - `ValidkitHook`: 従来の `validator` 引数と互換性を持ち、`validkit-py` による高性能バリデーションを提供。
  - `PydanticHook`: `Pydantic` モデルを直接フックに登録することで、読み書き時の自動シリアライズ/デシリアライズおよび厳格な型検証を実現。
- **メソッドの拡張**:
  - `NanaSQLite.add_hook()` および `AsyncNanaSQLite.add_hook()` を追加しました。

#### アーキテクチャ強化と後方互換性
- 従来の `validator` パラメータは内部的に `ValidkitHook` へと自動変換されるようになり、後方互換性が100%維持されています。
- `batch_update`, `get`, `batch_get`, `setdefault`, `pop` など、あらゆるアクセス経路でフックが等しく適用されるように内部ロジックを統合・堅牢化しました。

### [1.4.1] - 2026-03-27

#### セキュリティ修正
- QUAL-07 [High] 同期版 `NanaSQLite` クラスに V2 エンジンの管理メソッドを追加し、完全な機能パリティを実現しました。
- CORE [Critical] `clear()`、`load_all()`、`restore()` メソッドにおける V2 エンジンの整合性を強化し、データの不整合や「幽霊書き込み」を防止しました。
- SEC-01/02 [Critical] `column_type` バリデーションに ReDoS 対策を施したホワイトリスト方式を導入し、セキュリティを強化しました。
- CONC-01/02 [High] V2 エンジンと `ExpiringDict` におけるマルチスレッド実行時のレースコンディションおよびデッドロックを修正しました。
- **[Critical] PERF-02**: `table()` メソッドで作成された子インスタンスが親の `V2Engine` を共有するように改善。これにより、テーブルごとにスレッドや `atexit` ハンドラが生成されるリソースリーク（およびプロセス終了時のハングアップ）を解消しました。
- **[Critical] DEADLOCK-01**: `V2Engine` において `StrictTask` の処理中にデッドロックが発生し、`pytest` 等の並列実行中にプロセスがハングアップする問題を修正しました。タスク処理のトランザクション分離と、`shutdown` 時の確実なイベント解放を実装しました。
- **[Critical] MULTI-TENANT-01**: `V2Engine` が単一のテーブル名に依存していた不具合を修正。複数のテーブルインスタンスが一つのエンジンを共有しても、データが混同されないマルチテナント（テーブル単位の分離）に対応しました。
- **[High] QUAL-08**: `V2Engine.shutdown()` の堅牢性を強化。二重実行の防止、`atexit` ハンドラの確実な解除、およびシャットダウン時のフラッシュ処理の安全性を向上させました。
- QUAL-05 [Medium] V2 モードでの明示的な `begin_transaction()` 呼び出しに対するガードを追加し、バックグラウンドフラッシュとの衝突を防止しました。
- **[Medium] SEC-02**: `core.py` における `column_type` バリデーションの正規表現を脆弱性パターン（`[\w ]*`）から安全なパターンに修正し、SonarQube が警告していた ReDoS（正規表現によるサービス拒否）の脆弱性を完全に解消しました。

#### バグ修正
- **[High] BUG-01**: `upsert()` および `aupsert()` において、データ辞書を第1引数に渡しつつ `conflict_columns` を指定した場合に `AttributeError` が発生する問題を修正。解決済みの `target_data` のキーを参照するよう内部ロジックを改善しました。（1.4.1rc1）
- **[High] Qual-02**: `AsyncNanaSQLite` の初期化時において、複数の非同期タスクが同時にアクセスした場合に発生する可能性があった競合状態（Race Condition）を修正。`asyncio.Lock` を導入し、スレッドプールの二重初期化を防止しました。
- `AsyncNanaSQLite.table()` において、docstring の分断や引数伝搬の不備により発生していた構文エラーおよび初期化の不具合を修正しました。（1.4.1dev3）
- `AsyncNanaSQLite` の一部メソッドにおいて、機能適用時に重複して定義されていた箇所を整理しました。（1.4.1dev3）

#### 最終監査（Deep Audit）による重要修正
- **[Critical] BUG-02**: V2モードにおいて、書き込み直後に `get()` や `__getitem__` でデータを取得すると古い値が返る「不整合（Stale Read）」バグを修正。バックグラウンドのステージングバッファを優先的に参照するように改善しました。
- **[Critical] QUAL-04**: `AsyncNanaSQLite` の `__init__` 内で `asyncio.Lock()` を初期化していたため、イベントループ外でインスタンス化した際にエラーが発生する問題を修正。ロックを遅延初期化（Lazy Initialization）するように変更しました。
- **[Critical] LOCK-01**: `ExpiringDict` の TTL 失効処理（`on_expire`）が DB ロックを保持したまま呼び出され、通常の書き込み処理と競合してデッドロックが発生する問題を修正。コールバックをロックの外側で実行するように改善しました。
- **[Critical] CONC-01**: `NanaSQLite` の内部キャッシュ更新処理が DB ロックの外側で行われていたため、マルチスレッド環境（`AsyncNanaSQLite` 等）で `RuntimeError` やキャッシュ破損、TOCTOU 競合が発生する問題を修正。キャッシュ操作を DB ロックの保護下に移動しました。
- **[Critical] CONC-02**: V2モードで `table()` を使用して子インスタンスを作成した際、同じ SQLite 接続に対して複数のスレッドが同時にトランザクションを開始しようとしてクラッシュする問題を修正。親子の V2Engine 間で `shared_lock` を共有し、排他制御を強化しました。
- **[Critical] ASYNC-01**: `AsyncNanaSQLite` において V2 モード用のメソッド（`aflush`, `aget_dlq` 等）が未実装であった問題を修正。同期版と同等のすべての管理機能を非同期 API として追加しました。
- **[High] QUAL-07**: 同期版 `NanaSQLite` にも V2 管理メソッドを追加し、非同期版との完全な機能パリティを実現。
- **[High] QUAL-05**: V2モードにおいて `begin_transaction()` 等の明示的なトランザクション操作を行うと V2 エンジンのバックグラウンド処理と衝突するため、V2モード時は明示的なトランザクションを禁止（例外送出）するようにガードを追加しました。
- **[High] QUAL-06**: `AsyncNanaSQLite.table()` において `v2_enable_metrics` 設定が子インスタンスに継承されない不具合を修正しました。
- **[Medium] SEC-01 (強化)**: `create_table()` のカラム型バリデーションをブラックリスト方式からホワイトリスト方式（正規表現による記号制限）へ移行し、検知パターンを強化しました。

#### パフォーマンス改善
- **[Low] PERF-01**: LRU および TTL キャッシュ戦略において、データベースに存在しないキーの検索結果を記憶する「ネガティブキャッシュ」を導入し、繰り返しアクセス時の I/O 負荷を削減しました。（同時に、本機能によってセンチネルが混入する破壊的バグを早期発見し修正済みです）（1.4.1rc1）

#### コード品質改善
- **[Low] QUAL-01**: `ExpiringDict` のスケジューラスレッド停止処理を改善し、インスタンス破棄時やクリア時のクリーンアップをより堅牢にしました。（1.4.1rc1）
- **[Low] QUAL-03**: ソースコード内のマジックリテラル（`"BEGIN IMMEDIATE"` 等）の共通定数化を行い、保守性を向上させました。
- **[Low] CI-01**: SonarQube Cloud の「Quality Gate」における誤検知（ドキュメントやスクリプトがカバレッジに含まれる問題）を解消し、認知複雑度などの非本質的な警告を抑制する設定を導入しました。
- **[Low] QUAL-09**: `utils.py` の `list(dict.keys())` を `list(dict)` に変更し、不要な `.keys()` 呼び出しを削除しました（SonarCloud指摘対応）。
- **[Low] QUAL-10 (新機能)**: `V2Config` データクラスを追加し、v2関連パラメータ（`flush_mode`, `flush_interval`, `flush_count`, `chunk_size`, `enable_metrics`）をひとまとめにして渡せるようにしました。既存の個別引数は後方互換のためすべて維持されます。SonarCloud の「パラメータが多すぎる（brain-overload）」警告への対応です。
  ```python
  from nanasqlite import NanaSQLite, V2Config
  cfg = V2Config(flush_mode="time", flush_interval=5.0, enable_metrics=True)
  db = NanaSQLite("mydata.db", v2_mode=True, v2_config=cfg)
  ```
- **[Low] CI-02**: `bench-rpi.yml` において、`docker run` 実行前に `docker rm -f` を追加し、キャンセル後の再実行時にコンテナ名が競合するエラー（`"Conflict. The container name is already in use"`）を解消しました。


#### 新機能: V2エンジンの利便性と観測性の向上 (オプトイン)
- **デッドレターキュー (DLQ) の可視化**:
  - `get_dlq()`, `retry_dlq()`, `clear_dlq()` メソッドを同期・非同期（`a*`）両方に追加しました。
  - バックグラウンドで発生したエラー内容を直接確認し、必要に応じて手動でリトライや消去が可能です。
- **メトリクス収集機能**:
  - `v2_enable_metrics=True` を指定することで、エンジンの詳細な統計情報を収集可能になりました。
  - `get_v2_metrics()` により、総フラッシュ件数、処理時間、DLQ発生数などのメトリクスを取得できます。
- **設定の継承**:
  - `table()` メソッドで子インスタンスを作成する際、`v2_enable_metrics` などの V2 固有設定が正しく引き継がれるようになりました。

#### ドキュメント
- **APIリファレンス自動生成の刷新**: `scripts/gen_api_docs.py` を大幅に改修し、VitePress のコールアウトやテーブルを活用した、より美しく使いやすい API ドキュメントの自動生成を実現しました。
- **全ドキュメントのモダン化**: 既存の Markdown ドキュメント内の太字警告等を、VitePress 標準のカスタムコンテナ（`::: warning` 等）へ一括変換し、サイト全体のデザインを統一しました。

### [1.4.0] - 2026-03-12

#### セキュリティ修正
- **[Critical] SEC-01**: `create_table()` のカラム型に対するSQLインジェクション脆弱性を修正。APSW はセミコロン区切りの複数文を一度に実行するため、カラム型定義を通じて任意のSQLを実行可能でした。セミコロン (`;`)、ラインコメント (`--`)、ブロックコメント (`/*`) を含む文字列を拒否するバリデーションを追加しました。

#### バグ修正
- **[High] BUG-01**: V2Engine の `_process_strict_queue()` で `on_success` コールバックがトランザクション COMMIT 前に呼ばれ、後続タスク失敗時のロールバックで不整合が発生する問題を修正。コールバックを COMMIT 成功後に遅延実行するよう変更しました。
- **[Medium] BUG-02**: `AsyncNanaSQLite.table()` で子インスタンスに `_v2_mode`, `_cache_strategy`, `_encryption_key` 等の属性が設定されず `AttributeError` が発生する問題を修正。親インスタンスの全設定を正しく継承するよう変更しました。
- **[Medium] BUG-03**: v2モードで `execute()` 経由の SELECT/PRAGMA/EXPLAIN クエリが常に空結果を返す問題を修正。読み取りクエリをバックグラウンドキューからバイパスして直接実行するよう変更しました。

#### コード品質改善
- **[Low] BUG-04**: `async_core.py` の `_shared_query_impl()` 内で重複していたエイリアス抽出ロジックを `NanaSQLite._extract_column_aliases()` の呼び出しに置き換えました。
- **[Low] QUAL-01**: `update()` メソッドの型アノテーションを `dict` から `dict | None` に修正しました。

### [1.4.0dev2] - 2026-03-12

#### 改善: 非同期 API の完全化
- `AsyncNanaSQLite` において、同期版と同等の全主要メソッドを非同期版（`abackup`, `arestore`, `apragma`, `aget_table_schema`, `alist_indexes`, `aalter_table_add_column`, `aupsert`, `aget_dlq`, `aretry_dlq` 等）として実装・公開しました。

#### 変更: upsert() メソッドの統合と強化
- `upsert()` メソッドのシグネチャを統合し、`(table_name, data_dict, conflict_columns)` パターンと `(key, value)` パターンの両方を単一のメソッドでサポートするように強化しました。
- v2 モード有効時に `(key, value)` パターンで呼び出すと、内部的にバックグラウンドキューへルーティングされます。

#### テスト: ベンチマーク・カバレッジの拡充
- `pytest-benchmark` による計測対象を 158 から **177** に拡大。
- これまで未カバーだった `backup`, `restore`, `pragma`, `DDL (alter table/index)`, `export/import` 等の主要全操作を計測対象に追加しました。
- 非同期ベンチマーク (`tests/test_async_benchmark.py`) を大幅に強化。

#### 修正
- `get_table_schema` メソッドが `table` プロパティが存在しない場合にエラーになる不具合を修正し、`table_name` 引数を省略可能（デフォルトで現在のテーブルを使用）に変更しました。
- プロジェクト全体の `ruff` lint エラー（31件）および `mypy` 型チェックエラーを解消。

### [1.4.0dev1] - 2026-03-12

#### 新機能: v2 アーキテクチャ (オプション)
- **ノンブロッキング・バックグラウンド永続化**:
  - `NanaSQLite(db_path, v2_mode=True)` を指定することで、v2アーキテクチャが有効になります。
  - すべての書き込み操作（KVS操作およびSQL実行）が一時的にメモリ上のバッファまたはキューに格納され、バックグラウンドスレッドで非同期にSQLiteへフラッシュされます。
  - これにより、**書き込みによるメインスレッドのI/Oブロックが完全にゼロ**になり、書き込みレイテンシが劇的に改善します。
  - 読み込みレイテンシは従来通り（メモリキャッシュから直接取得するため）ゼロコストです。
  - **フラッシュモード**: `flush_mode` パラメータで最適なタイミング（`immediate`, `count`, `time`, `manual`）を選択できます。
  - **デッドレターキュー (DLQ)**: バックグラウンドでのSQL実行失敗時に、問題のあるタスクだけを隔離し、他のデータ永続化を継続・保護します。`get_dlq()` で内容確認、`retry_dlq()` で再試行が可能です。
  - **チャンク処理**: 大量データの書き込み時にSQLiteのロックを長時間占有しないよう、バッチを分割（デフォルト 1000件ごと）して少しずつ書き込みます。
  - **注意**: v2アーキテクチャは「単一プロセス」システム専用です。マルチプロセス環境（FastAPI/Gunicornの複数ワーカーなど）ではデータ破損の原因となるため警告が出力されます。

#### 変更
- `NanaSQLite` および `AsyncNanaSQLite` の `__init__` に `v2_mode`, `flush_mode`, `flush_interval`, `flush_count`, `v2_chunk_size` パラメータを追加。
- 手動フラッシュ用の `flush()` (同期) および `aflush()` (非同期) メソッドを追加。
- `V2Engine` に DLQ 管理用の `get_dlq()`, `retry_dlq()` メソッドを追加。

#### 修正
- v2 エンジンにおけるデッドレターキュー (DLQ) への同時アクセスによる競合状態 (Race Condition) を修正。
- v2 エンジンにおいて Staging Buffer が空の場合に Strict Queue が処理されない不具合を修正。

### [1.3.4] - 2026-03-10

#### セキュリティ修正

- **SEC-01 [High]**: `alter_table_add_column()` の `column_type` バリデーションをブラックリスト方式からホワイトリスト正規表現に変更。`TEXT; DROP TABLE` のようなインジェクションペイロードを確実にブロック。
- **SEC-02 [High]**: `sanitize_sql_for_function_scan()` を修正し、ダブルクォート付き SQL 識別子の内容を保持するよう変更。`"LOAD_EXTENSION"()` のようなクォート付き関数名バイパスを `_validate_expression()` が正しく検出可能に。

#### バグ修正

- **BUG-01 [Critical]**: `items()` メソッドに `_check_connection()` チェックを追加。クローズ済みインスタンスで呼び出した際に APSW 低レベル例外ではなく `NanaSQLiteClosedError` が発生するよう修正。
- **BUG-02 [High]**: AEAD 暗号化有効時に非 bytes 値を受け取った場合、サイレントに平文 JSON フォールバックするのではなく警告ログを出力するよう変更。
- **BUG-03 [High]**: AEAD 復号前に nonce+認証タグを含む最小長の検証（≥28 バイト = nonce 12 + auth tag 16）を追加。短すぎるデータに対して明確な `NanaSQLiteDatabaseError` を送出。InvalidTag など低レベル例外も同エラーにラップ。
- **BUG-04 [High]**: `AsyncNanaSQLite.acontains()` の冗長な二重 `_ensure_initialized()` 呼び出しを削除。
- **BUG-05 [Medium]**: 非同期 `_shared_query_impl()` に `offset` パラメータの型・非負チェックを追加。
- **BUG-06 [Medium]**: `async_core.py` の `parameters: tuple = None` を `tuple | None = None` に修正（mypy strict 対応）。
- **BUG-07 [Medium]**: `ExpiringDict` スケジューラが 1 反復で期限切れキーをすべて処理するよう改善（従来は 1 キーずつ）。
- **BUG-09 [Medium]**: `batch_get()` が値 `None` を明示的に格納したキーを結果に含めるよう修正。
- **BUG-10 [Low]**: `_sanitize_identifier()` でコンパイル済み `IDENTIFIER_PATTERN` を再利用。
- **BUG-12 [Low]**: `NanaSQLiteDatabaseError.__init__` の `original_error` 型アノテーションを `Exception | None` に修正。

#### パフォーマンス改善

- **PERF-03 [Medium]**: カラム名エイリアス抽出ロジックを `_extract_column_aliases()` ヘルパーに共通化（3 箇所の重複排除）。

#### コード品質改善

- **QUAL-01 [Medium]**: `_get_all_keys_from_db()` の戻り値型を `list[str]` に修正。
- **QUAL-03 [Medium]**: `query()` と `query_with_pagination()` 間のカラム名クォート除去ロジックを統一。

#### 監査・テスト

- プレリリース監査レポート (`audit.md`) を追加 — 35 件の発見事項を文書化。
- POC スクリプト 6 件を `etc/poc/` に追加。
- POC 検証テスト 20 件を `tests/test_audit_poc.py` に追加。
- `audit_prompt.md` を 6 フェーズ構成に改正（監査 → POC → パッチ → pytest → CI 検証 → リリース準備）。

### [1.3.4rc4] - 2026-03-08

#### CI 修正

- **provenance ジョブの権限を最小権限に変更** (PR [#127](https://github.com/disnana/NanaSQLite/pull/127)):
  - `provenance` ジョブの `contents: write` を `contents: read` に降格。`upload-assets` を使わないため `write` 権限は不要だった。
  - 無効だった `upload-assets: true` を削除（タグトリガーのないワークフローでは常にスキップされていたデッドコード）。
  - プロベナンスの GitHub Release への添付は `release` ジョブが引き続き担当。
  - CI アノテーション（`go.sum not found` ワーニング・PyPI アテステーション通知）の原因をコメントで説明し、誤解を防止。
  - `CHANGELOG.md` を main ブランチの最新版に同期。

### [1.3.4rc3] - 2026-03-08

#### CI 修正

- **SLSA3 provenance リリースフローを復旧・安定化** (PR [#123](https://github.com/disnana/NanaSQLite/pull/123)):
  - GitHub Actions の provenance 検証ジョブに `actions: read` / `contents: read` 権限を追加。
  - `provenance-name` 出力から期待する provenance ファイル名を明示的に組み立て、存在確認に失敗した場合は早期終了するよう改善。
  - GitHub Release へ添付する provenance アーティファクトをワイルドカードではなく生成済みファイル名で指定し、リリース時の取り違えを防止。

### [1.3.4rc2] - 2026-03-08

#### セキュリティ修正

- **SQLインジェクション保護を実装** (PR [#121](https://github.com/disnana/NanaSQLite/pull/121), [#122](https://github.com/disnana/NanaSQLite/pull/122)):
  - テーブル名を SQL クエリ内で直接展開していたため、細工されたテーブル名でインジェクションが可能でした。
  - `self._safe_table` にサニタイズ済み（クォート済み）のテーブル名をキャッシュし、すべての SQL 実行箇所でこちらを使用するよう変更。
  - `self._table` は従来どおり生の名前を保持し、`__repr__` や後方互換のために使用。
  - SECURITY.md を更新し脆弱性の経緯と修正内容を記載。
  - PoC スクリプト (`etc/poc/poc_sqli.py`, `etc/poc/poc_none.py`) を追加してリスクを文書化。

#### バグ修正・コード品質改善

- **`_NOT_FOUND` センチネルを `get_fresh()` および `__contains__` に適用** (PR [#121](https://github.com/disnana/NanaSQLite/pull/121)):
  - `get_fresh()` が DB ミス時に `None` を返すため、実際に `None` を格納したキーと区別できなかった問題を修正。
  - `_NOT_FOUND = object()` センチネルを使用し、DB ミスと格納値 `None` を正確に識別できるよう改善。
  - `__contains__` を軽量な実装に戻し、不要な DB 読み込みを削減。

#### CI 修正

- **validkit-py の CI テストガードを修正** (PR [#119](https://github.com/disnana/NanaSQLite/pull/119)):
  - CI で `validation` エクストラをインストールするよう修正し、validkit 関連テストが正しく実行されるようになった。

#### ドキュメント

- **validkit-py バリデーションガイドを追加** (PR [#117](https://github.com/disnana/NanaSQLite/pull/117)):
  - 日英両方のドキュメントサイトに validkit-py の使い方・バリデーションガイドを追加。
- **ガイドのレッスン順序を整理** (PR [#116](https://github.com/disnana/NanaSQLite/pull/116)):
  - JA/EN サイトドキュメントのガイドレッスンを再整理・分類。
- **ドキュメントの不整合・リンク切れ・誤記を修正** (PR [#115](https://github.com/disnana/NanaSQLite/pull/115)):
  - 英語・日本語ドキュメント間の不整合、壊れたリンク、誤った記述、および欠落していた文書を修正。

### [1.3.4rc1] - 2026-03-07

#### 新機能

- **`batch_update_partial()` メソッドを追加**（同期・非同期）:
  - `validator` が設定されている場合にバッチ書き込みを「部分成功モード」で実行する新メソッド。
  - 各エントリを個別にバリデーションし、成功したものだけ DB に書き込む。
  - 失敗したエントリは `{key: エラーメッセージ}` の `dict` として返却し、例外は送出しない。
  - `coerce=True` の場合は変換済みの値で書き込む。
  - 既存の `batch_update()` はアトミック動作（全件成功 or 全件拒否）のまま維持。
  - 非同期版は `AsyncNanaSQLite.abatch_update_partial()` として追加。

#### バグ修正・コード品質改善

- **`core.py` mypy エラーを修正**:
  - `_serialize()` の `json_str` が `HAS_ORJSON=False` パスで `str` 確定だが mypy が `str | None` と推論していたため `type: ignore` を付与。
- **examples の ruff 違反を修正**:
  - `examples/test_examples.py`: import ソート（I001）、`assert False` → `raise AssertionError()`（B011）、クラス名を CapWords に変更（N801）。
  - `examples/validkit_batch_demo.py`: import ソート（I001）。

#### サンプル追加

- **`examples/validkit_batch_demo.py` を追加**:
  - `batch_update()` のアトミック動作と `batch_update_partial()` の部分成功モードを実演。
  - `coerce=True` との組み合わせ例を含む。
- **`examples/test_examples.py` に validkit バッチ操作の検証を追加**:
  - `batch_update()` のロールバック確認、`batch_update_partial()` の部分書き込み確認、`coerce=True` の変換確認。

### [1.3.4b3] - 2026-03-05

#### バグ修正・安定性改善

- **Python 3.9 でのテスト不安定問題を修正** (`tests/test_tdd_cycle_6.py`) (PR [#113](https://github.com/disnana/NanaSQLite/pull/113)):
  - `test_ellipsis_type_is_available` は `types.EllipsisType`（Python 3.10 で追加）の有無を確認するテストですが、
    Python 3.9 環境では無条件に失敗していました。
  - `@pytest.mark.skipif(sys.version_info < (3, 10), ...)` デコレータを追加し、Python 3.9 では
    このテストをスキップするよう修正。Python 3.10 以降では引き続き実行されます。
  - `from __future__ import annotations` が有効なため、`types.EllipsisType` を使った型注釈は
    ランタイムに評価されず、Python 3.9 でも本体コードは正常に動作します（テストのみの問題でした）。
  - ライブラリの動作・公開 API への影響はありません。

- **`table()` のキャッシュ設定継承を修正** (PR [#112](https://github.com/disnana/NanaSQLite/pull/112)):
  - `table()` で子インスタンスを生成する際、`cache_ttl` / `cache_persistence_ttl` が親から引き継がれず、
    TTL キャッシュ戦略を使用している場合に `ValueError` が発生する問題を修正。
  - `_cache_strategy_raw` / `_cache_size_raw` / `_cache_ttl_raw` / `_cache_persistence_ttl_raw` を内部に保持し、
    `table()` が全キャッシュ設定を正しく継承するよう修正。

- **`AsyncNanaSQLite` での validkit-py 未インストール時 `ImportError` の即時送出** (PR [#112](https://github.com/disnana/NanaSQLite/pull/112)):
  - 従来は操作実行時まで `ImportError` が遅延されていたが、`AsyncNanaSQLite.__init__` で `validator` を指定した時点で
    即座に送出するよう修正（`NanaSQLite` との挙動を統一）。
  - `HAS_VALIDKIT` フラグを `async_core.py` に追加。

- **例外の絞り込み** (`core.py`):
  - オプション依存（orjson / validkit-py）のインポートで `except Exception:` を使用していた箇所を `except ImportError:` に変更。

- **型アノテーション修正**:
  - `table()` の `cache_strategy` 引数の `Literal` 型に `"ttl"` を追加。
  - `_UNSET` センチネルの型注釈を `types.EllipsisType` に変更し、型安全性を向上。

- **mypy 設定更新** (`pyproject.toml`):
  - `python_version` を `3.9` → `3.10` に更新し、`types.EllipsisType` を型チェック時に認識させるよう修正。

#### API ドキュメント修正 (PR [#112](https://github.com/disnana/NanaSQLite/pull/112))

- `NanaSQLite.table()` および `AsyncNanaSQLite.table()` の API ドキュメント（日・英）で、
  `validator` / `coerce` の既定値が `= ...`（親から継承）であることを明記。

#### テスト・品質改善 (PR [#112](https://github.com/disnana/NanaSQLite/pull/112))

- **包括的テストスイートを追加**:
  - `tests/test_table_inheritance_comprehensive.py`: `table()` の全継承パターンを 75 ケースで検証。
  - `tests/test_validkit_integration.py`: validkit-py 統合テスト（同期・非同期）。
  - `tests/test_tdd_review_fixes.py`: レビューコメント対応の検証テスト。
  - `tests/test_tdd_cycle_2.py` 〜 `tests/test_tdd_cycle_10.py`: TDD サイクルごとの回帰テスト。
- **validkit インストール確認の方法を改善**:
  - `importlib.util.find_spec` から `try/except import` 方式に変更し、破損インストールも正しく検出。

### [1.3.4b2] - 2026-03-04

#### 新機能

- **`validator` パラメータの追加（オプション依存: validkit-py）**:
  - `NanaSQLite.__init__` および `AsyncNanaSQLite.__init__` に `validator` パラメータを追加。
  - validkit-py のスキーマ（辞書または `Schema` オブジェクト）を渡すと、値の書き込み時に自動バリデーションを実行します。
  - スキーマ違反時は `NanaSQLiteValidationError` を送出。
  - validkit-py をインストールせずに `validator` を指定した場合は `ImportError` を送出し、インストール手順を案内します。
  - `pip install nanasqlite[validation]` でインストール可能。
  - `HAS_VALIDKIT` フラグを `nanasqlite` パッケージ（および `core` モジュール）から公開。

- **`table()` の `validator` 引数対応**:
  - `NanaSQLite.table()` および `AsyncNanaSQLite.table()` に `validator` パラメータを追加。
  - テーブルごとに異なるスキーマを適用可能。
  - `validator` を省略した場合は親インスタンスのスキーマを自動継承。

- **`coerce` パラメータの追加（自動変換オプション）**:
  - `NanaSQLite.__init__`、`NanaSQLite.table()`、`AsyncNanaSQLite.__init__`、`AsyncNanaSQLite.table()` に `coerce: bool = False` パラメータを追加。
  - `True` を指定すると、validkit-py のバリデーション後に変換済みの値（例: `"42"` → `42`）をDBに保存します。
  - **注意**: 自動変換を機能させるには、スキーマの各フィールドバリデーターにも `.coerce()` を呼び出す必要があります（例: `v.int().coerce()`）。フィールドに `.coerce()` がない場合、型が一致しない値はバリデーションエラーになります（NanaSQLite の `coerce=True` だけでは変換されません）。
  - `validator` と組み合わせて使用します。`validator` が設定されていない場合は無効。
  - `table()` で省略した場合は親インスタンスの設定を引き継ぐ。

- **`batch_update()` バリデーション対応**:
  - `validator` を設定している場合、`batch_update()` はすべての値を DB 書き込み前に一括バリデーションするようになりました。
  - 1件でもスキーマ違反があった場合、何も書き込まれません（アトミックな失敗保証）。
  - `coerce=True` を設定している場合、変換済みの値を一括書き込みします。

#### バグ修正

- **`table()` で `validator` が子インスタンスに引き継がれない問題を修正**:
  - b1 では `table()` で生成した子インスタンスに親の `_validator` が渡されておらず、
    サブテーブルへの書き込み時にバリデーションが実行されませんでした。
  - `AsyncNanaSQLite.table()` でも同様に `_validator` が `async_sub_db` に設定されていなかった問題を修正。

### [1.3.4b1] - 2026-03-04

#### 新機能

- **`lock_timeout` パラメータの追加** (P2-1):
  - `NanaSQLite.__init__` に `lock_timeout: float | None = None` パラメータを追加。
  - 設定すると、ロック取得時に指定秒数以内に取得できない場合は `NanaSQLiteLockError` を送出。
  - デフォルト `None` は従来通り無制限待機。後方互換性への影響はありません。
  - 内部に `_acquire_lock()` コンテキストマネージャを新設し、ユーザー操作に伴う排他制御ではロックタイムアウトが反映されます（一部の内部処理〈期限切れ削除など〉は従来通りブロッキング取得のままです）。

- **`backup()` / `restore()` メソッドの追加** (P2-3):
  - `NanaSQLite.backup(dest_path)`: APSW の SQLite オンラインバックアップ API を使用して、現在の DB を `dest_path` にバックアップします。
  - `NanaSQLite.restore(src_path)`: `src_path` のバックアップファイルから DB を復元し、接続を再確立してキャッシュをクリアします。リストア時に WAL/SHM/journal サイドカーファイル（`-wal`/`-shm`/`-journal`）を明示的に削除し、stale な WAL 内容の再生による不整合を防止します。
  - 両メソッドとも新規 public メソッドの追加のみ。後方互換性への影響はありません。

#### スレッドセーフティ改善

- **`table()` の子インスタンス生成をロック保護**:
  - `table()` での子インスタンス生成〜`WeakSet` 追加を `_acquire_lock()` で保護。`restore()` の接続差し替えとの競合を防止し、子インスタンスが閉じた接続を参照するリスクを排除。

#### バグ修正

- **`__delitem__` に `_check_connection()` を追加**:
  - `del db[key]` でクローズ済み接続を使用した際に `NanaSQLiteClosedError` を送出するよう修正。`__setitem__`・`pop()`・`clear()` と例外挙動を統一。

### [1.3.4b0] - 2026-03-04

#### コード品質改善
- **非同期プールクリーンアップのログレベル修正**:
  - `AsyncNanaSQLite.close()` 内の読み取り専用プールドレイン処理で、`AttributeError` 発生時のログレベルを `ERROR` から `WARNING` に変更。
  - あわせてコメントの文言を「Programming error」から実態に即した「Unexpected AttributeError - log and continue cleanup for resilience」に修正。
  - ログ出力のみの変更であり、動作・後方互換性への影響はありません。

#### ドキュメント・計画
- **v1.3.x 計画レビュードキュメントの追加** (`etc/in_progress/v1.3.x_plan_review.md`):
  - `etc/` 配下の全計画書を横断的にレビューし、v1.3.x で実施すべき残タスクを整理・優先順位付け。
  - ロードマップ残項目（ロックタイムアウト、バリデーション基盤、バックアップ/リストア）の対応優先度を明記。
  - v1.3.4b0 〜 v1.4.0 のリリース計画案を記載。
- **`etc/README.md` 更新**: 新規レビュードキュメントを `in_progress/` 一覧に追記。
- **`etc/` ディレクトリの再編**（PR [#109](https://github.com/disnana/NanaSQLite/pull/109)）:
  - `etc/` を実装状況別（`implemented/`・`in_progress/`・`planned/`）のサブディレクトリ構造に再編。フラットな `future_plans/` フォルダを廃止。
  - v1.3.0 キャッシュ機能（`ExpiringDict`・`UnboundedCache`・`TTLCache` 等）がすべて実装済みであることを確認。

#### 依存関係更新（docs/site メンテナンス）
- **docs/site 依存ライブラリの更新**（Renovate）:
  - `autoprefixer` を v10.4.24 → v10.4.27 に更新。([#105](https://github.com/disnana/NanaSQLite/pull/105))
  - `postcss` を v8.5.6 → v8.5.8 に更新。([#106](https://github.com/disnana/NanaSQLite/pull/106))
  - `vue` を v3.5.27 → v3.5.29 に更新。([#107](https://github.com/disnana/NanaSQLite/pull/107))
  - `tailwindcss` / `@tailwindcss/postcss` を v4.1.18 → v4.2.1 に更新。([#108](https://github.com/disnana/NanaSQLite/pull/108))

### [1.3.4dev0] - 2026-03-02

#### CI / 開発環境
- **SLSA プロバナンスキャッシュ警告への対応・撤退**:
  - `provenance / generator` ジョブが `go.sum` を探して `Restore cache failed` 警告を出力していたため、空の `go.sum` をリポジトリルートに追加（PR [#103](https://github.com/disnana/NanaSQLite/pull/103)）。
  - その後、`provenance / generator` ジョブは独立したランナーで実行されリポジトリをチェックアウトしないため、ファイルの有無に関係なく警告を解消できないことが判明。空の `go.sum` を削除（PR [#104](https://github.com/disnana/NanaSQLite/pull/104)）。

#### その他
- バージョンを `1.3.4dev0` に引き上げ（`1.3.3` リリース後の開発スナップショット）。

### [1.3.3] - 2026-03-02

#### セキュリティ
- **docs/site の依存関係脆弱性対応**:
  - rollup の脆弱性（GHSA-mw96-cpmx-2vgc）に対応するため、`docs/site` 側で rollup を安全なバージョン（`>=4.59.0`）へ更新/固定。
  - 関連PR: [#99](https://github.com/disnana/NanaSQLite/pull/99), [#102](https://github.com/disnana/NanaSQLite/pull/102)

#### CI / 開発環境
- **GitHub Actions の更新**:
  - `actions/download-artifact` を v8 に更新。([#100](https://github.com/disnana/NanaSQLite/pull/100))
  - `actions/upload-artifact` を v7 に更新。([#101](https://github.com/disnana/NanaSQLite/pull/101))
  - `google/osv-scanner-action`（reusable / reusable-pr）を 2.3.3 に更新。([#97](https://github.com/disnana/NanaSQLite/pull/97), [#98](https://github.com/disnana/NanaSQLite/pull/98))

#### 依存関係更新（メンテナンス）
- **リリース自動化アクション更新**:
  - `softprops/action-gh-release` を v2 に更新。([#96](https://github.com/disnana/NanaSQLite/pull/96))

#### 備考
- このリリースは主にメンテナンス（セキュリティ/CI/依存更新）を目的としたもので、ライブラリの公開API互換性に影響する変更は含みません。

### [1.3.2] - 2026-01-17

#### パフォーマンス最適化
- **orjson 統合の最適化**:
  - `_serialize()` メソッドの不要な変数割り当てを削除し、コード可読性と保守性を向上。
  - orjson による JSON エンコード/デコードが全暗号化パス（Fernet, AES-GCM, ChaCha20）で効果的に活用されることを確認・検証。
  - 標準 `json` モジュールと比較して **3~5倍の高速化** を期待。
  - 非同期処理（`AsyncNanaSQLite`）では ThreadPoolExecutor 経由で自動的に orjson の恩恵を受けるアーキテクチャを確認。

#### コード品質改善
- **本体コードの最適化**:
  - コード可読性を向上させ、変数スコープを明確化。

#### テスト・検証
- **orjson テストの実行確認**:
  - `tests/test_json_backends.py` の全テストが正常に動作することを確認。
  - orjson 有無時の互換性テストが両環境で正常に実行。
  - JSON バックエンドの自動切り替え機能（HAS_ORJSON フラグ）が正常に動作。

### [1.3.1] - 2025-12-28

#### 新機能: オプションのデータ暗号化
- **マルチモード暗号化**: `cryptography` を使用した透過的な暗号化を実装。
    - **AES-GCM (デフォルト)**: 安全かつ高速。ハードウェア加速(AES-NI)対応環境で最適。
    - **ChaCha20-Poly1305**: ハードウェア加速がない環境（ARM等）でも高速なソフトウェア実装。
    - **Fernet**: 従来通りの使いやすさと互換性重視のオプション。
    - `NanaSQLite` および `AsyncNanaSQLite` に `encryption_key` および `encryption_mode` 引数を追加。
    - SQLite への保存前に暗号化し、取得時に自動復号。
    - **ハイブリッド設計**: メモリキャッシュ内は平文で保持されるため、暗号化有効時も高速なリードパフォーマンスを維持。
- **拡張インストール**: `pip install nanasqlite[encryption]` で必要な依存関係を含めてインストール可能に。

#### 新機能: 柔軟なキャッシュ戦略と TTL サポート (v1.3.1-alpha.0)
- **TTL (Time-To-Live) キャッシュ**: `cache_strategy=CacheType.TTL, cache_ttl=seconds` でデータの有効期限を設定可能に。
- **Persistence TTL (自動削除)**: `cache_persistence_ttl=True` で失効時に SQLite からも自動削除。
- **FIFO 制限付き Unbounded**: 無制限キャッシュでも `cache_size` 指定で FIFO 方式のメモリ制限が可能。
- **キャッシュクリア API**: `db.clear_cache()` および非同期版 `aclear_cache()` を追加。

#### 改良と修正
- **最適化された `ExpiringDict`**: 低オーバーヘッドかつ高精度な有効期限管理ユーティリティを内部実装。
- **後方互換性の維持**: デフォルトの `UNBOUNDED` モードでは従来通りの高速パスを維持しつつ、制限設定時のみインターセプトを適用。
- **型安全性の向上**: `mypy` と `ruff` による厳格なチェックを通過し、型ヒントを強化。
- **ベンチマークの統合**: `tests/test_benchmark.py` (Sync) と `tests/test_async_benchmark.py` (Async) に暗号化・キャッシュ戦略のベンチマークを集約し、可視性を向上。
- **テストカバレッジ**: 非同期環境におけるキャッシュ挙動（LRU退避、TTL失効）の検証テスト `tests/test_async_cache.py` を追加。

### [1.3.0dev0] - 2025-12-27

#### 新機能: 柔軟なキャッシュ戦略
- **`CacheType` 列挙型の追加**: `UNBOUNDED` (無制限、従来動作) と `LRU` (追い出し型) を選択可能に。
- **LRUキャッシュの実装**: `cache_strategy=CacheType.LRU, cache_size=N` でメモリ使用量を制限可能。
- **テーブル別設定**: `db.table("logs", cache_strategy=CacheType.LRU, cache_size=100)` で個別設定。
- **高速化オプション**: `pip install nanasqlite[speed]` で C拡張 `lru-dict` を導入し、最大2倍の速度向上。
- **自動フォールバック**: `lru-dict` 未インストール時は標準ライブラリ `OrderedDict` を使用。

#### 新規テスト
- `tests/test_cache.py`: キャッシュ戦略の包括的テストスイート（追い出し、永続化、テーブル別設定）。

### [1.2.2b1] - 2025-12-27

#### ドキュメントとブランドの刷新
- **超モダンなドキュメントサイトの構築**:
  - VitePress + Tailwind CSS を採用し、デザイン性とブラウジング体験を大幅に向上させた公式サイトを `docs/site` に構築。
  - **公式SVGロゴの制作**: 辞書 `{ }` とデータスタックを融合させた独自シンボルを開発。100%透過、ダークモード自動対応（反転フィルタ）、無限解像度のベクター形式。
  - **多言語APIリファレンスの真の分離**: docstringからターゲット言語（日・英）のみを抽出・整形するインテリジェントな生成エンジンを実装。
- **自動化と公開**:
  - GitHub Actions による docs 自動ビルド・公開ワークフロー (`deploy-docs.yml`) を導入。
  - 公開時に `gh-pages` ブランチの過去のベンチマーク履歴を自動取得・マージし、履歴を保護するロジックを実装。

#### セキュリティと安定性の向上
- **SQL検証の適正化**:
  - `||` (文字列連結) 演算子を高速検証の許可リストに追加し、複雑なエイリアスを含むクエリでの誤検知を解消。
- **CI/CDの安定化**:
  - `ruff` の最新ルールに基づき、`core.py` および `gen_api_docs.py` のインポート順序を厳密に整理。
  - 依存関係の欠落を防ぐため、docsビルド時の依存管理を強化。

### [1.2.2a1] - 2025-12-26

#### 開発ツール (ベンチマーク・CI/CD)
- **ベンチマークの性能比較ロジックを修正**:
  - 比較計算を Ops/sec ベースに統一し、速度向上時に正しく `+`（🚀/✅）が表示されるように改善。
  - サマリーテーブルに Ops/sec の絶対値の差分（例: `+2.1M ops`）を追加。
  - **Ops/sec 計算の正確性向上**: 平均時間からの逆算（近似値）ではなく、ベンチマークツールの生データ (`ops`) を直接使用するように修正。これにより、OS別詳細表示で `(0.0)` と表示されるバグも解消。
  - 0.001ms 未満の微小な時間計測結果に対して `ns` (nanoseconds) 単位を正しく表示。
  - 絵文字（🚀, ✅, ➖, ⚠️, 🔴）による直感的なパフォーマンス評価を追加。
- **CI/CDワークフローの最適化**:
  - `benchmark.yml`: GitHub Actions ランナーの性能ばらつき（10-60%）を考慮し、ベンチマークを「情報提供のみ」に変更。性能低下による CI 失敗を防止。
  - `ci.yml`: トリガーを最適化し、`push` による自動実行を `main` ブランチのみに限定。他ブランチは `workflow_dispatch` で手動実行可能に。
  - `should-run` ジョブの判定ロジックを簡略化。


### [1.2.1b2] - 2025-12-25

#### 開発ツール
- **CI/CDワークフローの統合**:
  - `lint.yml`, `test.yml`, `publish.yml`, `quality-gate.yml` を一つの `ci.yml` に統合。
  - リリースサマリーにPyPIとGitHub Releaseへの直接リンク、詳細なジョブステータス（Cancelled/Skipped対応）を追加。
- **テスト環境の最適化**:
  - CIテストマトリックスを調整。Ubuntuは全バージョン、Windows/macOSは利用率の高い Python 3.11および3.13に絞り込み、実行時間を短縮。
  - dev依存関係に `pytest-xdist` を追加し、並列テストをサポート。
- **型チェックの改善**:
  - mypy設定の緩和と整理により、156件の型エラーを解消（`--no-strict-optional` の導入とエラーコードの個別制御）。

#### 開発ツール
- **リント・CI環境の追加**:
  - `tox.ini` を追加し、`tox -e lint` (ruff), `tox -e type` (mypy), `tox -e format`, `tox -e fix` の環境を構築。
  - `pyproject.toml` にruff設定を追加（E/W/F/I/B/UP/N/ASYNCルール、Python 3.9+対応、line-length: 120）。
  - `pyproject.toml` にmypy設定を追加（`--no-strict-optional`フラグ使用、実用的な型チェック）。
  - `.github/workflows/lint.yml` を追加：PyPA/twineスタイルのCIワークフロー（tox統合、FORCE_COLOR対応、サマリー出力）。
  - `.github/workflows/quality-gate.yml` を追加：all-greenゲートでmainブランチ判定とpublish準備確認。
  - dev依存関係に `tox>=4.0.0`, `ruff>=0.8.0`, `mypy>=1.13.0` を追加。
- **コード品質改善**:
  - ruff auto-fixで1373件のリントエラーを修正（import順序、未使用import削除、pyupgrade、whitespace等）。
  - B904 (raise without from), B017 (assert raises Exception) をignore listに追加。
  - mypy設定を実用的に調整（156エラー → 0エラー）。

### [1.2.0b1] - 2025-12-24

#### セキュリティと堅牢性
- **`ORDER BY` 解析の強化**:
  - `NanaSQLite` に専用のパーサー `_parse_order_by_clause` を実装し、複雑な `ORDER BY` 句を安全に処理・検証できるようにしました。
  - 正当なソートパターンをサポートしつつ、SQLインジェクションに対する保護を強化しました。
- **厳格な検証の修正**:
  - 危険なパターン（`;`, `--`, `/*`）に対するエラーメッセージを `Invalid [label]: [message]` の形式に統一しました。
  - すべての検証エラーに対して統一されたメッセージ形式を適用することで、レガシーテストと新しいセキュリティテスト間の一貫した動作を保証しました。

#### リファクタリング
- **コード構成**:
  - `_sanitize_sql_for_function_scan` ロジックを新しい `nanasqlite.sql_utils` モジュールに抽出・移動し、保守性を向上させました。
  - `AsyncNanaSQLite` の `query` と `query_with_pagination` メソッドから重複コードを削除し、共通ロジックを `_shared_query_impl` ヘルパーメソッドに統合しました（約150行の削減）。
- **型安全性**:
  - `context` パラメータに `Literal` 型ヒントを追加し、IDEサポートと型チェックを強化しました (PR #36)。

#### 修正と改善
- **非同期ロギング**:
  - 読み取り専用プールのクリーンアップ中に発生するエラーのログレベルを DEBUG から WARNING に引き上げ、リソースの問題を検知しやすくしました。
  - エラーメッセージに接続コンテキスト情報を追加しました。
- **非同期プールクリーンアップの堅牢性向上**:
  - `AsyncNanaSQLite.close()` メソッドにおいて、プール内の一部の接続でエラーが発生しても、残りの接続を確実にクリーンアップするように改善しました。
  - `AttributeError` 発生時に `break` していた処理を継続するように変更し、リソースリークを防止します。
- **テスト**:
  - インスタンスがクローズされている場合に `__eq__` が正しく `NanaSQLiteClosedError` を送出するように修正しました (PR #44)。
  - セキュリティテストにおける例外ハンドリングの具体性を向上させました (PR #43)。
  - セキュリティテストのコメントを明確化し、検証タイミングの説明を追加しました (PR #35)。
  - 重複していた `pytest` インポートを削除し、一時的なテストファイル（`temp_test_parser.py`）を整理しました。

### [1.2.0a2] - 2025-12-23

- **非同期セキュリティ機能の強化**:
  - `AsyncNanaSQLite.query` および `query_with_pagination` において、`allowed_sql_functions`, `forbidden_sql_functions`, `override_allowed` が正しく `_validate_expression` に渡されるように修正。
  - `AsyncNanaSQLite` の非同期セキュリティテスト (`tests/test_security_async_v120.py`) を追加。
- **非同期接続管理の改善**:
  - `AsyncNanaSQLite` にクローズ状態を追跡する `_closed` フラグを追加。
  - 親インスタンスがクローズされた際に、`table()` で作成された子インスタンスも即座にクローズ状態となるように改善。
  - 未初期化のインスタンスをクローズした場合でも、その後の操作で正しく `NanaSQLiteClosedError` が発生するように修正。

### [1.2.0a1] - 2025-12-23

- **非同期読み取り専用接続プール**:
  - `AsyncNanaSQLite` に `read_pool_size` 引数を追加。
  - `query`, `query_with_pagination`, `fetch_all`, `fetch_one` メソッドで読み取り専用プールを使用可能に。
  - 安全性のため、プール接続は常に `read-only` モードで動作。
- **バグ修正**:
  - `query` および `query_with_pagination` で結果が0件の場合に発生していた `apsw.ExecutionCompleteError` を修正。
  - カラム名の取得方法を `cursor.description` 依存から同期版と同様の `PRAGMA table_info` および手動パース方式に変更。

### [1.2.0dev1] - 2025-12-23

#### 修正
- **非同期APIの一貫性向上**:
  - `AsyncNanaSQLite` に全てのメソッドの `a` プレフィックス付きエイリアス（`abatch_update`, `ato_dict` 等）を追加。
  - ベンチマークテスト (`test_async_benchmark.py`) でのメソッド未定義エラーを解消。
- **後方互換性の修正**:
  - SQLインジェクション検知時のエラーメッセージを `test_security.py` 等の既存テストが期待する形式（"Invalid order_by clause" 等）に再調整。
  - `test_enhancements.py` において `NanaSQLiteClosedError` を許容するように修正し、例外クラス名チェックとの整合性を確保。
- **Windows環境の安定性向上**:
  - `test_security_v120.py` で `pytest` の `tmp_path` フィクスチャを使用するように変更し、Windowsでの `BusyError` や `IOError` を回避。
- **`query`/`query_with_pagination` のバグ修正**:
  - `limit=0` および `offset=0` が無視されていた問題を修正。`if limit:` から `if limit is not None:` に変更。
  - ⚠️ **後方互換性**: 以前は `limit=0` を渡すと全件取得していましたが、今後は正しく0件を返します。`limit=0` を「制限なし」の意味で使用していた場合は `limit=None` に変更してください。
- **エッジケーステストの追加**:
  - `tests/test_edge_cases_v120.py` を新規作成。空リストでの `batch_*` 操作やページネーションの境界値テストを追加。

### [1.2.0dev0] - 2025-12-22

#### 追加
- **セキュリティ強化 (Phase 1)**:
  - `strict_sql_validation` フラグの導入（未許可関数の使用時に例外または警告）。
  - `max_clause_length` による動的SQLの長さ制限（ReDoS対策）。
  - 文字列ベースの危険なSQLパターン（`;`, `--`, `/*`）およびSQLキーワード（`DROP`, `DELETE` 等）の検知ロジックの強化。
- **接続管理の厳格化**:
  - `NanaSQLiteClosedError` の導入。
  - 親インスタンス・クローズ時に子インスタンス（`table()`で作成）を自動的に無効化する追跡機構の実装。
- **メンテナンス性向上**:
  - `DEVELOPMENT_GUIDE.md` の作成（日英）。
  - `pip install -e . -U` による環境同期ルールの明文化。

### [1.1.0] - 2025-12-19

#### 追加
- **カスタム例外クラスの導入**:
  - `NanaSQLiteError` (基底クラス)
  - `NanaSQLiteValidationError` (バリデーションエラー)
  - `NanaSQLiteDatabaseError` (データベース操作エラー)
  - `NanaSQLiteTransactionError` (トランザクション関連エラー)
  - `NanaSQLiteConnectionError` (接続エラー)
  - `NanaSQLiteLockError` (ロックエラー、将来用)
  - `NanaSQLiteCacheError` (キャッシュエラー、将来用)

- **バッチ取得機能 (`batch_get`)**:
  - `batch_get(keys: List[str])` による効率的な複数キーの一括ロード
  - `AsyncNanaSQLite.abatch_get(keys)` による非同期サポート
  - 1回のクエリで複数データを取得しキャッシュを最適化
- **トランザクション管理の強化**:
  - トランザクション状態の追跡（`_in_transaction`, `_transaction_depth`）
  - ネストしたトランザクションの検出とエラー発生
  - `in_transaction()` メソッドの追加
  - トランザクション中の接続クローズを防止
  - トランザクション外でのcommit/rollbackを検出

- **非同期版トランザクション対応**:
  - `AsyncNanaSQLite.begin_transaction()`
  - `AsyncNanaSQLite.commit()`
  - `AsyncNanaSQLite.rollback()`
  - `AsyncNanaSQLite.in_transaction()`
  - `AsyncNanaSQLite.transaction()` (コンテキストマネージャ)
  - `_AsyncTransactionContext` クラスの実装

- **リソースリーク対策**:
  - 親インスタンスが子インスタンスを弱参照で追跡
  - 親が閉じられた際、子インスタンスに通知
  - 孤立した子インスタンスの使用を防止
  - `_check_connection()` メソッドの追加
  - `_mark_parent_closed()` メソッドの追加

#### 改善
- **エラーハンドリングの強化**:
  - `execute()` メソッドにエラーハンドリングを追加
  - APSWの例外を `NanaSQLiteDatabaseError` でラップ
  - 元のエラー情報を保持（`original_error` 属性）
  - 接続状態のチェックを各メソッドに追加
  - `_sanitize_identifier()` で `NanaSQLiteValidationError` を使用

- **`__setitem__` メソッドに接続チェックを追加**

#### ドキュメント
- **新規ドキュメント**:
  - `docs/ja/error_handling.md` - エラーハンドリングガイド
  - `docs/ja/transaction_guide.md` - トランザクションガイド
  - `docs/ja/implementation_status.md` - 実装状況と今後の計画
  - `tests/test_enhancements.py` - 強化機能のテスト（21件）

- **README更新**:
  - トランザクションサポートのセクションを追加
  - カスタム例外のサンプルコードを追加
  - 非同期版のトランザクションサンプルを追加

#### テスト
- **新規テスト**（21件）:
  - カスタム例外クラスのテスト（5件）
  - トランザクション機能の強化テスト（6件）
  - リソース管理のテスト（3件）
  - エラーハンドリングのテスト（2件）
  - トランザクションと例外の組み合わせテスト（2件）
  - 非同期版トランザクションのテスト（3件）

#### 修正
- セキュリティテストで `NanaSQLiteValidationError` を期待するように修正

---

### [1.1.0a3] - 2025-12-17

#### ドキュメント改善
- **`table()`メソッドの使用上の注意を追加**:
  - README.mdに重要な使用上の注意セクションを追加（英語・日本語）
  - 同じテーブルへの複数インスタンス作成に関する警告
  - コンテキストマネージャ使用の推奨
  - ベストプラクティスの明記
- **docstring改善**:
  - `NanaSQLite.table()`のdocstringに詳細な注意事項を追加
  - `AsyncNanaSQLite.table()`のdocstringに詳細な注意事項を追加
  - 非推奨パターンと推奨パターンの具体例を追加
- **将来的な改善計画**:
  - `etc/future_plans/`ディレクトリに改善提案を文書化
  - 重複インスタンス検出警告機能（提案B）
  - 接続状態チェック機能（提案B）
  - 共有キャッシュ機構（提案C - 保留）

#### 分析・調査
- **table()機能の包括的な調査を実施**:
  - ストレステスト: 7件すべて合格
  - エッジケーステスト: 10件実施
  - 並行処理テスト: 5件すべて合格
  - **発見された問題**: 2件（軽微な設計上の制限）
    1. 同一テーブルへの複数インスタンスでキャッシュ不整合（ドキュメント化で対応）
    2. close後のサブインスタンスアクセス（ドキュメント化で対応）
  - **結論**: 本番環境で使用可能、パフォーマンス問題なし

### [1.1.0dev2] - 2025-12-16

#### 現在の開発状況
- 開発中のバージョン
- テスト実施中（`test_concurrent_table_writes.py`で15個のテスト全てパス）

### [1.1.0dev1] - 2025-12-15

#### 追加
- **マルチテーブルサポート（`table()`メソッド）**: 同一データベース内の複数テーブルを安全に操作
  - `db.table(table_name)`で別テーブル用のインスタンスを取得
  - **接続とロックの共有**: 複数のテーブルインスタンスが同じSQLite接続とスレッドロックを共有
  - スレッドセーフ: 複数スレッドから異なるテーブルへの同時書き込みが安全に動作
  - メモリ効率: 接続を再利用することでリソースを節約
  - **同期版**: `NanaSQLite.table(table_name)` → `NanaSQLite`インスタンス
  - **非同期版**: `await AsyncNanaSQLite.table(table_name)` → `AsyncNanaSQLite`インスタンス
  - キャッシュ分離: 各テーブルインスタンスは独立したメモリキャッシュを保持

#### 内部実装の改善
- **スレッドセーフティの強化**: 全データベース操作に`threading.RLock`を追加
  - 読み込み（`_read_from_db`）、書き込み（`_write_to_db`）、削除（`_delete_from_db`）
  - クエリ実行（`execute`, `execute_many`）
  - トランザクション操作
- **接続管理の改善**:
  - `_shared_connection`パラメータで接続の共有をサポート
  - `_shared_lock`パラメータでロックの共有をサポート
  - `_is_connection_owner`フラグで接続の所有権を管理
  - `close()`メソッドは接続の所有者のみが実行

#### テスト
- **15の包括的なテストケース**（全てパス）:
  - 同期版マルチテーブル並行書き込みテスト（2テーブル、複数テーブル）
  - 非同期版マルチテーブル並行書き込みテスト（2テーブル、複数テーブル）
  - ストレステスト（1000件の並行書き込み）
  - キャッシュ分離テスト
  - テーブル切り替えテスト
  - エッジケーステスト

#### 互換性
- **完全な後方互換性**: 既存のコードに影響なし
- 新しいパラメータはすべてオプショナル（内部使用）

### [1.0.3rc7] - 2025-12-10

#### 追加
- **非同期サポート（AsyncNanaSQLite）**: 非同期アプリケーション向けの完全な非同期インターフェース
  - `AsyncNanaSQLite`クラス: 全操作の非同期版を提供
  - **専用スレッドプールエグゼキューター**: 設定可能なmax_workers（デフォルト5）で最適化
  - `ThreadPoolExecutor`による高性能な並行処理
  - FastAPI、aiohttp等の非同期フレームワークで安全に使用可能
  - 非同期dict風インターフェース: `await db.aget()`, `await db.aset()`, `await db.adelete()`
  - 非同期バッチ操作: `await db.batch_update()`, `await db.batch_delete()`
  - 非同期SQL実行: `await db.execute()`, `await db.query()`
  - 非同期コンテキストマネージャ: `async with AsyncNanaSQLite(...) as db:`
  - 並行処理サポート: 複数の非同期操作を並行実行可能
  - 自動リソース管理: スレッドプールの自動クリーンアップ
- **包括的なテストスイート**: 100以上の非同期テストケース
  - 基本操作、並行処理、エラーハンドリング、パフォーマンステスト
  - 全テストが合格
- **完全な後方互換性**: 既存の`NanaSQLite`クラスは変更なし

#### パフォーマンス改善
- 非同期アプリでのブロッキング防止により、イベントループの応答性が向上
- 専用スレッドプールによる高効率な並行処理（設定可能なワーカー数）
- APSW + スレッドプールの組み合わせで最適なパフォーマンス
- 高負荷環境向けにmax_workersを調整可能（5～50）

### [1.0.3rc6] - 2025-12-10

#### 追加
- **`get_fresh(key, default=None)`メソッド**: DBから直接読み込み、キャッシュを更新して値を返す
  - `execute()`でDBを直接変更した後のキャッシュ同期に便利
  - `_read_from_db`を直接使用してオーバーヘッドを最小化

### [1.0.3rc5] - 2025-12-10

#### パフォーマンス改善
- **`batch_update()`の最適化**: `executemany`使用で大量データ処理が10-30%高速化
- **`batch_delete()`の最適化**: `executemany`使用で一括削除が高速化
- **`__contains__()`の最適化**: 軽量なEXISTSクエリ使用で存在確認が高速化（大きなvalueの場合に効果大）

#### IDE/型サポート強化
- `from __future__ import annotations` 追加
- `Dict[str, Any]`、`Set[str]`等の具体的な型アノテーション
- `Optional[Tuple]`等のより明確な引数型

#### ドキュメント
- `execute()`メソッドにキャッシュ一貫性に関する警告を追加
- docstringの改善（Returns、警告セクション追加）

#### バグ修正
- Gitマージコンフリクトの解消（order_by検証の正規表現）
- ReDoS脆弱性の修正（カンマ分割方式に変更）

### [1.0.3rc4] - 2025-12-09

#### 追加
- **22の新しいSQLiteラッパー関数**
  - スキーマ管理: `drop_table()`, `drop_index()`, `alter_table_add_column()`, `get_table_schema()`, `list_indexes()`
  - データ操作: `sql_insert()`, `sql_update()`, `sql_delete()`, `upsert()`, `count()`, `exists()`
  - クエリ拡張: `query_with_pagination()` (offset/group_by対応)
  - ユーティリティ: `vacuum()`, `get_db_size()`, `export_table_to_dict()`, `import_from_dict_list()`, `get_last_insert_rowid()`, `pragma()`
  - トランザクション: `begin_transaction()`, `commit()`, `rollback()`, `transaction()`コンテキストマネージャ
- 35の新しいテストケース（全て合格）
- 完全な後方互換性維持

### [1.0.3rc3] - 2025-12-09

#### 追加
- **Pydantic互換性**
  - `set_model()`, `get_model()` メソッド
  - ネストされたモデルとオプショナルフィールドのサポート
- **直接SQL実行機能**
  - `execute()`, `execute_many()`, `fetch_one()`, `fetch_all()` メソッド
  - パラメータバインディングによるSQLインジェクション対策
- **SQLiteラッパー関数**
  - `create_table()`, `create_index()`, `query()` メソッド
  - `table_exists()`, `list_tables()` ヘルパー関数
- 32の新しいテストケース
- 英語・日本語ドキュメントの更新
- 非同期対応に関する相談文書

### [1.0.0] - 2025-12-09

#### 追加
- 初回リリース
- dict風インターフェース（`db["key"] = value`）
- APSWによるSQLite即時永続化
- 遅延ロード（アクセス時にキャッシュ）
- 一括ロード（`bulk_load=True`）
- ネスト構造サポート（30階層テスト済み）
- パフォーマンス最適化（WAL、mmap、cache_size）
- バッチ操作（`batch_update`、`batch_delete`）
- コンテキストマネージャ対応
- 完全なdictメソッド互換性
- 型ヒント（PEP 561）
- バイリンガルドキュメント（英語/日本語）
- GitHub Actions CI（Python 3.9-3.13、Ubuntu/Windows/macOS）

---


## English

### [1.8.0] - 2026-12-26

**Stable release.** Back up before upgrading from 1.7.1 or 1.8.0rc2, then check reads, writes and restore on a copy. See the [upgrade guide](docs/site/en/upgrade_1_8.md) and [large exports, grouped writes and async admission](docs/site/en/scale_options.md).

#### Scans, temporary storage and batch writes

- Added keyword-only `after_key` to `iter_items` and `aiter_items`. New `iter_values` and `aiter_values` scan values in key order using the same exclusive boundary. Later pages may see intervening writes.
- Set `temp_store` to `"default"`, `"file"` or `"memory"` when opening main and pooled connections. The default `None` preserves prior behavior.
- In an explicit V1 transaction, `batch_update`, `batch_delete` and `batch_update_partial` now use savepoints. A parent and its children can commit changes together. If SQLite cannot recover the batch through its savepoint, roll back the transaction to clear its state. This also works with database-scope TTL. V2 write-back boundaries are unchanged.

#### Async admission and restore

- Set `admission_timeout=0` with an async admission limit to reject work immediately when full. Call `get_admission_stats()` without `await` for admission and cancellation counters shared across parent and children.
- Fixed a Python 3.9 race when a slot became available as a waiting caller was cancelled. The client could submit the cancelled job or lose the available slot. A write can still finish after cancellation once submitted. Check the result before retrying.
- Parent `arestore` now drains admitted work, closes the SQL read pool before replacing the file and reopens the readers. This fixes stale rows returned by `query`, `fetch_all` and other pooled reads after restore. Restore may complete after cancellation once submitted. If the pool cannot reopen, close and reopen the client. See the [async guide](docs/site/en/async_guide.md) for the RC2 workaround.
- Using a read pool with `:memory:` or an empty temporary path now raises `ValueError` at construction. Use `read_pool_size=0`. Clarified KV and SQL read routing and batch transaction boundaries.

#### Dependencies and security advisories

- The optional `[speed]`, `[dev]` and `[all]` extras include `orjson` 3.13.0. Four known OSV advisories list this version as affected: [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403), [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404), [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) and [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406). For untrusted JSON, select `json_backend="json"`. The standard backend requires converting values such as `datetime` before writing. See [JSON backend compatibility](docs/site/en/json_compatibility.md).

### [1.8.0rc2] - 2026-12-13

**Release candidate.** Back up databases from 1.7.1 or RC1. Use `python -m pip install "nanasqlite==1.8.0rc2"` in a separate environment. See [examples and upgrade checks](docs/site/en/rc2.md).

#### Features and options

| Task | Sync / async | Behavior |
| --- | --- | --- |
| Insert once | `put_if_absent` / `aput_if_absent` | True only on insertion. Stored nulls are preserved. |
| Count matching inputs | `count_present` / `acount_present` | `chunk_size=900`. Distinct input keys in one snapshot, without value decoding. |
| Read matching documents | `find_items_by` / `afind_items_by` | `limit=100`. Fetch key/value pairs in one plaintext JSON query. `find_by` also supports `after_key`. |
| Scan keys | `iter_keys` / `aiter_keys` | `batch_size=1000`. Resume after `after_key`. Changes can appear between pages. |
| Inspect the cache | `get_cache_stats` / `aget_cache_stats` | Current positive and negative counts, capacity and TTL settings. |
| Set expiry scope | `ttl_scope` | TTL only. Defaults to cache-only behavior. `"database"` attempts row deletion. Conflicting legacy `cache_persistence_ttl` flags are rejected. |

The first three operations require idle, immediate V1 connections without TTL, hooks or validators. The async client also accepts the synchronous names.

#### Persistence and consistency

- Expiring a cached miss or receiving a late expiry callback could delete a newer row. Added checks for stale entries, empty eviction sets and expired bookkeeping. Other connection activity can prevent deletion. Use an explicit deadline column for strict expiry.
- V2 `batch_update` prepares every value before staging the batch. Disk commits may span chunks. Setting `memory_first=True` only on a child of a V1 parent now fails at creation. Fixed refresh and reconnected descendants and their caches on restore.
- Child `increment` and `patch` no longer roll back the outer transaction. Rollback invalidates caches across tables. `batch_delete` publishes cache changes after commit.
- Await operations from the task that opened an explicit async transaction. Competing tasks receive `NanaSQLiteTransactionError`. Reads inside a transaction stay on the main connection even with a read pool. Cancellation cleanup bypasses the admission timeout. Check the result if cancelled during commit.

#### Results, performance and compatibility

- Fixed generated-column reads and exports, offset-only queries and the updated row ID from SQL `upsert`. Corrected the `alist_indexes` dictionary reference. Imports reject rows with inconsistent column sets before writing. Snapshot reads preserve requested spellings even on NOCASE tables.
- `items` and `values` now apply `after_read`. `to_dict` and `copy` retain raw values. Clearing the table invalidates the uniqueness index. Qualifying V1 insert-only partial imports with a single indexed built-in `UniqueHook` avoid repeated table scans.
- The existing JSON backend choices and stored format remain available. Upgrading cannot reconstruct previously lost values. Reopen a copy and check keys and values against the original data.

### [1.8.0rc1] - 2026-12-13

**Release candidate.** To test it separately from the stable version, run `python -m pip install "nanasqlite==1.8.0rc1"` in a fresh virtual environment.

#### Changes since 1.7.1

| Feature | Sync / async | Options and behavior |
| --- | --- | --- |
| [Read values from one snapshot](docs/site/en/snapshot_reads.md) | `batch_get_snapshot()` / `abatch_get_snapshot()` | `require_all=False` returns only existing keys. `True` raises `KeyError` for the first missing key in input order. |
| [Check presence in one snapshot](docs/site/en/snapshot_reads.md) | `batch_contains_snapshot()` / `abatch_contains_snapshot()` | Returns one boolean per distinct key without decrypting or decoding values. Stored `null` counts as `True`. |
| Split SQL queries | Both snapshot operations | `chunk_size` accepts integers from 1 to 900 (default 900). A lower connection variable limit takes precedence. |
| [Choose a JSON backend](docs/site/en/json_compatibility.md) | `NanaSQLite` / `AsyncNanaSQLite` | `json_backend="auto"` (default) keeps using `orjson` when importable and standard `json` otherwise. Specify `"json"` or `"orjson"` to require that backend. |

- Pass `require_all`, `chunk_size` and `json_backend` by keyword. The read-only `db.json_backend` reports the selected backend. Child tables inherit it through `table()`. Requesting unavailable `"orjson"` raises `ImportError`. Invalid settings raise `NanaSQLiteValidationError`.
- The first SQL read in a call fixes the snapshot across all queries. Both async methods copy the key list when the coroutine starts running. Later changes to the list while waiting for admission cannot alter the request.

#### Fixes and upgrade notes

- When `validator` is set to a value other than `None` and `validkit-py` is unavailable, `AsyncNanaSQLite` now raises `ImportError` at construction, matching the synchronous client. [Setup instructions](docs/site/en/validation_guide.md)
- Fixed an `AttributeError` during change detection with `cache_consistency="auto"` on APSW 3.40. The default remains `"manual"`.
- A single interruption just after a snapshot begins or during rollback now releases the read transaction and propagates the exception. Subsequent writes can autocommit as usual.
- Existing `batch_get()` calls keep using the cache. The new APIs leave it untouched. They require v1 immediate persistence and reject v2, `memory_first`, TTL and hooks. Finish active transactions and close cursors holding read transactions on the same connection before calling.
- Switching codecs leaves existing data unchanged. Check timestamps, large integers and non-finite values on a database copy before switching. Use the original encryption mode and key for encrypted values.
- The `[speed]`, `[dev]` and `[all]` extras still include `orjson`. Check your version against these advisories and retest compatibility when updating. [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) · [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) · [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) · [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406)

### [1.7.1] - 2026-12-09

- `batch_update_partial()` copies accepted rows only when a cross-row validator needs them. Batches without hooks and batches with per-row hooks avoid those copies.
- Indexed `UniqueHook` uses dictionary lookups to check duplicate strings during batch validation. Other value types retain the existing comparison order.
- v2 flushes create temporary lists at the existing transaction boundaries. `to_dict()` with an evicting cache and the sync and async iterators also retain fewer temporary objects.

### [1.7.0] - 2026-11-18

- Added sync and async `create_json_index()` and `find_by()` to index JSON fields and return matching keys in key order. SQLite maintains each opt-in index on writes and deletes. Boolean and numeric filters are distinct. Pass `include_type=True` to store the JSON type in the index.
- Fixed KVS writes deleting a different key's row on a secondary `UNIQUE` constraint conflict. Reassigning the same key now performs a SQLite UPDATE and preserves its rowid. Custom triggers that monitor overwrites should handle UPDATE.
- In manual v2 mode, a waiting caller can persist an uncontended KVS batch directly, avoiding worker startup on its first save. `flush(wait=True, check_errors=True)` reports unresolved write failures. Concurrent callers closing the database wait for persistence before releasing the connection.
- Fixed closing a v2 child table stopping its parent's writes, stale cache values after concurrent reads and writes, and visibility of buffered writes in async SQL reads. JSON path reads preserve booleans, strings, arrays and objects.
- Fixed incomplete `items()`, `values()` and `to_dict()` results with an evicting cache, including `UniqueHook` missing duplicates outside the cache. Plaintext batch and full reads select the JSON decoder once per scan, and `batch_get()` adds rows read from SQLite to the cache in bulk.
- Invalid JSON paths are rejected before index creation. Strict SQL clause length limits are applied before scanning expressions. Disabled repeated extglobs in picomatch for the documentation build.

### [1.6.2] - 2026-10-19

- Child and grandchild tables inherit encryption and SQL validation settings. Quoted SQLite function names can no longer bypass function policies. Existing plaintext is not automatically migrated.
- Standard `re` hook filters inspect parsed nested repetitions, including brace repetitions and conditional branches. Immediate partial updates hold the shared lock from uniqueness validation through commit.
- Self-hosted RPI benchmarks require main push or manual dispatch. Existing hosted PR benchmarks remain available.
- Document migration of existing plaintext child tables, including verification and retained plaintext limitations, in the [operations guide](docs/site/en/operations.md). Partial-update locking does not add strict uniqueness across independent connections, processes, or staged v2 writes.
- Correct the minimum setuptools build requirement and update the README to describe already released v1.6.1 features.
- Update Vue and source-map-js used by documentation tooling to patched versions and resolve dependency audit findings.

### [1.6.1] - 2026-09-05

- docsのPostCSS・nanoid・Browserslistを修正版へ更新し、Bun Auditの指摘を解消しました。 / Update vulnerable docs dependencies and pass Bun Audit.

- Optimize ordinary batch reads while retaining dict storage: extend the sync fast path to known absences and reduce async batch loop overhead.

- Recover every failed row after a SQLite write lock, and skip superseded KVS failures during DLQ retry.
- Apply read hooks on fully cached batch reads and optimize the default hook-free batch path.
- Drain cancelled unbounded asynchronous writes on close and permit recovery after transaction-related close failures.
- Compare revisions in the same Actions job using isolated file databases, separate timing/allocation runs, and persisted-value verification.

- Added `get_status()` / `aget_status()` and redacted `get_dlq_summary()` / `aget_dlq_summary()` for queue counts/age, in-flight work, failure totals and DLQ evictions.
- Added shared async `max_pending_operations` and `admission_timeout`. Cancellation after submission retains capacity until the worker finishes; initialization and shutdown are shielded from caller cancellation.
- Added `iter_items()` / `aiter_items()` for bounded keyset iteration with decryption and read hooks, without filling the cache.
- Added opt-in `cache_consistency="auto"` for immediate persistence, invalidating stale values, negative entries and hook indexes after external commits or shared-connection changes. Default remains `manual`.
- Engine `get_dlq_summary()` now returns fixed `write_failed` codes instead of potentially sensitive exception text. Trusted callers can still inspect `get_dlq()`.
- See the [operations guide](docs/site/en/operations.md) for consistency and cancellation contracts.

### [1.6.0] - 2026-07-22

#### Stability and data protection

- `backup()` now defaults to a synchronized v2 / `memory_first` flush, DLQ validation, a same-directory temporary database, `PRAGMA integrity_check`, and atomic destination replacement.
- `backup(..., verify=False, flush=False, allow_incomplete=True)` provides explicit performance-oriented opt-outs.
- `restore()` validates its input before replacement and uses SQLite's online backup API to capture a consistent snapshot, including committed live WAL contents.
- Failed restores restart the v2 engine, and parent/`table()` children retain one shared engine after reconnecting.
- Rollback and restore invalidate caches and hook inverse indexes to prevent stale observations.

#### Features

- Added `increment()` / `aincrement()` for atomic scalar or top-level numeric-field updates.
- Added `patch()` / `apatch()` for atomic shallow dictionary merges across encryption, hooks, LRU/TTL, v2, and `memory_first` modes.

#### Development and quality

- Added `niltest==1.2.1` as a Python 3.10+ development dependency group with focused executable specifications.
- Added distribution verification that rejects niltest runtime metadata, bundled modules, or production imports.
- Added regression and benchmark coverage for atomic updates, verified backup, restore recovery, and async APIs.

### [1.5.8] - 2026-07-04

#### Quality Improvements

- **QUAL-01: Added duplicate `table()` instance warnings** (`core.py`, `async_core.py`)
  - NanaSQLite now emits a `UserWarning` when multiple live `table()` instances target the same database and table, where independent caches can observe stale values.
  - The check runs only when creating a table instance and does not add work to normal read, write, or batch-get hot paths.
  - Both sync and async APIs can opt out with `warn_duplicate_table_instance=False` when duplicate instances are intentional.
  - API docs now describe the cache-consistency note and opt-out option.

### [1.5.7] - 2026-06-22

#### Performance Improvements

- **PERF-30: Skip unnecessary old-value lookup for hook-free `__setitem__`** (`core.py`)
  - `old_value` for `on_write_success` is now fetched only when hooks are registered.
  - Default single-key writes avoid an extra cache/DB lookup.
- **PERF-31 / PERF-32: Lighten the `batch_get()` bulk-read hot path** (`core.py`)
  - Missing-key detection now tracks only keys queried from SQLite instead of building a set from the full result.
  - Full-chunk `IN (...)` placeholders are precomputed to reduce string construction during large batch reads.
- **PERF-33: Speed up fully cache-known `AsyncNanaSQLite.abatch_get()`** (`async_core.py`)
  - With the default unbounded cache and no hooks, async batch reads now return without an executor round trip when every requested key is cached or known absent.
- **PERF-34: Bulk-populate the default cache in `load_all()`** (`core.py`)
  - For unlimited unbounded caches, `load_all()` now updates the backing dict directly instead of calling `cache.set()` for every row.
- **PERF-35: Add `memory_first=True`** (`core.py`)
  - KVS CRUD now has an explicit memory-first option that serves loaded data from memory and persists deltas through the v2 engine's timed background flush.
  - The default interval is equivalent to `flush_interval=5.0`, and `close()` performs the v2 engine's final flush.
  - This is opt-in and does not affect existing behavior. Because it requires full in-memory ownership, it rejects LRU/TTL and bounded caches.
  - The v2 engine's timed flush now skips submitting empty flush jobs when there are no changes.
  - Added memory-first CRUD benchmarks to pytest-benchmark and the Actions benchmark summary.

### [1.5.6b1] - 2026-05-24

#### Security Fixes

- **SEC-01: Hardened subquery rejection for `query(..., columns=[...])`** (`core.py`)
  - Column expressions now reject subquery keywords such as `SELECT` / `FROM` in strict mode, matching the existing ORDER BY / GROUP BY hardening. Normal aggregate expressions such as `COUNT(*) AS total` remain supported.
- **SEC-02: Rejected top-level comma injection in `create_table()` column types** (`core.py`)
  - Commas remain allowed inside balanced parentheses, such as `DECIMAL(10,2)`, while definitions such as `TEXT, injected INTEGER` are rejected.
- **BUG-02: Bounded V2 Dead Letter Queue (DLQ) growth** (`v2_engine.py`)
  - Added a default DLQ limit of `1000`; when full, the oldest entry is evicted so newer failures remain visible. Tune via `V2Config(max_dlq_size=...)` or `v2_max_dlq_size=...`; pass `None` to keep the previous unbounded behavior.
- **SEC-03: Rejected unsafe table names in `V2Engine` KVS / DLQ recovery paths** (`v2_engine.py`)
  - Direct `V2Engine` callers now get table-name validation in `kvs_set()` / `kvs_delete()` / `kvs_get_staging()` and DLQ recovery, preventing unsafe names from being interpolated into SQL fragments.
- **SEC-04: Restricted writable PRAGMAs in `pragma()`** (`core.py`)
  - Informational or dangerous PRAGMAs such as `schema_version` and `table_info` remain readable but can no longer be set through NanaSQLite.

#### Bug Fixes

- **QUAL-01: Fixed missing `lock_timeout` forwarding in `AsyncNanaSQLite`** (`async_core.py`)
  - `AsyncNanaSQLite(..., lock_timeout=...)` did not forward the value to the internal `NanaSQLite` instance, effectively disabling lock acquisition timeouts for the async API.
  - Added regression coverage confirming that sub-tables created by `AsyncNanaSQLite.table()` inherit the parent's `lock_timeout`.

#### Performance Improvements

- **PERF-01: Faster cached hot paths for `AsyncNanaSQLite.aget()` / `acontains()`** (`async_core.py`)
  - In the default unbounded cache mode, cached keys and known-absent keys now return without an executor round-trip. Cache misses, LRU/TTL modes, and hook-backed reads continue to delegate to the synchronous DB path.
  - Added async benchmark cases for cached reads and known-absent reads.

#### Documentation

- Documented `lock_timeout` in the async API references and guides.

### [1.5.5] - 2026-04-30

#### Security Remediation

- **F-002: Resolved State Inconsistency in UniqueHook** (`core.py`, `hooks.py`, `protocols.py`)
  - Fixed a race where in-memory indices were updated even if the database write failed. Introduced `on_write_success` and `on_delete_success` callbacks to the `NanaHook` protocol to ensure indices are only updated after successful DB commitment.
- **F-003: Hardened SQL Injection Protection for ORDER BY / GROUP BY** (`core.py`)
  - Implemented strict whitelist validation (allowing only alphanumeric, underscores, dots, commas, and spaces) for clauses where parameter binding is not supported by SQLite.
- **F-004: Prevented Information Exposure in Dead Letter Queue (DLQ)** (`v2_engine.py`)
  - Verified and hardened logging to ensure sensitive payloads are not leaked in error logs during background flush failures. Added security warnings to DLQ-related documentation.
- **F-005: Fixed Race Condition in ExpiringDict (TTL Cache)** (`utils.py`)
  - Resolved a race where a key refreshed during the eviction process could be erroneously purged. Implemented a **Compare-and-Delete (CAS)** pattern that verifies the expiry timestamp before performing deletion.

#### Documentation Improvements

- **Clarified F-001 (atexit) Limitations** (`README.md`, `v2_architecture.md`)
  - Documented the risk of data loss during forced process termination (`SIGKILL`) in v2 mode. Recommended `flush(wait=True)` or `immediate` mode for mission-critical data.

---

### [1.5.4] - 2026-04-19

#### Bug Fixes

- **BUG-01 (pop hook lock): Move `before_delete` hook call inside lock in `pop()`** (`core.py`)
  - In non-v2 mode, `before_delete` hooks in `pop()` were called outside the lock, breaking consistency with the SEC-05 fix applied to `__delitem__`. The hook call and the DB delete now run atomically under `_acquire_lock()`. `self._lock` is a `threading.RLock`, so reentrant calls from hooks do not deadlock.
  - If a hook raises, the DB deletion is skipped and the key is retained.

- **BUG-02 (batch_update hook result): Always apply hook-returned values in `batch_update()`** (`core.py`)
  - The non-coerce branch of `batch_update()` silently discarded the return value of `before_write` hooks, causing transforming hooks (e.g. `PydanticHook`, custom hooks) to work through `__setitem__` but be silently ignored in `batch_update()`.
  - Removed the `if self._coerce:` two-branch structure in favour of a unified copy-on-write pattern that always applies hook transformations. A new dict is only allocated when at least one hook changes a value. `ValidkitHook` internally controls whether to transform based on its own `coerce` setting, preserving backward compatibility.

- **BUG-03 (batch_delete hook lock): Move `before_delete` hook call inside lock in `batch_delete()`** (`core.py`)
  - In non-v2 mode, `before_delete` hooks in `batch_delete()` were called outside the lock, inconsistent with the fixed `__delitem__`. Hooks now run inside the lock in non-v2 mode; v2 mode continues to run hooks outside the lock (consistent with `__delitem__` v2 path).

#### Security Fixes

- **SEC-05: Fixed TOCTOU race condition in `UniqueHook`** (`core.py`, `hooks.py`)
  - `before_write` hooks in `__setitem__` and `before_delete` hooks in `__delitem__` were called outside the `_acquire_lock()` context, allowing a race window where two concurrent threads could both pass the uniqueness check and write duplicate values, or a pre-delete consistency check could be violated by a concurrent operation.
  - In non-v2 mode, both the `before_write` and `before_delete` invocations are now inside the `_acquire_lock()` block, making the hook check and the DB write/delete atomic. Since `self._lock` is a `threading.RLock`, reentrant calls from hooks (e.g., `db.items()`) do not deadlock.
  - Updated `UniqueHook` docstring: removed the old `WARNING` and described the fix (SEC-03 → SEC-05).
  - v2 mode is unaffected (asynchronous flush architecture); use SQLite UNIQUE constraints for strict uniqueness in v2 mode.

#### Security Enhancement

- **SEC-06 opt-in: `google-re2` ReDoS protection** (`compat.py`, `hooks.py`, `pyproject.toml`)
  - Installing `pip install nanasqlite[re2]` enables the RE2 engine for all regex compilation and matching in `BaseHook`. RE2 guarantees linear-time execution for any input, making ReDoS attacks impossible.
  - A `logging.debug` message is emitted at import time when RE2 is active (`nanasqlite.compat` logger).
  - Without RE2, the existing dangerous-pattern blacklist validation continues to function.
  - Added `re2 = ["google-re2>=1.1"]` optional dependency to `pyproject.toml` and included it in `all`.
  - Added `google-re2>=1.1` to `dev` extras so that CI tests run with the real RE2 engine.
  - Updated error message in `_validate_regex_pattern` to suggest `pip install nanasqlite[re2]`.
  - **Added `re_fallback` parameter to `BaseHook`**: controls fallback behaviour when RE2 rejects a pattern (e.g. backreferences `(\w)\1`, lookarounds `(?=...)`).
    - `re_fallback=False` (default): propagates `re2.Error` unchanged; ReDoS protection is fully maintained.
    - `re_fallback=True`: emits `warnings.warn` and falls back to the standard `re` engine; ReDoS protection is disabled for that pattern.

#### Performance Improvements (accelerated)

- **PERF-01: `UniqueHook` — opt-in inverse index (`use_index=True`)** (`hooks.py`)
  - The default `before_write` performed an O(N) full scan via `db.items()` on every write, becoming a severe bottleneck for large tables.
  - Pass `use_index=True` to enable a lazy-built inverse index (`{field_value → key}`): the index is constructed once on the first write (O(N)) and subsequent uniqueness checks are O(1).
  - The index is kept up-to-date automatically through `before_write` and `before_delete` callbacks. Call `hook.invalidate_index()` after any out-of-lifecycle DB modifications (e.g. `db.execute()`).
  - Backward-compatible: `use_index=False` (default) preserves the original O(N) behaviour.

- **PERF-02: `BaseHook.__init__` — skip recompilation for already-compiled `Pattern`** (`hooks.py`)
  - In non-RE2 mode, passing an already-compiled `re.Pattern` object no longer triggers `re.compile()` again. The compiled `Pattern` object is used directly, reducing hook initialization overhead.
  - The `_validate_regex_pattern` check on `pattern.pattern` is **still executed** for security (ensuring compiled patterns cannot bypass the dangerous-pattern blacklist).
  - Safety is preserved while reducing unnecessary recompilation overhead.

#### Security Enhancement (accelerated)

- **SEC-01: Document DLQ payload exposure risk** (`v2_engine.py`)
  - DLQ entries contain serialised KVS values (`op["value"]`); for unencrypted databases, `get_dlq()` exposes plaintext data to any consumer of the returned list.
  - Added a **SEC-01** security notice to `DLQEntry`, `_add_to_dlq()`, and `get_dlq()` docstrings, advising callers to log only `error_msg`/`timestamp` in production and to handle `item` in a trusted context only.

#### Code Quality (accelerated)

- **QUAL-01: `compat.py` — proper type annotation for `re2_module`** (`compat.py`)
  - Changed `re2_module = None  # type: ignore[assignment]` to `re2_module: types.ModuleType | None = None`, eliminating the `type: ignore` escape and allowing mypy to track the type at all usage sites.

- **QUAL-02: `v2_engine.py` — introduce `DLQEntry` dataclass** (`v2_engine.py`)
  - Replaced the untyped `list[tuple[str, Any, float]]` DLQ storage with `list[DLQEntry]`, where `DLQEntry` is a typed `@dataclass` with fields `error_msg`, `item`, and `timestamp`. `get_dlq()` still returns `list[dict]` for backward compatibility.

#### Code Quality

- **QUAL-10: `compat.py` — replace `validkit_validate = None` with a stub function** (`compat.py`)
  - When `validkit-py` is not installed, `validkit_validate = None` caused a confusing `TypeError: 'NoneType' object is not callable`. Changed to a stub that raises `ImportError` with a clear installation message.


---

### [1.5.3rc3] - 2026-04-07

#### Performance Improvements

- **PERF-21: `execute_many()` — Python loop replaced with `cursor.executemany()`** (`core.py`)
  - `execute_many()` was iterating `parameters_list` with a `for` loop calling `cursor.execute()` per item. Switching to APSW's built-in `cursor.executemany()` eliminates per-parameter Python call overhead. ~15% improvement for `test_execute_many` and `test_import_from_dict_list`.

- **PERF-22: `batch_delete()` — skip pre-check loop when no hooks are registered** (`core.py`)
  - `batch_delete()` iterated all keys calling `_ensure_cached()` before deletion. Its only purpose was firing `before_delete` hooks. When `_has_hooks` is `False` (the default), this loop is now skipped entirely, saving O(n) function-call overhead per batch.

- **PERF-23: `batch_update()` — serialize outside lock, `dict.update()`, `_absent_keys` guard** (`core.py`)
  - Serialization (`_serialize()`) is pure Python/JSON work that does not touch the SQLite connection; moved it outside the lock (consistent with `__setitem__`).
  - Unbounded-mode cache update changed from a per-key assignment loop to `dict.update()`, which is ~6× faster (C-level implementation).
  - `_absent_keys.discard()` per-key calls replaced with `if self._absent_keys: self._absent_keys.difference_update(mapping.keys())`, eliminating all hash operations when the set is empty (the common write-heavy case).
  - Same improvements applied to the v2 path.
  - ~9% overall improvement for `test_batch_write_100`.

- **PERF-24: `batch_update_partial()` — `dict.update()` + `_absent_keys` guard** (`core.py`)
  - Same optimizations as PERF-23 applied to both v1 and v2 paths of `batch_update_partial()`.

- **PERF-25: `batch_delete()` — per-key `_absent_keys.add()` → `_absent_keys.update(keys)`** (`core.py`)
  - After deletion, all absent keys are now added to `_absent_keys` with a single `update(keys)` call instead of individual `add(key)` calls in a loop, reducing hash-computation overhead.
  - Same change applied to the v2 path.

- **PERF-26: `begin_transaction()` / `commit()` / `rollback()` — bypass `execute()` overhead** (`core.py`)
  - These methods previously called `self.execute("BEGIN IMMEDIATE")` etc., routing through the full `execute()` dispatch (v2-mode check, `strip().upper()`, duplicate `_check_connection()` call). They now call `self._connection.execute()` directly under the acquired lock, saving several redundant operations per transaction. Improvement observed in `test_context_manager_transaction`, `test_begin_commit`, and `test_begin_rollback`.

- **PERF-29: `_serialize()` — early return for no-encryption case** (`core.py`)
  - A `_no_encrypt: bool` flag is pre-computed in `__init__` (same pattern as PERF-20's `_has_hooks`). When encryption is disabled (the default), `_serialize()` now returns immediately after JSON encoding without evaluating the `if self._fernet:` and `if self._aead:` attribute-lookup branches. Small but consistent improvement across all write paths.

---

### [1.5.3rc2] - 2026-04-07

#### Bug Fixes

- **[Medium] BUG-01: `setdefault()` returns wrong value when `before_write` hook transforms the default** (`core.py`)
  - The PERF-18 optimisation applied `after_read` hooks to the original `default` argument rather than the potentially hook-transformed value actually stored in cache. For example, with `ValidkitHook(coerce=True)` or `PydanticHook` that transforms values on write, `setdefault("k", "hello")` would store `"HELLO"` but return `"hello"`.
  - **Fix**: When `_has_hooks` is True, the new code reads the stored (potentially transformed) value from `_data`/cache after the write and applies `after_read` hooks to that. When `_has_hooks` is False no hooks can transform values, so returning `default` directly (the PERF-18 fast path) remains valid.
  - POC: `etc/poc/poc_bug01_setdefault_coerce_hook.py`

#### Performance Fixes (v1.5.3rc2 benchmark regression fix)

- **[High] PERF-14: try/except fast path for `__getitem__` in Unbounded mode** (`core.py`)
  - The cache-hit hot path used `.get(key, _NOT_FOUND)` plus a sentinel identity check. Direct dict access `d[key]` via `try/except KeyError` eliminates sentinel creation, keyword-argument processing, and the identity compare — approximately **1.9x** faster for the common cache-hit case. Applied to `_ensure_cached()`, `__getitem__`, and `get()`. Measured **-15%** improvement on `test_single_read_cached`.

- **[High] PERF-15: try/except fast path for `get()` in Unbounded mode** (`core.py`)
  - Same optimisation as PERF-14 applied to `get()`. Measured **-11.6%** improvement on `test_read_encryption[fernet]`.

- **[High] PERF-16: try/except fast path for `__contains__` in Unbounded mode** (`core.py`)
  - Same optimisation as PERF-14 applied to `__contains__`.

- **[Medium] PERF-17: Guard empty `_absent_keys.discard()` in `_update_cache()`** (`core.py`)
  - Since v1.5.2's `_absent_keys` introduction, `_update_cache()` called `self._absent_keys.discard(key)` on every write — even when the set was empty (common in write-heavy workloads). Added an `if self._absent_keys:` guard so the hash computation is skipped when unnecessary.

- **[Medium] PERF-18: Eliminate redundant `self[key]` round-trip in `setdefault()`** (`core.py`)
  - After writing a new default, `setdefault()` re-read the value via `self[key]` (a full `__getitem__` call). Since the value is already known, it is now returned directly. Also switched Unbounded mode to use `_data[key]` instead of the polymorphic `_cache.get()`.

- **[Medium] PERF-19: Direct `_data` access in `pop()` for Unbounded mode** (`core.py`)
  - `pop()` retrieved the value via `self._cache.get(key)`. In Unbounded mode `_data` holds the real value; using `self._data[key]` avoids the polymorphic method dispatch (and `move_to_end()` overhead in LRU mode).

- **[Medium] PERF-20: Pre-computed `_has_hooks` flag to speed up all hot paths** (`core.py`)
  - All hot paths (`__getitem__`, `__setitem__`, `__delitem__`, `get()`, `get_fresh()`, `batch_get()`, `pop()`, `setdefault()`, `batch_update_partial()`, `batch_delete()`) were calling `if self._hooks:` which triggers `list.__len__` on every operation. A `self._has_hooks: bool` flag is now pre-computed at `__init__` time and kept in sync by `add_hook()`.

#### Tests

- Extended `tests/test_v153_perf_fixes.py` to cover PERF-14 through PERF-20 correctness and BUG-01 regression tests.

### [1.5.3rc1] - 2026-04-07

#### Performance Fixes (v1.5.3 pre-release audit)

- **[High] PERF-07: Pre-compute common SQL strings at `__init__` time** (`core.py`)
  - Hot paths (`__setitem__`, `__delitem__`, `__contains__`, `__len__`, `_write_to_db`, `_read_from_db`, `_delete_from_db`, `load_all`, `batch_update`, `batch_delete`) were re-building the same SQL strings (containing the quoted table name) via f-strings on every call. Six SQL template strings are now pre-computed at instance creation time and referenced directly on the hot paths.
  - **Impact**: Eliminates string-building overhead on every KV operation. Improves `test_single_write` / `test_execute_raw` / `test_sql_insert_single`.

- **[Medium] PERF-08: Skip MISSING sentinel filter in `to_dict()` / `copy()` for Unbounded mode** (`core.py`)
  - In Unbounded mode `_data` never holds the MISSING sentinel, so the per-element `if v is not MISSING` predicate in the dict comprehension was unnecessary overhead. Unbounded mode now returns `dict(self._data)` directly; LRU/TTL mode still applies the filter.
  - **Impact**: Reduces overhead for `test_to_dict_1000` / `test_copy`.

- **[Medium] PERF-09: Eliminate double LRU cache lookup in `__getitem__`** (`core.py`)
  - In LRU/TTL mode, `__getitem__` called `_ensure_cached()` (which internally calls `self._cache.get()`, invoking `move_to_end()`) and then called `self._cache.get()` a second time to retrieve the value — two `move_to_end()` calls for a single cache hit. Restructured to check `_data` membership first and call `self._cache.get()` exactly once for the cache-hit path.
  - **Impact**: Removes redundant `move_to_end()` on LRU cache hits. Improves `test_cache_hit[lru]` / `test_cache_hit[ttl]`.

- **[Medium] PERF-10: Pre-compiled regex and early skip for `_validate_expression()`** (`core.py`)
  - `_validate_expression()` ran four separate `re.search()` calls with individual pattern strings on every invocation. Combined into a single module-level pre-compiled regex `_DANGEROUS_SQL_RE`. Also added an early return when the expression contains no `(`, skipping the expensive `sanitize_sql_for_function_scan()` + `re.findall()` that is only needed when function calls are present.
  - **Impact**: Reduces regex overhead for typical parameterised WHERE clauses. Improves `test_sql_update_single` / `test_exists_check` / `test_execute_raw`.

- **[Medium] PERF-11: Lock-free fast-path in `ExpiringDict._check_expiry()`** (`utils.py`)
  - `_check_expiry()` always acquired `threading.RLock` even for keys that were clearly not expired. Under CPython's GIL, individual `dict.get()` is atomic, so an optimistic lock-free pre-check against `_exptimes` is safe. When the expiry time has not been reached the method now returns `False` immediately without touching the lock.
  - **Impact**: Reduces lock-acquire overhead on TTL cache hit path. Improves `test_cache_hit[ttl]` / `test_ttl_expiry_check`.

#### New Benchmark Tests

- Added `test_cache_hit[lru]` / `test_cache_hit[ttl]` to `tests/test_benchmark.py` to measure the cache hit overhead for a single key with repeated reads.

#### Tests

- Added `tests/test_v153_perf_fixes.py` covering:
  - PERF-07: Presence and correctness of `_sql_kv_*` pre-computed attributes
  - PERF-08: `to_dict()` / `copy()` returns no MISSING sentinels in both Unbounded and LRU modes
  - PERF-09: LRU / TTL `__getitem__` returns correct values on cache hit / miss / MISSING sentinel
  - PERF-10: Simple WHERE clauses, function-bearing WHERE clauses, and dangerous patterns all handled correctly
  - PERF-11: `ExpiringDict._check_expiry()` behaves correctly before and after expiry
- Added `TestPerf12GetDoubleLookup` / `TestPerf13ValuesItemsFilter` to `tests/test_audit_poc.py`:
  - PERF-12: LRU / TTL `get()` returns correct values on cache hit / known-absent / miss
  - PERF-13: `values()` / `items()` contains no MISSING sentinels in both Unbounded and LRU modes

- **[High] PERF-12: Eliminate double cache lookup in `get()` for LRU/TTL mode** (`core.py`) *(found by v1.5.3 audit)*
  - When PERF-09 fixed `__getitem__`, the same double-lookup issue remained in `get()`. The `get()` method called `_ensure_cached()` (which calls `cache.get()` → `move_to_end()` internally) and then called `cache.get()` again to retrieve the value. Applied the same `_data` membership check + single `cache.get()` pattern as PERF-09.
  - **Impact**: Eliminates redundant `move_to_end()` in `get()` for LRU/TTL cache hits. Further improves `test_cache_hit[lru]` / `test_cache_hit[ttl]`.

- **[Medium] PERF-13: Skip MISSING sentinel filter in `values()` / `items()` for Unbounded mode** (`core.py`) *(found by v1.5.3 audit)*
  - When PERF-08 optimised `to_dict()`, the same optimisation was not applied to `values()` and `items()`. Unbounded mode now returns `list(_data.values())` / `list(_data.items())` directly without the per-element `if v is not MISSING` predicate.
  - **Impact**: Reduces per-element overhead in `values()` and `items()` for Unbounded mode.

- **Note (QUAL-01)**: In non-strict mode, `_validate_expression()` now emits a single `UserWarning` even when multiple dangerous patterns match (e.g., `; DROP TABLE`). Previously, one warning was emitted per matching pattern. In strict mode (exception-raising), behaviour is unchanged. Code that relies on the count of `UserWarning`s emitted for a single expression should be updated.

### [1.5.2] - 2026-04-06

#### Performance Fixes (Follow-up for regression since v1.5.0dev1)

- **[High] PERF-06: Fast-path optimization for Unbounded cache reads** (`core.py`)
  - In Unbounded mode, read-heavy paths (`__getitem__`, `get`, `__contains__`, `_ensure_cached`) still had metadata checks before looking at `_data`, adding avoidable membership checks even for positive cache hits.
  - Changes:
    1. Prioritize `_data` lookup as the primary fast-path for positive cache hits
    2. Use `_absent_keys` only for known-absent early return
    3. Apply the same fast-path pattern in `__getitem__` / `get` to reduce unnecessary `_ensure_cached()` calls
  - **Impact**: Reduces overhead on cached read / contains hot paths while preserving existing public behavior.

#### Breaking Change (approved)

- In Unbounded mode, internal mixed-state metadata was split from `_cached_keys` to `_absent_keys` (known-absent only).
  - No public API change, but code depending on internal `_cached_keys` semantics is not compatible.
  - Migration: use public APIs (`in`, `get`, `is_cached`) instead of internal metadata fields.

#### Tests

- Added `tests/test_v152_perf_fastpath.py` to verify:
  - `_data`-first fast-path behavior in Unbounded mode
  - Preserved negative-cache semantics for known-absent keys

#### Audit (`etc/audit/audit_prompt.md` aligned)

- Performed focused audit checks (Phase 1-6 perspective) on the changed scope:
  - No backward-incompatible API change
  - No new security issue introduced
  - Negative-cache semantics preserved

### [1.5.1] - 2026-04-05

#### Security Fixes (v1.5.1 Pre-Release Audit)

- **[Medium] SEC-01: Apply `_validate_expression()` to `exists()` WHERE clause** (`core.py`)
  - `query()` / `count()` / `query_with_pagination()` all validate the WHERE clause through `_validate_expression()`, enforcing `forbidden_sql_functions` and `strict_sql_validation` policies. `exists()` skipped this validation, allowing a forbidden function to be used in its WHERE clause while being rejected by all other query methods — an inconsistency that undermined application-level SQL policy enforcement. Fixed by adding `_validate_expression(where, context="where")` to `exists()`.

- **[Medium] SEC-02: Apply `_validate_expression()` to `sql_update()` / `sql_delete()` WHERE clause** (`core.py`)
  - Same as SEC-01: `sql_update()` and `sql_delete()` did not validate their WHERE clause, so `strict_sql_validation` / `forbidden_sql_functions` settings had no effect on these methods. Fixed with `_validate_expression(where, context="where")` in both methods.

#### Bug Fixes (v1.5.1 Pre-Release Audit)

- **[High] BUG-01: Fix `pop()` bypassing v2 engine staging buffer** (`core.py`)
  - In v2 mode, `pop()` called `_delete_from_db()` directly instead of routing through `v2_engine.kvs_delete()`. If the key had a pending SET in the staging buffer (not yet flushed), the direct DB DELETE was a no-op (key not in DB yet), but the staging SET was left intact. On the next `flush()`, the SET was applied to the DB, resurrecting the deleted key. Fixed by routing v2-mode `pop()` through `v2_engine.kvs_delete()`, matching `__delitem__`.

- **[Medium] BUG-02: Fix `batch_get()` ignoring `_cached_keys` "known absent" status** (`core.py`)
  - After `__delitem__`, the key is recorded as "known absent" in `_cached_keys` but removed from `_data`. `get()` (via `_ensure_cached`) correctly honours this and returns the default. `batch_get()` only checked `_data`, so a cache miss caused it to fall through to a DB query — in v2 non-immediate mode, the pending delete may not yet be in DB, so `batch_get()` would return the stale old value while `get()` returned absent. Fixed by checking `_cached_keys` in `batch_get()`'s cache-miss path.

- **[Low] BUG-03: Fix `to_dict()` returning `MISSING` sentinel in LRU/TTL mode** (`core.py`)
  - In LRU/TTL cache mode, lookups for non-existent keys write the `MISSING` sentinel into the cache as a negative entry. `to_dict()` returned `dict(self._data)` which included these sentinel values, unlike `items()` which correctly filtered them. Fixed by using a dict comprehension with `if v is not MISSING`.

#### Performance Improvements (v1.5.1 Pre-Release Audit)

- **[Low] PERF-05: Pre-compute `_SAFE_SQL_CHARS` as a module-level `frozenset`** (`sql_utils.py`)
  - `fast_validate_sql_chars()` re-created a `set(...)` object on every call. Because this function is called on every `_validate_expression()` invocation (hot path for all query methods), building the same immutable set repeatedly wasted ~200–300 ns per call. Moved to a module-level `frozenset` constant `_SAFE_SQL_CHARS` computed once at import time.

#### Performance Fixes (Regression since v1.5.0dev1)

Fixed performance regressions observed in RPI benchmarks that appeared starting from v1.5.0dev1.

- **[Critical] PERF-01: Remove hook hot-path overhead** (`core.py`)
  - All read/write operations (`__getitem__`, `__setitem__`, `__delitem__`, `get`, `batch_get`, `setdefault`, `pop`, `batch_update_partial`, `batch_delete`) were calling `getattr(self, "_hooks", [])` on every invocation, causing measurable overhead even when no hooks are registered. Changed to direct `self._hooks` access (always initialized) with an `if self._hooks:` early-exit guard.
  - **Impact**: ~30% throughput improvement for cached reads (RPI: ~1.74M → ~2.3M ops/sec equivalent).

- **[Critical] PERF-02: Eliminate shared-lock contention in v2 mode** (`core.py`)
  - In the v2-mode paths of `__setitem__`, `__delitem__`, `batch_update`, and `batch_delete`, the in-memory cache update (`_data[key] = value`, etc.) was being wrapped in the same lock used by the background flush thread for database transactions. On slow CPUs (Raspberry Pi and similar ARM devices) this caused severe throughput degradation because the main thread and background flush thread constantly competed for the same lock.
  - In v2 mode, in-memory-only updates are atomic under Python's GIL, and the background flush thread never accesses `_data` or `_cached_keys` directly, so no explicit lock is required for these operations.
  - **Impact**: ~3.7× throughput improvement for v2 immediate-mode writes (RPI: ~169 → ~600+ calls/sec equivalent).

- **[Medium] PERF-03: Pre-compute `_update_cache` dispatch flag** (`core.py`)
  - `_update_cache()` called `hasattr(self._cache, "_max_size")` on every invocation, adding unnecessary overhead on the write hot path. The result is now pre-computed as `_use_cache_set` during `__init__`, eliminating the `hasattr()` call entirely.
  - **Impact**: ~2-3% write throughput improvement.

- **[Medium] PERF-04: Replace `@contextmanager` with direct RLock return in `_acquire_lock()`** (`core.py`)
  - `_acquire_lock()` used a `@contextmanager` generator, incurring `contextlib` overhead (object allocation, `next()` calls) on every lock acquisition. For the common case (no timeout), the method now returns `self._lock` (a `threading.RLock`) directly — `RLock` is itself a context manager with highly-optimised C-level `__enter__`/`__exit__`. When `lock_timeout` is set, a lightweight `_TimedLockContext` helper is returned instead.
  - **Impact**: ~7% write throughput improvement for non-v2 paths.

### [1.5.0] - 2026-04-04

#### Security Fixes (v1.5.0 Pre-Release Audit)

- **[Critical] SEC-03**: Documented and added warnings for the TOCTOU (Time-of-check/Time-of-use) race condition in `UniqueHook`. The uniqueness check occurs outside the database write transaction, meaning multiple threads can bypass the constraint in concurrent environments. Class docstring now clearly warns against this and recommends using SQLite native `UNIQUE` constraints or application-level exclusive locks.
- **[Critical] SEC-04**: Similarly documented and added warnings for the TOCTOU race condition in `ForeignKeyHook`, where a referenced key can be deleted between the constraint check and the write operation. Class docstring recommends `PRAGMA foreign_keys=ON` for strict referential integrity.
- **[High] SEC-05**: Fixed a ReDoS (Regular Expression Denial of Service) vulnerability in `BaseHook`'s `key_pattern` regex parameter. Malicious regex patterns could cause excessive CPU load. Pattern validation is now enforced at construction time.
- **[High] SEC-06**: Fixed information leakage in hook constraint violation error messages that exposed field names and values. Error messages are now generic, with detailed information logged server-side only.

#### Bug Fixes (v1.5.0 Pre-Release Audit)

- **[Critical] BUG-05**: Fixed `PydanticHook` silently converting all exceptions to `ValidationError`. System-level errors such as `ConnectionError` and `MemoryError` are now properly re-raised.
- **[High] BUG-06**: Fixed unnecessary dictionary copying in hook processing when no values were actually changed. Introduced change detection to allocate new dicts only when values are actually modified (improves memory efficiency in batch operations).

#### Code Quality Fixes (PR Review Follow-up)

- **[Low] BANDIT-B110**: Replaced empty `try/except/pass` around `atexit.unregister` in `v2_engine.py` with `contextlib.suppress(Exception)` to resolve the Bandit B110 warning.
- **[Low] POC Cleanup**: Fixed all CodeQL and Bandit warnings raised in POC scripts (unused imports, unused variables, bare `except`, and hard-coded ReDoS pattern literals). Removed duplicate `import sqlite3` in test file.

#### Packaging and IDE Support Improvements

- **[High] PEP 561 Compliance and Autocompletion Fix**:
  - Refactored `tool.setuptools` in `pyproject.toml` to use standard `src-layout` auto-discovery. Fixed the issue where IntelliSense/autocompletion failed for the PyPI distribution.
  - Enabled `include-package-data = true` and added `MANIFEST.in` to ensure the `py.typed` file is correctly bundled in both wheel (.whl) and source distributions (sdist).
  - This enables full autocompletion support for `NanaSQLite`, `PydanticHook`, and other exports in major IDEs like VS Code (Pylance) and PyCharm out of the box.

#### Improvements from Release Audit

- **[Critical] BUG-01**: Fixed a bug where `batch_update`, `batch_update_partial`, and `batch_delete` methods bypassed V2 mode and performed direct database writes. Routed these operations through the V2 engine's staging buffer to ensure data integrity and FIFO order.
- **[Critical] BUG-02**: Resolved "Ghost Re-inserts" in `clear()` and `load_all()` methods, where database operations executed before the V2 engine's background `flush()` completed. Introduced synchronous waiting via `flush(wait=True)`.
- **[High] QUAL-01**: Refactored `AsyncNanaSQLite.add_hook()` implementation to harden hook registration logic before and after base database initialization, improving stability in asynchronous environments.
- **[Non-Breaking] API Extension**: Added a `wait` parameter to `flush()` (sync) and `aflush()` (async) methods, allowing for synchronous waiting of background worker completion.
- **[High] Full Restoration of Python 3.9 Compatibility**:
  - Added `from __future__ import annotations` to all source files, allowing Python 3.10+ `|` (Union) operators in type hints to function correctly on Python 3.9.
  - Introduced an `EllipsisType` compatibility layer in `compat.py` to ensure stable `mypy` static analysis and runtime type validation on Python 3.9.
  - Updated `pyproject.toml` to target `mypy` for Python 3.9, guaranteeing continuous compatibility.

#### New Features: Ultimate Hooks (General-purpose Hook & Constraint Architecture)

- **Powerful Hook Mechanism**:
  - Introduced the `NanaHook` protocol, allowing interception of 3 lifecycle events: `before_write`, `after_read`, and `before_delete`.
  - Custom hooks can be easily authored to implement data validation, custom encryption, logging, or integrations with external systems.
- **Built-in Standard Constraints**:
  - `CheckHook`: Provides function-based validation similar to SQLite's `CHECK` constraint.
  - `UniqueHook`: Ensures uniqueness of values for a specified key or nested field (TOCTOU warning applies, see SEC-03).
  - `ForeignKeyHook`: Grants referential integrity against keys in other `NanaSQLite` tables (TOCTOU warning applies, see SEC-04).
- **Transparent External Library Integrations**:
  - `ValidkitHook`: Maintains 100% backward compatibility with the legacy `validator` parameter, providing high-performance validation via `validkit-py`.
  - `PydanticHook`: Allows direct registration of `Pydantic` models as hooks, enabling automatic serialization/deserialization and strict type validation on read/write.
- **Method Extensions**:
  - Added `NanaSQLite.add_hook()` and `AsyncNanaSQLite.add_hook()` for dynamic hook registration.

#### Architectural Enhancements & Backward Compatibility

- The legacy `validator` parameter is internally converted to a `ValidkitHook`, preserving 100% backward compatibility.
- Internal logic has been unified and hardened to ensure hooks are equally applied across all access paths, including `batch_update`, `get`, `batch_get`, `setdefault`, and `pop`.

#### Audit & Testing

- Updated pre-release audit report (`audit.md`) — documented 12 findings for v1.5.0.
- Added 5 POC scripts to `etc/poc/`.
- Added 14 POC verification tests to `tests/test_audit_poc.py`.

### [1.5.0dev2] - 2026-03-28 *(released — consolidated into v1.5.0)*

#### Packaging and IDE Support Improvements
- **[High] PEP 561 Compliance and Autocompletion Fix**:
  - Refactored `tool.setuptools` in `pyproject.toml` to use standard `src-layout` auto-discovery. Fixed the issue where IntelliSense/autocompletion failed for the PyPI distribution.
  - Enabled `include-package-data = true` and added `MANIFEST.in` to ensure the `py.typed` file is correctly bundled in both wheel (.whl) and source distributions (sdist).
  - This enables full autocompletion support for `NanaSQLite`, `PydanticHook`, and other exports in major IDEs like VS Code (Pylance) and PyCharm out of the box.

### [1.5.0dev1] - 2026-03-28

#### Improvements from Release Audit
- **[Critical] BUG-01**: Fixed a bug where `batch_update`, `batch_update_partial`, and `batch_delete` methods bypassed V2 mode and performed direct database writes. Routed these operations through the V2 engine's staging buffer to ensure data integrity and FIFO order.
- **[Critical] BUG-02**: Resolved "Ghost Re-inserts" in `clear()` and `load_all()` methods, where database operations executed before the V2 engine's background `flush()` completed. Introduced synchronous waiting via `flush(wait=True)`.
- **[High] QUAL-01**: Refactored `AsyncNanaSQLite.add_hook()` implementation to harden hook registration logic before and after base database initialization, improving stability in asynchronous environments.
- **[Non-Breaking] API Extension**: Added a `wait` parameter to `flush()` (sync) and `aflush()` (async) methods, allowing for synchronous waiting of background worker completion.
- **[High] Full Restoration of Python 3.9 Compatibility**:
  - Added `from __future__ import annotations` to all source files, allowing Python 3.10+ `|` (Union) operators in type hints to function correctly on Python 3.9.
  - Introduced an `EllipsisType` compatibility layer in `compat.py` to ensure stable `mypy` static analysis and runtime type validation on Python 3.9.
  - Updated `pyproject.toml` to target `mypy` for Python 3.9, guaranteeing continuous compatibility.

#### New Features: Ultimate Hooks (General-purpose Hook & Constraint Architecture)
- **Powerful Hook Mechanism**:
  - Introduced the `NanaHook` protocol, allowing interception of 3 lifecycle events: `before_write`, `after_read`, and `before_delete`.
  - Custom hooks can be easily authored to implement data validation, custom encryption, logging, or integrations with external systems.
- **Built-in Standard Constraints**:
  - `CheckHook`: Provides function-based validation similar to SQLite's `CHECK` constraint.
  - `UniqueHook`: Ensures uniqueness of values for a specified key (or nested field).
  - `ForeignKeyHook`: Grants referential integrity against keys in other `NanaSQLite` tables.
- **Transparent External Library Integrations**:
  - `ValidkitHook`: Maintains 100% backward compatibility with the legacy `validator` parameter, providing high-performance validation via `validkit-py`.
  - `PydanticHook`: Allows direct registration of `Pydantic` models as hooks, enabling automatic serialization/deserialization and strict type validation on read/write.
- **Method Extensions**:
  - Added `NanaSQLite.add_hook()` and `AsyncNanaSQLite.add_hook()` for dynamic hook registration.

#### Architectural Enhancements & Backward Compatibility
- The legacy `validator` parameter is internally converted to a `ValidkitHook`, preserving 100% backward compatibility.
- Internal logic has been unified and hardened to ensure hooks are equally applied across all access paths, including `batch_update`, `get`, `batch_get`, `setdefault`, and `pop`.

### [1.4.1] - 2026-03-27

#### Security Fixes
- **QUAL-07 [High]**: Added V2 engine management methods to the synchronous `NanaSQLite` class, achieving full feature parity between sync and async versions.
- **CORE [Critical]**: Hardened V2 engine consistency in `clear()`, `load_all()`, and `restore()` methods to prevent data desynchronization and "ghost writes" during state transitions.
- **SEC-01/02 [Critical]**: Introduced whitelist-based validation for `column_type` with ReDoS-safe patterns, enhancing protection against SQL injection and denial-of-service.
- **CONC-01/02 [High]**: Fixed race conditions and deadlocks in the V2 engine and `ExpiringDict` during multi-threaded execution.
- **[Critical] PERF-02**: Improved `table()` method to share the parent's `V2Engine` instance. This resolves resource leaks (thread and `atexit` handler accumulation) that caused hangs during process exit.
- **[Critical] DEADLOCK-01**: Resolved deadlocks in `V2Engine` during `StrictTask` processing that caused processes to hang during parallel execution (e.g., `pytest-xdist`). Implemented transaction isolation for task processing and reliable event release during `shutdown`.
- **[Critical] MULTI-TENANT-01**: Fixed a bug where `V2Engine` was tied to a single table name. Refactored the engine to support multi-tenancy (table-level isolation), ensuring data is not mixed when multiple table instances share the same engine.
- **[High] QUAL-08**: Enhanced `V2Engine.shutdown()` robustness with double-invocation prevention, reliable `atexit` unregistration, and safer final flush logic.
- **QUAL-05 [Medium]**: Added guards against explicit `begin_transaction()` calls in V2 mode to prevent conflicts with background flushing operations.
- **[Medium] SEC-02**: Fixed the `column_type` validation regular expression in `core.py` from a vulnerable pattern (`[\w ]*`) to a safe pattern, completely resolving the ReDoS (Regular Expression Denial of Service) vulnerability warned by SonarQube.

#### Bug Fixes
- **[High] BUG-01**: Fixed `AttributeError` in `upsert()` and `aupsert()` when passing a data dictionary as the first argument while specifying `conflict_columns`. Improved internal logic to reference the correct keys in `target_data`. (1.4.1rc1)
- **[High] QUAL-02**: Fixed a potential race condition in `AsyncNanaSQLite` initialization where multiple concurrent async tasks could trigger redundant background initializations. Introduced `asyncio.Lock` to ensure thread-safe startup.
- Resolved syntax errors and initialization issues in `AsyncNanaSQLite.table()` caused by docstring fragmentation and incomplete argument propagation. (1.4.1dev3)
- Cleaned up duplicate method definitions in `AsyncNanaSQLite` that occurred during feature application. (1.4.1dev3)

#### Critical Fixes from Deep Audit
- **[Critical] BUG-02**: Resolved a "Stale Read" inconsistency in V2 mode where reading data via `get()` or `__getitem__` immediately after a write could return outdated values. Optimized the read path to prioritize the background staging buffer.
- **[Critical] QUAL-04**: Fixed a crash in `AsyncNanaSQLite` when instantiated outside an event loop due to unsafe `asyncio.Lock()` initialization in `__init__`. Implemented lazy initialization for the lock within the event loop context.
- **[Critical] LOCK-01**: Resolved a deadlock scenario in `ExpiringDict` where the TTL expiration callback (`on_expire`) was executed while holding the DB lock, conflicting with concurrent write operations. Callbacks are now executed outside the locking scope.
- **[Critical] CONC-01**: Fixed potential `RuntimeError`, cache corruption, and TOCTOU races in multi-threaded environments (e.g., `AsyncNanaSQLite`) by moving internal cache mutations into the scope of the database lock.
- **[Critical] CONC-02**: Resolved a crash when using `table()` in V2 mode where multiple background engines sharing the same SQLite connection would attempt to start overlapping transactions. Implemented `shared_lock` propagation across parent/child V2 engines.
- **[Critical] ASYNC-01**: Implemented missing V2 management methods (`aflush`, `aget_dlq`, `aretry_dlq`, `aclear_dlq`, `aget_v2_metrics`) in `AsyncNanaSQLite`.
- **[High] QUAL-07**: Added V2 management methods to the synchronous `NanaSQLite` class, achieving full feature parity between sync and async engines.
- **[High] QUAL-05**: Added guards to forbid explicit transaction operations (`begin_transaction`, etc.) in V2 mode, preventing fatal conflicts with the engine's automated background flushing.
- **[High] QUAL-06**: Fixed a bug where `v2_enable_metrics` setting was not inherited by child instances in `AsyncNanaSQLite.table()`.
- **[Medium] SEC-01 (Hardened)**: Upgraded `create_table()` column type validation from a blacklist approach to a strict whitelist-based regular expression for enhanced security.

#### Performance Improvements
- **[Low] PERF-01**: Introduced "negative caching" for LRU and TTL cache strategies to store the result of searches for keys that do not exist in the database, reducing I/O load during repeated access. (Also discovered and fixed a breaking bug before release where internal sentinels could leak due to this feature). (1.4.1rc1)

#### Code Quality Improvements
- **[Low] QUAL-01**: Improved the `ExpiringDict` scheduler thread stop logic to ensure more robust cleanup during instance destruction or clearing. (1.4.1rc1)
- **[Low] QUAL-03**: Deduplicated magic literals (e.g., `"BEGIN IMMEDIATE"`) into module-level constants to improve maintainability.
- **[Low] CI-01**: Resolved SonarQube Cloud "Quality Gate" false positives by excluding non-source files (docs, scripts) from coverage and suppressing non-essential maintainability warnings through configuration.
- **[Low] QUAL-09**: Removed unnecessary `.keys()` calls in `utils.py` (`list(dict.keys())` → `list(dict)`) to address SonarCloud code smell warnings.
- **[Low] QUAL-10 (New Feature)**: Introduced `V2Config` dataclass to group v2-related parameters (`flush_mode`, `flush_interval`, `flush_count`, `chunk_size`, `enable_metrics`) into a single object. All existing individual parameters remain available for full backward compatibility. This addresses SonarCloud's "brain-overload" warning for the `__init__` method having too many parameters.
  ```python
  from nanasqlite import NanaSQLite, V2Config
  cfg = V2Config(flush_mode="time", flush_interval=5.0, enable_metrics=True)
  db = NanaSQLite("mydata.db", v2_mode=True, v2_config=cfg)
  ```
- **[Low] CI-02**: Added `docker rm -f` before `docker run` in `bench-rpi.yml` to resolve container name conflicts (`"Conflict. The container name is already in use"`) that occurred when a prior workflow run was cancelled.

#### New Features: Enhanced V2 Engine Usability and Observability (Opt-in)
- **Dead Letter Queue (DLQ) Visibility**:
    - Added `get_dlq()`, `retry_dlq()`, and `clear_dlq()` methods to both synchronous and asynchronous (`a*`) interfaces.
    - Allows direct inspection, manual retry, or clearing of background operation errors.
- **Metrics Collection**:
    - Introduced a `v2_enable_metrics` parameter to enable detailed engine statistics collection.
    - `get_v2_metrics()` provides metrics such as total flush count, processing time, and DLQ error counts.
- **Configuration Inheritance**:
    - Ensured that V2-specific settings like `v2_enable_metrics` are correctly propagated to child instances created via the `table()` method.

#### Documentation
- **Enhanced API Documentation Generator**: Overhauled `scripts/gen_api_docs.py` to produce modern, highly readable API references utilizing VitePress tables and custom containers.
- **Site-wide Documentation Modernization**: Standardized all manual documentation by batch-converting callouts and warnings to the VitePress native format.

### [1.4.0] - 2026-03-12

#### Security Fixes
- **[Critical] SEC-01**: Fixed SQL injection vulnerability in `create_table()` column type definitions. APSW executes all semicolon-separated statements, allowing arbitrary SQL execution through crafted column type strings. Added validation that rejects column types containing `;`, `--`, or `/*`.

#### Bug Fixes
- **[High] BUG-01**: Fixed V2Engine `_process_strict_queue()` calling `on_success` callbacks before transaction COMMIT. If a later task failed and caused a ROLLBACK, earlier callers would receive false success notifications. Callbacks are now deferred until after COMMIT succeeds.
- **[Medium] BUG-02**: Fixed `AsyncNanaSQLite.table()` child instances missing `_v2_mode`, `_cache_strategy`, `_encryption_key` and other attributes, causing `AttributeError`. All parent settings are now properly inherited.
- **[Medium] BUG-03**: Fixed v2 mode `execute()` returning empty results for SELECT/PRAGMA/EXPLAIN queries. Read queries now bypass the background queue and execute directly.

#### Code Quality Improvements
- **[Low] BUG-04**: Replaced duplicated alias extraction logic in `_shared_query_impl()` with a call to `NanaSQLite._extract_column_aliases()`.
- **[Low] QUAL-01**: Fixed `update()` method type annotation from `dict` to `dict | None`.

### [1.4.0dev2] - 2026-03-12

#### Improvements: Async API Completion
- Implemented and exposed all key methods in `AsyncNanaSQLite` as asynchronous versions (`abackup`, `arestore`, `apragma`, `aget_table_schema`, `alist_indexes`, `aalter_table_add_column`, `aupsert`, `aget_dlq`, `aretry_dlq`, etc.) to achieve full feature parity with the synchronous version.

#### Changes: Unified and Enhanced upsert() Method
- Unified the `upsert()` method signature to support both `(table_name, data_dict, conflict_columns)` and `(key, value)` patterns in a single method.
- When `v2_mode` is enabled, the `(key, value)` pattern is automatically routed to the background persistence queue.

#### Testing: Expanded Benchmark Coverage
- Increased benchmark tests from 158 to **177**.
- Added coverage for previously unmeasured operations: `backup`, `restore`, `pragma`, `DDL (alter table/index)`, `export/import`, etc.
- Significantly enhanced asynchronous benchmarks (`tests/test_async_benchmark.py`).

#### Fixes
- Fixed `get_table_schema` to accept an optional `table_name` argument (defaulting to the current table) and handle cases where the `table` property is missing.
- Resolved all project-wide `ruff` linting errors (31 items) and `mypy` type check issues.

### [1.4.0dev1] - 2026-03-12

#### New Features: v2 Architecture (Optional)
- **Non-blocking Background Persistence**:
  - Enable the v2 architecture by passing `v2_mode=True` to `NanaSQLite`.
  - All write operations (KVS updates and explicit SQL execution) are temporarily buffered in memory or queued, and then flushed to SQLite asynchronously by a background thread.
  - This eliminates disk I/O blocking on the main thread entirely, dramatically improving write latency.
  - Read latency remains zero-cost as data is still fetched directly from the in-memory cache.
  - **Flush Modes**: Customize flushing behavior using the `flush_mode` parameter (`immediate`, `count`, `time`, or `manual`).
  - **Dead Letter Queue (DLQ)**: If a background SQL execution fails, the problematic task is isolated to a DLQ, allowing the rest of the data persistence pipeline to proceed without halting the system. Use `get_dlq()` to inspect and `retry_dlq()` to re-enqueue failed tasks.
  - **Chunk Flushing**: Automatically splits large write batches (default: 1000 items) to prevent long-held database locks.
  - **Warning**: The v2 architecture is designed exclusively for SINGLE-PROCESS systems. A warning is emitted if used in multi-process environments (e.g., Gunicorn with multiple workers) as parallel background threads will cause data corruption.

#### Changes
- Added `v2_mode`, `flush_mode`, `flush_interval`, `flush_count`, and `v2_chunk_size` parameters to `NanaSQLite` and `AsyncNanaSQLite` initialization.
- Added explicit `flush()` (sync) and `aflush()` (async) methods.
- Added `get_dlq()` and `retry_dlq()` methods to `V2Engine` for DLQ management.

#### Fixes
- Fixed a race condition when accessing the Dead Letter Queue (DLQ) concurrently in the v2 engine.
- Fixed a bug where strict queue tasks were not processed if the KVS staging buffer was empty.

### [1.3.4] - 2026-03-10

#### Security Fixes

- **SEC-01 [High]**: Switched `alter_table_add_column()` `column_type` validation from blacklist to whitelist regex. Reliably blocks injection payloads like `TEXT; DROP TABLE`.
- **SEC-02 [High]**: Fixed `sanitize_sql_for_function_scan()` to preserve double-quoted SQL identifier content. `_validate_expression()` now correctly detects quoted function name bypasses like `"LOAD_EXTENSION"()`.

#### Bug Fixes

- **BUG-01 [Critical]**: Added `_check_connection()` check to `items()`. Calling on a closed instance now raises `NanaSQLiteClosedError` instead of leaking a low-level APSW exception.
- **BUG-02 [High]**: AEAD deserialization now logs a warning instead of silently falling back to plaintext JSON when receiving non-bytes values.
- **BUG-03 [High]**: Added payload length validation (≥28 bytes = 12-byte nonce + 16-byte auth tag) before AEAD decrypt. Short data now raises a clear `NanaSQLiteDatabaseError`. `InvalidTag` and other low-level crypto exceptions are also wrapped into `NanaSQLiteDatabaseError`.
- **BUG-04 [High]**: Removed redundant double `_ensure_initialized()` call in `AsyncNanaSQLite.acontains()`.
- **BUG-05 [Medium]**: Added `offset` type and non-negative validation in async `_shared_query_impl()`.
- **BUG-06 [Medium]**: Fixed `parameters: tuple = None` → `tuple | None = None` type annotations in `async_core.py` (mypy strict compliance).
- **BUG-07 [Medium]**: `ExpiringDict` scheduler now processes all expired keys per iteration instead of just one.
- **BUG-09 [Medium]**: `batch_get()` now correctly includes keys with explicit `None` values in results.
- **BUG-10 [Low]**: Reuse compiled `IDENTIFIER_PATTERN` in `_sanitize_identifier()`.
- **BUG-12 [Low]**: Fixed `NanaSQLiteDatabaseError.__init__` `original_error` type annotation to `Exception | None`.

#### Performance Improvements

- **PERF-03 [Medium]**: Extracted `_extract_column_aliases()` helper, deduplicating column-alias extraction from 3 call sites.

#### Code Quality

- **QUAL-01 [Medium]**: Fixed `_get_all_keys_from_db()` return type to `list[str]`.
- **QUAL-03 [Medium]**: Harmonized column-name quote stripping between `query()` and `query_with_pagination()`.

#### Audit & Testing

- Added pre-release audit report (`audit.md`) — 35 findings documented.
- Added 6 POC scripts in `etc/poc/`.
- Added 20 POC verification tests in `tests/test_audit_poc.py`.
- Updated `audit_prompt.md` to 6-phase workflow (audit → POC → patch → pytest → CI verification → release preparation).

### [1.3.4rc4] - 2026-03-08

#### CI Fixes

- **Least-privilege cleanup for the provenance job** (PR [#127](https://github.com/disnana/NanaSQLite/pull/127)):
  - Downgraded `contents: write` to `contents: read` in the `provenance` job; write access was only needed for `upload-assets`, which was already removed.
  - Removed the dead `upload-assets: true` option — this workflow has no tag-based trigger, so the SLSA generator would always skip it.
  - Provenance is still attached to GitHub Releases by the `release` job as before.
  - Added inline comments explaining the two expected CI annotations (`go.sum not found` warning and PyPI attestation notice) to prevent confusion.
  - Synced `CHANGELOG.md` from the latest `main` branch.

### [1.3.4rc3] - 2026-03-08

#### CI Fixes

- **Restored and hardened the SLSA3 provenance release flow** (PR [#123](https://github.com/disnana/NanaSQLite/pull/123)):
  - Added `actions: read` and `contents: read` permissions to the provenance verification job in GitHub Actions.
  - Constructed the expected provenance filename from the `provenance-name` output and now fail fast if the file is missing.
  - Updated GitHub Release asset upload to reference the exact generated provenance file instead of a wildcard, preventing release-time artifact mismatches.

### [1.3.4rc2] - 2026-03-08

#### Security Fixes

- **Implemented SQL injection protection for table names** (PR [#121](https://github.com/disnana/NanaSQLite/pull/121), [#122](https://github.com/disnana/NanaSQLite/pull/122)):
  - Table names were interpolated directly into SQL queries, making crafted names exploitable for injection.
  - Sanitized (double-quoted) table name is now cached in `self._safe_table` and used in all SQL execution paths.
  - `self._table` retains the raw name for `__repr__` and backwards compatibility.
  - Updated SECURITY.md with disclosure history and remediation details.
  - Added PoC scripts (`etc/poc/poc_sqli.py`, `etc/poc/poc_none.py`) to document the risk.

#### Bug Fixes & Code Quality

- **Applied `_NOT_FOUND` sentinel to `get_fresh()` and `__contains__`** (PR [#121](https://github.com/disnana/NanaSQLite/pull/121)):
  - `get_fresh()` previously returned `None` on a DB miss, making it impossible to distinguish from a stored `None` value.
  - Switched to the `_NOT_FOUND = object()` sentinel so DB misses and stored `None` are reliably distinguished.
  - Restored a lightweight `__contains__` implementation to reduce unnecessary DB reads.

#### CI Fixes

- **Fixed validkit-py CI test guards** (PR [#119](https://github.com/disnana/NanaSQLite/pull/119)):
  - Updated CI to install the `validation` extra so validkit-related tests are executed correctly.

#### Documentation

- **Added validkit-py validation guide** (PR [#117](https://github.com/disnana/NanaSQLite/pull/117)):
  - Added validkit-py usage and validation guides to both the English and Japanese documentation sites.
- **Reordered and classified guide lessons** (PR [#116](https://github.com/disnana/NanaSQLite/pull/116)):
  - Reorganised and categorised guide lessons in the JA/EN site documentation.
- **Fixed docs inconsistencies, broken links, and factual errors** (PR [#115](https://github.com/disnana/NanaSQLite/pull/115)):
  - Resolved inconsistencies between English and Japanese documentation, fixed broken links, corrected factual errors, and added missing documentation.

### [1.3.4rc1] - 2026-03-07

#### New Features

- **Added `batch_update_partial()` method** (sync and async):
  - New method that writes a batch in "best-effort" mode when a `validator` is set.
  - Each entry is validated individually; only entries that pass are written to the database.
  - Returns a `dict` of `{key: error_message}` for failed entries — no exception is raised.
  - When `coerce=True`, coerced values are stored for successful entries.
  - The existing `batch_update()` retains its atomic behaviour (all-or-nothing).
  - Async counterpart added as `AsyncNanaSQLite.abatch_update_partial()`.

#### Bug Fixes & Code Quality

- **Fixed mypy error in `core.py`**:
  - `_serialize()` returned `json_str` which mypy inferred as `str | None` in the `HAS_ORJSON=False` path; suppressed with `type: ignore` since `json_str` is guaranteed `str` at that point.
- **Fixed ruff violations in examples**:
  - `examples/test_examples.py`: import sort (I001), `assert False` → `raise AssertionError()` (B011), class name to CapWords (N801).
  - `examples/validkit_batch_demo.py`: import sort (I001).

#### Added Examples

- **Added `examples/validkit_batch_demo.py`**:
  - Demonstrates atomic `batch_update()` and best-effort `batch_update_partial()`.
  - Includes `coerce=True` usage with field-level `.coerce()`.
- **Extended `examples/test_examples.py`** with validkit batch operation validation:
  - Atomic rollback verification, partial write verification, coerce mode verification.

### [1.3.4b3] - 2026-03-05

#### Bug Fixes & Stability Improvements

- **Fixed test instability on Python 3.9** (`tests/test_tdd_cycle_6.py`) (PR [#113](https://github.com/disnana/NanaSQLite/pull/113)):
  - `test_ellipsis_type_is_available` checks for `types.EllipsisType` (added in Python 3.10),
    but was unconditionally asserting its presence and therefore always failed on Python 3.9.
  - Added `@pytest.mark.skipif(sys.version_info < (3, 10), ...)` so the test is skipped on
    Python 3.9 and still runs on Python 3.10+.
  - Because both `core.py` and `async_core.py` use `from __future__ import annotations`, the
    `types.EllipsisType` in their type annotations is stored as a string and is never evaluated
    at runtime, so the library itself already works correctly on Python 3.9. This was a
    test-only issue.
  - No impact on library behaviour or public API.

- **Fixed `table()` cache settings inheritance** (PR [#112](https://github.com/disnana/NanaSQLite/pull/112)):
  - Child instances created via `table()` did not inherit `cache_ttl` / `cache_persistence_ttl` from
    their parent, causing `ValueError` when the parent used a TTL cache strategy.
  - Introduced `_cache_strategy_raw`, `_cache_size_raw`, `_cache_ttl_raw`, and
    `_cache_persistence_ttl_raw` to store the original arguments; `table()` now propagates
    all cache settings correctly.

- **`AsyncNanaSQLite` now raises `ImportError` eagerly when validkit-py is missing** (PR [#112](https://github.com/disnana/NanaSQLite/pull/112)):
  - Previously the error was deferred until a write occurred. `AsyncNanaSQLite.__init__` now
    raises `ImportError` immediately when `validator` is supplied without validkit-py installed,
    aligning behaviour with the synchronous `NanaSQLite`.
  - Added `HAS_VALIDKIT` flag to `async_core.py`.

- **Exception narrowing in `core.py`**:
  - Replaced broad `except Exception:` clauses guarding optional imports (orjson / validkit-py)
    with the more specific `except ImportError:`.

- **Type annotation fixes**:
  - Added `"ttl"` to the `Literal` type of the `cache_strategy` argument in `table()`.
  - Changed the `_UNSET` sentinel type annotation to `types.EllipsisType` for improved type safety.

- **mypy configuration update** (`pyproject.toml`):
  - Bumped `python_version` from `3.9` to `3.10` so that `types.EllipsisType` is recognised
    during static type checking.

#### API Documentation Fixes (PR [#112](https://github.com/disnana/NanaSQLite/pull/112))

- Updated `NanaSQLite.table()` and `AsyncNanaSQLite.table()` API docs (English and Japanese)
  to show `validator=...` and `coerce=...` (sentinel default indicating parent-inheritance).

#### Tests & Quality Improvements (PR [#112](https://github.com/disnana/NanaSQLite/pull/112))

- **Added comprehensive test suites**:
  - `tests/test_table_inheritance_comprehensive.py`: 75 test cases covering all `table()` inheritance scenarios.
  - `tests/test_validkit_integration.py`: Integration tests for validkit-py (sync and async).
  - `tests/test_tdd_review_fixes.py`: Regression tests for review-comment fixes.
  - `tests/test_tdd_cycle_2.py` through `tests/test_tdd_cycle_10.py`: Per-cycle regression tests.
- **Improved validkit availability check**:
  - Replaced `importlib.util.find_spec` with a `try/except import` check so broken installations
    are also correctly detected.

### [1.3.4b2] - 2026-03-04

#### New Features

- **`validator` parameter (optional dependency: validkit-py)**:
  - Added `validator` parameter to `NanaSQLite.__init__` and `AsyncNanaSQLite.__init__`.
  - Accepts a validkit-py schema (plain dict or `Schema` object). When supplied, values are validated before every write.
  - Raises `NanaSQLiteValidationError` on schema violation.
  - Raises `ImportError` with an install hint when `validator` is supplied but `validkit-py` is not installed.
  - Install via `pip install nanasqlite[validation]`.
  - Exposes `HAS_VALIDKIT` flag from the `nanasqlite` package (and `core` module).

- **Per-table `validator` support in `table()`**:
  - Added `validator` parameter to `NanaSQLite.table()` and `AsyncNanaSQLite.table()`.
  - Different schemas can now be applied per sub-table.
  - When `validator` is omitted, the parent instance's schema is inherited automatically.

- **`coerce` parameter (auto-conversion option)**:
  - Added `coerce: bool = False` parameter to `NanaSQLite.__init__`, `NanaSQLite.table()`, `AsyncNanaSQLite.__init__`, and `AsyncNanaSQLite.table()`.
  - When `True`, the coerced value returned by validkit-py (e.g. `"42"` → `42`) is stored instead of the original value.
  - **Important**: Auto-conversion requires **both** `coerce=True` on `NanaSQLite` AND `.coerce()` on each field validator in the schema (e.g., `v.int().coerce()`). Without `.coerce()` on the field, values whose types don't match the schema will still raise `NanaSQLiteValidationError` even with `coerce=True`.
  - Works in conjunction with `validator`; has no effect when no validator is set.
  - When omitted in `table()`, the parent's `coerce` setting is inherited automatically.

- **`batch_update()` validation support**:
  - When a `validator` is set, `batch_update()` now validates all values before touching the database.
  - If any value fails validation, nothing is written (atomic failure guarantee).
  - When `coerce=True`, coerced values are bulk-written instead of the originals.

#### Bug Fixes

- **`table()` no longer drops the parent `validator` on child instances**:
  - In b1, child instances created via `table()` did not inherit `_validator`, so writes to
    sub-tables bypassed validation entirely.
  - The same issue was present in `AsyncNanaSQLite.table()` where `_validator` was never
    assigned to `async_sub_db`; this is now fixed.

### [1.3.4b1] - 2026-03-04

#### New Features

- **`lock_timeout` parameter** (P2-1):
  - Added `lock_timeout: float | None = None` parameter to `NanaSQLite.__init__`.
  - When set, raises `NanaSQLiteLockError` if the lock cannot be acquired within the specified seconds.
  - Default `None` preserves the existing unlimited-wait behaviour. Fully backward-compatible.
  - Introduced `_acquire_lock()` context manager internally so user-facing exclusive operations respect the timeout (some internal operations such as TTL expiry deletion continue to use blocking acquisition).

- **`backup()` / `restore()` methods** (P2-3):
  - `NanaSQLite.backup(dest_path)`: Backs up the current database to `dest_path` using APSW's SQLite online backup API.
  - `NanaSQLite.restore(src_path)`: Restores the database from a backup file, re-establishes the connection, and clears the in-memory cache. Explicitly removes WAL/SHM/journal sidecar files (`-wal`/`-shm`/`-journal`) before reopening to prevent stale WAL replay causing an inconsistent state.
  - Both are new public methods only; no backward-compatibility impact.

#### Thread Safety Improvements

- **Lock-protected child instance creation in `table()`**:
  - Wrapped child instance creation and `WeakSet` registration in `table()` with `_acquire_lock()` to prevent race conditions with `restore()`'s connection replacement, eliminating the risk of child instances referencing a closed connection.

#### Bug Fixes

- **Added `_check_connection()` to `__delitem__`**:
  - `del db[key]` on a closed connection now raises `NanaSQLiteClosedError` consistently, matching the behaviour of `__setitem__`, `pop()`, and `clear()`.

### [1.3.4b0] - 2026-03-04

#### Code Quality Improvements
- **Async pool cleanup log level fix**:
  - Changed the log level from `ERROR` to `WARNING` for `AttributeError` occurrences during read-only pool drain in `AsyncNanaSQLite.close()`.
  - Updated the comment wording from "Programming error" to "Unexpected AttributeError - log and continue cleanup for resilience" to better reflect intent.
  - Log output only; no behaviour or backward-compatibility impact.

#### Documentation & Planning
- **Added v1.3.x plan review document** (`etc/in_progress/v1.3.x_plan_review.md`):
  - Cross-referenced all `etc/` planning docs against the v1.3.x changelog to surface remaining work and set priorities.
  - Documented priorities for roadmap Phase 2 items still outstanding (lock timeout, validation foundation, backup/restore).
  - Included a draft release schedule from v1.3.4b0 through v1.4.0.
- **Updated `etc/README.md`**: Added the new review document to the `in_progress/` table.
- **Reorganised `etc/` directory** (PR [#109](https://github.com/disnana/NanaSQLite/pull/109)):
  - Replaced the flat `future_plans/` folder with three status-based subdirectories: `implemented/`, `in_progress/`, and `planned/`.
  - Verified that all v1.3.0 cache features (`ExpiringDict`, `UnboundedCache`, `TTLCache`, etc.) are fully implemented.

#### Dependency Updates (docs/site Maintenance)
- **docs/site dependency updates** (Renovate):
  - Updated `autoprefixer` from v10.4.24 to v10.4.27. ([#105](https://github.com/disnana/NanaSQLite/pull/105))
  - Updated `postcss` from v8.5.6 to v8.5.8. ([#106](https://github.com/disnana/NanaSQLite/pull/106))
  - Updated `vue` from v3.5.27 to v3.5.29. ([#107](https://github.com/disnana/NanaSQLite/pull/107))
  - Updated `tailwindcss` / `@tailwindcss/postcss` from v4.1.18 to v4.2.1. ([#108](https://github.com/disnana/NanaSQLite/pull/108))

### [1.3.4dev0] - 2026-03-02

#### CI / Development Environment
- **SLSA provenance cache restore warning — investigation and revert**:
  - Added an empty `go.sum` at the repo root to suppress the `Restore cache failed` warning emitted by the `provenance / generator` job (PR [#103](https://github.com/disnana/NanaSQLite/pull/103)).
  - Determined that the fix was ineffective: the `provenance / generator` job runs on an isolated runner that does not check out this repository, so the warning cannot be silenced by a local file. The empty `go.sum` was subsequently removed (PR [#104](https://github.com/disnana/NanaSQLite/pull/104)).

#### Other
- Bumped version to `1.3.4dev0` (development snapshot following the `1.3.3` release).

### [1.3.3] - 2026-03-02

#### Security
- **docs/site dependency vulnerability fixes**:
  - Updated/pinned rollup to a safe version (`>=4.59.0`) to address the rollup vulnerability (GHSA-mw96-cpmx-2vgc).
  - Related PRs: [#99](https://github.com/disnana/NanaSQLite/pull/99), [#102](https://github.com/disnana/NanaSQLite/pull/102)

#### CI / Development Environment
- **GitHub Actions updates**:
  - Bumped `actions/download-artifact` to v8. ([#100](https://github.com/disnana/NanaSQLite/pull/100))
  - Bumped `actions/upload-artifact` to v7. ([#101](https://github.com/disnana/NanaSQLite/pull/101))
  - Bumped `google/osv-scanner-action` (reusable / reusable-pr) to 2.3.3. ([#97](https://github.com/disnana/NanaSQLite/pull/97), [#98](https://github.com/disnana/NanaSQLite/pull/98))

#### Dependency Updates (Maintenance)
- **Release automation action update**:
  - Updated `softprops/action-gh-release` to v2. ([#96](https://github.com/disnana/NanaSQLite/pull/96))

#### Notes
- This release is primarily a maintenance update (security/CI/dependency bumps) and does not include breaking changes to the public API.

### [1.3.2] - 2026-01-17

#### Performance Optimization
- **orjson Integration Refinement**:
  - Removed unnecessary variable allocation in `_serialize()` method to improve code readability and maintainability.
  - Verified and validated that orjson JSON encoding/decoding is effectively utilized across all encryption paths (Fernet, AES-GCM, ChaCha20).
  - Expected **3-5x performance improvement** compared to standard `json` module.
  - Confirmed that async processing (`AsyncNanaSQLite`) automatically benefits from orjson via ThreadPoolExecutor.

#### Code Quality Improvements
- **Core Code Optimization**:
  - Enhanced code readability and clarified variable scope.

#### Testing & Validation
- **orjson Tests Verification**:
  - Confirmed all tests in `tests/test_json_backends.py` run correctly.
  - Verified compatibility in both orjson-available and fallback environments.
  - Confirmed automatic JSON backend switching (HAS_ORJSON flag) functions correctly.

### [1.3.1] - 2025-12-28

#### New Features: Optional Data Encryption
- **Multi-mode Encryption**: Transparent encryption using `cryptography`.
    - **AES-GCM (Default)**: Secure and fast, optimized for hardware acceleration (AES-NI).
    - **ChaCha20-Poly1305**: High software-only performance, ideal for devices without AES-NI.
    - **Fernet**: High-level API for compatibility and ease of use.
    - Added `encryption_key` and `encryption_mode` parameters to `NanaSQLite` and `AsyncNanaSQLite`.
- **Extra Installation**: `pip install nanasqlite[encryption]` to install required dependencies.

#### New Features: Flexible Cache Strategy & TTL Support (v1.3.1-alpha.0)
- **TTL (Time-To-Live) Cache**: Set expiration for cached data using `cache_strategy=CacheType.TTL, cache_ttl=seconds`.
- **Persistence TTL**: Automatically delete expired data from the SQLite database with `cache_persistence_ttl=True`.
- **FIFO-limited Unbounded Cache**: Specify `cache_size` in `UNBOUNDED` mode for FIFO (First-In-First-Out) eviction.
- **Cache Clearing API**: Added `db.clear_cache()` and async `aclear_cache()`.

#### Improvements & Fixes
- **Optimized `ExpiringDict`**: Internal utility for high-precision, low-overhead expiration management.
- **Maintained Performance**: Preserved the fast-path for the default `UNBOUNDED` mode while ensuring limits are strictly enforced when configured.
- **Enhanced Type Safety**: Fully compliant with `mypy` and `ruff` strict checks.
- **Unified Benchmarks**: Consolidated encryption and cache strategy benchmarks into `tests/test_benchmark.py` (Sync) and `tests/test_async_benchmark.py` (Async).
- **Test Coverage**: Added `tests/test_async_cache.py` to verify async cache behaviors (LRU eviction, TTL expiration).

### [1.3.0dev0] - 2025-12-27

#### New Features: Flexible Cache Strategy
- **Added `CacheType` Enum**: Choose between `UNBOUNDED` (infinite, legacy behavior) and `LRU` (eviction-based).
- **LRU Cache Implementation**: Limit memory usage with `cache_strategy=CacheType.LRU, cache_size=N`.
- **Per-Table Configuration**: Configure specific tables via `db.table("logs", cache_strategy=CacheType.LRU, cache_size=100)`.
- **Performance Option**: Install `lru-dict` C-extension via `pip install nanasqlite[speed]` for up to 2x speedup.
- **Automated Fallback**: Automatically falls back to standard library `OrderedDict` if `lru-dict` is not installed.

#### New Tests
- `tests/test_cache.py`: Comprehensive test suite for cache strategies (eviction, persistence, per-table configuration).

### [1.2.2b1] - 2025-12-27

#### Documentation & Brand Overhaul
- **Ultra-Modern Documentation Site**:
  - Built a new high-end official site using VitePress + Tailwind CSS in `docs/site`, significantly improving design and UX.
  - **Official SVG Identity**: Created an original 'Dict-Stack' symbol. Features 100% transparency, automatic dark mode support (via inverted filters), and infinite vector resolution.
  - **Truly Isolated Bilingual API Docs**: Implemented an intelligent extraction engine to parse docstrings and generate purely localized references for both Japanese and English.
- **Automation & Deployment**:
  - Introduced automated deployment via GitHub Actions (`deploy-docs.yml`).
  - Implemented smart history preservation that automatically merges previous benchmark data from `gh-pages` into the new documentation build.

#### Security & CI Improvements
- **SQL Validation Refinement**:
  - Added the `||` (concatenation) operator to the fast-validation safe set, resolving false positives in complex SQL alias queries.
- **CI/CD Stability**:
  - Strict re-sorting of imports in `core.py` and `gen_api_docs.py` to comply with the latest `ruff` linting rules.
  - Enhanced dependency management for documentation builds.

### [1.2.2a1] - 2025-12-26

#### Development Tools (Benchmarks & CI/CD)
- **Fixed Benchmark Comparison Logic**:
  - Standardized comparison to use ops/sec; higher values now correctly show as positive (🚀/✅) improvements.
  - Added absolute ops/sec difference (e.g., `+2.1M ops`) to the performance summary table.
  - **Ops/sec Accuracy**: Switched to using raw `ops` data from the benchmark tool instead of calculating from mean time (approximation). This also fixed the bug where OS details showed `(0.0)`.
  - Corrected time formatting for sub-microsecond values to explicitly use `ns` (nanoseconds).
  - Introduced status emojis (🚀, ✅, ➖, ⚠️, 🔴) for quick visual performance assessment.
- **Workflow Optimizations**:
  - `benchmark.yml`: Changed benchmarks to be informational-only to prevent CI failures caused by GitHub Actions runner performance variance (~10-60%).
  - `ci.yml`: Optimized triggers by restricting automatic `push` runs to the `main` branch. Added `workflow_dispatch` for manual runs on other branches.
  - Simplified `should-run` check logic.


### [1.2.1b2] - 2025-12-25

#### Development Tools
- **CI/CD Workflow Consolidation**:
  - Consolidated `lint.yml`, `test.yml`, `publish.yml`, and `quality-gate.yml` into a single `ci.yml`.
  - Added direct links to PyPI and GitHub Release, and detailed job statuses (Cancelled/Skipped support) in the final summary.
- **Test Environment Optimization**:
  - Refined the CI test matrix. Ubuntu runs all versions, while Windows/macOS focus on popular versions (3.11 and 3.13) to reduce execution time.
  - Added `pytest-xdist` to dev dependencies for parallel testing support.
- **Type Checking Improvements**:
  - Resolved 156 mypy errors by refining the configuration (introduced `--no-strict-optional` and fine-tuned error code controls).

#### Development Tools
- **Lint & CI Environment**:
  - Added `tox.ini` with environments for `tox -e lint` (ruff), `tox -e type` (mypy), `tox -e format`, and `tox -e fix`.
  - Added ruff configuration to `pyproject.toml` (E/W/F/I/B/UP/N/ASYNC rules, Python 3.9+ support, line-length: 120).
  - Added mypy configuration to `pyproject.toml` (using `--no-strict-optional` flag for practical type checking).
  - Added `.github/workflows/lint.yml`: PyPA/twine-style CI workflow with tox integration, FORCE_COLOR support, and summary output.
  - Added `.github/workflows/quality-gate.yml`: All-green gate with main branch detection and publish readiness check.
  - Added dev dependencies: `tox>=4.0.0`, `ruff>=0.8.0`, `mypy>=1.13.0`.
- **Code Quality Improvements**:
  - Fixed 1373 lint errors via ruff auto-fix (import ordering, unused imports removal, pyupgrade, whitespace, etc.).
  - Added B904 (raise without from) and B017 (assert raises Exception) to ignore list.
  - Adjusted mypy configuration for practical use (156 errors → 0 errors).

### [1.2.0b1] - 2025-12-24

#### Security & Robustness
- **Enhanced `ORDER BY` Parsing**:
  - Implemented a dedicated parser `_parse_order_by_clause` in `NanaSQLite` to safely handle and validate complex `ORDER BY` clauses.
  - Improved protection against SQL injection while supporting legitimate complex sorting patterns.
- **Strict Validation Fixes**:
  - Standardized error messages for dangerous patterns (`;`, `--`, `/*`) to consistently follow the `Invalid [label]: [message]` format.
  - Ensured consistent behavior between legacy and new security tests by applying a unified message format for all validation failures.

#### Refactoring
- **Code Organization**:
  - Extracted `_sanitize_sql_for_function_scan` logic to a new `nanasqlite.sql_utils` module for better maintainability.
  - Eliminated code duplication in `AsyncNanaSQLite` by consolidating `query` and `query_with_pagination` methods into a shared `_shared_query_impl` helper method (~150 lines reduced).
- **Type Safety**:
  - Added `Literal` type hints for `context` parameter to improve IDE support and type checking (PR #36).

#### Fixes & Improvements
- **Async Logging**:
  - Increased log level from DEBUG to WARNING for errors occurring during read-pool cleanup to ensure resource issues are visible.
  - Added connection context to cleanup error messages.
- **Improved Async Pool Cleanup Robustness**:
  - Enhanced `AsyncNanaSQLite.close()` method to ensure all pool connections are cleaned up even if some connections encounter errors.
  - Changed error handling to continue cleanup instead of breaking on `AttributeError`, preventing resource leaks.
- **Tests**:
  - Fixed `__eq__` method to correctly propagate `NanaSQLiteClosedError` when instances are closed (PR #44).
  - Improved exception handling specificity in security tests (PR #43).
  - Clarified comments in security tests regarding validation timing (PR #35).
  - Removed duplicate `pytest` imports and cleaned up temporary test files (`temp_test_parser.py`).

### [1.2.0a2] - 2025-12-23

- **Enhanced Async Security Features**:
  - Fixed `AsyncNanaSQLite.query` and `query_with_pagination` to correctly pass `allowed_sql_functions`, `forbidden_sql_functions`, and `override_allowed` to `_validate_expression`.
  - Added comprehensive asynchronous security tests in `tests/test_security_async_v120.py`.
- **Improved Async Connection Management**:
  - Added `_closed` flag to `AsyncNanaSQLite` to track the connection state.
  - Improved child instance invalidation: sub-instances created via `table()` are now immediately marked as closed when the parent is closed.
  - Fixed `close()` behavior to ensure that even uninitialized instances correctly transition to a closed state, raising `NanaSQLiteClosedError` on subsequent operations.

### [1.2.0a1] - 2025-12-23

- **Async Read-Only Connection Pool**:
  - Added `read_pool_size` logic to `AsyncNanaSQLite`.
  - Enables parallel execution for `query`, `query_with_pagination`, `fetch_all`, `fetch_one`.
  - Enforces `read-only` mode for pool connections for safety.
- **Bug Fixes**:
  - Fixed `apsw.ExecutionCompleteError` occurring in `query` and `query_with_pagination` when results are empty (0 rows).
  - Aligned column metadata extraction with sync implementation using `PRAGMA table_info` and manual parsing instead of relying on `cursor.description`.

### [1.2.0dev1] - 2025-12-23

#### Fixed
- **Async API Consistency**:
  - Added `a`-prefixed aliases for all methods in `AsyncNanaSQLite` (e.g., `abatch_update`, `ato_dict`).
  - Resolved "method not defined" errors in `test_async_benchmark.py`.
- **Backward Compatibility Fixes**:
  - Re-aligned SQL injection error messages to match legacy test expectations (e.g., "Invalid order_by clause").
  - Updated `test_enhancements.py` to handle `NanaSQLiteClosedError` alongside class name checks.
- **Windows Stability**:
  - Refactored `test_security_v120.py` to use `tmp_path` fixture, resolving `BusyError` and `IOError` on Windows.
- **`query`/`query_with_pagination` Bug Fix**:
  - Fixed issue where `limit=0` and `offset=0` were ignored. Changed `if limit:` to `if limit is not None:`.
  - ⚠️ **Backward Compatibility**: Previously, passing `limit=0` returned all rows. Now it correctly returns 0 rows. If you used `limit=0` to mean "no limit", change to `limit=None`.
- **Edge Case Tests Added**:
  - Created `tests/test_edge_cases_v120.py` with tests for empty `batch_*` operations and pagination boundary conditions.

### [1.2.0dev0] - 2025-12-22

#### Added
- **Security Enhancements (Phase 1)**:
  - Introduced `strict_sql_validation` flag (Exception or Warning for unauthorized functions).
  - Introduced `max_clause_length` to limit dynamic SQL length (ReDoS protection).
  - Enhanced detection for dangerous SQL patterns (`;`, `--`, `/*`) and keywords (`DROP`, `DELETE`, etc.).
- **Strict Connection Management**:
  - Introduced `NanaSQLiteClosedError`.
  - Implemented child instance tracking/invalidation when the parent instance is closed.
- **Maintenance**:
  - Created `DEVELOPMENT_GUIDE.md` (Bilingual).
  - Codified environment sync rule: `pip install -e . -U`.

### [1.1.0] - 2025-12-19

#### Added
- **Custom Exception Classes**:
  - `NanaSQLiteError` (base class)
  - `NanaSQLiteValidationError` (validation errors)
  - `NanaSQLiteDatabaseError` (database operation errors)
  - `NanaSQLiteTransactionError` (transaction-related errors)
  - `NanaSQLiteConnectionError` (connection errors)
  - `NanaSQLiteLockError` (lock errors, for future use)
  - `NanaSQLiteCacheError` (cache errors, for future use)

- **Batch Retrieval (`batch_get`)**:
  - Efficiently load multiple keys with `batch_get(keys: List[str])`
  - Async support via `AsyncNanaSQLite.abatch_get(keys)`
  - Optimizes cache by fetching multiple items in a single query
- **Enhanced Transaction Management**:
  - Transaction state tracking (`_in_transaction`, `_transaction_depth`)
  - Detection and error reporting for nested transactions
  - Added `in_transaction()` method
  - Prevention of connection closure during transactions
  - Detection of commit/rollback outside transactions

- **Async Transaction Support**:
  - `AsyncNanaSQLite.begin_transaction()`
  - `AsyncNanaSQLite.commit()`
  - `AsyncNanaSQLite.rollback()`
  - `AsyncNanaSQLite.in_transaction()`
  - `AsyncNanaSQLite.transaction()` (context manager)
  - `_AsyncTransactionContext` class implementation

- **Resource Leak Prevention**:
  - Parent instance tracks child instances with weak references
  - Notification to child instances when parent is closed
  - Prevention of orphaned child instance usage
  - Added `_check_connection()` method
  - Added `_mark_parent_closed()` method

#### Improvements
- **Enhanced Error Handling**:
  - Added error handling to `execute()` method
  - Wraps APSW exceptions with `NanaSQLiteDatabaseError`
  - Preserves original error information (`original_error` attribute)
  - Added connection state checks to each method
  - Uses `NanaSQLiteValidationError` in `_sanitize_identifier()`

- **Added connection check to `__setitem__` method**

#### Documentation
- **New Documentation**:
  - `docs/en/error_handling.md` - Error handling guide
  - `docs/en/transaction_guide.md` - Transaction guide
  - `tests/test_enhancements.py` - Tests for enhanced features (21 tests)

- **README Updates**:
  - Added transaction support section
  - Added custom exception sample code
  - Added async transaction samples

#### Tests
- **New Tests** (21 tests):
  - Custom exception class tests (5 tests)
  - Transaction feature enhancement tests (6 tests)
  - Resource management tests (3 tests)
  - Error handling tests (2 tests)
  - Transaction and exception combination tests (2 tests)
  - Async transaction tests (3 tests)

#### Fixes
- Fixed security tests to expect `NanaSQLiteValidationError`

---

### [1.1.0a3] - 2025-12-17

#### Documentation Improvements
- **Added usage notes for `table()` method**:
  - Added important usage notes section to README.md (English & Japanese)
  - Warning about creating multiple instances for the same table
  - Recommendation to use context managers
  - Best practices clarification
- **Improved docstrings**:
  - Added detailed notes to `NanaSQLite.table()` docstring
  - Added detailed notes to `AsyncNanaSQLite.table()` docstring
  - Added specific examples of deprecated and recommended patterns
- **Future improvement plans**:
  - Documented improvement proposals in `etc/future_plans/` directory
  - Duplicate instance detection warning feature (Proposal B)
  - Connection state check feature (Proposal B)
  - Shared cache mechanism (Proposal C - on hold)

#### Analysis & Investigation
- **Comprehensive investigation of table() functionality**:
  - Stress tests: All 7 tests passed
  - Edge case tests: 10 tests conducted
  - Concurrency tests: All 5 tests passed
  - **Issues found**: 2 (minor design limitations)
    1. Cache inconsistency with multiple instances for same table (addressed with documentation)
    2. Sub-instance access after close (addressed with documentation)
  - **Conclusion**: Ready for production use, no performance issues

---

### [1.1.0dev2] - 2025-12-16

#### Current Development Status
- Development version in progress
- Testing in progress (all 15 tests in `test_concurrent_table_writes.py` passing)

### [1.1.0dev1] - 2025-12-15

#### Added
- **Multi-table Support (`table()` method)**: Safely operate on multiple tables within the same database
  - Get an instance for another table with `db.table(table_name)`
  - **Shared connection and lock**: Multiple table instances share the same SQLite connection and thread lock
  - Thread-safe: Concurrent writes to different tables from multiple threads work safely
  - Memory efficient: Reuses connections to save resources
  - **Sync version**: `NanaSQLite.table(table_name)` → `NanaSQLite` instance
  - **Async version**: `await AsyncNanaSQLite.table(table_name)` → `AsyncNanaSQLite` instance
  - Cache isolation: Each table instance maintains independent in-memory cache

#### Internal Implementation Improvements
- **Enhanced thread safety**: Added `threading.RLock` to all database operations
  - Read (`_read_from_db`), write (`_write_to_db`), delete (`_delete_from_db`)
  - Query execution (`execute`, `execute_many`)
  - Transaction operations
- **Improved connection management**:
  - `_shared_connection` parameter for connection sharing
  - `_shared_lock` parameter for lock sharing
  - `_is_connection_owner` flag for connection ownership management
  - `close()` method only executed by connection owner

#### Tests
- **15 comprehensive test cases** (all passing):
  - Sync multi-table concurrent write tests (2 tables, multiple tables)
  - Async multi-table concurrent write tests (2 tables, multiple tables)
  - Stress test (1000 concurrent writes)
  - Cache isolation tests
  - Table switching tests
  - Edge case tests

#### Compatibility
- **Full backward compatibility**: No impact on existing code
- All new parameters are optional (internal use)

### [1.0.3rc7] - 2025-12-10

#### Added
- **Async Support (AsyncNanaSQLite)**: Complete async interface for async applications
  - `AsyncNanaSQLite` class: Provides async versions of all operations
  - **Dedicated ThreadPoolExecutor**: Configurable max_workers (default 5) for optimization
  - High-performance concurrent processing with `ThreadPoolExecutor`
  - Safe to use with async frameworks like FastAPI, aiohttp
  - Async dict-like interface: `await db.aget()`, `await db.aset()`, `await db.adelete()`
  - Async batch operations: `await db.batch_update()`, `await db.batch_delete()`
  - Async SQL execution: `await db.execute()`, `await db.query()`
  - Async context manager: `async with AsyncNanaSQLite(...) as db:`
  - Concurrent operations support: Multiple async operations can run concurrently
  - Automatic resource management: Thread pool auto-cleanup
- **Comprehensive test suite**: 100+ async test cases
  - Basic operations, concurrency, error handling, performance tests
  - All tests passing
- **Full backward compatibility**: Existing `NanaSQLite` class unchanged

#### Performance Improvements
- Prevents blocking in async apps, improving event loop responsiveness
- Dedicated thread pool enables highly efficient concurrent processing (configurable workers)
- Optimal performance with APSW + thread pool combination
- Tunable max_workers for high-load environments (5-50)

### [1.0.3rc6] - 2025-12-10

#### Added
- **`get_fresh(key, default=None)` method**: Read directly from DB, update cache, and return value
  - Useful for cache synchronization after direct DB changes via `execute()`
  - Uses `_read_from_db` directly to minimize overhead

### [1.0.3rc5] - 2025-12-10

#### Performance Improvements
- **`batch_update()` optimization**: 10-30% faster with `executemany`
- **`batch_delete()` optimization**: Faster bulk deletion with `executemany`
- **`__contains__()` optimization**: Lightweight EXISTS query (faster for large values)

#### IDE/Type Support Enhancements
- Added `from __future__ import annotations`
- Specific type annotations: `Dict[str, Any]`, `Set[str]`
- Clearer parameter types: `Optional[Tuple]`

#### Documentation
- Added cache consistency warning to `execute()` method
- Improved docstrings (Returns, Warning sections)

#### Bug Fixes
- Resolved Git merge conflicts (order_by regex validation)
- Fixed ReDoS vulnerability (switched to comma-split approach)

### [1.0.3rc4] - 2025-12-09

#### Added
- **22 new SQLite wrapper functions**
  - Schema management: `drop_table()`, `drop_index()`, `alter_table_add_column()`, `get_table_schema()`, `list_indexes()`
  - Data operations: `sql_insert()`, `sql_update()`, `sql_delete()`, `upsert()`, `count()`, `exists()`
  - Query extensions: `query_with_pagination()` (with offset/group_by support)
  - Utilities: `vacuum()`, `get_db_size()`, `export_table_to_dict()`, `import_from_dict_list()`, `get_last_insert_rowid()`, `pragma()`
  - Transactions: `begin_transaction()`, `commit()`, `rollback()`, `transaction()` context manager
- 35 new test cases (all passing)
- Complete backward compatibility maintained

### [1.0.3rc3] - 2025-12-09

#### Added
- **Pydantic compatibility**
  - `set_model()`, `get_model()` methods
  - Support for nested models and optional fields
- **Direct SQL execution**
  - `execute()`, `execute_many()`, `fetch_one()`, `fetch_all()` methods
  - SQL injection protection via parameter binding
- **SQLite wrapper functions**
  - `create_table()`, `create_index()`, `query()` methods
  - `table_exists()`, `list_tables()` helper functions
- 32 new test cases
- Updated English/Japanese documentation
- Async support consultation document

### [1.0.0] - 2025-12-09

#### Added
- Initial release
- Dict-like interface (`db["key"] = value`)
- Instant persistence to SQLite via APSW
- Lazy load (on-access) caching
- Bulk load (`bulk_load=True`) for startup loading
- Nested structure support (tested up to 30 levels)
- Performance optimizations (WAL, mmap, cache_size)
- Batch operations (`batch_update`, `batch_delete`)
- Context manager support
- Full dict method compatibility
- Type hints (PEP 561)
- Bilingual documentation (English/Japanese)
- GitHub Actions CI (Python 3.9-3.13, Ubuntu/Windows/macOS)
