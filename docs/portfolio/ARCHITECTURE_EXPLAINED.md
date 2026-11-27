# MediVora AI — Architecture Explained

**Release:** `v1.7.0-local.1` · **Style:** Domain-Modular Monolith + Background Worker + Hardened Container Stack

This document explains the architectural patterns, data boundaries, security controls, and MLOps lifecycle implemented across MediVora AI.

---

## 1. Architectural Style & Runtime Topology

![MediVora AI 3D Layered System Architecture](../architecture/medivora_3d_architecture.png)

> Interactive 3D Layer Explorer: [medivora_3d_architecture.html](../architecture/medivora_3d_architecture.html)

MediVora AI is intentionally architected as a **domain-modular monolith** rather than premature microservices. Clinical workflows, predictive inference, FHIR projections, and SaaS billing all share strong transactional consistency over a single authoritative PostgreSQL database while keeping domain boundaries clean inside `backend/app/`:

- `api/v1/` — HTTP endpoints (`auth`, `patients`, `encounters`, `labs`, `vitals`, `sentinel`, `care_companion`, `predictive_intelligence`, `fhir`, `interoperability`, `security_privacy`, `saas/*`)
- `intelligence/` — Feature contracts (`feat-v1.0.0`), point-in-time extraction, `ArtifactStore`, `GovernedModelLoader`, `RiskInferenceService`, `SentinelBridge`, `DriftMonitoringService`, and `fairness.py`
- `interoperability/` — FHIR R4 mappers & bundle engine, HL7 v2 parser & ingestion/DLQ service, SMART on FHIR scope/consent guard, curated terminology crosswalk
- `billing/` & `metering/` — `BillingProvider` interface, `MockBillingProvider`, `StripeSandboxAdapter`, `WebhookProcessor`, `InvoiceService`, `MeteringService`, `QuotaEnforcer`
- `workers/` — Async background loop (`mlops_drift_worker.py`, `notification_runner.py`) running in `medivora-worker`

### Local Containerized Runtime (`docker-compose.prod.yml` + `docker-compose.local.yml`)
- **Hardened Images:** All application containers run as non-root (`UID 10001` for backend/worker; `nginx-unprivileged` for frontend), with `read_only: true` root filesystems, `/tmp` tmpfs mounts, `cap_drop: ALL`, and `no-new-privileges: true`.
- **Database Role Separation:** Schema migrations and signing-key sync run under `medivora_deployer`, while the API and worker connect as least-privilege `medivora_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`).
- **Modes (`medivora-local.ps1`):** `standard` (core app on `http://127.0.0.1:8080`), `ai` (+ internal MLflow), and `enterprise` (+ MLflow + Prometheus + Grafana on `http://127.0.0.1:3001`).

---

## 2. Multi-Tenant SaaS & Row-Level Security (RLS) Architecture

MediVora enforces tenant isolation at **three independent layers**: HTTP/RBAC dependency checks, ORM query scoping, and PostgreSQL Row-Level Security (RLS).

```mermaid
flowchart TB
    Req["Incoming API Request<br/>(Bearer JWT / SMART OIDC)"] --> Deps["get_current_user() + require_roles()<br/>(backend/app/api/deps.py)"]
    Deps -->|"Check Token Revocation & Role"| RoleBranch{"User Role?"}

    RoleBranch -->|"CLINICAL_STAFF / TENANT ADMIN / PATIENT / CAREGIVER"| SetCtx["set_tenant_rls_context(db, user.organization_id)<br/>SELECT set_config('app.current_organization_id', org_id, true)"]
    RoleBranch -->|"PLATFORM_SUPER_ADMIN"| AdminGate{"Endpoint Type?"}

    AdminGate -->|"Clinical PHI (/patients, /encounters, etc.)"| Block403["403 Forbidden / Blocked<br/>(Super Admin Cannot Read Clinical PHI)"]
    AdminGate -->|"SaaS Control Plane (/saas/*)"| SaaSCtx["Platform Audit Log + Cross-Tenant SaaS Admin<br/>(Explicit app.bypass_rls only where authorized)"]

    SetCtx --> PG["PostgreSQL (Role: medivora_app, NOBYPASSRLS)"]
    SaaSCtx --> PG

    subgraph RLSBoundary ["PostgreSQL Row-Level Security Scope"]
        CoreRLS["Core PHI & Predictive Tables (10 tables)<br/>patients, encounters, appointments, lab_orders,<br/>ml_prediction_logs, break_glass_access_grants, ..."]
        InteropRLS["Interoperability & Telemetry (6 tables, FORCE RLS)<br/>integration_endpoints, fhir_resource_versions,<br/>interoperability_message_events, system_telemetry_events, ..."]
        SaaSRLS["Phase 7 SaaS Tenant Tables (9 tables)<br/>tenant_subscriptions, subscription_events, usage_events,<br/>usage_quotas, billing_invoices, payment_events,<br/>tenant_branding, support_tickets, tenant_offboarding_requests"]
    end

    PG --> RLSBoundary
```

