# MediVora AI — Phase 5 Requirement Traceability Matrix
## Predictive & Proactive Care Intelligence

**Document Version:** `v1.10.0-gate1-final-sql-hardening`  
**Identity:** `PHASE 5 — PREDICTIVE & PROACTIVE CARE INTELLIGENCE`  
**Status:** **ACTIVE REQUIREMENT LEDGER — TASK 1A BASELINE**  
**Auditor / Agent:** Antigravity Autonomous Agent (Google DeepMind)  
**Baseline Preservation:** All Phase 4 requirements (Sections 1–9) remain 100% accepted and frozen. Baseline Synthea cohort (1,000 synthetic patients, 18,744 encounters, 472 prescriptions) remains 100% intact.  

---

## 1. Requirement Traceability Framework

Every requirement in Phase 5 is tracked through six lifecycle states:
- `SPECIFIED`: Documented in Master Blueprint and Traceability Matrix.
- `DESIGN_APPROVED`: Architectural design, schema, and contracts reviewed and signed off.
- `IN_IMPLEMENTATION`: Code and unit tests currently under active development.
- `VERIFIED_OFFLINE`: Statistical benchmarks, cross-validation, and offline evaluations validated.
- `TEST_VERIFIED`: Integration tests, API tests, and Playwright browser journeys passed.
- `ACCEPTED`: Formally reviewed and signed off by the user.

---

## 2. Phase 5 Requirement Master Ledger

### 2.1 AI Governance & Model Registry (GOV)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-GOV-01** | **Separation of Feature Store from Registry** | Feature Store produces point-in-time feature snapshots; Model Registry independently manages model artifacts, metadata, and approval states. | `app/intelligence/features/`, `app/intelligence/registry/` | `tests/intelligence/test_feature_registry_separation.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-02** | **Model Registry Schema & Tenant Isolation** | Persist models and versions with composite tenant keys `(organization_id, id)` and `(organization_id, model_id)`. Includes `created_by_user_id` FK, 40-char commit hash, environment spec JSONB, dataset URI/SHA-256 with regex hex checks, and trigger `trg_protect_approved_model_version` locking metadata upon approval. | `ml_models`, `ml_model_versions` | `tests/intelligence/test_model_registry_crud.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-03** | **Dual-Signature Model Approval Ledger** | Append-only event ledger (`ml_model_approvals`) protected by triggers `trg_ml_model_approvals_immutable` and `trg_ml_model_approvals_validate_actor` (pre-insert event-to-current-state compatibility, stage-specific rejection authority with NULL-safe IS DISTINCT FROM checks (ADMIN in TECHNICAL_REVIEW, DOCTOR in CLINICAL_REVIEW, actor_role NOT NULL), duplicate approval event prevention, anti-self-approval, authoritative `users.role` verification with `FOR SHARE` lock, clock timestamp). Check constraint `ck_ml_approvals_event_decision_pair` strictly binds `(event_type, review_decision, actor_role)` tuples, eliminating ambiguous `FULL_APPROVAL` and `SYSTEM` roles. `UPDATE/DELETE/TRUNCATE` revoked from app role; `ON DELETE RESTRICT` foreign key preserves evidence. Enforces database-computed sequence (`FOR UPDATE` per model), valid technical approval (`ADMIN`) before clinical review (`DOCTOR`), monotonic sequencing (`v_clin_seq > v_tech_seq`), invalidation checks upon rejection/revocation, automated actor attribution policy deferring autonomous service actions, and automatic lifecycle state transitions on all events (SUBMITTED_FOR_REVIEW -> TECHNICAL_REVIEW, TECHNICAL_APPROVAL -> CLINICAL_REVIEW, CLINICAL_APPROVAL -> APPROVED, SUPERSEDED -> DEPRECATED, REVOKED -> RETIRED, REJECTED -> REJECTED) via `trg_handle_approval_lifecycle_events`. | `ml_model_approvals`, `app/intelligence/registry/governance.py` | `tests/intelligence/test_dual_approval_gate.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-04** | **Model Lineage & Provenance Tracking** | Every registered model version explicitly records training dataset summary, date range, feature set version, 40-char code commit hash, and 64-char dataset SHA-256 with regex hex validation. | `ml_model_versions` | `tests/intelligence/test_model_lineage.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-05** | **Lifecycle State Machine Enforcement** | Enforce unified transitions: `DRAFT` $\to$ `EVALUATED` $\to$ `CANDIDATE` $\to$ `TECHNICAL_REVIEW` $\to$ `CLINICAL_REVIEW` $\to$ `APPROVED` $\to$ `DEPRECATED` $\to$ `RETIRED` (plus `REJECTED`). Direct jumps blocked; approved/deprecated/retired models have all 16 metadata/provenance fields locked via null-safe `IS DISTINCT FROM` comparisons (`trg_ml_model_versions_lifecycle_guard`). | `app/intelligence/registry/state_machine.py` | `tests/intelligence/test_model_lifecycle_transitions.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-06** | **Immutable Prediction Logging & Feature Snapshots** | Every inference generates an immutable log (`trg_ml_prediction_logs_immutable`) persisting four temporal timestamps ($t_{\text{avail}} \le t_{\text{index}} \le t_{\text{extract}} \le t_{\text{infer}}$), RFC 8785 canonical JSON digest, AES-256-GCM envelope validation with strict string typing and extra key subtraction (`ck_ml_predictions_snapshot_envelope`), status consistency (`ck_ml_predictions_status_consistency`), and engine-level inference row locking (`SELECT ... FOR SHARE` in `trg_ml_prediction_logs_validate_model`) to prevent concurrent retirement race conditions. | `ml_prediction_logs` | `tests/intelligence/test_prediction_audit_logging.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-07** | **Segregation of Multi-Event Review from Ground Truth** | Multi-event clinician review history in `clinical_prediction_reviews` with composite tenant FK `(organization_id, prediction_id)` is protected by trigger `trg_prevent_review_mutation` and privilege revocation, strictly segregated from objective clinical outcomes. | `clinical_prediction_reviews`, `ml_ground_truth_outcomes` | `tests/intelligence/test_review_outcome_segregation.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-08** | **Non-Arbitrary Risk Tier Governance** | Risk scores presented initially as continuous calibrated probabilities; risk tiers derived from documented Decision Curve Analysis (DCA). | `app/intelligence/models/calibration.py` | `tests/intelligence/test_risk_tier_calibration.py` | `DESIGN_APPROVED` |
| **REQ-P5-GOV-09** | **Objective Ground-Truth State Consistency** | Dedicated `ml_ground_truth_outcomes` table with `ON DELETE SET NULL (prediction_id)`, component flags (`component_mortality`, `component_icu_admission`), and check constraints `ck_ml_outcomes_state_consistency` and `ck_ml_outcomes_component_consistency`. | `ml_ground_truth_outcomes` | `tests/intelligence/test_ground_truth_outcomes.py` | `DESIGN_APPROVED` |

