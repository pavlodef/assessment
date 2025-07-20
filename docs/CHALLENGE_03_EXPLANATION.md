# Challenge 03: Queue Worker - Crash-Safe Pattern

## Database Pattern: PostgreSQL Transactions

The worker uses atomic transactions to ensure crash-safety:

```python
async with pool.acquire() as conn:
    async with conn.transaction():
        run_id = await conn.fetchval(
            "INSERT INTO scrape_runs (started_at, provider) VALUES (NOW(), 'worker') RETURNING id"
        )
        
        for post in result["posts"]:
            await conn.execute(
                "INSERT INTO metric_snapshots (post_id, run_id, views, likes, provider) VALUES ($1, $2, $3, $4, $5)",
                post["id"], run_id, post["views"], post.get("likes", 0), "reconciled"
            )
        
        await conn.execute(
            "UPDATE scrape_runs SET finished_at = NOW() WHERE id = $1", run_id
        )
```

**How It Solves The Crash Problem:**

When a worker crashes mid-write:
1. PostgreSQL automatically rolls back uncommitted transactions
2. All inserts within the transaction are discarded (no partial data)
3. The `scrape_runs` row either doesn't exist or has `finished_at = NULL`
4. Job remains in Redis queue for retry
5. Retry starts fresh with new transaction and new `run_id`

**Why This Works:**

- Each scrape run gets unique `run_id` from SERIAL/IDENTITY column
- Metrics link to `run_id`, not standalone inserts
- Crash = incomplete run_id = data never committed
- Retry = new run_id = no conflict with partial writes

**Why Alternatives Don't Work:**

**1. UPSERT (ON CONFLICT UPDATE):**
- Requires unique constraint on `(post_id, run_id)` or similar
- Crash leaves some rows with old run_id, retry updates them inconsistently
- Cannot distinguish "stale data" from "valid update"

**2. DELETE + INSERT:**
- Violates append-only guarantee from Challenge 02
- Creates gaps in audit trail
- Race conditions with concurrent reads

**3. SELECT-then-INSERT (skip existing):**
- Loses 24 posts that weren't written before crash
- Incomplete dataset reported as "success"
- No way to know which posts were missed

**4. Distributed Locks:**
- Adds complexity and failure modes (lock service outage)
- Doesn't solve partial write problem (worker can crash after lock acquired)
- Transactions are simpler and PostgreSQL-native

## Implementation Details

The transaction spans the entire job lifecycle:
- Scrape run registration
- All metric inserts
- Run completion timestamp

If ANY step fails (network timeout, OOM, SIGKILL), the entire transaction rolls back. The job is retried with a clean slate.

## Additional Crash-Safety Measures

1. **Unique run_id:** Prevents duplicate data from retries
2. **NULL finished_at detection:** Queries can filter incomplete runs
3. **Connection pooling:** Reused connections reduce overhead
4. **Graceful shutdown handlers:** SIGTERM triggers transaction commit before exit
