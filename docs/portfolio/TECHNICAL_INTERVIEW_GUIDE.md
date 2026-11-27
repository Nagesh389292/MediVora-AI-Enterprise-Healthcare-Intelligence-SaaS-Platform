# MediVora AI — Technical Interview Guide

**Release:** `v1.7.0-local.1` · **Purpose:** Deep-dive engineering Q&A, trade-off analysis, and debugging case studies grounded strictly in verified code and test evidence.

---

## 1. Architecture & System Design Q&A

### Q1: Why did you build MediVora AI as a modular monolith instead of splitting into 6 microservices?
**Answer:** Healthcare workflows require strong transactional guarantees across boundaries—for example, recording a clinical encounter, extracting point-in-time vitals/labs, encrypting the ML feature snapshot, logging the prediction, and raising a Sentinel advisory alert inside a single failure-atomic boundary, or enforcing PostgreSQL RLS and `SELECT ... FOR UPDATE` quotas alongside API writes. Splitting early would introduce distributed transactions, duplicated patient databases, and higher cloud baseline cost. Instead, MediVora separates concerns into clean Python packages (`api/`, `intelligence/`, `interoperability/`, `billing/`, `metering/`, `services/`, `workers/`) with a separate async worker container (`medivora-worker`), while preserving a single authoritative PostgreSQL database.

### Q2: How do you prevent tenant data leaks in an async connection-pooled PostgreSQL backend?
**Answer:** Defense in depth across three layers:
1. **HTTP / RBAC (`backend/app/api/deps.py`):** `get_current_user()` verifies JWT revocation (`RevokedToken.jti` + `session_revoked_after`) and resolves `user.organization_id`.
2. **Transaction-Local RLS Context (`backend/app/core/privacy_security.py`):** `set_tenant_rls_context()` runs `SELECT set_config('app.current_organization_id', :org_id, true)`. Passing `is_local=true` scopes the GUC strictly to the current transaction, so when `asyncpg` returns the connection to the pool on commit/rollback, the tenant ID is automatically cleared—preventing cross-request connection-pool leakage.
3. **Database Least-Privilege Role (`infrastructure/scripts/bootstrap_prod_db.py`):** Runtime services connect as `medivora_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`), while migrations run separately as `medivora_deployer`. Even if an ORM filter were omitted on an RLS-protected table, PostgreSQL enforces tenant isolation at the row level.

