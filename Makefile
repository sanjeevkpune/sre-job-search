# sre-lab: one-command build and teardown.
# Usage: make help
SHELL       := /bin/bash
LAB_DIR     := infra/envs/lab
BOOT_DIR    := infra/bootstrap
REGION      ?= ap-south-1
CLUSTER     ?= sre-lab

.PHONY: help tools bootstrap init plan up kubeconfig down cost hello hello-clean broken broken-clean kind-up kind-down fmt validate \
        test lint compose-up compose-down smoke addons argocd-app kind-images kind-deploy helm-lint \
        obs-up obs-down load monitoring grafana dashboards rules-test \
        logging-tracing fault fault-clear \
        slo slo-test budget \
        chaos chaos-dry chaos-test chaos-mesh fis-start \
        incidents incident-drill oncall am-test \
        runbook-lint sla tickets ticket-report \
        showback cost-report tag-check finops-test opencost opencost-ui \
        karpenter nodes rightsize estimate savings-report nodes-sleep nodes-wake \
        ai-test ai-anomaly ai-correlate prompts prompt ai-eval \
        capstone-test rag rag-ask rag-eval triage triage-serve mcp mcp-smoke

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

tools: ## Check that required tools are installed
	./scripts/check-tools.sh

bootstrap: ## One-time: state bucket, budget, CloudTrail (local state)
	cd $(BOOT_DIR) && terraform init && terraform apply

init: ## terraform init for the lab (needs infra/envs/lab/backend.hcl)
	cd $(LAB_DIR) && terraform init -backend-config=backend.hcl

plan: ## Show what `make up` would change
	cd $(LAB_DIR) && terraform plan -out=lab.tfplan

up: init ## Build VPC + EKS (about 15-20 min), then configure kubectl
	cd $(LAB_DIR) && terraform apply -auto-approve
	$(MAKE) kubeconfig

kubeconfig: ## Point kubectl at the cluster
	aws eks update-kubeconfig --name $(CLUSTER) --region $(REGION)
	kubectl get nodes -o wide

down: ## Destroy everything in the lab stack (do this every evening)
	-kubectl delete namespace hello --ignore-not-found --wait=true
	-kubectl -n argocd delete application sre-shop --ignore-not-found --wait=true
	-kubectl delete namespace shop --ignore-not-found --wait=true   # removes the ALB before the VPC goes
	# Week 10: Terraform does not know about instances Karpenter launched. Remove the NodePool so
	# Karpenter terminates them now; otherwise they keep billing and block the VPC from deleting.
	-kubectl delete nodepools --all --wait=true
	cd $(LAB_DIR) && terraform destroy -auto-approve

cost: ## List anything still running that costs money by the hour
	./scripts/cost-guard.sh $(REGION)

hello: ## Deploy the week-1 hello app
	kubectl apply -f k8s/week01/namespace.yaml -f k8s/week01/deployment.yaml -f k8s/week01/service.yaml
	kubectl -n hello rollout status deploy/hello --timeout=120s

hello-clean: ## Remove the hello app
	kubectl delete namespace hello --ignore-not-found

broken: ## Deploy the 5 broken scenarios for troubleshooting practice
	kubectl apply -f k8s/week01/namespace.yaml -f k8s/week01/broken/

broken-clean: ## Remove the broken scenarios
	kubectl delete -f k8s/week01/broken/ --ignore-not-found

kind-up: ## Free local cluster with kind (no AWS)
	kind create cluster --config k8s/kind-config.yaml

kind-down: ## Delete the local kind cluster
	kind delete cluster --name sre-lab

fmt: ## Format all Terraform
	terraform fmt -recursive infra

validate: ## Validate Terraform without a backend
	cd $(BOOT_DIR) && terraform init -backend=false -input=false >/dev/null && terraform validate
	cd $(LAB_DIR) && terraform init -backend=false -input=false >/dev/null && terraform validate

# ---------------------------------------------------------------- week 2: the shop
SERVICES := catalog orders frontend incidentbot
VENV     ?= .venv

