# Transaction Guide

NanaSQLite provides an easy-to-use API for SQLite transaction functionality. This guide covers everything from basics to advanced usage of transactions.

## Table of Contents

1. [What are Transactions?](#what-are-transactions)
2. [Basic Usage](#basic-usage)
3. [Context Manager (Recommended)](#context-manager-recommended)
4. [Transaction Behavior](#transaction-behavior)
5. [Error Handling](#error-handling)
6. [Performance Optimization](#performance-optimization)
7. [Limitations and Notes](#limitations-and-notes)
8. [Async Transactions](#async-transactions)
9. [Practical Examples](#practical-examples)

---

## What are Transactions?

Transactions combine multiple database operations into a single logical unit. Transactions have ACID properties:

- **Atomicity**: All operations succeed or all fail
- **Consistency**: Database maintains a consistent state
- **Isolation**: Concurrent transactions don't affect each other
- **Durability**: Committed data is permanently saved

### When to Use Transactions

- Execute multiple related operations together
- Rollback everything if an operation fails midway
- Guarantee data consistency
- Write large amounts of data quickly

---

## Basic Usage

### Explicit Transaction Control

Use `begin_transaction()`, `commit()`, and `rollback()` to explicitly control transactions.

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("mydata.db")
db.create_table("accounts", {
    "id": "INTEGER PRIMARY KEY",
    "name": "TEXT",
    "balance": "REAL"
})

# Begin transaction
db.begin_transaction()

try:
    # Execute multiple operations
    db.sql_insert("accounts", {"id": 1, "name": "Alice", "balance": 1000.0})
    db.sql_insert("accounts", {"id": 2, "name": "Bob", "balance": 500.0})
    
    # Transfer from account A to B
    db.sql_update("accounts", {"balance": 900.0}, "id = ?", (1,))
    db.sql_update("accounts", {"balance": 600.0}, "id = ?", (2,))
    
    # Commit on success
    db.commit()
    print("Transfer completed")
    
except Exception as e:
    # Rollback on error
    db.rollback()
    print(f"Transfer failed: {e}")
```

### Check Transaction State

```python
db = NanaSQLite("mydata.db")

print(db.in_transaction())  # False

db.begin_transaction()
print(db.in_transaction())  # True

db.commit()
print(db.in_transaction())  # False
```

---

## Context Manager (Recommended)

Using a context manager automates transaction management and simplifies code.

### Basic Usage

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("mydata.db")
db.create_table("users", {
    "id": "INTEGER PRIMARY KEY",
    "name": "TEXT",
    "email": "TEXT"
})

# Auto-managed with context manager
with db.transaction():
    db.sql_insert("users", {"id": 1, "name": "Alice", "email": "alice@example.com"})
    db.sql_insert("users", {"id": 2, "name": "Bob", "email": "bob@example.com"})
    # Auto commit when exiting block

print("Users added")
```

### Automatic Rollback on Exception

If an exception occurs within the context manager, it automatically rolls back.

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("mydata.db")
db.create_table("products", {
    "id": "INTEGER PRIMARY KEY",
    "name": "TEXT",
    "price": "REAL"
})

try:
    with db.transaction():
        db.sql_insert("products", {"id": 1, "name": "Laptop", "price": 999.99})
        db.sql_insert("products", {"id": 2, "name": "Mouse", "price": 19.99})
        
        # Intentionally cause error (duplicate key)
        db.sql_insert("products", {"id": 1, "name": "Duplicate", "price": 0.0})
        
except Exception as e:
    print(f"Error occurred: {e}")
    # Transaction automatically rolled back

# First 2 items also rolled back, table is empty
print(f"Product count: {db.count('products')}")  # 0
```

### Nested Contexts (Not Supported)

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("mydata.db")

# Outer transaction
with db.transaction():
    db["key1"] = "value1"
    
    # Inner transaction cannot be started (will error)
    try:
        with db.transaction():  # NanaSQLiteTransactionError
            db["key2"] = "value2"
    except Exception as e:
        print(f"Nested transactions are not supported: {e}")
```

---

## Transaction Behavior

### Default Auto-Commit

Without transactions, each operation is automatically committed (auto-commit mode).

```python
db = NanaSQLite("mydata.db")

# Each is individually committed
db["key1"] = "value1"  # Auto commit
db["key2"] = "value2"  # Auto commit
db["key3"] = "value3"  # Auto commit
```

In RC2 and RC3, [snapshot reads](../../site/en/snapshot_reads.md) manage their own short read transaction. Finish any existing transaction on the same connection before calling either method.

### Transaction Mode

`begin_transaction()` issues `BEGIN IMMEDIATE`. This has three effects.

- Acquires write lock when transaction begins
- Allows reads from other processes
- Blocks writes from other processes

```python
db = NanaSQLite("mydata.db")

db.begin_transaction()  # Executes BEGIN IMMEDIATE
# Write lock acquired
db["key"] = "value"
db.commit()
```

### Combined with WAL Mode

NanaSQLite uses WAL (Write-Ahead Logging) mode by default, which:

- Enables concurrent reads and writes
- Improves transaction performance
- Reduces database locks

```python
db = NanaSQLite("mydata.db", optimize=True)  # WAL mode enabled (default)

# Verify WAL mode
mode = db.pragma("journal_mode")
print(f"Journal mode: {mode}")  # "wal"
```

---

## Error Handling

### Transaction-Related Exceptions

```python
from nanasqlite import NanaSQLite, NanaSQLiteTransactionError

db = NanaSQLite("mydata.db")

# 1. Nested transaction
try:
    db.begin_transaction()
    db.begin_transaction()  # Error!
except NanaSQLiteTransactionError as e:
    print(f"Error: {e}")
    db.rollback()

# 2. Commit outside transaction
try:
    db.commit()  # No transaction started
except NanaSQLiteTransactionError as e:
    print(f"Error: {e}")

# 3. Rollback outside transaction
try:
    db.rollback()  # No transaction started
except NanaSQLiteTransactionError as e:
    print(f"Error: {e}")
```

### Safe Error Handling Pattern

```python
from nanasqlite import NanaSQLite, NanaSQLiteError

db = NanaSQLite("mydata.db")
db.create_table("logs", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "message": "TEXT",
    "timestamp": "TEXT"
})

def safe_transaction():
    try:
        with db.transaction():
            db.sql_insert("logs", {"message": "Operation started"})
            # Perform some logic
            result = perform_operation()
            db.sql_insert("logs", {"message": f"Operation completed: {result}"})
            return result
    except NanaSQLiteError as e:
        # Transaction is automatically rolled back
        print(f"Transaction error: {e}")
        return None
    except Exception as e:
        # Other errors are also rolled back
        print(f"Unexpected error: {e}")
        return None

def perform_operation():
    return "success"

result = safe_transaction()
```

---

## Performance Optimization

### Speed-up with Transactions

Using transactions dramatically speeds up bulk writes.

```python
import time
from nanasqlite import NanaSQLite

db = NanaSQLite("test.db")
db.create_table("items", {"id": "INTEGER", "value": "TEXT"})

# Without transaction (slow)
start = time.time()
for i in range(1000):
    db.sql_insert("items", {"id": i, "value": f"item_{i}"})
elapsed_without = time.time() - start
print(f"Without transaction: {elapsed_without:.2f}s")

db.clear()

# With transaction (fast)
start = time.time()
with db.transaction():
    for i in range(1000):
        db.sql_insert("items", {"id": i, "value": f"item_{i}"})
elapsed_with = time.time() - start
print(f"With transaction: {elapsed_with:.2f}s")

print(f"Speed improvement: {elapsed_without / elapsed_with:.1f}x")
```

### Combined with Batch Operations

With immediate V1 writes in [1.8.0rc3](../../site/en/scale_options.md), `batch_update`, `batch_update_partial` and `batch_delete` on the same connection can join `db.transaction()`. Each batch uses an internal savepoint. The outer transaction commits the changes. Nested `transaction()` blocks remain unsupported. Check partial rejections and let an exception leave the block to roll back all changes.

Stop if SQLite rolls back the entire transaction, for example through a trigger using `RAISE(ROLLBACK)`. Let the exception leave the block. For a manually started transaction, call `rollback()` on the opening instance. External hook effects cannot be undone. V2 write-back remains separate.

On **1.8.0rc2**, call V1 batches outside explicit transactions. To group changes across tables in RC2, use individual assignments or deletions inside a single transaction. In both versions standalone batch calls commit independently.

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("test.db")

# Method 1: Transaction + loop (fast)
with db.transaction():
    for i in range(10000):
        db[f"key_{i}"] = f"value_{i}"

# Method 2: batch_update (even faster)
data = {f"key_{i}": f"value_{i}" for i in range(10000)}
db.batch_update(data)
```

### Transaction Batch Batches

For very large datasets, split transactions into batches.

```python
from nanasqlite import NanaSQLite

db = NanaSQLite("large.db")
db.create_table("data", {"id": "INTEGER", "value": "TEXT"})

# Set batch size
BATCH_SIZE = 10000
total_records = 100000

for batch_start in range(0, total_records, BATCH_SIZE):
    with db.transaction():
        for i in range(batch_start, min(batch_start + BATCH_SIZE, total_records)):
            db.sql_insert("data", {"id": i, "value": f"data_{i}"})
    print(f"Processed {min(batch_start + BATCH_SIZE, total_records)}/{total_records}")
```

---

## Limitations and Notes

### 1. Nested Transactions

SQLite doesn't support nested transactions.

```python
db = NanaSQLite("mydata.db")

# ❌ This causes error
db.begin_transaction()
db.begin_transaction()  # NanaSQLiteTransactionError

# ✅ Check transaction state
if not db.in_transaction():
    db.begin_transaction()
```

### 2. Long-Running Transactions

Avoid long-running transactions:

- Database lock held for extended period
- Other processes get blocked
- WAL file grows large

```python
# ❌ Avoid
with db.transaction():
    for i in range(1000000):
        db.sql_insert("items", {"id": i, "value": f"item_{i}"})
        time.sleep(0.01)  # Long execution

# ✅ Split into batches
BATCH_SIZE = 10000
for batch in range(0, 1000000, BATCH_SIZE):
    with db.transaction():
        for i in range(batch, batch + BATCH_SIZE):
            db.sql_insert("items", {"id": i, "value": f"item_{i}"})
```

### 3. Cache Consistency

If you modify the database directly via `execute()`, the cache may become inconsistent.

```python
db = NanaSQLite("mydata.db")
db["key"] = "old_value"

# Update with direct SQL
with db.transaction():
    db.execute("UPDATE data SET value = ? WHERE key = ?", ('"new_value"', "key"))

# Refresh cache
db.refresh("key")  # or db.get_fresh("key")
print(db["key"])  # "new_value"
```

### 4. Deadlocks

If multiple processes start transactions in different orders, deadlocks can occur.

```python
# Process 1
with db1.transaction():
    db1["key1"] = "value1"
    time.sleep(1)
    db1["key2"] = "value2"  # Process 2 might be holding lock

# Process 2
with db2.transaction():
    db2["key2"] = "value2"
    time.sleep(1)
    db2["key1"] = "value1"  # Process 1 might be holding lock
```

**Solution**: Always acquire locks in the same order, or rely on WAL mode's concurrency handling (though `BEGIN IMMEDIATE` used by NanaSQLite reduces this risk, logic deadlocks are still possible).

---

## Async Transactions

`AsyncNanaSQLite` also supports transactions.

### Basic Usage

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite("mydata.db") as db:
        # Context manager
        async with db.transaction():
            await db.aset("key1", "value1")
            await db.aset("key2", "value2")
            # Auto commit
        
        print("Transaction complete")

asyncio.run(main())
```

### Explicit Control

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite("mydata.db") as db:
        await db.begin_transaction()
        
        try:
            await db.aset("key1", "value1")
            await db.aset("key2", "value2")
            await db.commit()
        except Exception as e:
            await db.rollback()
            print(f"Error: {e}")

asyncio.run(main())
```

### Check Transaction State

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite("mydata.db") as db:
        print(await db.in_transaction())  # False
        
        await db.begin_transaction()
        print(await db.in_transaction())  # True
        
        await db.commit()
        print(await db.in_transaction())  # False

asyncio.run(main())
```

### Concurrency Pitfalls

As of 1.8.0rc2, one task owns an explicit transaction across its parent, child and nested tables. Finish it on the instance that opened it. Child `increment` and `patch` participate in that transaction. If it rolls back, all related caches are invalidated. Direct SQL `BEGIN` and raw sync handles do not provide this task ownership.

Await each operation directly. A second task, including a child of `gather`, receives `NanaSQLiteTransactionError` even on a cache hit. Use separate connections for independent tasks. Inside the transaction, SQL reads see the owner's pending writes on the main connection even with `read_pool_size` set.

```python
import asyncio
from nanasqlite import AsyncNanaSQLite

async def main():
    async with AsyncNanaSQLite("shop.db", read_pool_size=2) as db:
        orders = await db.table("orders")
        async with db.transaction():
            await orders.aset("order-42", {"paid": True})
            row = await db.fetch_one("SELECT count(*) FROM orders")
            print(row)

asyncio.run(main())
```

The admission timeout also covers draining earlier work before BEGIN. Cancellation may wait for accepted work to finish. The cleanup rollback bypasses that timeout. Cancellation during commit may arrive after publication, so check before retrying. If a manual transaction owner exits without finishing, another task can roll it back on the opening instance.

---

## Practical Examples

### Example 1: Bank Transfer

```python
from nanasqlite import NanaSQLite, NanaSQLiteError

db = NanaSQLite("bank.db")
db.create_table("accounts", {
    "id": "INTEGER PRIMARY KEY",
    "name": "TEXT",
    "balance": "REAL"
})

def transfer(from_id: int, to_id: int, amount: float):
    """Reflects a money transfer between accounts"""
    try:
        with db.transaction():
            # Get sender balance
            from_account = db.query("accounts", where="id = ?", parameters=(from_id,))
            if not from_account:
                raise ValueError(f"Account {from_id} not found")
            
            from_balance = from_account[0]["balance"]
            if from_balance < amount:
                raise ValueError("Insufficient funds")
            
            # Withdraw from sender
            db.sql_update("accounts", 
                         {"balance": from_balance - amount}, 
                         "id = ?", 
                         (from_id,))
            
            # Get receiver balance
            to_account = db.query("accounts", where="id = ?", parameters=(to_id,))
            if not to_account:
                raise ValueError(f"Account {to_id} not found")
            
            to_balance = to_account[0]["balance"]
            
            # Deposit to receiver
            db.sql_update("accounts", 
                         {"balance": to_balance + amount}, 
                         "id = ?", 
                         (to_id,))
            
        print(f"Transfer complete: {from_id} -> {to_id}, Amount: {amount}")
        return True
        
    except NanaSQLiteError as e:
        print(f"Database error: {e}")
        return False
    except ValueError as e:
        print(f"Transfer error: {e}")
        return False

# Test
db.sql_insert("accounts", {"id": 1, "name": "Alice", "balance": 1000.0})
db.sql_insert("accounts", {"id": 2, "name": "Bob", "balance": 500.0})

transfer(1, 2, 100.0)  # Success
transfer(1, 2, 2000.0)  # Fail (insufficient funds)
```

### Example 2: Logging Decorator

```python
from nanasqlite import NanaSQLite
from datetime import datetime

db = NanaSQLite("logs.db")
db.create_table("logs", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "level": "TEXT",
    "message": "TEXT",
    "timestamp": "TEXT"
})

def log_operation(operation_name: str):
    """Decorator to log operations"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            start_time = datetime.now()
            
            try:
                with db.transaction():
                    # Start log
                    db.sql_insert("logs", {
                        "level": "INFO",
                        "message": f"{operation_name} started",
                        "timestamp": start_time.isoformat()
                    })
                    
                    # Actual operation
                    result = func(*args, **kwargs)
                    
                    # Completion log
                    end_time = datetime.now()
                    duration = (end_time - start_time).total_seconds()
                    db.sql_insert("logs", {
                        "level": "INFO",
                        "message": f"{operation_name} completed in {duration:.2f}s",
                        "timestamp": end_time.isoformat()
                    })
                    
                return result
                
            except Exception as e:
                # Error log
                error_time = datetime.now()
                db.sql_insert("logs", {
                    "level": "ERROR",
                    "message": f"{operation_name} failed: {e}",
                    "timestamp": error_time.isoformat()
                })
                raise
        
        return wrapper
    return decorator

@log_operation("DataProcessing")
def process_data():
    import time
    time.sleep(1)
    return "success"

process_data()
```

---

## Summary

- **Use context manager**: `with db.transaction():` for auto-management
- **Error handling**: Auto rollback on exception
- **Performance**: Speed up bulk writes with transactions
- **Limitations**: No nested transactions, avoid long-running transactions
- **Async support**: Same usage available with `AsyncNanaSQLite`

Properly using transactions enables fast database operations while maintaining data integrity.
