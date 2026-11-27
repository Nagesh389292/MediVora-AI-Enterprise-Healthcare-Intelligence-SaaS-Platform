# MediVora AI Phase 5: Predictive Intelligence Architecture & Model Cards

> **Mandatory Evidence Disclaimer (`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`):**
> Both predictive models documented below were trained, calibrated, and evaluated exclusively on the local **Synthea synthetic EHR cohort** (`ml/synthea/output/csv`, SHA-256 `080a820f4f1540ba973a033e2c7ad1f8716c1239348c9d06cd86ad015cdda7e8`). Observed discrimination and calibration metrics validate pipeline integrity, point-in-time feature extraction, calibration workflows, and governance controls only. They must **never** be presented or relied upon as proof of real-world clinical efficacy. Human clinician confirmation is mandatory prior to any clinical action.

---

## 1. End-to-End Predictive Architecture & Security Boundaries

1. **Schema & Least-Privilege Trust Gateway (`backend/migrations/versions/8d2e1c9b3a4f_phase5_model_governance_schema.py`)**
   - 9 governed PostgreSQL tables: `clinical_followup_evidence_records`, `ml_models`, `ml_model_versions`, `ml_model_approvals`, `ml_feature_definitions`, `ml_prediction_logs`, `clinical_prediction_reviews`, `ml_ground_truth_outcomes`, `ml_drift_metrics`.
   - Protected schemas: `auth_governance` (`signing_keys`, `consumed_assertion_jtis`), `clinical_evidence` (`promote_evidence_to_verified`, `supersede_verified_evidence`), and `model_governance` (`record_model_approval_event`) executed via `SECURITY DEFINER` stored procedures.
   - Least-privilege runtime role `medivora_app` cannot read `auth_governance.signing_keys`, directly mutate immutable audit/prediction/approval logs, or bypass dual-approval / evidence verification state machines.

2. **Point-in-Time Feature Store (`feat-v1.0.0`, 16 features)**
   - Extracted strictly with temporal cutoff `observed_at <= prediction_index_timestamp` across `patients`, `encounters`, `vital_signs`, `lab_orders`/`lab_results`, `conditions`, and `prescriptions` (`ml/preprocessing/feature_extractor.py`, `backend/app/intelligence/features/extraction.py`).
   - Verified `lookahead_leakage_violations = 0` across all 1,841 inpatient discharges.
   - Encrypted at rest in `ml_prediction_logs.feature_snapshot_payload` using an AES-256-GCM 6-key JSONB envelope (`{key_id, key_version, algorithm, nonce, ciphertext, auth_tag}`) bound with RFC 8785 canonical JSON SHA-256 digests (`backend/app/intelligence/security/snapshot_crypto.py`).

3. **Clinical Non-Autonomy & Abstention Guarantees (`backend/app/intelligence/`)**
   - `GovernedModelLoader` refuses any model version whose `status != 'APPROVED'`, whose path traverses outside `ml/registry/`, or whose live SHA-256 digest differs from `ml_model_versions.artifact_sha256`.
   - `RiskInferenceService` abstains cleanly (`status = 'INSUFFICIENT_DATA'`, `risk_tier = 'UNASSESSED_INSUFFICIENT_DATA'`, `raw_score = NULL`, `calibrated_probability = NULL`, `top_shap_factors = []`) when feature completeness drops below the safety threshold (`0.50` / simulated sparse data) — never fabricating confidence scores.
   - `SentinelBridge` routes `HIGH` (`>= 0.45`) and `CRITICAL` (`>= 0.70`) advisories into `safety_surveillance_alerts` and `alert_notifications` without executing autonomous orders, diagnoses, or discharges (`autonomous_actions_executed = 0`).

---

## 2. Cohort Construction Summary (`ml/data/phase5_ground_truth_cohort.csv`)

- **Total Patients:** 283
- **Total Inpatient Discharges:** 1,841 (4 in-hospital deaths excluded)
- **Model A (`30D_UNPLANNED_READMISSION`):** 1,834 eligible rows (539 positive, 1,295 negative, 7 right-censored)
- **Model B (`30D_SEVERE_DETERIORATION`):** 1,832 eligible rows (41 positive, 1,791 negative, 9 right-censored)
- **Splitting Method:** Patient-grouped train / validation / holdout split (`GroupShuffleSplit`, `patient_overlap = 0`)

---

## 3. Model Card A — `medivora_readmission_30d` (`v1.0.0`)

