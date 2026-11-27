# MediVora AI — Enterprise Clinical Decision Support & Multi-Tenant Healthcare SaaS Platform

> **Release:** `v1.7.0-local.1` (Phase 7 Multi-Tenant SaaS Baseline on `v1.7.0-dev` Hardened Images)  
> **Operating Boundary:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` · `ABDM_MODE="SYNTHETIC_READINESS_ONLY"` · `₹0` Cloud Spend (Local Containerized Release)

MediVora AI is a modular, production-hardened Clinical Decision Support Platform (CDSP), Hospital Operations Command Center, and Multi-Tenant Healthcare SaaS system built with **FastAPI**, **React 18 + TypeScript**, **PostgreSQL (Row-Level Security)**, **Redis**, and **scikit-learn / XGBoost + SHAP**.

All models, clinical cohorts, billing flows, and interoperability endpoints in `v1.7.0-local.1` are validated strictly on synthetic Synthea EHR data (`283` patients, `1,841` inpatient discharges) and synthetic demo workflows. MediVora AI is **not** a certified medical device and is **not** authorized for live patient care.

---

## Table of Contents

1. [Problem Statement & Product Overview](#problem-statement--product-overview)
2. [Implemented Capabilities (Phases 1–7)](#implemented-capabilities-phases-17)
3. [System Architecture](#system-architecture)
4. [Technology Stack](#technology-stack)
5. [Local Quickstart (`medivora-local.ps1`)](#local-quickstart-medivora-localps1)
6. [Demonstration Accounts & Secret Hygiene](#demonstration-accounts--secret-hygiene)
7. [AI Model Governance & Clinical Non-Autonomy](#ai-model-governance--clinical-non-autonomy)
8. [Healthcare Interoperability & SaaS Isolation](#healthcare-interoperability--saas-isolation)
9. [Verification & Quality Metrics](#verification--quality-metrics)
10. [Implemented & Locally Verified vs. Deferred Scope](#implemented--locally-verified-vs-deferred-scope)
11. [Known Limitations & Future Cloud Architecture](#known-limitations--future-cloud-architecture)
12. [Portfolio Documentation Index](#portfolio-documentation-index)

---

## Problem Statement & Product Overview

Hospital clinical teams, operations leaders, and digital health SaaS builders often operate across fragmented tools: EHR charts lack point-in-time predictive warnings, ML models run without clinical abstention or drift checks, post-discharge patient/caregiver guidance lacks translation and approval gates, and multi-tenant SaaS controls sit separately from clinical privacy boundaries.

MediVora AI unifies these workflows inside one **domain-modular monolith** with strict PostgreSQL Row-Level Security (RLS), cryptographic audit trails, human-in-the-loop AI governance, HL7 v2 / FHIR R4 interoperability, and multi-tenant SaaS lifecycle controls:

- **Clinicians & Care Teams:** Longitudinal patient charts, lab/vital safety checks, inline SHAP risk explanations, and clinical approval queues for patient-facing instructions.
- **Hospital Operations ("Sentinel"):** 300-bed ward/census telemetry, bed capacity forecasting, workforce planning, and clinical care-gap surveillance.
- **Patients & Caregivers:** Role-scoped self-care portal, live patient journey tracker, emergency profile view, and consent-governed caregiver delegation.
- **MLOps & Clinical Governance:** Point-in-time 16-feature store (`feat-v1.0.0`), HMAC-signed model manifests, isolated Shadow scoring, 35-day outcome maturation drift monitoring, and demographic subgroup fairness checks.
- **SaaS Platform Operators:** Tenant onboarding/approval, subscription state machines, fail-open safety entitlements vs. fail-closed commercial entitlements, idempotent usage metering, mock/sandbox billing, and dual-approval offboarding.

---

## Implemented Capabilities (Phases 1–7)

| Phase | Domain | Key Implemented Capabilities |
|---|---|---|
| **Phases 1–2** | **Core EHR & Clinical Safety** | Patient directory, encounters, vitals, lab orders/results, allergies, prescriptions, Argon2id auth, JWT revocation, append-only audit logging (`backend/app/api/v1/`). |
| **Phase 3** | **Clinical Intelligence & Knowledge** | Lab/vital anomaly scoring, drug-allergy/catalog safety checks (`knowledge/medicine_catalog/`), and healthcare analytics views. |
| **Phase 4** | **Sentinel & Care Companion Ecosystem** | 300-bed Sentinel Operations Command Centre, Patient Care Portal, Caregiver Workspace (permission-ranked delegation + consent revocation), Patient Journey, and Care Companion Governance Console (clinical approvals, translation governance, emergency profile admin). |
| **Phase 5** | **Predictive Intelligence & Model Governance** | 30-day Unplanned Readmission & 30-day Severe Deterioration models, point-in-time feature extraction (`lookahead_leakage_violations = 0`), AES-256-GCM encrypted feature snapshots, SHAP factor breakdowns, clinical abstention (`INSUFFICIENT_DATA`), and Workforce Capacity BI. |
| **Phase 6C** | **Enterprise Security & Privacy** | PostgreSQL RLS across core PHI/predictive tables, SHA-256 hash-chained `AuditLog` (`append_tamper_evident_audit`), break-glass emergency access grants, institutional OIDC validator, and deletion request governance. |
| **Phase 6D** | **Production MLOps** | `ArtifactStore` (local + optional S3 adapter), HMAC-SHA256 manifest verification, bounded LRU model cache, bounded inference semaphore/timeout, isolated `SHADOW` dual-scoring, `MLOpsDriftWorker` (PSI, ECE, missingness, Wilson CI fairness), and MLflow bridge. |
| **Phase 6E** | **Healthcare Interoperability** | 15 FHIR R4 resource projections over authoritative ORM tables, `ETag`/`If-Match` optimistic locking, atomic `transaction`/`batch` Bundles, SMART on FHIR scope/consent guard, HL7 v2 ER7 (`ADT^A01/A02/A03/A04/A08`, `ORU^R01`) with MSH-10 idempotency & DLQ replay, and curated LOINC/SNOMED/ICD-10 crosswalks (`ABDM_MODE="SYNTHETIC_READINESS_ONLY"`). |
| **Phase 6F–6H** | **DevSecOps, Observability & Resilience** | Hardened non-root `read_only: true` containers, CycloneDX SBOMs, 8 GitHub Actions workflows (SHA-pinned + OIDC), SHA-384 frontend SRI, Prometheus `/metrics`, Grafana dashboards, `system_telemetry_events`, encrypted backup/restore DR scripts, and bounded resilience testing. |
| **Phase 7** | **Multi-Tenant SaaS & Mock Billing** | 13 SaaS tables (9 tenant-scoped with PostgreSQL RLS + 4 platform tables), tenant onboarding/suspension/reinstatement, `SubscriptionPlan`/`PlanVersion` management, fail-open `SAFETY_CRITICAL_FEATURES`, `SELECT ... FOR UPDATE` usage quotas, `MockBillingProvider` + `StripeSandboxAdapter` (blocks `sk_live_*`), HMAC webhook deduplication, and dual-approval offboarding with `legal_hold`. |

---

## System Architecture

### 3D Layered System Architecture

![MediVora AI 3D Layered System Architecture](docs/architecture/medivora_3d_architecture.png)

> Interactive 3D HTML layer explorer: [docs/architecture/medivora_3d_architecture.html](docs/architecture/medivora_3d_architecture.html)

```mermaid
flowchart TB
    User["Clinicians, Patients, Caregivers & SaaS Admins"] -->|HTTPS / Loopback HTTP :8080| Nginx["Frontend Container<br/>React 18 + TypeScript + Vite SPA<br/>nginx-unprivileged :8080 (SHA-384 SRI, CSP)"]

    Nginx -->|"/api/* & /metrics proxy"| API["FastAPI Backend Container<br/>Uvicorn ASGI (:8000, non-root UID 10001)"]
    Nginx -->|Static SPA Assets| SPA["Dist Bundle (2,018 modules)"]

    subgraph BackendCore ["FastAPI Modular Monolith (backend/app)"]
        Auth["Auth, SMART OIDC & Tenant RLS Middleware<br/>(set_config app.current_organization_id)"]
        Clinical["Clinical EHR, Sentinel & Care Companion<br/>(patients, encounters, labs, vitals, approvals)"]
        ML["Predictive Intelligence & MLOps<br/>(Point-in-Time 16 Features, SHAP, Shadow, Drift)"]
        Interop["Interoperability Control Plane<br/>(15 FHIR R4 Projections, HL7 v2 Parser/DLQ)"]
        SaaS["SaaS Control Plane<br/>(Onboarding, Entitlements, Quotas, Mock Billing, Offboarding)"]
    end

    API --> Auth
    Auth --> Clinical
    Auth --> ML
    Auth --> Interop
    Auth --> SaaS

    Clinical & ML & Interop & SaaS -->|"asyncpg + SQLAlchemy 2.0 (medivora_app, NOBYPASSRLS)"| PG[("PostgreSQL 16/17<br/>Core PHI, Governance, Interop & SaaS RLS")]
    Auth & Clinical -->|"Token Revocation / Rate Limit / Cache"| Redis[("Redis 7 Alpine<br/>AOF Persistence")]
    ML -->|"Read Verified Artifacts"| Registry["ml/registry/<br/>(SHA-256 + HMAC Manifests)"]

    Worker["Background Worker Container<br/>(mlops_drift_worker + notification_runner)"] -->|"asyncpg"| PG
    Worker -.->|"Optional (--Mode ai / enterprise)"| MLflow["MLflow Tracking Server (:5000 internal)"]

    Prom["Prometheus (:9090 internal)<br/>Optional (--Mode enterprise)"] -->|Scrapes /metrics| API
    Grafana["Grafana (:3001)<br/>Optional (--Mode enterprise)"] -->|Queries| Prom