---

### 2.2 Data Integrity, Temporal Boundaries & Licensing (DATA)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-DATA-01** | **Zero Lookahead Data Leakage** | Feature extractor evaluates observations strictly prior to or at index timestamp: $t_{\text{observation}} \le t_{\text{index}}$. Future events blocked. | `app/intelligence/features/extractor.py` | `tests/intelligence/test_zero_lookahead_temporal_boundary.py` | `DESIGN_APPROVED` |
| **REQ-P5-DATA-02** | **Point-in-Time Feature Contracts** | Strongly typed declarative feature definitions with explicit aggregation windows (e.g. 24h, 48h, 7d, 365d) and clinical rationale. | `app/intelligence/features/contracts.py` | `tests/intelligence/test_feature_contracts.py` | `DESIGN_APPROVED` |
| **REQ-P5-DATA-03** | **Synthea Cohort Preservation** | Preserved Synthea baseline (1,000 synthetic patients, 18,744 encounters, 472 prescriptions) remains 100% intact and read-only. | `medivora_db` | `scripts/check_cohort.py` | `DESIGN_APPROVED` |
| **REQ-P5-DATA-04** | **Public Clinical Dataset Licensing** | External research datasets (e.g. MIMIC-IV / PhysioNet) require documented DUA, CITI training verification, and offline isolation. | `docs/architecture/DATASET_LICENSING_AUDIT.md` | Verification Audit Report | `SPECIFIED` |
| **REQ-P5-DATA-05** | **Explicit Outcome Ascertainment Rules** | Unplanned 30-day readmission and clinical deterioration outcomes defined with explicit exclusions (elective admissions, in-hospital mortality). | `app/intelligence/features/outcomes.py` | `tests/intelligence/test_outcome_ascertainment.py` | `DESIGN_APPROVED` |
| **REQ-P5-DATA-06** | **Censoring & Competing Risks Handling** | In-hospital deaths and inter-hospital transfers are formally censored at event time; loss to follow-up handled via survival analysis framing. | `app/intelligence/features/censoring.py` | `tests/intelligence/test_censoring_logic.py` | `DESIGN_APPROVED` |

