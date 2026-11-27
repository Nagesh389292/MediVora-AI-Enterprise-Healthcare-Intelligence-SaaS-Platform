# MediVora AI — Healthcare Data Dictionary & Feature Catalog

**Document ID:** MEDIVORA-ML-DATA-DICT-300  
**Version:** 1.0.0  
**Phase:** Phase 3.0 (Healthcare ML Data Foundation Readiness)  
**Source Dataset:** Synthea Massachusetts Cohort (1,155 Synthetic Patient Lifecycles)  
**Target Engine:** PostgreSQL 17.4 (`medivora_db`)  
**Scope:** Demographics, Encounters, Conditions, Longitudinal Vitals, Lab Results, Allergies, Medications, Procedures, and Care Plans.

---

## 1. Overview & Data Architecture

This Data Dictionary defines the semantic, physical, and machine learning characteristics of all clinical and operational entities in the MediVora AI platform. It serves as the single source of truth for backend services, data pipelines, clinical decision support rules, and machine learning feature stores.

### 1.1 ML Modeling Suitability Legend
- **`PREDICTOR_NUMERIC`**: Quantitative continuous or discrete feature suitable for normalization/scaling.
- **`PREDICTOR_CATEGORICAL`**: Discrete clinical classification requiring one-hot or target encoding.
- **`PREDICTOR_TEMPORAL`**: Timestamp used for computing age, elapsed duration, or recency features.
- **`TARGET_CANDIDATE`**: Clinically actionable outcome suitable as a supervision target.
- **`METADATA_IDENTIFIER`**: Primary key, foreign key, or operational tracking UUID (strictly excluded from predictive feature matrices).
- **`AUDIT_GOVERNANCE`**: Administrative or audit field (strictly excluded from model features).

---

## 2. Entity: Patients (`patients.csv` -> `patients` table)

Captures demographic, administrative, and baseline clinical identity for each patient.

| Source Column | DB Column | Physical Type | Units / Range | Null Semantics | Clinical Validity Rules | ML Suitability |
|:---|:---|:---|:---|:---|:---|:---|
| `Id` | `id` | `VARCHAR(36)` | UUID v4 | Non-Null | Unique identifier | `METADATA_IDENTIFIER` |
| Derived | `organization_id` | `VARCHAR(36)` | UUID v4 | Non-Null | FK to `organizations` | `METADATA_IDENTIFIER` (Multi-tenant partition) |
| `Id` (derived) | `mrn` | `VARCHAR(32)` | `MRN-XXXXXXXX` | Non-Null | Unique medical record number | `METADATA_IDENTIFIER` |
| `FIRST` | `first_name` | `VARCHAR(64)` | Text | Non-Null | Patient given name | `METADATA_IDENTIFIER` |
| `LAST` | `last_name` | `VARCHAR(64)` | Text | Non-Null | Patient family name | `METADATA_IDENTIFIER` |
| `BIRTHDATE` | `date_of_birth` | `VARCHAR(16)` | `YYYY-MM-DD` | Non-Null | Must be $\le$ current date; age $\in [0, 120]$ | `PREDICTOR_TEMPORAL` (Derives Chronological Age) |
| `GENDER` | `gender` | `VARCHAR(16)` | `MALE`, `FEMALE`, `OTHER` | Non-Null | Synthea binary 'M'/'F' mapped to standard enum | `PREDICTOR_CATEGORICAL` |
| Derived | `blood_group` | `VARCHAR(8)` | `A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-` | Nullable | Standard ABO/Rh blood grouping | `PREDICTOR_CATEGORICAL` |
| `PHONE` | `phone` | `VARCHAR(32)` | E.164 or string | Nullable | Contact telephone | `METADATA_IDENTIFIER` |
| Derived | `email` | `VARCHAR(128)` | RFC 5322 Email | Non-Null | Contact email | `METADATA_IDENTIFIER` |
| `ADDRESS` | `address` | `VARCHAR(256)` | Text | Nullable | Street address | `METADATA_IDENTIFIER` |
| `DEATHDATE` | `death_date` | `VARCHAR(16)` | `YYYY-MM-DD` | Nullable | If non-null, patient is deceased | `TARGET_CANDIDATE` (Mortality outcome; filters active cohort) |
| Derived | `allergy_status` | `VARCHAR(32)` | `KNOWN_ALLERGY`, `NO_KNOWN_ALLERGIES`, `NOT_RECORDED` | Non-Null | Default `NOT_RECORDED`. Never assume allergy-free without explicit clinician reconciliation. | `PREDICTOR_CATEGORICAL` |
| System | `created_at` | `TIMESTAMPTZ` | UTC Timestamp | Non-Null | Audit timestamp | `AUDIT_GOVERNANCE` |
| System | `updated_at` | `TIMESTAMPTZ` | UTC Timestamp | Non-Null | Audit timestamp | `AUDIT_GOVERNANCE` |

