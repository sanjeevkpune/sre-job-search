# Week 1 command reference: AWS, Terraform, VPC, EKS, kubectl

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, the scripts in `scripts/`, the CI workflow and the root README. Each one comes with what it
does and the flags that matter.

- `<pod>`, `<ns>`, `<vpc>` and other words in angle brackets are placeholders: put in your own value.
- Lab defaults: region `ap-south-1`, cluster `sre-lab`, the week-1 app lives in namespace `hello`.
- ⚠️ marks a command that deletes something or costs money. Read the plan or the output before you press Enter.

---

## 1. Make targets (Makefile)

`make help` lists them all. Each target is a short alias for the commands in the "Runs" column.

| Target | What it does | Runs |
|---|---|---|
| `make help` | Lists every target with its one-line description. | `grep` for lines with `##` in the Makefile, then `awk` to print them as a table |
| `make tools` | Checks that every tool for the lab is installed and prints its version. | `./scripts/check-tools.sh` |
| `make bootstrap` | One-time setup: S3 bucket for Terraform state, a monthly budget with email alerts, and CloudTrail. Uses local state, because the state bucket doesn't exist yet. | `cd infra/bootstrap && terraform init && terraform apply` |
| `make init` | Connects the lab stack to the remote state bucket. Needs `infra/envs/lab/backend.hcl`. | `terraform init -backend-config=backend.hcl` |
| `make plan` | Shows what `make up` would create, change or destroy, and saves the plan to a file. | `terraform plan -out=lab.tfplan` |
| `make up` ⚠️ | Builds the VPC and the EKS cluster (15-20 minutes), then sets up kubectl. Starts billing by the hour. | `terraform apply -auto-approve`, then `make kubeconfig` |
| `make kubeconfig` | Points kubectl at the new cluster and lists the nodes. | `aws eks update-kubeconfig --name sre-lab --region ap-south-1`, then `kubectl get nodes -o wide` |
| `make down` ⚠️ | Destroys everything in the lab stack. Run it every evening. | deletes the `hello` namespace (so its load balancer goes), then `terraform destroy -auto-approve` |
| `make cost` | Lists anything still running that costs money by the hour. | `./scripts/cost-guard.sh ap-south-1` |
| `make hello` | Deploys the week-1 hello app and waits until it's ready. | `kubectl apply -f k8s/week01/...`, then `kubectl rollout status deploy/hello` |
| `make hello-clean` | Removes the hello app. | `kubectl delete namespace hello` |
| `make broken` | Deploys five deliberately broken apps to practise troubleshooting. | `kubectl apply -f k8s/week01/broken/` |
| `make broken-clean` | Removes the broken apps. | `kubectl delete -f k8s/week01/broken/` |
| `make kind-up` | Creates a free local Kubernetes cluster in Docker (no AWS). | `kind create cluster --config k8s/kind-config.yaml` |
| `make kind-down` | Deletes the local kind cluster. | `kind delete cluster --name sre-lab` |
| `make fmt` | Formats all Terraform files the standard way. | `terraform fmt -recursive infra` |
| `make validate` | Checks the Terraform for syntax and type errors, without touching AWS. | `terraform init -backend=false` then `terraform validate`, for bootstrap and lab |

You can run several targets in one go: `make broken-clean hello-clean`.

---

## 2. Getting started (root README)

| Command | What it does |
|---|---|
| `git clone https://github.com/sanjeevkpune/sre-job-search.git` | Downloads the repo. |
| `cd sre-job-search` | Moves into the repo folder. |
| `git checkout week-01` | Switches to the week-1 branch. Each later week is its own branch and includes everything before it. |
| `make help` | Shows what you can run. |

---

## 3. Installing the tools

| Command | What it does |
|---|---|
| `curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o awscliv2.zip && unzip awscliv2.zip && sudo ./aws/install` | Installs AWS CLI v2 on Linux. `-o` saves the download to a file. |
| `curl -LO "https://dl.k8s.io/release/$(curl -Ls https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" && sudo install kubectl /usr/local/bin/` | Downloads the latest stable kubectl and installs it. `-L` follows redirects; `-O` keeps the remote file name. |
| `curl -sS https://webinstall.dev/k9s \| bash` | Installs k9s, a terminal UI for Kubernetes. Piping a script into bash runs it, so read it first if you don't trust the source. |

### Version checks in `scripts/check-tools.sh` (`make tools`)

| Command | Checks |
|---|---|
| `git --version` | Git is installed |
| `aws --version` | AWS CLI (you need v2) |
| `terraform version` | Terraform (the CI pins `~1.10`) |
| `kubectl version --client` | kubectl. `--client` skips contacting a cluster. |
| `jq --version` | jq, the JSON processor used in scripts |
| `docker --version` | Docker (from week 2 and for kind) |
| `helm version --short` | Helm (from week 2) |
| `python3 --version` | Python 3 (from week 2) |
| `kind version` | kind, for the free local cluster |

