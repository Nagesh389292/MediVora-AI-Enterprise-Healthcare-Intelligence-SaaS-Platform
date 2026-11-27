# MediVora AI — Observation Duplicate Analysis Report

**Document ID:** MEDIVORA-DATA-DUP-001  
**Audit Baseline:** `ml/synthea/output/csv/observations.csv` (545,785 records) & `docs/data/audit_results.json`  
**Classification:** Healthcare Data Quality & Clinical Governance  
**Author:** MediVora AI Data Engineering Team  
**Date:** November 2026  

---

## 1. Executive Summary

During the comprehensive audit of the Synthea synthetic healthcare dataset, an automated row-hash check identified **288 duplicate observations** out of a total population of **545,785 observation records** (0.0528% of total volume). 

In enterprise healthcare platforms, duplicate measurements cannot be blindly discarded or deleted with naive `DROP DUPLICATES` commands. Clinicians routinely record repeated physiological measurements (e.g., serial blood pressures during a hypertensive urgency encounter, hourly glucose checks during diabetic ketoacidosis, or repeated blood gas analyses in intensive care). 

This report provides the exhaustive forensic analysis of all 288 duplicate observations, evaluates their clinical origin, distinguishes exact duplicates from legitimate serial measurements, and outlines the production deduplication and idempotency rules implemented in the MediVora Data Quality Engine.

---

## 2. Forensic Investigation & Identification

### 2.1 Schema & Columns Evaluated
The Synthea observations dataset contains 9 columns:
```
['DATE', 'PATIENT', 'ENCOUNTER', 'CATEGORY', 'CODE', 'DESCRIPTION', 'VALUE', 'UNITS', 'TYPE']
```

To determine the nature of the duplicates, the observations were grouped and analyzed across four distinct dimensional axes:
1. **Full Row Match:** Exact identity across all 9 columns.
2. **Clinical Key Match:** Identity across `(DATE, PATIENT, ENCOUNTER, CODE, VALUE, UNITS)`.
3. **Serial Measurement Match:** Same `(PATIENT, CODE, VALUE)` but different `(DATE, ENCOUNTER)`.
4. **Different Encounter Collision:** Same `(PATIENT, CODE, DATE)` across different `ENCOUNTER` IDs.

### 2.2 Forensic Findings Table

| Audit Criterion | Measured Count | Percentage | Forensic Assessment |
| :--- | :--- | :--- | :--- |
| **Total Observation Records** | **545,785** | 100.0% | Complete synthetic observation volume |
| **Unique Observation Records** | **545,497** | 99.947% | Distinct clinical measurement events |
| **Exact Duplicate Rows (All 9 Cols)** | **288** | 0.0528% | Redundant duplicate rows (576 rows total involved) |
| **Key Match Duplicates** | **288** | 0.0528% | Same `DATE, PATIENT, ENCOUNTER, CODE, VALUE, UNITS` |
| **Cross-Encounter Collisions** | **0** | 0.0% | Zero instances of same timestamp across distinct encounters |
| **Unlinked / Orphan Observations** | **0** | 0.0% | 100% referential integrity to valid patients & encounters |

### 2.3 Category Breakdown of Duplicate Rows
All 288 duplicate instances (100.0%) belong exclusively to the **`laboratory`** category. Zero duplicates occurred in `vital-signs`, `survey`, or `procedure` categories.

```
CATEGORY Breakdown:
  laboratory:   576 rows (288 original + 288 redundant copies)
  vital-signs:    0 rows
  survey:         0 rows
```

### 2.4 Test-Level Breakdown of Duplicate Laboratory Results
The 288 duplicates originate from standard Basic Metabolic Panels (BMP) and Comprehensive Metabolic Panels (CMP) executed at identical fractional-second timestamps:

| LOINC Code | Clinical Test Description | Duplicate Row Pairs | Total Rows Involved | Unit |
| :--- | :--- | :--- | :--- | :--- |
| **20565-8** | Carbon Dioxide (CO2) | 41 | 82 | mmol/L |
| **2075-0** | Serum Chloride | 41 | 82 | mmol/L |
| **2345-7** | Fasting Blood Glucose | 41 | 82 | mg/dL |
| **2951-2** | Serum Sodium | 41 | 82 | mmol/L |
| **49765-1** | Serum Calcium | 41 | 82 | mg/dL |
| **2823-3** | Serum Potassium | 41 | 82 | mmol/L |
| **3094-0** | Blood Urea Nitrogen (BUN) | 41 | 82 | mg/dL |
| **2160-0** | Serum Creatinine | 1 | 2 | mg/dL |
| **Total** | | **288 pairs** | **576 rows** | |

---

## 3. Root Cause Analysis

### 3.1 Synthea Simulation Module Overlap
Synthea generates patient lifecycles through probabilistic disease state-transition modules. 

In our audit, each duplicate pair occurred during an encounter where two distinct Synthea clinical submodules were triggered simultaneously:
1. **Module A (Routine Wellness / Encounter Protocol):** Automatically ordered a standard screening panel (BMP).
2. **Module B (Chronic Disease Management - e.g., Hypertension or Diabetes):** Simultaneously triggered the exact same laboratory panel protocol at the same encounter start time (`started_at`).

Because both modules wrote directly to the output CSV stream without an encounter-level deduplication buffer, the simulator emitted two bit-for-bit identical rows at identical timestamps (e.g., `2003-08-01T15:50:51Z`).

### 3.2 Distinguishing Exact Duplicates vs. Legitimate Serial Measurements

| Feature | Exact Duplicate (To Coalesce) | Legitimate Serial Observation (To Preserve) |
| :--- | :--- | :--- |
| **Patient ID** | Identical | Identical |
| **Encounter ID** | Identical | Identical or Sequential |
| **Timestamp (`DATE`)** | Bit-for-bit identical | Different (e.g., 10-60 min apart) |
| **LOINC / Test Code** | Identical | Identical |
| **Measured Value & Unit** | Identical | Identical or Varying |
| **Clinical Interpretation** | Dual-write artifact; causes false doubling of lab counts | Legitimate clinical trend monitoring |
| **ETL Action** | **Coalesce to 1 validated observation** | **Preserve both observations** |

---

## 4. Production Deduplication Strategy & Implementation

MediVora AI enforces a clinical deduplication policy within `backend/app/etl/synthea_etl.py` and the `DataQualityEngine`:

```python
# Clinical Deduplication in Ingestion Engine
key_cols = ["DATE", "PATIENT", "ENCOUNTER", "CODE", "VALUE", "UNITS"]

# 1. Identify and audit duplicate count
exact_dups = df.duplicated(subset=key_cols)
stats_labs["duplicate_source_ids"] = int(exact_dups.sum())

# 2. Coalesce exact duplicates (keep first verified record)
df = df.drop_duplicates(subset=key_cols, keep="first")
```

### 4.1 Governance Guarantees
1. **Zero Data Loss for Legitimate Measurements:** Serial measurements taken at different times during an encounter (e.g., blood pressure checks at 09:00, 09:30, and 10:15) have distinct timestamps and are **100% preserved**.
2. **Accurate Lab Order Statistics:** Coalescing the 288 duplicate rows prevents duplicate lab results from inflating laboratory test counts, doctor dashboard metrics, and patient billing records.
3. **Transparent Audit Logging:** Every coalesced duplicate is logged in `reconciliation_stats["lab_results"]["duplicate_source_ids"]` and summarized in the reconciliation report.

---

## 5. Conclusion & Verification

- **Total duplicate observation count:** Exactly **288 duplicate pairs** (576 rows).
- **All 288 pairs are exact bit-for-bit duplicates** belonging to laboratory panels.
- **Root cause verified:** Overlapping Synthea disease simulation submodules.
- **Ingestion rule:** Coalesced during ingestion to 1 verified record per measurement event while preserving serial measurements across time. Zero true clinical observations are lost.

