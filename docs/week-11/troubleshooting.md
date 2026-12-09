# Week 11 troubleshooting scenarios

### 1. `ShopTrafficAnomaly` never fires, even during an outage
- Fewer than 3 days of history: the `offset 1d/2d/3d` baseline is empty, so the score is empty.
  `service:http_requests:rate5m:baseline_3d` must return data.
- Baseline below the minimum traffic (`> 0.1` req/s): the lab with no load. Run `make load` for days, or lower it.
- The outage is in the frontend's *callers* (users can't reach it): the frontend sees less traffic, but
  if the drop is gradual the 12 h residual spread absorbs it. Check the score directly in Explore.

### 2. `ShopTrafficAnomaly` fires every morning / every Monday
- Ramp-up times shift day to day, or weekdays differ from weekends. Use `offset 1w` baselines once you
  have weeks of data, raise the threshold or `for:`, or silence the known pattern with an end time.

### 3. Anomaly score is NaN or +Inf
- Division by a zero std dev on a flat series: the rule floors the denominator at 5% of the baseline.
  If you changed the rule, keep a floor.
- Missing series in one of the offsets (a service renamed or added recently).

### 4. promtool test for the anomaly rules is flaky
- Don't template `$value` into annotations you assert on: the value at the moment of evaluation can
  differ by a step between runs. Assert on labels, or keep annotations value-free (ours are).

### 5. `anomaly.py --prometheus` prints nothing
- The range query returned less than the detector's warm-up (3 days for seasonal). Use `--hours 96` or more.
- The query returns several series: wrap it in `sum(...)` or select one service.

### 6. Correlation merges unrelated alerts
- Two services relate only if one calls the other, directly or through others. Siblings that share a
  dependency (orders and incidentbot both use postgres) do not. So check `topology.yaml` for edges that
  don't exist, and check the time window (`--window-min`): too long and separate problems merge.

### 7. Correlation picks the wrong root cause
- A dependency is missing from the graph (DNS, network, an external API): the deepest *known* service
  gets blamed. Add it. Or the caller alerted first because the bug is in the caller (bad retry
  logic, bad deploy): the reason line says "a caller alerted first, check the timeline".

### 8. `--topology-from` returns an empty graph
- Tempo's metrics generator isn't writing service-graph metrics: check
  `traces_service_graph_request_total` in Prometheus; it needs `metricsGenerator.processors: [service-graphs]`
  and remote write to Prometheus (week 4 values). Spans need `peer.service` or client/server span kinds.

### 9. Live LLM call fails with authentication error
- No credentials: `ant auth login`, or export `ANTHROPIC_API_KEY`. An empty `ANTHROPIC_API_KEY=` set
  in your shell can shadow a valid login profile; unset it.

### 10. `could not reach the API`
- Corporate proxy: set `HTTPS_PROXY`; the SDK honours it. Firewalls may block the API host.

### 11. `schema check failed` or invalid JSON
- The prompt's `output_schema` changed and the code expects old fields, or structured output was
  turned off. `python3 aiops/promptlib.py check` validates schemas; keep objects closed
  (`additionalProperties: false`, all properties required).

### 12. `output hit max_tokens`
- Long input (thousands of log lines) and a long answer. Pre-filter logs with LogQL, raise `max_tokens`
  for that prompt, or split the job (per service, per 10 minutes).

### 13. `the model declined`
- Rare with operational content; security-tool output (exploit names, payloads in WAF logs) can trigger
  it. The fallback setting retries on another model; if it still declines, summarise the logs with
  LogQL first and send the patterns instead of raw payloads.

### 14. Redaction removed something you needed (or missed something)
- Over-redaction: long numeric ids that pass the Luhn check look like cards; IPs you need for triage
  (`redact(text, keep_ips=True)` keeps them when policy allows). Under-redaction: add a pattern and a
  test in `aiops/tests/test_aiops.py`. Regex redaction is a floor: also send fewer fields.

### 15. Classification accuracy is great in the eval, poor in production
- The eval set doesn't look like real tickets (ours is small and hand-written), or the rules/prompt
  were tuned on the same set (the keyword baseline is). Sample real tickets weekly, label them, keep a
  held-out set, track agreement with agents' corrections.

### 16. Prompt caching shows no cache reads
- The system prompt is below the minimum cacheable size, or something in the prefix changes per call
  (a timestamp, a request id). Keep variable data in the user message, after the cached part.