### Q3: What happens if a hospital's SaaS subscription expires while a clinician is checking a patient's allergies?
**Answer:** MediVora explicitly partitions entitlements in `backend/app/services/saas_entitlement_service.py`:
- **Commercial Features** (e.g., `ai_clinical_copilot`, advanced commercial modules) **fail closed** (`allowed: False`) when `TenantSubscription.status` is `CANCELLED` or `EXPIRED`.
- **Safety-Critical Features (`SAFETY_CRITICAL_FEATURES`):** `ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, and `EMERGENCY_ACCESS` **always fail open** (`reason: "SAFETY_CRITICAL_FAIL_OPEN"`). Billing state is never permitted to block clinical safety checks or patient consent enforcement.

### Q4: Why can't your `PLATFORM_SUPER_ADMIN` view patient records for support debugging?
**Answer:** Separation of duties between SaaS operations and Protected Health Information (PHI). `PLATFORM_SUPER_ADMIN` can approve tenant onboarding, suspend/reinstate subscriptions, inspect usage quotas, and view `platform_audit_logs`. However, clinical routes (`backend/app/api/v1/patients.py`, `deps.py`) restrict clinical reads to tenant-scoped clinical staff (`ADMIN`, `DOCTOR`, `NURSE`, `LAB_TECH`, `PHARMACIST`) or consented `PATIENT`/`CAREGIVER` identities. Verified in live container E2E (`verify_phase7_container_saas.py`), a `PLATFORM_SUPER_ADMIN` request to `/api/v1/patients/{id}` is rejected with `403`.

### Q5: How did you resolve the PostgreSQL `RESTRICTIVE` RLS deadlock discovered in Phase 6E/6G?
**Answer:** In PostgreSQL, if a table has `ENABLE ROW LEVEL SECURITY` and only `RESTRICTIVE` policies (without at least one `PERMISSIVE` policy), PostgreSQL evaluates the permissive baseline as `FALSE` and default-denies all rows—even when the condition would pass. In Phase 6G (`backend/migrations/versions/d4e5f6a7b8c9_phase6g_rls_safeguards_and_observability.py`), we replaced the restrictive policies on the 5 interoperability tables (`integration_endpoints`, `external_identifier_mappings`, `interoperability_message_events`, `fhir_resource_versions`, `terminology_mapping_records`) with a single verified `PERMISSIVE` `FOR ALL` policy plus `FORCE ROW LEVEL SECURITY` and explicit grants to `medivora_app`.

---

## 2. MLOps & Clinical AI Safety Q&A

### Q6: How do you guarantee zero training-serving skew and zero lookahead leakage?
**Answer:** Both offline dataset generation (`ml/preprocessing/feature_extractor.py`) and online inference extraction (`backend/app/intelligence/features/extraction.py`) import the exact same feature specification (`REQUIRED_FEATURE_ORDER`, `16` features under `feat-v1.0.0`) and `validate_feature_value()` plausibility bounds from `backend/app/intelligence/features/contracts.py`. Every query enforces `observed_at <= prediction_index_timestamp` (`lookahead_restriction_hours = 0`), verified at `0` lookahead leakage violations across all `1,841` Synthea discharges.

### Q7: How does MediVora ensure predictive models cannot silently fail, tamper with clinical care, or fabricate confidence?
**Answer:**
1. **Non-Autonomy:** `SentinelBridge` only creates advisory `SafetySurveillanceAlert` entries (`HIGH >= 0.45`, `CRITICAL >= 0.70`); `autonomous_actions_executed = 0`.
2. **Abstention Gate:** When feature completeness drops below `0.50`, `RiskInferenceService` returns `status = 'INSUFFICIENT_DATA'`, `risk_tier = 'UNASSESSED_INSUFFICIENT_DATA'`, `raw_score = NULL`, `calibrated_probability = NULL`, and `top_shap_factors = []`.
3. **Artifact Integrity:** `GovernedModelLoader` enforces path containment inside `ml/registry/`, verifies live SHA-256 against `ml_model_versions.artifact_sha256`, and verifies HMAC-SHA256 manifest signatures (`ML_REQUIRE_ARTIFACT_SIGNATURE`) before loading via `joblib`.
4. **Bounded Execution:** Inference runs behind `asyncio.Semaphore(8)` and `asyncio.wait_for(..., timeout=5.0)`, returning `INFERENCE_TIMEOUT` cleanly rather than exhausting worker threads.
5. **Isolated Shadow Mode:** `SHADOW` candidates execute in `_run_shadow_models_isolated()`, logging latency, cache hits, and `shadow_parent_prediction_id` while emitting zero clinical alerts.

### Q8: How does your drift worker handle 30-day clinical outcome lag and missing demographic attributes?
**Answer:**
- **35-Day Maturation Window:** Because 30-day readmission and deterioration labels take 30+ days to mature, `DriftMonitoringService.compute_and_record_drift()` defaults to `window_days = 35` and queries `MLGroundTruthOutcome` across `max(window_days, 35) + 35` days so matured outcomes are never silently truncated by a 1-hour worker polling interval.
- **Explicit Decryption Error Escalation:** Feature snapshots are AES-256-GCM encrypted. If snapshot decryption fails, `decryption_error_count` is incremented, logged at `WARNING`, and triggers `CRITICAL_DRIFT_RETRAIN` rather than being swallowed.
- **Honest Fairness Auditing (`fairness.py`):** Subgroups with `N < 30` return `INSUFFICIENT_SAMPLE_SIZE` with 95% Wilson CIs; `N < 50` returns `INSUFFICIENT_SAMPLE_SIZE_CALIBRATION`; and unrecorded `race_ethnicity` is reported explicitly as `ATTRIBUTE_NOT_COLLECTED`.

---

## 3. Healthcare Interoperability & SaaS Engineering Q&A

### Q9: How do you avoid dual-write divergence between FHIR R4 and your internal EHR tables?
**Answer:** MediVora does not maintain a separate FHIR database. `backend/app/interoperability/fhir/mappers.py` projects `15` FHIR R4 resource types directly from PostgreSQL ORM tables (`patients`, `encounters`, `vital_signs`, `lab_orders`, `lab_results`, `conditions`, `prescriptions`, `allergies`, `appointments`, `surgical_cases`, `patient_instructions`, `patient_consent_records`, `clinical_followup_evidence_records`, `audit_logs`). Optimistic concurrency uses `fhir_resource_versions` (`ETag: W/"<version>"` / `If-Match` -> HTTP `412`), and `transaction` Bundles wrap all entries in a nested SQLAlchemy savepoint.

### Q10: How are HL7 v2 duplicates and poison pills handled?
**Answer:** `hl7/ingestion_service.py` enforces uniqueness on `(organization_id, protocol, external_message_id)` (`MSH-10`), returning `MSA|AA` with `DUPLICATE_SKIPPED` on replays. Transient failures retry up to `HL7_MAX_RETRIES = 3`, after which messages transition to `DEAD_LETTER` and can be inspected and replayed via `POST /api/v1/interoperability/events/{event_id}/replay`.

### Q11: How do you prevent accidental real billing or webhook replay in SaaS billing?
**Answer:** `StripeSandboxAdapter` explicitly raises `ValueError` if initialized with an `sk_live_*` key, and local deployments default to `MockBillingProvider`. Monetary values are stored exclusively as integer minor currency units (`BigInteger` `amount_minor_units`). `WebhookProcessor` validates HMAC signatures, deduplicates events via `payment_events.external_event_id`, and strips PCI-sensitive fields before persisting `raw_payload`.

---

## 4. Debugging Case Study — Python 3.13 + SQLAlchemy `greenlet` Coverage Drop (`71.17% -> 91.58%`)

This is a real engineering root-cause investigation resolved during Phase 7 QA (`SAAS_RELEASE_EVIDENCE_MANIFEST.md`).

### Symptom
During Phase 7 regression testing on **Python `3.13.5`** with **SQLAlchemy `2.0.51` (`asyncpg 0.31.0` + `greenlet 3.5.4`)** and **`coverage 7.17.5`**, full regression suites (`297/297` passing tests) reported an unexpectedly low statement coverage (~`70.73%–71.17%` in Batch 1 / ~`63.30%` combined before fix), showing entire async FastAPI route bodies (such as `encounters.py`) as "uncovered" *immediately after the first `await`*, even though assertions proved those lines executed and returned HTTP `200`/`201`.

### Root-Cause Investigation
1. **Hypothesis:** Coroutine frame suspension across SQLAlchemy's `greenlet_spawn` bridge was detaching `coverage.py`'s default Python thread tracer (`sys.settrace` / `sys.monitoring`) when `await db.execute(...)` yielded into `greenlet` and resumed.
2. **Verification:** Running Python's built-in `trace` module directly against `encounters.py` confirmed that every post-`await` line executed at runtime, proving the issue was **tracer context loss across `greenlet` switches**, not missing test execution.
3. **Additional Pitfall:** Overwriting `.coverage` across sequential test batches (Batch 1 + Batch 2) without preserving separate data files (`COVERAGE_FILE`) caused incomplete merges.

### Resolution
1. Configured `pyproject.toml`:
   ```toml
   [tool.coverage.run]
   source = ["backend/app"]
   concurrency = ["greenlet", "thread"]
   ```
   Wait-free compatibility across both local pytest runs and `.github/workflows/_reusable-backend-qa.yml`.
2. Executed Batch 1 (`144` tests -> `.coverage.b1_grn`) and Batch 2 (`153` tests -> `.coverage.b2_grn`) sequentially and merged deterministically with `coverage combine --keep`.

### Verified Outcome
- **Before fix:** Apparent coverage collapsed after `await` / `greenlet_spawn` transitions (~`71%` Batch 1 / `63.30%` early combined).
- **After fix:** Accurate statement coverage recovered to **`91.58%`** (`12,407 / 13,547` statements across all `297/297` passing tests, recorded in `docs/deployment/reports/coverage_phase7_final.json`).
