# chaos/

Chaos engineering for the sre-shop (week 6).

| Path | What |
|---|---|
| `run_experiment.py` | Runner: steady state → inject → observe (with abort) → rollback → recovery → markdown report |
| `experiments/` | One YAML per experiment. Format and list: [experiments/README.md](experiments/README.md) |
| `chaos-mesh/` | Chaos Mesh Helm values and Kubernetes chaos objects (pod kill, network delay, CPU stress) |
| `reports/` | Generated run reports and the week-6 summary: [reports/README.md](reports/README.md) |
| `tests/` | Runner unit tests; also checks every experiment file is valid |

AWS FIS (node termination) lives in Terraform: `infra/envs/lab/fis.tf`.

```bash
make up                         # or make obs-up for dashboards while it runs
make chaos-dry EXP=catalog-errors
make chaos EXP=catalog-errors   # ~70 s, writes chaos/reports/<date>-catalog-errors.md
make chaos-test
```

Rules this folder follows:

1. No experiment without a written hypothesis and a steady state that is met **before** injecting.
2. Smallest blast radius that answers the question (one route, one service, one pod).
3. Every injection has a rollback, and the runner runs it no matter what (abort, Ctrl-C, crash).
4. An abort condition protects users: stop early if success drops below the limit.
5. A failed experiment is a success if it found something. Write it up, fix, re-run.
