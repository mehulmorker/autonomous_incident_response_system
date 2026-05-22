# High CPU Usage Runbook

**ID:** RUN-HIGH-CPU  
**Severity:** P2 (P1 if service is degraded)  
**Affected Services:** Any compute-bound service  
**Common Trigger:** CPU usage > 85% sustained for > 5 minutes, response latency > 2x baseline

---

## Symptoms

- CPU utilization metric above 85% on one or more pods/hosts
- Response latency increasing proportionally with CPU (linear degradation pattern)
- Request queue length growing (requests arrive faster than they are processed)
- Potentially: GC pressure logs (`GC overhead limit exceeded`) if CPU is consumed by garbage collection
- Thread pool saturation if CPU cannot serve all active threads

---

## Diagnosis Steps

### 1. Identify which process is consuming CPU

```bash
# On the host
top -b -n 1 -o %CPU | head -20

# In Kubernetes — find the hot pod
kubectl top pods -n production --sort-by=cpu | head -10

# Get container-level breakdown
kubectl top pod <pod-name> -n production --containers
```

### 2. Identify what the process is doing (thread/CPU profiling)

**Java (JVM-based services):**
```bash
# Thread dump — find which threads are RUNNABLE (consuming CPU)
kubectl exec -n production <pod-name> -- jstack <pid>

# CPU profiling with async-profiler (if available)
kubectl exec -n production <pod-name> -- ./profiler.sh -d 30 -f /tmp/flamegraph.html <pid>
```

**Python services:**
```bash
kubectl exec -n production <pod-name> -- py-spy top --pid <pid>
```

**Go services:**
```bash
kubectl exec -n production <pod-name> -- curl localhost:6060/debug/pprof/profile?seconds=30 -o /tmp/cpu.prof
```

### 3. Check for recent deployments or config changes

```bash
kubectl rollout history deployment/<service-name> -n production
git log --oneline -10  # recent commits
```

High CPU after a deploy almost always means a new code path or a dependency upgrade.

### 4. Check for traffic anomalies

Is this a legitimate traffic increase or an attack?

```bash
# Request rate by endpoint (if using Prometheus)
rate(http_requests_total{service="<service>"}[5m])

# Check for single-source traffic surge
kubectl logs -n production deployment/<service-name> | grep "POST\|GET" | awk '{print $NF}' | sort | uniq -c | sort -rn | head
```

---

## Immediate Remediation

### Option A — Scale horizontally (fastest, buys time)

```bash
kubectl scale deployment/<service-name> --replicas=<N> -n production
```

Distribute CPU load across more pods. This is the right first move if the service is degraded.

### Option B — Throttle traffic at ingress (if spike is the cause)

```bash
# nginx ingress — add rate limiting
kubectl annotate ingress <ingress-name> -n production \
  nginx.ingress.kubernetes.io/limit-rps="100"
```

### Option C — Roll back a recent deployment (if CPU spiked after deploy)

```bash
kubectl rollout undo deployment/<service-name> -n production
kubectl rollout status deployment/<service-name> -n production
```

### Option D — Kill and restart the hot pod (last resort — clears stuck state)

```bash
kubectl delete pod <pod-name> -n production
# Deployment controller will create a new pod automatically
```

---

## Root Cause — Common Patterns

| Pattern | Signal | Fix |
|---|---|---|
| Tight loop / infinite recursion | Single thread at 100% CPU, thread dump shows same stack | Emergency patch and redeploy |
| Regex catastrophic backtracking | High CPU on string processing, user-controlled input | Replace regex, add input length guard |
| N+1 database queries | CPU + high DB query count per request | Add batch query or caching |
| Deserialization of large payload | CPU spike correlated with large request sizes | Add payload size limit, paginate |
| GC pressure | JVM GC logs show frequent full GC cycles | Tune heap size, find memory leak |
| Missing cache | CPU high + cache hit rate low | Fix cache layer (see RUN-REDIS-OOM) |
| Legitimate traffic growth | CPU grows linearly with request rate | Scale horizontally, plan capacity |

---

## Prevention

1. Set CPU requests and limits in Kubernetes pod spec — prevents noisy neighbour issues
2. Enable HPA (Horizontal Pod Autoscaler) based on CPU: `kubectl autoscale deployment/<name> --cpu-percent=70 --min=2 --max=10`
3. Profile the service monthly — catch hot paths before they become incidents
4. Set alert at 70% CPU for 5 minutes (gives time to react before degradation)
5. Load test after every major deployment

---

## Escalation

- **Application team:** If thread dump reveals a code-level bug (tight loop, regex catastrophe)  
- **Platform team:** If the cluster cannot provide more capacity for horizontal scaling  
- **Security team:** If traffic analysis suggests a DoS or scraping attack
