# MediVora AI — Baseline Machine Learning Evaluation Framework & Validation Protocol

**Document ID:** MEDIVORA-ML-EVAL-FRAMEWORK-300  
**Version:** 1.0.0  
**Phase:** Phase 3.0 (Healthcare ML Data Foundation Readiness)  
**Status:** Pre-Training Evaluation Protocol  
**Scope:** Patient-level partitioning, clinical evaluation metrics, probability calibration, demographic subgroup auditing, and physician-in-the-loop governance.

---

## 1. Overview & Evaluation Philosophy

In clinical artificial intelligence, traditional machine learning evaluation practices (such as random row-level train/test splits or prioritizing accuracy over calibration) can lead to catastrophic failures when deployed in real healthcare environments.

MediVora AI enforces a **Four-Pillar Evaluation Protocol**:
1. **Zero-Leakage Patient Group Partitioning:** All data splits are performed strictly at the patient level.
2. **Clinical Calibration over Raw Discrimination:** Predicted probabilities must represent true empirical event frequencies (evaluated via Brier score and Expected Calibration Error).
3. **Demographic Equity & Subgroup Parity:** Models must maintain consistent performance across sex, age, and race brackets.
4. **Physician-in-the-Loop Decision Support:** Model outputs are accompanied by local feature attributions (SHAP values) and clear uncertainty intervals.

---

## 2. Patient-Level Data Partitioning Strategy

### 2.1 The Patient Leakage Problem in Longitudinal Healthcare
A single patient often possesses 20–50 clinical encounters, dozens of vital sign records, and hundreds of lab measurements over years of care. 

