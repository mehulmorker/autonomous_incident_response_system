# Redis Out-of-Memory (OOM) Runbook

**ID:** RUN-REDIS-OOM  
**Severity:** P1  
**Affected Services:** Any service that uses Redis as a cache or session store  
**Common Trigger:** `cache-redis-01` memory usage > 95%, `OOM command not allowed` errors in logs

---

## Symptoms

- Application logs contain `RedisOutOfMemoryException` or `OOM command not allowed when used memory > maxmemory`
- Downstream services report cache misses at > 90% rate
- Database connection pool exhaustion follows shortly after (all requests bypass cache and hit DB directly)
- Redis `INFO memory` shows `used_memory` approaching or exceeding `maxmemory`
- Latency spikes on all write operations to Redis

---

## Diagnosis Steps

### 1. Confirm Redis memory state

```bash
redis-cli -h cache-redis-01 INFO memory | grep -E "used_memory_human|maxmemory_human|mem_fragmentation_ratio"
```

Expected healthy output: `used_memory_human` well below `maxmemory_human`, fragmentation ratio between 1.0–1.5.

### 2. Identify top memory consumers

```bash
redis-cli -h cache-redis-01 --bigkeys
redis-cli -h cache-redis-01 MEMORY USAGE <suspicious_key>
```

### 3. Check eviction policy

```bash
redis-cli -h cache-redis-01 CONFIG GET maxmemory-policy
```

If policy is `noeviction`, Redis rejects all writes once full — this causes the OOM errors.

### 4. Check active connections and command rate

```bash
redis-cli -h cache-redis-01 INFO clients
redis-cli -h cache-redis-01 INFO stats | grep instantaneous_ops_per_sec
```

---

## Immediate Remediation

### Option A — Flush expired keys (non-destructive, fast)

```bash
redis-cli -h cache-redis-01 SCAN 0 COUNT 1000 TYPE string | xargs -L 1 redis-cli -h cache-redis-01 TTL
# Identify keys with no TTL set (TTL = -1) — these accumulate indefinitely
redis-cli -h cache-redis-01 DEBUG SLEEP 0  # Trigger active expiry cycle
```

### Option B — Temporarily increase maxmemory (buys time, not a fix)

```bash
redis-cli -h cache-redis-01 CONFIG SET maxmemory 4gb
```

Alert the platform team immediately — this is a stopgap only.

### Option C — Change eviction policy to allkeys-lru (preferred for cache use)

```bash
redis-cli -h cache-redis-01 CONFIG SET maxmemory-policy allkeys-lru
```

This allows Redis to evict least-recently-used keys automatically instead of rejecting writes.

### Option D — Restart Redis (last resort, causes complete cache invalidation)

```bash
systemctl restart redis-server
# OR in Kubernetes:
kubectl rollout restart deployment/cache-redis -n infrastructure
```

After restart, expect 2–5 minutes of elevated DB load as the cache warms up.

---

## Root Cause — Common Patterns

| Pattern | Cause | Fix |
|---|---|---|
| Keys with no TTL | Application bug — cache writes without expiry | Audit cache layer, enforce TTL on all writes |
| Sudden key explosion | Batch job or traffic spike | Rate-limit batch jobs, add TTL |
| Memory fragmentation > 2.0 | Long-running Redis without restart | Schedule maintenance restart |
| Single massive key | Binary blob or uncompressed payload cached | Compress or move to object storage |

---

## Prevention

1. Always set TTL on cache writes: `SET key value EX 3600`
2. Use `allkeys-lru` eviction policy in all non-session Redis instances
3. Alert at 75% memory usage, page at 90%
4. Run `redis-cli --bigkeys` monthly in production

---

## Escalation

- **Redis platform team:** If OOM persists after eviction policy change  
- **Database team:** If DB connection pool exhaustion continues after cache recovery  
- **On-call SRE:** If service is completely unavailable > 5 minutes
