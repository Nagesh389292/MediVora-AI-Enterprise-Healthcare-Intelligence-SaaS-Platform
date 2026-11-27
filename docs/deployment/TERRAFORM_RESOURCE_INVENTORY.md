# MediVora AI — Cloud Resource Inventory & Infrastructure Security Summary

## 1. AWS Cloud Resource Inventory (Per Isolated Environment)
| Category | Resource Type | Portfolio Demo (`dev` / `staging`) | Enterprise HA (`prod`) |
|---|---|---|---|
| **VPC & Subnets** | `aws_vpc`, 2 Public + 2 Private App + 2 Isolated DB Subnets, `aws_internet_gateway` | Single NAT Gateway (`single_nat_gateway=true`) | Multi-AZ NAT Gateways (`single_nat_gateway=false`) + KMS-encrypted VPC Flow Logs |
| **Security & Crypto** | `aws_kms_key` (rotation ON), 2x `aws_secretsmanager_secret`, 3x chained `aws_security_group`, IAM Task & Execution Roles | WAF disabled (`enable_waf=false`) | AWS WAFv2 (`CommonRuleSet`, `SQLiRuleSet`) bound to ALB |
| **Container Registry & Runtime** | 2x `aws_ecr_repository` (`IMMUTABLE`, scan-on-push), `aws_ecs_cluster`, `aws_ecs_service` (`backend`, `worker`), `aws_ecs_task_definition` (`migrate`), `aws_lb` | Backend 0.5 vCPU/1 GB (1 task); Container Insights off | Backend 1 vCPU/2 GB (2–6 autoscaled tasks); Container Insights enabled; TLS 1.3 HTTPS when ACM provided |
| **Database** | `aws_db_instance` PostgreSQL 16.6 (`rds.force_ssl=1`, IAM Auth, KMS encrypted) | `db.t4g.micro`, Single-AZ, 20 GB, 7-day backups | `db.t4g.medium`, Multi-AZ, 50 GB, 35-day PITR, `deletion_protection=true` |
| **Storage & Frontend** | `aws_s3_bucket` (ML Artifacts, versioned KMS), `aws_s3_bucket` (SPA) + `aws_cloudfront_distribution` (OAC + TLS) | Single-edge CloudFront `PriceClass_100` | Custom domain + ACM + Route53 + strict HSTS/CSP headers |
| **Identity & Async** | `aws_cognito_user_pool` (14-char policy + MFA), 2x `aws_sqs_queue` (outbox + 14d DLQ, KMS) | MFA `OPTIONAL` unless enabled | MFA `ON` (or external Hospital OIDC JWKS) |
| **Monitoring & FinOps** | `aws_sns_topic`, CloudWatch Alarms (ALB 5XX, RDS CPU, SQS DLQ), `aws_budgets_budget` | Monthly budget alert cap: **\$35** | Monthly budget alert cap: **\$350** |

## 2. Infrastructure Security Controls
1. **Network Isolation**: RDS PostgreSQL sits exclusively inside `isolated_db` subnets with zero IGW or NAT Gateway routes; security group ingress allows TCP `5432` ONLY from ECS tasks.
2. **Encryption In Transit & At Rest**: RDS enforces `rds.force_ssl=1`; S3 buckets enforce TLS (`aws:SecureTransport`) via bucket policy; all data stores (RDS, S3, ECR, SQS, Secrets Manager, CloudWatch Logs) use a rotating KMS CMK.
3. **Least-Privilege Credential Separation**: Runtime backend/worker tasks receive ONLY `medivora_app` via Secrets Manager (`app-secrets`), while `medivora_deployer` lives separately in `migration-secrets` for the one-off `migrate` task definition.
4. **Immutable Non-Root Containers**: All ECS Fargate tasks enable `readonlyRootFilesystem = true`; backend/worker images run as UID `10001` (`medivora`), frontend runs as UID `101` (`nginx-unprivileged`).
