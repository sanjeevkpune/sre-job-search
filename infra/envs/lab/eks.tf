# EKS cluster using terraform-aws-modules/eks v21.
# v21 renamed most `cluster_*` inputs (cluster_name -> name, cluster_version ->
# kubernetes_version, cluster_addons -> addons ...). Many blog posts still use
# the v20 names; they fail with "Unsupported argument" on v21.
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 21.0"

  name               = var.cluster_name
  kubernetes_version = var.kubernetes_version

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets # worker nodes live in private subnets only

  endpoint_public_access       = true
  endpoint_public_access_cidrs = var.endpoint_public_access_cidrs

  # Gives the identity that runs `terraform apply` cluster-admin through an EKS access entry.
  enable_cluster_creator_admin_permissions = true

  # Control-plane logs to CloudWatch (useful in incidents; costs a little).
  enabled_log_types = ["api", "audit", "authenticator"]

  addons = {
    vpc-cni = {
      before_compute = true # must exist before nodes join, or pods get no IPs
    }
    kube-proxy             = {}
    coredns                = {}
    eks-pod-identity-agent = { before_compute = true }
    metrics-server         = {} # enables `kubectl top` and the HPA (week 6)
  }

  eks_managed_node_groups = {
    default = {
      # Week 10: AL2023_ARM_64_STANDARD + t4g.* = Graviton, about half the price of t3 in ap-south-1.
      ami_type       = var.node_ami_type
      instance_types = var.node_instance_types
      capacity_type  = var.node_capacity_type

      min_size     = var.node_min_size
      desired_size = var.node_desired_size
      max_size     = var.node_max_size

      labels = {
        workload = "general"
        # Week 10: with Karpenter on, this small group only runs Karpenter itself and system pods.
        "karpenter.sh/controller" = "true"
      }
    }
  }

  # Karpenter launches nodes into the security group carrying this tag (only one SG may have it).
  node_security_group_tags = {
    "karpenter.sh/discovery" = var.cluster_name
  }

  tags = {
    Component = "cluster" # week 9: split the bill by component
  }
}
