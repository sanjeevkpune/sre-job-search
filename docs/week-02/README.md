# Week 2: The shop, CI/CD and GitOps

> **Goal for Saturday:** a change merged in Git is tested, built, pushed to ECR and
> deployed to EKS automatically, with no `kubectl apply` by hand. You can draw the
> architecture and explain each hop.

| | |
|---|---|
| **Branch** | `week-02` (built on `week-01`) |
| **New in this branch** | `apps/` (3 services + shared lib), `apps/Dockerfile`, `deploy/compose`, `deploy/helm/sre-shop`, `deploy/argocd`, `.github/workflows/ci.yml`, `infra/envs/lab/{ecr,github-oidc,addons}.tf`, `scripts/{smoke-test,install-addons}.sh` |
| **Runs free locally** | `make test`, `make compose-up && make smoke`, or `make kind-up kind-deploy` |

## Architecture

```
                 ┌────────────── GitHub ───────────────┐
  git push ────► │ Actions: lint → test → build image  │── OIDC ──► AWS STS (role sre-lab-github-ci)
                 │          → push to ECR              │                    │
                 │          → commit new tag to        │◄───────────────────┘
                 │            values-lab.yaml          │       ECR: sre-shop/{frontend,catalog,orders}:<git-sha>
                 └───────────────┬─────────────────────┘
                                 │ Argo CD polls Git (60 s)
                                 ▼
 user ──► ALB (public subnets) ──► frontend ──► catalog
          created by AWS LB          │  /api/*         ▲
          Controller from Ingress    └──► orders ──────┘  (reserve stock)
                                            │
                                            ▼
                                     postgres (StatefulSet, EBS volume)   [prod: RDS]
                        all pods in namespace "shop", private subnets
```

**The shop (original code in `apps/`):**

| Service | Does | Talks to | Endpoints |
|---|---|---|---|
| `frontend` | serves the page; API gateway for `/api/*` | catalog, orders | `/`, `/api/products`, `/api/orders`, `/healthz`, `/readyz` |
| `catalog` | products, prices, stock (in memory) | nothing | `/products`, `/products/{id}`, `POST /products/{id}/reserve` |
| `orders` | places orders, stores them in Postgres | catalog, postgres | `POST /orders`, `/orders`, `/orders/{id}` |
| `shopcommon` | shared lib: JSON logging, request log middleware, health endpoints, config | | |

The services are small on purpose. Over the next weeks you add metrics (3), traces (4), SLOs (5), retries, circuit breakers and fault injection (6), and an incident bot (7) to the same code.

---

## Monday: containers

**Study:** [tutorials/docker.md](tutorials/docker.md), [tutorials/the-shop-app.md](tutorials/the-shop-app.md).

**Lab:**
1. Read `apps/Dockerfile` line by line. Write down why it is multi-stage, why it runs as UID 10001 and why `CMD` uses `exec`.
2. Run the unit tests (no Docker needed): `make test`.
3. Build one image and look inside:
   ```bash
   docker build -f apps/Dockerfile --build-arg SERVICE=catalog -t sre-shop/catalog:dev apps
   docker images sre-shop/catalog          # size
   docker history sre-shop/catalog:dev     # layers
   docker run --rm -p 8001:8080 sre-shop/catalog:dev
   curl -s localhost:8001/products | jq '.[0]'
   ```
4. Break it: change `USER 10001` to run as root, rebuild, and see `docker run ... id`. Change it back.

## Tuesday: run the whole shop locally

1. `make compose-up`, open http://localhost:8080, buy something.
2. `make smoke` (end-to-end test script).
3. Watch the structured logs: `docker compose -f deploy/compose/docker-compose.yml logs -f orders | jq -c 'select(.msg=="request")'`.
4. Follow one request through all services with its `request_id`:
   ```bash
   curl -si -X POST localhost:8080/api/orders -H 'content-type: application/json' \
     -d '{"items":[{"product_id":"p-100","quantity":1}]}' | grep -i x-request-id
   docker compose -f deploy/compose/docker-compose.yml logs | grep <request-id>
   ```
5. **Failure drill:** `docker compose -f deploy/compose/docker-compose.yml stop catalog`. What does the page show? What status does `POST /api/orders` return, and why 503 and not 500? (Read `orders/app/main.py`.) Start catalog again.
6. Stop Postgres instead. Check `curl -s localhost:8002/readyz`: orders reports `not-ready`. Why is that the right behaviour?

## Wednesday: CI with GitHub Actions + OIDC to AWS

