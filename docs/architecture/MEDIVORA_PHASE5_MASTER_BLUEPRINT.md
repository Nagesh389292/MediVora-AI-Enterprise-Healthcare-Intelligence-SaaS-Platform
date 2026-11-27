# MediVora AI — Phase 5 Master Architecture Blueprint
## Predictive & Proactive Care Intelligence

**Document Version:** `v1.10.0-gate1-final-sql-hardening`  
**Identity:** `PHASE 5 — PREDICTIVE & PROACTIVE CARE INTELLIGENCE`  
**Status:** **ACTIVE MASTER BLUEPRINT — TASK 1A ARCHITECTURAL FOUNDATION**  
**Foundation:** PostgreSQL 17.4 (`TIMESTAMPTZ`, Alembic revision `7c5d9e3f2a1b`, 54 tables); FastAPI `/api/v1` backend (`138/138` passing automated test suite: 57 Core Regression + 81 Phase 4); React 18 + TypeScript + Vite frontend (`27/27` Playwright E2E tests passing); Phase 4 deliverables 100% frozen.  
**Baseline Cohort Preservation:** Exactly 1,000 synthetic Synthea patients, 18,744 encounters, 472 prescriptions intact (with 1 isolated fixture patient `p-gov-78291b`).  

---

## 1. Executive Summary & Programme Mission

### 1.1 Core Mission
MediVora Phase 4 successfully closed the operational loop between hospital discharge and recovery at home through structured clinician instruction authoring, deterministic multilingual translation, patient self-service teach-back, caregiver proxy dose assistance, and Sentinel clinical escalation triage.

**Phase 5 evolves MediVora from a reactive, connected care platform into an anticipatory, proactive care intelligence system.** The core mission of Phase 5 is to empower clinical and operational teams to identify emerging clinical deterioration, anticipate post-discharge readmission risks, detect gaps in care continuity, and forecast hospital capacity bottlenecks before adverse outcomes occur.

### 1.2 Core Architectural Principles
1. **Clinical Decision Support Only (Non-Autonomous):** AI and machine learning models in MediVora are strictly clinical decision support (CDS) aids. They never diagnose, prescribe, alter physician orders, modify medications, or execute autonomous clinical interventions. Licensed clinicians retain ultimate and exclusive decision-making authority.
2. **Modular Monolith with Separately Governed Intelligence Subsystem:** Phase 5 introduces a modular, decoupled subsystem under `app/intelligence/`. Existing Phase 1–4 database tables, clinical models, and operational workflows are treated as **read-only inputs**.
3. **Decoupled Feature Store & Model Registry:** Feature extraction and dataset production are strictly decoupled from Model Registry lifecycle management. Feature pipelines produce immutable, point-in-time feature snapshots; the Model Registry independently governs model artifacts, versioning, lineage, evaluation metrics, and approval states.
4. **Zero Lookahead Bias & Strict Temporal Integrity:** Every feature and prediction is strictly anchored to an explicit index timestamp ($t_{\text{index}}$). No data recorded after $t_{\text{index}}$ may enter the feature vector for training or inference ($t_{\text{event}} \le t_{\text{index}}$).
5. **Fail-Visible Uncertainty & No Manufactured Confidence:** When clinical data is absent, stale, or contradictory, the system must fail visibly. It reports `INSUFFICIENT_DATA` and highlights missing features rather than imputing artificial values or manufacturing false confidence.
6. **Separation of Clinician Review from Ground-Truth Outcomes:** A clinician accepting or dismissing an alert in the workflow is documented for audit and workflow tracking, but is **strictly segregated** from true clinical outcome ascertainment. Ground-truth outcomes for model training and drift evaluation must be established from verified, independent longitudinal clinical records.
7. **Transparent Governance & Non-Arbitrary Risk Tiers:** Risk scores must expose their model version, lineage, timestamp, percentile calibration, and local SHAP feature attributions. Numerical risk tiers (`LOW`, `MODERATE`, `HIGH`, `CRITICAL`) must be derived from documented, validated statistical cutoffs and presented as experimental decision support until approved by clinical governance.

---

## 2. Complete Phase 5 Functional Scope & Architecture

Phase 5 introduces six interconnected layers within the `app/intelligence/` subsystem:

```mermaid
flowchart TD
    subgraph DataPlane ["1. Core Platform Data Layer (Read-Only)"]
        Synthea["Synthea EHR Baseline (1,000 Cohort)"]
        EHR["Encounters, Vitals, Labs, SOAP Notes"]
        CarePlan["Phase 4 Instructions, Reminders, Check-ins"]
    end

    subgraph FeaturePlane ["2. Point-in-Time Feature Store (app/intelligence/features/)"]
        Extractor["Point-in-Time Feature Extractor<br/>(t <= t_index)"]
        DataContracts["Validated Feature Contracts & Types"]
        FeatureSnapshots["Immutable Feature Snapshots<br/>(SHA-256 Digest)"]
    end

    subgraph RegistryPlane ["3. Model Registry & Governance (app/intelligence/registry/)"]
        ModelCatalog["Model Catalog (ml_models)"]
        VersionLineage["Model Versions & Artifacts (ml_model_versions)"]
        DualApproval["Dual-Signature Approval Gate<br/>(ML Engineer + Clinical Lead)"]
    end

    subgraph InferencePlane ["4. Predictive Inference & Explainability (app/intelligence/models/)"]
        ReadmissionModel["30-Day Readmission & Deterioration Pilot"]
        ShapEngine["Explainability Engine<br/>(TreeSHAP / KernelSHAP)"]
        UncertaintyGuard["Data Completeness & Uncertainty Guard"]
    end

    subgraph MonitoringPlane ["5. Drift & Observability (app/intelligence/monitoring/)"]
        FeatureDrift["Feature Drift & PSI Monitor"]
        CalibrationMonitor["Prediction Drift & Calibration Monitor"]
        GroundTruthEvaluator["Independent Outcome Ascertainment Engine"]
    end

    subgraph ReviewPlane ["6. Clinical & Operational Workflow Integration (app/intelligence/workflows/)"]
        SentinelQueue["Sentinel Command Centre Tab 7<br/>(Predictive Triage Work Queue)"]
        DoctorChart["Patient Chart Risk Insights Card<br/>(Interactive SHAP Waterfall)"]
        ReviewAudit["Audited Review Disposition<br/>(Accept, Dismiss, Notes)"]
    end

    DataPlane --> Extractor
    Extractor --> DataContracts --> FeatureSnapshots
    FeatureSnapshots --> ReadmissionModel
    ModelCatalog --> VersionLineage --> DualApproval
    DualApproval -.->|Approved Weights| ReadmissionModel
    ReadmissionModel --> ShapEngine
    ReadmissionModel --> UncertaintyGuard
    ShapEngine & UncertaintyGuard --> SentinelQueue & DoctorChart
    SentinelQueue & DoctorChart --> ReviewAudit
    FeatureSnapshots -.-> FeatureDrift
    ReadmissionModel -.-> CalibrationMonitor
    DataPlane -.->|Follow-up Events| GroundTruthEvaluator
    GroundTruthEvaluator -.-> CalibrationMonitor
```