---

### 2.3 Offline Evaluation & Statistical Benchmarking (EVAL)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-EVAL-01** | **Temporal Train/Val/Test Splitting** | Enforce chronological splitting by encounter discharge date (e.g. earliest 70% train, next 15% validation, latest 15% test). | `app/intelligence/evaluation/splitter.py` | `tests/intelligence/test_temporal_splitter.py` | `DESIGN_APPROVED` |
| **REQ-P5-EVAL-02** | **Precision-Recall AUC (PR-AUC) Metric** | Compute PR-AUC as the primary discrimination metric to account for low event-rate clinical class imbalance ($8\% - 15\%$). | `app/intelligence/evaluation/metrics.py` | `tests/intelligence/test_evaluation_metrics.py` | `DESIGN_APPROVED` |
| **REQ-P5-EVAL-03** | **Calibration & Brier Score Evaluation** | Evaluate Brier score and Expected Calibration Error (ECE) across 10 prediction deciles; apply Platt Scaling or Isotonic Regression. | `app/intelligence/evaluation/calibration.py` | `tests/intelligence/test_model_calibration.py` | `DESIGN_APPROVED` |
| **REQ-P5-EVAL-04** | **Standard Clinical Scoring Baselines & Standardization** | Benchmark candidate models against standard LACE Index and HOSPITAL score baselines strictly on datasets natively supporting required fields; record unsupported comparisons as NOT_EVALUABLE (no manufactured values); enforce strict cohort and 30-day prediction horizon standardization. | `app/intelligence/evaluation/baselines.py` | `tests/intelligence/test_clinical_baselines.py` | `DESIGN_APPROVED` |
| **REQ-P5-EVAL-05** | **Subgroup & Bias Fairness Auditing** | Evaluate discrimination and calibration parity across age bands, biological sex, and primary clinical diagnostic categories. | `app/intelligence/evaluation/fairness.py` | `tests/intelligence/test_subgroup_fairness.py` | `SPECIFIED` |
| **REQ-P5-EVAL-06** | **Model Evaluation Reproducibility** | Automated evaluation runner produces deterministic metrics JSON and serialized ROC/PR curve plots with random seed preservation. | `app/intelligence/evaluation/runner.py` | `tests/intelligence/test_eval_reproducibility.py` | `SPECIFIED` |

---

