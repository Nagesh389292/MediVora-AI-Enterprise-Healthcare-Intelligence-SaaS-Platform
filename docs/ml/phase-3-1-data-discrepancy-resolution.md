# MediVora AI — Phase 3.1 Data Discrepancy Reconciliation & Canonical Audit

**Document ID:** MEDIVORA-ML-DATA-RECON-310  
**Phase:** Phase 3.1 (Gate 0 — Clinical Intelligence Data Foundation Reconciliation)  
**Execution Date:** 2026-11-11  
**Source Dataset:** Synthea Massachusetts Cohort (1,155 Total Synthetic Patient Lifecycles)  
**Target Relational Engine:** PostgreSQL 17.4 (`medivora_db`)  
**Status:** Gate 0 Reconciled & Formally Signed Off

---

## 1. Executive Summary & Canonical Audit Matrix

Before implementing the clinical intelligence feature pipelines, this document resolves and reconciles all reported variance between preliminary audits, staging counts, and the curated PostgreSQL database.

Every discrepancy has been traced to its mathematical source, distinguishing between:
1. **Source Raw Data:** Entire unpartitioned dataset across all 1,155 patients (including deceased).
2. **Cohort Partitioning:** The active living hospital cohort of 1,000 patients (`DEATHDATE IS NULL`) vs. the archived deceased cohort of 155 patients.
3. **ETL Staging & Curated Database:** Ingestion thresholds, multi-parameter grouping, and clinical deduplication.

### Canonical Data Pipeline Flow & Inventory
| Clinical Entity | Source Raw (All 1,155 Patients) | Living Cohort (1,000 Patients) | Deceased Cohort (155 Patients) | Curated PostgreSQL DB (`medivora_db`) | Transformation & Selection Rule |
|:---|:---:|:---:|:---:|:---:|:---|
| **Patients** | 1,155 | 1,000 | 155 | **1,000** | Living cohort selected (`DEATHDATE IS NULL`) for active hospital system. |
| **Encounters** | 63,363 | 45,275 | 18,088 | **18,744** | Capped at maximum 20 encounters/patient to bound initial staging volume. |
| **Allergies** | 898 | 840 | 58 | **840** | Deduplicated on `(patient_id, allergen)`. Living cohort coverage. |
| **Vital Observations (Rows)** | 129,564 | 92,468 | 37,096 | — | Raw observation rows categorized as `vital-signs` in CSV. |
| **Systolic BP Readings** | 15,591 | 11,010 | 4,581 | — | Individual SBP observation events across patient histories. |
| **Vital Event Clusters `(Pt, Date)`** | 16,842 | 12,093 | 4,749 | **4,918** | First 5,000 living events requested; 4,918 contained core vitals (82 omitted). |
| **Lab Observations (Rows)** | 132,642 | 94,192 | 38,450 | — | Raw observation rows categorized as `laboratory` in CSV. |
| **Lab Orders & Results** | — | — | — | **350 Orders / 3,659 Results** | Capped at 35 encounters with lab panels (avg 10.5 results/order). |
| **Medication Prescriptions**| 63,475 | 45,392 | 18,083 | **472 Prescriptions** | Active outpatient prescriptions mapped to encounters. |
| **Duplicate Obs Pairs** | **288** | **197** | **91** | **0** (Deduplicated) | Exact duplicate pairs on `(DATE, PATIENT, ENCOUNTER, CODE, VALUE, UNITS)`. |
| **Physical Continuous BMI** | **12,233** | **9,503** | **2,730** | Curated into vitals | LOINC `39156-5` (`kg/m2`). Strictly segregated from percentiles. |
| **BMI Percentiles** | **2,884** | **2,717** | **167** | Excluded from physical BMI | LOINC `77606-2` (`%`). Pediatric growth percentiles only. |

---

## 2. Deep Dive Reconciliation of Key Discrepancies

### 2.1 Discrepancy 1: Vital Sign Counts (3,759 vs 5,000 vs 4,918)
- **Investigation:**
  - In Phase 2.1 staging, an earlier ETL revision joined vitals strictly against the already-ingested encounter IDs before encounter grouping, resulting in **3,759** vitals.
  - In the Phase 2.2.1 / 3.0 configuration, the ETL pipeline requested `max_vitals = 5000` unique `(PATIENT, DATE)` event clusters:
    ```python
    unique_vital_events = vitals_df[["PATIENT", "DATE"]].drop_duplicates().head(5000)
    ```
  - When evaluated through the `DataQualityEngine`, exactly **4,918 events** contained at least one of the 8 tracked physiological parameters (Systolic BP, Diastolic BP, Heart Rate, Respiratory Rate, Temperature, SpO2, continuous Physical BMI, or Blood Glucose).
  - Exactly **82 events** contained *only* non-vital observations categorized as `vital-signs` by Synthea:
    - `Pain severity - 0-10 verbal numeric rating [Score] - Reported`
    - `Mean blood pressure` (precomputed single value without SBP/DBP components)
  - Because these 82 events contained none of the 8 core physiological metrics, they produced an empty vital record and were skipped.
  - **Reconciliation Verdict:** $4,918 \text{ valid vital records} + 82 \text{ non-core events} = 5,000 \text{ requested events}$. The 4,918 count is canonical and mathematically verified.

---

