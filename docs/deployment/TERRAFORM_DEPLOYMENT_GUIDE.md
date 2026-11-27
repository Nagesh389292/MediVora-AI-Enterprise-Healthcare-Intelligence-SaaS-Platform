# MediVora AI — AWS Terraform Infrastructure Deployment Guide

This guide documents the modular Terraform architecture in [`infrastructure/terraform/`](../../infrastructure/terraform) supporting **Portfolio Demonstration (`portfolio_demo`)** and **Enterprise High-Availability (`enterprise_ha`)** profiles without altering application code.

> [!IMPORTANT]
> Never run `terraform apply` without explicit authorization and an active AWS cost budget. Local verification only runs `terraform fmt -check`, `terraform init -backend=false`, `terraform validate`, and IaC static security scans.

## 1. Module Inventory
| Module | AWS Resources | Purpose |
|---|---|---|
| `kms` | KMS CMK + automatic annual rotation + alias | Encrypts RDS, S3 model bucket, ECR, SQS, Secrets Manager, and CloudWatch logs |
| `networking` | VPC, 2+ AZ Public / Private App / Isolated DB subnets, IGW, NAT Gateway, VPC Flow Logs | Strict 3-tier subnet segmentation; DB subnets have zero internet/NAT routes |
| `security` | Security Groups (`alb -> ecs -> rds`), Secrets Manager secrets, IAM Task/Execution roles, AWS WAFv2 WebACL | Least-privilege IAM + encrypted secret injection (zero secrets in TF state) |
| `ecr` | Private `backend` & `worker` ECR repositories, immutable tags, scan-on-push | Vulnerability scanning and 15-image lifecycle retention |
| `storage` | KMS-encrypted S3 bucket, versioning enabled, Public Access Block, TLS-only bucket policy | Stores versioned & SHA-256 verified ML artifacts |
| `messaging` | KMS-encrypted SQS Outbox queue + 14-day DLQ (`maxReceiveCount = 5`) | Durable async outbox delivery & dead-letter capture |
| `rds` | PostgreSQL 16.6 (`rds.force_ssl=1`), Multi-AZ toggle, KMS storage encryption, automated backups + PITR, IAM DB auth | Managed primary clinical/governance persistence |
| `identity` | Cognito User Pool (or external OIDC issuer/JWKS passthrough), MFA (`ON` in enterprise), 14-char password policy | Enterprise OIDC JWKS trust chain |
| `ecs` | ECS Fargate Cluster, ALB (HTTP->HTTPS redirect w/ ACM, TLS 1.3), Route53 alias, `backend`, `worker`, `migrate` task definitions, CPU autoscaling | Serverless container runtime & controlled DB migrations |
| `frontend` | Private S3 SPA bucket + CloudFront Origin Access Control (OAC) + `/api/*` ALB behavior + HSTS/CSP response policy | Global HTTPS edge delivery |
| `monitoring` | KMS-encrypted SNS alert topic, CloudWatch Alarms (ALB 5XX, RDS CPU, SQS DLQ), AWS Budgets monthly cap alert | Proactive reliability & cost guardrails |

## 2. Remote State Bootstrap Procedure (Manual Step)
1. Provision the remote state S3 bucket, KMS key, and DynamoDB lock table once:
   ```bash
   cd infrastructure/terraform/bootstrap
   terraform init
   terraform apply -var="state_bucket_name=medivora-tfstate-<your-account-id>"
   ```
2. Copy [`backend.tf.example`](../../infrastructure/terraform/environments/backend.tf.example) into each environment (`dev/`, `staging/`, `prod/`) as `backend.tf` with the bootstrapped bucket, KMS key ARN, and DynamoDB table `medivora-terraform-locks`.

## 3. Deployment Steps (Dev / Staging / Prod)
```bash
cd infrastructure/terraform/environments/dev   # or staging / prod
terraform init
terraform plan -out=tfplan
# Inspect every change carefully before applying:
# terraform apply tfplan
```
Post-apply steps before ECS tasks turn healthy:
1. Populate JSON keys (`SECRET_KEY`, `DATABASE_URL` with `medivora_app`, `GOVERNANCE_ASSERTION_SIGNING_KEY_ID`, `GOVERNANCE_ASSERTION_SIGNING_SECRET`, `FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64`) into AWS Secrets Manager `<env>/runtime/app-secrets` and `MIGRATION_DATABASE_URL` into `<env>/deploy/migration-secrets`.
2. Push tagged container images (`backend`, `worker`) to ECR and sync static SPA build (`frontend/dist`) to the CloudFront S3 bucket.
3. Run ECS Fargate one-off task `<name_prefix>-migrate` to execute PostgreSQL role initialization + `alembic upgrade head`.

## 4. Full AWS Resource Teardown Instructions
To avoid ongoing charges after a demonstration:
```bash
cd infrastructure/terraform/environments/dev
terraform destroy
```
For enterprise (`prod`) environments where `deletion_protection = true` and `force_destroy = false`:
1. Empty versioned S3 buckets (`ml-artifacts`, `frontend-spa`) manually if retiring permanently.
2. Disable RDS `deletion_protection` via variable override (`enterprise_ha` safety lock) and retain or export the final RDS snapshot.
3. Run `terraform destroy` and verify zero running ECS tasks, NAT gateways, ALBs, or RDS instances in AWS Billing Console.