### 2.4 Predictive Clinical Risk Intelligence Pilot (RISK - Task 1B)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-RISK-01** | **30-Day Readmission Risk Pilot** | Gradient-boosted decision tree predicting probability of unplanned 30-day acute inpatient readmission post-discharge. UCI Diabetes designated as a proxy tabular benchmark only. | `app/intelligence/models/readmission.py` | `tests/intelligence/test_readmission_model.py` | `SPECIFIED` |
| **REQ-P5-RISK-02** | **30-Day Severe Deterioration Risk Head** | Independent predictive head evaluating 30-day severe acute deterioration (composite of post-discharge mortality or direct ICU readmission). Five clinical conditions documented; separate component metrics reported; Care Companion symptom heuristic ($\ge 8.0$) strictly excluded from supervised ground truth. | `app/intelligence/models/deterioration.py` | `tests/intelligence/test_deterioration_model.py` | `DESIGN_APPROVED` |
| **REQ-P5-RISK-03** | **Dual Independent Endpoints Output** | API returns separate readmission probability and deterioration probability rather than an ambiguous combined score. | `app/intelligence/models/service.py` | `tests/intelligence/test_dual_endpoint_output.py` | `DESIGN_APPROVED` |
| **REQ-P5-RISK-04** | **TreeSHAP Risk Factor Decomposition** | Computes patient-level SHAP values identifying top 3 risk-increasing and risk-mitigating clinical factors. | `app/intelligence/explainability/shap.py` | `tests/intelligence/test_shap_decomposition.py` | `SPECIFIED` |
| **REQ-P5-RISK-05** | **Fail-Visible Missingness Guard** | Calculates `feature_completeness_score`; returns `INSUFFICIENT_DATA` if $< 0.70$ or critical vitals absent. No masked imputation. | `app/intelligence/models/guard.py` | `tests/intelligence/test_fail_visible_missingness.py` | `DESIGN_APPROVED` |
| **REQ-P5-RISK-06** | **Clinical Chart Risk Insights Card** | UI component displaying calibrated probability, population percentile, experimental banner, and interactive SHAP waterfall. | `frontend/src/components/intelligence/` | Playwright E2E Test Suite | `SPECIFIED` |
| **REQ-P5-RISK-07** | **Sentinel Tab 7 Predictive Work Queue** | Embedded list in Sentinel Command Centre prioritizing high-risk post-discharge patients with assigned nurse navigator triage. | `frontend/src/pages/sentinel/` | Playwright E2E Test Suite | `SPECIFIED` |
| **REQ-P5-RISK-08** | **Audited Alert Review Disposition** | Clinician records disposition (`AGREED_HIGH_RISK`, `DISMISSED_FALSE_POSITIVE`, `UNDER_MONITORING`) with mandatory rationale ($\ge 10$ chars). | `app/intelligence/api/review.py` | `tests/intelligence/test_review_disposition_audit.py` | `SPECIFIED` |

---

### 2.5 Proactive Care-Gap Intelligence (GAP - Task 2)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-GAP-01** | **Overdue Diagnostic Follow-Up Rules** | Identifies post-discharge lab/radiology results released without documented physician acknowledgment or disposition within 48h. | `app/intelligence/care_gaps/diagnostics.py` | `tests/intelligence/test_overdue_diagnostic_gaps.py` | `SPECIFIED` |
| **REQ-P5-GAP-02** | **Missed Post-Acute Appointment Detection** | Flags discharge instructions recommending specialist or primary care follow-up lacking a scheduled appointment within window. | `app/intelligence/care_gaps/appointments.py` | `tests/intelligence/test_missed_appointment_gaps.py` | `SPECIFIED` |
| **REQ-P5-GAP-03** | **Chronic Care Maintenance Gaps** | Detects chronic condition gaps (e.g. diabetic patient without HbA1c in 6m) against clinical guidelines. | `app/intelligence/care_gaps/chronic.py` | `tests/intelligence/test_chronic_care_gaps.py` | `SPECIFIED` |
| **REQ-P5-GAP-04** | **Nurse Navigator Actionable Worklist** | Collects care gaps into an actionable worklist with one-click outreach and resolution logging. | `frontend/src/pages/sentinel/` | Playwright E2E Test Suite | `SPECIFIED` |

---

### 2.6 Hospital Capacity & Demand Forecasting (CAP - Task 3)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-CAP-01** | **24h/48h/7d Bed Census Forecasting** | Time-series forecasting predicting inpatient bed occupancy across Medical, Surgical, and ICU departments. | `app/intelligence/forecasting/census.py` | `tests/intelligence/test_census_forecasting.py` | `SPECIFIED` |
| **REQ-P5-CAP-02** | **Discharge Bottleneck & ELOS Prediction** | Estimates Expected Length of Stay (ELOS) vs Actual Length of Stay (ALOS); flags complex post-acute placement barriers. | `app/intelligence/forecasting/discharge.py` | `tests/intelligence/test_discharge_bottlenecks.py` | `SPECIFIED` |
| **REQ-P5-CAP-03** | **Boarding Pressure Early Warning** | Predicts ED-to-inpatient boarding delays based on downstream bed availability and projected turnover. | `app/intelligence/forecasting/boarding.py` | `tests/intelligence/test_boarding_pressure.py` | `SPECIFIED` |
| **REQ-P5-CAP-04** | **Capacity Matrix Predictive Overlay** | Visualizes projected occupancy curves and bottleneck warnings directly on the Sentinel Capacity Matrix view. | `frontend/src/pages/sentinel/` | Playwright E2E Test Suite | `SPECIFIED` |