---

## 4. AWS CLI

### Sign-in and identity

| Command | What it does |
|---|---|
| `aws configure sso` | One-time wizard that saves an IAM Identity Center (SSO) profile in `~/.aws/config`. |
| `aws sso login` / `aws sso login --profile lab` | Opens the browser to sign in and caches short-lived credentials. Run it again when they expire. |
| `echo $AWS_PROFILE` | Shows which profile the CLI and Terraform use now. An empty or wrong profile explains most "access denied" errors. |
| `aws sts get-caller-identity` | Shows which account and role you are using. Run it first whenever something fails with a permissions error. |
| `aws sts decode-authorization-message --encoded-message <msg>` | Decodes the long encoded reason in some "UnauthorizedOperation" errors into readable JSON. |
| `aws iam list-roles --query 'Roles[?starts_with(RoleName, \`AWSReservedSSO\`)].RoleName'` | Lists the roles created by SSO permission sets. `--query` filters with JMESPath. |
| `aws iam simulate-principal-policy --policy-source-arn <role-arn> --action-names s3:GetObject --resource-arns arn:aws:s3:::bucket/key` | Asks IAM "would this role be allowed to do this?" without doing it. Good for debugging policies. |

### Cost guard rails

| Command | What it does |
|---|---|
| `aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)"` | Lists your budgets. The inner command prints only the account ID (`--output text`). |
| `aws budgets describe-notifications-for-budget --account-id <id> --budget-name <name>` | Shows the alert thresholds of one budget. Use it when budget emails don't arrive. |
| `aws cloudtrail describe-trails` | Lists CloudTrail trails. Check that the bootstrap trail exists. |
| `aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=<event>` | Searches the last 90 days of API calls: who did what, and when. |
| `aws service-quotas list-service-quotas --service-code ec2 --query 'Quotas[?contains(QuotaName, \`On-Demand\`)].[QuotaName,Value]' --output table` | Shows your EC2 vCPU limits. A low limit makes node groups fail to launch. |

### Commands in `scripts/cost-guard.sh` (`make cost`)

| Command | Finds |
|---|---|
| `aws eks list-clusters --region <region> --query 'clusters' --output text` | EKS clusters ($0.10 an hour each for the control plane) |
| `aws ec2 describe-nat-gateways --region <region> --filter Name=state,Values=available,pending --query 'NatGateways[].[NatGatewayId,VpcId,State]' --output table` | NAT gateways (charged per hour plus per GB processed) |
| `aws ec2 describe-instances --region <region> --filters Name=instance-state-name,Values=running,pending --query '...' --output table` | Running EC2 instances (worker nodes), with type and Name tag |
| `aws elbv2 describe-load-balancers --region <region>` | Load balancers left behind by Kubernetes `LoadBalancer` services |
| `aws ec2 describe-addresses --region <region> --query 'Addresses[?AssociationId==null].[PublicIp,AllocationId]'` | Elastic IPs not attached to anything, which are still charged |

### EKS

| Command | What it does |
|---|---|
| `aws eks update-kubeconfig --name sre-lab --region ap-south-1` | Writes the cluster's address and an auth command into `~/.kube/config`, so kubectl can reach it. |
| `aws eks get-token --cluster-name sre-lab` | Creates the short-lived token kubectl sends. kubectl runs it for you; run it by hand to debug auth. |
| `aws eks describe-cluster --name sre-lab` | Status, version, endpoint and networking of the cluster. |
| `aws eks list-access-entries --cluster-name sre-lab` | Who can use the Kubernetes API. If your role isn't there, kubectl says "Unauthorized". |
| `aws eks list-nodegroups --cluster-name sre-lab` | Lists the managed node groups. |
| `aws eks describe-nodegroup --cluster-name sre-lab --nodegroup-name <ng> --query 'nodegroup.health'` | Health issues of a node group, such as instances that couldn't join or capacity errors. |
| `aws eks list-addons --cluster-name sre-lab` | Installed EKS add-ons (vpc-cni, coredns, kube-proxy, pod identity agent). |
| `aws eks describe-addon-versions --addon-name vpc-cni --kubernetes-version 1.36 --query 'addons[].addonVersions[0].addonVersion'` | The newest add-on version for a Kubernetes version. |
| `aws eks describe-cluster-versions --query 'clusterVersions[].[clusterVersion,status,endOfStandardSupportDate]' --output table` | Supported Kubernetes versions and when standard support ends. After that, extended support costs 6 times more. |
| `aws eks create-pod-identity-association --cluster-name sre-lab --namespace <ns> --service-account <sa> --role-arn <arn>` | Lets pods using a service account get an IAM role (EKS Pod Identity). |

### VPC and networking

