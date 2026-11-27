# MediVora AI SaaS Billing & Entitlements Guide

## Entitlements Policy
- **Commercial Features**: Fail-closed when subscription status is `EXPIRED` or `CANCELLED`, or when the feature is not enabled on the plan.
- **Safety-Critical Features (`SAFETY_CRITICAL_FEATURES`)**: `ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, and `EMERGENCY_ACCESS` **always fail-open** (remain enabled regardless of subscription state).

## Usage Metering & Quotas
- `MeteringService.record_usage` enforces `idempotency_key` deduplication so retries never double-count usage.
- `QuotaEnforcer.enforce` raises `QuotaExceededError` when a tenant's usage exceeds the plan's monthly limit.

## Billing & Invoicing
- All monetary amounts use **integer minor currency units** (e.g., paise for `INR`, cents for `USD`).
- `MockBillingProvider` provides deterministic sandbox customer/subscription/webhook simulation.
- `WebhookProcessor` validates HMAC signatures, deduplicates events via `billing_webhooks`, and sanitizes PCI-sensitive fields.
- `InvoiceService` generates sequential `INV-...` records.
