#!/usr/bin/env bash
# Lists the lab resources that cost money by the hour, so you can confirm
# nothing is left running at night. Read-only: it never deletes anything.
# Usage: AWS_PROFILE=lab ./scripts/cost-guard.sh [region]
set -euo pipefail
REGION="${1:-${AWS_REGION:-ap-south-1}}"

echo "Region: $REGION"
echo
echo "EKS clusters (about USD 0.10/hour each for the control plane):"
aws eks list-clusters --region "$REGION" --query 'clusters' --output text || true

echo
echo "NAT gateways (hourly charge + per-GB data processing):"
aws ec2 describe-nat-gateways --region "$REGION" \
  --filter Name=state,Values=available,pending \
  --query 'NatGateways[].[NatGatewayId,VpcId,State]' --output table || true

echo
echo "Running EC2 instances:"
aws ec2 describe-instances --region "$REGION" \
  --filters Name=instance-state-name,Values=running,pending \
  --query 'Reservations[].Instances[].[InstanceId,InstanceType,Tags[?Key==`Name`]|[0].Value]' \
  --output table || true

echo
echo "Instances launched by Karpenter (Terraform does not track these; week 10):"
aws ec2 describe-instances --region "$REGION" \
  --filters Name=instance-state-name,Values=running,pending Name=tag-key,Values=karpenter.sh/nodepool \
  --query 'Reservations[].Instances[].[InstanceId,InstanceType,InstanceLifecycle||`on-demand`]' \
  --output table || true

echo
echo "Load balancers:"
aws elbv2 describe-load-balancers --region "$REGION" \
  --query 'LoadBalancers[].[LoadBalancerName,Type,State.Code]' --output table || true

echo
echo "Unattached Elastic IPs (charged when idle):"
aws ec2 describe-addresses --region "$REGION" \
  --query 'Addresses[?AssociationId==null].[PublicIp,AllocationId]' --output table || true

echo
echo "If anything above is from the lab and you are done for the day: make down"