**Study:** [tutorials/github-actions-ci.md](tutorials/github-actions-ci.md).

1. Read `.github/workflows/ci.yml`. Draw the job graph (`test` ×3 and `helm` → `build` ×3 → `gitops-bump`).
2. Push any change to your branch and watch the run under the repo's **Actions** tab. Lint, tests, Helm checks and image builds run without any AWS access.
3. Build the AWS side (cluster up for the rest of the week):
   ```bash
   make up                  # now also creates ECR repos, GitHub OIDC provider and CI role
   terraform -chdir=infra/envs/lab output github_ci_role_arn
   terraform -chdir=infra/envs/lab output ecr_registry
   ```
4. GitHub → Settings → Secrets and variables → Actions → **Variables** → add `AWS_ROLE_ARN` = the role ARN. (A variable, not a secret: the ARN is not sensitive. There are **no AWS keys** anywhere.)
5. Put the registry into `deploy/helm/sre-shop/values-lab.yaml` (`imageRegistry: <registry>/sre-shop`), commit, push. The run now pushes images to ECR and commits a new `imageTag`.
6. Check: `aws ecr describe-images --repository-name sre-shop/orders --query 'imageDetails[].imageTags'`. Look at the scan results in the ECR console.

## Thursday: Helm, ingress and the load balancer controller

**Study:** [tutorials/helm.md](tutorials/helm.md), [tutorials/aws-load-balancer-controller.md](tutorials/aws-load-balancer-controller.md).

1. Render the chart and read the output: `helm template sre-shop deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml | less`.
2. Install add-ons: `make addons` (AWS Load Balancer Controller + Argo CD).
3. Install the shop once with Helm directly, to see what Helm does on its own:
   ```bash
   helm upgrade --install sre-shop deploy/helm/sre-shop -n shop --create-namespace -f deploy/helm/sre-shop/values-lab.yaml --wait
   kubectl -n shop get pods,svc,ingress
   kubectl -n shop get ingress sre-shop -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'; echo
   ```
   The ALB takes 2–3 minutes. Then `make smoke BASE=http://<alb-hostname>`.
4. `helm history sre-shop -n shop`, change `replicas`, `helm upgrade`, `helm rollback sre-shop 1 -n shop`.
5. `helm uninstall sre-shop -n shop` (Argo CD takes over tomorrow).

## Friday: GitOps with Argo CD

**Study:** [tutorials/argocd-gitops.md](tutorials/argocd-gitops.md).

1. Edit `targetRevision` in `deploy/argocd/sre-shop-app.yaml` to your branch, then `make argocd-app`.
2. Open the UI (`kubectl -n argocd port-forward svc/argocd-server 8081:80`), log in, watch `sre-shop` sync.
3. **The full loop:** change the page title in `apps/frontend/app/static/index.html`, commit, push. Watch: Actions run → new image in ECR → bot commit to `values-lab.yaml` → Argo CD syncs → new pods roll out → refresh the page. Time the whole thing.
4. **Self-heal:** `kubectl -n shop scale deploy/catalog --replicas=0`. Argo CD puts it back within seconds. That is drift correction.
5. **Rollback the GitOps way:** `git revert` the bot's tag commit and push. Compare with `argocd app rollback` (allowed only when auto-sync is off) and explain why Git revert is preferred.
6. `make down` (it deletes the Argo app and the shop namespace first, so the ALB is removed before the VPC).

## Saturday: deliverable

- [ ] A merged change reaches EKS with no manual `kubectl`/`helm` command
- [ ] CI uses OIDC; no AWS keys in GitHub secrets
- [ ] Images tagged with the git SHA, tags immutable, scan on push
- [ ] Architecture diagram (draw.io or paper photo) in your notes: every hop, port and AWS resource
- [ ] Written answers: what happens when catalog is down? When Postgres is down? When a bad image is pushed?
- [ ] Interview questions read out loud

## Files in this week's docs

- [tutorials/docker.md](tutorials/docker.md)
- [tutorials/the-shop-app.md](tutorials/the-shop-app.md)
- [tutorials/github-actions-ci.md](tutorials/github-actions-ci.md)
- [tutorials/helm.md](tutorials/helm.md)
- [tutorials/aws-load-balancer-controller.md](tutorials/aws-load-balancer-controller.md)
- [tutorials/argocd-gitops.md](tutorials/argocd-gitops.md)
- [interview-questions.md](interview-questions.md)
- [troubleshooting.md](troubleshooting.md)

**Next week:** each service exposes Prometheus metrics; you build the shop health dashboard and the first alerts.

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
