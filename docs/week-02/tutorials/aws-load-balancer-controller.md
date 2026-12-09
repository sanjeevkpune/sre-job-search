# Tutorial: AWS Load Balancer Controller, Ingress and Pod Identity

## 1. What it does

The AWS Load Balancer Controller runs in `kube-system` and watches Kubernetes objects:

| You create | It creates in AWS |
|---|---|
| `Ingress` with `ingressClassName: alb` | Application Load Balancer, listeners, rules, target groups |
| `Service type: LoadBalancer` (with the controller's annotations) | Network Load Balancer |
| `TargetGroupBinding` | registers pods into an existing target group |

It needs IAM permissions to create those. We give it an IAM role through **EKS Pod Identity** (`infra/envs/lab/addons.tf` uses the `terraform-aws-modules/eks-pod-identity` module with `attach_aws_lb_controller_policy = true`). The Helm install (`scripts/install-addons.sh`) creates the service account `kube-system/aws-load-balancer-controller` that the association points at.

## 2. Target types

- `target-type: ip` (ours): the ALB sends traffic **straight to pod IPs** (possible because of the VPC CNI). Fewer hops, correct health checks per pod.
- `target-type: instance`: ALB → NodePort on every node → kube-proxy → pod. Extra hop, can cross AZs.

## 3. Our Ingress annotations

```yaml
alb.ingress.kubernetes.io/scheme: internet-facing      # public subnets (tag kubernetes.io/role/elb=1)
alb.ingress.kubernetes.io/target-type: ip
alb.ingress.kubernetes.io/healthcheck-path: /healthz
```

Others you will meet: `certificate-arn` (HTTPS with ACM), `listen-ports`, `ssl-redirect`, `group.name` (share one ALB between many Ingresses: big cost saver), `load-balancer-attributes` (access logs to S3, idle timeout), `wafv2-acl-arn`.

## 4. Zero-downtime details

When a pod terminates, two things happen in parallel: the kubelet sends SIGTERM, and the controller deregisters the target from the ALB. If the app stops before deregistration finishes, users get 502s. Our fixes:
- `preStop: sleep 5` delays SIGTERM.
- The app drains in-flight requests (`--timeout-graceful-shutdown 20`).
- Optionally the controller's **pod readiness gate** (label the namespace `elbv2.k8s.aws/pod-readiness-gate-inject=enabled`): new pods count as Ready only after the ALB sees them healthy.
- Target group `deregistration_delay` (default 300 s) can be lowered for faster rollouts.

## 5. Pod Identity in detail

```
pod (SA aws-load-balancer-controller) ──► AWS SDK finds AWS_CONTAINER_CREDENTIALS_FULL_URI
      └──► eks-pod-identity-agent (DaemonSet, link-local 169.254.170.23)
               └──► EKS Auth API: AssumeRoleForPodIdentity ──► temporary creds for role "aws-lbc"
```

Check it:
```bash
aws eks list-pod-identity-associations --cluster-name sre-lab
kubectl -n kube-system get pods -l app.kubernetes.io/name=aws-load-balancer-controller
kubectl -n kube-system logs deploy/aws-load-balancer-controller | tail
kubectl -n kube-system exec deploy/aws-load-balancer-controller -- env | grep AWS_CONTAINER   # injected by the agent
```

## 6. Troubleshooting the ALB

| Symptom | Where to look | Usual cause |
|---|---|---|
| Ingress has no ADDRESS after 5 min | `kubectl describe ingress` events; controller logs | missing subnet tags, IAM denied (Pod Identity not associated), wrong `ingressClassName` |
| `AccessDenied` in controller logs | Pod Identity association, role policy | association namespace/SA name mismatch; controller started before association: restart it |
| ALB returns 502 | target group health in EC2 console | pods not Ready, health check path wrong, security group blocks ALB → pod port |
| ALB returns 503 | listener rules | no healthy targets / no matching rule |
| 504 | ALB idle timeout vs slow backend | slow dependency, see week 6 |
| `terraform destroy` stuck on VPC | leftover ALB/SG made by the controller | delete Ingresses before destroying (our `make down` does) |
