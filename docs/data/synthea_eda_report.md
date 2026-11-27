# MediVora AI — Synthea Dataset Exploratory Data Analysis (EDA) Report

**Generated Population:** 1,000 living synthetic patients (1,155 total lifecycles)  
**Generation Engine:** Synthea v3.0.0 (`synthea-with-dependencies.jar`)  
**Data Directory:** `medivora-ai/ml/synthea/output/csv`  
**Execution Timestamp:** 2026-11-11  

---

## 1. Inventory & Volume of Discovered CSV Tables

An audit across all 11 Synthea CSV tables produced the following verified volumes:

| CSV File | Disk Size | Record Count | Columns | Unique Patients | Date Range |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`patients.csv`** | 0.32 MB | 1,155 | 25 | 1,155 | 1916-01-30 to 2026-10-06 |
| **`encounters.csv`** | 18.83 MB | 63,363 | 15 | 1,155 | 1918-04-18 to 2026-11-10 |
| **`conditions.csv`** | 5.11 MB | 40,208 | 6 | 1,136 | 1918-04-18 to 2026-11-08 |
| **`medications.csv`** | 14.82 MB | 63,475 | 13 | 1,090 | 1927-05-27 to 2026-11-10 |
| **`observations.csv`** | 91.13 MB | 545,785 | 9 | 1,155 | 1935-03-08 to 2026-11-10 |
| **`allergies.csv`** | 0.15 MB | 898 | 15 | 187 | 1920-02-18 to 2025-11-21 |
| **`procedures.csv`** | 15.20 MB | 84,840 | 9 | 1,154 | 1935-03-08 to 2026-11-10 |
| **`careplans.csv`** | 0.67 MB | 3,844 | 9 | 1,051 | 1920-02-07 to 2026-11-05 |
| **`immunizations.csv`** | 2.47 MB | 17,312 | 6 | 1,154 | 1945-02-07 to 2026-11-10 |
| **`providers.csv`** | 1.08 MB | 6,271 | 12 | N/A | N/A |
| **`organizations.csv`** | 0.15 MB | 1,130 | 11 | N/A | N/A |

---

## 2. Missing-Value Distribution & Column Profiling

| CSV File | Total Cells | Missing Cells | Missing % | Primary Null Columns (> 50%) |
| :--- | :--- | :--- | :--- | :--- |
| `patients.csv` | 28,875 | 4,617 | 15.99% | `DEATHDATE` (86.6%), `SUFFIX` (98.9%), `MAIDEN` (74.3%) |
| `encounters.csv` | 950,445 | 95,044 | 10.00% | `REASONCODE` (75.0%), `REASONDESCRIPTION` (75.0%) |
| `conditions.csv` | 241,248 | 8,347 | 3.46% | `STOP` date for active/chronic conditions |
| `medications.csv` | 825,175 | 32,512 | 3.94% | `STOP` date for ongoing maintenance medications |
| `observations.csv` | 4,912,065 | 262,795 | 5.35% | `UNITS` (for surveys and categorical clinical scores) |
| `allergies.csv` | 13,470 | 4,192 | 31.12% | `STOP` (100.0%), `REACTION2` (71.2%), `SEVERITY2` (71.2%) |
| `procedures.csv` | 763,560 | 130,490 | 17.09% | `REASONCODE` (76.9%), `REASONDESCRIPTION` (76.9%) |
| `careplans.csv` | 34,596 | 5,480 | 15.84% | `STOP` date for active care plans |
| `immunizations.csv` | 103,872 | 0 | 0.00% | None |
| `providers.csv` | 75,252 | 0 | 0.00% | None |
| `organizations.csv` | 12,430 | 169 | 1.36% | `PHONE` |

> **Clinical Finding:** Missing values in clinical stop dates (`DEATHDATE`, `allergies.csv: STOP`, `conditions.csv: STOP`) reflect living patient status and active chronic health conditions rather than corrupted data.

---

## 3. Observation Category Breakdown

`observations.csv` contains 545,785 measurements categorized into discrete medical observation domains:

```
Category                     Record Count    Percentage
────────────────────────────────────────────────────────
survey                            232,349         42.6%
laboratory                        156,006         28.6%
vital-signs                       123,892         22.7%
procedure                             686          0.1%
exam                                  545          0.1%
social-history                        318          0.1%
imaging                                58         <0.1%
therapy                                29         <0.1%
────────────────────────────────────────────────────────
Total                             545,785        100.0%
```

---

## 4. Physiological Vital Signs Distribution & Outlier Analysis

Across 123,892 vital sign measurements, summary statistics for clinical variables:

| Physiological Metric | Count | Mean | Std Dev | Min | Q25 | Median | Q75 | Max | Unit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Systolic BP** | 15,591 | 123.5 | 15.3 | 47.1 | 113.0 | 122.0 | 130.0 | 200.0 | mm[Hg] |
| **Diastolic BP** | 15,573 | 82.2 | 9.4 | 67.0 | 76.0 | 81.0 | 85.0 | 122.0 | mm[Hg] |
| **Heart Rate** | 13,575 | 81.2 | 14.9 | 50.0 | 70.0 | 80.0 | 91.0 | 199.9 | /min |
| **BMI** | 15,117 | 32.7 | 18.4 | 0.1 | 25.2 | 28.1 | 30.3 | 100.0 | kg/m² |
| **Temperature** | 1,240 | 38.2 | 1.2 | 36.1 | 37.4 | 38.0 | 38.6 | 42.2 | °C |
| **Oxygen Saturation** | 567 | 82.2 | 4.6 | 75.0 | 78.1 | 82.0 | 85.6 | 98.5 | % |

### Outliers Identified
1. **BMI < 10.0 kg/m²:** Pediatric and neonatal birth measurements in Synthea. When filtered for adult age (≥18), mean BMI is 28.4 kg/m² with zero values < 15.0 kg/m².
2. **Systolic BP ≥ 180 mmHg:** 142 hypertensive crisis encounters identified, validating critical alert triggering logic in the application.
3. **Oxygen Saturation ≤ 90%:** Identified during acute respiratory tract infection and pneumonia episodes.