```

For deep dives into tenant isolation, RLS enforcement, and the MLOps lifecycle, see [docs/portfolio/ARCHITECTURE_EXPLAINED.md](docs/portfolio/ARCHITECTURE_EXPLAINED.md).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React `18.2`, TypeScript `5.4`, Vite `6.4`, Tailwind CSS `3.4`, TanStack React Query `5`, React Router `7`, Recharts `2.12`, Lucide Icons, Playwright `1.65` |
| **Backend API** | Python `3.13`, FastAPI `0.136`, Pydantic `v2`, Uvicorn, SQLAlchemy `2.0` (Async + `greenlet 3.5`), Alembic `1.19` |
| **Database & Cache** | PostgreSQL `16-alpine` (Compose) / `17.4` (Host E2E verified) with Row-Level Security & `SECURITY DEFINER` governance schemas, Redis `7-alpine` |
| **ML & Explainability** | `scikit-learn 1.7.2`, `xgboost 3.4.0`, `shap 0.52.0`, `pandas`, `numpy`, `joblib`, MLflow `3.18.0` |
| **Security & Auth** | Argon2id (`argon2-cffi`), PyJWT (`HS256` + `RS256`/`ES384` OIDC), AES-256-GCM (`cryptography`), SHA-256 hash-chained audit logs, SHA-384 SRI |
| **Observability & DevSecOps** | Prometheus (`prometheus_client`), OpenTelemetry SDK, Grafana `10.2`, Docker Compose, Trivy, Syft (CycloneDX), Bandit, Semgrep, Gitleaks, OWASP ZAP, Terraform (offline validated) |

---

## Local Quickstart (`medivora-local.ps1`)

MediVora AI `v1.7.0-local.1` runs completely on local loopback (`127.0.0.1`) using the hardened `1.7.0-dev` container images (`docker-compose.prod.yml` paired with `docker-compose.local.yml`) and the Windows PowerShell CLI at `infrastructure/scripts/medivora-local.ps1`.

### Prerequisites
- Windows 10/11 with PowerShell 5.1+ or PowerShell 7+
- Docker Desktop (Linux containers enabled) with `medivora-backend:1.7.0-dev`, `medivora-worker:1.7.0-dev`, and `medivora-frontend:1.7.0-dev` available (or built via `docker-compose.prod.yml`)

### 1. Initialize Local Environment & Ephemeral Credentials
```powershell
.\infrastructure\scripts\medivora-local.ps1 init-env
```
This generates cryptographically random local secrets into `.env.local-demo` (gitignored) without placing static secrets in version control.

### 2. Start the Platform in Your Desired Mode
```powershell
# Standard mode: PostgreSQL + Redis + Migrate + Backend + Worker + Frontend (http://127.0.0.1:8080)
.\infrastructure\scripts\medivora-local.ps1 start -Mode standard

