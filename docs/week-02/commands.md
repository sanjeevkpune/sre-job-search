# Week 2 command reference: Docker, CI (GitHub Actions), Helm, GitOps (Argo CD)

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `scripts/install-addons.sh`, `scripts/smoke-test.sh` and the CI workflow `ci.yml`.
Commands from week 1 are in [../week-01/commands.md](../week-01/commands.md).

- Words in angle brackets (`<container>`, `<sha>`) are placeholders.
- The shop runs in namespace `shop` on Kubernetes; locally it runs with Docker Compose on http://localhost:8080.
- ⚠️ marks a command that deletes something or changes a live system.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make lint` | Lints the Python code of every service. | `.venv/bin/ruff check apps` |
| `make test` | Runs every service's unit tests in the project venv. | `python -m pytest -q` in each `apps/<service>` |
| `make compose-up` | Builds the images and starts the whole shop locally (frontend, orders, catalog, Postgres). | `docker compose -f deploy/compose/docker-compose.yml up --build -d` |
| `make compose-down` | Stops the local shop. Add `-v` by hand to wipe the database volume. | `docker compose -f deploy/compose/docker-compose.yml down` |
| `make smoke` | End-to-end test: health, product list, place an order, read it back. `BASE=` changes the target URL. | `./scripts/smoke-test.sh $(BASE)` |
| `make helm-lint` | Lints the Helm chart and renders it, to catch template errors before deploying. | `helm lint ...` and `helm template ... >/dev/null` |
| `make addons` | Installs the AWS Load Balancer Controller and Argo CD on EKS. | `./scripts/install-addons.sh` |
| `make argocd-app` | Registers the shop with Argo CD, which then deploys it from Git. | `kubectl apply -f deploy/argocd/sre-shop-app.yaml` |
| `make kind-images` | Builds each service image and copies it into the kind cluster (no registry needed). | `docker build ...` and `kind load docker-image ...` per service |
| `make kind-deploy` | Deploys the shop to kind with Helm and waits until it's ready. | `helm upgrade --install sre-shop ... -f values-kind.yaml --wait` |
| `make down` ⚠️ (changed) | Now also deletes the Argo CD app and the `shop` namespace first, so the load balancer is removed before Terraform deletes the VPC. | `kubectl -n argocd delete application sre-shop`, `kubectl delete namespace shop`, then `terraform destroy` |

Useful combinations: `make compose-up && make smoke`, `make kind-up kind-deploy`, `make smoke BASE=http://<alb-hostname>`.

---

## 2. Docker and Docker Compose

### Build and run one service

| Command | What it does |
|---|---|
| `docker build -f apps/Dockerfile --build-arg SERVICE=orders -t sre-shop/orders:dev apps` | Builds the orders image. One shared Dockerfile; `--build-arg SERVICE` picks the service. `-t` names the image; `apps` is the build context. |
| `docker buildx build --platform linux/amd64 ...` | Builds for another CPU type. Needed on an Apple-silicon Mac when the nodes are x86 (an `exec format error` in the pod means the wrong arch). |
| `docker run --rm -it -p 8002:8080 -e CATALOG_URL=http://host.docker.internal:8001 sre-shop/orders:dev` | Runs the image. `--rm` removes the container on exit, `-p host:container` publishes the port, `-e` sets an environment variable. |
| `docker run -it --entrypoint sh <image>` | Starts a shell instead of the app, to look inside an image. |
| `docker run ... id` | Runs `id` in the container to check it runs as a non-root user. |

### Inspect and debug containers

| Command | What it does |
|---|---|
| `docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'` | Running containers with status and ports, in a readable table. |
| `docker logs -f <container>` | Follows a container's logs. |
| `docker exec -it <container> sh` | Shell inside a running container. |
| `docker inspect <container> --format '{{.State.ExitCode}} {{.State.OOMKilled}}'` | Why a container stopped: its exit code and whether it was killed for using too much memory. |
| `docker stats --no-stream` | CPU and memory use of each container, once. |
| `docker image history sre-shop/orders:dev` / `docker history` | Layers of an image and their size. Shows what makes an image big. |
| `docker system df && docker system prune` ⚠️ | Shows Docker's disk use, then deletes stopped containers, unused networks and dangling images. |

### Compose (the local shop)

| Command | What it does |
|---|---|
| `docker compose ps` | State of each shop container (run it in `deploy/compose`, or add `-f deploy/compose/docker-compose.yml`). |
| `docker compose -f deploy/compose/docker-compose.yml logs -f orders \| jq -c 'select(.msg=="request")'` | Follows the orders logs and keeps only the JSON request lines. `jq -c` prints one compact line each. |
| `docker compose -f deploy/compose/docker-compose.yml stop catalog` | Stops one service to see how the others behave without it (orders should report not ready). |
| `curl -s localhost:8002/readyz` | Asks orders whether it's ready. It checks its dependencies, so it fails while catalog is stopped. |
| `docker compose down -v` ⚠️ | Stops the shop **and deletes the database volume** (`-v`). |
| `python -m venv /venv` | Line from the Dockerfile: creates a virtual environment inside the image for the app's packages. |

