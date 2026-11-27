# MediVora AI Phase 7 SaaS Release Evidence Manifest

**Version:** `v1.7.0-dev` (Baseline: `v1.6.0-rc.1`)  
**Scope:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY` / `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`  
**Status:** Phase 7 Local Engineering & Production Container Acceptance Complete (Awaiting Deployment Authorization)

---

## 1. Validation Environment
- **Validation Mode:** `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`
- **ABDM Mode:** `ABDM_MODE="SYNTHETIC_READINESS_ONLY"`
- **Database:** PostgreSQL 17.4 (`medivora_e2e_db`, port `5433`, Alembic head `e1f2a3b4c5d6_phase7_saas_schema.py`)
- **Python / Frontend:** Python `3.13.5`, React + TypeScript + Vite

---

## 2. Backend Regression & Coverage Evidence
- **Authoritative Backend Regression:** **297/297 passed** (`144/144` Batch 1 + `153/153` Batch 2, 0 failures)
- **Corrected Backend Statement Coverage:** **91.58%** (`12,407 / 13,547` statements, `docs/deployment/reports/coverage_phase7_final.json`)
- **Instrumentation Root Cause & Resolution:**
  - Python 3.13 + SQLAlchemy `asyncpg` (`greenlet 3.5.4`) caused `coverage 7.17.5` to drop coroutine line tracing after `await` / `greenlet_spawn` transitions (verified via Python `trace` on `encounters.py`).
  - **Resolution:** Added `concurrency = ["greenlet", "thread"]` to `[tool.coverage.run]` in `pyproject.toml`, which is read identically by local runs and CI (`.github/workflows/_reusable-backend-qa.yml`).
  - Batch 1 (`.coverage.b1_grn`) and Batch 2 (`.coverage.b2_grn`) were executed sequentially and combined deterministically via `coverage combine --keep`.

---

## 3. Frontend Verification Evidence
- **ESLint (`--max-warnings=0`):** **0 errors, 0 warnings**
- **Production Build (`tsc && vite build`):** Passed (`2,018` modules transformed in `8.56s`)
- **Playwright E2E:** **50/50 passed** (`46` existing specifications + `4` functional Phase 7 tests in `frontend/tests/e2e/saas-onboarding.spec.ts`)

---

## 4. Production Container Digests, SBOMs & Vulnerability Scans (`1.7.0-dev`)

| Image | Digest | Size | Trivy Findings | Syft SBOM (`cyclonedx-json`) |
|-------|--------|------|----------------|------------------------------|
| `medivora-backend:1.7.0-dev` | `sha256:fb858d22e9b3e65f9c1895361e1268850b0c852b181e9a4fad48e3ce84af9cd8` | `2.36GB` | `0 CRITICAL`, `53 HIGH` (`trivy_backend_1.7.0-dev.json`) | `3,237` components (`sbom_backend_1.7.0-dev.cdx.json`) |
| `medivora-worker:1.7.0-dev` | `sha256:743a6823982ad9d12bd8b1733aac8a705b80b75e4ed84c15e254846a9504d9fe` | `2.36GB` | `0 CRITICAL`, `53 HIGH` (`trivy_worker_1.7.0-dev.json`) | `3,237` components (`sbom_worker_1.7.0-dev.cdx.json`) |
| `medivora-frontend:1.7.0-dev` | `sha256:48ced8413324222bbb08259a99d8a2ef4cbf2d560a354c3fdada788365ba9334` | `125MB` | `0 CRITICAL`, `0 HIGH` (`trivy_frontend_1.7.0-dev.json`) | `1,279` components (`sbom_frontend_1.7.0-dev.cdx.json`) |

---

## 5. Authenticated Live Container SaaS Verification Evidence
- **Production Container Clean-Install & Live E2E (`medivora-backend:1.7.0-dev` -> isolated `postgres:16-alpine` `medivora_p7_pg` on `medivora_p7_net`):**
  - `bootstrap_prod_db.py --init-roles` -> `[BOOTSTRAP] Roles medivora_deployer and medivora_app verified.`
  - `alembic -c /app/backend/alembic.ini upgrade head` -> `<base> -> 1d3acaa93014 -> ... -> d4e5f6a7b8c9 -> e1f2a3b4c5d6` (`phase7_saas_schema`)
  - `bootstrap_prod_db.py --sync-signing-key` -> `[BOOTSTRAP] Governance signing key 'p7-key-1' registered.`
  - `infrastructure/scripts/verify_phase7_container_saas.py` -> **`CONTAINER_SAAS_E2E_OK`**:
    - Tenant registration (`201`) & Platform Super Admin approval (`200`)
    - Platform Super Admin clinical patient read blocked (`403 Forbidden`)
    - Cross-tenant suspension attempt blocked (`403 Forbidden`)
    - Subscription activation (`201`) → commercial entitlement `True` → cancellation (`200`) → commercial entitlement `False` & `PRESCRIPTION_SAFETY` `True`
    - Usage metering (`POST /usage/record -> 201`, `GET /usage/quota -> 200`)
    - `MockBillingProvider` + HMAC-SHA256 `WebhookProcessor` (`processed` → replay `duplicate`)
    - Offboarding enforcement: `legal_hold=True` blocked (`400`), `retention_days=90` blocked (`400`), single-admin approval blocked (`400`), dual-approval non-destructive offboarding (`200 COMPLETED`, `clinical_records_deleted: false`)
  - Ephemeral container `medivora_p7_pg` and network `medivora_p7_net` removed cleanly after verification.
- **Supplemental Host PostgreSQL 17.4 E2E:** Also passed on `localhost:5433` (`medivora_e2e_db`).

---

## 6. Test & Verification Artifacts Inventory
- `backend/tests_phase7/conftest.py`
- `backend/tests_phase7/test_phase7_tenant_lifecycle.py`
- `backend/tests_phase7/test_phase7_entitlements.py`
- `backend/tests_phase7/test_phase7_billing.py`
- `backend/tests_phase7/test_phase7_isolation.py`
- `backend/tests_phase7/test_phase7_concurrent_quota.py`
- `backend/tests_phase7/test_phase7_api_http.py`
- `backend/tests_phase7/test_phase7_saas_routes_full.py`
- `backend/tests_phase7/test_phase7_coverage_recovery.py`
- `backend/tests_phase7/test_phase7_clinical_coverage.py`
- `backend/tests_phase7/test_phase7_clinical_coverage_ext.py`
- `backend/tests_phase7/test_phase7_ops_saas_coverage.py`
- `backend/tests_phase7/test_phase7_ops_saas_coverage_ext.py`
- `frontend/tests/e2e/saas-onboarding.spec.ts`
- `infrastructure/scripts/verify_phase7_container_saas.py`

---

## 7. Remaining Deployment & Security Limitations
- **Carry-Forward Open Items (Pre-Cloud Deployment):** 53 Debian 13.8 OS-package `HIGH` CVEs in backend/worker images (no upstream fix), 16 Terraform IaC advisories (not provisioned), 3 OWASP ZAP warnings, OCI image signing, hosted GitHub Actions CI execution, cloud-scale load testing, and external clinical/regulatory authorization.