# AI mode: Standard stack + internal MLflow tracking profile
.\infrastructure\scripts\medivora-local.ps1 start -Mode ai

# Enterprise mode: Standard + MLflow + Prometheus + Grafana (http://127.0.0.1:3001)
.\infrastructure\scripts\medivora-local.ps1 start -Mode enterprise
```

### 3. Seed Synthetic Demo Data & Inspect Status
```powershell
# Seed deterministic 2-tenant synthetic clinical, MLOps, interop, and SaaS demo workspace
.\infrastructure\scripts\medivora-local.ps1 seed

# Check service health and endpoints
.\infrastructure\scripts\medivora-local.ps1 status

# Tail service logs, backup/restore, or reset demo state
.\infrastructure\scripts\medivora-local.ps1 logs
.\infrastructure\scripts\medivora-local.ps1 backup
.\infrastructure\scripts\medivora-local.ps1 restore
.\infrastructure\scripts\medivora-local.ps1 reset-demo
.\infrastructure\scripts\medivora-local.ps1 stop
```

---

## Demonstration Accounts & Secret Hygiene

- **No Hardcoded Passwords in Git:** MediVora AI does **not** ship fixed demo passwords in documentation or environment templates.
- **CSPRNG Credential Generation:** Running `init-env` / `seed` generates fresh CSPRNG credentials for the synthetic demonstration accounts (covering clinical staff, patient, caregiver, tenant admin, and `PLATFORM_SUPER_ADMIN` roles across synthetic tenants) and writes them locally to `.local-demo-credentials.txt` (excluded via `.gitignore`).
- **Production Secret Guardrails:** `Settings.validate_production_secrets()` and `validate_phase5_production_security()` fail startup if `SECRET_KEY`, `GOVERNANCE_ASSERTION_SIGNING_SECRET` (`>= 32` bytes), or `FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64` (AES-256-GCM key) are missing or left at placeholder values.

---

## AI Model Governance & Clinical Non-Autonomy

All predictive capabilities operate strictly under `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`:

- **Synthetic Cohort Basis:** Trained and calibrated solely on a local Synthea cohort (`ml/data/phase5_ground_truth_cohort.csv`: `283` patients, `1,841` inpatient discharges; patient-grouped splits with `patient_overlap = 0` and `lookahead_leakage_violations = 0`).
- **Clinical Non-Autonomy:** Neither `CHAMPION` nor `SHADOW` models can place orders, issue diagnoses, or discharge patients (`autonomous_actions_executed = 0`). High/Critical advisories (`>= 0.45` / `>= 0.70`) route only to clinician-reviewed alert queues.
- **Abstention on Sparse Data:** When feature completeness falls below `0.50`, `RiskInferenceService` abstains cleanly (`status = 'INSUFFICIENT_DATA'`, `raw_score = NULL`, `calibrated_probability = NULL`, `top_shap_factors = []`) instead of fabricating probabilities.
- **Governed Promotion & Rollback:** Model promotion requires `clinical_lead` authorization via `SECURITY DEFINER` stored procedures (`model_governance.record_model_approval_event`), SHA-256 + HMAC-SHA256 manifest verification, and instant rollback to a prior `APPROVED` version or the rule-based LACE fallback.
- **Drift & Fairness Guardrails:** `MLOpsDriftWorker` evaluates a 35-day outcome maturation window for PSI, 10-bin ECE, missingness deltas, decryption error counts, and demographic subgroup parity (flagging `N < 30` slices as `INSUFFICIENT_SAMPLE_SIZE` with 95% Wilson CIs rather than reporting false parity).

---

## Healthcare Interoperability & SaaS Isolation

### Interoperability (`ABDM_MODE="SYNTHETIC_READINESS_ONLY"`)
- **FHIR R4 Facade:** Unauthenticated `CapabilityStatement` (`4.0.1`) at `/api/v1/fhir/metadata` and `15` resource projections (`Patient`, `Practitioner`, `Organization`, `Encounter`, `Observation`, `Condition`, `DiagnosticReport`, `MedicationRequest`, `AllergyIntolerance`, `Appointment`, `Procedure`, `CarePlan`, `Consent`, `Provenance`, `AuditEvent`) directly over authoritative PostgreSQL tables with `ETag` / `If-Match` concurrency control and transactional Bundles.
- **HL7 v2 ER7 Engine:** Parses `ADT^A01/A02/A03/A04/A08` and `ORU^R01` with `(organization_id, protocol, external_message_id)` idempotency, `MSA|AA`/`AE`/`AR` acknowledgements, and `DEAD_LETTER` replay after `HL7_MAX_RETRIES=3`.
- **SMART on FHIR & Consent:** Validates dual internal/external asymmetric OIDC tokens (`RS256`–`ES384`), enforces `CaregiverAuthorization` permission ranks, and fails closed (`403 OperationOutcome`) when `DATA_SHARING_PASSPORT` is revoked.

### Multi-Tenant SaaS & Security Isolation
- **PostgreSQL Row-Level Security (RLS):** Enforced for runtime role `medivora_app` (`NOBYPASSRLS`) via transaction-local `set_config('app.current_organization_id', :org_id, true)` across **9 tenant-scoped Phase 7 SaaS tables** (`tenant_subscriptions`, `subscription_events`, `usage_events`, `usage_quotas`, `billing_invoices`, `payment_events`, `tenant_branding`, `support_tickets`, `tenant_offboarding_requests`), plus core PHI, predictive, interoperability (`FORCE ROW LEVEL SECURITY`), and telemetry tables.
- **Platform Super Admin Clinical Boundary:** `PLATFORM_SUPER_ADMIN` manages tenant lifecycle, subscriptions, and platform audit logs—and is explicitly blocked (`403`/`404`) from reading clinical patient records.
- **Safety-Critical Fail-Open Entitlements:** Commercial features fail closed on `CANCELLED`/`EXPIRED` subscriptions, whereas `SAFETY_CRITICAL_FEATURES` (`ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, `EMERGENCY_ACCESS`) **always fail open**.
- **Mock Billing & Dual-Approval Offboarding:** `MockBillingProvider` and `StripeSandboxAdapter` (which raises `ValueError` on `sk_live_*`) enforce integer minor currency units and HMAC-verified idempotent webhooks. Offboarding requires two distinct admins, enforces `legal_hold` and `retention_days`, and defaults `clinical_records_deleted = False`.

