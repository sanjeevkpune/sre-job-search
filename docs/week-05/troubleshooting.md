# Week 5 troubleshooting scenarios

### 1. SLO dashboard shows "No data" for the 30d SLI
- The 30-day rate needs data across the window; a fresh Prometheus has only minutes. The recorded series appear once there is at least some data, but long windows are only meaningful after days. In the lab, judge with 5m/1h/6h.

### 2. Error ratio is "NaN" at night
- No traffic → 0/0. Run `make load`, or add synthetic probes. Never treat NaN as 100 %.

### 3. Burn-rate alert doesn't fire during a drill
- Error ratio below threshold: 14.4 × 0.005 = 7.2 % for shop-availability. An injected 5 % error rate fires only the 6x (3 %) page after the 6h/30m windows agree, which takes longer.
- `for:` still pending: check Prometheus → Alerts.
- Fault hit routes not in the SLI (`route=~"/api/.*"`): faults on `/` don't count.

### 4. Alert keeps firing after the fix
- The short window should drop within minutes. If it doesn't: the fault isn't actually cleared (`make fault-clear`), or a different SLO window pair is firing (check `long_window` label).

### 5. `slo/generate.py --check` fails in CI
- Someone edited `shop-slo.yml` by hand or changed the spec without regenerating. Run `make slo` and commit both files.

### 6. Latency SLI looks wrong (always 0 % or 100 % good)
- Threshold not equal to an existing bucket boundary: `le="0.3"` must exist in `LATENCY_BUCKETS`. Check with `http_request_duration_seconds_bucket{le="0.3"}`.
- Number formatting: `le="0.3"` vs `le="0.30"`. Prometheus normalises bucket labels; our histogram uses `0.3`.

### 7. Prometheus slow after adding SLO rules
- 30d/3d rates over raw counters are heavy. Lower evaluation frequency for long windows, compute them from recorded 5m ratios, or use Sloth/Pyrra which optimise this.

### 8. Checkout SLO burns while storefront SLO looks healthy
- Expected when only orders fails: checkout is ~10 % of storefront traffic. This is why journey SLOs exist. Look at `orders_total{result}` and dependency metrics.

### 9. Budget "remaining" is negative
- The SLO was missed in the window. Apply the policy (feature freeze for the service) and check the window: a single big incident 25 days ago will drop out in 5 days.

### 10. Team disputes whether an incident should count
- Go back to the SLO document's definitions and exclusions. If they don't answer it, update the document after the discussion, so the next dispute is settled by the text.