$(VENV)/bin/python:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q pytest ruff -e apps/shopcommon $(foreach s,$(SERVICES),-r apps/$(s)/requirements.txt)

lint: $(VENV)/bin/python ## Ruff lint all services
	$(VENV)/bin/ruff check apps

test: $(VENV)/bin/python ## Run unit tests for every service
	@for s in $(SERVICES); do echo "== $$s"; (cd apps/$$s && $(abspath $(VENV))/bin/python -m pytest -q -p no:cacheprovider) || exit 1; done

compose-up: ## Run the shop locally with Docker Compose (http://localhost:8080)
	docker compose -f deploy/compose/docker-compose.yml up --build -d
	@echo "Open http://localhost:8080"

compose-down: ## Stop the local shop (add -v to wipe the database)
	docker compose -f deploy/compose/docker-compose.yml down

smoke: ## End-to-end smoke test (BASE=http://localhost:8080)
	./scripts/smoke-test.sh $(BASE)

helm-lint: ## Lint and render the Helm chart
	helm lint deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml
	helm template sre-shop deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml >/dev/null

addons: ## Install AWS LB Controller + Argo CD on EKS
	./scripts/install-addons.sh

argocd-app: ## Register the sre-shop Argo CD Application
	kubectl apply -f deploy/argocd/sre-shop-app.yaml

kind-images: ## Build images and load them into kind
	@for s in $(SERVICES); do docker build -q -f apps/Dockerfile --build-arg SERVICE=$$s -t sre-shop/$$s:local apps && kind load docker-image sre-shop/$$s:local --name sre-lab; done

kind-deploy: kind-images ## Deploy the shop to kind with Helm
	helm upgrade --install sre-shop deploy/helm/sre-shop -n shop --create-namespace -f deploy/helm/sre-shop/values-kind.yaml --wait
	@echo "kubectl -n shop port-forward svc/frontend 8080:80  ->  http://localhost:8080"

# ---------------------------------------------------------------- week 3: metrics
COMPOSE_OBS := docker compose -f deploy/compose/docker-compose.yml -f deploy/compose/docker-compose.observability.yml

obs-up: ## Local shop + Prometheus + Grafana + Alertmanager
	$(COMPOSE_OBS) up -d --build
	@echo "Grafana http://localhost:3000  Prometheus http://localhost:9090  Alertmanager http://localhost:9093"

obs-down: ## Stop the local shop and observability stack
	$(COMPOSE_OBS) --profile load down

