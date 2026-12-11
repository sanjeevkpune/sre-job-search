# Week 1: AWS foundation and EKS

> **Goal for Saturday:** one command builds a full EKS cluster from code (`make up`)
> and one command destroys it (`make down`). Everything in weeks 2–12 sits on this.

| | |
|---|---|
| **Branch** | `week-01` (starts from `main`) |
| **Time** | 6 h/day: 1.5 h study, 3 h lab, 1 h notes, 30 min review |
| **AWS cost** | about USD 0.25–0.40/hour while the cluster runs. Destroy every evening. |
| **New in this branch** | `infra/bootstrap`, `infra/envs/lab`, `k8s/week01`, `Makefile`, `scripts/`, CI validation |

## What you build

```
                         ap-south-1 (Mumbai)
 ┌──────────────────────────────── VPC 10.0.0.0/16 ─────────────────────────────────┐
 │   AZ a                       AZ b                       AZ c                      │
 │ ┌───────────────┐         ┌───────────────┐         ┌───────────────┐            │
 │ │ public /24    │         │ public /24    │         │ public /24    │  ← ALB/NLB │
 │ │  NAT gateway  │         │               │         │               │            │
 │ └──────┬────────┘         └───────────────┘         └───────────────┘            │
 │        │ outbound only                                                            │
 │ ┌──────┴────────┐         ┌───────────────┐         ┌───────────────┐            │
 │ │ private /20   │         │ private /20   │         │ private /20   │  ← nodes,  │
 │ │  EKS node     │         │  EKS node     │         │               │    pods    │
 │ └───────────────┘         └───────────────┘         └───────────────┘            │
 │                         S3 gateway endpoint (free)                                │
 └───────────────────────────────────────────────────────────────────────────────────┘
          ▲ kubectl (HTTPS)            EKS control plane (run by AWS)
   your laptop ── IAM Identity Center (short-lived creds)
   Terraform state ── S3 bucket (versioned, encrypted, S3-native lock file)
   Audit ── CloudTrail → S3      Cost guardrail ── AWS Budgets → email
```

## Repository layout after this week

```
.
├── Makefile                     # make help: up / down / hello / broken / cost
├── scripts/
│   ├── check-tools.sh           # verifies your laptop has every tool
│   └── cost-guard.sh            # lists anything still costing money
├── infra/
│   ├── bootstrap/               # run once: state bucket, budget, CloudTrail
│   └── envs/lab/                # VPC + EKS (built and destroyed daily)
├── k8s/
│   ├── kind-config.yaml         # free local cluster option
│   └── week01/                  # hello app + 5 broken scenarios
├── .github/workflows/validate.yml
└── docs/week-01/                # this guide, tutorials, interview Q&A, troubleshooting
```

---

## Sunday (2 h): laptop setup

