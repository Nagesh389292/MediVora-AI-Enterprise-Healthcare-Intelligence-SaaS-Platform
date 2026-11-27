# MediVora AI — Phase 3.1 Production Readiness & Technical Debt Hardening Report

**Scope:** Phase 3.1 Hardening across 6 tracks — (1) Alembic & PostgreSQL Migration Consistency, (2) Backend Security Hardening, (3) Medical Passport Cryptographic Evaluation (architecture/analysis only), (4) Frontend Bundle Splitting & Mobile (`375x812`) Responsiveness, (5) Concurrency / Fail-Closed Resilience & Backup/Recovery Drill, and (6) Verification Reporting.  
**Data & Clinical Boundary:** All seeded demonstration data (`seed_data.py`, `seed_300bed_hospital_data`) and test datasets (`medivora_db` Synthea synthetic cohort, `medivora_e2e_db`, `medivora_test_db`) are synthetic (`SYNTHETIC_DEMO`). No new clinical AI/ML models, product features, or compliance certifications were added.

---

## 1. Executive Verdict & Verification Status Matrix

| Track / Verification Check | Scope & Method | Observed Result | Status |
| :--- | :--- | :--- | :--- |
| **1. Migration Consistency (`medivora_db`)** | `alembic upgrade head` (pass 1 & 2), `alembic current`, `alembic check`, PostgreSQL schema/count query | `5e3d2c1b0a9f -> 6f4e8d2a1c0b (head)`, idempotent re-run `exit 0`, `alembic check` -> `No new upgrade operations detected.` (`exit 0`), `36` tables, `1,000` patients, `18,744` encounters, `4,918` vital signs, `0` `timestamp without time zone` columns | **PASS** |
| **1b. Fresh DB Upgrade & Drift Check (`medivora_e2e_db`)** | Empty DB -> `alembic upgrade head` -> `alembic check` | Clean upgrade `-> 1d3acaa93014 -> 4f2a7b8c9d01 -> 5e3d2c1b0a9f -> 6f4e8d2a1c0b` (`exit 0`); `alembic check` exit `0` | **PASS** |
| **2. Backend Regression & Hardening Pytest Suite** | `pytest tests -v --tb=short` against PostgreSQL 17 (`medivora_test_db`) | `57 passed in 155.75s (0:02:35)`, `0 failed`, `0 skipped`, `exit 0` (`50` Phase 1/2/3/Sentinel/Patient Journey + `7` new Phase 3.1 hardening tests) | **PASS** |
| **3. Medical Passport Cryptographic Review** | Code audit & architecture specification (`patient_journey_service.py:1447-1492`) | Documented exact limitations of current unkeyed truncated SHA-256 `digital_signature` and specified target Ed25519/JWS + JWKS/PKI + revocation architecture | **PASS (Doc/Analysis)** |
| **4a. Frontend Production Build & Bundle Split** | `npm run build` (`tsc && vite build`) | Exit `0` in `7.72s`, `2,161` modules, **0 chunk warnings**; entry chunk reduced from `849.50 kB` (gzip `230.71 kB`) to `84.18 kB` (gzip `29.39 kB`, **-90.1%**) | **PASS** |
| **4b. Playwright E2E (Desktop + Mobile `375x812`)** | `npx playwright test --reporter=list` against live FastAPI + Vite + seeded `medivora_e2e_db` | `11 passed (33.7s)`, `exit 0` (`Test 1`–`Test 10` desktop workflows + `Test 11` mobile `375x812` drawer navigation & overflow check) | **PASS** |
| **5. Backup / Restore Drill & Resilience** | `pg_dump -Fc` -> `pg_restore` -> `6f4e8d2a1c0b` upgrade/downgrade/re-upgrade drill + DB row locking & notification fail-closed checks | `2,374,129`-byte dump restored cleanly into `medivora_backup_drill_db` (`exit 0`), counts & `started_at` timestamps preserved, downgrade/upgrade & `alembic check` exited `0`; concurrency/fail-closed tests passed in pytest; runbook written | **PASS** |
| **Clinical Validation / HIPAA Audit / Load Testing** | External regulatory certification, penetration testing, high-QPS multi-node load testing | Out of scope for Phase 3.1 local engineering verification | **NOT VERIFIED** |