- **Target Endpoint:** `30D_UNPLANNED_READMISSION`
- **Selected Base Pipeline & Calibration:** `logistic_regression_baseline` + `isotonic` (`CalibratedClassifierCV`)
- **Artifact URI:** `ml/registry/30D_UNPLANNED_READMISSION/v1.0.0/model.joblib`
- **Split Sizes:** Train = 1,166 rows (169 patients), Val = 273 rows, Holdout Test = 395 rows (57 patients), Patient Overlap = 0
- **Holdout Test Performance (Calibrated Champion):**
  - **AUROC:** `0.8379` | **AUPRC:** `0.6057`
  - **Brier Score:** `0.1628` | **ECE:** `0.1129`
  - **Sensitivity:** `0.7117` | **Specificity:** `0.7852` | **PPV:** `0.5643` | **NPV:** `0.8745`
- **Un-calibrated Holdout Comparison Across Candidate & Clinical Baselines:**
  - `logistic_regression_baseline`: AUROC `0.8271`, Brier `0.1998`
  - `regularized_logistic_l2`: AUROC `0.8279`, Brier `0.1990`
  - `random_forest`: AUROC `0.8142`, Brier `0.1694`
  - `xgboost`: AUROC `0.8372`, Brier `0.1660`
  - `lace_index_benchmark`: AUROC `0.6444`, Brier `0.2588`
  - `hospital_score_benchmark`: AUROC `0.7933`, Brier `0.1850`
- **Intended Use & Prohibitions:** Advisory discharge-planning support only; strictly prohibited from autonomous triage refusal, discharge execution, or payer coverage denial.

---

## 4. Model Card B — `medivora_deterioration_30d` (`v1.0.0`)

- **Target Endpoint:** `30D_SEVERE_DETERIORATION`
- **Selected Base Pipeline & Calibration:** `random_forest` + `isotonic` (`CalibratedClassifierCV`)
- **Artifact URI:** `ml/registry/30D_SEVERE_DETERIORATION/v1.0.0/model.joblib`
- **Split Sizes:** Train = 1,100 rows (168 patients), Val = 335 rows, Holdout Test = 397 rows (57 patients), Patient Overlap = 0
- **Holdout Test Performance (Calibrated Champion):**
  - **AUROC:** `0.7183` | **AUPRC:** `0.0587` (reflecting 2.77% positive prevalence in Synthea holdout)
  - **Brier Score:** `0.0285` | **ECE:** `0.0181`
- **Un-calibrated Holdout Comparison Across Candidate & Clinical Baselines:**
  - `logistic_regression_baseline`: AUROC `0.6149`, Brier `0.1730`
  - `regularized_logistic_l2`: AUROC `0.6401`, Brier `0.1796`
  - `random_forest`: AUROC `0.6866`, Brier `0.0718`
  - `xgboost`: AUROC `0.6649`, Brier `0.0545`
  - `lace_index_benchmark`: AUROC `0.5457`, Brier `0.2742`
  - `hospital_score_benchmark`: AUROC `0.4912`, Brier `0.2513`
- **Calibration Note:** Due to low positive base rate (2.77%), default probability operating threshold `0.45` yields high specificity (`1.0`) and `0.0` flagged alerts in holdout; recalibration and site-specific threshold tuning are mandatory before prospective real-EHR deployment.

---

## 5. Additional Phase 5 Operational Modules & UI Surface Integrations

- **Proactive Care-Gap Engine (`backend/app/intelligence/care_gaps/care_gap_service.py`):** Detects overdue `PendingResultFollowUp` diagnostics, missing 14–21d post-acute inpatient follow-up appointments, and >180d chronic surveillance gaps; surfaces in `/api/v1/predictive-intelligence/care-gaps`, Nurse Navigator Tab 7, and Patient Journey (`/my-journey`).
- **Departmental Capacity & ELOS/ALOS Forecasting (`backend/app/intelligence/capacity/forecast_service.py`):** Forecasts 24h / 48h / 7-day departmental occupancy surges and patient-level ELOS vs ALOS discharge bottlenecks via `/api/v1/predictive-intelligence/capacity-forecast`.
- **Governed Rollback & Clinical UI Embedding:** Supports one-click `REVOKED` rollback with `PRIOR_APPROVED_VERSION` or `RULE_BASED_LACE_BENCHMARK_FALLBACK` (`POST /api/v1/predictive-intelligence/models/versions/{id}/rollback`), Sentinel Command Centre Tab 7 (`Predictive Risk & Care Gaps`), and inline `PatientRiskInsightCard` SHAP breakdown on Patient Detail charts (`/patients/:id`).
