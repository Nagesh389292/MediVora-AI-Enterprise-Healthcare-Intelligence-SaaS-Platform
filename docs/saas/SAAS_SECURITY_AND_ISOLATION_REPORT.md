# MediVora AI SaaS Security & Isolation Report

## PostgreSQL Row-Level Security (RLS)
- **Database**: PostgreSQL 17.4 (`e1f2a3b4c5d6`).
- **Tenant-Scoped Tables (9)**: `tenant_subscriptions`, `subscription_events`, `usage_events`, `usage_monthly_rollups`, `invoices`, `tenant_onboarding_requests`, `tenant_offboarding_requests`, `tenant_quotas`, `billing_webhooks` (when tenant-scoped).
- **Isolation Mechanism**: Session variables `app.current_tenant_id` and `app.is_platform_admin` enforce strict row-level isolation. Non-admin sessions cannot read or mutate another tenant's rows.

## Platform Super Admin Boundary
- Only sessions with `app.is_platform_admin = 'true'` can query across tenants or perform platform-level approvals, suspensions, and audit reviews.

## Compliance & Validation Mode
- `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`
- `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`