---

## 3. Decoupled Feature Store & Model Registry Architecture

### 3.1 Feature Store Architecture (`app/intelligence/features/`)
The Feature Store serves as the deterministic, reproducible data preparation engine. It operates independently of any specific machine learning algorithm or model version:
- **`FeatureDefinition`:** Declarative metadata specifying feature name, clinical domain (`DEMOGRAPHICS`, `VITALS`, `LABS`, `ENCOUNTER_HISTORY`, `CARE_COMPANION`), raw SQL/ORM query logic, aggregation window (e.g. 24h, 48h, 7d, 365d), value type (`FLOAT`, `INTEGER`, `CATEGORICAL`), default/missingness policy, and clinical interpretation.
- **`PointInTimeExtractor`:** Enforces strict temporal boundary evaluation. Given a `patient_id`, `encounter_id`, and `index_timestamp` ($t_{\text{index}}$), it computes features using only records with $\text{created\_at} \le t_{\text{index}}$.
- **`PatientFeatureSnapshot`:** An immutable, structured dictionary of extracted features tied to $( \text{patient\_id}, \text{encounter\_id}, t_{\text{index}} )$, accompanied by a calculated `features_sha256` digest and a `completeness_score` ($0.0 \to 1.0$).

### 3.2 Model Registry Architecture (`app/intelligence/registry/`)
The Model Registry governs the lifecycle, artifact storage, validation metrics, and authorization of all analytical models:
- **`MLModel`:** High-level entity representing a model task (e.g. `readmission-risk-30d`, `bed-occupancy-forecast-48h`).
- **`MLModelVersion`:** Immutable record representing a specific trained model iteration:
  - `version`: Semantic version string (e.g. `v1.0.0`).
  - `artifact_uri`: Secure URI to the serialized model pipeline artifact (e.g. joblib/onnx bundle).
  - `artifact_sha256`: Cryptographic checksum ensuring artifact integrity.
  - `feature_set_version`: Version of feature definitions required by this model.
  - `hyperparameters`: JSON dictionary of training configuration.
  - `training_dataset_summary`: Dataset lineage, sample size, event rate, date range, and training dataset provenance.
  - `evaluation_metrics`: JSON dictionary storing cross-validated and test-set performance: ROC-AUC, PR-AUC, Brier score, ECE, sensitivity, specificity, and calibration metrics.
  - `intended_use_specification`: Documented clinical target, target patient cohort, clinical exclusions, and known limitations.
  - `status`: Lifecycle state machine (`DRAFT` $\to$ `EVALUATED` $\to$ `CANDIDATE` $\to$ `APPROVED` $\to$ `DEPRECATED` $\to$ `RETIRED`).
- **`MLModelApproval`:** Multi-signature governance audit record capturing explicit sign-offs before a model moves to `APPROVED`:
  - Technical sign-off by Lead ML Engineer (`technical_approver_id`).
  - Clinical sign-off by Medical Informatics Lead (`clinical_approver_id`).
  - Required fields: approval timestamp, governance review notes, and attestation of ethical/bias review.

---

## 4. Clinical Prediction Target Formalization (Task 1B Pilot Focus)

A fundamental flaw in early clinical ML pilots is conflating multiple disparate clinical endpoints into ambiguous risk scores without rigorous epidemiological definitions. Following Gate 1 review directives, MediVora formally decouples clinical prediction into **two independent predictive heads**, with rigorous outcome ascertainment rules:

```mermaid
flowchart TD
    Index["Index Timestamp (t_index):<br/>Inpatient Discharge Timestamp (encounters.end_time)"] --> Horizon["Prediction Window:<br/>(t_index, t_index + 30 days]"]
    
    Horizon --> ModelA["Model A: 30-Day Unplanned All-Cause Inpatient Readmission<br/>(Acute Hospital Utilization)"]
    Horizon --> ModelB["Model B: 30-Day Post-Discharge Severe Acute Deterioration<br/>(Severe Physiological Collapse: Post-Discharge Mortality OR ICU Readmission)"]
    Horizon -.-> SubED["Exploratory Head: 30-Day ED Re-Presentation<br/>(Acute Care Utilization without Inpatient Admission)"]

    ModelA --> IndependentEval["Independently Evaluated Model Pipelines"]
    ModelB --> IndependentEval
```

### 4.1 Model A: 30-Day Unplanned All-Cause Inpatient Readmission
- **Clinical Intent:** Identify patients at imminent risk of non-elective acute inpatient readmission to enable proactive nurse navigator follow-up and discharge care plan reinforcement.
- **Exact Inclusion Criteria:** Any subsequent acute inpatient hospitalization with admission timestamp $t_{\text{readmit\_admission}}$ satisfying:
  $$t_{\text{index}} < t_{\text{readmit\_admission}} \le t_{\text{index}} + 30.0\text{ days}$$
  where `admission_type` $\in$ {`EMERGENCY`, `URGENT`, `ACUTE`}.
- **Exact Exclusion Criteria:**
  - Planned, elective admissions (`admission_type = 'ELECTIVE'`, e.g. scheduled chemotherapy, planned joint replacement, elective vascular intervention).
  - Planned obstetric admissions for labor and delivery.
  - Same-day administrative readmissions / discharge cancellations (readmission within $< 2\text{ hours}$ for documentation correction).
  - In-hospital deaths during the index stay ($t_{\text{death}} \le t_{\text{index}}$).