---

## 2. Security, Migration & Operational Findings (Severity Classified)

| Severity | Area | Finding Before Phase 3.1 Hardening | Resolution Implemented |
| :--- | :--- | :--- | :--- |
| **CRITICAL** | Cross-Org IDOR (`encounters.py`) | `PUT /api/v1/encounters/{encounter_id}/complete` lacked an `enc.organization_id != current_user.organization_id` check before marking an encounter complete. | Enforced `403` cross-org check before status update and added `COMPLETE_ENCOUNTER` `AuditLog` entry. |
| **CRITICAL** | Schema Drift (`1d3acaa93014`) | Initial migration created 22 `TIMESTAMP WITHOUT TIME ZONE` columns while SQLAlchemy ORM declared `DateTime(timezone=True)`, causing `alembic check` failure (`exit -1`) on fresh DBs. | Added idempotent migration `6f4e8d2a1c0b_normalize_phase1_2_timestamps_to_tz.py` converting only naive columns via `USING col AT TIME ZONE 'UTC'`, with lossless UTC `downgrade()`. |
| **HIGH** | Unscoped Role Access (`dashboard.py`) | `GET /api/v1/dashboard/metrics` did not block `PATIENT` or `CAREGIVER`, exposing organization-wide census, alert counts, and audit log summaries. | Restricted `GET /dashboard/metrics` to `("ADMIN", "DOCTOR", "NURSE", "LAB_TECH")` (`403` otherwise); updated `DashboardPage.tsx` so patients/caregivers render a portal summary view instead of calling `/dashboard/metrics`. |
| **HIGH** | Caregiver Boundary & Consent Bypass (`patients.py`, `appointments.py`, `encounters.py`, `vitals.py`, `labs.py`, `intelligence.py`) | `CAREGIVER` list endpoints were overly broad, and patient chart/SOAP/vitals/labs/intelligence lookups risked exposing internal clinician notes or bypassing active `CaregiverAuthorization` + non-revoked `CAREGIVER_ACCESS` `PatientConsentRecord`. | Added shared `get_caregiver_delegated_patient_ids()` helper; scoped `GET /patients` and `GET /appointments` for `CAREGIVER`; enforced `VIEW_TIMELINE` on `GET /patients/{id}` and `allow_caregiver=False` on charts, SOAP encounters/conditions, vitals, lab orders, and clinical intelligence. Also enforced `LAB_TECH` `403` before encounter lookup on `GET /encounters/{id}`. |
| **HIGH** | Cross-Org Doctor Reference (`appointments.py`) | `POST /api/v1/appointments` did not verify `req.doctor_id` belonged to an active user in `current_user.organization_id`, and stripped tzinfo with `.replace(tzinfo=None)`. | Verified `doctor_id` is an active user in `current_user.organization_id`; replaced `.replace(tzinfo=None)` with `ensure_utc`. |
| **HIGH** | Auth Token Replay, Brute Force & JWT `alg` (`auth.py`, `security.py`, `config.py`, `main.py`) | `/refresh` did not check `RevokedToken` or revoke rotated refresh JTIs; `/login` had no brute-force or IP burst throttling and logged raw unknown emails in `AuditLog.resource_id`; `decode_token` did not explicitly reject untrusted header algorithms (`"alg": "none"`); production startup lacked a `SECRET_KEY` guard. | Added `RevokedToken` check + JTI revocation on `/refresh`, idempotent `_revoke_token_jti` on `/refresh` & `/logout` (`Body(default=None)`), `InMemoryAuthRateLimiter` (`429` + `Retry-After`), `AuditLog` email redaction, strict `header["alg"] == settings.ALGORITHM` verification in `decode_token()`, and `settings.validate_production_secrets()` in `lifespan`. |
| **HIGH** | Silent Workflow Closure & Race Conditions (`sentinel_service.py`, `patient_journey_service.py`, `patient_journey.py`) | Pending result closure could succeed/commit even if notification dispatch failed; concurrent task resolution, bed updates, alert deduplication, and ticket resolution lacked row locks (`FOR UPDATE`). | Added `NotificationDeliveryError` fail-closed dispatch before closing `PendingResultFollowUp` (returning HTTP `503` + `db.rollback()`), `.with_for_update()` / `.with_for_update(skip_locked=True)` row locking, and explicit `try/flush/commit/except: rollback/raise` handling. |
| **MEDIUM** | PHI Exposure & Broad Server Config (`database.py`, `config.py`, `main.py`, `intelligence.py`, `patients.py`) | `SQL_ECHO` was tied to `ENVIRONMENT == "development"`, CORS used wildcard `["*"]` methods/headers, 500 errors could leak exception text, and `CREATE_PATIENT` logged patient full names in audit details. | Added `SQL_ECHO: bool = False`, explicit CORS method/header allowlists, sanitized global 500 handler + `logger.exception()` in `intelligence.py`, and removed patient full name from `CREATE_PATIENT` audit details. |
| **MEDIUM** | Monolithic Frontend Bundle & Mobile Layout (`vite.config.ts`, `App.tsx`, `DashboardLayout.tsx`, `Sidebar.tsx`, `Header.tsx`) | Initial JS entry chunk was `849.50 kB` (triggering Vite `> 500 kB` warning), and narrow mobile viewports lacked a slide-over navigation drawer. | Split vendor chunks via `manualChunks`, lazy-loaded all 10 routes via `React.lazy`/`Suspense`, and added mobile slide-over sidebar drawer (`aria-label="Open navigation menu"`) + responsive header spacing. |

