# Experiment files

Each YAML file is one experiment for `chaos/run_experiment.py`.

| Key | Meaning |
|---|---|
| `name` | Used in the report file name |
| `hypothesis` | What you believe will happen, in plain words. Written **before** the run |
| `environment`, `blast_radius` | Where it runs and what can be hurt. Shown in the report |
| `rps`, `timeout_s` | Probe rate per probe, and probe request timeout |
| `steady_state_min` | Baseline success ratio required before injecting (default 0.95). No steady state, no experiment |
| `durations` | `baseline_s`, `inject_s`, `recovery_s` |
| `probes` | HTTP requests that stand in for users. `ok_status` lists the codes that count as success |
| `inject` | Actions that start the fault |
| `rollback` | Actions that remove it. Always run, also on abort, Ctrl-C or crash |
| `abort_if` | `{probe, success_below, window_s}`: stop early if users are hurt more than allowed |
| `hypothesis_checks` | `{phase: {probe: {success_min, p95_ms_max, stale_min}}}` turned into pass/fail lines |
| `observe` | What to look at in Grafana while it runs. Copied into the report |

Action types:

```yaml
- type: fault                 # week-4 fault API on a service
  target: http://localhost:8001
  body: { error_rate: 0.3, latency_ms: 0, latency_rate: 1.0, route: "/products/{product_id}/reserve" }
  token: drill-token          # default
- type: fault
  target: http://localhost:8001
  clear: true                 # DELETE /admin/faults
- type: shell                 # docker, kubectl, aws fis ... (no shell features: split with shlex)
  cmd: kubectl apply -f chaos/chaos-mesh/pod-kill-catalog.yaml
- type: sleep
  seconds: 5
```

| Experiment | Fault | What it proves |
|---|---|---|
| `catalog-errors` | 30% of reservations return 500 | Retries + idempotency hide transient errors |
| `catalog-slow` | 50% of reservations take 2.5 s | Timeouts bound latency; timeout budgets down the chain |
| `catalog-down` | catalog container stopped | Stale cache for browsing, circuit breaker fails checkout fast |
| `postgres-pause` | database frozen | What a DB stall does, and how fast we recover |
| `k8s-pod-kill` | Chaos Mesh kills a catalog pod every 30 s | Replicas + readiness + PDB keep the service up |
| `k8s-network-delay` | Chaos Mesh adds 300 ms to catalog | Same as catalog-slow, at the network layer |