### Key Isolation & Safety Mechanisms

1. **Transaction-Local Session Context (`backend/app/core/privacy_security.py`):**
   - `set_tenant_rls_context()` executes `SELECT set_config('app.current_organization_id', :org_id, true)`. Because `is_local=true`, PostgreSQL automatically clears the setting on commit or rollback, preventing pooled `asyncpg` connections from leaking tenant context across requests.
2. **PostgreSQL `FORCE ROW LEVEL SECURITY` Fix (Phase 6G):**
   - Phase 6E initially used `RESTRICTIVE` RLS policies without a matching `PERMISSIVE` policy, which causes PostgreSQL to default-deny all rows. Phase 6G (`d4e5f6a7b8c9`) replaced those with verified `PERMISSIVE` `FOR ALL` policies + `FORCE ROW LEVEL SECURITY` on all 5 interoperability tables and `system_telemetry_events`.
3. **Platform Super Admin Boundary:**
   - `PLATFORM_SUPER_ADMIN` can approve tenants, suspend/reinstate subscriptions, and view `platform_audit_logs`, but clinical routes (`patients.py`, `deps.py`) restrict clinical reads to tenant-scoped clinical/patient/caregiver roles—verified by live container tests returning `403` when a Super Admin attempts to read a tenant patient record.
4. **Entitlement Partitioning (`backend/app/services/saas_entitlement_service.py`):**
   - Commercial features (`ai_clinical_copilot`, `fhir_export`, etc.) fail closed when a tenant subscription is `CANCELLED`, `EXPIRED`, or missing the entitlement.
   - `SAFETY_CRITICAL_FEATURES` (`ALLERGY_CHECK`, `PRESCRIPTION_SAFETY`, `CONSENT_GATE`, `EMERGENCY_ACCESS`) **always return `allowed: True` (`SAFETY_CRITICAL_FAIL_OPEN`)** regardless of billing status.
5. **Concurrency-Safe Usage Quotas (`SELECT ... FOR UPDATE`):**
   - `check_quota()` and usage recording lock the tenant's `usage_quotas` row with `.with_for_update()` and deduplicate `usage_events` via unique `idempotency_key`.
6. **Dual-Approval Non-Destructive Offboarding (`saas_offboarding_service.py`):**
   - Rejects completion if `legal_hold=True`, if `retention_days` window has not elapsed, or if `secondary_admin_id == primary_admin_id` (or missing). Preserves clinical records by default (`clinical_records_deleted = False`).

---

## 3. Production MLOps & Clinical Governance Architecture

MediVora's ML pipeline separates **offline model training** from **online governed inference**, binding both to a single feature contract and tamper-evident PostgreSQL governance schemas.

