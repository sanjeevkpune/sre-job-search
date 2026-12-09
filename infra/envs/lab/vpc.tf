data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, var.az_count)
}

# Layout: one public + one private subnet per AZ.
#   private: 10.0.0.0/20, 10.0.16.0/20, 10.0.32.0/20   (4,096 IPs each: VPC CNI gives every pod a VPC IP)
#   public : 10.0.101.0/24, 10.0.102.0/24, 10.0.103.0/24
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 6.0"

  name = var.cluster_name
  cidr = var.vpc_cidr
  azs  = local.azs

  private_subnets = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 4, i)]
  public_subnets  = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, 101 + i)]

  enable_nat_gateway   = true
  single_nat_gateway   = var.single_nat_gateway
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = { Component = "network" } # NAT gateway hours + data processing show up here

  # These tags tell the AWS Load Balancer Controller where to put load balancers.
  public_subnet_tags = {
    "kubernetes.io/role/elb" = 1
  }
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = 1
    "karpenter.sh/discovery"          = var.cluster_name # week 10: Karpenter picks these subnets
    # Karpenter (week 10) discovers subnets with this tag.
    "karpenter.sh/discovery" = var.cluster_name
  }
}

# Free gateway endpoint: S3 traffic (ECR image layers live in S3) skips the NAT gateway.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = module.vpc.vpc_id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = module.vpc.private_route_table_ids
  tags              = { Name = "${var.cluster_name}-s3" }
}