---

## 3. Amazon ECR (container registry)

| Command | What it does |
|---|---|
| `aws ecr get-login-password \| docker login --username AWS --password-stdin <acct>.dkr.ecr.ap-south-1.amazonaws.com` | Logs Docker in to your ECR registry for 12 hours. |
| `aws ecr describe-images --repository-name sre-shop/orders --query 'imageDetails[].imageTags'` | Tags pushed to a repository. If the tag in the chart isn't here, pods show `ImagePullBackOff`. |
| `aws ecr describe-image-scan-findings --repository-name sre-shop/orders --image-id imageTag=<sha>` | Vulnerabilities ECR found when scanning the image on push. |

---

## 4. GitHub Actions (CI) and the `gh` CLI

### What `ci.yml` runs

| Command | What it does |
|---|---|
| `pip install -r apps/<service>/requirements.txt pytest ruff httpx` and `pip install -e apps/shopcommon` | Installs a service's dependencies plus the shared library, in editable mode (`-e`). |
| `ruff check apps/<service> apps/shopcommon` | Lints the service. |
| `pytest -q` | Runs the service's tests quietly. |
| `helm lint ...` and `helm template ... > rendered.yaml`, then `kubeconform` on it | Checks the chart renders and that the result is valid Kubernetes. |
| `aws-actions/configure-aws-credentials` with `role-to-assume` | Gets short-lived AWS credentials through OIDC: no keys stored in GitHub. |
| `docker/build-push-action` with `cache-from/cache-to: type=gha` | Builds and pushes the image tagged with the commit SHA, reusing layers from earlier runs. |
| `sed -i "s/^  imageTag: .*/  imageTag: \"${GITHUB_SHA}\"/" deploy/helm/sre-shop/values-lab.yaml` | Writes the new image tag into the chart values. |
| `git config user.name ...`, `git commit -am "deploy: sre-shop <sha> [skip ci]"`, `git push` | Commits the tag change back to Git. Argo CD sees it and deploys. `[skip ci]` stops the commit from starting another build. |

### Checking runs from the terminal

| Command | What it does |
|---|---|
| `gh api repos/<owner>/<repo>/actions/runs --jq '.workflow_runs[0:5][] \| [.name,.head_branch,.conclusion] \| @tsv'` | The last five workflow runs with branch and result. |
| `gh api repos/<owner>/<repo>/actions/runs/<id>/jobs --jq '.jobs[] \| [.name,.conclusion] \| @tsv'` | Which jobs of a run failed. |
| `terraform output github_ci_role_arn` | The IAM role ARN to put in the repo variable `AWS_ROLE_ARN`. |
| `aws eks list-pod-identity-associations --cluster-name sre-lab` | Which service accounts have AWS roles (the load balancer controller needs one). |

---

## 5. Helm

| Command | What it does |
|---|---|
| `helm lint deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml` | Checks the chart for errors and bad practice. |
| `helm template sre-shop deploy/helm/sre-shop -f .../values-lab.yaml \| less` | Renders the YAML without installing. The best way to see what the chart will create. Add `--debug` to see the output even when rendering fails. |
| `helm install` / `helm upgrade --install sre-shop deploy/helm/sre-shop -n shop --create-namespace -f .../values-lab.yaml --wait --timeout 5m` | Installs or upgrades a release. `--wait` waits for pods to be ready and fails after `--timeout`. |
| `helm list -A` | All releases in all namespaces. |
| `helm status sre-shop -n shop` | State of a release and its notes. |
| `helm history sre-shop -n shop` | Revisions of a release. |
| `helm get values sre-shop -n shop` | The values the release was installed with. |
| `helm get manifest sre-shop -n shop` | The exact YAML that Helm applied. |
| `helm rollback sre-shop <revision> -n shop` ⚠️ | Goes back to an earlier revision. With Argo CD auto-sync on, Git wins again, so roll back in Git instead. |
| `helm uninstall sre-shop -n shop` ⚠️ | Removes the release and everything it created. |
| `helm diff upgrade ...` | (helm-diff plugin) shows what an upgrade would change. |

### Commands in `scripts/install-addons.sh` (`make addons`)

| Command | What it does |
|---|---|
| `terraform -chdir=infra/envs/lab output -raw vpc_id` | Reads the VPC ID the load balancer controller needs. `-raw` prints it without quotes. |
| `helm repo add eks https://aws.github.io/eks-charts` and `helm repo add argo https://argoproj.github.io/argo-helm`, then `helm repo update` | Adds the chart repositories and refreshes their index. |
| `helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller -n kube-system --set clusterName=... --set serviceAccount.name=aws-load-balancer-controller ...` | Installs the controller that turns Kubernetes Ingresses into AWS load balancers. |
| `helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace -f deploy/argocd/argocd-values.yaml --wait` | Installs Argo CD with the lab settings. |
| `kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' \| base64 -d` | Prints the first Argo CD admin password. Kubernetes stores secrets base64-encoded. |

