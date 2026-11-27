# MediVora AI — Resume Project Descriptions

> **Accuracy Rule:** Every metric, technology, and capability below is verified directly from MediVora AI `v1.7.0-local.1` (`297/297` backend tests, `91.58%` statement coverage, `50/50` Playwright E2E specs, `0` ESLint warnings, synthetic Synthea EHR validation, `₹0` AWS spend). Use the track-specific bullets tailored to the role you are applying for.

---

## Master Project Header (For All Resumes)

**MediVora AI — Multi-Tenant Clinical Decision Support & Healthcare SaaS Platform** (`v1.7.0-local.1`)  
*FastAPI, Python 3.13, SQLAlchemy 2.0 Async, PostgreSQL (RLS), Redis, React 18, TypeScript, XGBoost, SHAP, MLflow, Docker*

---

## 1. Software Engineer / Full-Stack / Backend Track

- Architected a multi-tenant healthcare platform in **FastAPI (Python 3.13)**, **SQLAlchemy 2.0 Async**, **PostgreSQL**, **Redis**, and **React 18 / TypeScript** spanning core EHR, hospital operations, patient/caregiver portals, FHIR R4 / HL7 v2 interoperability, and SaaS billing (`2,018` Vite modules, `0` ESLint warnings).
- Enforced defense-in-depth tenant isolation using PostgreSQL **Row-Level Security (RLS)** (`set_config('app.current_organization_id', ..., true)`) across clinical, interoperability (`FORCE ROW LEVEL SECURITY`), telemetry, and **9 tenant-scoped SaaS tables**, plus least-privilege `NOBYPASSRLS` runtime roles and `403` isolation blocking `PLATFORM_SUPER_ADMIN` from patient PHI.
- Built a provider-agnostic SaaS control plane with `SELECT ... FOR UPDATE` concurrency-safe usage quotas, idempotent HMAC webhook deduplication, integer minor-unit invoicing, dual-approval offboarding (`legal_hold`), and entitlement partitioning where **safety-critical checks fail open** while commercial features fail closed.
- Achieved **297/297 passing backend tests** at **91.58% statement coverage** (`12,407 / 13,547` statements) and **50/50 Playwright E2E tests**, resolving a Python 3.13 + SQLAlchemy `greenlet` coverage tracing drop via `concurrency = ["greenlet", "thread"]`.

---

## 2. Data Science / Clinical AI & Machine Learning Track

- Engineered an end-to-end clinical risk pipeline on a synthetic Synthea EHR cohort (`283` patients, `1,841` inpatient discharges) with strict patient-grouped splits (`patient_overlap = 0`) and a shared **16-feature point-in-time contract (`feat-v1.0.0`)** guaranteeing `0` lookahead leakage violations across offline training and online ORM extraction.
- Trained and calibrated **30-day Unplanned Readmission** (`v1.1.0` calibrated XGBoost: `0.8512` holdout AUROC, `0.6808` AUPRC, `0.0702` ECE) and **30-day Severe Deterioration** (`v1.1.0` calibrated Random Forest: `0.7299` AUROC, `0.0268` Brier) models with per-patient **SHAP** attributions.
- Implemented clinical safety guardrails ensuring zero autonomous orders (`autonomous_actions_executed = 0`), automatic abstention (`INSUFFICIENT_DATA`) below `50%` feature completeness, and honest demographic subgroup fairness auditing with 95% Wilson confidence intervals for small-sample slices (`N < 30`).
- Persisted inference feature snapshots encrypted at rest via **AES-256-GCM** with RFC 8785 canonical JSON SHA-256 digests and built a **15-resource FHIR R4** projection layer and **HL7 v2** (`ADT`/`ORU`) ingestion pipeline with dead-letter replay.

---

## 3. MLOps / AI Platform Engineer Track

- Built a governed MLOps runtime in **FastAPI + Async Worker + MLflow** featuring `ArtifactStore` path containment, SHA-256 + **HMAC-SHA256** manifest signature verification, bounded LRU model caching (`asyncio.to_thread`), and semaphore/timeout-bounded inference (`8` concurrent, `5.0s` cap).
- Implemented isolated **`SHADOW` candidate dual-scoring** alongside active `CHAMPION` models to log latency, cache hits, and prediction deltas into `ml_prediction_logs` without emitting ward alerts, paired with atomic role-gated promotion and one-click rollback (`PRIOR_APPROVED_VERSION` or LACE fallback).
- Developed `MLOpsDriftWorker` to evaluate a **35-day outcome maturation window** for Population Stability Index (PSI), 10-bin calibration ECE, feature missingness deltas, explicit AES-GCM decryption error escalation, and Wilson-CI subgroup fairness, dispatching governed drift alerts to Sentinel and audit logs.
- Isolated model approvals and evidence transitions behind PostgreSQL `SECURITY DEFINER` stored procedures and separate `auth_governance` schemas inaccessible to the runtime `medivora_app` role.

---

## 4. Cloud / Platform / DevSecOps Engineer Track

- Hardened multi-stage **Docker** images (`backend`, `worker`, `frontend`) running as non-root (`UID 10001` / `nginx-unprivileged`), `read_only: true` root filesystems, `cap_drop: ALL`, `no-new-privileges: true`, and purged build tooling—achieving `0` CRITICAL CVEs across all 3 images, `0` HIGH CVEs on Alpine `3.23.4` frontend, and `0` Python/npm dependency CVEs (`pip-audit`/`npm audit`).
- Authored **8 SHA-pinned GitHub Actions workflows** (PR fast checks, main integration, RC build/SBOM/Cosign OIDC signing, and keyless AWS OIDC CD) plus **12 modular Terraform modules** validated offline via `tflint` and `terraform validate`, and a local PowerShell release CLI (`medivora-local.ps1`) supporting `standard`, `ai`, and `enterprise` (Prometheus + Grafana) modes.
- Executed full DevSecOps verification across **Trivy**, **Syft CycloneDX SBOMs** (`3,237` backend / `1,279` frontend components), **Bandit** (`0` HIGH/MED), **Semgrep** (`0` findings across `287` rules), **Gitleaks** (`0` leaks), **OWASP ZAP** (`3` accepted warnings), SHA-384 frontend SRI, and encrypted backup/restore DR drills.
