variable "region" {
  description = "AWS region for the lab."
  type        = string
  default     = "ap-south-1"
}

variable "owner" {
  description = "Your name or handle. Used in tags and to make bucket names unique."
  type        = string
}

variable "budget_limit_usd" {
  description = "Monthly cost budget in USD. Alerts fire at 50%, 80%, 100% actual and 100% forecast."
  type        = number
  default     = 50
}

variable "alert_email" {
  description = "Email address that receives budget alerts. AWS sends a confirmation mail first."
  type        = string
}

variable "enable_cloudtrail" {
  description = "Create a multi-region CloudTrail trail that writes to S3 (first trail's management events are free)."
  type        = bool
  default     = true
}