---

## 3. Entity: Encounters (`encounters.csv` -> `encounters` table)

Represents distinct clinical encounters (outpatient office visits, emergency admissions, inpatient stays, telehealth encounters).

| Source Column | DB Column | Physical Type | Units / Range | Null Semantics | Clinical Validity Rules | ML Suitability |
|:---|:---|:---|:---|:---|:---|:---|
| `Id` | `id` | `VARCHAR(36)` | UUID v4 | Non-Null | Unique encounter ID | `METADATA_IDENTIFIER` |
| `ORGANIZATION` | `organization_id` | `VARCHAR(36)` | UUID v4 | Non-Null | Hospital/Clinic facility | `METADATA_IDENTIFIER` |
| `PATIENT` | `patient_id` | `VARCHAR(36)` | UUID v4 | Non-Null | FK to `patients.id` | `METADATA_IDENTIFIER` (Patient Grouping Key) |
| `PROVIDER` | `doctor_id` | `VARCHAR(36)` | UUID v4 | Non-Null | FK to `users.id` (Attending clinician) | `METADATA_IDENTIFIER` |
| `ENCOUNTERCLASS` | `encounter_type` | `VARCHAR(32)` | `OUTPATIENT`, `INPATIENT`, `EMERGENCY`, `TELEHEALTH` | Non-Null | Standard clinical setting enum | `PREDICTOR_CATEGORICAL` |
| Derived | `status` | `VARCHAR(32)` | `SCHEDULED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED` | Non-Null | Encounter workflow status | `AUDIT_GOVERNANCE` |
| `REASONDESCRIPTION` | `chief_complaint` | `VARCHAR(512)` | Text | Nullable | Presenting medical reason or symptoms | `PREDICTOR_CATEGORICAL` / NLP |
| `START` | `started_at` | `TIMESTAMPTZ` | UTC Timestamp | Non-Null | Clinical contact admission/start | `PREDICTOR_TEMPORAL` (Index Event Timestamp) |
| `STOP` | `ended_at` | `TIMESTAMPTZ` | UTC Timestamp | Nullable | Discharge timestamp; duration $\ge 0$ | `PREDICTOR_NUMERIC` (Length of Stay) |
| `BASE_ENCOUNTER_COST` | `base_cost` | `NUMERIC(10,2)` | USD ($) | Nullable | Base encounter fee | `PREDICTOR_NUMERIC` (Economic resource intensity) |
| `TOTAL_CLAIM_COST` | `total_claim_cost`| `NUMERIC(10,2)` | USD ($) | Nullable | Total billed insurance claim | `PREDICTOR_NUMERIC` |

---

## 4. Entity: Clinical Conditions & Diagnoses (`conditions.csv` -> `conditions` table)

Records acute diagnoses, chronic illnesses, and medical comorbidities mapped to SNOMED-CT and ICD-10.

| Source Column | DB Column | Physical Type | Units / Range | Null Semantics | Clinical Validity Rules | ML Suitability |
|:---|:---|:---|:---|:---|:---|:---|
| Derived | `id` | `VARCHAR(36)` | UUID v4 | Non-Null | Primary key | `METADATA_IDENTIFIER` |
| `PATIENT` | `patient_id` | `VARCHAR(36)` | UUID v4 | Non-Null | FK to `patients.id` | `METADATA_IDENTIFIER` |
| `ENCOUNTER` | `encounter_id` | `VARCHAR(36)` | UUID v4 | Nullable | FK to `encounters.id` | `METADATA_IDENTIFIER` |
| `CODE` | `code` | `VARCHAR(64)` | SNOMED-CT / ICD-10 | Non-Null | Standardized ontology code (e.g. `38341003` HTN, `44054006` DM2) | `PREDICTOR_CATEGORICAL` (Comorbidity indicator) |
| `DESCRIPTION` | `description` | `VARCHAR(256)` | Text | Non-Null | Clinically readable diagnosis label | `PREDICTOR_CATEGORICAL` |
| `START` | `diagnosed_at` | `TIMESTAMPTZ` | UTC Timestamp | Non-Null | Date condition was diagnosed | `PREDICTOR_TEMPORAL` (Condition onset/duration) |
| `STOP` | `resolved_at` | `TIMESTAMPTZ` | UTC Timestamp | Nullable | If null, condition is active chronic | `PREDICTOR_CATEGORICAL` (Active vs Historical) |
| Derived | `status` | `VARCHAR(32)` | `ACTIVE`, `RESOLVED`, `INACTIVE` | Non-Null | Derived from presence of `STOP` date | `PREDICTOR_CATEGORICAL` / `TARGET_CANDIDATE` |

