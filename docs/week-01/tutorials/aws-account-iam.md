# Tutorial: AWS account, IAM, Identity Center, Budgets and CloudTrail

## 1. How AWS is organised

| Concept | What it is | Why an SRE cares |
|---|---|---|
| **Region** | A geographic area (`ap-south-1` = Mumbai) with its own copy of most services | Latency, data residency, disaster recovery, price (prices differ per region) |
| **Availability Zone (AZ)** | One or more data centres inside a region with separate power and network (`ap-south-1a/b/c`) | Spreading across ≥2 AZs survives a data-centre failure. Cross-AZ traffic costs money. |
| **Account** | The boundary for billing, security and quotas | Real companies use many accounts (dev/stage/prod) under **AWS Organizations** |
| **Global services** | IAM, Route 53, CloudFront, Organizations | A change here affects every region |

**Service quotas** (old name: limits) are per account per region, for example vCPUs for on-demand instances. A surprising number of production incidents are "we hit a quota". Check them in **Service Quotas** in the console.

## 2. The root user

- Created with the account. It can do everything, including closing the account and changing the support plan. IAM policies cannot restrict it (only Organizations SCPs can, in member accounts).
- Rules: MFA on day 1, no access keys ever, use only for the handful of root-only tasks, then lock it away.
- Interview phrase: *"Root is break-glass only. Day-to-day access is federated through Identity Center with MFA and short-lived credentials."*

## 3. IAM building blocks

```
Principal (who)  ──►  Policy (what is allowed)  ──►  Resource (on what)
  user / role          JSON: Effect, Action,          ARN, e.g.
  / service            Resource, Condition            arn:aws:s3:::my-bucket/*
```

- **IAM user:** long-lived identity with a password and/or access keys. Avoid for humans; avoid for machines where a role works.
- **IAM role:** has no password or keys. Someone *assumes* it (`sts:AssumeRole`) and receives temporary credentials (15 min–12 h). Every role has a **trust policy** (who may assume it) and **permission policies** (what it can do).
- **Policy types:** identity-based (attached to a user/role), resource-based (attached to a bucket, queue, KMS key), permission boundaries, SCPs (Organizations), session policies.

Example identity policy: read-only on one bucket.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadLabBucket",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:ListBucket"],
      "Resource": [
        "arn:aws:s3:::sre-lab-data",
        "arn:aws:s3:::sre-lab-data/*"
      ],
      "Condition": { "Bool": { "aws:SecureTransport": "true" } }
    }
  ]
}
```

### Policy evaluation (memorise this order)

1. Everything starts as **implicit deny**.
2. Any **explicit Deny** in any applicable policy → denied. Deny always wins.
3. SCPs / permission boundaries / session policies must *allow* it (they are filters, they never grant).
4. An identity-based or resource-based **Allow** → allowed.
5. Otherwise → implicit deny.

Debug tools: **IAM Policy Simulator**, the `encoded authorization message` in some errors (`aws sts decode-authorization-message`), and CloudTrail `errorCode = AccessDenied`.

### Least privilege in practice

- Start from AWS managed policies in a lab, then tighten.
- **IAM Access Analyzer → generate policy** reads 90 days of CloudTrail and writes a policy with only the actions actually used.
- **Last accessed** data (IAM → role → Access Advisor) shows services never used: remove them.

## 4. IAM Identity Center (formerly AWS SSO)

```
You ──login+MFA──► Identity Center portal ──► choose account + permission set
                                              │
                                              ▼
                     temporary credentials for role AWSReservedSSO_<PermissionSet>_xxxx
```

- **Identity source:** the built-in directory (lab), or an external IdP such as Okta, Entra ID, Google (company).
- **Permission set:** a template of policies. Identity Center creates a matching IAM role in every account you assign it to.
- **CLI:** `aws configure sso` writes a profile into `~/.aws/config` (no secret on disk). `aws sso login` opens the browser and caches a token for the session duration.

`~/.aws/config` after setup:

```ini
[profile lab]
sso_session = lab
sso_account_id = 123456789012
sso_role_name = AdministratorAccess
region = ap-south-1
output = json

[sso-session lab]
sso_start_url = https://d-xxxxxxxxxx.awsapps.com/start
sso_region = ap-south-1
sso_registration_scopes = sso:account:access
```

Terraform, kubectl (via `aws eks get-token`) and the SDKs all read this profile through `AWS_PROFILE=lab`.

## 5. AWS Budgets

- Budget types: cost, usage, Savings Plans/RI utilisation and coverage.
- Alerts on **actual** spend (it already happened) and **forecasted** spend (it will happen if nothing changes). Forecast alerts are the useful early warning.
- **Budget actions** can apply an IAM policy or stop EC2/RDS instances when a threshold is hit. Good for labs; use carefully in production.
- Billing data refreshes a few times per day, so budgets are not real time. For near-real-time protection use **CloudWatch billing alarms** (`EstimatedCharges`, us-east-1 only) or **Cost Anomaly Detection** (week 9).

Our Terraform (`infra/bootstrap/main.tf`) creates a USD 50 monthly budget with 50/80/100 % actual and 100 % forecast alerts.

## 6. CloudTrail

- Records **management events** (control-plane API calls: CreateBucket, RunInstances, DeleteSecurityGroup) for 90 days in **Event history**, free.
- A **trail** delivers events to S3 (and optionally CloudWatch Logs) for long-term retention and querying with Athena. The first copy of management events is free; data events (S3 object reads, Lambda invokes) cost extra.
- **Log file validation** (`enable_log_file_validation = true`) adds signed digest files, so you can prove the logs were not altered. That matters for audits and security investigations.

Typical incident questions CloudTrail answers:

```bash
# Who deleted a security group in the last day?
aws cloudtrail lookup-events \
  --lookup-attributes AttributeKey=EventName,AttributeValue=DeleteSecurityGroup \
  --start-time "$(date -u -d '-1 day' +%FT%TZ)" \
  --query 'Events[].{time:EventTime,user:Username,event:EventName}' --output table

# Everything one role did
aws cloudtrail lookup-events \
  --lookup-attributes AttributeKey=Username,AttributeValue=<session-name> --max-results 50
```

## 7. Security baseline checklist (what you would do for a new company account)

- [ ] Root MFA, no root keys, alternate contacts set (billing, operations, security)
- [ ] Identity Center with MFA; no IAM users for humans
- [ ] CloudTrail organisation trail to a locked-down log archive account
- [ ] AWS Config + Security Hub + GuardDuty enabled (not in this lab: they cost money)
- [ ] Budgets and Cost Anomaly Detection
- [ ] S3 Block Public Access at account level
- [ ] Default EBS encryption on
- [ ] Tagging policy (week 9)

## 8. Commands you should recognise

```bash
aws sts get-caller-identity
aws sso login --profile lab
aws iam list-roles --query 'Roles[?starts_with(RoleName, `AWSReservedSSO`)].RoleName'
aws iam simulate-principal-policy --policy-source-arn <role-arn> --action-names s3:GetObject --resource-arns arn:aws:s3:::bucket/key
aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)"
aws cloudtrail describe-trails
aws service-quotas list-service-quotas --service-code ec2 --query 'Quotas[?contains(QuotaName, `On-Demand`)].[QuotaName,Value]' --output table
```