load: ## Generate traffic (RPS=5 DURATION=300 BASE=http://localhost:8080)
	python3 scripts/loadgen.py --base $(or $(BASE),http://localhost:8080) --rps $(or $(RPS),5) --duration $(or $(DURATION),300)

dashboards: ## Regenerate Grafana dashboard JSON from observability/grafana/build_dashboards.py
	python3 observability/grafana/build_dashboards.py

rules-test: ## Check and unit-test Prometheus rules (needs promtool)
	promtool check rules deploy/helm/sre-shop/files/prometheus/*.yml
	@for t in observability/prometheus/tests/*.test.yml; do promtool test rules $$t || exit 1; done

monitoring: ## Install kube-prometheus-stack on the cluster
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null
	helm repo update >/dev/null
	helm upgrade --install kps prometheus-community/kube-prometheus-stack -n monitoring --create-namespace \
	  -f observability/k8s/kube-prometheus-stack-values.yaml --wait --timeout 10m

grafana: ## Port-forward Grafana from the cluster (http://localhost:3000, admin / admin-lab-only)
	kubectl -n monitoring port-forward svc/kps-grafana 3000:80

# ---------------------------------------------------------------- week 4: logs + traces
logging-tracing: ## Install Loki, Tempo, OTel Collector and Alloy on the cluster
	helm repo add grafana https://grafana.github.io/helm-charts >/dev/null
	helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts >/dev/null
	helm repo update >/dev/null
	helm upgrade --install loki grafana/loki -n monitoring -f observability/k8s/loki-values.yaml --wait
	helm upgrade --install tempo grafana/tempo -n monitoring -f observability/k8s/tempo-values.yaml --wait
	helm upgrade --install otel-collector open-telemetry/opentelemetry-collector -n monitoring -f observability/k8s/otel-collector-values.yaml --wait
	helm upgrade --install alloy grafana/alloy -n monitoring -f observability/k8s/alloy-values.yaml --wait
	kubectl apply -f observability/k8s/grafana-datasources.yaml

# Fault drills against the local compose stack (ADMIN_TOKEN=drill-token there).
#   make fault SVC_PORT=8001 BODY='{"latency_ms":1500,"latency_rate":0.5}'
fault: ## Inject a fault into a local service (SVC_PORT, BODY)
	curl -s -X PUT localhost:$(SVC_PORT)/admin/faults -H "x-admin-token: drill-token" -H 'content-type: application/json' -d '$(BODY)'; echo

fault-clear: ## Remove injected faults from all local services
	@for p in 8080 8001 8002; do curl -s -X DELETE localhost:$$p/admin/faults -H "x-admin-token: drill-token" >/dev/null; done; echo cleared

# ---------------------------------------------------------------- week 5: SLOs
slo: ## Regenerate SLO recording rules + burn-rate alerts from slo/specs
	python3 slo/generate.py
	python3 observability/grafana/build_dashboards.py

slo-test: ## Unit-test the SLO generator and the burn-rate alerts
	python3 -m pytest -q -p no:cacheprovider slo/tests
	promtool test rules observability/prometheus/tests/slo.test.yml

budget: ## Error budget maths, e.g. make budget SLO=99.9 ARGS="--burn 14.4"
	python3 slo/budget.py $(or $(SLO),99.9) $(ARGS)

# ---------------------------------------------------------------- week 6: resilience and chaos
EXP ?= catalog-errors
chaos: ## Run a chaos experiment against the local shop (EXP=catalog-errors|catalog-slow|catalog-down|postgres-pause)
	python3 chaos/run_experiment.py chaos/experiments/$(EXP).yaml

chaos-dry: ## Print an experiment's plan without touching anything (EXP=...)
	python3 chaos/run_experiment.py chaos/experiments/$(EXP).yaml --dry-run

chaos-test: ## Unit-test the chaos runner and validate every experiment file
	python3 -m pytest -q -p no:cacheprovider chaos/tests apps/shopcommon/tests

chaos-mesh: ## Install Chaos Mesh on the cluster and allow experiments in namespace shop
	helm repo add chaos-mesh https://charts.chaos-mesh.org && helm repo update chaos-mesh
	helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh --create-namespace \
	  -f chaos/chaos-mesh/values.yaml --wait
	kubectl annotate ns shop chaos-mesh.org/inject=enabled --overwrite

fis-start: ## Start the AWS FIS node-termination experiment (needs enable_fis=true applied)
	aws fis start-experiment --region $(REGION) \
	  --experiment-template-id $$(terraform -chdir=$(LAB_DIR) output -raw fis_node_termination_template_id)

# ---------------------------------------------------------------- week 7: incident management
incidents: ## List incidents from the local incident-bot (http://localhost:8090)
	python3 scripts/inc.py list

oncall: ## Who is on call now
	python3 scripts/inc.py oncall

incident-drill: ## End-to-end drill: fault -> page -> incident (then follow the printed steps)
	./scripts/incident-drill.sh start

AMTOOL ?= amtool
am-test: ## Check Alertmanager config and routing (needs amtool on PATH)
	$(AMTOOL) check-config observability/alertmanager/alertmanager.yml
	$(AMTOOL) config routes test --config.file=observability/alertmanager/alertmanager.yml --verify.receivers=oncall-page severity=page alertname=ShopServiceDown
	$(AMTOOL) config routes test --config.file=observability/alertmanager/alertmanager.yml --verify.receivers=fallback severity=page notify=fallback
	$(AMTOOL) config routes test --config.file=observability/alertmanager/alertmanager.yml --verify.receivers=oncall-ticket severity=ticket

# ---------------------------------------------------------------- week 8: support operating model
runbook-lint: ## Every alert links to an existing runbook with the required sections
	python3 scripts/lint_runbooks.py

sla: ## Business-hours SLA clock, e.g. make sla OPENED="2026-12-11 17:30" PRIORITY=P3
	python3 support/sla.py "$(OPENED)" $(or $(PRIORITY),P3)

tickets: ## Generate the synthetic 6-month ticket dataset (support/data/tickets.csv)
	python3 support/tickets/generate_tickets.py

ticket-report: ## Support KPIs, SLA attainment, Pareto and automation candidates -> support/reports/
	python3 support/tickets/analyze_tickets.py support/data/tickets.csv --out support/reports/ticket-analysis.md

# ---------------------------------------------------------------- week 9: cost visibility
PROM ?= http://localhost:9090

showback: ## Cost per microservice report from Prometheus (PROM=http://localhost:9090), or SAMPLE=1 offline
	$(if $(SAMPLE),python3 finops/showback.py --sample finops/samples/prometheus-snapshot.json,python3 finops/showback.py --prometheus $(PROM))

cost-report: ## AWS bill by tag or service from Cost Explorer (GROUP=tag:Component|service MONTHS=3), SAMPLE=1 offline
	$(if $(SAMPLE),python3 finops/ce_report.py --sample finops/samples/ce-by-component.json,python3 finops/ce_report.py --group-by $(or $(GROUP),tag:Component) --months $(or $(MONTHS),3))

tag-check: ## Fail if the lab Terraform plan has AWS resources missing required tags
	terraform -chdir=infra/envs/lab plan -out=tf.plan -input=false
	terraform -chdir=infra/envs/lab show -json tf.plan > infra/envs/lab/plan.json
	python3 finops/tag_check.py infra/envs/lab/plan.json

finops-test: ## Unit-test the showback, Cost Explorer and tag-check scripts
	python3 -m pytest -q finops/tests

opencost: ## Install OpenCost on the cluster, reading the kps Prometheus
	helm repo add opencost https://opencost.github.io/opencost-helm-chart >/dev/null
	helm repo update >/dev/null
	helm upgrade --install opencost opencost/opencost -n opencost --create-namespace -f finops/opencost/values.yaml --wait

opencost-ui: ## Port-forward OpenCost (UI http://localhost:9090, API http://localhost:9003)
	kubectl -n opencost port-forward svc/opencost 9003 9090

# ---------------------------------------------------------------- week 10: cost optimisation
KARPENTER_VERSION ?= 1.15.1
CLUSTER ?= sre-lab

karpenter: ## Install Karpenter + the shop NodePool (needs enable_karpenter=true applied)
	helm upgrade --install karpenter oci://public.ecr.aws/karpenter/karpenter --version $(KARPENTER_VERSION) \
	  -n kube-system \
	  --set settings.clusterName=$(CLUSTER) \
	  --set settings.interruptionQueue=$$(terraform -chdir=infra/envs/lab output -raw karpenter_queue_name) \
	  --set nodeSelector."karpenter\.sh/controller"=true \
	  --set dnsPolicy=Default \
	  --set controller.resources.requests.cpu=100m --set controller.resources.requests.memory=256Mi \
	  --wait
	CLUSTER_NAME=$(CLUSTER) envsubst < k8s/karpenter/nodepool.yaml | kubectl apply -f -

nodes: ## Nodes with capacity type, instance type, arch and zone
	kubectl get nodes -L karpenter.sh/capacity-type,eks.amazonaws.com/capacityType,node.kubernetes.io/instance-type,kubernetes.io/arch,topology.kubernetes.io/zone

rightsize: ## Request recommendations from 7 days of usage (PROM=http://localhost:9090), SAMPLE=1 offline
	$(if $(SAMPLE),python3 finops/rightsize.py --sample finops/samples/usage-7d.json,python3 finops/rightsize.py --prometheus $(PROM))

estimate: ## Monthly AWS estimate for a scenario, e.g. make estimate SCENARIO=finops/scenarios/after.yaml
	python3 finops/estimate.py $(or $(SCENARIO),finops/scenarios/before.yaml)

savings-report: ## Before/after cost report -> finops/reports/before-after.md
	python3 finops/savings_report.py --out finops/reports/before-after.md

nodes-sleep: ## Scale the shop and node group to 0 (control plane + NAT still cost; `make down` stops everything)
	kubectl -n shop scale deploy --all --replicas=0   # Karpenter consolidates its now-empty nodes away
	sleep 180
	aws eks update-nodegroup-config --cluster-name $(CLUSTER) \
	  --nodegroup-name $$(aws eks list-nodegroups --cluster-name $(CLUSTER) --query 'nodegroups[0]' --output text) \
	  --scaling-config minSize=0,maxSize=4,desiredSize=0

nodes-wake: ## Scale the managed node group back to 1
	aws eks update-nodegroup-config --cluster-name $(CLUSTER) \
	  --nodegroup-name $$(aws eks list-nodegroups --cluster-name $(CLUSTER) --query 'nodegroups[0]' --output text) \
	  --scaling-config minSize=1,maxSize=4,desiredSize=1
	@echo "Then let Argo CD (or helm upgrade) restore the shop replicas."

# ---------------------------------------------------------------- week 11: AIOps and LLMs
ai-test: ## Unit-test anomaly detection, correlation, redaction, prompt library and eval
	python3 -m pytest -q aiops/tests
	python3 aiops/promptlib.py check

ai-anomaly: ## Run the anomaly detector benchmark -> aiops/reports/anomaly-detection.md
	python3 aiops/anomaly.py --report aiops/reports/anomaly-detection.md

ai-correlate: ## Correlate an alert storm into incidents (ALERTS=aiops/samples/alert-storm.json)
	python3 aiops/correlate.py $(or $(ALERTS),aiops/samples/alert-storm.json)

prompts: ## List the support prompt library (show one: make prompt NAME=incident-summary)
	python3 aiops/promptlib.py list

prompt: ## Show, render and dry-run one prompt (NAME=..., LIVE=1 to call Claude)
	python3 aiops/promptlib.py show $(NAME)
	python3 aiops/promptlib.py run $(NAME) $(if $(LIVE),--live,)

ai-eval: ## Ticket classification eval: keyword baseline (LIVE=1 also runs the LLM prompt)
	python3 aiops/eval_classify.py --report aiops/reports/ticket-eval.md $(if $(LIVE),--llm --live,)

# ---------------------------------------------------------------- week 12: capstone
capstone-test: ## Unit-test the RAG bot, triage bot and MCP server (needs: pip install -r capstone/requirements.txt)
	python3 -m pytest -q capstone/tests

rag: ## Search runbooks, KB, playbook and troubleshooting, e.g. make rag Q="orders breaker open"
	python3 capstone/ragbot.py search "$(Q)"

rag-ask: ## Answer from the runbooks with citations, e.g. make rag-ask Q="..." (LIVE=1 to call Claude)
	python3 capstone/ragbot.py ask "$(Q)" $(if $(LIVE),--live,)

rag-eval: ## Retrieval eval (hit@1, hit@3, MRR) -> capstone/reports/rag-eval.md
	python3 capstone/eval_rag.py

triage: ## Triage an Alertmanager payload (samples by default; LIVE=1 reads evidence from $(PROM) and git)
	python3 capstone/triage.py $(or $(PAYLOAD),capstone/samples/alertmanager-webhook.json) \
	  $(if $(LIVE),--prom $(PROM) --changes-from-git,--evidence capstone/samples/evidence.json --changes capstone/samples/changes.json)

triage-serve: ## Run the triage bot as an Alertmanager receiver on :8095 (evidence from $(PROM); BOT=http://localhost:8090)
	python3 capstone/triage.py serve --port 8095 --prom $(PROM) $(if $(BOT),--post $(BOT),)

mcp: ## Run the sre-ops MCP server on stdio (PROM_URL, ALERTMANAGER_URL, INCIDENTBOT_URL; OPS_OFFLINE=1 for samples)
	python3 capstone/mcp_server.py

mcp-smoke: ## Start the MCP server like a client would and call every read tool (offline samples)
	OPS_OFFLINE=1 python3 capstone/mcp_smoke.py
