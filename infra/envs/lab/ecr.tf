# One ECR repository per service. Images are tagged with the git SHA (immutable).
locals {
  services = ["frontend", "catalog", "orders", "incidentbot"]
}

resource "aws_ecr_repository" "svc" {
  for_each             = toset(local.services)
  name                 = "sre-shop/${each.key}"
  image_tag_mutability = "IMMUTABLE" # a tag always means the same image
  force_delete         = true        # lab only: lets `make down` remove repos with images
  tags                 = { Component = "registry", Service = each.key }

  image_scanning_configuration {
    scan_on_push = true # basic CVE scan on every push
  }
}

# Keep the last 20 images per repo: storage costs and clutter stay small.
resource "aws_ecr_lifecycle_policy" "svc" {
  for_each   = aws_ecr_repository.svc
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 20 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 20 }
      action       = { type = "expire" }
    }]
  })
}