- **Index Timestamp ($t_{\text{index}}$):** Date/time of inpatient discharge (`encounters.end_time`).
- **Data Fields Required:** `encounter_id`, `patient_id`, `admission_type`, `start_time`, `end_time`, `discharge_disposition`.
- **Ascertainment Source:** Electronic Health Record encounter admission registry.
- **Censoring & Competing Risks:**
  - *In-Hospital Mortality:* Censored at discharge; excluded from primary denominator (competing risk).
  - *Inter-Hospital Transfers:* Patients transferred directly to an external acute inpatient facility are censored at transfer time and excluded from single-center readmission denominators.
  - *Loss to Follow-up:* Documented out-of-region relocation is right-censored at relocation date.
- **Dataset Support:** Supported in Synthea and full MIMIC-IV with exact temporal timestamps and encounter linkages. **UCI Diabetes is strictly designated as a secondary proxy tabular benchmark**, not an equivalent validation dataset, because UCI does not provide continuous discharge timestamps, longitudinal vital trends, or subsequent inpatient admission details.

### 4.2 Model B: 30-Day Post-Discharge Severe Acute Deterioration
- **Clinical Intent:** Identify patients vulnerable to critical physiological decompensation post-discharge, prioritizing immediate physician outreach.
- **Decomposition of Candidate Deterioration Endpoints:**

| Candidate Outcome | Severity Level | Clinical Meaning | Measurability Across Datasets | Decision for Model B Ground Truth |
| :--- | :---: | :--- | :--- | :--- |
| **1. Post-Discharge Mortality (30d)** | Hard Irreversible | Death within 30 days post-discharge. | Measurable in MIMIC-IV (`patients.dod`) and Synthea (`deathdate`). Absent in UCI Diabetes. | **INCLUDED in Primary Endpoint** |
| **2. Direct ICU Readmission (30d)** | Hard Severe Acute | Readmission requiring direct or immediate Intensive Care Unit transfer. | Measurable in MIMIC-IV (`icustays`) and Synthea. Absent in UCI Diabetes. | **INCLUDED in Primary Endpoint** |
| **3. Emergency Department (ED) Re-Presentation (30d)** | Moderate Acute | Presentation to ED for acute evaluation not culminating in inpatient stay. | Measurable in MIMIC-IV-ED and Synthea. Absent in UCI Diabetes. | **EXCLUDED from Primary; Retained as Exploratory Head** |
| **4. Recovery Symptom Score $\ge 8.0$ / Red Flags** | Operational Heuristic | Patient-reported symptom elevation in Phase 4 Care Companion check-in. | **Unobtainable in retrospective cohorts (MIMIC, UCI).** High reporting subjectivity. | **STRICTLY EXCLUDED from ML Training Ground Truth** |

- **Primary Ground-Truth Target for Model B:**
  $$\text{Severe Acute Deterioration} = (\text{All-Cause Mortality} \le 30\text{d}) \lor (\text{Direct ICU Readmission} \le 30\text{d})$$
  This composite is biologically and epidemiologically defensible: both events represent severe, acute physiological breakdown with objective documentation in hospital and vital statistics registries.

- **Five Explicit Clinical Documentation Conditions for Model B:**
  1. *ICU Readmission Association:* Direct ICU readmission must occur in the context of an acute hospital encounter (`encounters.encounter_class = 'INPATIENT'`) where transfer to an intensive care unit (e.g. MICU, SICU, CCU, TSICU) occurs within $\le 30$ days of the index discharge.
  2. *Distinguishing Direct Transfers from Planned Procedures:* Elective admissions with planned post-operative ICU recovery (e.g. scheduled elective coronary artery bypass or planned craniotomy) are identified by `admission_type = 'ELECTIVE'` and categorized as `EXCLUDED` (`exclusion_reason = 'PLANNED_ELECTIVE_ICU_ADMISSION'`). Only unplanned emergency admissions or ward-to-ICU emergent escalations are counted as events.
  3. *Independent Post-Discharge Mortality Ascertainment:* Mortality must be independently ascertained through authoritative vital status records: hospital in-facility death logs, state vital statistics death registries, or verified clinical death certificates (`ascertainment_source` $\in$ {`VITAL_STATISTICS_DEATH_RECORD`, `INPATIENT_ADMISSION_REGISTRY`}).
  4. *Handling Deaths Lacking Exact Timestamps:* When a mortality record reports date of death without an explicit time-of-day, the event timestamp defaults conservatively to 23:59:59 UTC on that calendar date. If the calendar date is exactly index date + 30 days, the death is conservatively counted as an event within the 30-day observation window.
  5. *Component Prevalence & Disaggregated Metric Reporting:* Because composite endpoints can mask divergent component behavior (e.g. strong prediction of mortality but poor prediction of ICU transfers, or vice versa), the evaluation pipeline will calculate and report separate prevalence, AUC-ROC, PR-AUC, sensitivity, specificity, and Brier score for **Post-Discharge Mortality** and **Direct ICU Readmission** individually, in addition to the composite metric.

- **Exclusion of Care Companion Symptom Heuristic from Ground Truth:**
  - The Phase 4 symptom score $\ge 8.0$ is an **unvalidated operational triage heuristic** designed for real-time nurse response.
  - Treating an unvalidated operational symptom threshold as ground-truth for statistical ML introduces severe self-referential bias and cannot be trained on retrospective clinical datasets. It is strictly preserved as an operational alert trigger in Sentinel, but will **never** serve as a supervised training label.

---

## 5. Dataset Suitability & Baseline Feasibility

### 5.1 Dataset Feasibility Matrix