| Command | What it does |
|---|---|
| `aws ec2 describe-vpcs --filters Name=tag:Project,Values=sre-lab` | Finds the lab VPC by its tag. |
| `aws ec2 describe-subnets --filters Name=vpc-id,Values=<vpc> --query 'Subnets[].[SubnetId,AvailabilityZone,CidrBlock,MapPublicIpOnLaunch]'` | Lists subnets with zone and CIDR; public subnets give out public IPs. |
| `aws ec2 describe-route-tables --filters Name=vpc-id,Values=<vpc>` | Route tables: public subnets route `0.0.0.0/0` to the internet gateway, private ones to the NAT gateway. |
| `aws ec2 describe-nat-gateways --filter Name=vpc-id,Values=<vpc>` | NAT gateway state. Private nodes can't pull images without it. |
| `aws ec2 describe-security-groups --group-ids <sg> --query 'SecurityGroups[].IpPermissions'` | The inbound rules of a security group. |
| `aws ec2 describe-network-interfaces --filters Name=vpc-id,Values=<vpc>` | Network interfaces left in the VPC. These block `terraform destroy` of a subnet. |
| `aws elbv2 describe-load-balancers` | Load balancers. One left behind by a `LoadBalancer` Service also blocks destroying the VPC. |

---

## 5. Terraform

### Everyday workflow

| Command | What it does |
|---|---|
| `terraform init` | Downloads providers and modules and connects the backend. Run it in each folder first, and again after changing versions or the backend. |
| `terraform init -backend-config=backend.hcl` | Same, with the state bucket settings read from a file that isn't in Git. |
| `terraform init -reconfigure -backend-config=backend.hcl` | Connects to a different backend and forgets the old one. |
| `terraform init -migrate-state` | Moves existing state to a new backend (for example from local to S3). |
| `terraform -chdir=infra/bootstrap output state_bucket` | Prints one output value from another folder. `-chdir` runs Terraform as if you were in that folder. |
| `terraform fmt -recursive` | Formats every `.tf` file. CI runs `terraform fmt -check -recursive infra` and fails if anything isn't formatted. |
| `terraform validate` | Checks syntax and types without calling AWS. |
| `terraform plan` / `terraform plan -out=lab.tfplan` | Shows what would change. `-out` saves the exact plan. **Always read it**: look for "destroy" and "replace". |
| `terraform apply lab.tfplan` ⚠️ | Applies exactly the saved plan, nothing else. |
| `terraform destroy` ⚠️ | Deletes everything in this state. `make down` runs it with `-auto-approve`. |
| `terraform output` | Prints the stack's outputs (cluster name, VPC ID and so on). |
| `terraform workspace new dev` | Creates a separate state in the same backend. This repo uses separate folders per environment instead. |
| `terraform providers lock -platform=linux_amd64 -platform=darwin_arm64` | Records provider checksums for each platform in `.terraform.lock.hcl`, so CI and Macs agree. |

### State surgery (only when you know why)

| Command | What it does |
|---|---|
| `terraform state list` | Every resource Terraform manages in this state. |
| `terraform state show 'module.eks.aws_eks_cluster.this[0]'` | All attributes of one resource, as Terraform last saw it. |
| `terraform plan -refresh-only` | Shows drift: changes made outside Terraform (for example in the console), without changing anything. |
| `terraform state mv aws_s3_bucket.old aws_s3_bucket.new` | Renames a resource in state after you renamed it in code, so Terraform doesn't destroy and recreate it. |
| `terraform state rm aws_s3_bucket.keep_but_unmanage` ⚠️ | Stops managing a resource without deleting it in AWS. |
| `terraform import aws_s3_bucket.logs my-existing-bucket` | Brings an existing AWS resource under Terraform management. |
| `terraform force-unlock <LOCK_ID>` ⚠️ | Removes a stale state lock after a crashed run. Make sure nobody else is running Terraform. |
| `terraform plan -target=module.vpc` | Plans only part of the stack. For emergencies only; it hides other changes. |
| `terraform apply -replace='module.eks.module.eks_managed_node_group["default"].aws_eks_node_group.this[0]'` ⚠️ | Forces one resource to be destroyed and rebuilt, for example a broken node group. |

---

## 6. kubectl

### Look around

