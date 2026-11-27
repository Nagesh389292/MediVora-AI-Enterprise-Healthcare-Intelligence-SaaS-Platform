# MediVora AI — Phase 5 Completion Roadmap
## Predictive & Proactive Care Intelligence

**Document Version:** `v1.10.0-gate1-final-sql-hardening`  
**Identity:** `PHASE 5 — PREDICTIVE & PROACTIVE CARE INTELLIGENCE`  
**Status:** **ACTIVE EXECUTION ROADMAP — TASK 1A DESIGN & GOVERNANCE FOUNDATION**  
**Guiding Mandate:** Zero premature model training; zero unverified clinical validity claims; absolute separation of Feature Store from Model Registry; strict temporal boundaries; 100% preservation of the frozen Phase 4 platform baseline and 1,000-patient Synthea cohort.  

---

## 1. Roadmap Strategy & Phased Execution

Phase 5 introduces advanced predictive machine learning and operational intelligence into MediVora through five strictly sequential, highly bounded tasks. Each task establishes clear technical deliverables, automated test requirements, clinical safety constraints, and an explicit verification gate.

```mermaid
gantt
    title Phase 5 Master Implementation Roadmap
    dateFormat  YYYY-MM-DD
    section Task 1A: Governance Foundation
    Data Contracts & Point-in-Time Features  :done, t1a1, 2026-11-16, 1d
    Model Registry & Evaluation Design      :done, t1a2, 2026-11-16, 1d
    Migration Plan for Model Governance     :done, t1a3, 2026-11-16, 1d
    Feasibility & Dataset Suitability Gate  :crit, active, t1a_gate, 2026-11-16, 1d
    section Task 1B: Clinical Risk Pilot
    Baseline Readmission & Deterioration Model :t1b1, 2026-11-17, 2d
    SHAP Explainability & Uncertainty Guard    :t1b2, after t1b1, 1d
    Clinician Risk Insights & Review Workflow  :t1b3, after t1b2, 1d
    section Task 2: Care-Gap Intelligence
    Care-Gap Definitions & Missing Diagnostic Rules :t2a, after t1b3, 2d
    Proactive Follow-Up Alerting in Sentinel       :t2b, after t2a, 1d
    section Task 3: Capacity Forecasting
    Departmental Bed Occupancy Model               :t3a, after t2b, 2d
    Discharge Demand & Boarding Pressure Engine    :t3b, after t3a, 1d
    section Task 4: Explainability & Drift Observability
    PSI Feature Drift & Calibration Tracking       :t4a, after t3b, 2d
    Model Retrain Trigger & Audit Logging          :t4b, after t4a, 1d
    section Task 5: Command Centre & Multi-Role Hardening
    Sentinel Tab 7 Predictive Work Queue UI        :t5a, after t4b, 2d
    Doctor Chart Risk Insights Card                :t5b, after t5a, 1d
    Multi-Role Playwright Suite & Operational Runbook :t5c, after t5b, 2d
```

---

## 2. Ordered Implementation Tasks & Detailed Scope

### Task 1: AI Governance Foundation & Predictive Clinical Risk Pilot

#### Subtask 1A: AI Governance, Feature Store & Evaluation Foundation (CURRENT STEP)
- **Objective:** Establish the data contracts, point-in-time feature extraction pipeline, Model Registry schema, and offline evaluation harness without modifying frozen Phase 4 deliverables or training premature models.
- **Deliverables:**
  1. `MEDIVORA_PHASE5_MASTER_BLUEPRINT.md`: Comprehensive system architecture and clinical outcome definitions.
  2. `MEDIVORA_PHASE5_COMPLETION_ROADMAP.md`: Phased execution plan with strict sequential gates.
  3. `MEDIVORA_PHASE5_REQUIREMENT_TRACEABILITY.md`: End-to-end requirement traceability ledger.
  4. `MEDIVORA_PHASE5_TASK1A_DB_MIGRATION_PLAN.md`: Staged Alembic migration plan (`v1.10.0-gate1-final-sql-hardening`) for the complete eight-table model governance schema (`ml_models`, `ml_model_versions`, `ml_model_approvals`, `ml_feature_definitions`, `ml_prediction_logs`, `clinical_prediction_reviews`, `ml_ground_truth_outcomes`, `ml_drift_metrics`) with composite tenant keys, database-controlled per-model approval sequencing, pre-insert event-to-current-state compatibility, stage-specific rejection authority with NULL-safe IS DISTINCT FROM checks (ADMIN in TECHNICAL_REVIEW, DOCTOR in CLINICAL_REVIEW, actor_role NOT NULL), automatic state transitions on approval events (TECHNICAL_APPROVAL -> CLINICAL_REVIEW, CLINICAL_APPROVAL -> APPROVED), strict retirement exclusivity (`REVOKED` required; `SUPERSEDED` deprecates only), automated actor attribution policy deferring autonomous service actions, triad-bound event semantics (`ck_ml_approvals_event_decision_pair`), duplicate event prevention, grounded RBAC role verification (`ADMIN`/`DOCTOR`) with `FOR SHARE` locking, null-safe immutability (`IS DISTINCT FROM`), `ON DELETE RESTRICT` foreign key retention, and strict feature snapshot storage.
  5. Feature Contract Specifications: Definition of temporal feature extraction interfaces (`t <= t_index`) enforcing zero lookahead data leakage.
