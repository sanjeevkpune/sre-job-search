# Week 9: cost visibility at the account level. These live in the bootstrap stack because
# they outlive every lab cluster (you want cost history across `make up` / `make down`).
#
#   1. cost anomaly detection: email when spend jumps (always on, free)
#   2. cost allocation tags: make our tags usable in Cost Explorer and CUR (opt-in, see below)
#   3. CUR 2.0 data export with EKS split cost allocation to S3, for Athena (opt-in)

variable "anomaly_threshold_usd" {
  description = "Email an anomaly when its total impact is at least this many USD."
  type        = number
  default     = 5
}

variable "enable_cost_allocation_tags" {
  description = "Activate our tags for billing. Tags must have appeared on a billed resource first (up to 24 h after `make up`), else apply fails."
  type        = bool
  default     = false
}

variable "enable_cur_export" {
  description = "Create a CUR 2.0 data export (hourly, resource level, EKS split cost allocation) to S3."
  type        = bool
  default     = false
}

# Billing and Cost Management Data Exports is a global service served from us-east-1.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
  default_tags {
    tags = { Project = "sre-lab", Owner = var.owner, ManagedBy = "terraform", Stack = "bootstrap" }
  }
}

# ---------------------------------------------------------------------------
# 1. Anomaly detection (machine learning on daily spend per AWS service)
# ---------------------------------------------------------------------------
resource "aws_ce_anomaly_monitor" "services" {
  name              = "sre-lab-per-service"
  monitor_type      = "DIMENSIONAL"
  monitor_dimension = "SERVICE"
}

resource "aws_ce_anomaly_subscription" "email" {
  name             = "sre-lab-anomalies"
  frequency        = "DAILY"
  monitor_arn_list = [aws_ce_anomaly_monitor.services.arn]

  subscriber {
    type    = "EMAIL"
    address = var.alert_email
  }

  threshold_expression {
    dimension {
      key           = "ANOMALY_TOTAL_IMPACT_ABSOLUTE"
      match_options = ["GREATER_THAN_OR_EQUAL"]
      values        = [tostring(var.anomaly_threshold_usd)]
    }
  }
}

# ---------------------------------------------------------------------------
# 2. Cost allocation tags. Tag keys set by default_tags/resources in infra/envs/lab.
#    `Component` (network, cluster, registry, ...) and `CostCenter` were added in week 9.
# ---------------------------------------------------------------------------
resource "aws_ce_cost_allocation_tag" "ours" {
  for_each = var.enable_cost_allocation_tags ? toset(["Project", "Environment", "Owner", "Component", "CostCenter"]) : toset([])
  tag_key  = each.key
  status   = "Active"
}

# ---------------------------------------------------------------------------
# 3. CUR 2.0 export (Data Exports) with split cost allocation data for EKS:
#    pod-level CPU/memory cost, labelled with namespace and workload, in the same table as
#    the EC2 bill. Query it with Athena (finops/athena/). Also turn on "Split cost
#    allocation data" for Amazon EKS in Billing preferences (console, once).
# ---------------------------------------------------------------------------
locals {
  cur_bucket = "sre-lab-cur-${var.owner}-${local.account_id}"
}

resource "aws_s3_bucket" "cur" {
  count         = var.enable_cur_export ? 1 : 0
  bucket        = local.cur_bucket
  force_destroy = true # lab only
}

resource "aws_s3_bucket_public_access_block" "cur" {
  count                   = var.enable_cur_export ? 1 : 0
  bucket                  = aws_s3_bucket.cur[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "cur" {
  count  = var.enable_cur_export ? 1 : 0
  bucket = aws_s3_bucket.cur[0].id
  rule {
    id     = "expire-old-exports"
    status = "Enabled"
    filter {}
    expiration {
      days = 400 # 13 months: enough for year-over-year
    }
  }
}

data "aws_iam_policy_document" "cur" {
  count = var.enable_cur_export ? 1 : 0
  statement {
    sid     = "AllowDataExports"
    actions = ["s3:PutObject", "s3:GetBucketPolicy"]
    resources = [
      aws_s3_bucket.cur[0].arn,
      "${aws_s3_bucket.cur[0].arn}/*",
    ]
    principals {
      type        = "Service"
      identifiers = ["bcm-data-exports.amazonaws.com", "billingreports.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_s3_bucket_policy" "cur" {
  count  = var.enable_cur_export ? 1 : 0
  bucket = aws_s3_bucket.cur[0].id
  policy = data.aws_iam_policy_document.cur[0].json
}

resource "aws_bcmdataexports_export" "cur2" {
  count    = var.enable_cur_export ? 1 : 0
  provider = aws.us_east_1

  export {
    name        = "sre-lab-cur2"
    description = "CUR 2.0, hourly, resource level, with EKS split cost allocation (week 9)"

    data_query {
      query_statement = <<-SQL
        SELECT bill_billing_period_start_date, line_item_usage_start_date, line_item_usage_account_id,
               line_item_product_code, line_item_usage_type, line_item_operation, line_item_resource_id,
               line_item_line_item_type, line_item_usage_amount, line_item_unblended_cost,
               line_item_net_unblended_cost, pricing_term, product_region_code, resource_tags,
               split_line_item_parent_resource_id, split_line_item_split_usage_ratio,
               split_line_item_split_cost, split_line_item_unused_cost
        FROM COST_AND_USAGE_REPORT
      SQL
      table_configurations = {
        COST_AND_USAGE_REPORT = {
          TIME_GRANULARITY                      = "HOURLY"
          INCLUDE_RESOURCES                     = "TRUE"
          INCLUDE_MANUAL_DISCOUNT_COMPATIBILITY = "FALSE"
          INCLUDE_SPLIT_COST_ALLOCATION_DATA    = "TRUE"
        }
      }
    }

    destination_configurations {
      s3_destination {
        s3_bucket = aws_s3_bucket.cur[0].bucket
        s3_prefix = "cur2"
        s3_region = var.region
        s3_output_configurations {
          overwrite   = "OVERWRITE_REPORT"
          format      = "PARQUET"
          compression = "PARQUET"
          output_type = "CUSTOM"
        }
      }
    }

    refresh_cadence {
      frequency = "SYNCHRONOUS"
    }
  }

  depends_on = [aws_s3_bucket_policy.cur]
}

output "cur_bucket" {
  value = var.enable_cur_export ? aws_s3_bucket.cur[0].bucket : null
}