| Command | What it does |
|---|---|
| `kubectl get nodes` | Lists nodes and whether they are `Ready`. |
| `kubectl get nodes -L eks.amazonaws.com/nodegroup,node.kubernetes.io/instance-type,topology.kubernetes.io/zone` | Same, with extra columns from node labels (`-L`): node group, instance type, zone. |
| `kubectl get pods -n <ns> -o wide` | Pods with their node and IP. `-o wide` adds columns. |
| `kubectl -n hello get pods -w` | Watches pods change live (`-w`). Stop it with Ctrl+C. |
| `kubectl get pods -A --field-selector=status.phase!=Running` | Every pod in every namespace (`-A`) that isn't running. |
| `kubectl get svc,endpoints -n <ns>` | Services and the pod IPs behind them. |
| `kubectl get endpoints <svc>` / `kubectl -n hello get endpoints broken-notready` | The pod IPs a Service sends traffic to. Empty means no ready pod matches the selector. |
| `kubectl get events -n <ns> --sort-by=.lastTimestamp` | Recent events, newest last: scheduling failures, image pulls, probe failures, OOM kills. |
| `kubectl get pod <pod> -o yaml` | The full object, including status. |
| `kubectl get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[0].restartCount}{"\n"}{end}'` | Prints one line per pod with its restart count. `jsonpath` picks fields. |
| `kubectl explain deployment.spec.strategy` | Built-in documentation for any field. |
| `kubectl top pods -n <ns> --containers` / `kubectl top pod` / `kubectl top` | Current CPU and memory use per pod or container. Needs metrics-server. |
| `kubectl -n kube-system get ds aws-node -o jsonpath='{.spec.template.spec.containers[0].image}'` | The image (and so the version) of the VPC CNI. |

### Debug a pod

| Command | What it does |
|---|---|
| `kubectl describe pod <pod> -n <ns>` | The most useful debug command: container states, last termination reason (for example `OOMKilled`, exit code 137), probe failures, and events at the bottom. |
| `kubectl -n hello describe pod -l app=broken-imagepull` | Same for every pod with that label (`-l`). |
| `kubectl describe node <node>` | Node conditions (MemoryPressure, DiskPressure) and "Allocated resources": how much of the node the requests take. |
| `kubectl logs <pod> -n <ns> -c <container> --previous` | Logs of the **previous** container. That's where a CrashLoopBackOff tells you why it crashed. |
| `kubectl -n hello logs -l app=broken-crashloop --previous` | Same, for pods selected by label. |
| `kubectl logs -n <ns> -l app=hello --tail=50 --prefix` | Last 50 lines from every pod of the app, each line prefixed with the pod name. |
| `kubectl exec -it <pod> -n <ns> -- sh` | Opens a shell inside a running container. `-it` makes it interactive. |
| `kubectl debug -it <pod> -n <ns> --image=busybox:1.37 --target=<container>` | Adds a temporary debug container to a running pod. Use it for "distroless" images that have no shell. |
| `kubectl run tmp --rm -it --image=nicolaka/netshoot -- bash` | Starts a throwaway pod full of network tools (curl, dig, tcpdump). `--rm` deletes it when you exit. |
| `kubectl port-forward -n <ns> svc/hello 8080:80` | Makes the Service reachable at `localhost:8080` from your laptop. |
| `nslookup catalog.shop.svc.cluster.local` / `dig api.example.com` | DNS lookups, run inside a pod to test cluster or external DNS. |
| `k9s -n hello` | Terminal UI for the namespace: browse pods, logs and events with the keyboard. |

### Change things

| Command | What it does |
|---|---|
| `kubectl apply -f <file-or-folder>` | Creates or updates objects from YAML. The normal way to change a cluster (until GitOps in week 2). |
| `kubectl -n hello scale deploy/hello --replicas=6` | Changes the number of pods. |
| `kubectl -n hello delete pod -l app=hello --wait=false` ⚠️ | Deletes the app's pods to show that the Deployment recreates them. `--wait=false` returns at once. |
| `kubectl rollout status deploy/<d> -n <ns>` | Waits until a rollout finishes, or reports that it's stuck. |
| `kubectl rollout history deploy/<d> -n <ns>` | Earlier versions (revisions) of a Deployment. |
| `kubectl rollout undo deploy/<d> -n <ns> [--to-revision=N]` | Rolls back to the previous (or a chosen) revision. The fastest fix after a bad deploy. |
| `kubectl rollout restart deploy/<d> -n <ns>` | Restarts all pods one by one without changing the spec. |

---

## 7. CI (`.github/workflows/validate.yml`)

| Command | What it does |
|---|---|
| `terraform fmt -check -recursive infra` | Fails the build if any Terraform file isn't formatted. Fix it locally with `make fmt`. |
| `terraform -chdir="$d" init -backend=false -input=false` and `terraform -chdir="$d" validate` | For each Terraform folder: installs providers without a backend, then validates. Never touches AWS. |
| `curl -sSL https://github.com/yannh/kubeconform/releases/latest/download/kubeconform-linux-amd64.tar.gz \| tar xz` | Downloads and unpacks kubeconform. |
| `kubeconform -strict -summary -ignore-filename-pattern 'kind-config' k8s/` | Checks every Kubernetes YAML against the official schemas. `-strict` rejects unknown fields; `kind-config` isn't a Kubernetes object, so it's skipped. |
