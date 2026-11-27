# MediVora AI — Phase 6D Production MLOps Architecture

> [!IMPORTANT]
> **Clinical Safety & Provisioning Boundaries:**
> 1. **Non-Autonomy & Evidence Scope:** All predictive models remain strictly advisory under **`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`** (trained on the local Synthea synthetic EHR cohort). Neither Champion nor Shadow predictions execute autonomous clinical orders, diagnoses, or discharges.
> 2. **Cloud Adapter Boundary:** AWS S3 model artifact retrieval (`ArtifactStore`) and remote MLflow tracking URIs are implemented in Python and configurable via environment settings (`ML_MODEL_ARTIFACT_S3_BUCKET`, `MLFLOW_ENABLED`, `MLFLOW_TRACKING_URI`), while **zero AWS S3 buckets or cloud MLflow servers have been provisioned**.

---

## 1. End-to-End MLOps Lifecycle & Runtime Architecture

```mermaid
flowchart LR
    Contracts["Canonical Feature Contracts<br/>(contracts.py: feat-v1.0.0)"] --> Offline["Offline Training & CV<br/>(train_models.py + mlflow_bridge.py)"]
    Contracts --> Online["Online Point-in-Time Extractor<br/>(extraction.py)"]
    Offline -->|"model.joblib + manifest.json + baseline_profile.json"| Store["ArtifactStore & HMAC Signing<br/>(artifact_store.py)"]
    Store -->|"Verified Bundle + LRU Cache"| Loader["GovernedModelLoader<br/>(loader.py: CHAMPION & SHADOW)"]
    Online -->|"Validated 16-Feature Vector + AES-GCM Snapshot"| Inference["RiskInferenceService<br/>(risk_service.py: Bounded Timeout)"]
    Loader --> Inference
    Inference -->|"CHAMPION Log"| Sentinel["SentinelBridge Advisory Alerts<br/>(HIGH / CRITICAL Only)"]
    Inference -->|"Isolated SHADOW Log (Zero Alerts)"| PredLogs["MLPredictionLog<br/>(deployment_role, latency, cache_hit)"]
    PredLogs --> Worker["MLOpsDriftWorker + DriftMonitoringService<br/>(35d Maturation, PSI, ECE, Fairness, Decryption)"]
    Worker -->|"Breach Escalation"| DriftAlerts["SafetySurveillanceAlert + AlertNotification<br/>+ AuditLog (alert_dispatched=True)"]
```

---

## 2. Core Phase 6D Subsystems

### 2.1 Canonical Feature Contracts & Training-Serving Parity
- **Module:** [`contracts.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/features/contracts.py)
- **Shared By:** [`ml/preprocessing/feature_extractor.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/ml/preprocessing/feature_extractor.py) (offline CSV) and [`backend/app/intelligence/features/extraction.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/features/extraction.py) (online SQLAlchemy ORM).
- **Controls Enforced:**
  - Single ordered catalog (`REQUIRED_FEATURE_ORDER`, `16` features under `feat-v1.0.0`).
  - Per-feature `temporal_window_hours` lookback caps and strict `observed <= prediction_index_timestamp` temporal cutoff (`lookahead_restriction_hours=0`).
  - `validate_feature_value()` enforces `[min_plausible, max_plausible]` bounds and fails closed to `None` (missingness) on `NaN`, `Inf`, or out-of-range observations.

### 2.2 Artifact Integrity, HMAC Manifest Signatures & Bounded LRU Cache
- **Modules:** [`artifact_store.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/models/artifact_store.py), [`loader.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/models/loader.py)
- **Controls Enforced:**
  - Local registry containment (`ML_MODEL_REGISTRY_PATH`) preventing path traversal, plus optional S3 cache download into a writable cache dir compatible with `read_only: true` root containers (`ML_MODEL_CACHE_DIR` / `tempfile.mkdtemp`).
  - SHA-256 verification before `joblib.load()` plus HMAC-SHA256 manifest signature verification over `(target_endpoint, version, artifact_sha256)` (`ML_ARTIFACT_SIGNATURE_SECRET`, fail-closed when `manifest_signature` is present or `ML_REQUIRE_ARTIFACT_SIGNATURE=True`).
  - Thread-safe bounded `OrderedDict` LRU cache keyed by `(version.id, version.artifact_sha256)` (`ML_MODEL_CACHE_MAX_ITEMS=16`), with disk I/O offloaded via `asyncio.to_thread()` and invalidated cleanly via `clear_model_cache()` on promotion or rollback.

### 2.3 Bounded Inference & Isolated SHADOW Candidate Dual-Scoring
- **Module:** [`risk_service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/inference/risk_service.py)
- **Controls Enforced:**
  - Bounded `asyncio.Semaphore(ML_INFERENCE_MAX_CONCURRENCY)` (`8`) and `asyncio.wait_for(..., timeout=ML_INFERENCE_TIMEOUT_SECONDS)` (`5.0s`) prevent threadpool exhaustion; timeouts fail cleanly (`status="FAILED"`, `error_code="INFERENCE_TIMEOUT"`) without fabricating risk scores.
  - Completeness safety gates preserved: `< 0.50` -> `INSUFFICIENT_DATA` (`UNASSESSED_INSUFFICIENT_DATA`, `raw_score=None`, `calibrated_probability=None`), `< 0.70` -> `DEGRADED_FALLBACK`.
  - **Isolated SHADOW Execution:** Approved models staged with `deployment_stage="SHADOW"` execute in `_run_shadow_models_isolated()`, recording `deployment_role="SHADOW"`, `shadow_parent_prediction_id`, `inference_latency_ms`, and `cache_hit` in `ml_prediction_logs` while **never** emitting `SafetySurveillanceAlert`, `AlertNotification`, or autonomous clinical actions.

