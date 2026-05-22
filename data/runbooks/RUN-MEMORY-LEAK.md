# Memory Leak Runbook

**ID:** RUN-MEMORY-LEAK  
**Severity:** P2 (P1 if OOMKill is occurring)  
**Affected Services:** Long-running services (any language)  
**Common Trigger:** Heap or RSS memory growing monotonically over hours/days, eventual OOMKill

---

## Symptoms

- Memory usage metric grows steadily without a corresponding traffic increase
- Pods are restarting with `OOMKilled` exit code (exit code 137)
- `kubectl describe pod <pod>` shows `Last State: OOMKilled`
- GC runs more frequently but memory does not drop back to baseline after GC (JVM)
- RSS grows even during low-traffic periods

---

## Diagnosis Steps

### 1. Confirm the leak pattern

```bash
# Watch memory over time — should be a sawtooth (GC), not a ramp
kubectl top pod -n production --sort-by=memory | grep <service>

# Check restart count — OOMKills increment RESTARTS
kubectl get pods -n production | grep <service>
```

### 2. Check OOMKill history

```bash
kubectl describe pod <pod-name> -n production | grep -A 5 "Last State"
# Look for: Reason: OOMKilled, Exit Code: 137
```

### 3. JVM heap analysis

```bash
# Heap histogram — what object types are accumulating?
kubectl exec -n production <pod-name> -- jmap -histo:live <pid> | head -30

# Trigger heap dump for offline analysis
kubectl exec -n production <pod-name> -- jmap -dump:format=b,file=/tmp/heap.hprof <pid>
kubectl cp production/<pod-name>:/tmp/heap.hprof ./heap.hprof
# Open in Eclipse MAT or VisualVM
```

### 4. Python memory analysis

```bash
kubectl exec -n production <pod-name> -- python3 -c "
import tracemalloc, time
tracemalloc.start()
time.sleep(30)
snapshot = tracemalloc.take_snapshot()
for stat in snapshot.statistics('lineno')[:10]:
    print(stat)
"
```

### 5. Check for known leak sources

- **Unbounded caches:** In-memory dicts or lists that grow without eviction
- **Event listener accumulation:** Listeners registered but never deregistered
- **Thread-local storage:** Data attached to threads that outlives the request
- **Third-party SDK sessions:** Connection objects not closed properly

---

## Immediate Remediation

### Option A — Rolling restart (buys time, not a fix)

Restart pods on a schedule to clear accumulated memory before OOMKill occurs:

```bash
kubectl rollout restart deployment/<service-name> -n production
```

For a permanent workaround until the root cause is fixed, use a CronJob to restart the deployment nightly.

### Option B — Increase memory limit (buys time)

```bash
kubectl set resources deployment/<service-name> -n production \
  --limits=memory=2Gi --requests=memory=1Gi
```

This delays OOMKill but does not fix the leak.

### Option C — Reduce pod lifetime via liveness probe restart

Configure the liveness probe to restart pods when memory exceeds a threshold (requires a `/health` endpoint that checks memory):

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  failureThreshold: 3
  periodSeconds: 30
```

### Option D — Roll back recent deployment (if leak started after a deploy)

```bash
kubectl rollout undo deployment/<service-name> -n production
```

---

## Root Cause — Common Patterns

| Pattern | Signal | Fix |
|---|---|---|
| Unbounded in-memory cache | Specific object type dominates heap histogram | Add eviction policy (LRU, max size, TTL) |
| Connection not closed | Connection objects accumulate in heap dump | Use try-with-resources / context managers |
| Event listener leak | Listener count grows with requests | Deregister listeners in cleanup/teardown |
| Static collection accumulation | Static field holds growing list/map | Add size cap or use WeakReference |
| Thread-local leak | ThreadLocal objects not removed after request | Call `threadLocal.remove()` in finally block |
| Third-party library bug | Leak in dependency, not application code | Upgrade dependency or apply workaround |

---

## Prevention

1. Set memory limits on all pods — this makes leaks visible (OOMKill) rather than silently consuming node memory
2. Alert when memory grows > 20% above baseline over a 1-hour window
3. Run heap analysis in staging after every major dependency upgrade
4. Use weak references for caches: `WeakHashMap` (Java), `weakref.WeakValueDictionary` (Python)
5. Add integration tests that run the service under load for > 30 minutes and assert memory is stable

---

## Escalation

- **Application team:** Heap dump analysis and code fix  
- **Platform team:** If node memory pressure is affecting other services  
- **On-call SRE:** If OOMKills are causing repeated service restarts affecting users
