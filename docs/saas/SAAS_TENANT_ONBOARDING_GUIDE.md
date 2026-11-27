# MediVora AI SaaS Tenant Onboarding Guide

## Mode
All onboarding flows in this release run under `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` and `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`.

## Onboarding Flow
1. **Registration (`/register` / `saas_tenant_service.register_tenant`)**:
   - Accepts organization name, slug, admin email, admin name, `plan_id`, and an `idempotency_key`.
   - Replaying the same `idempotency_key` returns the existing `organization_id` and `onboarding_request_id` without creating duplicates.
2. **Approval (`saas_tenant_service.approve_tenant`)**:
   - Transitions the organization to `ACTIVE` and initializes the `TenantSubscription` (defaulting to `TRIAL` per plan `trial_days`).
   - Records a `PlatformAuditLog` entry.
3. **Suspension & Reinstatement**:
   - `suspend_tenant` marks the organization `SUSPENDED` while preserving all clinical and tenant records.
   - `reinstate_tenant` restores `ACTIVE` status.
4. **Offboarding (`saas_offboarding_service`)**:
   - Requires dual approval (`requested_by` and `approved_by`) and is blocked if `legal_hold=True`.
