# Week 6: AWS Fault Injection Service (FIS) experiment templates.
# Off by default (enable_fis = false). FIS itself is cheap (per action-minute), but
# terminating nodes is a real disruption: run it only in the lab, with the shop deployed.
#
#   terraform apply -var enable_fis=true
#   aws fis start-experiment --experiment-template-id $(terraform output -raw fis_node_termination_template_id)
#   aws fis list-experiments --query 'experiments[0].state'
#   aws fis stop-experiment --id <experiment-id>       # emergency stop

variable "enable_fis" {
  description = "Create the AWS FIS experiment templates (week 6)."
  type        = bool
  default     = false
}

variable "fis_stop_alarm_arn" {
  description = "Optional CloudWatch alarm ARN. If it goes to ALARM, FIS stops the experiment (a guard rail)."
  type        = string
  default     = ""
}

data "aws_iam_policy_document" "fis_trust" {
  count = var.enable_fis ? 1 : 0
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["fis.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fis" {
  count              = var.enable_fis ? 1 : 0
  name               = "${var.cluster_name}-fis"
  assume_role_policy = data.aws_iam_policy_document.fis_trust[0].json
}

# AWS-managed policy: lets FIS terminate node group instances and run EKS pod actions.
resource "aws_iam_role_policy_attachment" "fis_eks" {
  count      = var.enable_fis ? 1 : 0
  role       = aws_iam_role.fis[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSFaultInjectionSimulatorEKSAccess"
}

resource "aws_cloudwatch_log_group" "fis" {
  count             = var.enable_fis ? 1 : 0
  name              = "/aws/fis/${var.cluster_name}"
  retention_in_days = 7
}

resource "aws_iam_role_policy" "fis_logs" {
  count = var.enable_fis ? 1 : 0
  name  = "fis-logs"
  role  = aws_iam_role.fis[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogDelivery", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
      Resource = "*"
    }]
  })
}

# Terminate 50% of the worker nodes. Hypothesis: the shop stays up because replicas are
# spread across nodes/AZs (topologySpreadConstraints), PDBs exist, and the node group
# replaces the instances within a few minutes.
resource "aws_fis_experiment_template" "node_termination" {
  count       = var.enable_fis ? 1 : 0
  description = "Terminate 50% of the ${var.cluster_name} EKS worker nodes"
  role_arn    = aws_iam_role.fis[0].arn

  stop_condition {
    source = var.fis_stop_alarm_arn == "" ? "none" : "aws:cloudwatch:alarm"
    value  = var.fis_stop_alarm_arn == "" ? null : var.fis_stop_alarm_arn
  }

  action {
    name      = "terminate-half-of-nodes"
    action_id = "aws:eks:terminate-nodegroup-instances"
    parameter {
      key   = "instanceTerminationPercentage"
      value = "50"
    }
    target {
      key   = "Nodegroups"
      value = "lab-nodegroup"
    }
  }

  target {
    name           = "lab-nodegroup"
    resource_type  = "aws:eks:nodegroup"
    resource_arns  = [module.eks.eks_managed_node_groups["default"].node_group_arn]
    selection_mode = "ALL"
  }

  log_configuration {
    log_schema_version = 2
    cloudwatch_logs_configuration {
      log_group_arn = "${aws_cloudwatch_log_group.fis[0].arn}:*"
    }
  }

  tags = { Name = "${var.cluster_name}-node-termination", week = "06" }
}

output "fis_node_termination_template_id" {
  description = "aws fis start-experiment --experiment-template-id <this>"
  value       = try(aws_fis_experiment_template.node_termination[0].id, null)
}