---

## Verification & Quality Metrics

All checks below reflect verified execution on the `v1.7.0-dev` / Phase 7 baseline prior to local packaging:

| Verification Gate | Verified Result | Artifact / Reference |
|---|---|---|
| **Backend Automated Suite** | **297 / 297 passed** (`144` Batch 1 + `153` Batch 2, `0` failures) | [SAAS_RELEASE_EVIDENCE_MANIFEST.md](docs/saas/SAAS_RELEASE_EVIDENCE_MANIFEST.md) |
| **Backend Statement Coverage** | **91.58%** (`12,407 / 13,547` statements; `concurrency = ["greenlet", "thread"]`) | [coverage_phase7_final.json](docs/deployment/reports/coverage_phase7_final.json) |
| **Playwright Browser E2E** | **50 / 50 passed** (`46` core + `4` Phase 7 SaaS onboarding specs) | [frontend/tests/e2e/saas-onboarding.spec.ts](frontend/tests/e2e/saas-onboarding.spec.ts) |
| **Frontend Lint & Build** | **0 ESLint errors, 0 warnings** (`--max-warnings=0`); Vite build `2,018` modules in `8.56s` | [frontend/package.json](frontend/package.json) |
| **Backend & Worker Containers** | `0 CRITICAL`, `53 HIGH` (Debian 13.8 OS `FixedVersion=None`), `0` Python CVEs; `3,237` Syft comps | [SAAS_RELEASE_EVIDENCE_MANIFEST.md](docs/saas/SAAS_RELEASE_EVIDENCE_MANIFEST.md) |
| **Frontend Container** | `0 CRITICAL`, `0 HIGH` (Alpine `3.23.4`); `1,279` Syft comps; SHA-384 SRI | [SAAS_RELEASE_EVIDENCE_MANIFEST.md](docs/saas/SAAS_RELEASE_EVIDENCE_MANIFEST.md) |
| **SAST, Secrets & Dep Audits (Phase 6F)** | Bandit `0` HIGH/MED, Semgrep `0` findings (`287` rules), Gitleaks `0` leaks, `pip-audit` `0`, `npm audit` `0` | [VULNERABILITY_REMEDIATION_REGISTER.md](docs/security/VULNERABILITY_REMEDIATION_REGISTER.md) |
| **Live Container SaaS E2E** | `CONTAINER_SAAS_E2E_OK` against isolated `postgres:16-alpine` (`medivora_app` + RLS) | [verify_phase7_container_saas.py](infrastructure/scripts/verify_phase7_container_saas.py) |