---

## 3. Summary of Files Added & Modified

### Track 1 & 5 — Migrations, Resilience & Runbook
- `medivora-ai/backend/migrations/versions/6f4e8d2a1c0b_normalize_phase1_2_timestamps_to_tz.py`: Corrective idempotent Alembic revision (`down_revision = '5e3d2c1b0a9f'`) converting 22 Phase 1/2 `TIMESTAMP WITHOUT TIME ZONE` columns to `TIMESTAMP WITH TIME ZONE USING col AT TIME ZONE 'UTC'` on PostgreSQL, with lossless UTC `downgrade()`.
- `medivora-ai/docs/MEDIVORA_BACKUP_RECOVERY_RUNBOOK.md`: PostgreSQL 17 `pg_dump -Fc`, `pg_restore`, pre-upgrade verification, and rollback procedures.
- `medivora-ai/backend/app/services/sentinel_service.py`: Added `.with_for_update()` on `update_bed_status`, `assign_workflow_task`, `escalate_workflow_task`, `resolve_workflow_task`, `acknowledge_safety_alert`; `.with_for_update(skip_locked=True)` on `escalate_overdue_tasks`; parent `Patient` + alert `.with_for_update()` in `create_or_update_safety_alert`; atomic `try/flush/commit/except: rollback/raise` in `resolve_workflow_task`.
- `medivora-ai/backend/app/services/patient_journey_service.py` & `medivora-ai/backend/app/api/v1/patient_journey.py`: Added `NotificationDeliveryError`, `_dispatch_followup_notification()` called prior to closing `PendingResultFollowUp`, `.with_for_update()` + rollback in `action_pending_result`, `.with_for_update()` + already-resolved guard in `resolve_service_ticket`, and HTTP `503` + `db.rollback()` handling in `/guardian/{result_id}/action`.