- **Verification Gate (Stop Point):**
  - Architecture documents approved by user.
  - Zero database migrations applied to `medivora_db` until migration plan is reviewed.
  - Formal Data Feasibility & Outcome Definition review completed.

#### Subtask 1B: Predictive Clinical Risk Pilot (Readmission & Deterioration)
- **Objective:** Implement and evaluate the first complete predictive use case: 30-Day Post-Discharge Deterioration and Readmission Risk.
- **Deliverables:**
  1. Offline Training & Evaluation Harness: Implements temporal cross-validation, PR-AUC, ROC-AUC, Brier score, and Expected Calibration Error (ECE).
  2. Baseline Model Implementations: Logistic regression baseline, LACE/HOSPITAL clinical benchmarks, and LightGBM/XGBoost candidate models trained on benchmark research datasets.
  3. Explainability Engine: TreeSHAP / KernelSHAP patient-level risk factor decomposition with plain-language clinician explanations.
  4. Uncertainty & Completeness Guard: Fail-visible handling calculating feature completeness and emitting `INSUFFICIENT_DATA` on sparse or stale inputs.
  5. Clinician Review Queue & Card: Patient chart risk card and Sentinel review queue with audited disposition logging (`AGREED_HIGH_RISK`, `DISMISSED_FALSE_POSITIVE`, `UNDER_MONITORING`).

---

### Task 2: Proactive Care-Gap Intelligence

- **Objective:** Anticipate and detect continuity failures, overdue investigations, and incomplete post-discharge clinical recommendations.
- **Deliverables:**
  1. Rule & ML Hybrid Care-Gap Detection Engine:
     - Overdue diagnostic follow-up orders (e.g. pending lab results released after discharge without physician disposition).
     - Missed post-acute appointments (e.g. ambulatory follow-up not scheduled within recommended post-discharge window).
     - Chronic disease care gaps (e.g. diabetic patient without HbA1c measurement within 6 months, heart failure patient without follow-up echo).
  2. Patient Continuity Timeline Integration: Surface open care gaps directly on the clinician's Longitudinal Patient Journey view.
  3. Automated Navigator Queue: Route priority care gaps to Nurse Navigators with documented contact and resolution workflows.

---

### Task 3: Hospital Capacity & Demand Forecasting

- **Objective:** Forecast bed demand, discharge bottlenecks, and resource constraints across hospital clinical departments.
- **Deliverables:**
  1. Inpatient Bed Occupancy Forecasting Service:
     - Time-series and queueing models forecasting department-level census over 24-hour, 48-hour, and 7-day windows.
     - Predicts impending surge in Medical, Surgical, and Intensive Care beds.
  2. Discharge Bottleneck Predictor:
     - Estimates individual patient Expected Length of Stay (ELOS) vs Actual Length of Stay (ALOS).
     - Flags complex post-acute placement barriers (skilled nursing facility delays, DME requirements) 48 hours prior to target discharge.
  3. Sentinel Capacity Matrix Forecast View: Integrates 48-hour projected occupancy into the Sentinel Hospital Operations dashboard.

---

### Task 4: Explainable AI & Model Observability

- **Objective:** Provide continuous model monitoring, data drift tracking, and automated degradation safeguards.
- **Deliverables:**
  1. Population Stability Index (PSI) & Feature Drift Monitor:
     - Periodically evaluates distribution shifts in continuous and categorical features.
     - Alerts operators when PSI exceeds $0.25$ (significant distributional shift requiring retraining).
  2. Prediction & Calibration Drift Tracking:
     - Monitors rolling Brier score and decile calibration against independently verified ground-truth clinical outcomes.
  3. Fail-Visible Model Degradation Alerts:
     - Prominently warns clinicians if an active model version experiences feature drift or degraded calibration.
  4. Model Retirement & Rollback Workflow:
     - One-click rollback to prior approved model version or fallback to rule-based LACE benchmark.

---

### Task 5: Unified Command Centre & Multi-Role Hardening

