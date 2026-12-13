---
layout: home

hero:
  name: "NanaSQLite"
  text: "高性能キャッシュ搭載 SQLiteベース・ディクトラッパー"
  tagline: "辞書のように値を保存し、複数のキーを同じ時点で読み取れます。"
  image:
    src: /logo.svg
    alt: NanaSQLite Logo
  actions:
    - theme: brand
      text: 今すぐ始める
      link: /guide
    - theme: alt
      text: 1.8.0rc2 の変更点
      link: /changelog
    - theme: alt
      text: GitHub
      link: https://github.com/disnana/NanaSQLite

features:
  - title: "キャッシュと一括読み取り"
    details: "普段の参照にはキャッシュを使えます。複数の値やキーの有無を同じ時点で確認するときは、v1 のスナップショット読み取りを選びます。"
    link: /snapshot_reads
  - title: "JSON の変換方法"
    details: "標準の json とオプションの orjson をインスタンスごとに選べます。既定の auto はインストール状況に従います。"
    link: /json_compatibility
  - title: "非同期処理"
    details: "ワーカー数と受付上限を設定し、混雑時に処理を待つ時間を制御できます。"
    link: /async_guide
  - title: "値の暗号化"
    details: "AES-GCM、ChaCha20-Poly1305、Fernet を使って保存する値を暗号化できます。"
    link: /encryption_guide
  - title: "キャッシュの選択"
    details: "件数を制限する LRU、期限を指定する TTL、上限なしのキャッシュを使い分けられます。"
    link: /cache_strategies
  - title: "書き込みをまとめる"
    details: "v2 では保存のタイミングを調整し、保存に失敗した項目を確認できます。"
    link: /v2_architecture
---
