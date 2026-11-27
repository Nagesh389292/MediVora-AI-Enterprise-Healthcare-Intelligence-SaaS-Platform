# MediVora AI — Multi-Tenant SaaS Isolation Architecture (Phase 6C Task 6C.6)

## 1. Tenant Identity Source of Truth
- Every tenant-owned record carries a non-null `organization_id` foreign-keyed (directly or via composite `(organization_id, id)` FK) to `public.organizations.id`.
- Tenant context is **never** derived from untrusted request headers (`X-Organization-Id`, `X-Tenant-Id`) or raw unvalidated JWT claims.
- `get_current_user` in [`deps.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/api/deps.py) resolves `User` from `public.users`, enforces global revocation (`session_revoked_after`), and binds `current_user.organization_id`.

## 2. Defense-in-Depth Isolation Layers

1. **Application Layer (Explicit Route & Service Scoping):**
   - `verify_patient_access()` denies cross-organization `patient_id` lookups with `403 Cross-organization access denied`.
   - Encounters (`encounters.py`), Lab Orders/Results (`labs.py`), Discharge Plans & Billing Disputes (`patient_journey.py`), Sentinel Census/Beds (`sentinel_service.py`), Predictive Intelligence & Workforce Scenarios (`predictive_intelligence.py`), and Security/Privacy (`security_privacy.py`) all enforce `organization_id == current_user.organization_id`.
2. **PostgreSQL Row-Level Security (RLS) Layer:**
   - Migration [`a1b2c3d4e5f6`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/migrations/versions/a1b2c3d4e5f6_phase6c_enterprise_security_and_rls.py) enables PostgreSQL RLS (`tenant_isolation_policy`) on: `patients`, `encounters`, `appointments`, `lab_orders`, `patient_discharge_instructions`, `treatment_cost_estimates`, `ml_prediction_logs`, `workforce_capacity_scenarios`, `break_glass_access_grants`, and `patient_data_deletion_requests`.
   - When `app.current_organization_id` is set, PostgreSQL filters `SELECT`, `INSERT`, `UPDATE`, and `DELETE` strictly to that organization — even if an application query omits a `WHERE organization_id = ...` clause.
3. **Connection Pool Isolation Guarantee:**
   - `set_tenant_rls_context()` executes `SELECT set_config('app.current_organization_id', :org_id, true)` (`is_local = true`), binding the setting strictly to the current PostgreSQL transaction so pooled connections never leak tenant context across requests.
   - `get_db()` in [`database.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/database.py) additionally resets `app.current_organization_id` in `finally` cleanup.
4. **Database Schema Constraints:**
   - Composite foreign keys (`uq_patients_org_id`, `uq_users_org_id`, `uq_encounters_org_patient_id`) prevent cross-tenant child linkage (e.g., an encounter, consent, break-glass grant, or workforce scenario belonging to Org B pointing to Org A's patient/user).

## 3. Verified Negative Cross-Tenant Coverage
Executed in [`test_phase6c_tenant_isolation_and_rls.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/tests_phase6c/test_phase6c_tenant_isolation_and_rls.py) with two independent hospitals (**Hospital Alpha General** & **Hospital Beta Memorial**):
- Cross-tenant patient search (`?search=AlphaSecret`) returns `0` results even with spoofed `X-Organization-Id` headers.
- Cross-tenant patient chart, vitals, encounter read/write/diagnosis, lab read/result update/cross-encounter order, discharge acknowledgement, billing dispute, predictive risk summary, break-glass, and PHI export all deny access (`400`/`403`/`404`).
- Live PostgreSQL `:5433` RLS check under least-privilege `medivora_app` confirms unfiltered `SELECT id FROM patients` sees **only** Tenant B when `app.current_organization_id = Tenant B`, and **zero** rows when `app.rls_strict = 'on'` with empty tenant context.