---

## Implemented & Locally Verified vs. Deferred Scope

| Category | Implemented & Locally Verified (`v1.7.0-local.1`) | Planned Cloud / Regulatory (Deferred) |
|---|---|---|
| **Runtime & Containers** | Hardened `backend`, `worker`, `frontend` (`1.7.0-dev`), `postgres:16-alpine`, `redis:7-alpine`, optional MLflow & Prometheus/Grafana on `127.0.0.1` | Remote ECR push, Cosign OIDC image signing in GitHub Actions, ECS Fargate rolling deployments |
| **CI/CD & Cloud IaC** | 8 SHA-pinned GitHub Actions workflows + modular Terraform (`infrastructure/terraform/`) validated offline (`tflint`, `terraform validate`) | Hosted GitHub Actions execution, AWS OIDC provisioning (`₹0` AWS spend to date), AWS WAFv2 / RDS Multi-AZ |
| **Data & Models** | Synthea cohort (`283` patients / `1,841` discharges), `v1.0.0` & `v1.1.0` calibrated artifacts, drift & Wilson CI fairness engine | Prospective multi-site EHR validation, clinical recalibration for low-prevalence deterioration, demographic `race_ethnicity` EHR capture |
| **Billing & Interop** | `MockBillingProvider`, `StripeSandboxAdapter` (`sk_live_*` blocked), FHIR R4 projections, HL7 v2 parser/DLQ, curated terminology subset | Live Stripe/Razorpay payment processing, live hospital MLLP/HIE links, bulk SNOMED CT licensing, NHA ABDM sandbox/prod |
| **Compliance & Scale** | Engineering security controls (RLS, Argon2id, AES-256-GCM, audit hash chain) + local SQLite stress benchmark (`70.5 RPS`, `0%` errors) | Formal HIPAA / DPDP external audit, SaMD / clinical regulatory authorization, cloud-scale PostgreSQL load testing |

