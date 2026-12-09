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
      ami_type       = "AL2023_x86_64_STANDARD"
      instance_types = var.node_instance_types
      capacity_type  = var.node_capacity_type

      min_size     = var.node_min_size
      desired_size = var.node_desired_size
      max_size     = var.node_max_size

      labels = {
        workload = "general"
      }
    }
  }

  tags = {
    "karpenter.sh/discovery" = var.cluster_name
    Component                = "cluster" # week 9: split the bill by component
  }
}