### Track 2 — Backend Security Hardening
- `medivora-ai/backend/app/core/rate_limiter.py`: Thread-safe sliding-window `InMemoryAuthRateLimiter` (`auth_rate_limiter` singleton) with `check_ip_burst`, `is_login_blocked`, `record_login_failure`, `clear_login_failures`, and `reset`.
- `medivora-ai/backend/app/core/config.py`: Added `AUTH_RATE_LIMIT_MAX_FAILURES: int = 5`, `AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60`, `AUTH_IP_BURST_LIMIT: int = 120`, `SQL_ECHO: bool = False`, and `validate_production_secrets()`.
- `medivora-ai/backend/app/core/database.py`: Switched SQLAlchemy engine `echo` to `settings.SQL_ECHO` (`False` by default).
- `medivora-ai/backend/app/core/security.py`: Enforced strict `header["alg"] == settings.ALGORITHM` verification (both `python-jose` and fallback HMAC paths, blocking `"alg": "none"`) plus required `"sub"` and `"exp"` claims in `decode_token`.
- `medivora-ai/backend/app/main.py`: Invoked `settings.validate_production_secrets()` in `lifespan`, replaced wildcard CORS methods/headers with explicit allowlists, and added sanitized `unhandled_exception_handler`.
- `medivora-ai/backend/app/core/access_helpers.py`: Added `get_caregiver_delegated_patient_ids(db, user, required_permission)` checking org isolation, active unrevoked `CaregiverAuthorization` rank, and non-revoked `CAREGIVER_ACCESS` `PatientConsentRecord`.
- `medivora-ai/backend/app/api/v1/auth.py`: Added IP burst & per-(IP, email) `429` throttling (`Retry-After`) on `/login`, removed raw unknown email from `LOGIN_FAILURE` `AuditLog.resource_id`, added `_revoke_token_jti`, rotated/revoked refresh JTIs on `/refresh` (`TOKEN_REFRESH_ROTATED`), and updated `/logout` (`Body(default=None)`) to revoke access + optional refresh tokens.
- `medivora-ai/backend/app/api/v1/dashboard.py`: Restricted `GET /api/v1/dashboard/metrics` to `("ADMIN", "DOCTOR", "NURSE", "LAB_TECH")`.
- `medivora-ai/backend/app/api/v1/patients.py`: Scoped `GET /patients` for `CAREGIVER` via `get_caregiver_delegated_patient_ids`, fail-closed non-staff roles (`403`), removed full name from `CREATE_PATIENT` audit details, required `VIEW_TIMELINE` for `GET /patients/{id}`, and set `allow_caregiver=False` on `GET /patients/{id}/chart`.
- `medivora-ai/backend/app/api/v1/appointments.py`: Scoped `GET /appointments` for `CAREGIVER`, replaced `.replace(tzinfo=None)` with `ensure_utc`, validated `req.doctor_id` is active within `current_user.organization_id`, and audited `UPDATE_APPOINTMENT_STATUS`.
- `medivora-ai/backend/app/api/v1/encounters.py`: Checked `LAB_TECH` `403` before lookup on `GET /{id}` (`allow_caregiver=False` + org check), added `allow_caregiver=False` on `/patient/{id}` & `/patient/{id}/conditions`, fixed cross-org IDOR in `PUT /{id}/complete`, and audited `COMPLETE_ENCOUNTER`.
- `medivora-ai/backend/app/api/v1/{intelligence.py,vitals.py,labs.py}`: Enforced `allow_caregiver=False` on patient lookups and sanitized 500 error details in `intelligence.py` with `logger.exception(...)`.

### Track 4 — Frontend Bundle Splitting & Mobile Responsiveness
- `medivora-ai/frontend/vite.config.ts`: Configured `build.rollupOptions.output.manualChunks` (`vendor-charts`, `vendor-icons`, `vendor-react`).
- `medivora-ai/frontend/src/App.tsx`: Lazy-loaded all 10 page routes via `React.lazy(...)` with `<Suspense fallback={<RouteLoadingFallback />}>`.
- `medivora-ai/frontend/src/pages/dashboard/DashboardPage.tsx`: Rendered role-safe Patient/Caregiver welcome view linking to `/my-journey` and `/appointments` instead of querying staff-only `/dashboard/metrics`.
- `medivora-ai/frontend/src/layouts/DashboardLayout.tsx`, `Sidebar.tsx`, `Header.tsx`: Implemented mobile slide-over navigation drawer (`isMobileSidebarOpen`), mobile toggle button (`aria-label="Open navigation menu"`), close button, and responsive dropdown sizing (`w-72 sm:w-80 max-w-[calc(100vw-1.5rem)]`).

