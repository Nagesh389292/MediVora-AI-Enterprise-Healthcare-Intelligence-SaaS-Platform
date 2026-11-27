"""
Demographic Subgroup Fairness & Calibration Equity Evaluator (Phase 6D).
Computes subgroup AUROC, TPR/sensitivity (with 95% Wilson CI), FPR, ECE, Brier score,
O:E ratio, calibration slope, and Equal Opportunity ratios without hiding small-sample
uncertainty (`sample_size < 30` -> `INSUFFICIENT_SAMPLE_SIZE`).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score


MIN_EVALUATION_SAMPLE_SIZE = 30
MIN_CALIBRATION_PARITY_SAMPLE_SIZE = 50
EQUAL_OPPORTUNITY_BOUNDS: Tuple[float, float] = (0.90, 1.10)
ECE_PARITY_CAP = 0.08


def classify_age_bracket(age_years: Optional[float]) -> str:
    if age_years is None:
        return "UNKNOWN"
    if age_years < 18.0:
        return "<18"
    if age_years < 40.0:
        return "18-39"
    if age_years < 65.0:
        return "40-64"
    return ">=65"


def normalize_sex(gender: Optional[str]) -> str:
    if not gender:
        return "UNKNOWN"
    val = str(gender).strip().upper()
    if val in {"F", "FEMALE"}:
        return "FEMALE"
    if val in {"M", "MALE"}:
        return "MALE"
    if val in {"UNKNOWN", "UNSPECIFIED", "NONE"}:
        return "UNKNOWN"
    return "OTHER"


def normalize_race_ethnicity(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned or cleaned.upper() in {"UNKNOWN", "NONE", "NULL"}:
        return None
    return cleaned.upper()


def parse_age_years(dob_str: Optional[str], ref_ts: Optional[datetime] = None) -> Optional[float]:
    if not dob_str:
        return None
    try:
        ref = ref_ts or datetime.now(timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)
        dob = datetime.fromisoformat(str(dob_str)[:10]).replace(tzinfo=timezone.utc)
        return round(max(0.0, (ref - dob).days / 365.25), 2)
    except Exception:
        return None


def wilson_interval(successes: int, total: int, z: float = 1.96) -> Optional[List[float]]:
    """95% Wilson score confidence interval for binomial proportions (TPR/FPR)."""
    if total <= 0:
        return None
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half_width = (
        z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    ) / denom
    low = max(0.0, round(center - half_width, 4))
    high = min(1.0, round(center + half_width, 4))
    return [low, high]


def compute_ece_and_bins(
    y_true: Sequence[int],
    y_prob: Sequence[float],
    n_bins: int = 10,
) -> Tuple[Optional[float], List[Dict[str, Any]]]:
    """Compute Expected Calibration Error (ECE) and decile reliability bin summaries."""
    if not y_true:
        return None, []
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    n = len(yt)
    ece = 0.0
    bins_out: List[Dict[str, Any]] = []
    for idx in range(n_bins):
        lo = float(round(edges[idx], 4))
        hi = float(round(edges[idx + 1], 4))
        mask = (yp >= lo) & (yp <= hi if idx == n_bins - 1 else yp < hi)
        cnt = int(mask.sum())
        if cnt > 0:
            mean_pred = round(float(yp[mask].mean()), 4)
            mean_obs = round(float(yt[mask].mean()), 4)
            ece += (cnt / n) * abs(mean_obs - mean_pred)
        else:
            mean_pred = None
            mean_obs = None
        bins_out.append(
            {
                "bin_idx": idx,
                "lower": lo,
                "upper": hi,
                "count": cnt,
                "mean_pred": mean_pred,
                "mean_obs": mean_obs,
            }
        )
    return round(float(ece), 4), bins_out


def compute_calibration_slope(y_true: Sequence[int], y_prob: Sequence[float]) -> Optional[float]:
    """Estimate logistic calibration slope on logit(y_prob) when sample and class balance allow."""
    if len(y_true) < 10 or len(set(y_true)) < 2:
        return None
    yp = np.clip(np.asarray(y_prob, dtype=float), 1e-4, 1.0 - 1e-4)
    logits = np.log(yp / (1.0 - yp))
    if float(np.std(logits)) <= 1e-6:
        return None
    try:
        lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=500)
        lr.fit(logits.reshape(-1, 1), np.asarray(y_true, dtype=int))
        return round(float(lr.coef_[0][0]), 4)
    except Exception:
        return None


def _compute_slice_metrics(
    y_true: List[int],
    y_prob: List[float],
    *,
    threshold: float,
) -> Dict[str, Any]:
    n = len(y_true)
    pos = int(sum(y_true))
    neg = n - pos

    auroc: Optional[float] = None
    if pos > 0 and neg > 0:
        try:
            auroc = round(float(roc_auc_score(y_true, y_prob)), 4)
        except Exception:
            auroc = None

    preds = [1 if p >= threshold else 0 for p in y_prob]
    tp = sum(1 for yt, yp in zip(y_true, preds, strict=True) if yt == 1 and yp == 1)
    fp = sum(1 for yt, yp in zip(y_true, preds, strict=True) if yt == 0 and yp == 1)

    tpr = round(tp / pos, 4) if pos > 0 else None
    fpr = round(fp / neg, 4) if neg > 0 else None
    tpr_ci = wilson_interval(tp, pos) if pos > 0 else None

    ece, _ = compute_ece_and_bins(y_true, y_prob)
    brier = round(float(brier_score_loss(y_true, y_prob)), 4) if n > 0 else None
    expected_sum = float(sum(y_prob))
    oe_ratio = round(float(pos) / expected_sum, 4) if expected_sum > 0 else None
    cal_slope = compute_calibration_slope(y_true, y_prob)

    return {
        "sample_size": n,
        "positive_count": pos,
        "negative_count": neg,
        "auroc": auroc,
        "tpr": tpr,
        "fpr": fpr,
        "wilson_tpr_ci_95": tpr_ci,
        "ece": ece,
        "brier_score": brier,
        "oe_ratio": oe_ratio,
        "calibration_slope": cal_slope,
    }


def evaluate_subgroup_fairness(
    records: Sequence[Dict[str, Any]],
    *,
    threshold: float = 0.45,
    min_sample_size: int = MIN_EVALUATION_SAMPLE_SIZE,
    calibration_sample_threshold: int = MIN_CALIBRATION_PARITY_SAMPLE_SIZE,
    equal_opportunity_bounds: Tuple[float, float] = EQUAL_OPPORTUNITY_BOUNDS,
    ece_parity_cap: float = ECE_PARITY_CAP,
) -> Dict[str, Any]:
    """
    Evaluate fairness & calibration equity across `sex`, `age_bracket`, and `race_ethnicity`.
    Never hides or fabricates parity on small demographic groups (`sample_size < min_sample_size`).
    """
    if not records:
        return {
            "status": "NO_MATURED_OUTCOMES",
            "threshold": threshold,
            "min_sample_size_threshold": min_sample_size,
            "calibration_sample_threshold": calibration_sample_threshold,
            "equal_opportunity_bounds": list(equal_opportunity_bounds),
            "ece_parity_cap": ece_parity_cap,
            "overall": None,
            "subgroups": {},
            "disparity_detected": False,
            "insufficient_sample_subgroups": [],
            "notes": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY — no matured outcomes available for fairness audit.",
        }

    overall_y = [int(r["y_true"]) for r in records]
    overall_p = [float(r["y_prob"]) for r in records]
    overall = _compute_slice_metrics(overall_y, overall_p, threshold=threshold)
    overall_tpr = overall["tpr"]

    has_race = any(normalize_race_ethnicity(r.get("race_ethnicity")) is not None for r in records)
    dimensions: List[Tuple[str, Dict[str, List[Dict[str, Any]]]]] = []
    for dim in ("sex", "age_bracket"):
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for rec in records:
            key = str(rec.get(dim) or "UNKNOWN")
            grouped.setdefault(key, []).append(rec)
        dimensions.append((dim, grouped))

    if has_race:
        race_grouped: Dict[str, List[Dict[str, Any]]] = {}
        for rec in records:
            rval = normalize_race_ethnicity(rec.get("race_ethnicity")) or "UNKNOWN"
            race_grouped.setdefault(rval, []).append(rec)
        dimensions.append(("race_ethnicity", race_grouped))

    subgroups_out: Dict[str, Dict[str, Any]] = {}
    disparity_detected = False
    insufficient_subgroups: List[str] = []

    for dim_name, grouped in dimensions:
        dim_map: Dict[str, Any] = {}
        for slice_name, items in sorted(grouped.items()):
            yt = [int(x["y_true"]) for x in items]
            yp = [float(x["y_prob"]) for x in items]
            metrics = _compute_slice_metrics(yt, yp, threshold=threshold)

            eo_ratio: Optional[float] = None
            if overall_tpr is not None and overall_tpr > 0 and metrics["tpr"] is not None:
                eo_ratio = round(metrics["tpr"] / overall_tpr, 4)

            n = metrics["sample_size"]
            flags: List[str] = []
            if n < min_sample_size:
                status = "INSUFFICIENT_SAMPLE_SIZE"
                cal_status = "INSUFFICIENT_SAMPLE_SIZE_CALIBRATION"
                flags.append("INSUFFICIENT_SAMPLE_SIZE")
                insufficient_subgroups.append(f"{dim_name}:{slice_name}")
            else:
                status = "EVALUATED"
                cal_status = (
                    "EVALUATED"
                    if n >= calibration_sample_threshold
                    else "INSUFFICIENT_SAMPLE_SIZE_CALIBRATION"
                )
                if eo_ratio is not None and (
                    eo_ratio < equal_opportunity_bounds[0] or eo_ratio > equal_opportunity_bounds[1]
                ):
                    flags.append("EQUAL_OPPORTUNITY_DISPARITY")
                    disparity_detected = True
                if (
                    n >= calibration_sample_threshold
                    and metrics["ece"] is not None
                    and metrics["ece"] >= ece_parity_cap
                ):
                    flags.append("ECE_EXCEEDS_PARITY_CAP")
                    disparity_detected = True

            dim_map[slice_name] = {
                **metrics,
                "equal_opportunity_ratio": eo_ratio,
                "status": status,
                "calibration_parity_status": cal_status,
                "parity_flags": flags,
            }
        subgroups_out[dim_name] = dim_map

    if not has_race:
        subgroups_out["race_ethnicity"] = {
            "NOT_RECORDED_IN_EHR_SCHEMA": {
                "sample_size": len(records),
                "status": "ATTRIBUTE_NOT_COLLECTED",
                "calibration_parity_status": "ATTRIBUTE_NOT_COLLECTED",
                "parity_flags": ["ATTRIBUTE_NOT_COLLECTED"],
                "notes": "Patient table does not store race/ethnicity; subgroup audit unavailable until collected.",
            }
        }

    return {
        "status": "EVALUATED" if len(records) >= min_sample_size else "LIMITED_OVERALL_SAMPLE",
        "threshold": threshold,
        "min_sample_size_threshold": min_sample_size,
        "calibration_sample_threshold": calibration_sample_threshold,
        "equal_opportunity_bounds": list(equal_opportunity_bounds),
        "ece_parity_cap": ece_parity_cap,
        "overall": overall,
        "subgroups": subgroups_out,
        "disparity_detected": disparity_detected,
        "insufficient_sample_subgroups": insufficient_subgroups,
        "notes": (
            "SYNTHETIC_WORKFLOW_VALIDATION_ONLY — subgroups with N < 30 are flagged "
            "INSUFFICIENT_SAMPLE_SIZE instead of fabricating parity."
        ),
    }


def build_fairness_records_from_patients(
    matched_rows: Sequence[Tuple[int, float, Any, Optional[datetime]]],
) -> List[Dict[str, Any]]:
    """Convert `(y_true, y_prob, Patient, reference_timestamp)` tuples into fairness records."""
    records: List[Dict[str, Any]] = []
    for y_true, y_prob, patient, ref_ts in matched_rows:
        age = parse_age_years(getattr(patient, "date_of_birth", None), ref_ts)
        race_raw = (
            getattr(patient, "race_ethnicity", None)
            or getattr(patient, "race", None)
            or getattr(patient, "ethnicity", None)
        )
        records.append(
            {
                "y_true": int(y_true),
                "y_prob": float(y_prob),
                "sex": normalize_sex(getattr(patient, "gender", None)),
                "age_bracket": classify_age_bracket(age),
                "race_ethnicity": normalize_race_ethnicity(race_raw),
            }
        )
    return records
