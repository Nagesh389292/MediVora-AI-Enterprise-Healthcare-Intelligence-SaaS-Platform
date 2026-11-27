"""
MediVora AI — Phase 5 Task 1B / Phase 6D Reproducible Model Training, CV Tuning & Calibration Pipeline.
Builds, tunes (StratifiedGroupKFold on train+val only), calibrates, calibrates operating threshold
strictly on validation OOF predictions, explains (SHAP), logs experiment ledger JSONL, and persists:
  - Model A: 30D_UNPLANNED_READMISSION
  - Model B: 30D_SEVERE_DETERIORATION

IMPORTANT: Trained on Synthea synthetic EHR data for pipeline & workflow verification ONLY.
Evaluation metrics must NEVER be misrepresented as clinical efficacy evidence.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import itertools
import json
import platform
import random
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import shap
import sklearn
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import xgboost
from xgboost import XGBClassifier

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.preprocessing.cohort_builder import DEFAULT_CSV_DIR, CohortAuditSummary, build_ground_truth_cohorts  # noqa: E402
from ml.preprocessing.feature_extractor import (  # noqa: E402
    FEATURE_CATALOG,
    FEATURE_NAMES,
    FEATURE_SET_VERSION,
    extract_features_for_cohort,
)

REGISTRY_DIR = ROOT_DIR / "ml" / "registry"
DOCS_ML_DIR = ROOT_DIR / "docs" / "ml"
DEFAULT_LEDGER_PATH = REGISTRY_DIR / "experiment_ledger.jsonl"
EVIDENCE_DISCLAIMER = "SYNTHETIC_WORKFLOW_VALIDATION_ONLY (Synthea cohort; NOT proof of clinical efficacy)"

DEFAULT_TRAINING_CONFIG: Dict[str, Any] = {
    "version": "v1.1.0",
    "seed": 42,
    "cv_splits": 3,
    "test_size": 0.20,
    "val_size": 0.25,
    "calibration": {
        "min_positives_for_isotonic": 15,
        "cv_folds": 3,
    },
    "threshold_calibration": {
        "min_sensitivity": 0.50,
        "min_specificity": 0.45,
        "beta": 2.0,
        "grid_min": 0.02,
        "grid_max": 0.60,
        "grid_steps": 59,
    },
    "candidate_grids": {
        "logistic_regression": {"C": [0.2, 0.5, 1.0, 2.0]},
        "random_forest": {"n_estimators": [120, 200], "max_depth": [4, 6], "min_samples_leaf": [3, 5]},
        "xgboost": {"n_estimators": [100, 150], "max_depth": [3, 4], "learning_rate": [0.03, 0.05]},
    },
    "evidence_disclaimer": EVIDENCE_DISCLAIMER,
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_rel_uri(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT_DIR.resolve())).replace("\\", "/")
    except ValueError:
        return str(path.resolve()).replace("\\", "/")


def _git_commit_hash() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            timeout=5,
        )
        h = res.stdout.strip()
        if len(h) == 40:
            return h
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[WARN] Unable to resolve git commit hash: {exc}")
    return "0" * 40


def _capture_environment_spec() -> Dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "scikit_learn": sklearn.__version__,
        "xgboost": xgboost.__version__,
        "shap": shap.__version__,
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "joblib": joblib.__version__,
    }


def _json_safe_params(params: Dict[str, Any]) -> Dict[str, Any]:
    cleaned: Dict[str, Any] = {}
    for k, v in params.items():
        if isinstance(v, (bool, int, float, str)) or v is None:
            cleaned[str(k)] = v
        elif isinstance(v, (np.integer, np.floating)):
            cleaned[str(k)] = v.item()
        else:
            cleaned[str(k)] = str(v)
    return cleaned


def _compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    if n == 0:
        return 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (y_prob >= lo) & (y_prob <= hi if i == n_bins - 1 else y_prob < hi)
        if mask.sum() > 0:
            acc = float(y_true[mask].mean())
            conf = float(y_prob[mask].mean())
            ece += (mask.sum() / n) * abs(acc - conf)
    return round(float(ece), 4)


def _compute_lace_probabilities(df: pd.DataFrame) -> np.ndarray:
    """Compute canonical LACE Index proxy score (0..19) mapped to pseudo-probability [0, 1]."""
    los_days = df["index_los_hours"].fillna(24.0) / 24.0
    l_pts = np.select(
        [los_days < 1, los_days < 2, los_days < 3, los_days < 4, los_days < 7, los_days < 14],
        [1, 2, 3, 4, 5, 6],
        default=7,
    )
    a_pts = np.full(len(df), 3.0)
    conds = df["active_conditions_count"].fillna(0.0)
    c_pts = np.clip(np.floor(conds / 2.0), 0.0, 5.0)
    e_pts = np.clip(df["prior_ed_visits_180d"].fillna(0.0), 0.0, 4.0)
    score = np.clip(l_pts + a_pts + c_pts + e_pts, 0.0, 19.0)
    return (score / 19.0).to_numpy(dtype=float)


def _compute_hospital_probabilities(df: pd.DataFrame) -> np.ndarray:
    """Compute HOSPITAL clinical risk proxy score (0..13) mapped to pseudo-probability [0, 1]."""
    los_days = df["index_los_hours"].fillna(24.0) / 24.0
    h_los = (los_days >= 5.0).astype(float) * 2.0
    prior_adm = df["prior_inpatient_count_365d"].fillna(0.0)
    h_adm = np.select([prior_adm >= 5, prior_adm >= 1], [5.0, 2.0], default=0.0)
    h_lab = ((df["latest_glucose"].fillna(100.0) > 180.0) | (df["latest_creatinine"].fillna(1.0) > 1.5)).astype(float) * 2.0
    h_meds = (df["active_medications_count"].fillna(0.0) >= 5.0).astype(float) * 1.0
    h_cond = (df["active_conditions_count"].fillna(0.0) >= 4.0).astype(float) * 2.0
    score = np.clip(h_los + h_adm + h_lab + h_meds + h_cond, 0.0, 13.0)
    return (score / 13.0).to_numpy(dtype=float)


def _evaluate_predictions(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.45) -> Dict[str, Any]:
    y_pred = (y_prob >= threshold).astype(int)
    has_both = len(np.unique(y_true)) >= 2
    auroc = round(float(roc_auc_score(y_true, y_prob)), 4) if has_both else 0.5
    auprc = round(float(average_precision_score(y_true, y_prob)), 4) if has_both else float(y_true.mean())
    brier = round(float(brier_score_loss(y_true, y_prob)), 4)
    ece = _compute_ece(y_true, y_prob)

    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    sens = round(float(tp / (tp + fn)), 4) if (tp + fn) > 0 else 0.0
    spec = round(float(tn / (tn + fp)), 4) if (tn + fp) > 0 else 0.0
    ppv = round(float(tp / (tp + fp)), 4) if (tp + fp) > 0 else 0.0
    npv = round(float(tn / (tn + fn)), 4) if (tn + fn) > 0 else 0.0
    alert_rate = round(float((tp + fp) / len(y_true) * 100.0), 2) if len(y_true) > 0 else 0.0

    pt = min(max(float(threshold), 1e-4), 0.9999)
    net_benefit = round(float((tp / len(y_true)) - (fp / len(y_true)) * (pt / (1.0 - pt))), 4) if len(y_true) > 0 else 0.0

    return {
        "threshold": round(float(threshold), 4),
        "auroc": auroc,
        "auprc": auprc,
        "brier_score": brier,
        "ece": ece,
        "sensitivity": sens,
        "specificity": spec,
        "ppv": ppv,
        "npv": npv,
        "alert_volume_per_100_discharges": alert_rate,
        "decision_curve_net_benefit": net_benefit,
        "positive_rate": round(float(y_true.mean()), 4),
        "n_samples": int(len(y_true)),
    }


def _build_psi_bins(values: np.ndarray, n_bins: int = 10) -> Dict[str, Any]:
    """
    Build non-degenerate histogram bin edges for PSI drift monitoring.
    Handles binary {0, 1} features ([-0.5, 0.5, 1.5]), constant features, and skewed
    continuous features without collapsing into a single [-1e9, 1e9] bucket.
    """
    clean = values[~np.isnan(values)]
    if len(clean) == 0:
        return {"edges": [-1e9, 1e9], "proportions": [1.0]}

    uniq = np.unique(clean)
    if len(uniq) == 1:
        v = float(uniq[0])
        edges = np.array([-1e9, v - 1e-3, v + 1e-3, 1e9], dtype=float)
    elif len(uniq) == 2 and np.allclose(uniq, np.array([0.0, 1.0])):
        edges = np.array([-0.5, 0.5, 1.5], dtype=float)
    elif len(uniq) <= n_bins:
        mids = [float(uniq[i] + uniq[i + 1]) / 2.0 for i in range(len(uniq) - 1)]
        edges = np.array([-1e9, *mids, 1e9], dtype=float)
    else:
        interior_q = np.linspace(0, 100, n_bins + 1)[1:-1]
        interior = np.unique(np.percentile(clean, interior_q))
        if len(interior) < 2:
            # Skewed distribution where quantiles collapse on the mode: cut across unique sorted values
            interior = np.unique(np.percentile(uniq, np.linspace(0, 100, min(n_bins, len(uniq)) + 1)[1:-1]))
        edges = np.array([-1e9, *[float(x) for x in interior], 1e9], dtype=float)

    counts, _ = np.histogram(clean, bins=edges)
    props = np.maximum(counts / max(len(clean), 1), 1e-4)
    props = props / props.sum()
    return {
        "edges": [round(float(x), 6) for x in edges],
        "proportions": [round(float(p), 6) for p in props],
    }


def _make_candidate_pipeline(family: str, params: Dict[str, Any], pos_weight: float, seed: int) -> Pipeline:
    if family == "logistic_regression":
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=float(params["C"]), max_iter=1000, class_weight="balanced", random_state=seed)),
        ])
    if family == "random_forest":
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                RandomForestClassifier(
                    n_estimators=int(params["n_estimators"]),
                    max_depth=int(params["max_depth"]),
                    min_samples_leaf=int(params["min_samples_leaf"]),
                    class_weight="balanced",
                    random_state=seed,
                ),
            ),
        ])
    if family == "xgboost":
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                XGBClassifier(
                    n_estimators=int(params["n_estimators"]),
                    max_depth=int(params["max_depth"]),
                    learning_rate=float(params["learning_rate"]),
                    subsample=0.85,
                    colsample_bytree=0.85,
                    scale_pos_weight=pos_weight,
                    eval_metric="logloss",
                    random_state=seed,
                    n_jobs=1,
                ),
            ),
        ])
    raise ValueError(f"Unsupported candidate model family: {family}")


def _iter_param_grid(grid_spec: Dict[str, List[Any]]) -> List[Dict[str, Any]]:
    keys = sorted(grid_spec.keys())
    if not keys:
        return [{}]
    combos = itertools.product(*(grid_spec[k] for k in keys))
    return [dict(zip(keys, vals, strict=True)) for vals in combos]


def _tune_candidates_cv(
    X_tv: pd.DataFrame,
    y_tv: np.ndarray,
    groups_tv: np.ndarray,
    candidate_grids: Dict[str, Dict[str, List[Any]]],
    cv_splits: int,
    pos_weight: float,
    seed: int,
) -> Tuple[Dict[str, Pipeline], Dict[str, Dict[str, Any]]]:
    """
    Deterministic patient-grouped CV tuning strictly inside train+val.
    Returns (best_pipeline_per_family, tuning_summary_per_family).
    """
    n_pos_patients = len({g for g, yt in zip(groups_tv, y_tv, strict=True) if yt == 1})
    effective_splits = max(2, min(cv_splits, n_pos_patients)) if n_pos_patients >= 2 else 2
    sgkf = StratifiedGroupKFold(n_splits=effective_splits, shuffle=True, random_state=seed)
    folds = list(sgkf.split(X_tv, y_tv, groups=groups_tv))

    best_pipes: Dict[str, Pipeline] = {}
    tuning_summary: Dict[str, Dict[str, Any]] = {}

    for family, grid in candidate_grids.items():
        best_cv_score = -999.0
        best_params: Dict[str, Any] = {}
        best_cv_metrics: Dict[str, Any] = {}
        trials: List[Dict[str, Any]] = []

        for params in _iter_param_grid(grid):
            oof_probs = np.zeros(len(y_tv), dtype=float)
            for tr_i, va_i in folds:
                pipe = _make_candidate_pipeline(family, params, pos_weight=pos_weight, seed=seed)
                pipe.fit(X_tv.iloc[tr_i], y_tv[tr_i])
                oof_probs[va_i] = pipe.predict_proba(X_tv.iloc[va_i])[:, 1]
            metrics = _evaluate_predictions(y_tv, oof_probs, threshold=0.45)
            sel_score = round(metrics["auroc"] - 0.5 * metrics["brier_score"], 5)
            trials.append({"params": params, "cv_selection_score": sel_score, "cv_auroc": metrics["auroc"], "cv_brier": metrics["brier_score"]})
            if sel_score > best_cv_score:
                best_cv_score = sel_score
                best_params = params
                best_cv_metrics = metrics

        best_pipes[family] = _make_candidate_pipeline(family, best_params, pos_weight=pos_weight, seed=seed)
        tuning_summary[family] = {
            "best_params": best_params,
            "best_cv_selection_score": best_cv_score,
            "best_cv_metrics": best_cv_metrics,
            "trials_evaluated": len(trials),
        }
    return best_pipes, tuning_summary


def _select_validation_operating_threshold(
    y_val: np.ndarray,
    val_probs: np.ndarray,
    cfg: Dict[str, Any],
) -> Tuple[float, Dict[str, Any]]:
    """
    Calibrate operating threshold strictly on validation out-of-fold probabilities.
    Enforces predefined clinical sensitivity/specificity safety floors and maximizes F-beta.
    NEVER touches holdout test data.
    """
    min_sens = float(cfg.get("min_sensitivity", 0.50))
    min_spec = float(cfg.get("min_specificity", 0.45))
    beta = float(cfg.get("beta", 2.0))
    grid = np.linspace(
        float(cfg.get("grid_min", 0.02)),
        float(cfg.get("grid_max", 0.60)),
        int(cfg.get("grid_steps", 59)),
    )

    def _score_threshold(t: float) -> Tuple[float, float, Dict[str, Any]]:
        m = _evaluate_predictions(y_val, val_probs, threshold=float(t))
        tp_rate = m["sensitivity"]
        prec = m["ppv"]
        denom = (beta * beta * prec) + tp_rate
        f_beta = ((1.0 + beta * beta) * prec * tp_rate / denom) if denom > 0 else 0.0
        youden = m["sensitivity"] + m["specificity"] - 1.0
        obj = f_beta + 0.01 * youden
        return obj, youden, m

    best_qualifying: Optional[Tuple[float, float, Dict[str, Any]]] = None
    best_sens_only: Optional[Tuple[float, float, Dict[str, Any]]] = None
    best_youden: Optional[Tuple[float, float, Dict[str, Any]]] = None

    for t in grid:
        obj, youden, m = _score_threshold(float(t))
        if m["sensitivity"] >= min_sens and m["specificity"] >= min_spec:
            if best_qualifying is None or obj > best_qualifying[0]:
                best_qualifying = (obj, float(t), m)
        if m["sensitivity"] >= min_sens:
            if best_sens_only is None or obj > best_sens_only[0]:
                best_sens_only = (obj, float(t), m)
        if best_youden is None or youden > best_youden[0]:
            best_youden = (youden, float(t), m)

    if best_qualifying is not None:
        _, chosen_t, chosen_m = best_qualifying
        rule_used = "f_beta_with_sensitivity_and_specificity_floors"
    elif best_sens_only is not None:
        _, chosen_t, chosen_m = best_sens_only
        rule_used = "f_beta_with_sensitivity_floor_only"
    else:
        assert best_youden is not None
        _, chosen_t, chosen_m = best_youden
        rule_used = "youden_j_fallback"

    return round(float(chosen_t), 4), {
        "selection_split": "train_val_oof_calibrated",
        "selection_rule": rule_used,
        "criteria": {"min_sensitivity": min_sens, "min_specificity": min_spec, "beta": beta},
        "selected_threshold": round(float(chosen_t), 4),
        "validation_metrics_at_threshold": chosen_m,
    }


def _compute_fairness_summary(subgroups: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if not subgroups:
        return {"subgroup_count": 0, "auroc_gap": 0.0, "sensitivity_gap": 0.0, "specificity_gap": 0.0}
    aurocs = [m["auroc"] for m in subgroups.values()]
    sens = [m["sensitivity"] for m in subgroups.values()]
    specs = [m["specificity"] for m in subgroups.values()]
    return {
        "subgroup_count": len(subgroups),
        "auroc_gap": round(float(max(aurocs) - min(aurocs)), 4),
        "sensitivity_gap": round(float(max(sens) - min(sens)), 4),
        "specificity_gap": round(float(max(specs) - min(specs)), 4),
        "min_subgroup_auroc": round(float(min(aurocs)), 4),
        "min_subgroup_sensitivity": round(float(min(sens)), 4),
    }


def _build_operating_thresholds(moderate_threshold: float) -> Dict[str, float]:
    t_mod = round(float(moderate_threshold), 4)
    t_low = round(max(0.01, t_mod * 0.5), 4)
    t_high = round(min(0.85, max(t_mod * 1.75, t_mod + 0.12)), 4)
    t_crit = round(min(0.95, max(t_mod * 2.5, t_high + 0.15)), 4)
    return {"LOW": t_low, "MODERATE": t_mod, "HIGH": t_high, "CRITICAL": t_crit}


def _compute_oof_calibrated_probs(
    best_pipe: Pipeline,
    X_tv: pd.DataFrame,
    y_tv: np.ndarray,
    groups_tv: np.ndarray,
    cal_method: str,
    cv_folds: int,
    seed: int,
) -> np.ndarray:
    """Compute leak-free patient-grouped OOF calibrated probabilities inside train+val."""
    n_pos_patients = len({g for g, yt in zip(groups_tv, y_tv, strict=True) if yt == 1})
    outer_splits = max(2, min(cv_folds, n_pos_patients)) if n_pos_patients >= 2 else 2
    sgkf = StratifiedGroupKFold(n_splits=outer_splits, shuffle=True, random_state=seed)
    oof_probs = np.zeros(len(y_tv), dtype=float)
    for tr_i, va_i in sgkf.split(X_tv, y_tv, groups=groups_tv):
        inner_pos = int(y_tv[tr_i].sum())
        inner_cv = max(2, min(3, inner_pos)) if inner_pos >= 2 else 2
        fold_method = "sigmoid" if inner_pos < 10 else cal_method
        cal = CalibratedClassifierCV(estimator=clone(best_pipe), method=fold_method, cv=inner_cv)
        cal.fit(X_tv.iloc[tr_i], y_tv[tr_i])
        oof_probs[va_i] = cal.predict_proba(X_tv.iloc[va_i])[:, 1]
    return oof_probs


def _train_endpoint(
    df_merged: pd.DataFrame,
    endpoint_code: str,
    model_name: str,
    label_col: str,
    state_col: str,
    cohort_summary: CohortAuditSummary,
    commit_hash: str,
    config: Dict[str, Any],
    registry_dir: Path,
    preserve_existing_artifact: bool = False,
) -> Dict[str, Any]:
    seed = int(config["seed"])
    version = str(config["version"])
    test_size = float(config["test_size"])
    val_size = float(config["val_size"])
    cv_splits = int(config["cv_splits"])
    cal_cfg = config["calibration"]
    thresh_cfg = config["threshold_calibration"]
    candidate_grids = config["candidate_grids"]

    elig = df_merged[df_merged[state_col].isin(["EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"])].copy()
    elig = elig.sort_values(["index_stop", "patient_id", "encounter_id"]).reset_index(drop=True)

    X = elig[FEATURE_NAMES].copy()
    y = elig[label_col].astype(int).values
    groups = elig["patient_id"].astype(str).values

    # Patient-grouped train+val (80%) / untouched holdout test (20%)
    gss_test = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    train_val_idx, test_idx = next(gss_test.split(X, y, groups=groups))

    # Inner train/val split inside train+val for candidate selection
    gss_val = GroupShuffleSplit(n_splits=1, test_size=val_size, random_state=seed)
    tr_rel, val_rel = next(gss_val.split(X.iloc[train_val_idx], y[train_val_idx], groups=groups[train_val_idx]))
    train_idx = train_val_idx[tr_rel]
    val_idx = train_val_idx[val_rel]

    p_tr = set(groups[train_idx])
    p_val = set(groups[val_idx])
    p_te = set(groups[test_idx])
    assert len(p_tr & p_te) == 0 and len(p_val & p_te) == 0 and len(p_tr & p_val) == 0, "Patient split leakage detected!"

    X_tv, y_tv, groups_tv = X.iloc[train_val_idx], y[train_val_idx], groups[train_val_idx]
    X_train, y_train = X.iloc[train_idx], y[train_idx]
    X_val, y_val = X.iloc[val_idx], y[val_idx]
    X_test, y_test = X.iloc[test_idx], y[test_idx]

    n_pos = max(int(y_tv.sum()), 1)
    n_neg = max(int((y_tv == 0).sum()), 1)
    pos_weight = min(float(n_neg / n_pos), 15.0)

    tuned_pipes, tuning_summary = _tune_candidates_cv(
        X_tv=X_tv,
        y_tv=y_tv,
        groups_tv=groups_tv,
        candidate_grids=candidate_grids,
        cv_splits=cv_splits,
        pos_weight=pos_weight,
        seed=seed,
    )

    comparison: Dict[str, Dict[str, Any]] = {}
    best_name = ""
    best_score = -999.0
    best_pipe: Optional[Pipeline] = None

    for cname, pipe in tuned_pipes.items():
        fit_pipe = clone(pipe)
        fit_pipe.fit(X_train, y_train)
        val_prob = fit_pipe.predict_proba(X_val)[:, 1]
        val_metrics = _evaluate_predictions(y_val, val_prob, threshold=0.45)
        test_prob = fit_pipe.predict_proba(X_test)[:, 1]
        test_metrics = _evaluate_predictions(y_test, test_prob, threshold=0.45)
        comparison[cname] = {
            "cv_tuning": tuning_summary[cname],
            "validation": val_metrics,
            "holdout_test": test_metrics,
        }
        sel = tuning_summary[cname]["best_cv_selection_score"]
        if sel > best_score:
            best_score = sel
            best_name = cname
            best_pipe = clone(pipe)

    assert best_pipe is not None

    comparison["lace_index_benchmark"] = {
        "validation": _evaluate_predictions(y_val, _compute_lace_probabilities(X_val), threshold=0.50),
        "holdout_test": _evaluate_predictions(y_test, _compute_lace_probabilities(X_test), threshold=0.50),
    }
    comparison["hospital_score_benchmark"] = {
        "validation": _evaluate_predictions(y_val, _compute_hospital_probabilities(X_val), threshold=0.45),
        "holdout_test": _evaluate_predictions(y_test, _compute_hospital_probabilities(X_test), threshold=0.45),
    }

    # Leak-free validation OOF calibration -> select operating threshold strictly on train_val OOF
    cal_method = (
        "sigmoid"
        if len(np.unique(y_tv)) < 2 or y_tv.sum() < int(cal_cfg.get("min_positives_for_isotonic", 15))
        else "isotonic"
    )
    cal_cv = int(cal_cfg.get("cv_folds", 3))
    oof_cal_probs = _compute_oof_calibrated_probs(
        best_pipe=best_pipe,
        X_tv=X_tv,
        y_tv=y_tv,
        groups_tv=groups_tv,
        cal_method=cal_method,
        cv_folds=cal_cv,
        seed=seed,
    )
    selected_threshold, threshold_calibration = _select_validation_operating_threshold(
        y_val=y_tv,
        val_probs=oof_cal_probs,
        cfg=thresh_cfg,
    )
    operating_thresholds = _build_operating_thresholds(selected_threshold)

    # Fit final uncalibrated base + final calibrated champion on train+val
    fitted_base = clone(best_pipe)
    fitted_base.fit(X_tv, y_tv)

    calibrated_model = CalibratedClassifierCV(estimator=clone(best_pipe), method=cal_method, cv=cal_cv)
    calibrated_model.fit(X_tv, y_tv)

    # Evaluate ONCE on untouched holdout test at validation-calibrated threshold (and @0.45 baseline)
    cal_test_prob = calibrated_model.predict_proba(X_test)[:, 1]
    cal_test_metrics = _evaluate_predictions(y_test, cal_test_prob, threshold=selected_threshold)
    cal_test_metrics_045 = _evaluate_predictions(y_test, cal_test_prob, threshold=0.45)

    # Subgroup analysis on Holdout Test using validation-calibrated threshold
    test_df = elig.iloc[test_idx]
    subgroups: Dict[str, Dict[str, Any]] = {}
    for sg_name, mask in [
        ("age_65_plus", test_df["age_at_discharge"] >= 65),
        ("age_under_65", test_df["age_at_discharge"] < 65),
        ("female", test_df["sex_female"] == 1),
        ("male", test_df["sex_female"] == 0),
    ]:
        m_arr = mask.fillna(False).values
        if m_arr.sum() >= 10:
            subgroups[sg_name] = _evaluate_predictions(y_test[m_arr], cal_test_prob[m_arr], threshold=selected_threshold)
    fairness_summary = _compute_fairness_summary(subgroups)

    # Missing-data sensitivity test (+30% random missingness on vitals/labs)
    rng = np.random.default_rng(seed)
    X_test_noisy = X_test.copy()
    for col in ["latest_systolic_bp", "latest_heart_rate", "latest_glucose", "latest_creatinine"]:
        drop_mask = rng.random(len(X_test_noisy)) < 0.30
        X_test_noisy.loc[drop_mask, col] = np.nan
    noisy_metrics = _evaluate_predictions(
        y_test,
        calibrated_model.predict_proba(X_test_noisy)[:, 1],
        threshold=selected_threshold,
    )

    # Global SHAP / feature importance profile from fitted uncalibrated base
    imp = fitted_base.named_steps["imputer"]
    X_test_imp = pd.DataFrame(imp.transform(X_test), columns=FEATURE_NAMES)
    global_importance: Dict[str, float] = {}
    try:
        clf = fitted_base.named_steps["clf"]
        if best_name in {"random_forest", "xgboost"}:
            explainer = shap.TreeExplainer(clf)
            sv = explainer.shap_values(X_test_imp)
            if isinstance(sv, list):
                sv = sv[1]
            elif getattr(sv, "ndim", 2) == 3:
                sv = sv[:, :, 1]
            mean_abs = np.abs(sv).mean(axis=0)
        else:
            scaler = fitted_base.named_steps["scaler"]
            X_sc = scaler.transform(X_test_imp)
            mean_abs = np.abs(clf.coef_[0] * X_sc.std(axis=0))
        for fname, val in sorted(zip(FEATURE_NAMES, mean_abs, strict=True), key=lambda x: -float(x[1])):
            global_importance[fname] = round(float(val), 5)
    except Exception:
        for fname in FEATURE_NAMES:
            global_importance[fname] = 0.0

    baseline_profile = {
        "prediction_bins": _build_psi_bins(cal_test_prob, n_bins=10),
        "feature_bins": {fname: _build_psi_bins(X_tv[fname].values.astype(float), n_bins=8) for fname in FEATURE_NAMES},
        "baseline_missingness": {fname: round(float(X_tv[fname].isna().mean()), 4) for fname in FEATURE_NAMES},
        "baseline_positive_rate": round(float(y_tv.mean()), 4),
    }

    ver_dir = registry_dir / endpoint_code / version
    ver_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = ver_dir / "model.joblib"
    if not (preserve_existing_artifact and artifact_path.exists()):
        joblib.dump({
            "model": calibrated_model,
            "uncalibrated_base": fitted_base,
            "base_model_type": best_name,
            "feature_names": FEATURE_NAMES,
            "feature_set_version": FEATURE_SET_VERSION,
            "target_endpoint": endpoint_code,
            "operating_thresholds": operating_thresholds,
            "feature_medians": {fname: float(X_tv[fname].median()) if pd.notna(X_tv[fname].median()) else 0.0 for fname in FEATURE_NAMES},
        }, artifact_path)
    artifact_sha256 = _sha256_file(artifact_path)

    baseline_path = ver_dir / "baseline_profile.json"
    baseline_path.write_text(json.dumps(baseline_profile, indent=2), encoding="utf-8")

    best_params = _json_safe_params(fitted_base.named_steps["clf"].get_params())
    env_spec = _capture_environment_spec()

    manifest = {
        "model_name": model_name,
        "version": version,
        "target_endpoint": endpoint_code,
        "feature_set_version": FEATURE_SET_VERSION,
        "base_algorithm": best_name,
        "calibration_method": cal_method,
        "random_seed": seed,
        "artifact_uri": _safe_rel_uri(artifact_path),
        "artifact_sha256": artifact_sha256,
        "training_dataset_uri": cohort_summary.dataset_lineage.get("cohort_csv", {}).get("uri", "ml/data/phase5_ground_truth_cohort.csv"),
        "training_dataset_sha256": cohort_summary.dataset_sha256,
        "dataset_lineage": cohort_summary.dataset_lineage,
        "training_code_commit_hash": commit_hash,
        "training_environment_spec": env_spec,
        "hyperparameters": {
            "base_algorithm": best_name,
            "calibration_method": cal_method,
            "selected_params": tuning_summary[best_name]["best_params"],
            "estimator_params": best_params,
            "candidate_grids": candidate_grids,
        },
        "evidence_disclaimer": str(config.get("evidence_disclaimer", EVIDENCE_DISCLAIMER)),
        "operating_threshold_selected": selected_threshold,
        "operating_thresholds": operating_thresholds,
        "threshold_calibration": threshold_calibration,
        "split_counts": {
            "train_rows": int(len(train_idx)),
            "val_rows": int(len(val_idx)),
            "train_val_rows": int(len(train_val_idx)),
            "holdout_test_rows": int(len(test_idx)),
            "train_patients": int(len(p_tr)),
            "test_patients": int(len(p_te)),
            "patient_overlap": 0,
        },
        "candidate_comparison": comparison,
        "calibrated_champion_holdout": cal_test_metrics,
        "calibrated_champion_holdout_at_0_45": cal_test_metrics_045,
        "subgroup_performance": subgroups,
        "fairness_summary": fairness_summary,
        "missing_data_sensitivity_30pct": noisy_metrics,
        "global_shap_importance": global_importance,
    }
    (ver_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _append_experiment_ledger(ledger_path: Path, run_id: str, manifest: Dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "version": manifest["version"],
        "seed": manifest["random_seed"],
        "target_endpoint": manifest["target_endpoint"],
        "model_name": manifest["model_name"],
        "base_algorithm": manifest["base_algorithm"],
        "calibration_method": manifest["calibration_method"],
        "operating_threshold_selected": manifest["operating_threshold_selected"],
        "selected_params": manifest["hyperparameters"]["selected_params"],
        "validation_metrics_at_threshold": manifest["threshold_calibration"]["validation_metrics_at_threshold"],
        "holdout_metrics": manifest["calibrated_champion_holdout"],
        "fairness_summary": manifest["fairness_summary"],
        "dataset_sha256": manifest["training_dataset_sha256"],
        "artifact_sha256": manifest["artifact_sha256"],
        "artifact_uri": manifest["artifact_uri"],
        "evidence_disclaimer": manifest["evidence_disclaimer"],
    }
    with open(ledger_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def regenerate_v1_baseline_profiles(
    csv_dir: Path = DEFAULT_CSV_DIR,
    registry_dir: Path = REGISTRY_DIR,
    seed: int = 42,
) -> Dict[str, Path]:
    """
    Regenerate `v1.0.0/baseline_profile.json` using the fixed multi-bin `_build_psi_bins`
    while keeping `v1.0.0/model.joblib` and `v1.0.0/manifest.json` completely untouched.
    """
    cohort_df, _ = build_ground_truth_cohorts(csv_dir=csv_dir)
    feat_df, _ = extract_features_for_cohort(cohort_df, csv_dir=csv_dir)
    merged = pd.merge(cohort_df, feat_df, on=["encounter_id", "patient_id"], how="inner")

    updated: Dict[str, Path] = {}
    configs = [
        ("30D_UNPLANNED_READMISSION", "model_a_label", "model_a_outcome_state"),
        ("30D_SEVERE_DETERIORATION", "model_b_label", "model_b_outcome_state"),
    ]
    for endpoint_code, label_col, state_col in configs:
        ver_dir = registry_dir / endpoint_code / "v1.0.0"
        art_path = ver_dir / "model.joblib"
        if not art_path.exists():
            continue
        bundle = joblib.load(art_path)
        cal_model = bundle["model"]

        elig = merged[merged[state_col].isin(["EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"])].copy()
        elig = elig.sort_values(["index_stop", "patient_id", "encounter_id"]).reset_index(drop=True)
        X = elig[FEATURE_NAMES].copy()
        y = elig[label_col].astype(int).values
        groups = elig["patient_id"].astype(str).values

        gss_test = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=seed)
        train_val_idx, test_idx = next(gss_test.split(X, y, groups=groups))
        X_tv, y_tv = X.iloc[train_val_idx], y[train_val_idx]
        X_test = X.iloc[test_idx]
        cal_test_prob = cal_model.predict_proba(X_test)[:, 1]

        baseline_profile = {
            "prediction_bins": _build_psi_bins(cal_test_prob, n_bins=10),
            "feature_bins": {fname: _build_psi_bins(X_tv[fname].values.astype(float), n_bins=8) for fname in FEATURE_NAMES},
            "baseline_missingness": {fname: round(float(X_tv[fname].isna().mean()), 4) for fname in FEATURE_NAMES},
            "baseline_positive_rate": round(float(y_tv.mean()), 4),
        }
        out_path = ver_dir / "baseline_profile.json"
        out_path.write_text(json.dumps(baseline_profile, indent=2), encoding="utf-8")
        updated[endpoint_code] = out_path
    return updated


def run_task1b_training(
    preserve_existing_artifacts: bool = False,
    version: Optional[str] = None,
    seed: Optional[int] = None,
    config_path: Optional[Path] = None,
    csv_dir: Path = DEFAULT_CSV_DIR,
    cohort_output_dir: Optional[Path] = None,
    registry_dir: Path = REGISTRY_DIR,
    experiment_ledger_path: Path = DEFAULT_LEDGER_PATH,
    update_docs_report: bool = False,
) -> Dict[str, Any]:
    config = json.loads(json.dumps(DEFAULT_TRAINING_CONFIG))
    if config_path is not None:
        user_cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        config.update(user_cfg)
    if version is not None:
        config["version"] = version
    if seed is not None:
        config["seed"] = int(seed)

    active_seed = int(config["seed"])
    random.seed(active_seed)
    np.random.seed(active_seed)

    print("=" * 80)
    print(f"MEDIVORA PHASE 6D — COHORT, FEATURES & DUAL-MODEL TRAINING ({config['version']}, seed={active_seed})")
    print("=" * 80)

    cohort_df, cohort_summary = build_ground_truth_cohorts(csv_dir=csv_dir, output_dir=cohort_output_dir)
    print(f"[1/4] Cohort built: {cohort_summary.total_inpatient_discharges} inpatient discharges across {cohort_summary.total_patients} patients.")
    print(f"      Model A eligible={cohort_summary.eligible_model_a_rows} (pos={cohort_summary.model_a_positive}, neg={cohort_summary.model_a_negative}, censored={cohort_summary.model_a_censored})")
    print(f"      Model B eligible={cohort_summary.eligible_model_b_rows} (pos={cohort_summary.model_b_positive}, neg={cohort_summary.model_b_negative}, censored={cohort_summary.model_b_censored})")

    feat_df, qa_report = extract_features_for_cohort(cohort_df, csv_dir=csv_dir)
    print(f"[2/4] Extracted {qa_report['feature_count']} point-in-time features ({qa_report['row_count']} rows, leakage_violations={qa_report['lookahead_leakage_violations']}).")

    merged = pd.merge(cohort_df, feat_df, on=["encounter_id", "patient_id"], how="inner")
    commit_hash = _git_commit_hash()
    run_id = f"run-{config['version']}-s{active_seed}-{uuid.uuid4().hex[:8]}"

    print("[3/4] CV-tuning, calibrating & thresholding Model A (30D_UNPLANNED_READMISSION)...")
    manifest_a = _train_endpoint(
        merged,
        "30D_UNPLANNED_READMISSION",
        "medivora_readmission_30d",
        "model_a_label",
        "model_a_outcome_state",
        cohort_summary,
        commit_hash,
        config=config,
        registry_dir=registry_dir,
        preserve_existing_artifact=preserve_existing_artifacts,
    )
    _append_experiment_ledger(experiment_ledger_path, run_id, manifest_a)
    print(
        f"      Champion: {manifest_a['base_algorithm']} + {manifest_a['calibration_method']} | "
        f"Thresh={manifest_a['operating_threshold_selected']} | "
        f"Holdout AUROC={manifest_a['calibrated_champion_holdout']['auroc']} | "
        f"Sens={manifest_a['calibrated_champion_holdout']['sensitivity']} | "
        f"Brier={manifest_a['calibrated_champion_holdout']['brier_score']}"
    )

    print("[4/4] CV-tuning, calibrating & thresholding Model B (30D_SEVERE_DETERIORATION)...")
    manifest_b = _train_endpoint(
        merged,
        "30D_SEVERE_DETERIORATION",
        "medivora_deterioration_30d",
        "model_b_label",
        "model_b_outcome_state",
        cohort_summary,
        commit_hash,
        config=config,
        registry_dir=registry_dir,
        preserve_existing_artifact=preserve_existing_artifacts,
    )
    _append_experiment_ledger(experiment_ledger_path, run_id, manifest_b)
    print(
        f"      Champion: {manifest_b['base_algorithm']} + {manifest_b['calibration_method']} | "
        f"Thresh={manifest_b['operating_threshold_selected']} | "
        f"Holdout AUROC={manifest_b['calibrated_champion_holdout']['auroc']} | "
        f"Sens={manifest_b['calibrated_champion_holdout']['sensitivity']} | "
        f"Brier={manifest_b['calibrated_champion_holdout']['brier_score']}"
    )

    report = {
        "run_id": run_id,
        "version": config["version"],
        "random_seed": active_seed,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_disclaimer": str(config.get("evidence_disclaimer", EVIDENCE_DISCLAIMER)),
        "cohort_summary": {k: v for k, v in cohort_summary.__dict__.items()},
        "feature_qa_report": qa_report,
        "feature_catalog": [f.__dict__ for f in FEATURE_CATALOG],
        "models": {
            "30D_UNPLANNED_READMISSION": manifest_a,
            "30D_SEVERE_DETERIORATION": manifest_b,
        },
    }

    eval_dir = registry_dir / "evaluation_reports"
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / f"model_evaluation_report_{config['version']}.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    if update_docs_report:
        DOCS_ML_DIR.mkdir(parents=True, exist_ok=True)
        (DOCS_ML_DIR / "model_evaluation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=" * 80)
    print("TRAINING, CALIBRATION & ARTIFACT GENERATION COMPLETE.")
    print("=" * 80)
    return report


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MediVora Reproducible Clinical ML Training Pipeline")
    parser.add_argument("--version", default="v1.1.0", help="Target registry candidate version (default: v1.1.0)")
    parser.add_argument("--seed", type=int, default=42, help="Global deterministic random seed")
    parser.add_argument("--config", type=Path, default=None, help="Path to JSON training config")
    parser.add_argument("--csv-dir", type=Path, default=DEFAULT_CSV_DIR, help="Directory with Synthea CSV inputs")
    parser.add_argument("--cohort-dir", type=Path, default=None, help="Optional output dir for cohort CSV")
    parser.add_argument("--registry-dir", type=Path, default=REGISTRY_DIR, help="Target ML registry directory")
    parser.add_argument("--experiment-ledger", type=Path, default=DEFAULT_LEDGER_PATH, help="JSONL experiment ledger path")
    parser.add_argument("--preserve-artifacts", action="store_true", help="Do not overwrite existing model.joblib")
    parser.add_argument("--regenerate-v1-baselines", action="store_true", help="Only regenerate v1.0.0 baseline_profile.json")
    parser.add_argument("--update-docs-report", action="store_true", help="Also write docs/ml/model_evaluation_report.json")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    if args.regenerate_v1_baselines:
        updated = regenerate_v1_baseline_profiles(csv_dir=args.csv_dir, registry_dir=args.registry_dir, seed=args.seed)
        print("Regenerated v1.0.0 baseline profiles:", {k: str(v) for k, v in updated.items()})
    else:
        run_task1b_training(
            preserve_existing_artifacts=args.preserve_artifacts,
            version=args.version,
            seed=args.seed,
            config_path=args.config,
            csv_dir=args.csv_dir,
            cohort_output_dir=args.cohort_dir,
            registry_dir=args.registry_dir,
            experiment_ledger_path=args.experiment_ledger,
            update_docs_report=args.update_docs_report,
        )