### Tests
- `medivora-ai/tests/test_phase3_1_hardening.py`: Added 7 Phase 3.1 security and operational resilience integration tests.
- `medivora-ai/frontend/tests/e2e/sentinel-and-patient-journey.spec.ts`: Appended `Test 11: Mobile Viewport (375x812) Responsive Drawer Navigation & Overflow Check`.

---

## 4. Verification Commands & Observed Exit Codes

| Step | Command Summary | Target / Context | Exit Code | Key Output |
| :--- | :--- | :--- | :--- | :--- |
| **A. Pre-Upgrade Dump** | `pg_dump -Fc medivora_db` -> scratch `.dump` | `localhost:5433/medivora_db` | `0` | `2,374,129` bytes written |
| **B. Backup Drill & Migration Check** | `pg_restore` -> `medivora_backup_drill_db`; `alembic upgrade head` (x2), `alembic check`, `alembic downgrade 5e3d2c1b0a9f`, `alembic upgrade head`, `alembic check` | `medivora_backup_drill_db` & scratch fresh DBs (subsequently dropped) | `0` | `No new upgrade operations detected.`; `patients=1000`, `encounters=18744`, `vital_signs=4918` + `encounters.started_at` preserved (`1999-09-06 22:08:44+05:30`, `2021-06-05 23:31:10+05:30`, `2021-01-22 17:58:48+05:30`) |
| **C. Phase 3.1 Hardening Pytest** | `pytest tests/test_phase3_1_hardening.py -v --tb=short` | `medivora-ai/` (`medivora_test_db`) | `0` | `7 passed in 24.13s` |
| **D. Full Backend Test Suite** | `pytest tests -v --tb=short` | `medivora-ai/` (`medivora_test_db`) | `0` | `57 passed in 155.75s (0:02:35)` |
| **E. Live DB Schema Normalization** | `alembic upgrade head` (x2), `alembic current`, `alembic check`, `psql` verification query | `medivora_db` | `0` | `6f4e8d2a1c0b (head)`, `No new upgrade operations detected.`, `36\|1000\|18744\|4918\|0` |
| **F. E2E DB Reset & Seed** | Drop/create `medivora_e2e_db`, `alembic upgrade head`, `python -m app.scripts.seed_data`, `seed_300bed_hospital_data` | `medivora_e2e_db` | `0` | `-> 6f4e8d2a1c0b`, `SEED_300BED_RESULT: {'departments': 11, 'beds_added': 300, 'total_capacity': 300}` |
| **G. Frontend Production Build** | `npm run build` (`tsc && vite build`) | `medivora-ai/frontend` | `0` | `2161 modules transformed`, built in `7.72s`, 0 warnings |
| **H. Playwright E2E Suite** | `npx playwright test --reporter=list` | `medivora-ai/frontend` (`:8000` & `:3000`) | `0` | `11 passed (33.7s)` |

---

## 5. Test Results Breakdown

### Backend Pytest Suite (`57 passed in 155.75s`, Exit Code `0`)
- `tests/test_patient_journey.py` — **11 / 11 PASSED**: live timeline, Care Companion Q&A + emergency interception, pending-result guardian loop, discharge plan acknowledgement, financial dispute, service ticket + passport, timeline ordering, persisted prescriptions + passport check, BOLA/IDOR cross-org denial, caregiver hierarchy/consent revocation, and SOAP/ops redaction.
- `tests/test_phase1.py` — **11 / 11 PASSED**: login, invalid login generic error, expired token, revoked token logout, role restrictions, cross-org denial, patient isolation, patient create/list, vitals & alerts, dashboard aggregation, and DB unique constraints.
- `tests/test_phase2.py` — **12 / 12 PASSED**: encounter SOAP & diagnosis creation/RBAC, lab catalog/orders/critical alerts, longitudinal chart aggregation/self-access, `LAB_TECH` SOAP block, cross-org isolation, appointment scoping, and full API clinical workflow.
- `tests/test_phase3_1_hardening.py` — **7 / 7 PASSED**:
  1. `test_dashboard_metrics_blocks_patient_and_caregiver`
  2. `test_caregiver_scoping_on_patients_appointments_and_clinical_soap_boundaries`
  3. `test_cross_org_encounter_complete_and_appointment_doctor_idor_blocked`
  4. `test_refresh_token_revocation_rotation_and_auth_rate_limiting`
  5. `test_security_defaults_alg_none_rejection_and_audit_log_minimization`
  6. `test_concurrent_task_resolution_followup_and_alert_dedup_resilience`
  7. `test_failed_notification_and_event_rollback_never_silently_close_workflow`
