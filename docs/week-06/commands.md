# Week 6 command reference: resilience patterns and chaos engineering

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `chaos/README.md` and the CI workflows. Earlier weeks: [1](../week-01/commands.md),
[2](../week-02/commands.md), [3](../week-03/commands.md), [4](../week-04/commands.md), [5](../week-05/commands.md).

- Experiments live in `chaos/experiments/*.yaml`; reports are written to `chaos/reports/`.
- ⚠️ marks commands that break things on purpose or remove capacity. Run them only on the lab.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make chaos EXP=<name>` ⚠️ | Runs one experiment against the local shop: checks steady state, injects the fault, watches, rolls back, writes a report. About 70 seconds. | `python3 chaos/run_experiment.py chaos/experiments/<name>.yaml` |
| `make chaos-dry EXP=<name>` | Prints the experiment's plan (hypothesis, fault, checks, rollback) without touching anything. Always run it first. | the same with `--dry-run` |
| `make chaos-test` | Unit-tests the runner and the resilience library, and validates every experiment file. | `python3 -m pytest -q -p no:cacheprovider chaos/tests apps/shopcommon/tests` |
| `make chaos-mesh` | Installs Chaos Mesh on the cluster and allows experiments in namespace `shop` only. | `helm repo add chaos-mesh https://charts.chaos-mesh.org`, `helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh --create-namespace -f chaos/chaos-mesh/values.yaml --wait`, `kubectl annotate ns shop chaos-mesh.org/inject=enabled --overwrite` |
| `make fis-start` ⚠️ | Starts the AWS Fault Injection Service experiment that terminates a node (needs `enable_fis=true` applied). | `aws fis start-experiment --region ap-south-1 --experiment-template-id $(terraform -chdir=infra/envs/lab output -raw fis_node_termination_template_id)` |

### Experiments

| Command | Fault |
|---|---|
| `make chaos EXP=catalog-errors` | catalog returns errors on half its requests: does the circuit breaker open, and does checkout fail gracefully? |
| `make chaos EXP=catalog-slow` | catalog gets slow: do timeouts keep orders fast? |
| `make chaos EXP=catalog-down` | catalog stops: does the shop degrade instead of failing completely? |
| `make chaos EXP=postgres-pause` | the database freezes: what happens to orders in flight? |
| `make chaos EXP=k8s-pod-kill` | (Kubernetes) Chaos Mesh kills a shop pod: does the PodDisruptionBudget and replica count keep it serving? |
| `make chaos EXP=k8s-network-delay` | (Kubernetes) adds network delay to catalog pods. |

Combinations used: `make kind-up kind-deploy chaos-mesh` (free local cluster with Chaos Mesh), `make up` or `make obs-up` (to watch dashboards while it runs).

---

## 2. Resilience code and config

| Command | What it does |
|---|---|
| `cd apps/orders && pytest -q -k partial` | Runs only the tests whose names contain "partial" (`-k` filters by name): the partial-failure handling in orders. |
| `git show week-05:apps/frontend/app/main.py \| grep -A3 "async def place_order"` | Shows how a function looked last week, without switching branch. Compare it with this week's version (timeouts, retries). |
| `helm template x deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml \| grep -A12 "kind: PodDisruptionBudget"` | Renders the chart and shows the PodDisruptionBudgets it now creates. |

---

## 3. Local (Docker) fault handling

| Command | What it does |
|---|---|
| `docker compose ... stop catalog` / `docker compose ... start catalog` | What `catalog-down` does, and how to undo it by hand if the runner was interrupted. Use the compose `-f` files from `make obs-up`. |
| `docker pause postgres` / `docker compose ... unpause postgres` | Freezes the database process (connections hang rather than fail) and resumes it. |
| `make fault-clear` | Removes injected errors and latency if an experiment stopped halfway. |

---

## 4. Chaos Mesh (Kubernetes)

| Command | What it does |
|---|---|
| `kubectl -n chaos-mesh get pods` | Is Chaos Mesh running? |
| `kubectl apply -f chaos/chaos-mesh/network-delay-catalog.yaml` ⚠️ | Starts a NetworkChaos experiment: delay on catalog's traffic. |
| `kubectl -n shop get networkchaos` | Active network experiments. |
| `kubectl -n shop describe networkchaos network-delay-catalog` | Which pods it was injected into (Events at the bottom). |
| `kubectl apply -f chaos/chaos-mesh/stress-orders.yaml` ⚠️ | CPU stress on orders, to see the autoscaler react. |
| `kubectl -n shop describe podchaos <name>` | Status and events of a pod-kill experiment. |
| `kubectl delete podchaos --all` | Stops every pod-chaos experiment in the namespace (the emergency stop). |
| `kubectl -n shop port-forward svc/frontend 8080:80` | Opens the shop locally to watch it during the experiment. |
| `kubectl -n shop get pods -w` | Watches pods die and come back. |

---

## 5. Capacity: PDB, HPA, draining nodes

| Command | What it does |
|---|---|
| `kubectl get pdb -A` / `kubectl -n shop get pdb` | PodDisruptionBudgets. `ALLOWED DISRUPTIONS` must be at least 1, or a node drain blocks forever. |
| `kubectl -n shop get hpa` / `kubectl -n shop get hpa -w` | Autoscalers. `TARGETS` must not be `<unknown>` (that means no metrics-server). `-w` watches it scale. |
| `kubectl get apiservice v1beta1.metrics.k8s.io` | Is the metrics API available? The HPA needs it. |
| `helm install metrics-server ...` | Installs metrics-server if the cluster lacks it (kind does). |
| `kubectl -n shop get pods -o wide` | The NODE column: are replicas on different nodes? Two on one node means one node loss takes both. |
| `kubectl get nodes -L topology.kubernetes.io/zone` | Which zone each node is in. |
| `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --dry-run=server` | Shows what a drain would evict, and whether a PDB would block it, without doing it. |
| `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` ⚠️ | Evicts every pod from a node (as an upgrade would). DaemonSet pods stay; `emptyDir` data is lost. |
| `kubectl uncordon <node>` | Lets pods be scheduled on the node again after a drain. |
| `kubectl get nodes -w` | Watches nodes go `NotReady` and new ones join during the FIS experiment. |

---

## 6. AWS Fault Injection Service (FIS)

| Command | What it does |
|---|---|
| `terraform -chdir=infra/envs/lab apply -var enable_fis=true` | Creates the FIS experiment template and its role. |
| `make fis-start` ⚠️ | Starts the node-termination experiment. |
| `aws fis list-experiments --query 'experiments[].{id:id,state:state.status}'` | Experiments and their state. |
| `aws fis get-experiment --id <id>` | Details of one run, including why it stopped. |
| `aws fis stop-experiment --id <id>` | Emergency stop. |
| `terraform -chdir=infra/envs/lab apply -var enable_fis=false` | Removes the FIS templates when you're done. |

---

## 7. CI

| Command | Where | What it does |
|---|---|---|
| `pytest -q apps/shopcommon/tests` | `ci.yml` | Tests the shared resilience library (timeouts, retries, circuit breaker). |
| `pip install pyyaml pytest` and `pytest -q chaos/tests` | `validate.yml`, `chaos` job | Tests the chaos runner and validates experiment files. |
| `python3 -c "import sys, yaml; [list(yaml.safe_load_all(open(f))) for f in sys.argv[1:]]" chaos/chaos-mesh/*.yaml` | `validate.yml` | Checks every Chaos Mesh manifest is valid YAML. |