---

## 5. Entity: Longitudinal Vital Signs (`observations.csv` [vital-signs] -> `vital_signs` table)

Serial physiological measurements tracked across clinical encounters.

| Parameter | DB Column | Physical Type | Standard Unit | Physiologic Plausibility Range | Critical Crisis Thresholds | ML Suitability |
|:---|:---|:---|:---|:---|:---|:---|
| **Systolic BP** | `systolic_bp` | `INTEGER` | $\text{mmHg}$ | $[50, 260]$ | $\ge 180 \text{ (Crisis)}$, $\le 60 \text{ (Shock)}$ | `PREDICTOR_NUMERIC` |
| **Diastolic BP** | `diastolic_bp` | `INTEGER` | $\text{mmHg}$ | $[30, 150]$ | $\ge 120 \text{ (Crisis)}$, $\le 40 \text{ (Shock)}$ | `PREDICTOR_NUMERIC` |
| **Heart Rate** | `heart_rate` | `INTEGER` | $\text{beats/min}$ | $[30, 220]$ | $\ge 150 \text{ (Severe Tachy)}$, $< 50 \text{ (Brady)}$ | `PREDICTOR_NUMERIC` |
| **Respiratory Rate** | `respiratory_rate` | `INTEGER` | $\text{breaths/min}$ | $[6, 60]$ | $\ge 24 \text{ (Tachypnea)}$, $\le 8 \text{ (Hypovent)}$ | `PREDICTOR_NUMERIC` |
| **Temperature** | `temperature_c` | `FLOAT` | $^{\circ}\text{C}$ | $[32.0, 44.0]$ | $\ge 42.0 \text{ (Hyperpyrexia)}$, $\le 35.0 \text{ (Hypo)}$ | `PREDICTOR_NUMERIC` |
| **Oxygen Saturation**| `oxygen_saturation` | `FLOAT` | $\%$ | $[60.0, 100.0]$ | $\le 90.0 \text{ (Hypoxemia)}$, $\le 80.0 \text{ (Critical)}$ | `PREDICTOR_NUMERIC` |
| **Physical BMI** | `bmi` | `FLOAT` | $\text{kg/m}^2$ | $[10.0, 65.0]$ | $\ge 50.0 \text{ (Extreme Obese)}$, $\le 14.0 \text{ (Under)}$ | `PREDICTOR_NUMERIC` |
| **Blood Glucose** | `blood_glucose` | `FLOAT` | $\text{mg/dL}$ | $[20.0, 800.0]$ | $\ge 250.0 \text{ (Severe Hyper)}$, $\le 60.0 \text{ (Hypo)}$ | `PREDICTOR_NUMERIC` |
| **Quality Flags** | `quality_flags` | `VARCHAR(256)` | Semicolon-delimited | Text | Non-destructive tags (e.g. `OUT_OF_BOUNDS: HR 240`) | `AUDIT_GOVERNANCE` / Data Cleaning |
| **Recorded At** | `recorded_at` | `TIMESTAMPTZ` | UTC Timestamp | Non-Null | Chronological timestamp of observation | `PREDICTOR_TEMPORAL` (Serial vital sequence) |

> [!IMPORTANT]
> **Separation of Physical BMI vs BMI Percentiles:** Synthea encodes both physical continuous BMI ($\text{kg/m}^2$, LOINC `39156-5`) and pediatric growth chart percentiles ($\%$, LOINC `77606-2`). In the MediVora AI pipeline, pediatric percentiles are strictly segregated and NEVER mixed into the physical continuous BMI distribution.

---

## 6. Entity: Laboratory Orders & Results (`observations.csv` [laboratory] -> `lab_orders`, `lab_results` tables)

Quantitative and qualitative clinical pathology assays ordered by physicians and processed by laboratories.