- `tests/test_phase3_intelligence.py` — **7 / 7 PASSED**: vital trends/alerts, zero-lookahead leakage, lab intelligence, alert indicator, alert acknowledgement/audit, cross-org denial, and patient self-access.
- `tests/test_sentinel_hospital_operations.py` — **9 / 9 PASSED**: hospital summary/census, bed turnover lifecycle, dependency analyzer, safety surveillance, surgical readiness, discharge/revenue integrity, no auto-seed on GET + idempotent demo seed, workflow task lifecycle/escalation, and surgical checklist/alert deduplication.

### Playwright Browser E2E Suite (`11 passed in 33.7s`, Exit Code `0`)
- `clinical-workflow.spec.ts` (**7 / 7 PASSED**): `Test 1` (`2.9s`), `Test 2` (`2.6s`), `Test 3` (`3.1s`), `Test 4` (`2.7s`), `Test 5` (`1.5s`), `Test 6` (`2.0s`), `Test 7` (`307ms`).
- `sentinel-and-patient-journey.spec.ts` (**4 / 4 PASSED**):
  - `Test 8`: Hospital Operations Command Centre (300-Bed Sentinel, Task Assignment & Resolution) (`4.1s`)
  - `Test 9`: Patient Portal Journey Experience (Self Login, Timeline Milestones, Discharge, Financials & Passport) (`2.7s`)
  - `Test 10`: Care Companion Emergency Interception & Strict RBAC / Cross-Patient 403 Enforcement (`1.7s`)
  - `Test 11`: Mobile Viewport (`375x812`) Responsive Drawer Navigation & Overflow Check (`1.6s`)

---

## 6. Medical Passport Cryptographic Evaluation (Track 3 — Analysis & Target Architecture)

Track 3 evaluated the current `MedicalPassportResponse` / `digital_signature` generation in `medivora-ai/backend/app/services/patient_journey_service.py` (lines `1447-1492`) without altering the existing response contract:

### What the Current `digital_signature` Actually Proves
- Today's `digital_signature` is an **unkeyed, truncated 128-bit hex prefix (`[:32]`) of a SHA-256 digest** computed over a partial `canonical_payload`.
- It serves **only as an accidental-corruption / basic payload checksum** when compared against the exact same server's recomputation of those selected fields.

### What It Does NOT Prove (Security Gaps)
1. **No Authenticity / Non-Repudiation:** SHA-256 is an unkeyed hash without an asymmetric private key or secret HMAC key; anyone who knows the payload structure can recompute a matching 32-char hex string.
2. **No Independent Offline Verification:** External clinics, pharmacies, or verifiers have no public key, `kid` header, or `/.well-known/jwks.json` endpoint to verify provenance without trusting a live API lookup.
3. **Truncated Bit Strength & Partial Coverage:** Truncation to 128 bits weakens collision resistance, and fields excluded from `canonical_payload` can drift or be omitted without invalidating the digest.
4. **No Passport Revocation / Lifecycle Registry:** There is no passport `jti`, expiration (`exp`), or revocation list (CRL / status endpoint) to invalidate compromised or superseded passports.

