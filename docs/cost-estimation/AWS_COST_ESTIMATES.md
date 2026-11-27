# MediVora AI — AWS Cost Estimation & Controls (USD / Month)

> [!NOTE]
> Estimates below assume `ap-south-1` / `us-east-1` on-demand pricing with explicit usage assumptions for planning. Actual bills depend on traffic, NAT data transfer, retention, and active hours.

## 1. Profile A — Cost-Conscious Portfolio Demonstration (`portfolio_demo`)
Designed to demonstrate the live synthetic-data platform during interviews with minimal burn; pause/destroy via `terraform destroy` when idle.

| Resource | Specification | Est. Monthly Cost (24x7) | Notes / Cost Optimization |
|---|---|---|---|
| **ECS Fargate (`backend` + `worker`)** | 1x Backend (`0.5 vCPU, 1 GB`) + 1x Worker (`0.25 vCPU, 0.5 GB`) | ~\$22–\$26 | Scale `desired_count = 0` when not demoing -> ~\$0 compute |
| **RDS PostgreSQL (`db.t4g.micro`)** | Single-AZ, 20 GB gp3, 7-day backup | ~\$13–\$16 | Covered partially under AWS Free Tier for new accounts |
| **NAT Gateway** | 1x Single-AZ NAT (`single_nat_gateway=true`) | ~\$32–\$35 | Largest fixed VPC cost (`$0.045/hr`); optional replacement: public Fargate IP (`assign_public_ip=true` in non-HIPAA demo) saves ~$32/mo |
| **Application Load Balancer** | 1x ALB, minimal LCU | ~\$16–\$18 | Shared across API routes |
| **S3 + CloudFront + ECR + KMS + Secrets + SQS** | Low GB storage, 1 KMS CMK, 2 secrets, minimal requests | ~\$3–\$6 | $1/KMS key, $0.40/secret |
| **CloudWatch Alarms + AWS Budgets** | Basic metrics (Container Insights disabled) | ~\$1–\$2 | Monthly Budget Alert hard-capped at **\$35 warning threshold** |
| **Estimated Monthly Total** | **Portfolio Demo (`portfolio_demo`)** | **~\$87–\$103/mo (24x7)** | **~\$18–\$35/mo** if tasks paused & VPC demo skips NAT |

## 2. Profile B — Enterprise High-Availability (`enterprise_ha`)
Multi-AZ redundancy, private NAT per AZ, AWS WAF, Container Insights, and 35-day PITR backups.

| Resource | Specification | Est. Monthly Cost | Enterprise HA Safeguard |
|---|---|---|---|
| **ECS Fargate (`backend` 2–6 tasks + `worker`)** | `1 vCPU, 2 GB` x 2 baseline + worker | ~\$75–\$180 | CPU target-tracking autoscaling (`65%`) |
| **RDS PostgreSQL (`db.t4g.medium` Multi-AZ)** | 50 GB gp3 + Multi-AZ standby + 35-day PITR | ~\$115–\$135 | `deletion_protection = true`, automated failover |
| **NAT Gateways (2x Multi-AZ)** + **VPC Flow Logs** | 1 NAT per AZ + 90-day KMS log retention | ~\$70–\$85 | High-availability outbound isolation |
| **ALB + AWS WAFv2 + Route53 + ACM** | ALB + Managed Common/SQLi WAF rules | ~\$30–\$45 | TLS 1.3 edge + WAF SQLi/XSS filtering |
| **CloudWatch Container Insights + CloudFront + S3 + KMS + Secrets** | Full container telemetry, OAC edge, versioned artifacts | ~\$15–\$30 | Budget alert at **\$350/mo** |
| **Estimated Monthly Total** | **Enterprise HA (`enterprise_ha`)** | **~\$305–\$475/mo** | Scales linearly with sustained workload |