1. **Windows users:** install WSL2 with Ubuntu (`wsl --install -d Ubuntu` in an admin PowerShell), reboot, and do everything inside the Ubuntu terminal. **Mac users:** install Homebrew.
2. Install the tools:

   | Tool | Ubuntu / WSL | macOS |
   |---|---|---|
   | Git, jq, make, unzip | `sudo apt install -y git jq make unzip` | `brew install git jq` |
   | AWS CLI v2 | `curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o awscliv2.zip && unzip awscliv2.zip && sudo ./aws/install` | `brew install awscli` |
   | Terraform ≥ 1.10 | HashiCorp apt repo, see [install docs](https://developer.hashicorp.com/terraform/install) | `brew tap hashicorp/tap && brew install hashicorp/tap/terraform` |
   | kubectl | `curl -LO "https://dl.k8s.io/release/$(curl -Ls https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" && sudo install kubectl /usr/local/bin/` | `brew install kubectl` |
   | k9s (optional) | `curl -sS https://webinstall.dev/k9s \| bash` | `brew install k9s` |
   | kind (optional, free local cluster) | see [kind docs](https://kind.sigs.k8s.io/docs/user/quick-start/#installation) | `brew install kind` |

3. Clone this repo and check the tools:
   ```bash
   git clone https://github.com/sanjeevkpune/sre-job-search.git && cd sre-job-search
   git checkout week-01
   make tools
   ```
4. VS Code extensions: HashiCorp Terraform, YAML (Red Hat), Kubernetes.

---

## Monday: account hygiene

**Study (1.5 h):** read [tutorials/aws-account-iam.md](tutorials/aws-account-iam.md).

**Lab (3 h):**

1. Sign in as root. **Billing → Account → IAM user and role access to billing** → activate.
2. **Root MFA:** top-right menu → Security credentials → Assign MFA device (authenticator app). Confirm root has **no access keys**.
3. **IAM Identity Center:** console → IAM Identity Center → Enable (in `ap-south-1`).
   - Users → Add user (your name and email). Accept the invite email and set a password + MFA.
   - Permission sets → Create → Predefined → `AdministratorAccess` (session duration 8 h).
   - AWS accounts → select your account → Assign users → your user → `AdministratorAccess`.
   - Copy the **AWS access portal URL** (Settings → Identity source).
4. Configure the CLI with SSO (no access keys on disk):
   ```bash
   aws configure sso
   # SSO session name: lab
   # SSO start URL: <portal URL>
   # SSO region: ap-south-1
   # pick your account and AdministratorAccess
   # default region: ap-south-1, output: json, profile name: lab
   export AWS_PROFILE=lab          # add to ~/.bashrc
   aws sso login
   aws sts get-caller-identity     # shows an assumed-role ARN, not root
   ```
5. Sign out of root. From now on you only use the portal or `aws sso login`.
6. **Bootstrap stack** (state bucket, $50 budget, CloudTrail):
   ```bash
   cd infra/bootstrap
   cp terraform.tfvars.example terraform.tfvars   # set owner and alert_email
   terraform init
   terraform plan          # read it: 1 budget, 2 buckets + settings, 1 trail
   terraform apply
   terraform output state_bucket
   ```
7. Confirm the budget subscription email from AWS.
8. Check CloudTrail works: console → CloudTrail → Event history → filter `Event name = CreateBucket`. You should see the buckets you just created, with your SSO role as the user.

**Done when:** `aws sts get-caller-identity` shows an `AWSReservedSSO_AdministratorAccess` role, the budget exists, and CloudTrail shows your actions.

---

## Tuesday: Terraform

**Study:** [tutorials/terraform.md](tutorials/terraform.md).

**Lab:**

1. Read every file in `infra/envs/lab/` and write one line per resource in your notes saying what it does.
2. Create the backend config:
   ```bash
   cd infra/envs/lab
   cp backend.hcl.example backend.hcl   # paste the bucket name from bootstrap
   cp terraform.tfvars.example terraform.tfvars
   terraform init -backend-config=backend.hcl
   terraform validate
   ```
3. **Practise state commands on something cheap.** Comment out `eks.tf` temporarily (rename to `eks.tf.off`), then:
   ```bash
   terraform plan -out=vpc.tfplan
   terraform apply vpc.tfplan
   terraform state list
   terraform state show module.vpc.aws_vpc.this[0]
   ```
4. **See locking work:** open two terminals and run `terraform plan` in both at once. The second prints `Error acquiring the state lock`. Look in the S3 bucket: a `.tflock` object exists while the first run holds the lock.
5. **Create drift on purpose:** in the console, add a tag `Drift=yes` to the VPC. Run `terraform plan` and see Terraform propose removing it. Apply to fix the drift.
6. `terraform destroy`, rename `eks.tf.off` back to `eks.tf`.

**Done when:** you can explain what is in the state file, what the lock file is for, and what drift looks like in a plan.

---

## Wednesday: VPC networking

**Study:** [tutorials/vpc-networking.md](tutorials/vpc-networking.md).

**Lab:**

1. With `eks.tf` still switched off, apply only the network:
   ```bash
   terraform apply -target=module.vpc -target=aws_vpc_endpoint.s3
   ```
2. In the console, find and draw on paper: the VPC, 6 subnets, the Internet Gateway, the NAT gateway (and which subnet it sits in), and the route tables. For each route table write which subnets use it and where `0.0.0.0/0` goes.
3. Check subnet tags: public subnets have `kubernetes.io/role/elb=1`, private ones `kubernetes.io/role/internal-elb=1`.
4. Answer from the console: how many free IPs does each private subnet have? (Subnets → Available IPv4 addresses. A /20 has 4,096 minus 5 reserved.)
5. Optional: enable VPC Flow Logs to CloudWatch for 30 minutes and look at ACCEPT/REJECT records.
6. `terraform destroy`.

**Done when:** you can draw the network from memory and explain why nodes go in private subnets.

---

## Thursday: EKS cluster

**Study:** [tutorials/eks.md](tutorials/eks.md).

**Lab:**

1. Build everything (15–20 min):
   ```bash
   cd ../../..         # repo root
   make up             # init + apply + update-kubeconfig + get nodes
   ```
2. Explore:
   ```bash
   kubectl get nodes -o wide          # 2 Ready nodes, private IPs only
   kubectl get pods -A                # coredns, aws-node (VPC CNI), kube-proxy, metrics-server, pod identity agent
   kubectl top nodes
   aws eks list-access-entries --cluster-name sre-lab
   aws eks describe-cluster --name sre-lab --query 'cluster.{version:version,endpoint:endpoint,status:status}'
   aws eks list-addons --cluster-name sre-lab
   ```
3. In the console: EKS → sre-lab → Compute (node group, ASG), Add-ons, Access (access entries), Observability (control-plane logs in CloudWatch → `/aws/eks/sre-lab/cluster`).
4. Find one audit log line in CloudWatch Logs Insights:
   ```
   fields @timestamp, user.username, verb, objectRef.resource
   | filter verb = "list" and objectRef.resource = "pods"
   | sort @timestamp desc | limit 20
   ```
5. `make down` at the end of the day. Then `make cost` to confirm nothing is left.

**Done when:** `kubectl get nodes` shows Ready nodes and you can explain who manages each part.

---

## Friday: Kubernetes refresh and break things

**Study:** [tutorials/kubernetes-kubectl.md](tutorials/kubernetes-kubectl.md).

**Lab** (on EKS after `make up`, or free on `make kind-up`):

1. Deploy the hello app and look at it:
   ```bash
   make hello
   kubectl -n hello get deploy,rs,pods,svc,endpoints -o wide
   kubectl -n hello port-forward svc/hello 8080:80 &
   for i in $(seq 1 6); do curl -s localhost:8080/hostname; echo; done   # different pod names
   ```
2. **Rolling update and rollback:**
   ```bash
   kubectl -n hello set image deploy/hello hello=registry.k8s.io/e2e-test-images/agnhost:2.52
   kubectl -n hello rollout status deploy/hello
   kubectl -n hello rollout history deploy/hello
   kubectl -n hello rollout undo deploy/hello
   ```
3. **Self-healing:** `kubectl -n hello delete pod -l app=hello --wait=false` and watch new pods appear with `kubectl -n hello get pods -w`.
4. **Scale:** `kubectl -n hello scale deploy/hello --replicas=6`.
5. **Troubleshooting drill:** `make broken`. Five deployments fail in five different ways. For each one, diagnose it using only `get`, `describe`, `logs --previous` and `get events`, write the root cause in your notes, then check against [troubleshooting.md](troubleshooting.md). Fix each YAML and re-apply.
6. `make broken-clean hello-clean`, then `make down`.

---

## Saturday: deliverable

- [ ] Code in Git; remote state in S3 with `use_lockfile = true` and bucket versioning on
- [ ] VPC with 3 public + 3 private subnets and one NAT gateway
- [ ] EKS cluster with a managed node group; `kubectl get nodes` shows Ready nodes
- [ ] `make up` and `make down` both work from a clean checkout. Time them and note the times.
- [ ] README note with the two commands and the hourly cost
- [ ] Budget alert email confirmed, CloudTrail shows your API calls
- [ ] Written answers to the five broken scenarios
- [ ] Read [interview-questions.md](interview-questions.md) out loud

## Cost table (approximate, ap-south-1; check the [AWS pricing calculator](https://calculator.aws/))

| Item | Approx. cost | Notes |
|---|---|---|
| EKS control plane | USD 0.10/h | standard support; extended support is 6× more |
| 2 × t3.large on-demand | ~USD 0.18/h | about 0.09/h each |
| NAT gateway | ~USD 0.056/h + per GB | the classic forgotten cost |
| CloudWatch control-plane logs | cents/day | ingestion + storage |
| S3 state, CloudTrail | cents/month | first trail's management events are free |
| **Running total** | **~USD 0.35/h ≈ USD 8.40/day** | destroy nightly: ~USD 2/day for 6 hours |

## Files in this week's docs

- [tutorials/aws-account-iam.md](tutorials/aws-account-iam.md): root, IAM, Identity Center, Budgets, CloudTrail
- [tutorials/terraform.md](tutorials/terraform.md): language, state, locking, modules, workflow
- [tutorials/vpc-networking.md](tutorials/vpc-networking.md): CIDR, subnets, routing, NAT, SG vs NACL, endpoints
- [tutorials/eks.md](tutorials/eks.md): control plane, nodes, add-ons, access entries, Pod Identity, upgrades
- [tutorials/kubernetes-kubectl.md](tutorials/kubernetes-kubectl.md): objects, probes, resources, debugging
- [interview-questions.md](interview-questions.md): 30 questions with model answers
- [troubleshooting.md](troubleshooting.md): 15 scenarios with symptoms, diagnosis and fix

**Next week:** you replace the hello app with a real microservice shop, build it in GitHub Actions and deploy it with Argo CD.

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
