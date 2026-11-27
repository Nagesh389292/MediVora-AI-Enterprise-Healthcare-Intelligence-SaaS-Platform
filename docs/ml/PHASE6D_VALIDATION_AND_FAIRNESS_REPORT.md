# MediVora AI — Phase 6D Model Validation, Calibration & Fairness Report

> [!IMPORTANT]
> **Mandatory Evidence Disclaimer (`SYNTHETIC_WORKFLOW_VALIDATION_ONLY`):**
> All models (`v1.0.0` baseline and `v1.1.0` candidate) were trained, calibrated, and evaluated exclusively on the local **Synthea synthetic EHR cohort** (`ml/data/phase5_ground_truth_cohort.csv`, SHA-256 `080a820f4f1540ba973a033e2c7ad1f8716c1239348c9d06cd86ad015cdda7e8`, `283` patients / `1,841` inpatient discharges). Metrics below validate MLOps pipeline reproducibility, calibration, and fairness auditing workflows **only** — never clinical efficacy or authorization for live patient care.

---

## 1. Phase 5 Baseline (`v1.0.0`) vs. Phase 6D Candidate (`v1.1.0`) Holdout Comparison

### 1.1 Model A — `medivora_readmission_30d` (`30D_UNPLANNED_READMISSION`, Holdout `N = 395`, `57` patients, `0` overlap)

| Metric | Phase 5 `v1.0.0` (`logistic_regression_baseline` + `isotonic`, thresh `0.45`) | Phase 6D `v1.1.0` (`xgboost` + `isotonic`, OOF-calibrated thresh `0.15`) | Phase 6D `v1.1.0` at Fixed `0.45` |
|---|---|---|---|
| **AUROC** | `0.8379` | `0.8512` | `0.8512` |
| **AUPRC** | `0.6057` | `0.6808` | `0.6808` |
| **Brier Score** | `0.1628` | `0.1393` | `0.1393` |
| **ECE (10-bin)** | `0.1129` | `0.0702` | `0.0702` |
| **Sensitivity (TPR)** | `0.7117` | `0.9820` | `0.8378` |
| **Specificity (TNR)** | `0.7852` | `0.4507` | `0.7077` |
| **PPV / NPV** | `0.5643` / `0.8745` | `0.4113` / `0.9846` | `0.5284` / `0.9178` |
| **Alert Volume / 100 Discharges** | `35.44` | `67.09` | `44.56` |

> [!NOTE]
> `v1.1.0` OOF threshold calibration (`beta=2.0`, `min_sensitivity=0.50`, `min_specificity=0.45`) selected `0.15`, improving holdout sensitivity (`0.7117 -> 0.9820`), AUROC (`0.8379 -> 0.8512`), Brier (`0.1628 -> 0.1393`), and ECE (`0.1129 -> 0.0702`), at the tradeoff of higher alert volume (`67.09` vs `35.44` per 100 discharges) and lower specificity (`0.4507`).

### 1.2 Model B — `medivora_deterioration_30d` (`30D_SEVERE_DETERIORATION`, Holdout `N = 397`, `57` patients, `2.77%` positive prevalence)

| Metric | Phase 5 `v1.0.0` (`random_forest` + `isotonic`, thresh `0.45`) | Phase 6D `v1.1.0` (`random_forest` + `isotonic`, OOF-calibrated thresh `0.03`) | Phase 6D `v1.1.0` at Fixed `0.45` |
|---|---|---|---|
| **AUROC** | `0.7183` | `0.7299` | `0.7299` |
| **AUPRC** | `0.0587` | `0.1521` | `0.1521` |
| **Brier Score** | `0.0285` | `0.0268` | `0.0268` |
| **ECE (10-bin)** | `0.0181` | `0.0086` | `0.0086` |
| **Sensitivity (TPR)** | `0.0000` | `0.7273` | `0.0000` |
| **Specificity (TNR)** | `1.0000` | `0.7306` | `1.0000` |
| **PPV / NPV** | `0.0000` / `0.9723` | `0.0714` / `0.9895` | `0.0000` / `0.9723` |
| **Alert Volume / 100 Discharges** | `0.00` | `28.21` | `0.00` |

> [!WARNING]
> **Low-Prevalence Calibration & PPV Constraint:** Because `30D_SEVERE_DETERIORATION` has only `41` positive events across `1,832` eligible discharges (`2.77%` in holdout, ~`11` positive holdout events), threshold `0.45` produced `0.0` sensitivity in both `v1.0.0` and `v1.1.0`, while OOF-calibrated `0.03` yields `0.7273` sensitivity with `0.0714` PPV (`28.21` alerts per 100 discharges). Site-specific prospective recalibration is mandatory before any real-EHR deployment.

---

## 2. Demographic Subgroup Fairness & Sample-Size Limitations

### 2.1 Holdout Subgroup Results (`v1.0.0` vs. `v1.1.0`)

