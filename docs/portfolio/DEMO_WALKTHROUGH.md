# MediVora AI — Demo Walkthrough Script (3-Minute & 10-Minute Editions)

**Target URL (Local Release `v1.7.0-local.1`):** `http://127.0.0.1:8080` (and `http://127.0.0.1:3001` for Grafana in `-Mode enterprise`)  
**Mode:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` · `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`

---

## Pre-Demo Setup (30 Seconds Before Presenting)

```powershell
# 1. Start the local containerized stack (use 'enterprise' to include MLflow + Prometheus + Grafana)
.\infrastructure\scripts\medivora-local.ps1 start -Mode enterprise

# 2. Ensure synthetic multi-tenant demo data & credentials are seeded
.\infrastructure\scripts\medivora-local.ps1 seed

# 3. Verify all containers are healthy
.\infrastructure\scripts\medivora-local.ps1 status
```

Open `.local-demo-credentials.txt` (generated locally via CSPRNG—never committed to git) to have your synthetic **Tenant Admin / Clinician**, **Patient**, **Caregiver**, and **Platform Super Admin** credentials ready in two browser sessions (e.g., regular window + Incognito window for multi-role/tenant demonstrations).

---

## Part 1 — The 3-Minute Executive Pitch Demo

Ideal for recruiter screens, hiring manager intros, or portfolio video recordings.

### 0:00–0:35 — Public SaaS Entry & Problem Framing (`/` & `/pricing`)
1. Open `http://127.0.0.1:8080/` (**Landing Page**), then click to `/pricing`.
2. **Talk Track:** *"MediVora AI unifies clinical EHR workflows, governed predictive ML, FHIR/HL7 interoperability, and multi-tenant SaaS controls in a single hardened stack. Notice the explicit synthetic-validation boundary—no fake clinical claims, and safety-critical features like allergy and prescription checks always fail open regardless of billing state."*

### 0:35–1:25 — Clinical Dashboard & Patient SHAP Risk Insight (`/dashboard` -> `/patients/:id`)
1. Sign in as a **Clinician / Tenant Admin** on `/login` and land on `/dashboard`.
2. Navigate to **Patient Directory** (`/patients`) and open a patient chart (`/patients/:id`).
3. Highlight the longitudinal vitals/labs/prescriptions alongside the inline **Patient Risk Insight Card** (30-day readmission & deterioration probabilities + top SHAP feature attributions).
4. **Talk Track:** *"Every risk score is computed from a 16-feature point-in-time contract with zero lookahead leakage, encrypted as an AES-256-GCM snapshot, and accompanied by SHAP drivers. If feature completeness drops below 50%, the model abstains cleanly instead of hallucinating a score."*

### 1:25–2:15 — Sentinel Command Center & MLOps Governance (`/sentinel/operations` & `/predictive-intelligence`)
1. Open **Hospital Operations** (`/sentinel/operations`) to show the 300-bed ward census and predictive care-gap alerts.
2. Switch to **Predictive Intelligence** (`/predictive-intelligence`) to show Champion vs. Shadow model versions, calibration/drift charts, and role-gated promotion/rollback controls.
3. **Talk Track:** *"High-risk predictions raise clinician-reviewed advisories—never autonomous orders. Shadow candidates score silently without alerting the ward, while a background drift worker tracks 35-day outcome maturation, PSI, ECE, and Wilson-CI subgroup fairness."*

### 2:15–3:00 — Interoperability & Multi-Tenant SaaS Isolation (`/interoperability` & `/saas/admin`)
1. Briefly show **FHIR & Interoperability** (`/interoperability`) — FHIR R4 resource explorer (`15` projections over PostgreSQL) and HL7 v2 ingestion/DLQ replay.
2. Open **SaaS Admin / Billing** (`/saas/admin`, `/saas/billing`) and mention **PostgreSQL Row-Level Security** + **Grafana** (`http://127.0.0.1:3001`).
3. **Close:** *"Backed by 297/297 passing backend tests at 91.58% statement coverage, 50/50 Playwright browser E2E specs, 0 ESLint warnings, and hardened non-root containers running locally for ₹0 cloud spend."*

---

## Part 2 — The 10-Minute Technical Deep-Dive Demo (All 8 Screens)

Use this script for technical interviews, architecture reviews, or full product walkthroughs.

### Screen 1 (0:00–1:15): SaaS Landing, Pricing & Tenant Onboarding (`/`, `/pricing`, `/register`)
- **Show:** Walk from `/` -> `/pricing` -> `/register` (**Onboarding Wizard**).
- **Explain:** Self-service hospital registration creates a tenant in `PENDING_REVIEW`, emits an immutable `PlatformAuditLog`, and routes to `PLATFORM_SUPER_ADMIN` approval before clinical activation.
- **Engineering Callout:** All plan prices use integer minor currency units (`price_minor_units`) to avoid floating-point rounding defects.

### Screen 2 (1:15–2:15): Authenticated Clinical Dashboard (`/login`, `/dashboard`)
- **Show:** Log in via `/login` (Argon2id verification, JWT access/refresh lifecycle with `jti` revocation check). Review KPI cards, alerts, and appointments on `/dashboard`.
- **Engineering Callout:** Every authenticated request invokes `set_tenant_rls_context()` (`SELECT set_config('app.current_organization_id', :org_id, true)`), binding tenant scope to the current PostgreSQL transaction only.