---

## 6. Argo CD (GitOps)

| Command | What it does |
|---|---|
| `kubectl -n argocd port-forward svc/argocd-server 8081:80` | Opens the Argo CD UI at http://localhost:8081 (user `admin`). |
| `argocd login localhost:8081 --username admin --password <pw> --insecure` | Logs the CLI in. `--insecure` because the lab uses a self-signed certificate. |
| `argocd app list` / `kubectl -n argocd get applications` | All applications with sync and health status. |
| `argocd app get sre-shop` | Details of the shop app: each resource and its state. |
| `kubectl -n argocd get application sre-shop -o jsonpath='{.status.sync.status} {.status.health.status}'` | Just "Synced Healthy" (or not), without the CLI. |
| `kubectl -n argocd get application sre-shop -o yaml \| grep -A5 conditions` | Error messages Argo CD recorded, such as a bad repo URL or invalid YAML. |
| `argocd app diff sre-shop` | What would change if Argo CD synced now. |
| `argocd app sync sre-shop` | Syncs now instead of waiting for the next poll (about 3 minutes). |
| `argocd app history sre-shop` | Deployed revisions (Git commits). |
| `argocd app rollback sre-shop <id>` ⚠️ | Deploys an older revision. Only works with auto-sync off; otherwise Git wins again. |
| `git revert <commit>` | The GitOps way to roll back: revert the commit in Git and let Argo CD deploy it. |
| `kubectl -n shop scale deploy/catalog --replicas=0` | Changes the cluster by hand. With self-heal on, Argo CD puts it back within minutes: that's the point of the exercise. `kubectl edit` behaves the same. |
| `kubectl -n argocd delete application sre-shop` ⚠️ | Removes the app and, because of its finalizer, everything it deployed. |

---

## 7. Kubernetes debugging for the shop

| Command | What it does |
|---|---|
| `kubectl -n shop get pods -l app=catalog` | Catalog pods and their status. |
| `kubectl -n shop get endpoints catalog` | Pod IPs behind the catalog Service. Empty means no catalog pod is ready, which gives orders its 503 errors. |
| `kubectl -n shop describe pod` | Events and states for every shop pod (image pull errors, failing probes). |
| `kubectl -n shop exec deploy/orders -- python -c "import urllib.request,sys;print(urllib.request.urlopen('http://localhost:8080/readyz').read())"` | Calls the readiness endpoint from inside the pod. The image has no curl, so Python does it. |
| `kubectl -n shop get pvc,pods -l app=postgres` | The database's volume claim and pod. A `Pending` PVC usually means no storage class or no EBS CSI driver. |
| `kubectl -n shop get secret orders-db -o jsonpath='{.data.DATABASE_URL}' \| base64 -d` | Decodes the database URL orders uses. Don't paste the output anywhere. |
| `kubectl -n shop describe ingress sre-shop` | The load balancer address and any errors from the controller. |
| `kubectl -n kube-system get pods -l app.kubernetes.io/name=aws-load-balancer-controller` | Is the controller running? |
| `kubectl -n kube-system logs deploy/aws-load-balancer-controller \| grep -i error` | Why an Ingress gets no load balancer (permissions, subnet tags). |
| `kubectl -n kube-system exec deploy/aws-load-balancer-controller -- env \| grep AWS_CONTAINER` | Checks EKS Pod Identity injected the credentials variables. |
| `kubectl -n kube-system rollout restart deploy/aws-load-balancer-controller` | Restarts the controller after fixing its permissions. |
| `kubectl delete ns shop` ⚠️ | Deletes the shop and its load balancer. `make down` does this before destroying the VPC. |
| `aws elbv2 describe-load-balancers` / `aws ec2 describe-security-groups --filters Name=vpc-id,Values=<vpc>` | Finds load balancers and security groups that block `terraform destroy`. |

### Commands in `scripts/smoke-test.sh` (`make smoke`)

| Command | Checks |
|---|---|
| `curl -fsS "$BASE/healthz"` | The frontend answers. `-f` makes curl fail on HTTP errors, `-sS` hides progress but shows errors. |
| `curl -fsS "$BASE/api/products" \| python3 -c '...len(json.load(sys.stdin))...'` | The product list comes back and isn't empty. |
| `curl -fsS -X POST "$BASE/api/orders" -H 'content-type: application/json' -d '{...}'` | An order can be placed (frontend → orders → catalog → Postgres). |
| `curl -fsS "$BASE/api/orders/$id"` | The new order can be read back. |
