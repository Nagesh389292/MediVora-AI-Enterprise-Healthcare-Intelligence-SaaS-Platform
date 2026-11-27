# MediVora AI — Billing, Metering & Security Integration Guide

> **Scope:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`  
> No real payment processing is enabled. Only `MockBillingProvider` and `StripeSandboxAdapter` (`sk_test_*` keys) are permitted.

## 1. Architecture Overview

| Layer | Module | Responsibility |
| --- | --- | --- |
| Provider Interface | `backend/app/billing/provider_interface.py` | Provider-agnostic contracts & `MonetaryAmount` |
| Mock Provider | `backend/app/billing/mock_provider.py` | Deterministic IDs & HMAC-SHA256 webhook signing |
| Stripe Sandbox | `backend/app/billing/stripe_adapter.py` | Sandbox-only adapter (`sk_live_*` rejected) |
| Provider Factory | `backend/app/billing/provider_factory.py` | Resolves `BILLING_PROVIDER` (`mock` or `stripe`) |
| Webhook Processor | `backend/app/billing/webhook_processor.py` | Signature verification, PCI redaction, `external_event_id` dedup |
| Invoice Service | `backend/app/billing/invoice_service.py` | Minor-unit invoice issuance |
| Metering Service | `backend/app/metering/metering_service.py` | Idempotent `usage_events` recording |
| Quota Enforcer | `backend/app/metering/quota_enforcer.py` | `SELECT FOR UPDATE SKIP LOCKED` + safety bypass |
| Webhook API | `backend/app/api/v1/saas/webhooks.py` | `POST /webhooks/billing/{provider}` |

## 2. Security & Compliance Controls

- **PCI-DSS:** Raw card numbers (`card_number`, `pan`, `cvv`, `cvc`, `security_code`, `track_data`) are never persisted or logged; `WebhookProcessor` redacts them before writing `payment_events.raw_payload`.
- **Monetary Precision:** All amounts use integer minor currency units (`amount_minor_units: int`) paired with 3-letter ISO 4217 currency codes (`currency_code`).
- **Idempotent Webhooks:** Incoming webhooks are deduplicated against `payment_events.external_event_id`.
- **Safety-Critical Quota Bypass:** `QuotaEnforcer` always permits `SAFETY_CRITICAL_FEATURES` (`emergency_triage`, `break_glass_access`, `clinical_safety_alert`, `phi_audit_export`) regardless of quota state.
