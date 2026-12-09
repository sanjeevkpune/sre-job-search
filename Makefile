# sre-lab: one-command build and teardown.
# Usage: make help
SHELL       := /bin/bash
LAB_DIR     := infra/envs/lab
BOOT_DIR    := infra/bootstrap
REGION      ?= ap-south-1
CLUSTER     ?= sre-lab

.PHONY: help tools bootstrap init plan up kubeconfig down cost hello hello-clean broken broken-clean kind-up kind-down fmt validate \
        test lint compose-up compose-down smoke addons argocd-app kind-images kind-deploy helm-lint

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
SERVICES := catalog orders frontend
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
