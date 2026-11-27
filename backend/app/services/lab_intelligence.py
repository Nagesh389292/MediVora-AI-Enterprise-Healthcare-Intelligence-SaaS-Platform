"""
MediVora AI — Laboratory Abnormality & Critical Alert Intelligence Service
Phase 3.1: Transparent, Deterministic Clinical Pathology Decision Support
"""

import math
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc, asc, update

from app.models.all_models import LabOrder, LabResult, Patient, AuditLog, User, AlertNotification
from app.schemas.intelligence import (
    LabResultEvaluation, LabAlert, LabIntelligenceSummary, CompactPatientAlertIndicator
)


class LabIntelligenceService:
    """Production Clinical Intelligence Engine for Laboratory Results and Pathology Alerts."""

    RULE_VERSION = "lab-intel-v1.0.0"

    # Canonical Test Catalog with Provenance & Boundaries
    CATALOG = {
        "potassium": {
            "loinc": "2823-3",
            "name": "Serum Potassium",
            "unit": "mmol/L",
            "ref_low": 3.5,
            "ref_high": 5.1,
            "critical_low": 2.8,
            "critical_high": 6.2,
            "category": "Biochemistry",
            "provenance": "Clinical Chemistry Standard / Electrolyte Reference Manual"
        },
        "glucose": {
            "loinc": "2345-7",
            "name": "Serum Glucose (Fasting)",
            "unit": "mg/dL",
            "ref_low": 70.0,
            "ref_high": 99.0,
            "critical_low": 60.0,
            "critical_high": 250.0,
            "category": "Biochemistry",
            "provenance": "American Diabetes Association (ADA) 2024 Standards of Care"
        },
        "hemoglobin a1c": {
            "loinc": "4548-4",
            "name": "Hemoglobin A1c",
            "unit": "%",
            "ref_low": 4.0,
            "ref_high": 5.6,
            "critical_low": None,
            "critical_high": 10.0,
            "category": "Endocrinology",
            "provenance": "ADA Glycemic Assessment Consensus"
        },
        "sodium": {
            "loinc": "2951-2",
            "name": "Serum Sodium",
            "unit": "mmol/L",
            "ref_low": 136.0,
            "ref_high": 145.0,
            "critical_low": 120.0,
            "critical_high": 155.0,
            "category": "Biochemistry",
            "provenance": "Clinical Electrolyte Reference Manual"
        },
        "calcium": {
            "loinc": "17861-6",
            "name": "Total Serum Calcium",
            "unit": "mg/dL",
            "ref_low": 8.6,
            "ref_high": 10.2,
            "critical_low": 6.5,
            "critical_high": 13.0,
            "category": "Biochemistry",
            "provenance": "Endocrine Society Clinical Practice Guidelines"
        },
        "creatinine": {
            "loinc": "2160-0",
            "name": "Serum Creatinine",
            "unit": "mg/dL",
            "ref_low": 0.6,
            "ref_high": 1.2,
            "critical_low": None,
            "critical_high": 3.5,
            "category": "Biochemistry",
            "provenance": "KDIGO 2023 Clinical Practice Guideline for Acute Kidney Injury"
        },
        "urea nitrogen": {
            "loinc": "3094-0",
            "name": "Blood Urea Nitrogen (BUN)",
            "unit": "mg/dL",
            "ref_low": 7.0,
            "ref_high": 20.0,
            "critical_low": None,
            "critical_high": 60.0,
            "category": "Biochemistry",
            "provenance": "Renal Function Standard Reference Catalog"
        },
        "cholesterol": {
            "loinc": "2093-3",
            "name": "Total Cholesterol",
            "unit": "mg/dL",
            "ref_low": 100.0,
            "ref_high": 199.0,
            "critical_low": None,
            "critical_high": 300.0,
            "category": "Lipidology",
            "provenance": "AHA/ACC 2018 Cholesterol Clinical Guidelines"
        },
        "triglyceride": {
            "loinc": "2571-8",
            "name": "Triglycerides",
            "unit": "mg/dL",
            "ref_low": 50.0,
            "ref_high": 149.0,
            "critical_low": None,
            "critical_high": 500.0,
            "category": "Lipidology",
            "provenance": "NCEP ATP III / Endocrine Guidelines"
        },
        "platelet": {
            "loinc": "777-3",
            "name": "Platelet Count",
            "unit": "10*3/uL",
            "ref_low": 150.0,
            "ref_high": 450.0,
            "critical_low": 20.0,
            "critical_high": 1000.0,
            "category": "Hematology",
            "provenance": "Hematology Reference Standards (ASH)"
        },
        "leukocyte": {
            "loinc": "6690-2",
            "name": "White Blood Cell Count (WBC)",
            "unit": "10*3/uL",
            "ref_low": 4.0,
            "ref_high": 11.0,
            "critical_low": 2.0,
            "critical_high": 30.0,
            "category": "Hematology",
            "provenance": "Hematology Reference Standards (ASH)"
        }
    }

    @classmethod
    async def evaluate_patient_labs(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str,
        as_of: Optional[datetime] = None
    ) -> LabIntelligenceSummary:
        """
        Evaluates all laboratory results for a patient up to `as_of`.
        Performs unit normalization, reference-range classification, serial trajectory comparison,
        and alert generation.
        """
        eval_time = datetime.now(timezone.utc)
        cutoff_time = as_of or eval_time
        if cutoff_time.tzinfo is None:
            cutoff_time = cutoff_time.replace(tzinfo=timezone.utc)

        # 1. Verify Patient Scoping
        p_res = await session.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.organization_id == organization_id
            )
        )
        patient = p_res.scalars().first()
        if not patient:
            raise ValueError(f"Patient {patient_id} not found or access denied.")

        # 2. Fetch Orders & Results strictly ordered before cutoff_time
        res_orders = await session.execute(
            select(LabOrder)
            .where(
                LabOrder.patient_id == patient_id,
                LabOrder.organization_id == organization_id,
                LabOrder.order_date <= cutoff_time
            )
            .order_by(asc(LabOrder.order_date))
        )
        orders = list(res_orders.scalars().all())
        order_map = {o.id: o for o in orders}

        if not orders:
            return LabIntelligenceSummary(
                patient_id=patient_id,
                evaluation_timestamp=eval_time,
                evaluated_results_count=0,
                abnormal_count=0,
                critical_count=0,
                results=[],
                active_alerts=[],
                service_version=cls.RULE_VERSION
            )

        order_ids = list(order_map.keys())
        res_results = await session.execute(
            select(LabResult)
            .where(LabResult.order_id.in_(order_ids))
            .order_by(asc(LabResult.verified_at))
        )
        all_results: List[LabResult] = list(res_results.scalars().all())

        # 3. Serial Grouping by Test Name for Delta & Trend Analysis
        history_by_test: Dict[str, List[Tuple[float, datetime, LabResult]]] = {}
        evaluations: List[LabResultEvaluation] = []
        alerts: List[LabAlert] = []
        seen_alert_keys = set()

        abnormal_total = 0
        critical_total = 0

        for r in all_results:
            order = order_map.get(r.order_id)
            test_key = cls._match_test_key(r.test_name)
            config = cls.CATALOG.get(test_key)

            num_val = cls._parse_numeric_value(r.result_value)
            canonical_unit = config["unit"] if config else r.unit
            ref_low = config["ref_low"] if config else r.ref_low
            ref_high = config["ref_high"] if config else r.ref_high
            crit_low = config["critical_low"] if config else None
            crit_high = config["critical_high"] if config else None
            provenance = config["provenance"] if config else "Laboratory Default Reference Bounds"

            # Classification
            classification, is_abn, is_crit, explanation = cls._classify_result(
                num_val, r.result_value, ref_low, ref_high, crit_low, crit_high, r.test_name, canonical_unit
            )

            if is_abn:
                abnormal_total += 1
            if is_crit:
                critical_total += 1

            # Serial delta and trajectory
            delta = None
            trend_dir = "INSUFFICIENT_DATA"
            if test_key and num_val is not None:
                history = history_by_test.setdefault(test_key, [])
                if history:
                    prev_num, prev_dt, prev_res = history[-1]
                    delta = round(num_val - prev_num, 2)
                    trend_dir = cls._calculate_lab_trend(test_key, num_val, prev_num, ref_low, ref_high)
                history.append((num_val, r.verified_at or order.order_date, r))

            eval_item = LabResultEvaluation(
                result_id=r.id,
                order_id=r.order_id,
                patient_id=patient_id,
                test_name=r.test_name,
                loinc_code=config["loinc"] if config else None,
                category=r.category,
                raw_value=r.result_value,
                numeric_value=num_val,
                unit=r.unit,
                canonical_unit=canonical_unit,
                ref_low=ref_low,
                ref_high=ref_high,
                critical_low=crit_low,
                critical_high=crit_high,
                range_provenance=provenance,
                classification=classification,
                is_abnormal=is_abn,
                is_critical=is_crit,
                delta_previous=delta,
                trend_direction=trend_dir,
                clinical_explanation=explanation,
                verified_at=r.verified_at,
                verified_by=r.verified_by
            )
            evaluations.append(eval_item)

            # Generate alerts for abnormal and critical findings
            if is_abn or is_crit:
                alert_key = (r.test_name, r.result_value, str(order.order_date.date() if order.order_date else "today"))
                if alert_key not in seen_alert_keys:
                    seen_alert_keys.add(alert_key)
                    severity = "CRITICAL" if is_crit else "WARNING"
                    alerts.append(LabAlert(
                        alert_id=str(uuid.uuid4()),
                        order_id=r.order_id,
                        patient_id=patient_id,
                        test_name=r.test_name,
                        severity=severity,
                        message=f"{'CRITICAL LAB' if is_crit else 'Abnormal Lab'}: {r.test_name} {r.result_value} {canonical_unit or ''}".strip(),
                        explanation=explanation,
                        source_result_id=r.id,
                        result_value=r.result_value,
                        unit=canonical_unit,
                        timestamp=r.verified_at or order.order_date or eval_time,
                        rule_version=cls.RULE_VERSION
                    ))

        return LabIntelligenceSummary(
            patient_id=patient_id,
            evaluation_timestamp=eval_time,
            evaluated_results_count=len(evaluations),
            abnormal_count=abnormal_total,
            critical_count=critical_total,
            results=evaluations,
            active_alerts=alerts,
            service_version=cls.RULE_VERSION
        )

    @classmethod
    def _match_test_key(cls, name: str) -> Optional[str]:
        n = name.lower()
        for k in cls.CATALOG.keys():
            if k in n:
                return k
        return None

    @classmethod
    def _parse_numeric_value(cls, val_str: str) -> Optional[float]:
        try:
            cleaned = val_str.replace(">", "").replace("<", "").replace("=", "").strip()
            return float(cleaned)
        except (ValueError, TypeError):
            return None

    @classmethod
    def _classify_result(
        cls,
        num_val: Optional[float],
        raw_val: str,
        ref_low: Optional[float],
        ref_high: Optional[float],
        crit_low: Optional[float],
        crit_high: Optional[float],
        test_name: str,
        unit: Optional[str]
    ) -> Tuple[str, bool, bool, str]:
        """Categorizes a result value against reference and panic thresholds."""
        unit_str = f" {unit}" if unit else ""
        if num_val is None:
            raw_upper = raw_val.upper().strip()
            if raw_upper in ["POSITIVE", "DETECTED", "REACTIVE"]:
                return "ABNORMAL_HIGH", True, False, f"{test_name} reported positive finding ({raw_val})."
            elif raw_upper in ["NEGATIVE", "NOT DETECTED", "NON-REACTIVE"]:
                return "NORMAL", False, False, f"{test_name} reported negative / non-reactive finding ({raw_val})."
            return "INDETERMINATE", False, False, f"{test_name} qualitative result: {raw_val}."

        # Critical Check
        if crit_high is not None and num_val >= crit_high:
            return "CRITICAL_HIGH", True, True, f"CRITICAL PANIC VALUE: {test_name} {num_val}{unit_str} exceeds critical panic threshold (>={crit_high}{unit_str}). Immediate clinical intervention required."
        if crit_low is not None and num_val <= crit_low:
            return "CRITICAL_LOW", True, True, f"CRITICAL PANIC VALUE: {test_name} {num_val}{unit_str} below critical panic threshold (<={crit_low}{unit_str}). Immediate clinical intervention required."

        # Reference Bounds Check
        if ref_high is not None and num_val > ref_high:
            return "ABNORMAL_HIGH", True, False, f"Abnormal High: {test_name} {num_val}{unit_str} above reference range (normal: {ref_low}-{ref_high}{unit_str})."
        if ref_low is not None and num_val < ref_low:
            return "ABNORMAL_LOW", True, False, f"Abnormal Low: {test_name} {num_val}{unit_str} below reference range (normal: {ref_low}-{ref_high}{unit_str})."

        return "NORMAL", False, False, f"Normal: {test_name} {num_val}{unit_str} within physiological reference limits ({ref_low}-{ref_high}{unit_str})."

    @classmethod
    def _calculate_lab_trend(cls, test_key: str, current: float, previous: float, ref_low: Optional[float], ref_high: Optional[float]) -> str:
        """Determines whether serial lab values are worsening, improving, or stable."""
        delta = current - previous
        if abs(delta) < 0.01:
            return "STABLE"

        # Tests where higher is generally worse (Glucose, Creatinine, BUN, Cholesterol, Triglycerides)
        higher_worse = ["glucose", "creatinine", "urea nitrogen", "cholesterol", "triglyceride", "hemoglobin a1c"]
        if test_key in higher_worse:
            if ref_high and current > ref_high:
                return "WORSENING" if delta > 0 else "IMPROVING"
            elif ref_low and current < ref_low:
                return "IMPROVING" if delta > 0 else "WORSENING"

        # Electrolytes where deviation from midpoint is worse (Potassium, Sodium, Calcium)
        if ref_low and ref_high:
            mid = (ref_low + ref_high) / 2.0
            dist_curr = abs(current - mid)
            dist_prev = abs(previous - mid)
            if dist_curr > dist_prev + 0.1:
                return "WORSENING"
            elif dist_curr < dist_prev - 0.1:
                return "IMPROVING"

        return "STABLE"

    @classmethod
    async def get_patient_compact_alert_indicator(
        cls,
        session: AsyncSession,
        patient_id: str,
        organization_id: str
    ) -> CompactPatientAlertIndicator:
        """Computes a high-density summary indicator for the Patient Directory table."""
        # Query active AlertNotifications for this patient
        res = await session.execute(
            select(AlertNotification)
            .where(
                AlertNotification.patient_id == patient_id,
                AlertNotification.organization_id == organization_id,
                AlertNotification.is_read == False
            )
            .order_by(desc(AlertNotification.created_at))
        )
        alerts: List[AlertNotification] = list(res.scalars().all())

        if not alerts:
            return CompactPatientAlertIndicator(
                patient_id=patient_id,
                has_active_alerts=False,
                highest_severity=None,
                active_alert_count=0
            )

        severities = [a.severity for a in alerts]
        highest = "CRITICAL" if "CRITICAL" in severities else ("WARNING" if "WARNING" in severities else "INFO")
        types = list(set(a.alert_type for a in alerts))
        latest = alerts[0]

        return CompactPatientAlertIndicator(
            patient_id=patient_id,
            has_active_alerts=True,
            highest_severity=highest,
            active_alert_count=len(alerts),
            latest_alert_timestamp=latest.created_at,
            latest_alert_summary=latest.message,
            alert_types=types
        )

    @classmethod
    async def acknowledge_alert(
        cls,
        session: AsyncSession,
        alert_id: str,
        user_id: str,
        organization_id: str,
        note: Optional[str] = None
    ) -> bool:
        """Acknowledges an alert and records a HIPAA audit trail entry."""
        res = await session.execute(
            select(AlertNotification).where(
                AlertNotification.id == alert_id,
                AlertNotification.organization_id == organization_id
            )
        )
        alert = res.scalars().first()
        if not alert:
            return False

        alert.is_read = True

        audit = AuditLog(
            organization_id=organization_id,
            user_id=user_id,
            action="ACKNOWLEDGE_ALERT",
            resource_type="alert_notifications",
            resource_id=alert_id,
            details={
                "alert_type": alert.alert_type,
                "severity": alert.severity,
                "message": alert.message,
                "acknowledgement_note": note,
                "acknowledged_at": datetime.now(timezone.utc).isoformat()
            }
        )
        session.add(audit)
        await session.commit()
        return True