```mermaid
flowchart LR
    Contract["Canonical Feature Contract<br/>(contracts.py: feat-v1.0.0, 16 features)"] --> Offline["Offline Training & Calibration<br/>(ml/training/train_models.py + GroupShuffleSplit)"]
    Contract --> Online["Online Point-in-Time Extractor<br/>(extraction.py: observed_at <= index_ts)"]

    Offline -->|"model.joblib + manifest.json + baseline_profile.json"| Artifacts["ArtifactStore<br/>(ml/registry/ or S3 Cache + HMAC-SHA256)"]
    Artifacts -->|"SHA-256 & Signature Check + LRU Cache (max 16)"| Loader["GovernedModelLoader<br/>(APPROVED only, path containment)"]

    Online -->|"Completeness Check (<0.50 -> Abstain)<br/>AES-256-GCM 6-Key Snapshot"| Inference["RiskInferenceService<br/>(Semaphore=8, Timeout=5.0s)"]
    Loader --> Inference

    Inference -->|"CHAMPION Score + Top SHAP Factors"| Sentinel["SentinelBridge<br/>(Advisory HIGH >=0.45 / CRITICAL >=0.70)<br/>0 Autonomous Orders"]
    Inference -->|"SHADOW Candidate (Isolated)"| PredLogs[("ml_prediction_logs<br/>deployment_role, latency_ms, cache_hit")]
    Sentinel --> PredLogs

    PredLogs --> DriftWorker["MLOpsDriftWorker (Async Background)<br/>35-Day Maturation Join"]
    DriftWorker -->|"PSI, 10-bin ECE, Missingness,<br/>Wilson CI Fairness, Decryption Errors"| Escalation["ml_drift_metrics +<br/>SafetySurveillanceAlert + AuditLog"]
```

### Key Governance Controls

- **Protected Governance Schemas (`8d2e1c9b3a4f`):**
  - `auth_governance.signing_keys` and `consumed_assertion_jtis` are isolated from `medivora_app`.
  - Model approvals and clinical evidence transitions execute through `SECURITY DEFINER` stored procedures (`model_governance.record_model_approval_event`, `clinical_evidence.promote_evidence_to_verified`).
- **Training-Serving Parity & Leakage Prevention:**
  - Both offline CSV extraction (`ml/preprocessing/feature_extractor.py`) and online ORM extraction (`backend/app/intelligence/features/extraction.py`) use `REQUIRED_FEATURE_ORDER` and `validate_feature_value()` from `contracts.py` (`lookahead_leakage_violations = 0` verified across all `1,841` discharges).
- **Encrypted Feature Snapshots (`snapshot_crypto.py`):**
  - Every prediction persists an AES-256-GCM encrypted snapshot (`{key_id, key_version, algorithm, nonce, ciphertext, auth_tag}`) bound with an RFC 8785 canonical JSON SHA-256 digest.
- **Drift & Honest Fairness (`drift_service.py`, `fairness.py`):**
  - Evaluates a 35-day outcome maturation window (`max(window_days, 35) + 35` lookback).
  - Never silently drops snapshot decryption failures (`decryption_error_count > 0` escalates to `CRITICAL_DRIFT_RETRAIN`).
  - Evaluates demographic slices (`sex`, `age_bracket`, `race_ethnicity`), explicitly marking `N < 30` as `INSUFFICIENT_SAMPLE_SIZE` with 95% Wilson CIs and uncollected schema attributes as `ATTRIBUTE_NOT_COLLECTED`.

---

## 4. Healthcare Interoperability Architecture (Phase 6E)

Rather than syncing clinical data into a separate FHIR store, MediVora projects **15 FHIR R4 resources** directly from authoritative PostgreSQL tables:
- **Resources:** `Patient`, `Practitioner`, `Organization`, `Encounter`, `Observation`, `Condition`, `DiagnosticReport`, `MedicationRequest`, `AllergyIntolerance`, `Appointment`, `Procedure`, `CarePlan`, `Consent`, `Provenance`, `AuditEvent`.
- **Concurrency & Atomicity:** Resource updates validate `If-Match: W/"<version>"` against `fhir_resource_versions` (returning HTTP `412 OperationOutcome` on stale writes). `transaction` Bundles execute inside nested SQLAlchemy savepoints.
- **HL7 v2 ER7 & DLQ:** Parses `ADT^A01/A02/A03/A04/A08` and `ORU^R01`, returns `MSA|AA` / `AE` / `AR`, deduplicates on `(organization_id, protocol, external_message_id)`, and routes failures past `HL7_MAX_RETRIES=3` to `DEAD_LETTER` for operator replay.

---

## 5. Tamper-Evident Audit Chain

`append_tamper_evident_audit()` in `backend/app/core/privacy_security.py` redacts sensitive fields and computes a canonical SHA-256 `event_hash` chained to the tenant's previous `AuditLog.event_hash` (starting from `_GENESIS_HASH = "0" * 64`), allowing `verify_tenant_audit_chain()` to detect any out-of-band modification or deletion of tenant audit records.