---

### 2.7 Explainability, Observability & Drift (OBS - Task 4)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-OBS-01** | **Population Stability Index (PSI) Tracking** | Computes PSI across continuous and categorical features over rolling 30-day windows; flags PSI $> 0.25$. | `app/intelligence/monitoring/drift.py` | `tests/intelligence/test_psi_drift_monitor.py` | `SPECIFIED` |
| **REQ-P5-OBS-02** | **Prediction Distribution Drift Monitor** | Tracks mean predicted probability and decile shifts over time to identify calibration degradation. | `app/intelligence/monitoring/prediction_drift.py`| `tests/intelligence/test_prediction_drift.py` | `SPECIFIED` |
| **REQ-P5-OBS-03** | **Automated Drift & Degradation Alerts** | Emits high-priority operational alert to Lead ML Engineer and Sentinel command when feature or prediction drift is detected. | `app/intelligence/monitoring/alerts.py` | `tests/intelligence/test_drift_alerting.py` | `SPECIFIED` |
| **REQ-P5-OBS-04** | **Model Rollback & Fallback Protocol** | Allows administrative one-click rollback to prior approved model version or graceful fallback to rule-based LACE score. | `app/intelligence/registry/rollback.py` | `tests/intelligence/test_model_rollback.py` | `SPECIFIED` |

---

### 2.8 Security, RBAC & Multi-Tenant Isolation (SEC)

| Requirement ID | Summary & Clinical Intent | Detailed Architectural Specification | Implementation Location | Target Test Suite | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REQ-P5-SEC-01** | **Multi-Tenant Organization Scoping** | All ML tables (`ml_models`, `ml_prediction_logs`, etc.) enforce `organization_id` foreign keys and composite tenant scoping. | Composite FKs on all tables | `tests/intelligence/test_multitenant_isolation.py` | `DESIGN_APPROVED` |
| **REQ-P5-SEC-02** | **Role-Based API Restrictions** | Model registry modification restricted to `ADMIN`/`ML_ENGINEER`; review queues restricted to `DOCTOR`/`NURSE`; patient/caregiver denied (403). | FastAPI route dependencies | `tests/intelligence/test_intelligence_rbac.py` | `DESIGN_APPROVED` |
| **REQ-P5-SEC-03** | **Zero-PHI in Drift & Evaluation Logs** | Aggregated drift metrics and evaluation logs store feature distributions, PSI, and statistical metrics with zero patient names or IDs. | `ml_drift_metrics` | `tests/intelligence/test_zero_phi_drift_logs.py` | `DESIGN_APPROVED` |
| **REQ-P5-SEC-04** | **Input Snapshot Cryptographic Hashing** | Raw feature vectors used for inference are hashed with SHA-256 (`input_snapshot_digest`) for auditable reproducibility without leaking PHI. | `ml_prediction_logs.input_snapshot_digest` | `tests/intelligence/test_input_snapshot_digest.py` | `DESIGN_APPROVED` |

---

## 3. Task 1A Baseline Status Ledger

| Section | Current Status | Verification Evidence / Location |
| :--- | :---: | :--- |
| **Master Blueprint** | **COMPLETED & APPROVED** | `docs/architecture/MEDIVORA_PHASE5_MASTER_BLUEPRINT.md` |
| **Completion Roadmap** | **COMPLETED & APPROVED** | `docs/architecture/MEDIVORA_PHASE5_COMPLETION_ROADMAP.md` |
| **Requirement Traceability** | **COMPLETED & APPROVED** | `docs/architecture/MEDIVORA_PHASE5_REQUIREMENT_TRACEABILITY.md` |
| **Migration Plan** | **COMPLETED & STAGED** | `docs/architecture/MEDIVORA_PHASE5_TASK1A_DB_MIGRATION_PLAN.md` |
| **Database Migrations** | **STOPPED (ZERO APPLIED)** | `medivora_db` remains strictly at revision `7c5d9e3f2a1b` |
| **Model Training** | **STOPPED (ZERO TRAINED)** | Awaiting formal Gate 1 user approval before Task 1B model training |
