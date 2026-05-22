# Database Connection Pool Exhaustion Runbook

**ID:** RUN-DB-POOL-EXHAUSTED  
**Severity:** P1  
**Affected Services:** Any service with a relational DB connection pool (PostgreSQL, MySQL)  
**Common Trigger:** `ConnectionPoolTimeoutException`, `HikariPool-1 - Connection is not available`, pool wait queue > 50

---

## Symptoms

- Application logs show `ConnectionPoolTimeoutException` or `acquire connection timeout`
- All API endpoints return 500 or time out
- DB server CPU and active connections are within normal range (the DB is fine — the pool is the bottleneck)
- `pool_size` metric is pegged at max; `pool_pending_queue` metric is growing
- Latency on all DB-backed endpoints spikes to > 5s then times out

---

## Diagnosis Steps

### 1. Confirm pool state via application metrics

Check the `/metrics` endpoint or Grafana dashboard for:
- `hikaricp_connections_active` — should be < `hikaricp_connections_max`
- `hikaricp_connections_pending` — non-zero means requests are queuing for a connection
- `hikaricp_connection_timeout_total` — count of timeouts (rising = confirmed exhaustion)

### 2. Check what is holding connections

```sql
-- PostgreSQL: find long-running queries holding connections
SELECT pid, now() - pg_stat_activity.query_start AS duration, query, state
FROM pg_stat_activity
WHERE state != 'idle' AND query_start < now() - interval '30 seconds'
ORDER BY duration DESC;
```

### 3. Identify upstream cause

Connection pool exhaustion is almost always a symptom of a slower upstream problem:
- **Cache miss storm** — Redis OOM forces all requests to DB (see RUN-REDIS-OOM)
- **Slow queries** — a missing index or bad query plan holds connections longer than usual
- **Traffic spike** — legitimate surge in requests exceeds pool capacity

### 4. Check DB server health

```bash
# PostgreSQL connection count
psql -h db-primary -c "SELECT count(*) FROM pg_stat_activity;"

# Max connections configured
psql -h db-primary -c "SHOW max_connections;"
```

---

## Immediate Remediation

### Option A — Kill long-running idle connections (safe)

```sql
-- PostgreSQL: terminate connections idle > 10 minutes
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE state = 'idle'
  AND query_start < now() - interval '10 minutes';
```

### Option B — Temporarily increase pool size (buys time)

In application config (`application.yml` or environment variable):

```yaml
spring:
  datasource:
    hikari:
      maximum-pool-size: 30  # increase from default 10
      connection-timeout: 30000
```

Restart the application pod after changing. **Caution:** increasing pool size puts more load on the DB — check `max_connections` first.

```bash
kubectl set env deployment/order-processing-service DB_POOL_SIZE=30 -n production
kubectl rollout restart deployment/order-processing-service -n production
```

### Option C — Reduce connection hold time (application fix)

If slow queries are the cause, add a query timeout:

```yaml
spring:
  datasource:
    hikari:
      connection-timeout: 10000    # 10s max to acquire connection
      idle-timeout: 300000         # release idle connections after 5m
      max-lifetime: 1800000        # recycle connections every 30m
```

### Option D — Scale the application horizontally

If pool exhaustion is due to traffic spike and the DB can handle more connections:

```bash
kubectl scale deployment/order-processing-service --replicas=5 -n production
```

Each pod gets its own pool — distributes the load.

---

## Root Cause — Common Patterns

| Pattern | Signal | Fix |
|---|---|---|
| Cache miss storm (Redis OOM) | Pool exhausted shortly after Redis OOM errors | Fix Redis first (RUN-REDIS-OOM), pool recovers automatically |
| Slow query holding connections | Long-running query in `pg_stat_activity` | Add index, fix query plan, add query timeout |
| Traffic spike | Request rate spiked in metrics | Scale horizontally or implement request queuing |
| Connection leak | Pool fills up slowly over hours | Audit code for missing `connection.close()` / unclosed transactions |
| Pool size too small for baseline | Exhaustion even at normal traffic | Tune `maximum-pool-size` based on P99 concurrency |

---

## Prevention

1. Set `connection-timeout` to fail fast (< 10s) — long timeouts cause thread pile-up
2. Set `idle-timeout` to recycle unused connections
3. Alert when `pool_pending_queue > 0` for > 30 seconds
4. Monitor cache hit rate alongside pool metrics — a cache miss surge is an early warning

---

## Escalation

- **Database team:** If long-running queries are found and cannot be killed safely  
- **Platform team:** If scaling requires infrastructure changes  
- **On-call SRE:** If the service is down > 3 minutes with no clear immediate fix