---

## Known Limitations & Future Cloud Architecture

- **Carry-Forward Open Findings:** `53` Debian 13.8 OS-package `HIGH` CVEs with no upstream fix yet (`util-linux`, `krb5`, `gnutls`, `systemd`), `16` documented Terraform IaC advisories (`0` CRITICAL, `6` HIGH, `0` MEDIUM, `10` LOW — unprovisioned), and `3` accepted OWASP ZAP baseline warnings (`10055`, `10109`, `90003`).
- **Performance Scope:** Local stress testing (`70.5 RPS`, `p95 = 424.6 ms` at up to 20 VUs) was executed against a single-worker Uvicorn + SQLite (`medivora.db`) laptop baseline and does not represent distributed cloud throughput.
- **Future AWS Architecture (Unprovisioned Blueprint):** `infrastructure/terraform/modules/` defines 12 reusable modules (`networking`, `rds`, `ecs`, `frontend`, `ecr`, `identity`, `kms`, `messaging`, `monitoring`, `security`, `stack`, `storage`) with two planned cost profiles in [docs/cost-estimation/AWS_COST_ESTIMATES.md](docs/cost-estimation/AWS_COST_ESTIMATES.md) (`portfolio_demo` and `enterprise_ha`), all currently unapplied (`₹0` spend).

Full accounting is documented in [docs/portfolio/KNOWN_LIMITATIONS.md](docs/portfolio/KNOWN_LIMITATIONS.md).

---

## Portfolio Documentation Index

| Document | Purpose |
|---|---|
| [PROJECT_OVERVIEW.md](docs/portfolio/PROJECT_OVERVIEW.md) | Executive summary, healthcare problem space, domain map, and verified engineering milestones |
| [ARCHITECTURE_EXPLAINED.md](docs/portfolio/ARCHITECTURE_EXPLAINED.md) | Deep technical walkthrough with Mermaid diagrams for Tenant/RLS isolation and MLOps governance |
| [DEMO_WALKTHROUGH.md](docs/portfolio/DEMO_WALKTHROUGH.md) | Scripted 3-minute pitch demo and 10-minute technical demo across all 8 platform screens |
| [TECHNICAL_INTERVIEW_GUIDE.md](docs/portfolio/TECHNICAL_INTERVIEW_GUIDE.md) | Staff-level architecture Q&A, security trade-offs, and the Python 3.13 + greenlet coverage case study (`71.17% -> 91.58%`) |
| [RESUME_PROJECT_DESCRIPTION.md](docs/portfolio/RESUME_PROJECT_DESCRIPTION.md) | Evidence-backed resume bullets tailored for Data/AI, Software, MLOps, and Cloud/Platform roles |
| [LINKEDIN_PROJECT_DESCRIPTION.md](docs/portfolio/LINKEDIN_PROJECT_DESCRIPTION.md) | Concise LinkedIn launch post and Featured Project summary |
| [KNOWN_LIMITATIONS.md](docs/portfolio/KNOWN_LIMITATIONS.md) | Transparent inventory of synthetic boundaries, CVEs, ZAP/Terraform advisories, and deferred cloud/regulatory scope |
