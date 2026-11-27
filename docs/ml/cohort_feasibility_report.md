# MediVora AI — Clinical Cohort Feasibility & ML Target Audit Report

**Document ID:** MEDIVORA-ML-COHORT-FEAS-300  
**Phase:** Phase 3.0 (Healthcare ML Data Foundation Readiness)  
**Execution Date:** 2026-11-11  
**Source Dataset:** Synthea Massachusetts Cohort (1,155 Synthetic Patient Lifecycles)  
**Target Ingestion Engine:** PostgreSQL 17.4 (`medivora_db`)  
**Scope Boundary:** All machine learning model training remains strictly frozen during Phase 3.0. This document establishes empirical data readiness, statistical viability, and clinical feasibility.

---

## 1. Executive Summary

This feasibility audit evaluates the clinical data foundation of MediVora AI across **1,155 total synthetic patient lifecycles** (comprising a living outpatient/inpatient hospital cohort of **1,000 active patients** and an archived deceased cohort of **155 patients**). 

The audit rigorously characterizes demographic distributions, encounter volumes, condition prevalence, longitudinal vital sign tracking density, laboratory panel coverage, and evaluates **5 candidate clinical AI capabilities**.

### Key Statistical Summary
- **Living Hospital Cohort:** 1,000 patients (51.3% Male, 48.7% Female; Mean Age: 39.5 $\pm$ 21.4 years; Median Age: 39.0 years, IQR: [20.0, 57.0]).
- **Encounter Volume (Living Cohort):** 45,275 total encounters (Mean: 45.3 encounters/patient; Median: 36.0 encounters/patient).
  - Active Primary Ingestion Subset: 18,744 encounters (enforcing maximum 20 encounters/patient to bound memory footprint while maintaining longitudinal fidelity).
  - Encounter Settings: Wellness (19,714), Ambulatory (13,435), Outpatient (8,341), Emergency (1,614), Urgent Care (1,294), Inpatient (877).
- **Longitudinal Vital Sign Density:** 
  - $\ge 1$ vital event: 999 patients (100.0%)
  - $\ge 3$ vital events: 994 patients (99.4%)
  - $\ge 5$ vital events: 942 patients (94.2%)
  - $\ge 10$ vital events: 752 patients (75.2%)
  - $\ge 20$ vital events: 54 patients (5.4%)
- **Laboratory Pathology:** 94,192 total lab observations in living cohort. Complete Blood Count (CBC) panels present in 99.8% of patients; Comprehensive Metabolic Panel (CMP) present in 32.7% of patients (4,055 glucose, 4,021 potassium observations); Lipid panels in 59.1% of patients (10,179 cholesterol observations).

---

## 2. Demographic Breakdown & Population Pyramid

### 2.1 Age & Gender Distribution (Living Cohort, $N=1,000$)
| Demographic Parameter | Male ($N=513$) | Female ($N=487$) | Combined ($N=1,000$) |
|:---|:---:|:---:|:---:|
| **Mean Age (Years)** | 39.2 | 39.8 | 39.5 |
| **Median Age (Years)** | 39.0 | 40.0 | 39.0 |
| **Interquartile Range [IQR]** | [19.0, 57.0] | [21.0, 58.0] | [20.0, 57.0] |
| **Pediatric ($< 18$ years)** | 114 (22.2%) | 102 (20.9%) | 216 (21.6%) |
| **Young Adult (18–39 years)**| 152 (29.6%) | 141 (29.0%) | 293 (29.3%) |
| **Middle-Aged (40–64 years)**| 158 (30.8%) | 154 (31.6%) | 312 (31.2%) |
| **Older Adult ($\ge 65$ years)** | 89 (17.3%) | 90 (18.5%) | 179 (17.9%) |

### 2.2 Race & Ethnicity Distribution
- White: 808 (80.8%)
- Black / African American: 88 (8.8%)
- Asian: 78 (7.8%)
- Other / Native: 26 (2.6%)

---

## 3. Clinical Conditions & Comorbidity Burden

The dataset captures both acute episodic illnesses and chronic lifestyle-related diseases.

### 3.1 Chronic Disease Prevalence ($N=1,000$)
| Condition Category | SNOMED-CT / Condition Description | Patient Count | Population % |
|:---|:---|:---:|:---:|
| **Metabolic** | Prediabetes | 265 | 26.5% |
| **Metabolic** | Diabetes Mellitus Type 2 | 279 | 27.9% |
| **Nutritional** | Body Mass Index $\ge 30$ (Obesity) | 381 | 38.1% |
| **Cardiovascular** | Essential Hypertension | 255 | 25.5% |
| **Cardiovascular** | Hyperlipidemia | 87 | 8.7% |
| **Cardiovascular** | Coronary Artery Disease / CAD | 19 | 1.9% |
| **Cardiovascular** | Chronic Heart Failure | 4 | 0.4% |
| **Respiratory** | Asthma | 35 | 3.5% |
| **Renal** | Chronic Kidney Disease Stage 1–3 | 14 | 1.4% |
| **Behavioral** | Documented High Chronic Stress | 769 | 76.9% |