### Screen 3 (2:15–3:30): Patient Directory & Longitudinal Chart (`/patients`, `/patients/:id`)
- **Show:** Search/filter patients on `/patients`, open `/patients/:id`, inspect allergies, prescriptions, labs, vitals, and the `PatientRiskInsightCard` SHAP breakdown.
- **Engineering Callout:** Highlight `verify_patient_access()` enforcing organization boundaries and `SAFETY_CRITICAL_FEATURES` (`ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`) remaining fail-open even if a tenant's commercial subscription lapses.

### Screen 4 (3:30–4:45): Sentinel Command Centre & Workforce Capacity BI (`/sentinel/operations`, `/capacity-planning`)
- **Show:** Review the 300-bed ward telemetry and care-gap queue in `/sentinel/operations`, then open `/capacity-planning` (`WorkforceCapacityStudioPage`) for 24h/48h/7-day departmental occupancy and ELOS vs. ALOS bottlenecks.
- **Engineering Callout:** `SentinelBridge` converts `HIGH` (`>= 0.45`) and `CRITICAL` (`>= 0.70`) ML advisories into `SafetySurveillanceAlert` records with `autonomous_actions_executed = 0`.

### Screen 5 (4:45–6:00): Patient Care Portal, Caregiver Workspace & Care Companion Governance (`/portal`, `/caregiver`, `/my-journey`, `/care-companion`)
- **Show:**
  - In a **Clinician** session, open `/care-companion` (`CareCompanionDashboardPage`), `/care-companion/approvals`, and `/care-companion/translations` to show clinical approval gates on patient instructions.
  - In a **Patient / Caregiver** session (incognito window), open `/portal`, `/my-journey`, and `/caregiver`.
- **Engineering Callout:** Caregiver access checks both `CaregiverAuthorization` permission ranks (`APPOINTMENTS_ONLY`, `VIEW_TIMELINE`, `FULL_CARE_DELEGATE`) and the latest `PatientConsentRecord` sequence—revoking `CAREGIVER_ACCESS` immediately blocks delegated reads.

### Screen 6 (6:00–7:30): Predictive Intelligence & MLOps Governance (`/predictive-intelligence`)
- **Show:** Explore all panels in `/predictive-intelligence`:
  - `ModelVersionComparisonPanel` (`v1.0.0` vs `v1.1.0` calibrated metrics)
  - `InferenceTelemetryPanel` (latency, cache hits, Shadow dual-scoring)
  - `CalibrationDriftCharts` (10-bin reliability, PSI, ECE, missingness deltas, Wilson-CI demographic fairness)
  - `ModelLifecycleControls` (role-gated Champion promotion & one-click rollback)
- **Engineering Callout:** Walk through `GovernedModelLoader` (path containment + SHA-256 + HMAC-SHA256 manifest verification + bounded LRU cache) and how `SHADOW` models never emit clinical alerts.

### Screen 7 (7:30–8:45): Healthcare Interoperability Control Plane (`/interoperability`)
- **Show:** Walk across all 4 tabs in `/interoperability`:
  1. `FhirExplorerTab` — query `/api/v1/fhir/Patient` or `CapabilityStatement` (`/api/v1/fhir/metadata`)
  2. `Hl7IngestDlqTab` — submit a synthetic `ADT^A01` / `ORU^R01` payload, re-submit to demonstrate `DUPLICATE_SKIPPED` MSH-10 idempotency, and show `DEAD_LETTER` replay
  3. `TerminologyAbdmTab` — LOINC/SNOMED/ICD-10 crosswalk + explicit `SYNTHETIC_READINESS_ONLY` ABDM banner
  4. `ConnectionsManagerTab` — endpoint registry
- **Engineering Callout:** FHIR resources project directly from authoritative PostgreSQL tables (`0` duplicate EHR stores) with `ETag` / `If-Match` HTTP `412` optimistic locking and `FORCE ROW LEVEL SECURITY`.

### Screen 8 (8:45–10:00): Multi-Tenant SaaS Admin, Billing, System Operations & Grafana (`/saas/admin`, `/saas/billing`, `/saas/usage`, `/admin/operations`, `:3001`)
- **Show:**
  - Switch to `PLATFORM_SUPER_ADMIN` on `/saas/admin` (`SuperAdminDashboardPage`) to demonstrate tenant approval, suspension, and `PlatformAuditLog`—and explain that clinical `/api/v1/patients/{id}` reads are explicitly blocked (`403`) for Super Admins.
  - Show `/saas/usage` (`SELECT ... FOR UPDATE` quota tracking), `/saas/billing` (`MockBillingProvider` + `StripeSandboxAdapter` rejecting `sk_live_*`), `/saas/branding`, `/saas/support`, and `/admin/operations`.
  - Switch to Grafana (`http://127.0.0.1:3001`) to display live Prometheus `/metrics` dashboards scraped from the FastAPI container.

---

## Post-Demo Cleanup

```powershell
# Stop containers cleanly (preserves PostgreSQL/Redis volumes)
.\infrastructure\scripts\medivora-local.ps1 stop

# Or reset demo state cleanly between practice runs
.\infrastructure\scripts\medivora-local.ps1 reset-demo
```
