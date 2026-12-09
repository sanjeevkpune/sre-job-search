# Tutorial: Terraform for SREs

## 1. What Terraform does

You describe the end state in `.tf` files. Terraform compares three things and works out the difference:

```
  your code (desired)      state file (what TF built)      real cloud (actual)
         │                           │                             │
         └────────────── terraform plan ───────────────────────────┘
                                   │
                        create / update / replace / destroy
```

## 2. Language building blocks

```hcl
terraform {                      # settings: TF version, providers, backend
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }   # ~> 6.0 means >= 6.0, < 7.0
  }
}

provider "aws" { region = var.region }          # plugin that calls the AWS API

variable "region" { type = string, default = "ap-south-1" }   # input

locals { name = "sre-lab-${var.region}" }       # internal helper value

data "aws_availability_zones" "available" {}    # READ something that exists

resource "aws_s3_bucket" "logs" {               # CREATE and manage something
  bucket = "${local.name}-logs"
}

module "vpc" {                                  # reuse a folder of TF code
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 6.0"
  name    = local.name
}

output "bucket" { value = aws_s3_bucket.logs.bucket }   # result
```

Useful expressions you will meet in this repo:

| Expression | Example | Result |
|---|---|---|
| `for` | `[for i, az in local.azs : cidrsubnet("10.0.0.0/16", 4, i)]` | `["10.0.0.0/20","10.0.16.0/20","10.0.32.0/20"]` |
| `cidrsubnet(base, newbits, num)` | `cidrsubnet("10.0.0.0/16", 8, 101)` | `10.0.101.0/24` |
| `count` | `count = var.enabled ? 1 : 0` | creates 0 or 1 copies; refer to it as `res[0]` |
| `for_each` | `for_each = toset(["a","b"])` | one copy per key; stable addresses |
| `dynamic` block | see budget notifications in `infra/bootstrap/main.tf` | repeats a nested block |
| `lifecycle` | `prevent_destroy = true`, `ignore_changes = [tags]`, `create_before_destroy` | change how TF handles a resource |

**`count` vs `for_each`:** with `count`, removing the first item shifts every index, so Terraform destroys and recreates the others. With `for_each`, items are keyed by name and stay put. Prefer `for_each` for lists that change.

## 3. State

- `terraform.tfstate` is JSON mapping each resource address (`module.vpc.aws_vpc.this[0]`) to the real ID (`vpc-0abc…`) and all attributes.
- It can contain **secrets** (database passwords, keys) in plain text. Treat the bucket as sensitive: encryption, no public access, tight IAM.
- **Never edit state by hand.** Use `terraform state mv` (rename/move), `terraform state rm` (forget without deleting), `terraform import` or `import {}` blocks (adopt something that exists).

### Remote state and locking

```hcl
backend "s3" {
  bucket       = "sre-lab-tfstate-sanjeev-123456789012"
  key          = "lab/eks/terraform.tfstate"
  region       = "ap-south-1"
  encrypt      = true
  use_lockfile = true          # Terraform >= 1.10: lock is an S3 object <key>.tflock
}
```

- **Why remote:** the team shares one truth; CI can run it; it survives your laptop.
- **Why lock:** two `apply` runs at once can both read the old state and write conflicting versions. The lock makes the second run fail with `Error acquiring the state lock`.
- **Old way:** `dynamodb_table = "tf-locks"`. It still works but is deprecated in favour of `use_lockfile`. Know both.
- **Stuck lock** after a crashed run: `terraform force-unlock <LOCK_ID>`, only after confirming nobody else is running.
- **Versioning** on the bucket lets you restore an older state if one gets corrupted.

### Bootstrap problem

The state bucket must exist before any stack can use it. This repo solves it with `infra/bootstrap` (local state, run once). You can later move that state into the bucket:

```bash
# add a backend "s3" block to infra/bootstrap/versions.tf with key = "bootstrap/terraform.tfstate", then:
terraform init -migrate-state
```

## 4. Workflow

```bash
terraform init -backend-config=backend.hcl   # providers, modules, backend
terraform fmt -recursive                      # format
terraform validate                            # syntax + types
terraform plan -out=lab.tfplan                # ALWAYS read it
terraform apply lab.tfplan                    # applies exactly what you reviewed
terraform output
terraform destroy
```

Reading a plan:

| Symbol | Meaning | Watch out |
|---|---|---|
| `+` | create | |
| `~` | update in place | |
| `-/+` | **destroy and recreate** | look for `# forces replacement`: data loss risk on databases |
| `-` | destroy | |
| `<=` | read data source | |

In a team: plan runs in CI on every PR and is posted as a comment; apply runs after approval from the main branch. Tools: Atlantis, HCP Terraform, GitHub Actions with OIDC (week 2).

## 5. Modules

- A module is any folder with `.tf` files. The folder you run in is the **root module**.
- Registry modules (`terraform-aws-modules/vpc/aws`, `.../eks/aws`) save days of work. **Pin versions** (`~> 21.0`) and read the upgrade guide before a major bump. Example: EKS module v21 renamed `cluster_name` → `name`, `cluster_version` → `kubernetes_version`, `cluster_addons` → `addons`.
- `.terraform.lock.hcl` pins exact provider versions and checksums. **Commit it.**

## 6. Environments

| Approach | Pros | Cons |
|---|---|---|
| Workspaces (`terraform workspace new dev`) | one folder | easy to apply to the wrong env; same backend |
| Folder per env (`envs/dev`, `envs/prod`) | explicit; different backends/accounts | some duplication |
| Account per env + folder per env | strongest isolation | more setup |

This repo uses folder per env (`infra/envs/lab`).

## 7. Drift

Drift = the real resource differs from code, usually because someone clicked in the console.

- Detect: `terraform plan` (shows changes you didn't write), or `terraform plan -refresh-only`.
- Fix: either apply (put it back) or update the code to match (accept the change).
- Prevent: read-only console access for humans in prod, scheduled drift-detection plans in CI.

## 8. Day-2 commands

```bash
terraform state list
terraform state show 'module.eks.aws_eks_cluster.this[0]'
terraform state mv aws_s3_bucket.old aws_s3_bucket.new
terraform state rm aws_s3_bucket.keep_but_unmanage
terraform import aws_s3_bucket.logs my-existing-bucket
terraform plan -target=module.vpc          # emergency use only
terraform apply -replace='module.eks.module.eks_managed_node_group["default"].aws_eks_node_group.this[0]'
terraform providers lock -platform=linux_amd64 -platform=darwin_arm64
TF_LOG=DEBUG terraform plan 2> debug.log   # see every API call
```

## 9. Common mistakes

- Committing `*.tfstate`, `*.tfvars` with secrets, or `.terraform/` (see `.gitignore`).
- Not reading the plan, especially `forces replacement`.
- Unpinned providers or modules → a new major version breaks you on Monday morning.
- `-target` as a habit: it leaves the state partially applied.
- Long-lived AWS keys in CI instead of OIDC (week 2).