| Assessment Dimension | Synthea Synthetic Baseline (`medivora_db`) | MIMIC-IV Demo (v2.2) | Full MIMIC-IV (v2.2) | UCI Diabetes 130-US Hospitals |
| :--- | :--- | :--- | :--- | :--- |
| **Sample Size** | 1,000 patients, 18,744 encounters | Exactly 100 patients | $\approx 299,712$ patients, $\approx 431,231$ admissions | 101,766 hospital encounters |
| **Cohort Eligibility** | General population simulation | ICU/Inpatient subset | Inpatient admissions (Beth Israel Deaconess, 2008–2019) | Diabetic inpatients with stay 1–14 days |
| **Outcome: 30d Readmission** | Fully measurable | Computable (N small) | Fully measurable within BIDMC | Coarse categorical (`<30`, `>30`, `NO`) |
| **Outcome: 30d Mortality** | Fully measurable | Computable (N small) | Fully ascertainable (in/out hospital) | **Absent / Not Recorded** |
| **Outcome: ICU Readmission** | Computable | Computable | Fully ascertainable via `icustays` | **Absent / Not Recorded** |
| **Index Timestamp ($t_{\text{index}}$)** | Exact discharge datetime | Exact discharge datetime | Exact discharge datetime | **Absent** (Only integer stay length) |
| **Follow-up Completeness** | 100% within simulation | High within BIDMC | Complete within BIDMC network | In-network readmission only |
| **Feature Compatibility** | 100% matches `medivora_db` | Vitals, labs, medications, ICD | Comprehensive longitudinal vitals & labs | Tabular: 50 features, no continuous vitals |
| **Access & Licensing** | Apache 2.0 (Open synthetic) | Open PhysioNet Demo terms | PhysioNet Credentialed Access + CITI DUA | Public domain / CC-BY-4.0 |
| **Permitted Role in Phase 5** | Software integration, schema test, Playwright | Pipeline exploration, code fixtures | Rigorous offline research, ROC/PR curves | Tabular baseline benchmark exploration |
| **Key Limitation** | **Zero clinical validity** | **Sample size too small for ML training** | Single academic center; regional practice | **Confounded by diabetes; lacks vitals/labs** |

### 5.2 Clinical Scoring Baseline Feasibility (LACE & HOSPITAL)
Candidate ML models must be compared against established clinical risk scores without manufacturing comparisons through unvalidated imputation:

1. **LACE Index Feasibility:**
   - **Formula Components:**
     - **L (Length of Stay in days):** Available in Synthea, MIMIC-IV, and UCI.
     - **A (Acuity of Admission):** Available in Synthea, MIMIC-IV, and UCI.
     - **C (Charlson Comorbidity Index):** Computable via ICD-9/10 maps in Synthea and MIMIC-IV; partially computable in UCI.
     - **E (Emergency Department visits in past 6 months):** Available in Synthea and MIMIC-IV; **Absent in UCI Diabetes** (UCI records only past-year total visits).
   - *Verdict:* LACE can be calculated faithfully on MIMIC-IV and Synthea. It cannot be calculated faithfully on UCI Diabetes without ad-hoc approximations.
2. **HOSPITAL Score Feasibility:**
   - **Formula Components:**
     - **H (Hemoglobin at discharge $< 12\text{ g/dL}$):** Available in MIMIC-IV and Synthea; **COMPLETELY MISSING in UCI Diabetes**.
     - **O (Discharge from Oncology service):** Available in MIMIC-IV and Synthea; missing in UCI.
     - **S (Sodium at discharge $< 135\text{ mEq/L}$):** Available in MIMIC-IV and Synthea; **COMPLETELY MISSING in UCI Diabetes**.
     - **P (Procedure during stay):** Available in MIMIC-IV and Synthea.
     - **I (Index admission Urgent/Emergency):** Available in all.
     - **T (Number of admissions in past 12m):** Available in all.
     - **A (Length of Stay $\ge 5$ days):** Available in all.
   - *Verdict:* **HOSPITAL score CANNOT be calculated on UCI Diabetes.** Hemoglobin and sodium are core laboratory drivers ($2\text{ points}$ each). In accordance with our non-negotiable safety rules, we will **NOT** impute missing lab values to manufacture a HOSPITAL score comparison on UCI Diabetes. HOSPITAL score benchmarking is restricted to datasets containing verified lab events (MIMIC-IV and Synthea).

3. **Mandatory Cohort & Horizon Standardization Requirement:**
   - Any comparative evaluation between candidate ML models and clinical scoring baselines (LACE / HOSPITAL) must strictly execute on the **exact same eligible patient cohort** and over the **identical 30-day prediction horizon**.
   - Subgroup stratifications or metric comparisons across mismatched denominators are strictly prohibited, preventing metric discrepancies that reflect cohort selection artifacts rather than true algorithmic discrimination.

4. **Benchmark Evaluation Eligibility & NOT_EVALUABLE Protocol:**
   - Candidate models are required to benchmark against standard clinical baselines (LACE / HOSPITAL) **strictly on datasets that natively support the necessary clinical variables** (Synthea and full MIMIC-IV).
   - On datasets where required laboratory fields (sodium, hemoglobin) or 6-month encounter histories are absent (e.g. UCI Diabetes), the evaluation pipeline records the comparison as `NOT_EVALUABLE`. Missing comparisons will not disqualify exploratory models, and missing values will never be imputed.
   - Superiority on tabular proxy benchmarks (UCI) is strictly designated as offline algorithmic exploration and must **never** be cited as evidence of clinical efficacy, generalizability, or safety.

---

## 6. Offline Model Evaluation Methodology

Following the principles of the `ml-best-practices` framework, models will be evaluated through rigorous, statistically sound protocols:

```mermaid
flowchart LR
    Dataset["Curated Clinical Dataset<br/>(Exclusions & Cohort Applied)"] --> Split{"Temporal Split"}
    Split -->|Earliest 70% of Dates| Train["Training Set<br/>(Cross-Validation & Hyperparameters)"]
    Split -->|Next 15% of Dates| Val["Validation Set<br/>(Calibration & Early Stopping)"]
    Split -->|Most Recent 15% of Dates| Test["Holdout Test Set<br/>(Zero Leakage Benchmarking)"]

    Train --> Baseline["Standard Clinical Baselines<br/>(LACE Index, HOSPITAL Score)"]
    Train --> Candidate["Candidate Models<br/>(Logistic Regression, LightGBM, XGBoost)"]

    Candidate & Baseline --> Eval["Evaluation Harness"]
    Val & Test --> Eval

    Eval --> M1["Discrimination:<br/>ROC-AUC, PR-AUC"]
    Eval --> M2["Calibration:<br/>Brier Score, ECE, Calibration Curves"]
    Eval --> M3["Fairness & Subgroups:<br/>Age, Sex, Comorbidity"]
```

### 6.1 Evaluation Metrics Protocol
1. **Discrimination Metrics:**
   - **PR-AUC (Precision-Recall Area Under Curve):** Primary metric for imbalanced clinical outcomes (typical 30-day readmission prevalence is $8\% - 15\%$). PR-AUC accurately reflects predictive utility in the high-risk minority class.
   - **ROC-AUC (Receiver Operating Characteristic Area Under Curve):** Standard discriminatory capacity metric across discrimination thresholds.