If data rows are randomly partitioned:
- Encounters from Patient $P_i$ appear in both the training set and the test set.
- The model memorizes patient-specific biological baseline phenotypes (e.g., Patient $P_i$'s baseline resting heart rate or habitual systolic blood pressure).
- Performance metrics (AUROC, accuracy) become artificially inflated by 15–30%, but collapse completely when the model encounters a previously unseen patient in clinical practice.

### 2.2 MediVora AI Partitioning Specification
To prevent patient leakage, all dataset splitting must use **deterministic cryptographic patient hashing**:

```python
import hashlib

def assign_patient_split(patient_id: str, salt: str = "medivora_v1") -> str:
    """
    Deterministically partitions patients into Train (70%), Val (15%), Test (15%)
    based on cryptographic SHA-256 hashing.
    Zero patient overlap across partitions is mathematically guaranteed.
    """
    key = f"{salt}:{patient_id}".encode("utf-8")
    hash_val = int(hashlib.sha256(key).hexdigest()[:8], 16)
    ratio = (hash_val % 10000) / 10000.0
    
    if ratio < 0.70:
        return "TRAIN"
    elif ratio < 0.85:
        return "VALIDATION"
    else:
        return "TEST"
```

### 2.3 Partition Characteristics ($N=1,000$ Living Patient Cohort)
| Partition | Target Ratio | Expected Patient Count | Role in ML Lifecycle |
|:---|:---:|:---:|:---|
| **Training Set** | 70% | 700 Patients | Model parameter optimization, gradient descent, tree splits. |
| **Validation Set**| 15% | 150 Patients | Hyperparameter tuning, early stopping, probability calibration fitting. |
| **Test Set (Held-Out)** | 15% | 150 Patients | Final unbiased clinical benchmarking. Evaluated exactly once prior to model approval. |

---

## 3. Clinical & Statistical Performance Metrics

Different clinical tasks require specialized evaluation metrics. Accuracy alone is strictly prohibited for imbalanced healthcare targets.

### 3.1 Classification Tasks (Vital Instability, Lab Abnormality, Acute Decompensation)
1. **AUROC (Area Under the Receiver Operating Characteristic Curve):**
   - Measures discrimination across all classification thresholds.
   - Clinical Target: $\text{AUROC} \ge 0.78$ for Tier 1 clinical models.
2. **AUPRC (Area Under the Precision-Recall Curve):**
   - Mandatory for imbalanced clinical outcomes (e.g., crisis vitals with ~4% prevalence). Unlike AUROC, AUPRC is sensitive to false positives in low-prevalence regimes.
   - Benchmark: Must exceed baseline prevalence by at least $3\times$.
3. **Sensitivity (Recall) at Fixed Specificity ($\ge 90\%$):**
   - In clinical decision support, false alarms cause alarm fatigue. Models are evaluated at operational operating points where clinical specificity is fixed at $90\%$ or $95\%$.
4. **Positive Predictive Value (PPV / Precision) & Negative Predictive Value (NPV):**
   - Clinicians need to know: *"If the AI flags this patient as high-risk, what is the probability they truly decompensate?"*
5. **Brier Score & Expected Calibration Error (ECE):**
   - Brier Score: $\text{BS} = \frac{1}{N} \sum_{i=1}^N (p_i - y_i)^2$.
   - Measures probabilistic accuracy. A well-calibrated model with low discrimination is clinically safer than an overconfident discriminator with poor calibration.
6. **F1-Score & Confusion Matrix:**
   - Evaluated at the clinically tuned operating threshold, documenting True Positives, False Positives, True Negatives, and False Negatives.

### 3.2 Continuous Regression Tasks (Longitudinal $\Delta\text{SBP}$, Continuous ASCVD Risk)
1. **Mean Absolute Error (MAE):** $\text{MAE} = \frac{1}{N} \sum_{i=1}^N |y_i - \hat{y}_i|$. Directly interpretable in physical units ($\text{mmHg}$ or $\%$).
2. **Root Mean Squared Error (RMSE):** $\text{RMSE} = \sqrt{\frac{1}{N} \sum_{i=1}^N (y_i - \hat{y}_i)^2}$. Penalizes extreme outlier clinical prediction errors.
3. **Coefficient of Determination ($R^2$):** Proportion of variance explained by the model.
4. **Median Absolute Error:** Robust to extreme outlier measurements.

---

## 4. Probability Calibration Protocol

Healthcare decision makers rely on risk probabilities to decide clinical interventions (e.g. initiating statins when 10-year risk $> 7.5\%$).

1. **Reliability Diagram:**
   - Predicted probabilities are binned into deciles $[0.0-0.1, 0.1-0.2, \dots, 0.9-1.0]$.
   - The mean predicted probability in each bin is plotted against the observed empirical event frequency.
   - Perfect calibration corresponds to the $45^{\circ}$ identity line.
2. **Calibration Post-Processing:**
   - If raw model probabilities exhibit overconfidence or sigmoid distortion, calibration techniques are fitted exclusively on the **Validation Set**:
     - **Platt Scaling (Logistic Calibration):** For parametric sigmoid distortion.
     - **Isotonic Regression:** Non-parametric monotonic calibration for complex distortions.
   - Never calibrate on the training set (causes severe overfitting) or test set (causes test contamination).

---

## 5. Demographic Equity & Fairness Auditing

To ensure clinical AI models do not perpetuate or exacerbate healthcare disparities, all candidate models must undergo formal demographic subgroup evaluation before clinical sign-off.

### 5.1 Evaluated Subgroups
- **Biological Sex:** Male vs. Female.
- **Age Brackets:** Pediatric ($< 18$), Young Adult ($18 - 39$), Middle-Aged ($40 - 64$), Geriatric ($\ge 65$).
- **Racial Categories:** White, Black/African American, Asian, Other.

### 5.2 Parity Thresholds
- **Equal Opportunity Criterion:** The True Positive Rate (Sensitivity) between any demographic subgroup and the overall population must not deviate by more than $\pm 10\%$:
  $$0.90 \le \frac{\text{Sensitivity}_{\text{Subgroup}}}{\text{Sensitivity}_{\text{Population}}} \le 1.10$$
- **Calibration Parity:** The Expected Calibration Error (ECE) must remain $< 0.08$ across all demographic subgroups with sample size $N \ge 50$.

---

## 6. Physician-in-the-Loop Clinical Governance Gates

Prior to promoting any model from Phase 3 to clinical dashboard integration, the model must pass five formal governance gates:

```mermaid
flowchart TD
    G1["Gate 1: Data Integrity & Zero Leakage<br/>(Patient Hash Partitioning)"] --> G2["Gate 2: Discrimination & Calibration<br/>(AUROC >= 0.78, ECE < 0.05)"]
    G2 --> G3["Gate 3: Subgroup Equity Audit<br/>(Sensitivity Ratio within 0.90-1.10)"]
    G3 --> G4["Gate 4: SHAP Explainability Verification<br/>(Feature Attributions Clinically Valid)"]
    G4 --> G5["Gate 5: Physician Review & Final Sign-Off<br/>(Advisory Decision Support Approval)"]
```

1. **Gate 1 — Data Integrity & Partition Verification:** Zero patient overlap between Train, Validation, and Test sets; all features strictly adhere to $t \le T_{\text{pred}}$.
2. **Gate 2 — Statistical Performance Benchmarks:** 
   - Classification: $\text{AUROC} \ge 0.78$, $\text{AUPRC} \ge 3\times$ baseline prevalence, $\text{ECE} < 0.05$.
   - Regression: $\text{MAE} \le 8.0 \text{ mmHg}$ for Systolic BP forecasting.
3. **Gate 3 — Subgroup Fairness Sign-Off:** Equal opportunity ratio between $0.90$ and $1.10$ across sex and age brackets.
4. **Gate 4 — Local Interpretability & SHAP Generation:** Every individual patient inference must compute and store TreeSHAP or KernelSHAP feature contributions (`inference_records.explanation_json` in PostgreSQL). Top 5 positive and negative contributing factors must align with established medical pathophysiology.
5. **Gate 5 — Clinician Advisory Agreement:** Medical director review confirming that model recommendations are advisory decision support and safe for integration into the clinician dashboard.

