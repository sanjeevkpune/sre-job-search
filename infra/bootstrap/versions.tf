terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # The bootstrap stack keeps its state on your laptop on purpose: it creates
  # the S3 bucket that every other stack uses for remote state (chicken and egg).
  # Back up terraform.tfstate from this folder, or migrate it into the bucket
  # once the bucket exists (see docs/week-01/tutorials/terraform.md).
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "sre-lab"
      Owner     = var.owner
      ManagedBy = "terraform"
      Stack     = "bootstrap"
    }
  }
}
