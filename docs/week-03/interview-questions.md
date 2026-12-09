# Week 3 interview questions with model answers

**1. What are the four golden signals? RED vs USE?**
Latency, traffic, errors, saturation. RED (rate, errors, duration) is for request-driven services; USE (utilisation, saturation, errors) is for resources like CPU, memory, disks, connection pools. I use RED on every service and USE on what it runs on, plus business metrics.

**2. Counter vs gauge vs histogram?**
A counter only increases (requests, errors) and is queried with `rate`/`increase`. A gauge goes up and down (memory, queue depth, in-flight). A histogram counts observations into buckets so you can compute percentiles across instances with `histogram_quantile`.

**3. Why do we use `rate()` on counters, and why `sum(rate())` and not `rate(sum())`?**
Counters are cumulative and reset on restart; `rate` gives the per-second increase and handles resets. Summing first would hide individual resets and produce false drops or spikes, so rate each series, then aggregate.

**4. Why percentiles instead of averages for latency?**
Averages hide the tail. If 95 % of requests take 50 ms and 5 % take 5 s, the average looks fine while one in twenty users waits 5 seconds. p95/p99 show the experience of the slow minority, which is often your heaviest users.

**5. What is cardinality and how have you seen it go wrong?**
The number of unique time series. Every label combination is a series held in memory. Putting user IDs, order IDs or raw URLs in labels can create millions of series and OOM Prometheus. I use route templates, bounded labels, and watch `prometheus_tsdb_head_series` and top-series queries.

**6. How do you compute p95 latency from a histogram in PromQL?**
`histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[5m])))`. Keep `le` in the aggregation. The result is interpolated within a bucket, so bucket boundaries should sit near the thresholds you care about.

**7. What makes a good alert?**
It reflects user pain (symptom), is actionable and urgent, has a clear owner and a runbook, and fires rarely enough that people trust it. Low-urgency issues become tickets. Use minimum-traffic guards and `for:` to avoid flapping.

**8. Symptom-based vs cause-based alerting?**
Symptoms: error rate, latency, availability as users see them. Causes: CPU, disk, a pod restart. Page on symptoms because many causes don't hurt users and new failure modes always show up as symptoms. Use cause metrics on dashboards and for tickets, plus a few cause alerts for things that will definitely hurt soon (disk full in 4 h, certificate expiring).

**9. What does Alertmanager do that Prometheus doesn't?**
Grouping, deduplication, routing by labels to receivers, inhibition (suppress symptoms when the root cause alert fires), silences, and repeat/throttle timing. Prometheus only evaluates rules and sends alerts.

**10. How would you reduce alert fatigue in a team that gets 200 alerts a day?**
Measure first: count by alert, actionability and time to acknowledge. Delete or downgrade non-actionable alerts, convert cause alerts to symptom/SLO alerts, add grouping and inhibition, fix the top noisy root causes, make each remaining alert have a runbook and an owner, and review monthly. **Your story:** a noisy alert you killed or fixed.

**11. How do you test alerts?**
`promtool test rules` with synthetic series that assert alerts fire, and do not fire, at the right times; run in CI. Then game days that cause real failures and confirm the alert, route and runbook work end to end.

**12. Pull vs push monitoring?**
Prometheus pulls: it knows when a target is down (`up == 0`), targets stay simple, and you control scrape load. Push (Pushgateway, StatsD, OTLP push) suits short-lived jobs and targets behind NAT. In Kubernetes, service discovery makes pull easy.

**13. How do you monitor the monitoring?**
Prometheus self-metrics (rule evaluation failures, dropped notifications, scrape failures), an always-firing Watchdog alert routed to an external dead man's switch, and a second independent check (e.g. synthetic probes from outside like CloudWatch Synthetics or blackbox exporter).

**14. Prometheus long-term storage on AWS?**
Remote write to Amazon Managed Service for Prometheus, or Thanos/Mimir with S3. Local retention stays short. Grafana queries the long-term store for capacity planning and SLO reports.

**15. How do you show what changed when a graph spikes?**
Deployment annotations on dashboards (we derive them from `app_info` version changes), Argo CD history, CloudTrail for infra changes. Most incidents follow a change.

**16. Your dashboard shows errors at 0 % but customers complain. Possible reasons?**
The failure isn't an HTTP 5xx (wrong data, 200 with an error body, frontend JavaScript failing), the errors happen before your instrumentation (load balancer, DNS, CDN), or the metric is missing (target down, so `rate` returns nothing; graphs show "no data", not 0). Add synthetic checks, business metrics (our orders-despite-traffic alert), and load-balancer metrics.

**17. Recording rules: why?**
Faster dashboards, consistent definitions between dashboards and alerts, and cheaper long-range queries. Name them `level:metric:operations`.

**18. With 15 years in support, how does this change how you'd work?**
Instead of waiting for tickets, I'd define what "healthy" means in numbers, see degradation before customers report it, and turn every recurring ticket into either a dashboard panel, a better alert, or an automated fix.
