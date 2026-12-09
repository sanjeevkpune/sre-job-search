# IAM for the AWS Load Balancer Controller, delivered with EKS Pod Identity.
# The controller itself is installed with Helm (scripts/install-addons.sh), so the
# cluster can be rebuilt by Terraform and the apps by Argo CD independently.
module "aws_lb_controller_pod_identity" {
  source  = "terraform-aws-modules/eks-pod-identity/aws"
  version = "~> 2.0"

  name                            = "aws-lbc"
  attach_aws_lb_controller_policy = true

  associations = {
    this = {
      cluster_name    = module.eks.cluster_name
      namespace       = "kube-system"
      service_account = "aws-load-balancer-controller"
    }
  }
}
