terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Remote state in S3 with native S3 locking (Terraform 1.10+).
  # Values come from backend.hcl (git-ignored) so the bucket name is not hard-coded:
  #   terraform init -backend-config=backend.hcl
  backend "s3" {
    key          = "lab/eks/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}
