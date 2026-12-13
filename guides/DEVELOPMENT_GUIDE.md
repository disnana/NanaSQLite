# NanaSQLite Development Guide / 開発ガイド

This guide outlines the rules and best practices for maintaining and developing NanaSQLite.
このガイドは、NanaSQLiteのメンテナンスおよび開発のためのルールとベストプラクティスをまとめたものです。

## ⚙️ Environment Maintenance / 環境維持ルール

### 1. Synchronizing the Environment / 環境の同期
Whenever you switch branches or pull new changes, **always** run the following command to ensure your local installation matches the source code:
ブランチを切り替えたり、新しい変更をプルしたときは、**必ず**以下のコマンドを実行して、ローカルのインストール状態をソースコードに同期させてください。

```bash
# Install package in editable mode with dev tools (pytest, ruff, mypy, tox, etc.)
pip install -e .[dev] -U
```

> [!IMPORTANT]
> Failure to do this may lead to `ModuleNotFoundError` or test failures because the installed version of `nanasqlite` does not reflect your local changes.
> これを怠ると、インストールされている `nanasqlite` にローカルの変更が反映されず、`ModuleNotFoundError` やテスト失敗の原因になります。

### 2. Testing Before Committing / コミット前のテスト
Always run the full test suite before pushing any changes:
変更をプロジェクトに反映する前に、必ず全テストスイートを実行してください。

Windows環境では、以下のコマンドを推奨します。
```bash
pytest tests/ -v -n 4 --ignore=tests/test_benchmark.py --ignore=tests/test_async_benchmark.py
```

Linux/macOS環境では、以下のコマンドを推奨します。
```bash
pytest tests/ -v -n auto --ignore=tests/test_benchmark.py --ignore=tests/test_async_benchmark.py
```

You can also use tox (recommended CI parity):
toxでも実行できます（CI相当の環境での実行を推奨）:

```bash
# Linting
tox -e lint

# Type checking
tox -e type

# Run tests
tox -e test
```

## 🛠️ Coding Standards / コーディング規格

### 1. Bilingual Docstrings / 日英併記のDocstring
New features and complex logic should be documented in both Japanese (primary) and English (as a supplement where possible, or via clear naming).
新機能や複雑なロジックは、日本語（主）と英語（補助、または明確な命名による補完）の両方でドキュメント化されるべきです。

### 2. Security Validation / セキュリティ検証
When adding new SQL-related methods, always use `_validate_expression` to ensure protection against SQL injection and ReDoS.
SQLに関連する新しいメソッドを追加する場合は、必ず `_validate_expression` を使用して、SQLインジェクションやReDoSに対する保護を確保してください。

## 🚀 Release Flow / リリースフロー

1. 開発ブランチで `src/nanasqlite/__init__.py` の `__version__` を変更します。`pyproject.toml` はこの値を動的に参照します。
2. 日英の README と CHANGELOG、`docs/ja`、`docs/en`、サイトのガイドを更新します。`python scripts/gen_api_docs.py` で日英の API と変更履歴を再生成し、`docs/site` で `npm install` と `npm run build` を実行します。
3. 対応 Python と各 OS の CI を確認します。`python -m build` で配布物を作り、空の仮想環境で wheel をインストールして、オプション未導入時の動作も確認します。
4. `main` の CI は PyPI にないバージョンを自動公開します。RC の検証中は開発ブランチで作業し、公開する段階でマージします。

Update `__version__` on a development branch. The build reads it dynamically. Update both languages, regenerate the API and changelog with `python scripts/gen_api_docs.py`, then run `npm install` and `npm run build` in `docs/site`. Check the CI matrix, build with `python -m build` and test the wheel without optional dependencies in a fresh environment. A successful workflow on `main` can publish a new version to PyPI, including an RC.
