output "state_bucket" {
  description = "Put this in infra/envs/lab/backend.hcl as `bucket`."
  value       = aws_s3_bucket.tfstate.bucket
}

output "region" {
  value = var.region
}

output "cloudtrail_bucket" {
  value = var.enable_cloudtrail ? aws_s3_bucket.trail[0].bucket : null
}
