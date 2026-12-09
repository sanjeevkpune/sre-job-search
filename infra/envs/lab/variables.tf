variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "environment" {
  type    = string
  default = "lab"
}

variable "owner" {
  description = "Your name or handle, used in tags."
  type        = string
}

variable "cluster_name" {
  type    = string
  default = "sre-lab"
}

variable "kubernetes_version" {
  description = "EKS Kubernetes minor version. Pick one in standard support: `aws eks describe-cluster-versions`."
  type        = string
  default     = "1.36"
}

variable "vpc_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "az_count" {
  description = "How many Availability Zones to spread subnets over."
  type        = number
  default     = 3
}

variable "single_nat_gateway" {
  description = "true = one NAT gateway (cheap, lab). false = one per AZ (highly available, production)."
  type        = bool
  default     = true
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.large"]
}

variable "node_capacity_type" {
  description = "ON_DEMAND or SPOT. SPOT is ~60-70% cheaper but nodes can be reclaimed (week 10)."
  type        = string
  default     = "ON_DEMAND"
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "endpoint_public_access_cidrs" {
  description = "Who may reach the Kubernetes API over the internet. Lock to your own IP: [\"x.x.x.x/32\"]."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "cost_center" {
  description = "Who pays. Becomes the CostCenter tag on every resource (week 9)."
  type        = string
  default     = "sre-learning"
}

variable "node_ami_type" {
  description = "AL2023_x86_64_STANDARD for t3/m6i, AL2023_ARM_64_STANDARD for Graviton (t4g/m7g). Must match node_instance_types."
  type        = string
  default     = "AL2023_x86_64_STANDARD"
}

variable "enable_karpenter" {
  description = "Week 10: IAM, Pod Identity and the Spot interruption queue for Karpenter. Install with `make karpenter`."
  type        = bool
  default     = false
}
