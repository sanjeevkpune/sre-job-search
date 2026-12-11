# Week 5 command reference: SLIs, SLOs, error budgets, burn-rate alerts

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile` and the CI workflow `validate.yml`, plus the PromQL that the SLO rules are built from.
Earlier weeks: [1](../week-01/commands.md), [2](../week-02/commands.md), [3](../week-03/commands.md), [4](../week-04/commands.md).

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make slo` | Regenerates the SLO recording rules and burn-rate alerts from `slo/specs/shop.yaml`, and rebuilds the dashboards (including the SLO dashboard). | `python3 slo/generate.py`, then `python3 observability/grafana/build_dashboards.py` |
| `make slo-test` | Unit-tests the generator and the burn-rate alerts. | `python3 -m pytest -q -p no:cacheprovider slo/tests`, then `promtool test rules observability/prometheus/tests/slo.test.yml` |
| `make budget` | Error-budget calculator. `SLO=` is the objective in percent; `ARGS=` passes extra options. | `python3 slo/budget.py <SLO> <ARGS>` |

### `slo/budget.py` options

| Command | What it prints |
|---|---|
| `make budget SLO=99.9` | The budget as a share of events, and as full-outage minutes per 30 days, per week and per day. |
| `make budget SLO=99.9 ARGS="--burn 14.4"` | Also: at 14.4x burn, the whole 30-day budget is gone in 50 hours. |
| `python3 slo/budget.py 99.5 --bad 120 --total 100000` | Also: how much budget is left (and OK / LOW / EXHAUSTED per the error-budget policy). |
| `python3 slo/budget.py 99.9 --window-days 28` | Same maths for a 28-day window. |

### `slo/generate.py`

| Command | What it does |
|---|---|
| `python3 slo/generate.py` | Writes `deploy/helm/sre-shop/files/prometheus/shop-slo.yml` from the specs. |
| `python3 slo/generate.py --check` | Fails if the committed rules don't match the specs. CI runs this, so nobody edits the generated file by hand. |

---

## 2. Drills from the guide

| Command | What it does |
|---|---|
| `make obs-up load` | Starts the local stack and generates traffic in one go. |
| `make load RPS=10 DURATION=3600` | An hour of traffic, so the 1 h burn-rate window fills. |
| `make fault SVC_PORT=8001 BODY='{"error_rate":0.5,"route":"/products"}'` | Half of catalog's product-list requests fail: a fast burn. Watch the page alert fire. |
| `make fault SVC_PORT=8080 BODY='{"latency_ms":400,"latency_rate":0.05}'` | 5% of frontend requests over 300 ms against a 1% latency budget: a 5x burn. Which alert fires, and when? |
| `make fault-clear` | Removes the faults. Note how long the alert keeps firing afterwards (the long window). |
| `make up addons monitoring` | The same on EKS. |

---

## 3. The PromQL behind the SLOs

| Expression | What it is |
|---|---|
| `burn rate = error ratio over a window / (1 − SLO)` | How fast the budget is being spent. 1 = exactly on budget for the window; 14.4 = a 30-day budget gone in 50 hours. |
| `(sum(rate(<bad>[1h])) or vector(0)) / sum(rate(<total>[1h]))` | The SLI error ratio for one window. `or vector(0)` gives 0 instead of "no data" when there are no errors. Recorded as `slo:sli_error:ratio_rate1h` (and 5m, 30m, 2h, 6h, 1d, 3d, 30d). |
| `slo:sli_error:ratio_rate1h{slo="shop-availability"} > 0.072 and slo:sli_error:ratio_rate5m{slo="shop-availability"} > 0.072` | The page alert: 14.4 × 0.005 budget, over both a long (1 h) and short (5 m) window. The long window proves it's real; the short one makes it stop soon after the fix. |
| `slo:sli_error:ratio_rate30d` | Error ratio over the whole SLO window, for the "budget remaining" panel. |

---

## 4. Other tools

| Command | What it does |
|---|---|
| `sloth generate -i slo/sloth/shop-sloth.yaml` | Sloth, an open-source SLO generator: turns the same SLOs (kept in its format in `slo/sloth/`) into Prometheus rules. Compare its output with ours. |
| `promtool test rules observability/prometheus/tests/slo.test.yml` | Feeds made-up error series in and checks which burn-rate alerts fire and when. |

---

## 5. CI (`validate.yml`, new `slo` job)

| Command | What it does |
|---|---|
| `pip install pyyaml pytest` | Installs what the generator and tests need. |
| `python3 slo/generate.py --check` | Fails if the generated rules are out of date. Fix with `make slo` and commit. |
| `pytest -q slo/tests` | Runs the generator and budget tests. |

The week-1 steps (`terraform fmt -check`, `terraform validate`, kubeconform) still run in the same workflow.
