"""
Canonical Clinical Feature Contracts (Phase 6D).
Single source of truth shared by offline cohort feature extraction
(`ml/preprocessing/feature_extractor.py`) and online point-in-time inference
(`backend/app/intelligence/features/extraction.py`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Optional


FEATURE_SET_VERSION = "feat-v1.0.0"


@dataclass(frozen=True)
class FeatureSpec:
    feature_name: str
    feature_version: str
    feature_group: str
    data_type: str
    unit_of_measure: str
    source_table: str
    source_column: str
    temporal_window_hours: int
    lookahead_restriction_hours: int
    is_available_at_prediction_time: bool
    missingness_handling: str
    imputation_strategy: str
    clinical_rationale: str
    min_plausible: float
    max_plausible: float


FEATURE_CATALOG: List[FeatureSpec] = [
    FeatureSpec("age_at_discharge", FEATURE_SET_VERSION, "DEMOGRAPHICS", "FLOAT", "years", "patients", "BIRTHDATE", 876000, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Baseline patient chronological frailty", 0.0, 120.0),
    FeatureSpec("sex_female", FEATURE_SET_VERSION, "DEMOGRAPHICS", "INTEGER", "boolean", "patients", "GENDER", 876000, 0, True, "IMPUTE_ZERO", "ZERO", "Demographic biological sex indicator", 0.0, 1.0),
    FeatureSpec("index_los_hours", FEATURE_SET_VERSION, "ENCOUNTER_HISTORY", "FLOAT", "hours", "encounters", "STOP-START", 720, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Index inpatient length of stay acuity proxy", 0.0, 4380.0),
    FeatureSpec("prior_inpatient_count_365d", FEATURE_SET_VERSION, "ENCOUNTER_HISTORY", "INTEGER", "count", "encounters", "ENCOUNTERCLASS", 8760, 0, True, "IMPUTE_ZERO", "ZERO", "Prior 1-year acute hospitalization burden", 0.0, 100.0),
    FeatureSpec("prior_ed_visits_180d", FEATURE_SET_VERSION, "ENCOUNTER_HISTORY", "INTEGER", "count", "encounters", "ENCOUNTERCLASS", 4320, 0, True, "IMPUTE_ZERO", "ZERO", "Recent emergency department utilization", 0.0, 100.0),
    FeatureSpec("prior_outpatient_visits_180d", FEATURE_SET_VERSION, "ENCOUNTER_HISTORY", "INTEGER", "count", "encounters", "ENCOUNTERCLASS", 4320, 0, True, "IMPUTE_ZERO", "ZERO", "Ambulatory care continuity exposure", 0.0, 200.0),
    FeatureSpec("latest_systolic_bp", FEATURE_SET_VERSION, "VITALS_DYNAMICS", "FLOAT", "mmHg", "observations", "Systolic Blood Pressure", 720, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Hemodynamic stability at discharge", 50.0, 280.0),
    FeatureSpec("latest_diastolic_bp", FEATURE_SET_VERSION, "VITALS_DYNAMICS", "FLOAT", "mmHg", "observations", "Diastolic Blood Pressure", 720, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Perfusion pressure indicator", 30.0, 160.0),
    FeatureSpec("latest_heart_rate", FEATURE_SET_VERSION, "VITALS_DYNAMICS", "FLOAT", "bpm", "observations", "Heart rate", 720, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Tachycardia/bradycardia instability signal", 25.0, 240.0),
    FeatureSpec("latest_respiratory_rate", FEATURE_SET_VERSION, "VITALS_DYNAMICS", "FLOAT", "breaths/min", "observations", "Respiratory rate", 720, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Respiratory distress and sepsis early marker", 6.0, 60.0),
    FeatureSpec("latest_bmi", FEATURE_SET_VERSION, "VITALS_DYNAMICS", "FLOAT", "kg/m2", "observations", "Body Mass Index", 8760, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Physical BMI (strictly excluding percentile codes)", 10.0, 80.0),
    FeatureSpec("latest_glucose", FEATURE_SET_VERSION, "LABORATORY", "FLOAT", "mg/dL", "observations", "Glucose", 2160, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Dysglycemia metabolic risk marker", 20.0, 900.0),
    FeatureSpec("latest_creatinine", FEATURE_SET_VERSION, "LABORATORY", "FLOAT", "mg/dL", "observations", "Creatinine", 2160, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Renal dysfunction indicator", 0.2, 20.0),
    FeatureSpec("latest_urea_nitrogen", FEATURE_SET_VERSION, "LABORATORY", "FLOAT", "mg/dL", "observations", "Urea Nitrogen", 2160, 0, True, "IMPUTE_MEDIAN", "MEDIAN", "Azotemia and volume status marker", 2.0, 150.0),
    FeatureSpec("active_conditions_count", FEATURE_SET_VERSION, "ENCOUNTER_HISTORY", "INTEGER", "count", "conditions", "CODE", 87600, 0, True, "IMPUTE_ZERO", "ZERO", "Multimorbidity burden at prediction time", 0.0, 100.0),
    FeatureSpec("active_medications_count", FEATURE_SET_VERSION, "CARE_COMPANION", "INTEGER", "count", "medications", "CODE", 4320, 0, True, "IMPUTE_ZERO", "ZERO", "Polypharmacy risk indicator", 0.0, 60.0),
]

FEATURE_SPECS_BY_NAME: Dict[str, FeatureSpec] = {spec.feature_name: spec for spec in FEATURE_CATALOG}
REQUIRED_FEATURE_ORDER: List[str] = [spec.feature_name for spec in FEATURE_CATALOG]


def validate_feature_value(name: str, value: Optional[float]) -> Optional[float]:
    """
    Enforce canonical biological plausibility bounds [min_plausible, max_plausible].
    Returns None (fail-closed to missingness) for NaN/Inf or out-of-range values.
    """
    spec = FEATURE_SPECS_BY_NAME.get(name)
    if spec is None:
        raise KeyError(f"Unknown feature '{name}' for feature set '{FEATURE_SET_VERSION}'.")
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric):
        return None
    if numeric < spec.min_plausible or numeric > spec.max_plausible:
        return None
    return numeric
