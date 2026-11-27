# MediVora AI — Allergy Data Quality & Safety Specification

**Document ID:** MEDIVORA-ALLERGY-DQ-001  
**Audit Baseline:** `ml/synthea/output/csv/allergies.csv` (898 records) & `patients.csv` (1,155 records)  
**Classification:** Patient Safety, Medication Reconciliation & Clinical Decision Support (CDS)  
**Author:** MediVora AI Clinical Safety Committee  
**Date:** November 2026  

---

## 1. Clinical Context & Patient Safety Mandate

In enterprise Electronic Health Record (EHR) platforms and clinical decision support systems, allergy documentation is a **Tier-1 patient safety asset**. 

A critical error common in naive healthcare implementations is assuming that **absence of an allergy record equals absence of an allergy**. 

In real clinical practice:
- A patient with no recorded allergies in the database may have life-threatening anaphylaxis to Penicillin that has simply never been documented, or they may be an unconscious trauma patient whose history cannot be obtained.
- Conversely, a patient may have undergone a formal allergy screening and explicitly confirmed **"No Known Drug Allergies" (NKDA)**.

Treating unrecorded allergy status as "allergy-free" creates severe clinical liability. If a physician prescribes an antibiotic assuming the patient has "no allergies" simply because no allergy row exists in a database table, anaphylactic shock and death can occur.

---

## 2. Synthea Allergy Dataset Audit Findings

Our empirical audit of the Synthea dataset (`allergies.csv` and `patients.csv`) revealed the following distribution:

| Metric | Measured Value | Clinical Interpretation |
| :--- | :--- | :--- |
| **Total Patient Population** | **1,155** | Total lifecycles generated |
| **Total Allergy Records** | **898** | Recorded allergy events |
| **Patients with ≥ 1 Recorded Allergy** | **187** (16.19%) | Patients with confirmed active allergies |
| **Patients with Zero Allergy Records** | **968** (83.81%) | **Allergy status unreconciled / undocumented** |
| **Allergy Stop Date Null Percentage** | **100.00%** | **Valid clinical characteristic** (chronic/lifelong conditions) |
| **Referential Integrity Violations** | **0** | 100% of allergy records map to existing valid patients |

### 2.1 Top Documented Allergens in Synthea Population
The 898 allergy records represent common environmental, respiratory, and substance allergies:
1. **Mold (organism):** 112 records (12.47%)
2. **Animal dander (substance):** 110 records (12.25%)
3. **Grass pollen (substance):** 86 records (9.58%)
4. **House dust mite (organism):** 85 records (9.47%)
5. **Tree pollen (substance):** 84 records (9.35%)
6. **Drug Allergies (Penicillin, Sulfa, NSAIDs):** 76 records (8.46%)
7. **Food Allergies (Peanuts, Eggs, Shellfish):** 62 records (6.90%)

### 2.2 Analysis of Missing Stop Dates (100% Null)
Every single row in `allergies.csv` has a null `STOP` column. 

**Clinical Assessment:** This is **not a data quality defect**. Unlike bacterial infections or acute fracture encounters that resolve and have definitive end dates, immunologic IgE-mediated hypersensitivities (such as penicillin allergy, peanut allergy, or allergic rhinitis) are generally lifelong conditions. Standard HL7 FHIR and FHIR US Core specifications classify allergy records with null stop dates as `active` / `unresolved`, which correctly models chronic hypersensitivity.

---

## 3. The Four Explicit Allergy Status Categories