| Endpoint & Slice | `v1.0.0` AUROC / Sens / ECE | `v1.1.0` AUROC / Sens / ECE | Sample Size (`n_samples`) & Statistical Caveat |
|---|---|---|---|
| **Readmission — `age_65_plus`** | `0.7245` / `0.8772` / `0.2322` | `0.7280` / `1.0000` / `0.1172` | `N = 164` (`pos_rate = 0.3476`); `v1.1.0` ECE (`0.1172`) still exceeds `0.08` parity cap |
| **Readmission — `age_under_65`** | `0.9032` / `0.5370` / `0.0626` | `0.9125` / `0.9630` / `0.0494` | `N = 231` (`pos_rate = 0.2338`); AUROC gap (`0.1845`) persists vs `>=65` |
| **Readmission — `female`** | `0.9763` / `0.8056` / `0.0864` | `0.9650` / `1.0000` / `0.0834` | `N = 184` (`pos_rate = 0.1957`); ECE (`0.0834`) slightly above `0.08` |
| **Readmission — `male`** | `0.6815` / `0.6667` / `0.1794` | `0.6744` / `0.9733` / `0.0919` | `N = 211` (`pos_rate = 0.3555`); `auroc_gap = 0.2906` vs female (`specificity = 0.2132`) |
| **Deterioration — `age_65_plus`** | `0.6206` / `0.0000` / `0.0143` | `0.6766` / `0.6667` / `0.0138` | `N = 207` (`pos_rate = 0.0290`, ~`6` positive events — high binomial variance) |
| **Deterioration — `age_under_65`** | `0.8838` / `0.0000` / `0.0222` | `0.8422` / `0.8000` / `0.0237` | `N = 190` (`pos_rate = 0.0263`, ~`5` positive events — high binomial variance) |
| **Deterioration — `female`** | `0.7866` / `0.0000` / `0.0177` | `0.7432` / `0.6667` / `0.0119` | `N = 199` (`pos_rate = 0.0151`, ~`3` positive events — small-event uncertainty) |
| **Deterioration — `male`** | `0.7000` / `0.0000` / `0.0202` | `0.7207` / `0.7500` / `0.0165` | `N = 198` (`pos_rate = 0.0404`, ~`8` positive events — small-event uncertainty) |

### 2.2 Explicit Methodological & Governance Guardrails (`fairness.py`)
1. **Small-Sample Non-Fabrication (`N < 30` / `< 50`):** Runtime `evaluate_subgroup_fairness()` marks any demographic slice with `sample_size < 30` as `status = "INSUFFICIENT_SAMPLE_SIZE"` and `sample_size < 50` as `calibration_parity_status = "INSUFFICIENT_SAMPLE_SIZE_CALIBRATION"`, emitting 95% Wilson confidence intervals (`wilson_tpr_ci_95`) rather than claiming false parity.
2. **Missing EHR Race/Ethnicity Attribute:** The `patients` ORM schema does not currently store `race`/`ethnicity`. Runtime fairness audits report `race_ethnicity: {"NOT_RECORDED_IN_EHR_SCHEMA": {"status": "ATTRIBUTE_NOT_COLLECTED"}}` transparently rather than omitting or synthesizing racial equity claims.
3. **Persistent Subgroup Gaps:** Even in `v1.1.0`, `30D_UNPLANNED_READMISSION` exhibits a `0.2906` male-vs-female AUROC gap and `ECE > 0.08` across `age_65_plus`, `female`, and `male` slices; `v1.1.0` must therefore remain restricted to synthetic validation / shadow evaluation until real-world multi-site calibration and equity validation occur.

---

## 3. Automated Verification & Acceptance Status

| Check | Scope | Result | Notes |
|---|---|---|---|
| **Static Lint & Types (`ruff`, `mypy`)** | Phase 6D `backend/app/`, `ml/`, `tests_phase6d/` | **PASS** (`0` Ruff errors; `0` Mypy issues on checked modules) | Observed after final Phase 6D edit |
| **Backend Regression Gate (`task-12938` + `task-12960`)** | `tests/` + `tests_phase4a1/` (`144`) + `tests_phase5/` (`16`) + `tests_phase6c/` (`15`) + `tests_phase6d/` (`17`) | **PASS (`192/192`, `0` failed; `528.78s + 61.87s`)** | Executed after final backend edit |
| **Combined Backend Coverage (`coverage_phase6d.json`)** | `backend/app` statement coverage across all `192` tests | **PASS (`87.41%`, `8,585 / 9,821` stmts, `1,236` missing)** | Exceeds `85%+` target (`loader` `97.33%`, `contracts` `95.00%`, `drift` `89.95%`, `fairness` `88.70%`) |
| **Frontend Build, Lint & Playwright E2E** | `npm run lint` (`0` errors, `133` warnings), `npm run build` (`16.13s`), `39/39` (`task-12889`) + `1/1` (`task-12939`, `14.3s`) | **PASS (`40/40` across two runs)** | `predictive-intelligence-phase6d.spec.ts` verified post-`config.py` edit |
| **Security & MLflow Bridge** | Scoped `gitleaks` (`0` leaks), `bandit` delta (`0` HIGH; `1` MED false-positive `B608` catalog docstring at `seed_governance_registry.py:194`), `mlflow` SQLite test + `compose --profile mlops config -q` | **PASS (Phase 6D Local Scope; Accepted)** | `SYNTHETIC_WORKFLOW_VALIDATION_ONLY`; zero AWS provisioning |

---

## 4. Artifact References
- [`PHASE6D_MLOPS_ARCHITECTURE.md`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/ml/PHASE6D_MLOPS_ARCHITECTURE.md)
- [`ml/registry/30D_UNPLANNED_READMISSION/v1.1.0/manifest.json`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/ml/registry/30D_UNPLANNED_READMISSION/v1.1.0/manifest.json)
- [`ml/registry/30D_SEVERE_DETERIORATION/v1.1.0/manifest.json`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/ml/registry/30D_SEVERE_DETERIORATION/v1.1.0/manifest.json)
- [`ml/registry/evaluation_reports/model_evaluation_report_v1.1.0.json`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/ml/registry/evaluation_reports/model_evaluation_report_v1.1.0.json)
- [`docs/ml/model_evaluation_report.json`](file:///c:/Users/NAGESH%20REDDY/Desktop/Pro/medivora-ai/docs/ml/model_evaluation_report.json)