### 6.1 Lab Orders (`lab_orders`)
| DB Column | Physical Type | Null Semantics | Description | ML Suitability |
|:---|:---|:---|:---|:---|
| `id` | `VARCHAR(36)` | Non-Null | Order UUID | `METADATA_IDENTIFIER` |
| `encounter_id` | `VARCHAR(36)` | Non-Null | FK to `encounters.id` | `METADATA_IDENTIFIER` |
| `patient_id` | `VARCHAR(36)` | Non-Null | FK to `patients.id` | `METADATA_IDENTIFIER` (Patient Key) |
| `ordered_by` | `VARCHAR(36)` | Non-Null | FK to `users.id` (Ordering Physician) | `AUDIT_GOVERNANCE` |
| `status` | `VARCHAR(32)` | Non-Null | `PENDING`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED` | `AUDIT_GOVERNANCE` |
| `ordered_at` | `TIMESTAMPTZ` | Non-Null | Work order placement timestamp | `PREDICTOR_TEMPORAL` |

### 6.2 Lab Results (`lab_results`)
| DB Column | Physical Type | Standard Units | Reference Range | Clinical Significance | ML Suitability |
|:---|:---|:---|:---|:---|:---|
| `id` | `VARCHAR(36)` | — | — | Result UUID | `METADATA_IDENTIFIER` |
| `order_id` | `VARCHAR(36)` | — | — | FK to `lab_orders.id` | `METADATA_IDENTIFIER` |
| `test_name` | `VARCHAR(140)` | Text | LOINC / Canonical Name | Assay name (e.g., Potassium, Glucose, HbA1c) | `PREDICTOR_CATEGORICAL` |
| `category` | `VARCHAR(64)` | Text | Biochemistry, Hematology, etc. | Lab department | `PREDICTOR_CATEGORICAL` |
| `result_value` | `VARCHAR(90)` | Text / Numeric | Varies by test | Quantitative measurement or qualitative detection | `PREDICTOR_NUMERIC` / `PREDICTOR_CATEGORICAL` |
| `unit` | `VARCHAR(45)` | Text | $\text{mmol/L}, \text{mg/dL}, \%, \text{g/dL}$ | Measurement unit | Semantic Unit Consistency |
| `ref_low` | `FLOAT` | Same as unit | Clinical normative lower bound | Lower bound of normal distribution | Baseline Normal Range |
| `ref_high` | `FLOAT` | Same as unit | Clinical normative upper bound | Upper bound of normal distribution | Baseline Normal Range |
| `is_abnormal` | `BOOLEAN` | `TRUE` / `FALSE` | Result outside $[ref\_low, ref\_high]$ | Pathological abnormality flag | `TARGET_CANDIDATE` / `PREDICTOR_CATEGORICAL` |
| `is_critical` | `BOOLEAN` | `TRUE` / `FALSE` | Immediate life-threatening boundary | Crisis pathology alert flag | `TARGET_CANDIDATE` |

---

## 7. Entity: Allergies & Intolerances (`allergies.csv` -> `allergies` table)

Captures immunologic hypersensitivities and adverse drug reactions.

| Source Column | DB Column | Physical Type | Standard Enums | Clinical Semantics | ML Suitability |
|:---|:---|:---|:---|:---|:---|
| `DESCRIPTION` | `allergen` | `VARCHAR(256)` | Text | Causative substance (e.g. Penicillin, Peanuts, Pollen) | `PREDICTOR_CATEGORICAL` (Drug safety contraindication) |
| `TYPE` | `allergy_type` | `VARCHAR(64)` | `DRUG`, `FOOD`, `ENVIRONMENTAL`, `BIOLOGICAL` | Hypersensitivity classification | `PREDICTOR_CATEGORICAL` |
| `SEVERITY1` | `severity` | `VARCHAR(32)` | `MILD`, `MODERATE`, `SEVERE`, `LIFE_THREATENING` | Clinical reaction severity | `PREDICTOR_CATEGORICAL` / Risk Factor |
| `DESCRIPTION1` | `reaction` | `VARCHAR(256)` | Text | Clinical manifestation (e.g. Urticaria, Anaphylaxis) | `PREDICTOR_CATEGORICAL` |
| `START` | `diagnosed_at` | `TIMESTAMPTZ` | UTC Timestamp | First documented occurrence | `PREDICTOR_TEMPORAL` |

---

## 8. Entity: Medications & Prescriptions (`medications.csv` -> `prescriptions`, `prescription_items` tables)

Longitudinal pharmacotherapy, active drug therapy, and outpatient dispenses.

| Source Column | DB Column | Physical Type | Standard Enums | Description | ML Suitability |
|:---|:---|:---|:---|:---|:---|
| `DESCRIPTION` | `medication_name` | `VARCHAR(256)` | RxNorm / Brand | Generic/Brand pharmaceutical name | `PREDICTOR_CATEGORICAL` (Active therapeutic regimen) |
| Derived | `dosage` | `VARCHAR(128)` | Text | Strength and unit (e.g. 10 mg, 500 mg) | `PREDICTOR_CATEGORICAL` |
| Derived | `frequency` | `VARCHAR(128)` | Text | Dosing schedule (e.g. Once daily, BID, PRN) | `PREDICTOR_CATEGORICAL` |
| `START` | `started_at` | `TIMESTAMPTZ` | UTC Timestamp | Prescription start date | `PREDICTOR_TEMPORAL` |
| `STOP` | `ended_at` | `TIMESTAMPTZ` | UTC Timestamp | Discontinuation or completion date | `PREDICTOR_TEMPORAL` (Therapy duration) |
| `DISPENSES` | `dispenses` | `INTEGER` | Discrete count | Total medication refills dispensed | `PREDICTOR_NUMERIC` (Adherence proxy) |
| `TOTALCOST` | `total_cost` | `NUMERIC(10,2)` | USD ($) | Total pharmaceutical cost | `PREDICTOR_NUMERIC` |

---

## 9. Entity: Clinical Procedures (`procedures.csv`)

Surgical, diagnostic, and therapeutic interventions performed during encounters.

| Source Column | Physical Type | Coding System | Description | ML Suitability |
|:---|:---|:---|:---|:---|
| `CODE` | `VARCHAR(64)` | SNOMED-CT | Standard procedural ontology code | `PREDICTOR_CATEGORICAL` (Invasive intervention history) |
| `DESCRIPTION` | `VARCHAR(256)` | Text | Clinically readable procedure name | `PREDICTOR_CATEGORICAL` |
| `START` | `TIMESTAMPTZ` | UTC Timestamp | Procedure initiation timestamp | `PREDICTOR_TEMPORAL` |
| `STOP` | `TIMESTAMPTZ` | UTC Timestamp | Procedure termination timestamp | `PREDICTOR_NUMERIC` (Procedure duration) |
| `BASE_COST` | `NUMERIC(10,2)` | USD ($) | Facility procedural charge | `PREDICTOR_NUMERIC` |

---

## 10. Entity: Care Plans (`careplans.csv`)

Longitudinal management regimens and treatment goals for complex chronic conditions.

| Source Column | Physical Type | Coding System | Description | ML Suitability |
|:---|:---|:---|:---|:---|
| `CODE` | `VARCHAR(64)` | SNOMED-CT | Care plan protocol classification code | `PREDICTOR_CATEGORICAL` (Chronic care protocol enrollment) |
| `DESCRIPTION` | `VARCHAR(256)` | Text | Protocol name (e.g., Diabetes self-management, Heart failure protocol) | `PREDICTOR_CATEGORICAL` |
| `START` | `TIMESTAMPTZ` | UTC Timestamp | Care plan commencement | `PREDICTOR_TEMPORAL` |
| `STOP` | `TIMESTAMPTZ` | UTC Timestamp | Care plan completion / goal achievement | `PREDICTOR_TEMPORAL` |
| `REASONDESCRIPTION` | `VARCHAR(256)` | Text | Clinical indication necessitating care plan | `PREDICTOR_CATEGORICAL` |

---

## 11. Data Leakage Prevention Guidelines for ML Feature Pipelines

1. **Prediction Timestamp Horizon ($T_{\text{pred}}$):**
   - For all prospective clinical predictions, $T_{\text{pred}}$ must be locked to the encounter admission or vital triage timestamp.
   - Any clinical note, lab result, diagnosis, or prescription whose recorded timestamp $t > T_{\text{pred}}$ must be strictly excluded from the predictor vector for that encounter.
2. **Patient-Level Data Isolation:**
   - In longitudinal datasets, multiple encounters and vitals belong to the same patient. Splitting randomly at the row level guarantees that observations from the same patient appear in both train and validation sets, causing catastrophic data leakage and falsely inflated metrics.
   - All dataset partitions must use patient-level hash splitting or `GroupKFold` grouped strictly by `patient_id`.
3. **No Target Contamination:**
   - Diagnostic ICD codes assigned at discharge (e.g. Acute Myocardial Infarction `I21.9`) must never be used as inputs when predicting that same encounter's diagnosis.

