# MediVora AI Phase 5 Deployment & Production Readiness Runbook

## 1. Environment & Credential Separation (`backend/app/core/config.py`, `backend/migrations/env.py`)

Production startup (`ENVIRONMENT=production`) enforces fail-closed startup checks via `settings.validate_production_secrets()` and Phase 5 cryptographic/least-privilege verification via `settings.validate_phase5_production_security()`:
- **Runtime Application User (`DATABASE_URL`):** Must be PostgreSQL using the least-privilege `medivora_app` role (explicitly rejects SQLite and privileged roles `medivora`, `postgres`, `medivora_deployer`).
- **Privileged Migration User (`MIGRATION_DATABASE_URL`):** Used strictly for Alembic DDL (`alembic upgrade head`); explicitly forbids `medivora_app`.
- **Mandatory External Secrets (Never Hardcoded):**
  - `SECRET_KEY` (>= 32 bytes random)
  - `INSTITUTIONAL_IDP_ISSUER`, `INSTITUTIONAL_IDP_AUDIENCE`, `INSTITUTIONAL_IDP_JWKS_JSON` (RS256/RS384/RS512/ES256/ES384 public JWKS)
  - `GOVERNANCE_ASSERTION_SIGNING_KEY_ID` & `GOVERNANCE_ASSERTION_SIGNING_SECRET` (>= 32 bytes HMAC key provisioned both to `auth_governance.signing_keys` and backend runtime)
  - `FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64` (Base64-encoded 32-byte AES-256-GCM master key; KMS/Vault-backed in production)

## 2. Database Migration & External Key Provisioning

1. **Pre-migration Backup:** `pg_dump -U medivora -p 5433 -Fc -f pre_phase5_backup.dump medivora_db`
2. **Apply Governed Schema (`8d2e1c9b3a4f`):**
   - Set `MIGRATION_DATABASE_URL=postgresql+asyncpg://medivora:<password>@<host>:5433/medivora_db`
   - Run `alembic upgrade head` inside `backend/`
3. **Populate Signing Key Out-of-Band:** Insert active signing key record into `auth_governance.signing_keys` matching `GOVERNANCE_ASSERTION_SIGNING_KEY_ID` and `GOVERNANCE_ASSERTION_SIGNING_SECRET` (kept unreadable by `medivora_app`).

## 3. Model Training, Registration & Dual-Approval Promotion

1. **Build Cohort & Train Artifacts:**
   ```powershell
   python ml/training/train_models.py
   ```
   Generates versioned artifacts under `ml/registry/<TARGET_ENDPOINT>/v1.0.0/` (`model.joblib`, `baseline_profile.json`, `manifest.json`) and `docs/ml/model_evaluation_report.json`.
2. **Seed Governance Registry (3-Way Separation of Duties):**
   - Creator (`created_by_user_id`), Technical Approver (`ADMIN` via `SUBMITTED_FOR_REVIEW` & `TECHNICAL_APPROVAL`), and Clinical Approver (`DOCTOR` / `CHIEF_MEDICAL_OFFICER` via `CLINICAL_APPROVAL`) must be three distinct active users in the target `organization_id`.
   ```powershell
   python ml/registry/seed_governance_registry.py --both
   ```

## 4. Known Scope Boundaries & Non-Automatable Operational Handover Items

- **Synthetic Evidence Boundary:** Current models are validated strictly on Synthea synthetic cohorts (`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`). Prospective site validation, IRB/clinical governance charter sign-off, and external HIE ADT / claims feed contracts are required prior to live clinical deployment.
- **External Phase 4 Operations Remaining Outside Local Repo:** Live hospital SMTP/SMS gateway credentials, formal clinical sign-off on Care Companion patient instructions, and physical assistive-technology WCAG audit remain external hospital operational prerequisites.
