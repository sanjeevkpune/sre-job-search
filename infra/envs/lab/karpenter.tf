# Week 10: Karpenter, the node autoscaler that picks the cheapest instance that fits the
# pending pods (Spot or on-demand, x86 or Graviton) and consolidates nodes when they empty.
#
# This file creates only the AWS side:
#   - the controller's IAM role, bound to its ServiceAccount with EKS Pod Identity
#   - the node IAM role plus an EKS access entry so Karpenter's nodes can join
#   - an SQS queue + EventBridge rules for Spot interruption warnings, rebalance
#     recommendations and instance state changes, so Karpenter drains a node *before* AWS takes it
# The controller (Helm) and the NodePool/EC2NodeClass are installed by `make karpenter`.
module "karpenter" {
  source  = "terraform-aws-modules/eks/aws//modules/karpenter"
  version = "~> 21.0"
  count   = var.enable_karpenter ? 1 : 0

  cluster_name = module.eks.cluster_name

  # Fixed name: k8s/karpenter/nodepool.yaml refers to it.
  node_iam_role_use_name_prefix   = false
  node_iam_role_name              = "${var.cluster_name}-karpenter-node"
  create_pod_identity_association = true

  node_iam_role_additional_policies = {
    AmazonSSMManagedInstanceCore = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore" # shell via SSM, no SSH keys
  }

  tags = { Component = "cluster" }
}

output "karpenter_queue_name" {
  value = var.enable_karpenter ? module.karpenter[0].queue_name : null
}

output "karpenter_node_role_name" {
  value = var.enable_karpenter ? module.karpenter[0].node_iam_role_name : null
}
