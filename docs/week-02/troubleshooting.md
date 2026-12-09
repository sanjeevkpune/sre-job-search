# Week 2 troubleshooting scenarios

### 1. Shop page says "Catalog unavailable (503)"
- **Diagnose:** `docker compose ps` / `kubectl -n shop get pods -l app=catalog`; frontend logs show `upstream call failed` with `upstream=catalog`.
- **Causes:** catalog down or not Ready, wrong `CATALOG_URL` (port 80 for the k8s Service, 8080 in compose), DNS.
- **Fix:** start/fix catalog; check `kubectl -n shop get endpoints catalog`.
- **Learning:** the frontend degrades with a clear 503 instead of hanging, thanks to timeouts.

### 2. `POST /api/orders` returns 503 "catalog unavailable, please retry"
- Same root as above but seen from orders. orders logs `catalog call failed` with the exception class (`ConnectError`, `ReadTimeout`). A `ReadTimeout` means catalog is alive but slow (week 6 topic).

### 3. orders pods Running but 0/1 Ready
- **Diagnose:** `kubectl -n shop exec deploy/orders -- python -c "import urllib.request,sys;print(urllib.request.urlopen('http://localhost:8080/readyz').read())"` → `{"database": false}`, or `describe pod` shows readiness 503.
- **Causes:** Postgres pod not ready, PVC Pending, wrong `DATABASE_URL` in the `orders-db` Secret.
- **Fix:** `kubectl -n shop get pvc,pods -l app=postgres`; `kubectl -n shop get secret orders-db -o jsonpath='{.data.DATABASE_URL}' | base64 -d`.

### 4. Postgres PVC stuck Pending on EKS
- **Cause:** no EBS CSI driver / no default StorageClass.
- **Fix:** add the `aws-ebs-csi-driver` add-on with its IAM role (Pod Identity), create a `gp3` StorageClass, set `postgres.storageClass: gp3`. (Exercise: add it to `eks.tf` the same way as the LB controller.)

### 5. CI: `Could not assume role with OIDC: Not authorized to perform sts:AssumeRoleWithWebIdentity`
- **Causes:** `AWS_ROLE_ARN` variable wrong; `permissions: id-token: write` missing; trust policy `sub` doesn't match the repo (renamed/forked repo); OIDC provider missing (cluster stack destroyed, so the role is gone too).
- **Fix:** compare `terraform output github_ci_role_arn` with the variable; check trust policy conditions.
- **Note:** `make down` deletes the CI role and ECR repos too. CI push steps fail until `make up` recreates them. In real life the CI/ECR stack would live in a separate, permanent Terraform stack. Good exercise: split it out.

### 6. CI build pushes, but pods show `ImagePullBackOff` with `not found`
- **Causes:** `imageRegistry` in values-lab.yaml still the placeholder; tag bumped on a different branch than Argo's `targetRevision`; image built for arm64.
- **Fix:** `kubectl -n shop describe pod` → exact image string; `aws ecr describe-images --repository-name sre-shop/<svc>`.

### 7. `gitops-bump` fails: `remote: Permission to ... denied to github-actions[bot]`
- **Causes:** workflow `permissions: contents: write` missing for that job; branch protection forbids direct pushes.
- **Fix:** grant the permission, or change the job to open a PR (safer for prod).

### 8. Argo CD app `Unknown` / `ComparisonError`
- **Diagnose:** `kubectl -n argocd get application sre-shop -o yaml | grep -A5 conditions`; repo-server logs.
- **Causes:** `targetRevision` branch not pushed; chart render error; private repo without credentials.

### 9. Argo CD keeps showing OutOfSync on a Deployment
- **Cause:** something else changes a field (an HPA changing `replicas` in week 6, a mutating webhook).
- **Fix:** don't set the field in Git (omit `replicas` when an HPA owns it) or add `ignoreDifferences`.

### 10. Ingress has no address
- **Diagnose:** `kubectl -n shop describe ingress sre-shop`; `kubectl -n kube-system logs deploy/aws-load-balancer-controller | grep -i error`.
- **Causes:** controller not installed; IAM AccessDenied (Pod Identity association missing or controller started before it: `kubectl -n kube-system rollout restart deploy/aws-load-balancer-controller`); public subnets missing `kubernetes.io/role/elb`.

### 11. ALB returns 502 Bad Gateway
- **Diagnose:** EC2 → Target groups → Targets → health status and reason.
- **Causes:** pods failing `/healthz`, security group blocks ALB → pod 8080, app listening on 127.0.0.1.

### 12. `make down` hangs or fails on the VPC
- **Cause:** ALB/SG created by the controller still exist (Ingress not deleted before destroy).
- **Fix:** `kubectl -n argocd delete application sre-shop` and `kubectl delete ns shop`, wait 2 minutes, retry. Find leftovers with `aws elbv2 describe-load-balancers` and `aws ec2 describe-security-groups --filters Name=vpc-id,Values=<vpc>`.

### 13. Container exits with `exec format error`
- **Cause:** image built on Apple Silicon (arm64) for amd64 nodes.
- **Fix:** `docker buildx build --platform linux/amd64` (CI builds amd64 by default).

### 14. Logs missing or delayed in `kubectl logs`
- **Cause:** stdout buffering, or logging to a file instead of stdout.
- **Fix:** `PYTHONUNBUFFERED=1` (set in our Dockerfile); log to stdout only.

### 15. Requests fail for ~5 s on every rollout
- **Cause:** missing `preStop` sleep or readiness probe; app ignores SIGTERM.
- **Fix:** see the Helm template defaults; test with `hey`/`curl` in a loop during `kubectl rollout restart`.