To eliminate ambiguity and enforce medication safety, MediVora AI establishes four distinct, mutually exclusive clinical states for patient allergy documentation:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                    MEDIVORA AI ALLERGY STATUS TAXONOMY                       │
├──────────────────────────┬───────────────────────────────────────────────────┤
│ Status Category          │ Clinical Meaning & CDS Action                     │
├──────────────────────────┼───────────────────────────────────────────────────┤
│ 1. KNOWN_ALLERGY         │ Patient has ≥ 1 verified active allergy.          │
│                          │ CDS blocks contraindicated drugs with alerts.     │
├──────────────────────────┼───────────────────────────────────────────────────┤
│ 2. NO_KNOWN_ALLERGIES    │ Clinician actively interviewed patient; confirmed │
│    (NKDA)                │ absence of known drug/environmental allergies.    │
│                          │ Safe for standard prescribing.                    │
├──────────────────────────┼───────────────────────────────────────────────────┤
│ 3. UNKNOWN               │ Patient screening attempted but inconclusive;     │
│                          │ e.g., unconscious, pediatric, altered sensorium.   │
│                          │ CDS displays cautionary warning.                  │
├──────────────────────────┼───────────────────────────────────────────────────┤
│ 4. NOT_RECORDED          │ Legacy or imported patient data where allergy     │
│                          │ screening has never been formally conducted.      │
│                          │ CDS displays MANDATORY reconciliation warning.    │
└──────────────────────────┴───────────────────────────────────────────────────┘
```

---

## 4. Implementation in Database Schema & ETL Engine

### 4.1 Data Model Integration (`backend/app/models/all_models.py`)
The `Patient` entity was extended with a dedicated, non-nullable `allergy_status` attribute:

```python
class Patient(Base):
    __tablename__ = "patients"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    # ... demographics ...
    allergy_status = Column(
        String(30), 
        default="NOT_RECORDED", 
        nullable=False
    )  # KNOWN_ALLERGY, NO_KNOWN_ALLERGIES, UNKNOWN, NOT_RECORDED
    
    allergies = relationship("Allergy", back_populates="patient", cascade="all, delete-orphan")
```

### 4.2 Ingestion & ETL Rules (`backend/app/etl/synthea_etl.py`)
During the automated ETL pipeline:
1. When patients are initialized from `patients.csv`, their default status is set to `NOT_RECORDED`.
2. When `allergies.csv` is processed:
   - Every patient with at least one imported allergy record is updated to `KNOWN_ALLERGY`.
   - Patients without any allergy records in `allergies.csv` (the 968 patients) **remain explicitly tagged as `NOT_RECORDED`**.
3. Under no circumstances does the ETL engine mark an empty patient as `NO_KNOWN_ALLERGIES`. Only a licensed clinician during an active consultation can transition a patient to `NO_KNOWN_ALLERGIES` after documented clinical history taking.

---

## 5. Clinical Workflow & Prescribing Safety Controls

### 5.1 Doctor Dashboard & Consultation Interface
When a clinician opens a patient's chart:
- **`KNOWN_ALLERGY`:** A prominent red banner displays active allergens (e.g., `⚠️ ALLERGIC TO: Penicillin G (Severe: Anaphylaxis)`).
- **`NO_KNOWN_ALLERGIES`:** A green pill displays `✓ NKDA (Verified)`.
- **`NOT_RECORDED` / `UNKNOWN`:** An amber alert pill displays `⚠️ Allergy Status Unreconciled`.

### 5.2 Electronic Prescribing (e-Rx) Safety Gate
Before a prescription can be committed to the database:
1. **Contraindication Check:** If the prescribed agent matches an active allergen on the patient's record, the system triggers a **`CRITICAL_CONTRAINDICATION` alert** and prevents order signing without an override rationale.
2. **Unreconciled Safety Check:** If the patient's status is `NOT_RECORDED`, a modal prompt requires the clinician to either:
   - Document the patient's allergy status (e.g., record NKDA or add a specific allergen), or
   - Certify that emergency prescribing is necessary prior to formal history reconciliation.

---

## 6. Audit & Verification Summary

- **Total Synthea Patients:** 1,155
- **Patients Ingested with `KNOWN_ALLERGY`:** 187 (100% verified with linked `Allergy` rows).
- **Patients Ingested with `NOT_RECORDED`:** 968 (Preserved safely; zero false NKDA assumptions).
- **Referential Integrity:** 100% clean foreign keys (0 violations).
- **Safety Standard Compliance:** Fully compliant with Joint Commission National Patient Safety Goals (NPSG.03.06.01 - Medication Reconciliation).