- **Objective:** Integrate all Phase 5 intelligence streams into an intuitive, accountable multi-role command centre; perform comprehensive E2E verification, accessibility checks, and operational runbook authoring.
- **Deliverables:**
  1. Sentinel Operations Command Centre — Tab 7 ("Predictive Risk & Care Gaps"):
     - Unified view of high-risk inpatients, impending readmission candidates, and critical care gaps.
  2. Doctor Patient Chart Predictive Insights Card:
     - Interactive SHAP waterfall chart and risk factor breakdown embedded in patient longitudinal chart.
  3. Comprehensive Master Playwright E2E Suite:
     - Multi-role browser journey testing Doctor review, Nurse triage, Sentinel capacity monitoring, and patient privacy boundaries.
  4. Accessibility Audit & Documentation:
     - Documented code-level and browser checks for color contrast, keyboard navigation, focus management, and screen-reader semantics.
  5. Production Operations Runbook Update:
     - Updating `docs/operations/CARE_COMPANION_DEPLOYMENT_AND_RECOVERY_RUNBOOK.md` with Model Registry backup, model retraining pipelines, and drift remediation procedures.

---

## 3. Formal Governance Gates & Sequential Stop Points

```mermaid
flowchart TD
    G1["Gate 1: Task 1A Architecture & Feasibility Gate (CURRENT)"] -->|User Sign-Off| T1B["Task 1B: Clinical Risk Pilot Implementation"]
    T1B --> G2["Gate 2: Task 1 End-to-End Pilot Acceptance Gate"]
    G2 -->|User Sign-Off| T2["Task 2: Proactive Care-Gap Intelligence"]
    T2 --> G3["Gate 3: Task 2 Acceptance Gate"]
    G3 -->|User Sign-Off| T3["Task 3: Hospital Capacity Forecasting"]
    T3 --> G4["Gate 4: Task 3 Acceptance Gate"]
    G4 -->|User Sign-Off| T4["Task 4: Explainability & Drift Observability"]
    T4 --> G5["Gate 5: Task 4 Acceptance Gate"]
    G5 -->|User Sign-Off| T5["Task 5: Command Centre & Final Hardening"]
    T5 --> G6["Gate 6: Phase 5 Final Programme Acceptance"]

    classDef stop fill:#be123c,stroke:#881337,color:#ffffff,stroke-width:2px;
    classDef pass fill:#0284c7,stroke:#0369a1,color:#ffffff,stroke-width:2px;
    class G1 stop;
    class G2,G3,G4,G5,G6 pass;
```

1. **Gate 1 (Task 1A Feasibility Gate — STOP POINT):**
   - Condition: Master Blueprint, Roadmap, Traceability Matrix, and Migration Plan documented and approved. Dataset licensing, outcome definitions, and temporal boundary rules verified. Zero code training or database mutations permitted until Gate 1 sign-off.
2. **Gate 2 (Task 1 Acceptance Gate):**
   - Condition: 30-Day Readmission & Deterioration pilot models achieve validated benchmark superiority over LACE/HOSPITAL scores; SHAP explainability verified; uncertainty guard verified; clinician review queue passing all integration tests.
3. **Gate 3 (Task 2 Acceptance Gate):**
   - Condition: Care-gap detection rules active; zero false-positive notification flooding; navigator escalation workflow tested.
4. **Gate 4 (Task 3 Acceptance Gate):**
   - Condition: Bed occupancy forecast validated against historical census; ELOS bottleneck predictions accurate within $\pm 24\text{ hours}$.
5. **Gate 5 (Task 4 Acceptance Gate):**
   - Condition: Drift monitoring pipelines active; PSI calculations tested; model lifecycle transitions auditable.
6. **Gate 6 (Task 5 Final Sign-Off):**
   - Condition: All 5 tasks accepted; master Playwright test suite passed; full backend regression passed; Synthea baseline intact; production runbook updated.

---

## 4. Definition of Done (DoD) for Complete Phase 5 Sign-Off

A predictive capability or task within Phase 5 is officially **DONE** if and only if all eight criteria are satisfied:
1. **Documented Specification:** Formally recorded in Master Blueprint and Traceability Matrix.
2. **Separately Governed Subsystem:** Fully encapsulated under `app/intelligence/` with read-only access to core EHR tables.
3. **Deterministic Feature Pipeline:** Point-in-time extraction strictly eliminates lookahead data leakage ($t \le t_{\text{index}}$).
4. **Governed Model Registry:** Model metadata, artifact SHA-256 hash, hyperparameters, training lineage, and dual-signature approvals persisted in database.
5. **Demonstrated Statistical Benchmark:** Candidate models demonstrate measurable discrimination (ROC-AUC, PR-AUC) and calibration superiority over standard clinical baselines (LACE Index, HOSPITAL score).
6. **Transparent Explainability & Fail-Visible Uncertainty:** SHAP waterfall explanations generated for individual predictions; `INSUFFICIENT_DATA` emitted on incomplete observations.
7. **Clinical Review Workflow & Auditability:** Clinicians can review, accept, or dismiss predictions with mandatory documented rationale without polluting true clinical outcome labels.
8. **Test & Cohort Verification:** 100% automated pytest and Playwright tests pass; baseline 1,000 Synthea cohort remains 100% intact.
