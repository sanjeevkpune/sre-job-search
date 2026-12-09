# Week 1 interview questions with model answers

Answer out loud first, then compare. Where it says **Your story**, add a real example from your 15 years in production support.

## AWS account and IAM

**1. Why should you never use the root user day to day?**
Root has unrestricted access that IAM policies cannot limit, including closing the account. If its credentials leak, there is no containment. I protect it with MFA, keep no access keys, and use it only for root-only tasks. Humans log in through Identity Center with MFA and short-lived role credentials.

**2. IAM user vs IAM role?**
A user is a permanent identity with long-lived credentials (password, access keys). A role has no credentials of its own; a trusted principal assumes it and gets temporary credentials from STS. Roles are preferred for people (via SSO), services (EC2 instance profiles, Lambda), pods (Pod Identity) and CI (GitHub OIDC), because nothing long-lived can leak.

**3. How is an IAM request evaluated?**
Default deny. An explicit Deny anywhere wins. SCPs, permission boundaries and session policies must allow the action (they only filter). Then an identity- or resource-based Allow grants it. Otherwise it is denied.

**4. How would you get to least privilege for an existing broad role?**
Look at Access Advisor for services never used, then use IAM Access Analyzer to generate a policy from CloudTrail activity, review it, apply it in a non-prod account first, and monitor CloudTrail for AccessDenied before rolling out. Keep the old policy ready for rollback.

**5. A developer says "I get AccessDenied". How do you troubleshoot?**
`aws sts get-caller-identity` to confirm which role they are actually using. Find the failed call in CloudTrail (`errorCode`). Decode the authorization message if present. Check for explicit denies (SCP, boundary, resource policy, KMS key policy), then whether any policy allows the action on that exact resource ARN, with the conditions met (region, tags, MFA, source VPC).

**6. What does CloudTrail record and how have you used it in incidents?**
Every management API call: who, what, when, from which IP, with request parameters. Event history is 90 days; a trail delivers to S3 for long retention and Athena queries. In incidents I use it to answer "what changed?": who modified a security group, scaled a node group to zero, or deleted a resource. **Your story:** a change that caused an outage and how long it took to find without an audit log.

**7. How do you stop a surprise AWS bill?**
Budgets with actual and forecast alerts, Cost Anomaly Detection, tagging so every cost has an owner, automatic teardown of labs, and reviewing the top cost drivers weekly. Billing data lags by hours, so for runaway risks I also use service quotas and guardrails (SCPs denying very large instance types in sandboxes).

## Terraform

**8. Why remote state? Why locking?**
Remote state gives the team one source of truth, survives laptops and lets CI run Terraform. Locking stops two runs writing state at the same time, which could corrupt it or lose resources from tracking. With Terraform ≥ 1.10 I use S3 native locking (`use_lockfile = true`); older setups use a DynamoDB table.

**9. What is drift and how do you handle it?**
Drift is when real infrastructure differs from code, usually from manual console changes. `terraform plan` or `plan -refresh-only` detects it. I decide whether to revert it (apply) or adopt it (update code), find out why it happened, and prevent it with read-only console access in prod and scheduled drift checks in CI.

**10. State file lost or corrupted. What do you do?**
Stop all applies. Restore the previous version from S3 bucket versioning. If no backup exists, rebuild state with `import` blocks for each resource, verify with `plan` that it shows no changes, then apply guardrails (versioning, `prevent_destroy`, restricted bucket access).

**11. `count` vs `for_each`?**
`count` indexes by number, so removing an item in the middle shifts indexes and recreates resources. `for_each` keys by a string, so items are stable. I use `for_each` for collections and `count` only for on/off toggles.

**12. How do you manage Terraform in a team?**
Remote state with locking and versioning; pinned providers and modules; `.terraform.lock.hcl` committed; plan on every PR posted as a comment; apply only from main after review; OIDC credentials in CI; separate state per environment (often separate accounts); policy checks (tflint, checkov, OPA) in CI; no manual changes.

**13. What does `# forces replacement` in a plan mean and why care?**
Terraform will destroy and recreate the resource because an immutable attribute changed. For a database or a node group that can mean data loss or downtime. I check it carefully and use `create_before_destroy`, `moved` blocks or a different migration path.

## Networking

**14. What makes a subnet public?**
Its route table has a default route to an Internet Gateway. Resources still need a public IP to be reachable from the internet.

**15. Why do private subnets need a NAT gateway, and what does it cost?**
So resources can start outbound connections (pull images, call APIs) without being reachable from outside. It costs per hour and per GB processed. One per AZ for availability; one total for cheap labs. VPC endpoints remove NAT traffic for AWS services.

