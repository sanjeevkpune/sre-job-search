#!/usr/bin/env bash
# Installs cluster add-ons with Helm after `make up`:
#   1. AWS Load Balancer Controller (Ingress -> ALB). IAM comes from Terraform (Pod Identity).
#   2. Argo CD (GitOps).
# Usage: ./scripts/install-addons.sh
set -euo pipefail
CLUSTER="${CLUSTER:-sre-lab}"
REGION="${REGION:-ap-south-1}"
VPC_ID="$(terraform -chdir=infra/envs/lab output -raw vpc_id)"

helm repo add eks https://aws.github.io/eks-charts >/dev/null
helm repo add argo https://argoproj.github.io/argo-helm >/dev/null
helm repo update >/dev/null

echo "==> AWS Load Balancer Controller"
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName="$CLUSTER" \
  --set region="$REGION" \
  --set vpcId="$VPC_ID" \
  --set serviceAccount.create=true \
  --set serviceAccount.name=aws-load-balancer-controller \
  --wait

echo "==> Argo CD"
helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace \
  -f deploy/argocd/argocd-values.yaml --wait

echo
echo "Argo CD admin password:"
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
echo "UI: kubectl -n argocd port-forward svc/argocd-server 8081:80  ->  http://localhost:8081 (user: admin)"
