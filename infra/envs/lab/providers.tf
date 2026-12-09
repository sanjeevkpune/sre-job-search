provider "aws" {
  region = var.region

  # Every resource gets these tags. Tags are the base of cost reporting (week 9).
  default_tags {
    tags = {
      Project     = "sre-lab"
      Environment = var.environment
      Owner       = var.owner
      ManagedBy   = "terraform"
      CostCenter  = var.cost_center
    }
  }
}
