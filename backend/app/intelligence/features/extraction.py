"""
Point-in-Time Database Feature Extraction (Phase 5 Task 2 / Phase 6D Contract Parity).
Strictly enforces canonical FeatureSpec contracts (`contracts.py`), biological plausibility
bounds, temporal lookback windows, and anti-leakage cutoff (`observed <= index_ts`).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.intelligence.features.contracts import (
    FEATURE_SET_VERSION,
    FEATURE_SPECS_BY_NAME,
    REQUIRED_FEATURE_ORDER,
    validate_feature_value,
)
from app.models.all_models import (
    Condition,
    Encounter,
    LabOrder,
    LabResult,
    Patient,
    Prescription,
    VitalSign,
)

__all__ = [
    "FEATURE_SET_VERSION",
    "REQUIRED_FEATURE_ORDER",
    "ExtractedFeatureResult",
    "extract_point_in_time_features",
]


@dataclass
class ExtractedFeatureResult:
    features: Dict[str, Optional[float]]
    completeness_score: float
    feature_availability_timestamp: datetime
    feature_extraction_timestamp: datetime
    missing_fields: List[str]


def _ensure_tz(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_dob_age(dob_str: Optional[str], ref_ts: datetime) -> Optional[float]:
    if not dob_str:
        return None
    try:
        dob = datetime.fromisoformat(str(dob_str)[:10]).replace(tzinfo=timezone.utc)
        raw_age = round(max(0.0, (ref_ts - dob).days / 365.25), 2)
        return validate_feature_value("age_at_discharge", raw_age)
    except Exception:
        return None


async def extract_point_in_time_features(
    db: AsyncSession,
    organization_id: str,
    patient_id: str,
    encounter_id: str,
    index_ts: datetime,
    simulate_insufficient_data: bool = False,
) -> ExtractedFeatureResult:
    index_ts = _ensure_tz(index_ts) or datetime.now(timezone.utc)
    extraction_ts = datetime.now(timezone.utc)
    if extraction_ts < index_ts:
        extraction_ts = index_ts

    pat = (
        await db.execute(
            select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
        )
    ).scalars().first()
    enc = (
        await db.execute(
            select(Encounter).where(
                Encounter.id == encounter_id,
                Encounter.patient_id == patient_id,
                Encounter.organization_id == organization_id,
            )
        )
    ).scalars().first()

    if pat is None or enc is None:
        raise ValueError("Patient or encounter not found within organization boundary.")

    if simulate_insufficient_data:
        sparse: Dict[str, Optional[float]] = {k: None for k in REQUIRED_FEATURE_ORDER}
        sparse["age_at_discharge"] = _parse_dob_age(pat.date_of_birth, index_ts)
        sparse["sex_female"] = validate_feature_value(
            "sex_female", 1.0 if str(pat.gender).upper().startswith("F") else 0.0
        )
        present = sum(1 for v in sparse.values() if v is not None)
        return ExtractedFeatureResult(
            features=sparse,
            completeness_score=round(present / len(REQUIRED_FEATURE_ORDER), 4),
            feature_availability_timestamp=index_ts,
            feature_extraction_timestamp=extraction_ts,
            missing_fields=[k for k, v in sparse.items() if v is None],
        )

    started = _ensure_tz(enc.started_at) or index_ts
    ended = _ensure_tz(enc.ended_at) or index_ts
    ref_end = min(ended, index_ts)
    los_hours = round(max(0.0, (ref_end - started).total_seconds() / 3600.0), 2)

    # Prior encounters strictly <= index_ts (excluding current encounter) honoring FeatureSpec lookback caps
    all_encs = (
        await db.execute(
            select(Encounter).where(Encounter.patient_id == patient_id, Encounter.organization_id == organization_id)
        )
    ).scalars().all()
    win_inp = started - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_inpatient_count_365d"].temporal_window_hours)
    win_ed = started - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_ed_visits_180d"].temporal_window_hours)
    win_out = started - timedelta(hours=FEATURE_SPECS_BY_NAME["prior_outpatient_visits_180d"].temporal_window_hours)

    prior_inp = 0
    prior_ed = 0
    prior_out = 0
    latest_avail = started
    for e in all_encs:
        e_start = _ensure_tz(e.started_at)
        if e.id == encounter_id or e_start is None or e_start > index_ts or e_start >= started:
            continue
        if e_start > latest_avail:
            latest_avail = e_start
        etype = (e.encounter_type or "").lower()
        if e_start >= win_inp and "inpatient" in etype:
            prior_inp += 1
        if e_start >= win_ed and ("emergency" in etype or etype == "ed"):
            prior_ed += 1
        if e_start >= win_out and ("outpatient" in etype or "ambulatory" in etype or "wellness" in etype):
            prior_out += 1

    # Latest vital signs recorded <= index_ts within per-feature temporal_window_hours and plausible bounds
    vitals = (
        await db.execute(
            select(VitalSign)
            .where(VitalSign.patient_id == patient_id)
            .order_by(VitalSign.recorded_at.desc())
        )
    ).scalars().all()
    vital_attr_map = {
        "latest_systolic_bp": "systolic_bp",
        "latest_diastolic_bp": "diastolic_bp",
        "latest_heart_rate": "heart_rate",
        "latest_respiratory_rate": "respiratory_rate",
        "latest_bmi": "bmi",
    }
    vital_vals: Dict[str, Optional[float]] = {k: None for k in vital_attr_map}
    for v in vitals:
        v_ts = _ensure_tz(v.recorded_at)
        if v_ts is None or v_ts > index_ts:
            continue
        for fname, attr in vital_attr_map.items():
            if vital_vals[fname] is not None:
                continue
            win_start = index_ts - timedelta(hours=FEATURE_SPECS_BY_NAME[fname].temporal_window_hours)
            if v_ts < win_start:
                continue
            raw_attr = getattr(v, attr, None)
            if raw_attr is None:
                continue
            validated = validate_feature_value(fname, float(raw_attr))
            if validated is not None:
                vital_vals[fname] = validated
                if v_ts > latest_avail:
                    latest_avail = v_ts

    # Latest laboratory results recorded <= index_ts within temporal_window_hours and plausible bounds
    lab_rows = (
        await db.execute(
            select(LabResult, LabOrder)
            .join(LabOrder, LabResult.order_id == LabOrder.id)
            .where(LabOrder.patient_id == patient_id, LabOrder.organization_id == organization_id)
            .order_by(LabResult.verified_at.desc(), LabOrder.order_date.desc())
        )
    ).all()
    lab_vals: Dict[str, Optional[float]] = {
        "latest_glucose": None,
        "latest_creatinine": None,
        "latest_urea_nitrogen": None,
    }
    for res_row, order_row in lab_rows:
        r_ts = _ensure_tz(res_row.verified_at) or _ensure_tz(order_row.collected_at) or _ensure_tz(order_row.order_date)
        if r_ts is None or r_ts > index_ts:
            continue
        try:
            num_val = float(str(res_row.result_value).strip())
        except (TypeError, ValueError):
            continue
        tname = (res_row.test_name or "").lower()
        target_lab: Optional[str] = None
        if "glucose" in tname:
            target_lab = "latest_glucose"
        elif "creatinine" in tname:
            target_lab = "latest_creatinine"
        elif "urea" in tname or "bun" in tname:
            target_lab = "latest_urea_nitrogen"
        if target_lab is None or lab_vals[target_lab] is not None:
            continue
        lab_win_start = index_ts - timedelta(hours=FEATURE_SPECS_BY_NAME[target_lab].temporal_window_hours)
        if r_ts < lab_win_start:
            continue
        validated_lab = validate_feature_value(target_lab, num_val)
        if validated_lab is not None:
            lab_vals[target_lab] = validated_lab
            if r_ts > latest_avail:
                latest_avail = r_ts

    # Conditions & Prescriptions active <= index_ts within canonical lookback caps
    cond_cutoff = index_ts - timedelta(hours=FEATURE_SPECS_BY_NAME["active_conditions_count"].temporal_window_hours)
    conds = (
        await db.execute(select(Condition).where(Condition.patient_id == patient_id))
    ).scalars().all()
    active_conds = 0
    for c in conds:
        rec_dt = _ensure_tz(c.recorded_at or c.onset_date)
        in_window = rec_dt is None or (cond_cutoff <= rec_dt <= index_ts)
        if in_window and (c.clinical_status or "ACTIVE").upper() in {"ACTIVE", "CHRONIC"}:
            active_conds += 1

    med_cutoff = index_ts - timedelta(hours=FEATURE_SPECS_BY_NAME["active_medications_count"].temporal_window_hours)
    rxs = (
        await db.execute(select(Prescription).where(Prescription.patient_id == patient_id))
    ).scalars().all()
    active_meds = 0
    for p in rxs:
        signed_dt = _ensure_tz(p.signed_at)
        in_window = signed_dt is None or (med_cutoff <= signed_dt <= index_ts)
        if in_window and (p.status or "ACTIVE").upper() == "ACTIVE":
            active_meds += 1

    raw_features: Dict[str, Optional[float]] = {
        "age_at_discharge": _parse_dob_age(pat.date_of_birth, index_ts),
        "sex_female": 1.0 if str(pat.gender).upper().startswith("F") else 0.0,
        "index_los_hours": los_hours,
        "prior_inpatient_count_365d": float(prior_inp),
        "prior_ed_visits_180d": float(prior_ed),
        "prior_outpatient_visits_180d": float(prior_out),
        "latest_systolic_bp": vital_vals["latest_systolic_bp"],
        "latest_diastolic_bp": vital_vals["latest_diastolic_bp"],
        "latest_heart_rate": vital_vals["latest_heart_rate"],
        "latest_respiratory_rate": vital_vals["latest_respiratory_rate"],
        "latest_bmi": vital_vals["latest_bmi"],
        "latest_glucose": lab_vals["latest_glucose"],
        "latest_creatinine": lab_vals["latest_creatinine"],
        "latest_urea_nitrogen": lab_vals["latest_urea_nitrogen"],
        "active_conditions_count": float(active_conds),
        "active_medications_count": float(active_meds),
    }

    features: Dict[str, Optional[float]] = {
        fname: validate_feature_value(fname, raw_features.get(fname))
        for fname in REQUIRED_FEATURE_ORDER
    }

    missing = [k for k, v in features.items() if v is None]
    completeness = round((len(REQUIRED_FEATURE_ORDER) - len(missing)) / len(REQUIRED_FEATURE_ORDER), 4)
    if latest_avail > index_ts:
        latest_avail = index_ts

    return ExtractedFeatureResult(
        features=features,
        completeness_score=completeness,
        feature_availability_timestamp=latest_avail,
        feature_extraction_timestamp=extraction_ts,
        missing_fields=missing,
    )
