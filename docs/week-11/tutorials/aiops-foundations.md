# AIOps foundations: anomaly detection and event correlation

"AIOps" covers two different things that get sold together:

1. **Statistical / ML operations analytics** (since ~2016): anomaly detection on metrics, event
   correlation and noise reduction, forecasting, log pattern mining. Mostly classic statistics.
2. **LLM-assisted operations** (since ~2023): summarising incidents, explaining alerts, drafting
   comms and postmortems, triaging tickets and logs, answering questions over runbooks.

Both are tools for people, not replacements. The SRE question is always the same: does it reduce
toil or time to restore without adding risk, and how do we know?

## Anomaly detection

An anomaly is "unlike the recent past, given what time it is". Most production metrics have
**seasonality** (daily and weekly cycles), **trend** (growth), and **noise**. A detector models the
expected value and scores the distance from it.

| Detector | Expected value | Spread | Good for | Fails at |
|---|---|---|---|---|
| Static threshold | a constant | none | hard limits (disk 90%, cert < 14 days) | anything with a daily cycle |
| Rolling z-score | mean of last N points | std dev of last N | flat metrics | outliers inflate the std dev; the incident becomes "normal" |
| MAD | median of last N | median absolute deviation × 1.4826 | flat metrics with spikes | seasonality |
| EWMA | exponentially weighted mean | EW variance | slowly drifting metrics | adapts to the incident unless frozen |
| Seasonal | same time on previous days/weeks | spread of recent residuals | request rates, business metrics | slow leaks; holidays; the first days of history |
| Forecasting (Holt-Winters, Prophet) | model with trend + seasonality | prediction interval | capacity planning | complexity, retraining |
| ML (isolation forest, autoencoders) | learned | learned | many correlated signals | explainability, labelled data |

Our benchmark ([aiops/reports/anomaly-detection.md](../../../aiops/reports/anomaly-detection.md))
shows the classic results on two weeks of synthetic traffic with five incidents: static thresholds
fire every night and miss partial outages; rolling statistics learn the incident as normal; the
seasonal detector finds 4 of 5 with no false alerts. None of them sees a slow 15% leak: that's what
SLO burn-rate alerts over longer windows (week 5) are for.

### Seasonal detection in PromQL

```promql
# expected: the same 5 minutes on each of the last 3 days
baseline = (x offset 1d + x offset 2d + x offset 3d) / 3
residual = x - baseline
score    = (residual - avg_over_time(residual[12h])) / stddev_over_time(residual[12h])
```

Notes: use recording rules (the offsets are evaluated every interval); a floor on the std dev
avoids division by near-zero on flat series; with weeks of history, `offset 1w` handles weekdays vs
weekends better; holidays break any seasonal model (annotate them, or silence).

### Alerting on anomalies

- Anomalies are **tickets**, not pages. A page should mean users are hurting (SLO burn).
- Require duration (`for: 10m`) and minimum volume (score is meaningless at 0.01 req/s).
- Measure precision (alerts that were real) and recall (incidents found) on past incidents before
  turning one on. Tune the threshold on some incidents, check it on others.

## Event correlation

During an outage, every layer alerts: the broken dependency, its callers, the SLO, the circuit
breaker, the traffic anomaly. Twenty pages for one problem is noise that slows the response.

Three techniques, usually combined:

1. **Deduplication**: the same alert from many pods or repeated firings = one (Alertmanager
   `group_by`, the incident bot's groupKey).
2. **Time + topology**: alerts close in time *and* on connected services belong together. The
   dependency graph comes from a service catalogue, config (`aiops/topology.yaml`), or traces
   (Tempo's service-graph metrics `traces_service_graph_request_total{client,server}`).
3. **Causal ordering**: within a group, the deepest firing dependency is the likely root cause; its
   callers' alerts are symptoms. Alertmanager **inhibition rules** encode this statically
   ("if catalog is down, inhibit orders' error-rate alert").

`aiops/correlate.py` turns 9 alerts into 3 incidents with `catalog` as the root of the big one.

Where it goes wrong: shared dependencies not in the graph (DNS, the network, a cloud region),
a caller alerting before the real cause (the bug is in the caller's retry logic), cycles, stale
topology. That's why it *suggests* a root cause; the incident commander decides.

## Other AIOps capabilities worth knowing

- **Log pattern mining** (Drain algorithm, Loki's `pattern` parser): turns millions of lines into a
  few hundred templates; new templates after a deploy are a strong signal.
- **Forecasting** for capacity and cost: `predict_linear()` in PromQL for disks and certificates.
- **Change correlation**: "what changed?" is the first incident question; overlay deploys, config
  changes and feature flags on every dashboard (Grafana annotations from Argo CD).
- **Auto-remediation** (week 8): the action side, with guardrails.
