# NanaSQLite Documentation

A dict-like SQLite wrapper with instant persistence and intelligent caching.

## Table of Contents

- [Concept](#concept)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Guides](#guides)
  - [Tutorial](guide/tutorial.md)
  - [Validation](guide/validation.md)
  - [Async Support](guide/async.md)
  - [Transactions](guide/transactions.md)
  - [Upgrading from RC2 to RC3](../site/en/rc3.md)
  - [Large exports and async admission](../site/en/scale_options.md)
  - [Snapshot reads](../site/en/snapshot_reads.md)
  - [Choosing a JSON backend](../site/en/json_compatibility.md)
  - [Error Handling](guide/error_handling.md)
  - [Performance](guide/performance.md)
  - [Best Practices](guide/best_practices.md)
  - [Cache Strategies](guide/cache_strategies.md)
  - [Encryption](guide/encryption.md)
  - [V2 Architecture](guide/v2_architecture.md)
  - [Security Audit](guide/security_audit.md)
  - [Exceptions](guide/exceptions.md)
- [API Reference](#api-reference)
  - [NanaSQLite (Sync)](api/nanasqlite.md)
  - [AsyncNanaSQLite (Async)](api/async_nanasqlite.md)

---

## Concept

### The Problem

Python dicts are fast and convenient, but they're volatile - when your program ends, all data is lost. Traditional database solutions require learning SQL, managing connections, and handling serialization manually.

### The Solution

**NanaSQLite** bridges this gap by wrapping a standard Python dict with transparent SQLite persistence:

```
┌─────────────────────────────────────────────────────┐
│                  Your Python Code                    │
│                                                      │
│    db["user"] = {"name": "Nana", "age": 20}         │
└─────────────────────┬───────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────┐
│                   NanaSQLite                         │
│  ┌───────────────┐     ┌───────────────────────┐    │
│  │ Memory Cache  │ ←→  │ APSW SQLite Backend   │    │
│  │ (Python dict) │     │ (Persistent Storage)  │    │
│  └───────────────┘     └───────────────────────┘    │
└─────────────────────────────────────────────────────┘
```

### Design Principles

1. **Instant Write**: The default mode saves writes directly to SQLite
2. **Smart Read**: Data is loaded on-demand (lazy) or all-at-once (bulk)
3. **Memory First**: Once loaded, data is served from memory for speed
4. **Zero Config**: Sensible defaults optimized for performance

### Performance Optimizations

NanaSQLite applies these SQLite optimizations by default:

| Setting | Effect |
|---------|--------|
| **WAL Mode** | Readers and a writer can work concurrently on separate connections |
| **synchronous=NORMAL** | Fewer sync operations in WAL mode. A power loss may undo recent commits |
| **mmap (256MB)** | Faster reads via memory-mapped I/O |
| **cache_size (64MB)** | Larger SQLite page cache |
| **temp_store=MEMORY** | Temp tables in RAM |

---

## Installation

```bash
pip install nanasqlite
```

The command above installs the stable release. To try the [unpublished 1.8.0rc3 release candidate](../site/en/rc3.md), run `python -m pip install .` from the root of the RC3 source tree in a fresh virtual environment.

**Requirements:**
- Python 3.9+
- APSW (installed automatically)

---

## Quick Start

### Basic Usage

```python
from nanasqlite import NanaSQLite

# Create or open a database
db = NanaSQLite("mydata.db")

# Store data (instantly persisted)
db["config"] = {"theme": "dark", "language": "en"}
db["users"] = ["Alice", "Bob", "Charlie"]
db["count"] = 42

# Retrieve data
print(db["config"]["theme"])  # 'dark'
print(db["users"][0])          # 'Alice'
print(db["count"])             # 42

# Check existence
if "config" in db:
    print("Config exists!")

# Delete data
del db["count"]

# Close when done
db.close()
```

### Context Manager

```python
with NanaSQLite("mydata.db") as db:
    db["key"] = "value"
    # Automatically closed at the end
```

### Bulk Loading for Speed

```python
# Load all data into memory at startup
db = NanaSQLite("mydata.db", bulk_load=True)

# Ordinary cache hits are served from memory
for key in db.keys():
    print(db[key])  # No database queries!
```

---

## Guides

For more detailed information, please refer to the following guides:

- **[Tutorial](guide/tutorial.md)**: Extended examples including multiple tables and advanced features.
- **[Validation](guide/validation.md)**: Using validkit-py schemas, coercion, and per-table validators.
- **[Async Support](guide/async.md)**: How to use `AsyncNanaSQLite` for non-blocking operations.
- **[Transactions](guide/transactions.md)**: Ensuring data integrity and optimizing bulk writes.
- **[Upgrading from RC2 to RC3](../site/en/rc3.md)**
- **[Large exports and async admission](../site/en/scale_options.md)**
- **[Choosing an operation and upgrading to RC2](../site/en/rc2.md)**
- **[Snapshot reads](../site/en/snapshot_reads.md)** — Read related keys at one point in time and choose between cached and snapshot reads (1.8.0rc2).
- **[Choosing a JSON backend](../site/en/json_compatibility.md)** — Choose `auto`, `json` or `orjson` and check compatibility with existing data (1.8.0rc2).
- **[Error Handling](guide/error_handling.md)**: Handling exceptions and troubleshooting.
- **[Performance](guide/performance.md)**: Tuning NanaSQLite for maximum speed.
- **[Best Practices](guide/best_practices.md)**: Recommended patterns for production use.
- **[Cache Strategies](guide/cache_strategies.md)**: Choosing the right cache strategy (UNBOUNDED, LRU, TTL).
- **[Encryption](guide/encryption.md)**: Transparent encryption with AES-GCM, ChaCha20-Poly1305, and Fernet.
- **[V2 Architecture](guide/v2_architecture.md)**: Non-blocking write-back architecture for write-heavy workloads.
- **[Security Audit](guide/security_audit.md)**: Security audit findings and recommendations.
- **[Exceptions](guide/exceptions.md)**: Complete exception class reference and hierarchy.

---

## API Reference

Complete documentation for all classes and methods.

- **[NanaSQLite (Sync)](api/nanasqlite.md)**
- **[AsyncNanaSQLite (Async)](api/async_nanasqlite.md)**
