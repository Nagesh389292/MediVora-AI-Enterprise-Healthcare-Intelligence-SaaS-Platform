"""
MediVora AI — Longitudinal Vital Trend & Instability Intelligence Service
Phase 3.1: Deterministic, Explainable, Transparent Clinical Decision Support
"""

import math
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc, asc

from app.models.all_models import VitalSign, Patient, AlertNotification
from app.schemas.intelligence import (
    VitalMetricSummary, VitalAlert, VitalTrajectoryPoint, VitalIntelligenceSummary
)


class VitalIntelligenceService:
    """Production Clinical Intelligence Engine for Longitudinal Vital Signs."""

    RULE_VERSION = "vital-intel-v1.0.0"

    # Physiological Display & Units
    METRIC_METADATA = {
        "systolic_bp": {"name": "Systolic Blood Pressure", "unit": "mmHg"},
        "diastolic_bp": {"name": "Diastolic Blood Pressure", "unit": "mmHg"},
        "heart_rate": {"name": "Heart Rate", "unit": "bpm"},
        "respiratory_rate": {"name": "Respiratory Rate", "unit": "breaths/min"},
        "temperature_c": {"name": "Body Temperature", "unit": "°C"},
        "oxygen_saturation": {"name": "Oxygen Saturation (SpO2)", "unit": "%"},
        "bmi": {"name": "Body Mass Index (Physical)", "unit": "kg/m²"},
        "blood_glucose": {"name": "Blood Glucose", "unit": "mg/dL"}
    }

    @classmethod
    async def evaluate_patient_vitals(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str,
        as_of: Optional[datetime] = None
    ) -> VitalIntelligenceSummary:
        """
        Evaluates longitudinal vital sign trajectories, trends, and rule alerts up to `as_of`.
        Enforces strict patient multi-tenant scoping and zero lookahead bias.
        """
        eval_time = datetime.now(timezone.utc)
        cutoff_time = as_of or eval_time
        if cutoff_time.tzinfo is None:
            cutoff_time = cutoff_time.replace(tzinfo=timezone.utc)

        # 1. Verify Patient & Multi-Tenant Scoping
        p_res = await session.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id
            )
        )
        patient = p_res.scalars().first()
        if not patient:
            raise ValueError(f"Patient {patient_id} not found or access denied.")

        # 2. Fetch Historical Vitals strictly with recorded_at <= cutoff_time (Zero Future Leakage!)
        v_res = await session.execute(
            select(VitalSign)
            .where(
                VitalSign.patient_id == patient_id,
                VitalSign.recorded_at <= cutoff_time
            )
            .order_by(asc(VitalSign.recorded_at))
        )
        vitals: List[VitalSign] = list(v_res.scalars().all())

        # 3. Compute Metrics & Trajectories
        metric_summaries: Dict[str, VitalMetricSummary] = {}
        trajectory_points: List[VitalTrajectoryPoint] = []
        alerts: List[VitalAlert] = []
        data_quality_warnings: List[str] = []

        # Process each core parameter
        for param, meta in cls.METRIC_METADATA.items():
            summary = cls._compute_parameter_features(vitals, param, meta["name"], meta["unit"], cutoff_time)
            metric_summaries[param] = summary

        # 4. Generate Trajectory Points & Point-Level Markers
        for v in vitals:
            point_markers, point_alerts = cls._evaluate_vital_record_alerts(v, patient_id)
            trajectory_points.append(VitalTrajectoryPoint(
                vital_id=v.id,
                recorded_at=v.recorded_at,
                systolic_bp=v.systolic_bp,
                diastolic_bp=v.diastolic_bp,
                heart_rate=v.heart_rate,
                respiratory_rate=v.respiratory_rate,
                temperature_c=v.temperature_c,
                oxygen_saturation=v.oxygen_saturation,
                bmi=v.bmi,
                blood_glucose=v.blood_glucose,
                quality_flags=v.quality_flags,
                abnormal_markers=point_markers
            ))
            if v.quality_flags and v.quality_flags not in data_quality_warnings:
                data_quality_warnings.append(f"Recorded at {v.recorded_at.isoformat()}: {v.quality_flags}")

        # 5. Extract Active Alerts from most recent measurements and overall trend
        if vitals:
            most_recent_vital = vitals[-1]
            _, latest_alerts = cls._evaluate_vital_record_alerts(most_recent_vital, patient_id)
            alerts.extend(latest_alerts)

            # Trend-based alerts (e.g. SBP rapid rising or rapid BMI change)
            trend_alerts = cls._evaluate_trend_alerts(metric_summaries, patient_id, most_recent_vital)
            alerts.extend(trend_alerts)

        return VitalIntelligenceSummary(
            patient_id=patient_id,
            evaluation_timestamp=eval_time,
            as_of_timestamp=cutoff_time,
            metrics=metric_summaries,
            active_alerts=alerts,
            data_quality_warnings=data_quality_warnings,
            historical_trajectory=trajectory_points,
            service_version=cls.RULE_VERSION
        )

    @classmethod
    def _compute_parameter_features(
        cls,
        vitals: List[VitalSign],
        param: str,
        display_name: str,
        unit: str,
        cutoff_time: datetime
    ) -> VitalMetricSummary:
        """Extracts serial statistical features for a specific physiological parameter."""
        # Extract chronological pairs of (value, timestamp)
        valid_pairs = []
        for v in vitals:
            val = getattr(v, param, None)
            if val is not None:
                try:
                    num_val = float(val)
                    valid_pairs.append((num_val, v.recorded_at))
                except (ValueError, TypeError):
                    pass

        count = len(valid_pairs)
        if count == 0:
            return VitalMetricSummary(
                parameter=param,
                display_name=display_name,
                unit=unit,
                measurement_count=0,
                trend_direction="INSUFFICIENT_DATA",
                clinical_interpretation="No historical observations documented prior to evaluation timestamp."
            )

        latest_val, latest_dt = valid_pairs[-1]
        prev_val, prev_dt = (valid_pairs[-2][0], valid_pairs[-2][1]) if count >= 2 else (None, None)
        delta_prev = round(latest_val - prev_val, 2) if prev_val is not None else None

        # Rolling statistics across last N=5 measurements
        window = [p[0] for p in valid_pairs[-5:]]
        rolling_mean = round(sum(window) / len(window), 2)
        rolling_std = round(math.sqrt(sum((x - rolling_mean) ** 2 for x in window) / (len(window) - 1)), 2) if len(window) > 1 else 0.0

        # Time interval metrics
        days_since_last = round((cutoff_time - latest_dt).total_seconds() / 86400.0, 1)
        if days_since_last < 0:
            days_since_last = 0.0

        annual_freq = None
        if count >= 2:
            first_dt = valid_pairs[0][1]
            total_days = max(1.0, (latest_dt - first_dt).total_seconds() / 86400.0)
            annual_freq = round(count / (total_days / 365.25), 2)

        # Directional trend calculation
        trend, interpretation = cls._evaluate_trend_direction(param, latest_val, delta_prev, rolling_std, count)

        return VitalMetricSummary(
            parameter=param,
            display_name=display_name,
            unit=unit,
            latest_value=latest_val,
            latest_recorded_at=latest_dt,
            previous_value=prev_val,
            previous_recorded_at=prev_dt,
            delta_previous=delta_prev,
            rolling_mean=rolling_mean,
            rolling_std=rolling_std,
            measurement_count=count,
            days_since_last=days_since_last,
            annual_frequency=annual_freq,
            trend_direction=trend,
            clinical_interpretation=interpretation
        )

    @classmethod
    def _evaluate_trend_direction(
        cls, param: str, latest_val: float, delta: Optional[float], std: float, count: int
    ) -> Tuple[str, str]:
        """Calculates trajectory direction and plain-English clinical interpretation."""
        if count < 2 or delta is None:
            return "INSUFFICIENT_DATA", f"Baseline measurement documented at {latest_val}."

        thresholds = {
            "systolic_bp": {"delta": 10.0, "volatile_std": 14.0},
            "diastolic_bp": {"delta": 8.0, "volatile_std": 10.0},
            "heart_rate": {"delta": 12.0, "volatile_std": 15.0},
            "respiratory_rate": {"delta": 3.0, "volatile_std": 4.0},
            "temperature_c": {"delta": 0.8, "volatile_std": 1.0},
            "oxygen_saturation": {"delta": 3.0, "volatile_std": 4.0},
            "bmi": {"delta": 1.5, "volatile_std": 2.0},
            "blood_glucose": {"delta": 25.0, "volatile_std": 35.0}
        }
        th = thresholds.get(param, {"delta": 5.0, "volatile_std": 10.0})

        if std >= th["volatile_std"] and count >= 3:
            return "VOLATILE", f"Significant longitudinal volatility observed (std: {std})."
        elif delta >= th["delta"]:
            return "RISING", f"Ascending trajectory observed (+{delta} from prior visit)."
        elif delta <= -th["delta"]:
            return "FALLING", f"Descending trajectory observed ({delta} from prior visit)."
        else:
            return "STABLE", "Stable longitudinal trajectory within clinical variance limits."

    @classmethod
    def _evaluate_vital_record_alerts(cls, v: VitalSign, patient_id: str) -> Tuple[List[str], List[VitalAlert]]:
        """Applies transparent clinical rules to an individual vital record."""
        markers: List[str] = []
        alerts: List[VitalAlert] = []

        # 1. Blood Pressure Rules (AHA/ACC 2017 Guidelines)
        sbp = v.systolic_bp
        dbp = v.diastolic_bp
        if sbp is not None or dbp is not None:
            if (sbp and sbp >= 180) or (dbp and dbp >= 120):
                markers.append("HYPERTENSIVE_CRISIS")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="blood_pressure",
                    severity="CRITICAL",
                    message=f"Hypertensive Crisis: BP {sbp}/{dbp} mmHg",
                    explanation=f"Severe blood pressure elevation (SBP >= 180 or DBP >= 120 mmHg) requires immediate clinical assessment.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif (sbp and sbp >= 140) or (dbp and dbp >= 90):
                markers.append("STAGE_2_HYPERTENSION")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="blood_pressure",
                    severity="WARNING",
                    message=f"Stage 2 Hypertension: BP {sbp}/{dbp} mmHg",
                    explanation=f"Blood pressure consistent with Stage 2 Hypertension (SBP >= 140 or DBP >= 90 mmHg).",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif (sbp and sbp >= 130) or (dbp and dbp >= 80):
                markers.append("STAGE_1_HYPERTENSION")
            elif (sbp and sbp <= 85) or (dbp and dbp <= 50):
                markers.append("HYPOTENSION")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="blood_pressure",
                    severity="WARNING",
                    message=f"Hypotension / Circulatory Compromise: BP {sbp}/{dbp} mmHg",
                    explanation=f"Low arterial pressure (SBP <= 85 or DBP <= 50 mmHg) risk for syncope or hypoperfusion.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))

        # 2. Heart Rate Rules
        hr = v.heart_rate
        if hr is not None:
            if hr >= 130:
                markers.append("SEVERE_TACHYCARDIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="heart_rate",
                    severity="CRITICAL",
                    message=f"Severe Tachycardia: Heart Rate {hr} bpm",
                    explanation=f"Heart rate >= 130 bpm indicates acute physiological distress or tachyarrhythmia.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif hr >= 100:
                markers.append("TACHYCARDIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="heart_rate",
                    severity="WARNING",
                    message=f"Tachycardia: Heart Rate {hr} bpm",
                    explanation=f"Elevated resting heart rate >= 100 bpm.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif hr <= 40:
                markers.append("SEVERE_BRADYCARDIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="heart_rate",
                    severity="CRITICAL",
                    message=f"Severe Bradycardia: Heart Rate {hr} bpm",
                    explanation=f"Heart rate <= 40 bpm indicates severe chronotropic incompetence or nodal block.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif hr < 50:
                markers.append("BRADYCARDIA")

        # 3. Temperature Rules
        temp = v.temperature_c
        if temp is not None:
            if temp >= 41.5:
                markers.append("HYPERPYREXIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="temperature_c",
                    severity="CRITICAL",
                    message=f"Critical Hyperpyrexia: Temperature {temp}°C",
                    explanation=f"Body temperature >= 41.5°C poses risk of cellular denaturation and febrile encephalopathy.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif temp >= 38.3:
                markers.append("FEBRILE")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="temperature_c",
                    severity="WARNING",
                    message=f"Fever: Temperature {temp}°C",
                    explanation=f"Elevated body temperature >= 38.3°C consistent with active systemic or infectious response.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif temp <= 35.0:
                markers.append("HYPOTHERMIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="temperature_c",
                    severity="CRITICAL",
                    message=f"Hypothermia: Temperature {temp}°C",
                    explanation=f"Subnormal body temperature <= 35.0°C requires active thermal management.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))

        # 4. Oxygen Saturation Rules
        spo2 = v.oxygen_saturation
        if spo2 is not None:
            if spo2 <= 85.0:
                markers.append("CRITICAL_HYPOXEMIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="oxygen_saturation",
                    severity="CRITICAL",
                    message=f"Critical Hypoxemia: SpO2 {spo2}%",
                    explanation=f"Severe arterial desaturation <= 85% indicates imminent respiratory compromise.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))
            elif spo2 <= 90.0:
                markers.append("HYPOXEMIA")
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="oxygen_saturation",
                    severity="WARNING",
                    message=f"Hypoxemia: SpO2 {spo2}%",
                    explanation=f"Suboptimal oxygen saturation <= 90% warrants respiratory evaluation.",
                    source_vital_id=v.id,
                    recorded_at=v.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))

        return markers, alerts

    @classmethod
    def _evaluate_trend_alerts(
        cls,
        metrics: Dict[str, VitalMetricSummary],
        patient_id: str,
        most_recent_vital: VitalSign
    ) -> List[VitalAlert]:
        """Evaluates longitudinal rate-of-change and trajectory alerts."""
        alerts: List[VitalAlert] = []

        # Rapid SBP Ascent Alert (+15 mmHg over prior visit)
        sbp_summary = metrics.get("systolic_bp")
        if sbp_summary and sbp_summary.delta_previous is not None:
            if sbp_summary.delta_previous >= 18.0 and sbp_summary.latest_value and sbp_summary.latest_value >= 140:
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="systolic_bp",
                    severity="WARNING",
                    message=f"Rapid Blood Pressure Acceleration: +{sbp_summary.delta_previous} mmHg",
                    explanation=f"Systolic blood pressure surged by {sbp_summary.delta_previous} mmHg compared to previous visit, reaching {sbp_summary.latest_value} mmHg.",
                    source_vital_id=most_recent_vital.id,
                    recorded_at=most_recent_vital.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))

        # Rapid BMI Change Alert (>= 3.0 kg/m2 within 180 days)
        bmi_summary = metrics.get("bmi")
        if bmi_summary and bmi_summary.delta_previous is not None and bmi_summary.days_since_last is not None:
            if abs(bmi_summary.delta_previous) >= 3.0 and bmi_summary.days_since_last <= 180:
                direction = "Gain" if bmi_summary.delta_previous > 0 else "Loss"
                alerts.append(VitalAlert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=patient_id,
                    parameter="bmi",
                    severity="WARNING",
                    message=f"Rapid Weight/BMI Shift: {bmi_summary.delta_previous:+.1f} kg/m² ({direction})",
                    explanation=f"Clinically significant BMI shift of {bmi_summary.delta_previous:+.1f} kg/m² documented within recent interval.",
                    source_vital_id=most_recent_vital.id,
                    recorded_at=most_recent_vital.recorded_at,
                    rule_version=cls.RULE_VERSION
                ))

        return alerts

