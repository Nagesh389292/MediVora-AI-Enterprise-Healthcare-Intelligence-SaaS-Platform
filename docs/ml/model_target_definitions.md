# MediVora AI — Machine Learning Model Target Definitions & Feature Specifications

**Document ID:** MEDIVORA-ML-TARGET-DEF-300  
**Version:** 1.0.0  
**Phase:** Phase 3.0 (Healthcare ML Data Foundation Readiness)  
**Status:** Pre-Training Specification & Architecture Gate  
**Execution Guardrail:** Model training is strictly frozen during Phase 3.0. This document establishes formalized mathematical specifications and governance protocols for all downstream ML development.

---

## 1. Overview & Machine Learning Architecture Governance

To ensure patient safety, regulatory compliance, and mathematical validity, all machine learning models in MediVora AI must adhere to the **Physician-in-the-Loop Clinical AI Protocol**:
1. **Decision Support Exclusivity:** All predictive models function strictly as clinical decision support. No model can autonomously modify medication dosages, alter orders, or issue diagnoses without explicit attending physician verification and sign-off.
2. **Zero Patient Leakage:** Patient splits must be strictly segregated by patient ID using `GroupKFold` or cryptographic patient hash partitioning. No patient's records may span across training, validation, and test partitions.
3. **Strict Temporal Horizon ($T_{\text{pred}}$):** All features must be computed from records with timestamps $t \le T_{\text{pred}}$. Future records ($t > T_{\text{pred}}$) are strictly masked during training and inference.
4. **Physiologic Plausibility Enforcement:** Input features must pass configurable physiological plausibility boundaries before model consumption.

---

## 2. Priority 1 Model: Longitudinal Vital Trend & Instability Forecaster

### 2.1 Clinical Problem & Workflow Integration
- **Clinical Indication:** Early warning of impending hypertensive urgency/crisis, autonomic instability, or acute decompensation during outpatient follow-up.
- **Workflow Integration:** Rendered as an interactive trend trajectory and 30–90 day risk forecast on the clinician's Patient Longitudinal Chart view. Provides proactive recommendations for antihypertensive titration or ambulatory blood pressure monitoring (ABPM).

### 2.2 Population Definition
- **Inclusion Criteria:**
  - Living cohort patients ($N=1,000$).
  - Minimum of $\ge 3$ historical clinical encounters with documented vital signs prior to index timestamp $T_{\text{pred}}$.
  - Age $\ge 18$ at index prediction timestamp.
- **Exclusion Criteria:**
  - Deceased patients (filtered to active living cohort).
  - Encounters with missing both Systolic and Diastolic Blood Pressure.

### 2.3 Prediction Timestamps & Horizon
- **Index Prediction Timestamp ($T_{\text{pred}}$):** The start timestamp of the current encounter ($E_k$).
- **Observation Window:** Longitudinal lookback $[T_{\text{pred}} - 3 \text{ years}, T_{\text{pred}}]$.
- **Prediction Horizon:** Subsequent encounter ($E_{k+1}$) occurring within $[T_{\text{pred}} + 14 \text{ days}, T_{\text{pred}} + 365 \text{ days}]$.

### 2.4 Mathematical Target Definitions
1. **Primary Target (Binary Classification — Stage 2 Hypertension / Crisis):**
   $$Y_{\text{HTN\_Crisis}} = \begin{cases} 1 & \text{if } \text{SBP}_{k+1} \ge 140 \text{ mmHg} \lor \text{DBP}_{k+1} \ge 90 \text{ mmHg} \\ 0 & \text{otherwise} \end{cases}$$
2. **Secondary Target (Continuous Regression — SBP Trajectory):**
   $$Y_{\Delta\text{SBP}} = \text{SBP}_{k+1} - \text{SBP}_k \quad (\text{mmHg})$$

### 2.5 Predictor Feature Space ($\mathbf{X}$)
- **Demographics:** Age at $T_{\text{pred}}$, Biological Sex, Race, BMI ($\text{kg/m}^2$).
- **Current Vital Signs (at $T_{\text{pred}}$):** $\text{SBP}_k$, $\text{DBP}_k$, $\text{HR}_k$, $\text{RR}_k$, Pulse Pressure ($\text{SBP}_k - \text{DBP}_k$), Mean Arterial Pressure ($\text{MAP} = \text{DBP}_k + \frac{1}{3}(\text{SBP}_k - \text{DBP}_k)$).
- **Historical Longitudinal Features:**
  - Rolling mean, standard deviation, and slope ($\frac{d\text{SBP}}{dt}$) over previous 3 visits.
  - Number of historical hypertensive readings ($\text{SBP} \ge 140$).
  - Elapsed days since last encounter ($\Delta t_{k, k-1}$).
- **Comorbidities & Medications (prior to $T_{\text{pred}}$):**
  - Active diagnoses of Essential Hypertension, Diabetes Mellitus, Chronic Kidney Disease.
  - Active prescriptions for ACE inhibitors, ARBs, Beta-blockers, Calcium channel blockers, or Thiazide diuretics.

### 2.6 Missing Data Handling
- **Vital Signs:** Forward fill with exponential time decay ($e^{-\lambda \Delta t}$ where half-life is 180 days) coupled with explicit missingness binary indicator flags ($M_{\text{SBP}} \in \{0, 1\}$).
- **Physical BMI:** Median imputation within age/sex strata paired with missingness indicator.

---

## 3. Priority 2 Model: Laboratory Abnormality & Critical Alert Intelligence

