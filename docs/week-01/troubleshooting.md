# Week 1 troubleshooting scenarios

Each scenario: **symptom → how to diagnose → root cause → fix → prevention**.
Scenarios 1–5 can be reproduced with `make broken`.

---

### 1. ImagePullBackOff (`k8s/week01/broken/01-imagepull.yaml`)

- **Symptom:** `broken-imagepull-xxx   0/1   ImagePullBackOff`
- **Diagnose:** `kubectl -n hello describe pod -l app=broken-imagepull` → Events: `Failed to pull image ... not found`.
- **Root cause:** the tag `9.99-does-not-exist` does not exist.
- **Fix:** set a real tag (`2.53`) and `kubectl apply` again.
- **Other causes in real life:** private ECR without node permission (`AmazonEC2ContainerRegistryReadOnly` on the node role), Docker Hub rate limits (`toomanyrequests`), no NAT/endpoint so nodes can't reach the registry, wrong CPU architecture (arm64 image on amd64 nodes → `exec format error` at start).
- **Prevention:** immutable tags (git SHA), images in ECR, CI checks the image exists before deploying.

### 2. CrashLoopBackOff (`02-crashloop.yaml`)

- **Symptom:** restarts climb; status alternates `Error` / `CrashLoopBackOff`.
- **Diagnose:** `kubectl -n hello logs -l app=broken-crashloop --previous` → `FATAL: DATABASE_URL is not set`. `describe` shows `Exit Code: 1`.
- **Root cause:** missing configuration.
- **Fix:** supply the env var (ConfigMap/Secret), roll out.
- **Prevention:** fail fast with a clear message (as this app does), validate config in CI, readiness probes.

### 3. OOMKilled (`03-oomkilled.yaml`)

- **Symptom:** restarts; `describe` → `Last State: Terminated  Reason: OOMKilled  Exit Code: 137`.
- **Diagnose:** compare `limits.memory` (64Mi) with real usage (`kubectl top pod`, or the memory graph in week 3).
- **Root cause:** the process needs 200M, the limit is 64Mi.
- **Fix:** raise the limit to fit real usage plus headroom, or fix the leak.
- **Prevention:** set limits from observed P99 usage, alert on memory near limit (week 3), VPA recommendations (week 10).

### 4. Pending: insufficient CPU (`04-pending.yaml`)

- **Symptom:** pod `Pending` forever.
- **Diagnose:** `describe pod` → `0/2 nodes are available: 2 Insufficient cpu.`
- **Root cause:** requests 64 CPUs; no node has that.
- **Fix:** right-size the request.
- **Related messages:** `node(s) had untolerated taint`, `didn't match Pod's node affinity/selector`, `pod has unbound immediate PersistentVolumeClaims`, `Too many pods`.
- **Prevention:** LimitRange defaults and ResourceQuota per namespace; Karpenter/cluster autoscaler for real capacity needs.

### 5. Running but not Ready, Service has no endpoints (`05-not-ready.yaml`)

- **Symptom:** pod `0/1 Running`; calls to the Service hang or are refused.
- **Diagnose:** `kubectl -n hello get endpoints broken-notready` → `<none>`. `describe pod` → `Readiness probe failed: ... connect: connection refused` on port 9090.
- **Root cause:** probe checks port 9090, app listens on 8080.
- **Fix:** correct the probe port.
- **Prevention:** use named ports (`port: http`) in probes and Services so they can't drift apart.

---

### 6. `terraform init`: `Error: Failed to get existing workspaces: S3 bucket does not exist`

- **Cause:** wrong bucket name in `backend.hcl`, wrong region, or bootstrap not applied.
- **Fix:** `terraform -chdir=infra/bootstrap output state_bucket`, update `backend.hcl`, run `terraform init -reconfigure -backend-config=backend.hcl`.

### 7. `Error acquiring the state lock`

- **Cause:** another plan/apply is running, or a previous run crashed and left the lock.
- **Diagnose:** the message shows who holds the lock and when. Check no teammate or CI job is running.
- **Fix:** wait, or if the run is definitely dead: `terraform force-unlock <LOCK_ID>`.
- **Never:** delete the state file to "fix" a lock.

### 8. `Unsupported argument: An argument named "cluster_name" is not expected here`

- **Cause:** code written for EKS module v20 used with v21 (or a blog post's example).
- **Fix:** v21 names: `name`, `kubernetes_version`, `addons`, `endpoint_public_access`, `enabled_log_types`. Read the module's UPGRADE guide whenever you bump a major version.

### 9. `ExpiredToken` / `The SSO session associated with this profile has expired`

- **Fix:** `aws sso login --profile lab`. Check `echo $AWS_PROFILE`.
- If Terraform hangs on a long apply after the token expires mid-run: set the permission set's session duration to 8–12 h.

### 10. `kubectl`: `You must be logged in to the server (Unauthorized)`

- **Causes:** kubeconfig points to an old cluster, expired SSO session, or your IAM principal has no EKS access entry (cluster created by another identity).
- **Diagnose:** `aws sts get-caller-identity`; `aws eks list-access-entries --cluster-name sre-lab`.
- **Fix:** `aws sso login`, `make kubeconfig`, or add an access entry for your role.

### 11. Nodes never join: node group `CREATE_FAILED` with `NodeCreationFailure`

- **Causes:** nodes can't reach the API server or ECR (no NAT route / endpoint), vpc-cni not installed before nodes, IAM node role missing policies, subnet out of IPs.
- **Diagnose:** EKS console → node group → Health issues; EC2 instance → Actions → Monitor → Get system log; `aws eks describe-nodegroup ... --query nodegroup.health`.
- **Fix:** correct the routing/policies; keep `before_compute = true` on vpc-cni.

### 12. `InsufficientFreeAddressesInSubnet` or pods stuck `ContainerCreating` with "failed to assign an IP address"

- **Cause:** VPC CNI used up the subnet's IPs.
- **Fix now:** spread pods/nodes, delete unused ENIs. **Fix properly:** bigger subnets, prefix delegation, or secondary CIDR (100.64.0.0/16) for pods.

### 13. `terraform destroy` hangs on the VPC or subnets (`DependencyViolation`)

- **Cause:** something created outside Terraform still uses the VPC, usually a load balancer or its security group created by a Kubernetes `Service type: LoadBalancer`/Ingress.
- **Fix:** delete Kubernetes LoadBalancer Services and Ingresses **before** destroying (`make down` deletes the hello namespace first). Otherwise find leftovers: `aws elbv2 describe-load-balancers`, `aws ec2 describe-network-interfaces --filters Name=vpc-id,Values=<vpc>` and remove them.

### 14. Budget alert email never arrives

- **Cause:** subscription not confirmed, billing data not yet available (up to 24 h for a new account), or threshold not crossed.
- **Fix:** check spam for the AWS confirmation; `aws budgets describe-notifications-for-budget`.

### 15. "Bill is higher than expected" the morning after

- **Diagnose:** `make cost`; Cost Explorer → group by Service, filter yesterday.
- **Usual suspects:** cluster or NAT left running, unattached Elastic IPs, EBS volumes left by PVCs, load balancers created by Kubernetes, CloudWatch log ingestion.
- **Fix:** `make down`, delete leftovers, and add a calendar reminder or a scheduled teardown (week 10 automates this).
