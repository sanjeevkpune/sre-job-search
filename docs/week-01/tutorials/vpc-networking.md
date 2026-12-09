# Tutorial: VPC networking for EKS

## 1. CIDR in five minutes

`10.0.0.0/16` means the first 16 bits are fixed, the remaining 16 are yours: 2^16 = 65,536 addresses.

| Prefix | Addresses | Usable in an AWS subnet (−5 reserved) |
|---|---|---|
| /16 | 65,536 | (VPC size) |
| /20 | 4,096 | 4,091 |
| /24 | 256 | 251 |
| /28 | 16 | 11 (smallest subnet AWS allows) |

AWS reserves 5 addresses per subnet: network address, VPC router (+1), DNS (+2), future use (+3), broadcast (last).

Choose a VPC range that does not overlap with the office network, other VPCs or partners. Overlaps make peering, Transit Gateway and VPN impossible later.

## 2. Building blocks

| Piece | What it does |
|---|---|
| **VPC** | Your private network in one region |
| **Subnet** | A slice of the VPC in exactly **one AZ** |
| **Route table** | Rules: destination CIDR → target. Each subnet is associated with one. |
| **Internet Gateway (IGW)** | Two-way door to the internet for resources with public IPs |
| **NAT gateway** | Lets private resources start outbound connections (pull images, call APIs). Nothing from outside can start a connection in. Lives in a public subnet. |
| **Security group (SG)** | Stateful firewall on an ENI (network interface) |
| **Network ACL** | Stateless firewall on a subnet |
| **VPC endpoint** | Private path to AWS services without the NAT gateway. Gateway type (S3, DynamoDB) is free; interface type (ECR, STS, CloudWatch) costs per hour per AZ. |
| **Flow Logs** | Records of accepted/rejected connections per ENI |

**What makes a subnet public?** Only its route table: a route `0.0.0.0/0 → igw-xxx`. Instances there also need a public IP to be reachable.

### Route tables in this lab

```
public route table (used by 3 public subnets)
  10.0.0.0/16   → local
  0.0.0.0/0     → igw-...

private route table (used by 3 private subnets, single NAT)
  10.0.0.0/16   → local
  0.0.0.0/0     → nat-...      (the NAT lives in public subnet AZ a)
  pl-xxxx (S3)  → vpce-...     (S3 gateway endpoint, added by vpc.tf)
```

With `single_nat_gateway = true`, if AZ a fails, private subnets in AZ b and c lose internet access. Production uses one NAT per AZ. That is a **reliability vs cost trade-off** worth describing in interviews.

## 3. Security groups vs NACLs

| | Security group | Network ACL |
|---|---|---|
| Attached to | ENI (instance, pod with SG-for-pods, LB) | Subnet |
| Stateful? | **Yes**: return traffic allowed automatically | **No**: you must allow return (ephemeral ports 1024–65535) |
| Rules | Allow only | Allow and Deny, numbered, first match wins |
| Can reference | Other SGs (e.g. "allow from the ALB SG") | CIDRs only |
| Typical use | Main control | Coarse extra layer, blocking a bad CIDR fast |

## 4. EKS-specific networking

- **VPC CNI:** every pod gets a real VPC IP from the node's subnet. Pods are directly routable, but subnets drain fast. A t3.large supports up to 35 pods (3 ENIs × 12 IPs, minus overhead). That is why our private subnets are /20.
- **Prefix delegation** (`ENABLE_PREFIX_DELEGATION=true` on the vpc-cni add-on) gives each ENI /28 prefixes instead of single IPs: more pods per node, fewer IP shortages.
- **Subnet tags for load balancers:** `kubernetes.io/role/elb=1` (public: internet-facing ALB/NLB), `kubernetes.io/role/internal-elb=1` (private: internal LB).
- **Cluster security group:** created by EKS, allows control plane ↔ nodes. Do not delete it.
- **Endpoint access:** public (with CIDR allow-list), private, or both. Private-only means you need a VPN/bastion to run kubectl.

## 5. Traffic paths you should be able to draw

1. **User → app:** internet → ALB (public subnets) → target pods (private subnets, via pod IP) → response back the same way.
2. **Pod → internet (e.g. pulls an image from Docker Hub):** pod → node ENI → private route table → NAT gateway (public subnet) → IGW → internet.
3. **Pod → S3:** pod → private route table → S3 gateway endpoint. No NAT charge.
4. **kubectl → API server:** laptop → EKS public endpoint (HTTPS 443) → control plane in an AWS-owned VPC → cross-account ENIs in your subnets → kubelet.

## 6. "It can't connect" checklist (in order)

1. **DNS:** does the name resolve? `nslookup catalog.shop.svc.cluster.local` or `dig api.example.com`.
2. **Route:** does the source subnet's route table have a path to the destination?
3. **Security groups:** outbound on the source and inbound on the destination, both for the right port.
4. **NACLs:** both directions, including ephemeral ports.
5. **Listener:** is the app listening on that port and interface (`0.0.0.0` vs `127.0.0.1`)? `ss -lntp`.
6. **Evidence:** VPC Flow Logs show `REJECT` (SG/NACL) vs nothing (routing). **Reachability Analyzer** checks a path without sending traffic.

## 7. Cost notes (your first FinOps lesson)

| Item | Why it costs |
|---|---|
| NAT gateway | per hour + per GB processed; a chatty service pulling from the internet through NAT can cost more than its compute |
| Cross-AZ traffic | ~USD 0.01/GB each way; chatty microservices across AZs add up |
| Interface endpoints | per hour per AZ; worth it only when they save more NAT data cost |
| Public IPv4 addresses | every public IPv4 is billed per hour, including those on NAT gateways and load balancers |

## 8. Commands

```bash
aws ec2 describe-vpcs --filters Name=tag:Project,Values=sre-lab
aws ec2 describe-subnets --filters Name=vpc-id,Values=<vpc> \
  --query 'Subnets[].[SubnetId,AvailabilityZone,CidrBlock,AvailableIpAddressCount,MapPublicIpOnLaunch]' --output table
aws ec2 describe-route-tables --filters Name=vpc-id,Values=<vpc> \
  --query 'RouteTables[].{id:RouteTableId,routes:Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]}'
aws ec2 describe-nat-gateways --filter Name=vpc-id,Values=<vpc>
aws ec2 describe-security-groups --group-ids <sg> --query 'SecurityGroups[].IpPermissions'
```
