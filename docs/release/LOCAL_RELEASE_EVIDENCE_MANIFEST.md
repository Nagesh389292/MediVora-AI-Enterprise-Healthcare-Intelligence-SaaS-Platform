# MediVora AI Local Release Evidence Manifest — `1.7.0-local.1`

**Proposed Release Version:** `1.7.0-local.1` (Git tag / GitHub release NOT created — awaiting user authorization)  
**Baseline:** Phase 7 Accepted (`v1.7.0-dev` images)  
**Validation Scope:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`  
**AWS Spend:** `₹0` (zero AWS resources provisioned; local Docker Compose only)  
**Date Completed:** 2026-11-28

---

## 1. Local Application URLs & Lifecycle Commands

### Endpoints (Loopback-Bound via `docker-compose.local.yml`)
- **Web Application / Nginx Proxy:** `http://127.0.0.1:8080`
- **Nginx Health Check:** `http://127.0.0.1:8080/nginx-health`
- **Backend Readiness Check:** `http://127.0.0.1:8080/health/ready`
- **FHIR R4 CapabilityStatement:** `http://127.0.0.1:8080/api/v1/fhir/metadata`
- **Grafana (`enterprise` mode only):** `http://127.0.0.1:3001`
- PostgreSQL (`5432`), Redis (`6379`), Backend (`8000`), MLflow (`5000`), and Prometheus (`9090`) remain internal to the `medivora_internal` Docker bridge network.

### Reproducible PowerShell CLI (`infrastructure/scripts/medivora-local.ps1`)
```powershell
# 1. Initialize unique CSPRNG secrets & synthetic demo credentials (gitignored)
.\infrastructure\scripts\medivora-local.ps1 -Action init-env

# 2. Start Standard Demo Mode (recommended) / AI Engineering Mode / Enterprise Mode
.\infrastructure\scripts\medivora-local.ps1 -Action start -Mode standard
# .\infrastructure\scripts\medivora-local.ps1 -Action start -Mode ai
# .\infrastructure\scripts\medivora-local.ps1 -Action start -Mode enterprise

# 3. Seed idempotent multi-tenant synthetic demo data (2 hospitals, 6+ roles, 300 beds)
.\infrastructure\scripts\medivora-local.ps1 -Action seed

# 4. Operations, backups, and shutdown (preserves persistent Docker volumes)
.\infrastructure\scripts\medivora-local.ps1 -Action status
.\infrastructure\scripts\medivora-local.ps1 -Action logs -Service backend
.\infrastructure\scripts\medivora-local.ps1 -Action backup
.\infrastructure\scripts\medivora-local.ps1 -Action stop
.\infrastructure\scripts\medivora-local.ps1 -Action reset-demo -Confirm
```

---

## 2. Required Software & Measured Hardware Footprint

- **Host / Runtime Prerequisites:** Windows 10/11 with PowerShell, Docker Desktop (`ServerVersion=29.7.2`) with Linux Engine, and ~23 GB available Docker image/volume disk capacity.
- **Measured Mode Resource Usage (`docker stats --no-stream` & `docker system df`):**

| Mode | Services Active | Startup Time | Measured RAM (Total) | Key Service Footprint |
|------|-----------------|--------------|----------------------|-----------------------|
| **`standard`** *(Currently Running)* | `postgres`, `redis`, `backend`, `worker`, `frontend` | `29.9s` | ~`750.7 MiB` | Backend `531.7 MiB`, Worker `166.1 MiB`, Postgres `29.73 MiB`, Frontend `16.63 MiB`, Redis `6.58 MiB` |
| **`ai`** (`--profile mlops`) | Standard + `mlflow` | `30.6s` | ~`1.91 GiB` | MLflow `1.161 GiB / 1.5 GiB` (`101.22%` warmup CPU) + Standard stack |
| **`enterprise`** (`--profile mlops --profile observability`) | AI + `prometheus`, `grafana` | `59.3s` | ~`2.25 GiB` | MLflow `1.375 GiB`, Grafana `97.49 MiB`, Prometheus `26.01 MiB` + Standard stack |

---

## 3. Production Container Digests, SBOMs & Security Scans (Reused Unchanged)

| Image | Digest | Size | Trivy Findings | Syft SBOM (`cyclonedx-json`) |
|-------|--------|------|----------------|------------------------------|
| `medivora-backend:1.7.0-dev` | `sha256:d45ddc1ec4f869b38028abb9a8d7759d8daa64efdf82bf9fb89cd6e7cf93c976` | `2.36GB` | `0` CRIT, `53` HIGH (`trivy_backend_1.7.0-dev.json`) | `3,237` comps (`sbom_backend_1.7.0-dev.cdx.json`) |
| `medivora-worker:1.7.0-dev` | `sha256:9bcc3887dc681be52558ddea85a692b12b8b0280385f69e0713110c6d48b1d80` | `2.36GB` | `0` CRIT, `53` HIGH (`trivy_worker_1.7.0-dev.json`) | `3,237` comps (`sbom_worker_1.7.0-dev.cdx.json`) |
| `medivora-frontend:1.7.0-dev` | `sha256:48ced8413324222bbb08259a99d8a2ef4cbf2d560a354c3fdada788365ba9334` | `125MB` | `0` CRIT, `0` HIGH (`trivy_frontend_1.7.0-dev.json`) | `1,279` comps (`sbom_frontend_1.7.0-dev.cdx.json`) |

