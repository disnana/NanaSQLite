---
layout: home

hero:
  name: "NanaSQLite"
  text: "High-Performance SQLite Dict Wrapper with Caching"
  tagline: "Store values by key and read related keys from one SQLite snapshot."
  image:
    src: /logo.svg
    alt: NanaSQLite Logo
  actions:
    - theme: brand
      text: Get Started
      link: /en/guide
    - theme: alt
      text: Upgrade to 1.8.0
      link: /en/upgrade_1_8
    - theme: alt
      text: GitHub
      link: https://github.com/disnana/NanaSQLite

features:
  - title: "Batch reads"
    details: "Use the cache for routine lookups. In v1, read values or check key presence from one SQLite snapshot."
    link: /en/snapshot_reads
  - title: "JSON backends"
    details: "Choose the standard json module or optional orjson per instance. The default auto setting uses orjson when available."
    link: /en/json_compatibility
  - title: "Async operations"
    details: "Set worker counts, bound pending operations and control how long callers wait for admission."
    link: /en/async_guide
  - title: "Value encryption"
    details: "Encrypt stored values with AES-GCM, ChaCha20-Poly1305 or Fernet."
    link: /en/encryption_guide
  - title: "Caching"
    details: "Choose LRU for an entry budget, TTL for expiry or an unbounded cache."
    link: /en/cache_strategies
  - title: "Batched writes"
    details: "Use v2 to control when pending changes reach SQLite and inspect failed writes."
    link: /en/v2_architecture
---