### 2.4 Atomic Lifecycle Staging, Rollback & Experiment Lineage
- **Modules:** [`workflow_service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/governance/workflow_service.py), [`ml/registry/mlflow_bridge.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/ml/registry/mlflow_bridge.py)
- **Controls Enforced:**
  - `promote_to_champion()` atomically promotes an `APPROVED` version to `deployment_stage="CHAMPION"`, supersedes/retires any prior champion (`DEPRECATED` / `RETIRED`), records `MODEL_PROMOTED_CHAMPION` audit log, and clears the loader cache.
  - `rollback_model_version()` revokes an active version (`REVOKED` / `RETIRED`) and restores a prior `APPROVED` version or falls back cleanly to `RULE_BASED_LACE_BENCHMARK_FALLBACK`.

### 2.5 Automated Drift, 35-Day Maturation, Calibration, Missingness & Fairness Monitoring
- **Modules:** [`drift_service.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/monitoring/drift_service.py), [`fairness.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/intelligence/monitoring/fairness.py), [`mlops_drift_worker.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/workers/mlops_drift_worker.py)
- **Controls Enforced:**
  - **35-Day Default Window & Outcome Maturation Join:** `DriftMonitoringService.compute_and_record_drift()` defaults to `window_days=35` and pairs `ACTIVE_VALID` 30-day `MLGroundTruthOutcome` records across an extended lookback (`max(window_days, 35) + 35` days) so matured outcomes are never dropped by shorter worker windows.
  - **Explicit Decryption Error Tracking:** Failed snapshot decryptions increment `decryption_error_count` (logged at `WARNING`, never silently swallowed) and escalate immediately to `CRITICAL_DRIFT_RETRAIN`.
  - **Missingness Drift & Calibration Bins:** Computes per-feature missingness deltas (`missingness_drift_details`) against `baseline_profile.json` `baseline_missingness` and 10-bin reliability tables (`calibration_bins`) alongside `expected_calibration_error`, `brier_score`, and `observed_to_expected_ratio`.
  - **Demographic Subgroup Fairness (`fairness.py`):** Evaluates `sex`, `age_bracket`, and `race_ethnicity` (when recorded; otherwise explicitly marked `ATTRIBUTE_NOT_COLLECTED`). Subgroups with `N < 30` are flagged `INSUFFICIENT_SAMPLE_SIZE` with 95% Wilson CIs rather than fabricating parity.
  - **Governed Alert Dispatch:** Any trigger breach (`PSI >= 0.10/0.25`, `ECE >= 0.08/0.12`, `O:E` outside `[0.80, 1.25]`/`[0.65, 1.50]`, `missingness delta >= 0.10/0.20`, `decryption_error_count > 0`, or evaluated subgroup disparity) escalates `drift_alert_level` and emits `SafetySurveillanceAlert` (`ML_MODEL_DRIFT_DEGRADATION`), `AlertNotification`, and `AuditLog` (`alert_dispatched=True`).

### 2.6 Schema & Configuration Additions
- **Alembic Migration:** [`b2c3d4e5f6a7_phase6d_mlops_production_governance.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/migrations/versions/b2c3d4e5f6a7_phase6d_mlops_production_governance.py) extends `ml_model_versions`, `ml_prediction_logs`, and `ml_drift_metrics`.
- **Settings ([`config.py`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/backend/app/core/config.py)):** `MLFLOW_ENABLED`, `MLFLOW_TRACKING_URI`, `ML_MODEL_ARTIFACT_S3_BUCKET`, `ML_MODEL_CACHE_DIR`, `ML_MODEL_CACHE_MAX_ITEMS`, `ML_ARTIFACT_SIGNATURE_SECRET`, `ML_REQUIRE_ARTIFACT_SIGNATURE`, `ML_INFERENCE_TIMEOUT_SECONDS`, `ML_INFERENCE_MAX_CONCURRENCY`, `ML_DRIFT_WORKER_ENABLED`, `ML_DRIFT_WORKER_INTERVAL_SECONDS`.