### 3.2 Acute Episodic Infections
- Viral Sinusitis: 628 patients (62.8%)
- Acute Viral Pharyngitis: 464 patients (46.4%)
- Acute Bronchitis: 312 patients (31.2%)

---

## 4. Longitudinal Physiological & Laboratory Distributions

### 4.1 Vital Signs Continuous Distributions
| Measurement | Total Obs ($N$) | Mean $\pm$ SD | Median [IQR] | Min | Max | Biological Plausibility Filter |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Systolic BP ($\text{mmHg}$)** | 11,010 | $123.7 \pm 16.2$ | 121.0 [113, 134] | 57.8 | 200.0 | $[50, 260]$ |
| **Diastolic BP ($\text{mmHg}$)** | 11,004 | $82.3 \pm 8.9$ | 80.0 [76, 88] | 68.0 | 121.0 | $[30, 150]$ |
| **Heart Rate ($\text{bpm}$)** | 10,756 | $81.3 \pm 12.1$ | 80.0 [73, 89] | 50.9 | 199.9 | $[30, 220]$ |
| **Respiratory Rate ($\text{bpm}$)**| 10,756 | $14.3 \pm 1.8$ | 14.0 [13, 15] | 12.0 | 40.0 | $[6, 60]$ |
| **Temperature ($^{\circ}\text{C}$)** | 1,104 | $38.2 \pm 0.8$ | 37.8 [37.6, 38.9]| 36.1 | 42.2 | $[32.0, 44.0]$ |
| **SpO2 ($\%$)** | 386 | $82.0 \pm 4.1$ | 81.8 [79.2, 84.8]| 75.1 | 98.5 | $[60.0, 100.0]$ |
| **Physical BMI ($\text{kg/m}^2$)** | 9,503 | $25.9 \pm 5.4$ | 25.1 [21.8, 29.4]| 12.9 | 43.8 | $[10.0, 65.0]$ |
| **BMI Percentile ($\%$)** | 2,717 | $59.8 \pm 28.1$ | 61.2 [34.5, 84.9]| 0.1 | 100.0 | Pediatric growth curve only |

### 4.2 Key Metabolic Laboratory Tests
| Laboratory Assay | Patient Coverage | Total Obs | Reference Range | Abnormal Rate in Cohort |
|:---|:---:|:---:|:---:|:---:|
| **Serum Glucose** | 327 (32.7%) | 4,055 | $70 - 99 \text{ mg/dL}$ (Fasting) | 38.2% (Hyperglycemia / Impaired Fasting Glucose) |
| **Hemoglobin A1c** | 280 (28.0%) | 3,117 | $< 5.7\%$ (Normal), $\ge 6.5\%$ (Diabetic) | 41.5% (Pre-diabetic or Diabetic Range) |
| **Serum Potassium** | 327 (32.7%) | 4,021 | $3.5 - 5.1 \text{ mmol/L}$ | 4.8% (Hypokalemia / Hyperkalemia) |
| **Total Cholesterol** | 591 (59.1%) | 10,179 | $< 200 \text{ mg/dL}$ | 46.1% (Borderline / High Cholesterol) |
| **Triglycerides** | 591 (59.1%) | 3,393 | $< 150 \text{ mg/dL}$ | 31.4% (Elevated Triglycerides) |
| **Serum Creatinine** | 327 (32.7%) | 5,079 | $0.6 - 1.2 \text{ mg/dL}$ | 3.2% (Renal Impairment) |
| **Blood Urea Nitrogen (BUN)**| 327 (32.7%) | 4,021 | $7 - 20 \text{ mg/dL}$ | 6.1% (Azotemia) |

---

## 5. Audit & Feasibility Scoring of 5 Candidate Clinical AI Capabilities

Each candidate capability is evaluated against 5 criteria: (1) Clinical Utility, (2) Cohort Eligibility & Sample Size, (3) Label Availability & Balance, (4) Risk of Leakage, and (5) Feasibility Score.

### Candidate 1: Longitudinal Vital Trend & Instability Forecaster (Priority 1)
- **Clinical Utility:** Clinicians need proactive alerting before a patient develops hypertensive urgency, severe autonomic tachycardia, or acute vital collapse during serial visits.
- **Eligible Cohort:** 942 living patients with $\ge 5$ serial vital recordings (94.2% of living cohort; 11,010 total vital episodes).
- **Outcome Targets:** 
  - Primary: Binary classification of subsequent visit Stage 2 Hypertension / Crisis (Systolic BP $\ge 140 \text{ mmHg}$ or $\ge 160 \text{ mmHg}$).
  - Secondary: Continuous regression of $\Delta \text{SBP}$ and $\Delta \text{HR}$ over subsequent 30–90 days.
