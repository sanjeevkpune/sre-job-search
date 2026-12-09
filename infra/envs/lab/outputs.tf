output "cluster_name" {
  value = module.eks.cluster_name
}

output "cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "region" {
  value = var.region
}

output "vpc_id" {
  value = module.vpc.vpc_id
}

output "private_subnets" {
  value = module.vpc.private_subnets
}

output "oidc_provider_arn" {
  description = "Used for IRSA roles (week 2+)."
  value       = module.eks.oidc_provider_arn
}

output "configure_kubectl" {
  description = "Run this to point kubectl at the cluster."
  value       = "aws eks update-kubeconfig --name ${module.eks.cluster_name} --region ${var.region}"
}

output "ecr_registry" {
  description = "Set as global.imageRegistry in deploy/helm/sre-shop/values-lab.yaml (append /sre-shop)."
  value       = split("/", aws_ecr_repository.svc["frontend"].repository_url)[0]
}

output "github_ci_role_arn" {
  description = "Save as the GitHub repository variable AWS_ROLE_ARN."
  value       = aws_iam_role.github_ci.arn
}