2. **Calibration Metrics:**
   - **Brier Score:** Mean squared error between predicted probability and actual binary outcome:
     $$\text{Brier} = \frac{1}{N} \sum_{i=1}^N (p_i - y_i)^2$$
   - **Expected Calibration Error (ECE) & Reliability Diagrams:** Grouping predictions into 10 deciles and assessing absolute difference between mean predicted risk and observed empirical event rate. Models with poor calibration must undergo Platt Scaling or Isotonic Regression before candidate registration.
3. **Clinical Benchmark Baselines:**
   - Every candidate ML model must be benchmarked against established, validated clinical scoring rules:
     - **LACE Index:** Length of stay, Acuity of admission, Charlson comorbidity, Emergency room visits.
     - **HOSPITAL Score:** Hemoglobin at discharge, Oncology discharge, Sodium at discharge, Procedure during stay, Index admission type, Number of admissions in past year, Length of stay $\ge 5$ days.
     - Candidate models must demonstrate statistically significant improvement in PR-AUC and Net Benefit (Decision Curve Analysis) over standard LACE/HOSPITAL baselines to qualify for `APPROVED` status.

---

## 7. Model Governance Database Schema (Task 1A Proposed Migration)

The Model Governance data model is structured into eight distinct tables branching from Alembic revision `7c5d9e3f2a1b`, establishing an immutable, auditable, multi-tenant persistence foundation:

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ML_MODELS : owns
    ORGANIZATIONS ||--o{ ML_FEATURE_DEFINITIONS : catalogs
    ORGANIZATIONS ||--o{ ML_MODEL_VERSIONS : scopes
    ML_MODELS ||--o{ ML_MODEL_VERSIONS : releases
    ML_MODEL_VERSIONS ||--o{ ML_MODEL_APPROVALS : audit_log
    USERS ||--o{ ML_MODEL_APPROVALS : records_event
    ORGANIZATIONS ||--o{ ML_PREDICTION_LOGS : scopes
    PATIENTS ||--o{ ML_PREDICTION_LOGS : identifies
    ENCOUNTERS ||--o{ ML_PREDICTION_LOGS : anchors
    ML_MODEL_VERSIONS ||--o{ ML_PREDICTION_LOGS : executes
    ML_PREDICTION_LOGS ||--o{ CLINICAL_PREDICTION_REVIEWS : dispositions
    USERS ||--o{ CLINICAL_PREDICTION_REVIEWS : reviews
    ENCOUNTERS ||--o{ ML_GROUND_TRUTH_OUTCOMES : tracks_index
    PATIENTS ||--o{ ML_GROUND_TRUTH_OUTCOMES : tracks_patient
    ML_PREDICTION_LOGS ||--o{ ML_GROUND_TRUTH_OUTCOMES : linked_prediction
    ML_MODEL_VERSIONS ||--o{ ML_DRIFT_METRICS : monitors

    ML_MODELS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_64 model_name
        varchar_64 task_type
        varchar_64 clinical_domain
        text description
        timestamptz created_at
        timestamptz updated_at
    }

    ML_MODEL_VERSIONS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 model_id FK
        varchar_32 version
        varchar_255 artifact_uri
        varchar_64 artifact_sha256
        varchar_32 feature_set_version
        jsonb hyperparameters
        jsonb training_dataset_summary
        jsonb evaluation_metrics
        varchar_255 training_code_repository
        varchar_40 training_code_commit_hash
        jsonb training_environment_spec
        varchar_255 training_dataset_uri
        varchar_64 training_dataset_sha256
        text intended_use_specification
        varchar_36 created_by_user_id FK
        varchar_32 status
        timestamptz created_at
        timestamptz updated_at
    }

    ML_MODEL_APPROVALS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 model_version_id FK
        varchar_32 event_type
        varchar_36 actor_user_id FK
        varchar_32 actor_role
        varchar_32 review_decision
        text review_notes
        text ethical_bias_attestation
        timestamptz created_at
    }

    ML_FEATURE_DEFINITIONS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_64 feature_name
        varchar_64 feature_group
        varchar_32 data_type
        text query_specification
        jsonb value_constraints
        text clinical_rationale
        timestamptz created_at
    }

    ML_PREDICTION_LOGS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 patient_id FK
        varchar_36 encounter_id FK
        varchar_36 model_version_id FK
        timestamptz prediction_index_timestamp
        timestamptz feature_availability_timestamp
        timestamptz feature_extraction_timestamp
        timestamptz inference_timestamp
        jsonb feature_snapshot_payload
        varchar_64 input_snapshot_digest
        varchar_64 canonicalization_algorithm
        varchar_32 feature_set_version
        varchar_64 extraction_code_version
        varchar_64 model_artifact_sha256
        float raw_score
        float calibrated_probability
        varchar_32 risk_tier
        float feature_completeness_score
        jsonb top_shap_factors
        varchar_32 status
        varchar_64 error_code
        text error_message
        timestamptz created_at
    }

    CLINICAL_PREDICTION_REVIEWS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 prediction_id FK
        varchar_36 reviewing_user_id FK
        timestamptz reviewed_at
        varchar_64 disposition
        text clinical_notes
        text override_rationale
    }

    ML_GROUND_TRUTH_OUTCOMES {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 patient_id FK
        varchar_36 index_encounter_id FK
        varchar_36 prediction_id FK
        varchar_64 target_endpoint
        varchar_32 outcome_state
        timestamptz event_timestamp
        integer observation_window_days
        varchar_64 ascertainment_source
        boolean component_mortality
        boolean component_icu_admission
        boolean component_ed_visit
        boolean is_censored
        timestamptz censoring_timestamp
        varchar_64 censoring_reason
        varchar_64 exclusion_reason
        timestamptz recorded_at
    }

    ML_DRIFT_METRICS {
        varchar_36 id PK
        varchar_36 organization_id FK
        varchar_36 model_version_id FK
        timestamptz window_start
        timestamptz window_end
        float population_stability_index
        jsonb feature_drift_details
        float expected_calibration_error
        jsonb missingness_rates
        timestamptz computed_at
    }
}
```

The comprehensive DDL with composite tenant foreign keys, `ON DELETE RESTRICT` historical audit preservation, feature snapshot storage, append-only approval ledger, and mutually exclusive ground-truth check constraints is specified in [MEDIVORA_PHASE5_TASK1A_DB_MIGRATION_PLAN.md](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/architecture/MEDIVORA_PHASE5_TASK1A_DB_MIGRATION_PLAN.md).

---

## 8. Explainability, Uncertainty & Risk Tier Governance

### 8.1 SHAP Explainability Engine
- Every individual patient prediction must compute local SHAP (SHapley Additive exPlanations) values utilizing TreeSHAP (for gradient boosted decision trees) or KernelSHAP.
- **Payload Schema (`top_shap_factors`):**
  ```json
  [
    {
      "feature_name": "charlson_comorbidity_index",
      "feature_value": 4.0,
      "shap_value": 0.42,
      "effect": "INCREASES_RISK",
      "display_text": "Elevated baseline comorbidity score increases 30-day vulnerability."
    },
    {
      "feature_name": "previous_admissions_12m",
      "feature_value": 3.0,
      "shap_value": 0.35,
      "effect": "INCREASES_RISK",
      "display_text": "Frequent prior hospitalizations within past 12 months."
    },
    {
      "feature_name": "discharge_hemoglobin",
      "feature_value": 13.8,
      "shap_value": -0.18,
      "effect": "DECREASES_RISK",
      "display_text": "Normal hemoglobin at discharge mitigates post-acute risk."
    }
  ]
  ```

### 8.2 Fail-Visible Uncertainty & Missing Data Handling
- **Completeness Score:** $\text{completeness} = \frac{\text{Count of Populated Required Features}}{\text{Total Required Features}}$.
- If $\text{completeness} < 0.70$ or if critical physiological observations (vital signs within 24 hours of discharge) are absent:
  - Prediction status is set to `INSUFFICIENT_DATA`.
  - The risk probability is flagged as uncalibrated.
  - The UI explicitly displays: *"Insufficient clinical observations to generate a reliable risk estimate. Essential missing observations: [Heart Rate, SpO2]."*
  - The system will **never manufacture confidence** through masked median/mean imputation presented as an authentic patient prediction.

### 8.3 Risk Tier Governance & Non-Arbitrary Thresholds
- To prevent misleading clinical staff with arbitrary cutoffs (e.g. naive 0.25/0.50/0.75 thresholds):
  - Risk scores are presented initially as **calibrated continuous probabilities ($0.0\% - 100.0\%$) accompanied by population percentiles**.
  - Risk tiers (`LOW`, `MODERATE`, `HIGH`, `CRITICAL`) must be established by **Decision Curve Analysis (DCA)** and formal Clinical Governance approval balancing sensitivity vs alert fatigue.
  - Until formally calibrated on target institutional data and approved by the hospital committee, all predictions must carry the prominent banner:
    > *"Experimental Predictive Decision Support — Not Evaluated for Autonomous Clinical Action."*

---

## 9. Security, RBAC & Clinical Audit Boundaries

### 9.1 Role-Based Access Control (RBAC) Matrix

| Platform Role | View Model Registry | Trigger Feature Extraction | Review Predictive Work Queue | Document Alert Disposition | Approve/Deploy Models | View Model Artifacts |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`ADMIN`** | Yes | Yes | Yes | Yes | Yes (Technical Approval / Deploy) | Yes |
| **`DOCTOR`** | Read Metadata | Yes | Yes | Yes (Full Authority) | Yes (Clinical Approval / Recall) | No |
| **`NURSE_NAVIGATOR`** | Read Metadata | Yes | Yes | Yes (Nurse Review) | No | No |
| **`ED_TRIAGE_OFFICER`** | Read Metadata | Yes | Yes | Yes (Triage Review) | No | No |
| **`PATIENT`** | **No** | **No** | **No** | **No** | **No** | **No** |
| **`CAREGIVER`** | **No** | **No** | **No** | **No** | **No** | **No** |

### 9.2 Separation of Disposition from Ground-Truth Outcomes
- Clinician reviews are logged in `clinical_prediction_reviews`:
  - `AGREED_HIGH_RISK_INTERVENTION_PLANNED`
  - `DISMISSED_CLINICALLY_INAPPROPRIATE`
  - `DISMISSED_UNAVOIDABLE_READMISSION`
  - `MONITORING_NO_ACTION`
- **Critical Data Governance Boundary:** A clinician marking "Dismissed" does **NOT** label the patient as "Did Not Readmit" in model training datasets. Ground truth for model re-evaluation is derived strictly from confirmed longitudinal hospital encounter data (e.g. acute encounter occurring $\le 30$ days) or confirmed vital status records. Conflating clinician opinion with true biological outcome introduces severe selection bias and drift blindness.

### 9.3 Append-Only Model Governance & Database-Enforced Lifecycle Guards
- **Append-Only Event Ledgers & Prediction Logs:** Both `ml_model_approvals` and `clinical_prediction_reviews` feature engine-level triggers (`trg_ml_model_approvals_immutable` and `trg_clinical_prediction_reviews_immutable`) blocking any `UPDATE` or `DELETE`. Furthermore, `ml_prediction_logs` is protected by `trg_ml_prediction_logs_immutable` blocking `UPDATE` and `DELETE`. Foreign keys enforce `ON DELETE RESTRICT` so historical evidence cannot be cascade-deleted. Ordinary application role `medivora_app` has `UPDATE`, `DELETE`, and `TRUNCATE` revoked.
- **Strict Event Type, Decision & Actor Triad Binding:**
  - Check constraint `ck_ml_approvals_event_decision_pair` strictly binds permitted `(event_type, review_decision, actor_role)` tuples into exactly six valid combinations:
    - `(SUBMITTED_FOR_REVIEW, SUBMITTED, ADMIN)`
    - `(TECHNICAL_APPROVAL, APPROVED, ADMIN)`
    - `(CLINICAL_APPROVAL, APPROVED, DOCTOR)`
    - `(REJECTED, REJECTED, ADMIN | DOCTOR)`
    - `(REVOKED, REVOKED, ADMIN | DOCTOR)`
    - `(SUPERSEDED, SUPERSEDED, ADMIN)`
  - Ambiguous `FULL_APPROVAL` semantics have been completely eliminated. Dual approval requires sequential `TECHNICAL_APPROVAL` followed by `CLINICAL_APPROVAL`.
  - The ambiguous `SYSTEM` role is removed. Every event must be attributed to an authentic human user (`ADMIN` or `DOCTOR`) with verified authority in `users`.
- **Pre-Insert Event-to-Current-State Compatibility & Stage-Specific Rejection Authority:**
  - Trigger `trg_ml_model_approvals_validate_actor` runs `BEFORE INSERT ON ml_model_approvals` and enforces strict event-to-current-state compatibility against the parent model:
    - `SUBMITTED_FOR_REVIEW`: Legal only when model is in `CANDIDATE`.
    - `TECHNICAL_APPROVAL`: Legal only when model is in `TECHNICAL_REVIEW`.
    - `CLINICAL_APPROVAL`: Legal only when model is in `CLINICAL_REVIEW`.
    - `SUPERSEDED`: Legal only when model is in `APPROVED`.
    - `REVOKED`: Legal only on governed models in status `APPROVED` or `DEPRECATED`.
    - `RETIRED`: Permanent terminal state. Zero events permitted once retired.
  - **Stage-Specific Rejection Authority & NULL-Safe Roles:** Rejection during `TECHNICAL_REVIEW` strictly requires `actor_role IS NOT DISTINCT FROM 'ADMIN'`, while rejection during `CLINICAL_REVIEW` strictly requires `actor_role IS NOT DISTINCT FROM 'DOCTOR'`. All role comparisons enforce NULL-safe `IS DISTINCT FROM` semantics against authoritative `users.role`, and column `actor_role` is declared `NOT NULL`.
  - **Duplicate Approval Event Prevention:** The trigger queries `ml_model_approvals` and rejects any duplicate `TECHNICAL_APPROVAL` or `CLINICAL_APPROVAL` on the same model version.
- **Elimination of Direct Status-Update Bypasses:**
  - Trigger `trg_ml_model_versions_lifecycle_guard` runs `BEFORE UPDATE ON ml_model_versions` and strictly requires an immutable audit event for every event-governed transition:
    - Transition to `TECHNICAL_REVIEW` strictly requires a prior `SUBMITTED_FOR_REVIEW` event.
    - Transition to `CLINICAL_REVIEW` strictly requires a valid `TECHNICAL_APPROVAL` event, verified not to be invalidated by a subsequent `REJECTED` event.
    - Transition to `REJECTED` from active review strictly requires an immutable `REJECTED` event.
    - Transition to `APPROVED` requires dual sequential approvals (`clin_seq > tech_seq`), distinct approvers (`ADMIN` and `DOCTOR`), creator separation, and absence of subsequent rejections.
    - Transition to `DEPRECATED` strictly requires an immutable `SUPERSEDED` event.
    - Transition to `RETIRED` strictly requires an immutable `REVOKED` event (exclusively; `SUPERSEDED` authorises deprecation only and is rejected for retirement).
  - Direct SQL updates attempting status transitions without required ledger events are blocked with database exceptions.
- **Automated Lifecycle State Transitions & Governance Guards:**
  - Trigger `trg_handle_approval_lifecycle_events` runs `AFTER INSERT ON ml_model_approvals` and automatically drives the model lifecycle state machine:
    - `SUBMITTED_FOR_REVIEW` against `CANDIDATE` automatically advances model to `TECHNICAL_REVIEW`.
    - `TECHNICAL_APPROVAL` against `TECHNICAL_REVIEW` automatically advances model to `CLINICAL_REVIEW`.
    - `CLINICAL_APPROVAL` against `CLINICAL_REVIEW` automatically advances model to `APPROVED`.
    - `SUPERSEDED` against `APPROVED` automatically advances model to `DEPRECATED`.
    - `REVOKED` against `APPROVED` or `DEPRECATED` automatically decommissions model to `RETIRED`.
    - `REJECTED` against an in-review model (`TECHNICAL_REVIEW` or `CLINICAL_REVIEW`) automatically transitions model to `REJECTED`.
  - Each automated status transition fires `trg_ml_model_versions_lifecycle_guard` BEFORE UPDATE, validating all monotonic sequencing (`clin_seq > tech_seq`), distinct approver, author separation, and non-invalidation requirements.
  - A retired model is immediately blocked from generating new inferences (`trg_ml_prediction_logs_validate_model` raises `P0001`), while historical prediction records and approval audit trails are preserved permanently.
- **Automated Actor Attribution & Service Governance Architecture:**
  - In strict alignment with medical AI governance standards, all lifecycle state transitions are strictly human-authorized.
  - Autonomous system agents or background daemons cannot insert approval events or alter model status.
  - Background processes (drift monitors, benchmark runners) compute metrics (`ml_drift_metrics`, `ml_model_evaluations`) and fire alerts, but cannot execute autonomous lifecycle promotions or deprecations. Autonomous service identities are deferred to future milestones under a dedicated service attestation standard.
- **Authoritative Creator & Engine-Level Role Integrity with Row Locking:**
  - `ml_model_versions.created_by_user_id` records the authoritative creator, resolved from the session context at registration time.
  - Inspection of the MediVora schema confirms `users.role` (`backend/app/models/all_models.py` Line 42) is MediVora's single authoritative RBAC column.
  - Trigger `trg_ml_model_approvals_validate_actor` executes `SELECT role INTO v_user_role FROM users WHERE id = NEW.actor_user_id FOR SHARE`, acquiring a shared row lock to serialize against concurrent role updates.
  - The trigger verifies `actor_role` matches `users.role` at event creation time, enforces technical authority (`ADMIN`), enforces clinical authority (`DOCTOR`), blocks author self-approval, and enforces `created_at := clock_timestamp()`.
- **Database-Controlled Approval Sequencing & Serialization:**
  - Sequence values are database-controlled (`event_sequence INT NOT NULL`). Callers cannot supply or manipulate sequence numbers.
  - The `BEFORE INSERT` trigger `trg_ml_model_approvals_validate_actor` acquires an exclusive row lock (`FOR UPDATE`) on the parent `ml_model_versions` row and assigns `NEW.event_sequence := COALESCE(MAX(event_sequence), 0) + 1`. This strictly serializes approval and rejection transactions per model version and guarantees sequence generation matches commit order.
- **Null-Safe Permanent Governed-Model Immutability (`APPROVED`, `DEPRECATED`, `RETIRED`):**
  - Trigger `trg_ml_model_versions_lifecycle_guard` protects all 16 artifact and provenance fields using null-safe `IS DISTINCT FROM` comparisons, preventing any field from being mutated from NULL to a value or from a value to NULL.
  - Transition from `APPROVED` is permitted only to `DEPRECATED` or `RETIRED`. Transition from `DEPRECATED` is permitted only to `RETIRED`. `RETIRED` is a permanent terminal state.
  - Deletion is permanently blocked for all three states (`trg_ml_model_versions_prevent_delete`).
- **Approved-Model Inference Guard & Concurrency Row Locking:**
  - Trigger `trg_ml_prediction_logs_validate_model` runs `BEFORE INSERT ON ml_prediction_logs`.
  - The trigger executes `SELECT status, artifact_sha256 ... FOR SHARE` on `ml_model_versions`. This acquires a `RowShareLock` that conflicts with concurrent lifecycle updates (`RowExclusiveLock`), eliminating race conditions between inference insertion and model retirement/deprecation at the database engine level.
  - Inferences can ONLY be inserted against an `APPROVED` model version. Inferences against `DRAFT`, `CANDIDATE`, `REJECTED`, `DEPRECATED`, or `RETIRED` models are rejected.
  - Verifies that `model_artifact_sha256` recorded in the prediction matches the approved version's artifact digest.
  - Two-layer artifact verification: the inference service computes `hashlib.sha256(bytes)` from the physical artifact before model loading into memory, while the database trigger provides second-line consistency validation against the recorded SHA-256.
  - Historical predictions remain permanently intact when a model version is later deprecated or retired.

### 9.4 Feature Snapshot Privacy, Encryption & Cryptographic Contract
- **PHI Minimization:** Feature vectors store pre-processed numerical and categorical variables (e.g. `sbp_min_24h`, `wbc_max`, `charlson_comorbidity_index`). All direct identifiers (names, SSNs, phone numbers, free-text clinical notes) are strictly excluded from snapshot storage. Plaintext feature representations are never written to disk, database tables, or application logs.
- **Redundant Plaintext Digest Elimination:** `plaintext_sha256` has been completely eliminated from the encrypted snapshot envelope to avoid offline entropy attacks against predictable clinical feature combinations. Digest lineage is maintained exclusively through `ml_prediction_logs.input_snapshot_digest`.
- **Strict Envelope Anti-Plaintext Leakage Guard:** JSONB payloads in `ml_prediction_logs.feature_snapshot_payload` are validated by check constraint `ck_ml_predictions_snapshot_envelope`:
  ```sql
  jsonb_typeof(feature_snapshot_payload) = 'object'
  AND feature_snapshot_payload ? 'key_id'
  AND feature_snapshot_payload ? 'key_version'
  AND feature_snapshot_payload ? 'algorithm'
  AND feature_snapshot_payload ? 'nonce'
  AND feature_snapshot_payload ? 'ciphertext'
  AND feature_snapshot_payload ? 'auth_tag'
  AND (feature_snapshot_payload - 'key_id' - 'key_version' - 'algorithm' - 'nonce' - 'ciphertext' - 'auth_tag' = '{}'::jsonb)
  AND jsonb_typeof(feature_snapshot_payload->'key_id') = 'string'
  AND jsonb_typeof(feature_snapshot_payload->'key_version') = 'string'
  AND jsonb_typeof(feature_snapshot_payload->'algorithm') = 'string'
  AND jsonb_typeof(feature_snapshot_payload->'nonce') = 'string'
  AND jsonb_typeof(feature_snapshot_payload->'ciphertext') = 'string'
  AND jsonb_typeof(feature_snapshot_payload->'auth_tag') = 'string'
  AND feature_snapshot_payload->>'algorithm' = 'AES-256-GCM'
  ```
  Subtracting all permitted keys and strictly enforcing JSON string types ensures that any unexpected extra key (e.g. `patient_name`, `sbp_min`) or malformed types (JSON null, numbers, booleans, arrays, objects) cause the constraint to fail immediately.
- **Canonicalization & Digest Lineage:** Plaintext feature vectors are canonicalized prior to encryption and hashing using **RFC 8785** (JSON Canonicalization Scheme):
  - Strict lexicographical Unicode code-point sorting of object keys.
  - Standardized IEEE 754 floating-point formatting.
  - Zero whitespace between elements.
  - Literal `null`, `true`, `false`.
  - ISO 8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`).
  - Cryptographic digest computed via SHA-256 and validated against regex `^[0-9a-f]{64}$`.
- **Role-Gated Access Control:** Access to decrypt and inspect raw feature snapshots requires permission `READ_ML_SNAPSHOT`, restricted to `CHIEF_MEDICAL_OFFICER` and `ADMIN`. Standard clinician views receive only aggregated SHAP factors (`top_shap_factors`).
- **Access Audit Logging:** Every snapshot decryption query writes an immutable event to `clinical_audit_log` detailing `user_id`, `patient_id`, `prediction_id`, timestamp, and clinical justification.
- **Retention Governance:** The proposed seven-year retention period is formally designated as an **institutional baseline policy subject to jurisdictional legal, regulatory, and privacy approval**, not a universal statutory requirement. Administrative purging requires dual sign-off (DPO + CMO) with cryptographic certificates of deletion.

---

## 10. Task 1A Deliverables & Acceptance Criteria

Task 1A represents the foundation phase. It is complete if and only if:
1. **Master Blueprint:** `docs/architecture/MEDIVORA_PHASE5_MASTER_BLUEPRINT.md` is approved and baselined.
2. **Completion Roadmap:** `docs/architecture/MEDIVORA_PHASE5_COMPLETION_ROADMAP.md` is approved with all sequential tasks and stop points mapped.
3. **Requirement Traceability:** `docs/architecture/MEDIVORA_PHASE5_REQUIREMENT_TRACEABILITY.md` is baselined with all Task 1A–5 requirement ledgers.
4. **Database Migration Plan:** `docs/architecture/MEDIVORA_PHASE5_TASK1A_DB_MIGRATION_PLAN.md` documents complete DDL, composite keys, triggers, and audit plans for Model Governance schemas.
5. **Phase 4 Deliverables Strictly Untouched:** All 54 Phase 4 tables, endpoints, and tests remain 100% frozen and passing.
6. **Stop Point Enforced:** Zero model training or premature database migration is executed until Task 1A design is formally approved by the user.
