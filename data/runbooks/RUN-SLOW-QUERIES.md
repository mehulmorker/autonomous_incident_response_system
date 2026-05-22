# Slow Database Queries Runbook

**ID:** RUN-SLOW-QUERIES  
**Severity:** P2 (P1 if causing connection pool exhaustion)  
**Affected Services:** Any service backed by PostgreSQL or MySQL  
**Common Trigger:** DB query P99 latency > 1s, `slow_query_log` entries, connection pool filling up

---

## Symptoms

- Application P99 latency increases on DB-backed endpoints
- Database slow query log shows queries taking > 1 second
- Connection pool metrics show rising `active_connections` and `pending_queue`
- `EXPLAIN ANALYZE` shows sequential scans on large tables
- DB CPU climbs while application CPU remains normal (DB is the bottleneck)

---

## Diagnosis Steps

### 1. Find the slow queries in real time

```sql
-- PostgreSQL: queries running > 5 seconds right now
SELECT pid, now() - query_start AS duration, state, query
FROM pg_stat_activity
WHERE state != 'idle'
  AND query_start < now() - interval '5 seconds'
ORDER BY duration DESC;
```

```sql
-- PostgreSQL: top queries by total execution time (requires pg_stat_statements)
SELECT query, calls, total_exec_time, mean_exec_time, rows
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 10;
```

### 2. Explain the slow query

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
<paste the slow query here>;
```

Key signals in EXPLAIN output:
- `Seq Scan` on a large table → missing index
- `Hash Join` with large row estimate → statistics out of date
- `Bitmap Heap Scan` with many loops → index exists but selectivity is poor
- `actual rows` >> `estimated rows` → stale table statistics

### 3. Check index coverage

```sql
-- PostgreSQL: find tables with sequential scans that have many rows
SELECT schemaname, tablename, seq_scan, seq_tup_read, idx_scan
FROM pg_stat_user_tables
WHERE seq_scan > 0
ORDER BY seq_tup_read DESC
LIMIT 10;
```

### 4. Check table statistics freshness

```sql
SELECT relname, last_analyze, last_autoanalyze, last_vacuum, n_live_tup, n_dead_tup
FROM pg_stat_user_tables
WHERE relname = '<table_name>';
```

High `n_dead_tup` relative to `n_live_tup` indicates bloat — run VACUUM.

---

## Immediate Remediation

### Option A — Add a missing index (most common fix)

```sql
-- Non-blocking index creation (PostgreSQL) — does not lock the table
CREATE INDEX CONCURRENTLY idx_orders_user_id ON orders(user_id);
CREATE INDEX CONCURRENTLY idx_orders_created_at ON orders(created_at);

-- Composite index for common WHERE + ORDER BY pattern
CREATE INDEX CONCURRENTLY idx_orders_user_created ON orders(user_id, created_at DESC);
```

After creating the index, run `EXPLAIN ANALYZE` again to confirm it is used.

### Option B — Update table statistics

```sql
-- Force fresh statistics on the affected table
ANALYZE orders;

-- Or run full vacuum + analyze (reclaims dead tuples too)
VACUUM ANALYZE orders;
```

### Option C — Kill the blocking slow query (emergency)

```sql
-- Terminate a specific query without killing the connection
SELECT pg_cancel_backend(<pid>);

-- Kill the connection entirely if cancel doesn't work
SELECT pg_terminate_backend(<pid>);
```

### Option D — Add query timeout at the application level

In the application config, prevent any single query from holding a connection too long:

```yaml
spring:
  datasource:
    hikari:
      connection-timeout: 10000
# Or set at DB session level:
# SET statement_timeout = '10s';
```

---

## Root Cause — Common Patterns

| Pattern | EXPLAIN signal | Fix |
|---|---|---|
| Missing index on foreign key | Seq Scan on large table | CREATE INDEX CONCURRENTLY |
| Missing index on filter column | Seq Scan with large row count | CREATE INDEX CONCURRENTLY |
| Stale statistics | estimated rows << actual rows | ANALYZE table |
| Table bloat (dead tuples) | High n_dead_tup, poor selectivity | VACUUM ANALYZE |
| N+1 queries | Many identical queries, low individual time | Batch with IN clause or JOIN |
| Non-SARGable WHERE clause | Index exists but not used | Rewrite predicate (avoid functions on indexed column) |
| Lock contention | `state = 'idle in transaction'` blocks others | Find and commit/rollback long transactions |

---

## Prevention

1. Run `EXPLAIN ANALYZE` on all new queries before deploying to production
2. Enable `pg_stat_statements` extension for ongoing query performance tracking
3. Set `log_min_duration_statement = 1000` in `postgresql.conf` to log all slow queries
4. Run `VACUUM ANALYZE` on high-write tables weekly
5. Alert on `mean_exec_time > 500ms` for any query in `pg_stat_statements`

---

## Escalation

- **Database team:** If index creation requires careful coordination (large table, business hours restriction)  
- **Application team:** If the query is inherently complex and needs refactoring  
- **On-call SRE:** If slow queries are causing connection pool exhaustion (see RUN-DB-POOL-EXHAUSTED) and the service is degraded