### 3.1 Clinical Problem & Workflow Integration
- **Clinical Indication:** Automated laboratory triage flags pathological out-of-range chemistry values and identifies diabetic glycemic decompensation.
- **Workflow Integration:** Triggers proactive visual alerts in the Diagnostics & Lab Order workflow, prompting the clinician to review abnormal findings and order confirmatory panels.

### 3.2 Population Definition
- **Inclusion Criteria:**
  - Patients with ordered metabolic lab panels (Serum Glucose, HbA1c, Serum Potassium, Serum Creatinine).
  - Minimum of 1 prior documented clinical encounter.
- **Exclusion Criteria:**
  - Lab records with missing or corrupted result units.

### 3.3 Prediction Timestamps & Horizon
- **Index Prediction Timestamp ($T_{\text{pred}}$):** Work order placement timestamp (`lab_orders.ordered_at`).
- **Observation Window:** All patient records prior to order placement ($t < T_{\text{pred}}$).
- **Prediction Horizon:** Verification of the ordered lab test result ($T_{\text{result}}$).

### 3.4 Mathematical Target Definitions
- **Multi-Class Abnormality Target ($Y_{\text{Lab}}$):**
  $$Y_{\text{Lab}} = \begin{cases} 
  \text{NORMAL} & \text{if } \text{Result} \in [\text{Ref}_{\text{low}}, \text{Ref}_{\text{high}}] \\ 
  \text{ABNORMAL} & \text{if } \text{Result} \notin [\text{Ref}_{\text{low}}, \text{Ref}_{\text{high}}] \land \text{Result} \text{ within non-critical range} \\ 
  \text{CRITICAL} & \text{if } \text{Glucose} > 250 \text{ mg/dL} \lor \text{Potassium} < 2.8 \lor \text{Potassium} > 6.2 \text{ mmol/L}
  \end{cases}$$

### 3.5 Predictor Feature Space ($\mathbf{X}$)
- **Demographics:** Age, Sex, BMI.
- **Most Recent Prior Vitals:** SBP, DBP, BMI, Heart Rate.
- **Prior Lab Trajectory:** Historical baseline mean and last observed value for the target assay.
- **Active Diagnoses:** Diabetes Mellitus Type 2, Chronic Kidney Disease, Hyperlipidemia.
- **Active Pharmacotherapy:** Insulin, Metformin, Sulfonylureas, Diuretics, ACE inhibitors.

---

## 4. Priority 3 Model: Clinical Note Summarization & Chief Complaint Intelligence

### 4.1 Clinical Problem & Workflow Integration
- **Clinical Indication:** Physician documentation burden causes clinical burnout and cognitive overload. Extracting salient subjective findings and objective evidence streamlines chart reviews.
- **Workflow Integration:** Embedded directly into the Encounter Creation & SOAP Documentation modal to synthesize draft clinical summaries for physician sign-off.

### 4.2 Population Definition
- **Inclusion Criteria:** All 18,744 active clinical encounters with completed SOAP documentation.

### 4.3 Task Formulation & Target Definitions
1. **Extractive / Abstractive Summarization:** Generating a concise 2–3 sentence clinical synthesis from Subjective, Objective, Assessment, and Plan fields.
2. **Chief Complaint Classification:** Mapping raw complaint text to standard ICD-10 diagnostic chapter categories.

---

## 5. Priority 4 Model: 10-Year ASCVD Cardiovascular Risk Estimator

### 5.1 Clinical Problem & Workflow Integration
- **Clinical Indication:** Atherosclerotic Cardiovascular Disease (ASCVD) primary prevention risk stratification according to AHA/ACC guidelines.
- **Workflow Integration:** Displays patient risk percentage (0–100%) and AHA/ACC risk category (Low, Borderline, Intermediate, High) on the Patient Longitudinal Overview.

### 5.2 Population Definition
- **Inclusion Criteria:** Adults aged 40–79 with documented SBP and lipid profile (Total Cholesterol, HDL).

### 5.3 Target Definition
- **AHA/ACC Pooled Cohort Equations:**
  $$\text{Risk}_{\text{ASCVD}} = 1 - S_{10}^{\exp\left(\sum \beta_i X_i - \text{Mean}(\beta X)\right)}$$
  Where predictors $X_i$ include $\ln(\text{Age})$, $\ln(\text{Total Cholesterol})$, $\ln(\text{HDL})$, $\ln(\text{SBP treated/untreated})$, Smoking status, and Diabetes status.

---

## 6. Data Leakage Prevention Matrix

| Potential Leakage Vector | Mechanism of Failure | Mandated MediVora AI Prevention Protocol |
|:---|:---|:---|
| **Patient Overlap Across Splits** | Same patient's visits distributed between Train and Test sets. | Strict `GroupKFold` / cryptographic patient ID hashing. Zero patient overlap permitted. |
| **Lookahead Bias (Future Information)** | Features constructed using data recorded after $T_{\text{pred}}$ (e.g. lab result used to predict encounter admission). | All feature pipelines accept an explicit parameter $T_{\text{pred}}$; SQL queries enforce `WHERE recorded_at <= :t_pred`. |
| **Discharge Coding Contamination** | Using discharge ICD-10 codes assigned at encounter end to predict admission conditions. | Discharge diagnoses are strictly masked; only pre-existing chronic conditions diagnosed prior to $T_{\text{pred}}$ are accessible. |
| **Target Leakage via Order Timestamps**| An emergency order for Troponin implies myocardial infarction before the test result arrives. | Tests are modeled from baseline physiological state, not procedural order heuristics alone. |
| **BMI Percentile Contamination** | Mixing pediatric growth percentiles (0–100%) into physical BMI ($\text{kg/m}^2$). | Strict LOINC segregation in ETL (`39156-5` only for continuous physical BMI). |