**16. Security group vs NACL?**
Security groups are stateful, attached to network interfaces, allow-only, and can reference other security groups. NACLs are stateless, attached to subnets, have allow and deny rules evaluated in number order, and need return traffic (ephemeral ports) allowed explicitly.

**17. A service in a private subnet cannot reach an external API. Walk me through it.**
DNS resolution first. Then the route table: is there `0.0.0.0/0` to a NAT gateway, and is the NAT healthy in a public subnet with a route to the IGW? Then the security group outbound rule, NACLs both directions, the remote side's IP allow-list (it must allow the NAT's Elastic IP), and finally Flow Logs or Reachability Analyzer for evidence.

**18. Why are EKS private subnets /20 in your design?**
The VPC CNI gives every pod a VPC IP, so subnets run out much faster than with VM workloads. /20 gives about 4,091 IPs per AZ. Prefix delegation helps further.

## EKS and Kubernetes

**19. What does AWS manage in EKS and what do you manage?**
AWS runs and patches the control plane (API server, etcd, scheduler, controllers) across three AZs. I manage worker nodes (AMIs, scaling, patching), add-on versions, upgrades, networking choices, IAM access, and of course the workloads.

**20. How do you upgrade an EKS cluster?**
Check release notes and deprecated APIs (Upgrade insights, pluto). Upgrade the control plane one minor version, then the add-ons, then node groups (rolling, respecting PDBs), then cluster tools. Test in a lower environment first, have a rollback plan, and watch for the extended-support date because it raises the control-plane price.

**21. How does a pod get AWS permissions without access keys?**
EKS Pod Identity (association between a service account and an IAM role, served by the Pod Identity agent) or IRSA (service-account annotation, the cluster's OIDC provider, and a web-identity trust policy). Both give temporary credentials scoped to that service account.

**22. Liveness vs readiness probe?**
Liveness failing restarts the container. Readiness failing removes the pod from Service endpoints without restarting. A liveness check that depends on a downstream database can restart every pod at once during a DB blip, so I keep liveness checks local.

**23. A pod is in CrashLoopBackOff. First three commands?**
`kubectl describe pod` (events, exit code, last state), `kubectl logs <pod> --previous` (why the last run died), `kubectl get events --sort-by=.lastTimestamp`. Then check recent changes: `kubectl rollout history` and config/secret changes.

**24. Container over its memory limit vs over its CPU limit?**
Memory: killed by the kernel OOM killer, exit code 137, `OOMKilled`. CPU: throttled, so it gets slower but keeps running. Latency spikes with throttling are a classic hidden cause.

**25. Pods are Pending. Possible reasons?**
Not enough allocatable CPU/memory on any node, taints without tolerations, node selectors/affinity that match nothing, PVC not bound or volume in another AZ, max pods per node or no free IPs in the subnet, or the autoscaler can't add nodes (quota, max size).

**26. Service is up but returns 503 / connection refused. What do you check?**
`kubectl get endpoints`: if empty, the selector doesn't match pod labels or pods aren't Ready. Then `targetPort` vs the container port, the app binding to 0.0.0.0, NetworkPolicies, and the Ingress/ALB target health.

**27. How does a rolling update avoid downtime?**
New ReplicaSet scales up while the old one scales down, limited by maxSurge/maxUnavailable, gated on readiness. With `maxUnavailable: 0`, capacity never drops. Graceful shutdown (preStop hook, handling SIGTERM, terminationGracePeriodSeconds) avoids dropped in-flight requests.

## Scenario and behavioural

**28. Walk me through setting up a new AWS environment for a product team.**
Account in an Organization with SCP guardrails; Identity Center with MFA; CloudTrail org trail, Config, GuardDuty; budgets and anomaly detection; tagging policy. Network: VPC across 3 AZs, private subnets for workloads, NAT per AZ in prod, VPC endpoints. Platform: EKS from Terraform with remote state, CI plan/apply via OIDC, access entries for teams, Pod Identity for workloads. Then observability and runbooks before go-live.

**29. Tell me about an outage caused by a manual change.**
**Your story.** Structure: situation, the change, impact, how you found it (or how long it took without an audit trail), the fix, and what you'd do now: infrastructure as code, peer-reviewed plans, CloudTrail alerts on sensitive API calls.

**30. You have 15 years in production support. Why SRE?**
Support taught me how systems fail and how users feel it. SRE lets me fix the causes with engineering: measurable reliability targets, automation that removes toil, and design changes that stop the same incident happening twice. This lab repo shows that shift, from responding to tickets to building and operating the platform as code.