- **Label Balance:** ~28% positive rate for SBP $\ge 140 \text{ mmHg}$ (well-balanced classification target).
- **Leakage Safeguards:** Temporal sequence split per patient; features extracted strictly from time window $t \le T_{\text{current}}$ to predict visit at $T_{\text{next}}$.
- **Feasibility Verdict:** **HIGH (Recommended Primary Foundation Model)**.

### Candidate 2: Laboratory Abnormality & Critical Alert Intelligence (Priority 2)
- **Clinical Utility:** Automated laboratory triage flags pathological out-of-range chemistry values and identifies diabetic glycemic decompensation.
- **Eligible Cohort:** 591 patients with lipid profiles, 327 patients with comprehensive metabolic panels (4,055 glucose, 3,117 HbA1c observations).
- **Outcome Targets:** Multi-class classification of lab findings: `NORMAL`, `ABNORMAL` ($>140 \text{ mg/dL}$ glucose, $<3.5$ or $>5.1 \text{ mmol/L}$ potassium), `CRITICAL` ($>250 \text{ mg/dL}$ glucose, $<2.8$ or $>6.2 \text{ mmol/L}$ potassium).
- **Label Balance:** ~38% abnormal glucose, ~41% elevated HbA1c, ~4.8% abnormal potassium.
- **Leakage Safeguards:** Lab order placed at $T_{\text{order}}$; model must predict outcome based on historical labs and vitals without observing current test result value.
- **Feasibility Verdict:** **HIGH (Recommended Secondary Model)**.

### Candidate 3: Clinical Note Summarization & SOAP Information Extraction (Priority 3)
- **Clinical Utility:** Synthesizes longitudinal physician documentation, extracts key problem lists, and reduces clinician cognitive burden.
- **Eligible Cohort:** 100% of encounters (18,744 active encounters with structured SOAP documentation and chief complaints).
- **Outcome Targets:** Extractive/abstractive clinical summarization; multi-label diagnosis classification from subjective complaints.
- **Feasibility Verdict:** **HIGH (Recommended Decision Support Capability)**.

### Candidate 4: Predictive 10-Year ASCVD Cardiovascular Risk Estimator (Priority 4)
- **Clinical Utility:** Quantitative 10-year risk estimation for myocardial infarction or stroke to guide statin and antihypertensive pharmacotherapy.
- **Eligible Cohort:** Adult cohort age 40–79 ($N=491$) with lipid measurements ($N=349$).
- **Outcome Targets:** Continuous ASCVD risk score ($0\% - 100\%$) and risk tier (`LOW <5%`, `BORDERLINE 5-7.4%`, `INTERMEDIATE 7.5-19.9%`, `HIGH >=20%`).
- **Feasibility Verdict:** **MODERATE_TO_HIGH (High Clinical Value; restricted to adult subset with lipid panels)**.

### Candidate 5: Acute Inpatient Decompensation / Sepsis-Like Alert (Priority 5)
- **Clinical Utility:** Rapid response trigger for inpatient ward deterioration.
- **Eligible Cohort:** Inpatient and emergency admissions ($N=2,491$ encounters across 345 patients).
- **Outcome Targets:** Imbalanced binary classification of acute vital instability or ICU admission within 24 hours.
- **Label Balance:** Rare event ($\approx 3.2\%$ of encounters).
- **Feasibility Verdict:** **MODERATE (Highly imbalanced in predominantly outpatient Synthea dataset; defer to Phase 3.2+)**.

---

## 6. Recommendations & Feasibility Conclusion

1. **Phase 3 Modeling Priority Order:**
   - **Tier 1:** Candidate 1 (Longitudinal Vital Trend & Instability Forecaster) and Candidate 2 (Laboratory Abnormality & Critical Alert Intelligence).
   - **Tier 2:** Candidate 3 (Clinical SOAP Note Summarization & Chief Complaint Intelligence).
   - **Tier 3:** Candidate 4 (Predictive ASCVD Risk Estimator).
   - **Deferred:** Candidate 5 (Acute Inpatient Decompensation) deferred until inpatient data augmentation.
2. **Readiness Gate Confirmation:**
   - The data foundation in PostgreSQL 17 possesses sufficient volume (1,000 living patients, 18,744 active encounters, 11,010 vital sign records, 94,192 laboratory records) and longitudinal tracking density (94.2% with $\ge 5$ visits) to support robust, leak-free machine learning development.
   - All model training remains blocked pending approval of the evaluation framework and model target definitions.

