# Week 2 interview questions with model answers

## Containers

**1. Container vs VM?**
A VM virtualises hardware and runs its own kernel. A container is an isolated process sharing the host kernel, using namespaces for isolation and cgroups for resource limits. Containers start faster and pack denser; VMs isolate more strongly. On EKS, nodes are VMs and pods are containers; Fargate gives each pod its own micro-VM.

**2. How do you make an image small and secure?**
Slim or distroless base, multi-stage build, only runtime dependencies, non-root user, no secrets in layers, pinned versions, scanning in CI and in the registry, regular rebuilds for base-image patches, read-only root filesystem at runtime.

**3. Why not tag images `latest`?**
It is mutable: you can't tell which build is running, rollback is ambiguous, and with `IfNotPresent` nodes may keep running an old image. Tag with the git SHA, make tags immutable in the registry, optionally pin by digest.

**4. Why does PID 1 matter in a container?**
PID 1 receives SIGTERM from Kubernetes. If a shell is PID 1 without `exec`, the app never gets the signal, can't drain, and is SIGKILLed after the grace period (exit 137), dropping in-flight requests.

## CI/CD

**5. Walk me through your pipeline.**
On every push: lint and unit tests per service in a matrix, Helm lint and schema validation, Docker build with layer caching. On main: assume an AWS role via GitHub OIDC, push SHA-tagged images to ECR (immutable, scanned), then commit the new tag into the environment values file. Argo CD in the cluster pulls that commit and rolls it out. CI never holds cluster credentials.

**6. How does GitHub Actions authenticate to AWS without keys?**
The job requests an OIDC token from GitHub (needs `id-token: write`). It calls `AssumeRoleWithWebIdentity`; AWS validates the issuer, the audience and the `sub` claim (repo, branch or environment) against the role's trust policy and returns 1-hour credentials. The `sub` condition is the critical control.

**7. What are DORA metrics and how does your pipeline affect them?**
Deployment frequency, lead time for changes, change failure rate, time to restore. Small automated deploys raise frequency and cut lead time; tests, scans and canaries lower change failure rate; Git-revert rollback and good observability cut time to restore.

**8. Rolling vs blue/green vs canary?**
Rolling replaces pods gradually: cheap, but both versions serve at once and rollback is another rollout. Blue/green runs a full second stack and switches traffic at once: instant rollback, double cost during the switch. Canary sends a small share of traffic to the new version and promotes it on good metrics: lowest risk, needs traffic splitting and automated analysis.

**9. A deployment went out and error rate jumped. What do you do?**
Mitigate first: roll back (in GitOps, revert the commit or the image-tag bump; in an emergency disable auto-sync and roll back). Confirm recovery on the dashboard. Then investigate with the diff between versions, logs and traces, and add a test or a canary check so it can't happen the same way again.

## GitOps and Helm

**10. What is GitOps? Push vs pull deployment?**
Desired state in Git, applied and continuously reconciled by an in-cluster agent. Push (CI runs kubectl) needs cluster credentials in CI and doesn't correct drift. Pull (Argo CD) keeps credentials inside the cluster, corrects drift and makes Git the audit log.

**11. Argo CD shows Synced but Degraded. Meaning?**
The cluster matches Git exactly, but the resources are unhealthy, so Git describes something broken (bad image, bad config). Fix by committing a fix or revert. Pressing Sync again changes nothing.

**12. Someone hot-fixed production with `kubectl edit` and it disappeared. Why?**
Self-heal reconciled the live state back to Git. That is intended. The hotfix belongs in Git, or auto-sync must be paused deliberately during the incident and the change committed afterwards.

**13. How do you handle secrets in GitOps?**
Never plain in Git. Options: External Secrets Operator pulling from AWS Secrets Manager/SSM (my preference on AWS), Sealed Secrets (encrypted in Git, decrypted in cluster), SOPS with KMS. Pods get AWS access via Pod Identity.

**14. Helm: how do you debug a broken chart?**
`helm lint`, `helm template --debug` and read the rendered YAML around the error line; check `helm get values` and `helm get manifest` on the release; validate rendered output with kubeconform in CI.

## Kubernetes networking on AWS

**15. How does traffic reach a pod in your setup?**
DNS → internet-facing ALB in public subnets (created by the AWS Load Balancer Controller from the Ingress) → target group in IP mode → pod IP in a private subnet directly (VPC CNI) → container port 8080. The ALB health-checks `/healthz` per pod.

**16. Users get 502s during every deployment. Why and how do you fix it?**
Pods stop before the ALB deregisters them, or new pods get traffic before they're ready. Fix with readiness probes, a `preStop` sleep, graceful shutdown that drains connections, the controller's pod readiness gates, and a shorter deregistration delay that still exceeds the longest request.

**17. Why should readiness not check downstream services?**
If orders' readiness depended on catalog, a catalog outage would pull every orders pod out of the load balancer, making a partial outage total and blocking features that don't need catalog. Readiness checks what the pod owns; dependency failures are handled per request with timeouts, clear 503s and later circuit breakers.

## Behavioural

**18. Tell me about a deployment that went wrong.**
**Your story.** Cover detection (who noticed, how fast), decision to roll back, communication, root cause, and the pipeline change you'd make now (automated tests, canary, smaller changes, feature flags).

**19. How would you introduce CI/CD to a team that deploys manually?**
Start by automating what they already do and making it visible: scripted builds, then tests in CI, then automated deploys to a non-prod environment, then production with approvals. Measure lead time and failure rate before and after so the value is visible. Keep a manual rollback path until trust is built.

**20. What did you learn building this lab?**
Have a crisp answer: e.g. "how much reliability is decided by small defaults: timeouts, readiness semantics, graceful shutdown and immutable tags."
