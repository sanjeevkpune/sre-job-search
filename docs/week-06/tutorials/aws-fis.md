# AWS Fault Injection Service (FIS)

Managed chaos for AWS resources. You define an **experiment template** (targets, actions, stop
conditions, role), then start experiments from it. Terraform: `infra/envs/lab/fis.tf`.

## 1. Concepts

| Concept | In fis.tf |
|---|---|
| **Action** (`action_id`) | `aws:eks:terminate-nodegroup-instances`, parameter `instanceTerminationPercentage = 50` |
| **Target** | the lab node group ARN, `resource_type = aws:eks:nodegroup`, `selection_mode = ALL` |
| **Stop condition** | CloudWatch alarm ARN (`fis_stop_alarm_arn`) or `none` |
| **Role** | `<cluster>-fis`, trusted by `fis.amazonaws.com`, managed policy `AWSFaultInjectionSimulatorEKSAccess` |
| **Logs** | CloudWatch log group `/aws/fis/<cluster>` |

Useful actions: `aws:ec2:stop-instances` / `terminate-instances`, `aws:ec2:send-spot-instance-interruptions`
(test Spot handling, week 10), `aws:eks:pod-delete`, `aws:eks:pod-network-latency`, `aws:eks:pod-cpu-stress`,
`aws:rds:reboot-db-instances` (with failover), `aws:rds:failover-db-cluster`, `aws:network:disrupt-connectivity`
(subnet-level, simulates an AZ network failure), `aws:fis:inject-api-throttle-error` (AWS API throttling),
`aws:ssm:send-command` (run anything on instances), and **scenarios** like "AZ Availability: Power Interruption".

## 2. Run it

```bash
make up                                                     # EKS lab, ~0.30 USD/h (week 1)
# deploy the shop, port-forward the frontend, start probes in another terminal:
make chaos EXP=k8s-pod-kill   # or just make load
terraform -chdir=infra/envs/lab apply -var enable_fis=true
make fis-start
aws fis list-experiments --query 'experiments[].{id:id,state:state.status}'
kubectl get nodes -w                                        # watch nodes go NotReady and new ones join
aws fis stop-experiment --id <id>                           # emergency stop
terraform -chdir=infra/envs/lab apply -var enable_fis=false # remove templates when done
```

What to measure: did the shop stay up (replicas spread across nodes)? How long until replacement
nodes were `Ready` (typically 2–4 min)? Did pods reschedule (enough capacity on survivors)? Did
`ShopServiceDown` fire? With 2 nodes and 50% termination you lose half the capacity: this is
where topology spread and PDBs earn their keep.

## 3. Stop conditions

Point `fis_stop_alarm_arn` at an alarm that means "users are hurt", for example ALB
`HTTPCode_Target_5XX_Count` or a CloudWatch alarm on your SLO. FIS stops the experiment as soon as
the alarm enters `ALARM`. In production, no stop condition = no experiment.

## 4. Safety and cost

- FIS charges per action-minute (cents for this lab). The real cost is the EKS cluster: `make down` after.
- Scope the IAM role to the lab; FIS can only touch what the role allows.
- Tag-based targets (`resource_tags`) are convenient but can match more than you think: prefer ARNs in a lab.
- Use `experiment_options { empty_target_resolution_mode = "fail" }` in production so a typo doesn't silently do nothing.

## 5. FIS vs Chaos Mesh

| | FIS | Chaos Mesh |
|---|---|---|
| Scope | AWS infrastructure (EC2, EKS nodes, RDS, network, API errors) + some pod actions | Kubernetes pods/containers (network, IO, time, DNS, HTTP) |
| Install | none (managed) | Helm, privileged DaemonSet |
| Guard rails | IAM role, CloudWatch stop conditions | namespace filter, RBAC |
| Best for | node/AZ/RDS failure, Spot interruption | app-level faults in the cluster |

Use both: FIS for "the infrastructure under Kubernetes fails", Chaos Mesh for "a pod or its network misbehaves".
