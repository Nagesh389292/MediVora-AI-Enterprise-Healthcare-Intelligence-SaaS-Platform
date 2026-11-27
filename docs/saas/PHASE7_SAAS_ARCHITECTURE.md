# Phase 7: MediVora AI SaaS Architecture

## Overview
Phase 7 introduces a multi-tenant SaaS control plane on top of MediVora AI's clinical platform, backed by PostgreSQL 17.4 (`e1f2a3b4c5d6`) with Row-Level Security (RLS) across all 9 tenant-scoped SaaS tables and 4 global/platform tables (13 Phase 7 tables total).

> **Validation & Compliance Mode**: All Phase 7 workflows operate under `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` with `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`.

## Core Components
- **ORM & Schema (`app.models.saas_models`)**: `SubscriptionPlan`, `PlanVersion`, `TenantSubscription`, `SubscriptionEvent`, `FeatureEntitlement`, `UsageEvent`, `UsageMonthlyRollup`, `BillingWebhook`, `Invoice`, `TenantOnboardingRequest`, `TenantOffboardingRequest`, `PlatformAuditLog`, `TenantQuota`.
- **Tenant Lifecycle (`app.services.saas_tenant_service`)**: Idempotent tenant registration, onboarding approval, suspension (preserving clinical records), and reinstatement.
- **Subscription Lifecycle (`app.services.saas_subscription_service`)**: State transitions (`TRIAL` -> `ACTIVE` -> `PAST_DUE` -> `CANCELLED` / `EXPIRED`) with immutable `SubscriptionEvent` audit trail.
- **Entitlements & Metering (`app.services.saas_entitlement_service`, `app.metering.*`)**: Fail-closed commercial feature gates, fail-open `SAFETY_CRITICAL_FEATURES` (`ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, `EMERGENCY_ACCESS`), and idempotent usage metering.
- **Billing & Webhooks (`app.billing.*`)**: Provider-agnostic `BillingProvider` interface with `MockBillingProvider`, `StripeSandboxAdapter`, HMAC-verified `WebhookProcessor`, and minor-unit `InvoiceService`.
- **Offboarding (`app.services.saas_offboarding_service`)**: Dual-approval offboarding workflow with `legal_hold` enforcement.