---

## 4. Verified Quality & Runtime Evidence

- **Backend Regression (Phase 7 Baseline):** `297/297` passed (`144` Batch 1 + `153` Batch 2), **`91.58%`** statement coverage (`12,407 / 13,547` stmts, `concurrency = ["greenlet", "thread"]`).
- **Browser E2E & Frontend Build (Phase 7 Baseline):** `50/50` Playwright passed, `0` ESLint errors/warnings (`--max-warnings=0`), `vite build` (`2,018` modules).
- **Live Local Stack Smoke Verification (`infrastructure/scripts/verify_local_release.py`):**
  - Clean-install `bootstrap_prod_db.py --init-roles` -> `alembic upgrade head` (`<base> -> e1f2a3b4c5d6`) -> `--sync-signing-key` -> idempotent `seed_local_demo.py`.
  - Authenticated login verified across `doctor.aurora@medivora.ai`, `admin.aurora@medivora.ai`, `platform.admin@medivora.ai`, `patient.aurora@medivora.ai`, `caregiver.aurora@medivora.ai`, and `doctor.veritas@medivora.ai` (`MvLocal!...` generated per-host in gitignored `.local-demo-credentials.txt`).
  - Cross-tenant denial (`403` / `404` under RLS), Platform Super Admin clinical patient denial (`403` / `404`), clinical encounters, Care Companion delegation/instructions, Sentinel 300-bed operations (`11` departments), Predictive Intelligence (`3` models, `5` predictions, `2` workforce scenarios), FHIR metadata + HL7/LOINC interoperability (`2` endpoints, `2` events, `2` mappings), SaaS entitlements/quotas/branding/mock billing (`INV-LOCAL-AUR-2026-001`).
  - **Mounted HTTP Billing Webhook Verification (`POST /api/v1/saas/webhooks/billing/mock`):** Mounted `webhooks_router` in `backend/app/api/v1/saas/router.py` and bound PostgreSQL RLS tenant context (`app.current_organization_id`) inside `WebhookProcessor` after HMAC verification (`11/11` targeted pytest checks passed in `34.97s`). Verified live against running stack: invalid signature (`401`), valid HMAC-SHA256 (`200 processed`, `payment_event_id` persisted), duplicate replay (`200 duplicate`).
  - **Backup & Isolated Restore Verification:** `pg_dump` created `infrastructure/backups/medivora_local_20261127T192413Z.dump` (`580,067` bytes); restored cleanly via `pg_restore` into isolated temporary database `medivora_restore_verify_db` (`organizations=3`, `patients=7`, `tenant_subscriptions=2`) without affecting running `medivora_db`, and `stop` -> `start` data persistence verified.

---

## 5. Portfolio Documentation & Real Application Screenshots

- **GitHub README:** `README.md` (with Mermaid topology diagram, local quickstart, metrics, and scope boundaries)
- **Portfolio Docs (`docs/portfolio/`):**
  - `PROJECT_OVERVIEW.md`
  - `ARCHITECTURE_EXPLAINED.md`
  - `DEMO_WALKTHROUGH.md` (3-min & 10-min scripts)
  - `TECHNICAL_INTERVIEW_GUIDE.md` (including greenlet coverage debugging case study)
  - `RESUME_PROJECT_DESCRIPTION.md`
  - `LINKEDIN_PROJECT_DESCRIPTION.md`
  - `KNOWN_LIMITATIONS.md`
- **Live Captured Screenshots (`docs/portfolio/screenshots/`):**
  - `01_landing_page.png`, `02_pricing_page.png`, `03_sentinel_command_center.png`, `04_predictive_intelligence_governance.png`, `05_care_companion_governance.png`, `06_workforce_intelligence.png`, `07_interoperability_hub.png`, `08_system_operations.png`, `09_saas_subscription_billing.png`, `10_saas_super_admin.png`

---

## 6. Known Limitations & Carry-Forward Findings

1. **Synthetic Data & Mock Billing Only:** All patients, clinical vitals, lab events, Synthea cohorts, ABDM flows (`SYNTHETIC_READINESS_ONLY`), and billing (`MockBillingProvider` / `StripeSandboxAdapter` + mounted mock HTTP webhook) are non-production demonstrations.
2. **Carry-Forward Security & Cloud Gates:** `53` Debian 13.8 OS-package `HIGH` CVEs on backend/worker images (no upstream OS fix), `16` Terraform IaC advisories (not provisioned), `3` OWASP ZAP warnings, OCI image signing, hosted GitHub Actions CI run, cloud-scale load testing (`100` RPS target vs `70.5` RPS local SQLite benchmark), and external clinical/regulatory authorization.

---

## 7. Final Acceptance Status

**ACCEPTED FOR LOCAL DEPLOYMENT & PORTFOLIO RELEASE (`1.7.0-local.1`).**  
Standard Demo Mode remains active at `http://127.0.0.1:8080`. No AWS resources were provisioned and no Git tags or remote pushes were executed.