### 2.2 Discrepancy 2: The "11,010 Vital Episodes" Reported in Cohort Audit
- **Investigation:**
  - In `docs/ml/cohort_feasibility_report.md`, Section 4.1 listed `11,010` under Systolic Blood Pressure.
  - A query against `observations.csv` confirms:
    - Total rows with `DESCRIPTION == 'Systolic Blood Pressure'` across all 1,155 patients: **15,591**.
    - Total rows with `DESCRIPTION == 'Systolic Blood Pressure'` in the 1,000 living cohort: **11,010**.
  - **Clarification:** "11,010 vital episodes" is the **raw epidemiological count of clinical blood pressure measurements** across the entire longitudinal history of the 1,000 living patients.
  - It is **not** a database row count in PostgreSQL; the PostgreSQL database holds the curated operational subset of **4,918 multi-parameter vital records** (capped by ETL `max_vitals=5000`).
  - **Reconciliation Verdict:** Terminology updated to prevent ambiguity:
    - *Raw Clinical SBP Observations in Source:* 11,010
    - *Distinct Longitudinal Vital Clusters in Source:* 12,093
    - *Curated Database Vital Records in PostgreSQL:* 4,918

---

### 2.3 Discrepancy 3: Duplicate Observation Pairs (288 vs 197)
- **Investigation:**
  - Evaluated exact duplicate observation rows using subset: `["DATE", "PATIENT", "ENCOUNTER", "CODE", "VALUE", "UNITS"]`.
  - **Across all 1,155 patients (545,785 rows):** Exactly **288** duplicate observation rows.
  - **Across the 1,000 living cohort (388,592 rows):** Exactly **197** duplicate observation rows.
  - **Across the 155 deceased cohort (157,193 rows):** Exactly **91** duplicate observation rows.
  - Mathematical identity:
    $$197 \text{ (Living)} + 91 \text{ (Deceased)} = 288 \text{ (Total Exact Duplicates)}$$
  - **Reconciliation Verdict:** The earlier report audited the unpartitioned 1,155 patient CSV (288 duplicates), while the latest PostgreSQL ETL audited the 1,000 living hospital cohort (197 duplicates). Both figures are correct in their respective cohort contexts.

---

### 2.4 Discrepancy 4: Physical BMI (12,233 vs 9,503) and BMI Percentiles (2,884 vs 2,717)
- **Investigation:**
  - In `observations.csv`:
    - `Body Mass Index` (LOINC `39156-5`, unit `kg/m2`):
      - Total across all 1,155 patients: **12,233**
      - Total in 1,000 living cohort: **9,503**
      - Total in 155 deceased cohort: **2,730** ($9,503 + 2,730 = 12,233$)
    - `Body mass index (BMI) [Percentile] Per age and gender` (LOINC `77606-2`, unit `%`):
      - Total across all 1,155 patients: **2,884**
      - Total in 1,000 living cohort: **2,717**
      - Total in 155 deceased cohort: **167** ($2,717 + 167 = 2,884$)
  - **Reconciliation Verdict:** 12,233 and 2,884 represent the global unpartitioned file; 9,503 and 2,717 represent the living hospital cohort. The two metrics are strictly segregated by LOINC code to prevent mixing percentages with physical $\text{kg/m}^2$.

---

### 2.5 Discrepancy 5: Extreme Temperatures (42.2°C) and Low SpO2 (75.1%) vs 100% Biological Plausibility Compliance
- **Investigation:**
  - The latest report claimed "100% biological plausibility compliance".
  - In `DataQualityEngine`:
    - Biological plausibility bounds are wide envelopes designed to catch corrupted records, corrupted encodings, or sensor disconnects:
      - Temperature: $[32.0, 44.0]^{\circ}\text{C}$
      - SpO2: $[60.0, 100.0]\%$
    - A temperature of **42.2°C** falls within $[32.0, 44.0]$, so it passed the sanity filter as a physically possible human body temperature (it is not 0°C or 500°C).
    - An SpO2 of **75.1%** falls within $[60.0, 100.0]$, so it passed as a physically possible arterial saturation (it is not -10% or 200%).
  - **Critical Clinical Distinction:**
    - **Biological Plausibility Filter:** Identifies whether a measurement is physical reality vs. corrupted data artifact.
    - **Clinical Crisis / Extreme Pathology Boundaries:** Identifies life-threatening patient decompensation:
      - Temperature $\ge 42.0^{\circ}\text{C}$: **Hyperpyrexia Crisis Alert** (extreme febrile encephalopathy risk).
      - Temperature $\le 35.0^{\circ}\text{C}$: **Hypothermia Alert**.
      - SpO2 $\le 80.0\%$: **Critical Hypoxemia Alert** (impending respiratory arrest).
      - SpO2 $\le 90.0\%$: **Hypoxemia Alert**.
  - **Reconciliation Verdict:** Extreme measurements are **NEVER discarded, imputed, or smoothed**. They are 100% preserved in the database, flagged with non-destructive data quality tags (`quality_flags`), and promoted to the clinical alert notification system.

---

## 3. Summary of Gate 0 Reconciliation

| Discrepancy Question | Resolution Summary | Status |
|:---|:---|:---:|
| **3,759 vs 5,000 vs 4,918 Vitals** | 5,000 clusters requested; 4,918 had core vitals; 82 had only pain/mean BP. 3,759 was earlier join logic. | **RESOLVED** |
| **11,010 Vital Episodes** | Raw count of SBP observation rows across 1,000 living patients. Curated DB has 4,918 records. | **RESOLVED** |
| **288 vs 197 Duplicate Pairs** | 288 in all 1,155 patients; 197 in 1,000 living cohort ($197 + 91 = 288$). Exact match. | **RESOLVED** |
| **Physical BMI & Percentile Counts**| 12,233 & 2,884 in all 1,155 patients; 9,503 & 2,717 in living cohort. Strict LOINC separation. | **RESOLVED** |
| **Extreme Temp/SpO2 Plausibility** | Plausibility is $[32-44^{\circ}\text{C}]$ & $[60-100\%]$; 42.2°C & 75.1% are critical crisis states, preserved and alerted. | **RESOLVED** |

Gate 0 is fully resolved. MediVora AI is authorized to proceed with Phase 3.1 implementation.