### Target Cryptographic Architecture (Recommended Next Phase)
1. **Asymmetric Detached/Compact JWS (Ed25519 / EdDSA):** Issue passports as RFC 7515 JWS using `EdDSA` (`Ed25519`) over full canonicalized JSON (RFC 8785 JCS) covering `jti`, `iss`, `sub` (patient ID), `org_id`, `iat`, `exp`, and complete clinical snapshot sections. Keep `digital_signature` populated or transition via versioned field (`jws_proof`, `alg`, `kid`).
2. **Issuer Key Management & JWKS Distribution:** Store signing private keys in a managed KMS/HSM (never in source/env files alongside DB creds), rotate keys via key IDs (`kid`), and publish public verification keys via `/.well-known/jwks.json`.
3. **Passport Revocation & Auditability:** Persist passport metadata (`jti`, `issued_at`, `expires_at`, `revoked_at`, `revocation_reason`) so both QR verifiers and external systems can check revocation status alongside offline signature validation.

---

## 7. Frontend Bundle Analysis & Mobile (`375x812`) Verification

| Metric / Asset | Before Phase 3.1 | After Phase 3.1 (`task-3219`) | Delta |
| :--- | :--- | :--- | :--- |
| **Entry JS Bundle** | `dist/assets/index-BLL0Q1dH.js`: `849.50 kB` (gzip `230.71 kB`) | `dist/assets/index-ktKTzaKw.js`: `84.18 kB` (gzip `29.39 kB`) | **-90.1% raw / -87.3% gzip** |
| **Vite >500 kB Chunk Warning** | Yes (monolithic entry bundle) | **None (0 warnings)** | Resolved |
| **Shared Vendor Chunks** | Bundled into single `index.js` | `vendor-react`: `164.94 kB` (gzip `53.66 kB`), `vendor-icons`: `23.12 kB` (gzip `4.56 kB`), `vendor-charts`: `407.33 kB` (gzip `110.25 kB`, lazy) | Cached independently |
| **Route / Feature Chunks** | Bundled into single `index.js` | `1.57 kB` – `40.28 kB` across 13 lazy chunks (`OperationsCommandCentrePage`: `40.28 kB`, `PatientJourneyPage`: `38.35 kB`, `PatientDetailPage`: `21.84 kB`, `DashboardPage`: `17.53 kB`, others `1.57–14.15 kB`) | Loaded on demand |
| **CSS & HTML** | — | `index.html`: `1.04 kB` (gzip `0.55 kB`); `index-DT7-aou2.css`: `43.02 kB` (gzip `7.47 kB`) | Clean build in `7.72s` |

Mobile verification in Playwright (`Test 11`, viewport `375x812`) verified patient login (`patient.raj@medivora.ai`), the Patient/Caregiver welcome view (`Open My Care Journey`), `scrollWidth <= innerWidth` (no horizontal overflow), mobile navigation drawer open via `button[aria-label="Open navigation menu"]`, navigation to `/my-journey`, and zero horizontal overflow on `/my-journey`.

---

## 8. Remaining Risks & Environment Caveats

1. **In-Memory Auth Rate Limiter (`InMemoryAuthRateLimiter`):** Current `auth_rate_limiter` is process-local. It protects single-worker Uvicorn instances cleanly (proven in pytest), whereas horizontal multi-worker/multi-pod production deployments should back rate limiting with shared Redis/external API gateway state.
2. **Medical Passport Signing:** As documented in Section 6, `digital_signature` remains an unkeyed truncated SHA-256 checksum until KMS-backed Ed25519 JWS + JWKS + revocation storage are implemented.
3. **Notification Channel Integration:** `_dispatch_followup_notification` enforces fail-closed transactional semantics before closing `PendingResultFollowUp`; live SMS/email/push provider delivery remains simulated/pluggable rather than wired to an external carrier gateway.
4. **PostgreSQL Daemon & Cleanup:** PostgreSQL 17 daemon (`task-1382` on port `5433`) remains active with normalized `medivora_db` (`6f4e8d2a1c0b`, 1,000 synthetic Synthea patients), `medivora_e2e_db`, and `medivora_test_db`; temporary `medivora_backup_drill_db` and scratch `.dump` were removed after verification.
5. **Non-Certification Disclaimer:** Passing internal Phase 3.1 engineering, migration, security, resilience, and E2E checks does not constitute formal HIPAA compliance certification or clinical validation on live patient populations (`SYNTHETIC_DEMO` data only).
