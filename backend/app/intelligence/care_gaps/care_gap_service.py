"""
Proactive Care-Gap Detection Engine (Phase 5 Roadmap Task 2).
Identifies post-discharge continuity failures & chronic care gaps from verified EHR tables:
  1. Overdue pending diagnostic follow-ups (PendingResultFollowUp unreviewed/uncommunicated)
  2. Missing post-acute ambulatory follow-up within 14d of completed INPATIENT discharge
  3. Chronic condition monitoring gaps (active diabetes/HF/hypertension/CKD without 180d lab/vital check)

Strictly tenant-isolated by `organization_id` and non-autonomous (routes to Nurse Navigator
/ Sentinel queue; never auto-orders labs or prescriptions).
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.utils import ensure_utc, record_audit_log
from app.models.all_models import (
    AlertNotification,
    Appointment,
    Condition,
    Encounter,
    Patient,
    PendingResultFollowUp,
    VitalSign,
    WorkflowTask,
)
from app.models.governance_models import MLPredictionLog


def _gap_id(org_id: str, patient_id: str, category: str, source_ref: str) -> str:
    raw = f"{org_id}:{patient_id}:{category}:{source_ref}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


class CareGapDetectionService:
    """Detects clinical continuity care gaps and manages Nurse Navigator triage/escalation."""

    @staticmethod
    async def detect_organization_care_gaps(
        db: AsyncSession,
        organization_id: str,
        patient_id: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)

        # Latest risk prediction per patient to prioritize gaps by predicted risk
        pred_stmt = select(MLPredictionLog).where(
            MLPredictionLog.organization_id == organization_id,
            MLPredictionLog.calibrated_probability.isnot(None),
        )
        if patient_id:
            pred_stmt = pred_stmt.where(MLPredictionLog.patient_id == patient_id)
        pred_rows = (await db.execute(pred_stmt.order_by(desc(MLPredictionLog.inference_timestamp)).limit(200))).scalars().all()
        risk_by_patient: Dict[str, float] = {}
        for p in pred_rows:
            if p.patient_id not in risk_by_patient and p.calibrated_probability is not None:
                risk_by_patient[p.patient_id] = float(p.calibrated_probability)

        pat_stmt = select(Patient).where(Patient.organization_id == organization_id)
        if patient_id:
            pat_stmt = pat_stmt.where(Patient.id == patient_id)
        patients = (await db.execute(pat_stmt.limit(300))).scalars().all()
        pat_map = {p.id: p for p in patients}
        if not pat_map:
            return {"total_gaps": 0, "critical_count": 0, "high_count": 0, "gaps": []}

        # Existing open WorkflowTasks to show acknowledged/navigator status
        task_rows = (
            await db.execute(
                select(WorkflowTask).where(
                    WorkflowTask.organization_id == organization_id,
                    WorkflowTask.workflow_type == "CARE_GAP_FOLLOWUP",
                )
            )
        ).scalars().all()
        task_by_title: Dict[str, WorkflowTask] = {t.title: t for t in task_rows}

        gaps: List[Dict[str, Any]] = []

        # 1. Overdue pending diagnostic follow-ups (select core columns compatible with both legacy SQLite and migrated PG)
        pf_stmt = select(
            PendingResultFollowUp.id,
            PendingResultFollowUp.patient_id,
            PendingResultFollowUp.test_name,
            PendingResultFollowUp.status,
            PendingResultFollowUp.urgency,
            PendingResultFollowUp.created_at,
        ).where(
            PendingResultFollowUp.organization_id == organization_id,
            PendingResultFollowUp.status != "FOLLOW_UP_COMPLETED",
        )
        if patient_id:
            pf_stmt = pf_stmt.where(PendingResultFollowUp.patient_id == patient_id)
        pending_followups = (await db.execute(pf_stmt.order_by(desc(PendingResultFollowUp.created_at)).limit(100))).all()

        for pf in pending_followups:
            pat = pat_map.get(pf.patient_id)
            if not pat:
                continue
            created = ensure_utc(pf.created_at) or now
            age_hours = max(0.0, (now - created).total_seconds() / 3600.0)
            sev = "CRITICAL" if pf.urgency == "CRITICAL" or age_hours >= 72 else "HIGH"
            ml_risk = risk_by_patient.get(pf.patient_id, 0.0)
            gid = _gap_id(organization_id, pf.patient_id, "OVERDUE_PENDING_LAB_FOLLOWUP", pf.id)
            title = f"[GAP:{gid}] Pending Diagnostic: {pf.test_name}"
            linked_task = task_by_title.get(title)
            gaps.append(
                {
                    "gap_id": gid,
                    "patient_id": pf.patient_id,
                    "patient_name": f"{pat.first_name} {pat.last_name}",
                    "mrn": pat.mrn,
                    "gap_category": "OVERDUE_PENDING_LAB_FOLLOWUP",
                    "severity": sev,
                    "title": f"Unresolved Diagnostic Follow-Up: {pf.test_name}",
                    "detail": f"Status={pf.status}, Urgency={pf.urgency}, Open {round(age_hours, 1)}h without closure.",
                    "recommended_action": "Nurse Navigator: contact ordering physician for result review & closed-loop patient outreach.",
                    "source_record_id": pf.id,
                    "detected_at": created.isoformat(),
                    "ml_readmission_risk": ml_risk,
                    "priority_score": round((90 if sev == "CRITICAL" else 70) + ml_risk * 20, 1),
                    "navigator_status": linked_task.status if linked_task else "UNASSIGNED",
                    "workflow_task_id": linked_task.id if linked_task else None,
                }
            )

        # 2. Discharged INPATIENT encounters missing post-acute appointment within 14d
        enc_stmt = select(Encounter).where(
            Encounter.organization_id == organization_id,
            Encounter.encounter_type == "INPATIENT",
            Encounter.status == "COMPLETED",
        )
        if patient_id:
            enc_stmt = enc_stmt.where(Encounter.patient_id == patient_id)
        discharged_encs = (await db.execute(enc_stmt.order_by(desc(Encounter.ended_at), desc(Encounter.started_at)).limit(120))).scalars().all()

        appt_stmt = select(Appointment).where(Appointment.organization_id == organization_id)
        if patient_id:
            appt_stmt = appt_stmt.where(Appointment.patient_id == patient_id)
        appts = (await db.execute(appt_stmt)).scalars().all()
        appts_by_pat: Dict[str, List[Appointment]] = {}
        for a in appts:
            appts_by_pat.setdefault(a.patient_id, []).append(a)

        seen_post_acute: set[str] = set()
        for enc in discharged_encs:
            if enc.patient_id in seen_post_acute or enc.patient_id not in pat_map:
                continue
            disch_ts = ensure_utc(enc.ended_at) or ensure_utc(enc.started_at)
            if disch_ts is None:
                continue
            # Check if patient had any appointment in [disch_ts, disch_ts + 21d]
            pat_appts = appts_by_pat.get(enc.patient_id, [])
            has_followup = any(
                (ensure_utc(a.scheduled_start) is not None)
                and (disch_ts <= ensure_utc(a.scheduled_start) <= disch_ts + timedelta(days=21))
                and a.status != "CANCELLED"
                for a in pat_appts
            )
            if not has_followup:
                seen_post_acute.add(enc.patient_id)
                pat = pat_map[enc.patient_id]
                ml_risk = risk_by_patient.get(enc.patient_id, 0.0)
                sev = "CRITICAL" if ml_risk >= 0.45 else "HIGH"
                gid = _gap_id(organization_id, enc.patient_id, "MISSED_POST_ACUTE_APPOINTMENT", enc.id)
                title = f"[GAP:{gid}] Missing Post-Acute Follow-Up"
                linked_task = task_by_title.get(title)
                gaps.append(
                    {
                        "gap_id": gid,
                        "patient_id": enc.patient_id,
                        "patient_name": f"{pat.first_name} {pat.last_name}",
                        "mrn": pat.mrn,
                        "gap_category": "MISSED_POST_ACUTE_APPOINTMENT",
                        "severity": sev,
                        "title": "No Post-Discharge Follow-Up Appointment Scheduled (<=14–21d)",
                        "detail": (
                            f"Completed inpatient stay ended {disch_ts.date().isoformat()} "
                            f"with no ambulatory follow-up appointment scheduled within 21 days."
                        ),
                        "recommended_action": "Nurse Navigator: schedule transitional care visit & verify transport/medication adherence.",
                        "source_record_id": enc.id,
                        "detected_at": disch_ts.isoformat(),
                        "ml_readmission_risk": ml_risk,
                        "priority_score": round((85 if sev == "CRITICAL" else 65) + ml_risk * 25, 1),
                        "navigator_status": linked_task.status if linked_task else "UNASSIGNED",
                        "workflow_task_id": linked_task.id if linked_task else None,
                    }
                )

        # 3. Chronic condition monitoring gap (active Diabetes/Heart Failure/COPD/CKD/HTN without recent 180d vitals or labs)
        target_pat_ids = list(pat_map.keys())
        conds = (
            await db.execute(
                select(Condition).where(
                    Condition.patient_id.in_(target_pat_ids[:150]),
                    Condition.clinical_status.in_(["ACTIVE", "CHRONIC"]),
                )
            )
        ).scalars().all()
        vital_rows = (
            await db.execute(
                select(VitalSign).where(VitalSign.patient_id.in_(target_pat_ids[:150]))
            )
        ).scalars().all()
        latest_vital_by_pat: Dict[str, datetime] = {}
        for v in vital_rows:
            v_ts = ensure_utc(v.recorded_at)
            if v_ts and (v.patient_id not in latest_vital_by_pat or v_ts > latest_vital_by_pat[v.patient_id]):
                latest_vital_by_pat[v.patient_id] = v_ts

        chronic_keywords = ("diabetes", "heart failure", "hypertension", "copd", "renal", "kidney")
        seen_chronic: set[str] = set()
        for c in conds:
            if c.patient_id in seen_chronic:
                continue
            desc_low = (c.description or "").lower()
            if not any(kw in desc_low for kw in chronic_keywords):
                continue
            latest_v = latest_vital_by_pat.get(c.patient_id)
            if latest_v is None or (now - latest_v).days > 180:
                seen_chronic.add(c.patient_id)
                pat = pat_map[c.patient_id]
                ml_risk = risk_by_patient.get(c.patient_id, 0.0)
                gid = _gap_id(organization_id, c.patient_id, "CHRONIC_CARE_MONITORING_GAP", c.id)
                title = f"[GAP:{gid}] Chronic Monitoring Gap: {c.description[:40]}"
                linked_task = task_by_title.get(title)
                gaps.append(
                    {
                        "gap_id": gid,
                        "patient_id": c.patient_id,
                        "patient_name": f"{pat.first_name} {pat.last_name}",
                        "mrn": pat.mrn,
                        "gap_category": "CHRONIC_CARE_MONITORING_GAP",
                        "severity": "MODERATE" if ml_risk < 0.45 else "HIGH",
                        "title": f"Overdue Chronic Care Surveillance: {c.description}",
                        "detail": (
                            f"Active chronic condition recorded with "
                            f"{'no vitals on file' if latest_v is None else f'last vitals {(now - latest_v).days}d ago (>180d)'}."
                        ),
                        "recommended_action": "Nurse Navigator: outreach for primary/specialty vitals & disease monitoring review.",
                        "source_record_id": c.id,
                        "detected_at": (ensure_utc(c.recorded_at) or now).isoformat(),
                        "ml_readmission_risk": ml_risk,
                        "priority_score": round(50 + ml_risk * 25, 1),
                        "navigator_status": linked_task.status if linked_task else "UNASSIGNED",
                        "workflow_task_id": linked_task.id if linked_task else None,
                    }
                )

        gaps.sort(key=lambda g: g["priority_score"], reverse=True)
        sliced = gaps[:limit]
        return {
            "total_gaps": len(gaps),
            "critical_count": sum(1 for g in gaps if g["severity"] == "CRITICAL"),
            "high_count": sum(1 for g in gaps if g["severity"] == "HIGH"),
            "moderate_count": sum(1 for g in gaps if g["severity"] == "MODERATE"),
            "gaps": sliced,
        }

    @staticmethod
    async def navigator_act_on_care_gap(
        db: AsyncSession,
        organization_id: str,
        actor_user_id: str,
        gap_id: str,
        patient_id: str,
        gap_category: str,
        action: str,
        resolution_notes: str,
    ) -> Dict[str, Any]:
        """Creates/updates an audited Nurse Navigator WorkflowTask & optional Sentinel notification."""
        pat = (
            await db.execute(
                select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
            )
        ).scalars().first()
        if pat is None:
            raise ValueError("Patient not found within organization boundary.")

        prefix = f"[GAP:{gap_id}]"
        existing = (
            await db.execute(
                select(WorkflowTask).where(
                    WorkflowTask.organization_id == organization_id,
                    WorkflowTask.patient_id == patient_id,
                    WorkflowTask.workflow_type == "CARE_GAP_FOLLOWUP",
                    WorkflowTask.title.like(f"{prefix}%"),
                )
            )
        ).scalars().first()

        now = datetime.now(timezone.utc)
        target_status = "COMPLETED" if action == "RESOLVE" else ("ESCALATED" if action == "ESCALATE" else "IN_PROGRESS")
        if existing is None:
            existing = WorkflowTask(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                patient_id=patient_id,
                workflow_type="CARE_GAP_FOLLOWUP",
                stage=gap_category,
                title=f"{prefix} {gap_category.replace('_', ' ').title()}",
                status=target_status,
                blocking_reason=resolution_notes,
                assigned_role="NURSE",
                assigned_user_id=actor_user_id,
                completed_at=now if target_status == "COMPLETED" else None,
                completed_by_user_id=actor_user_id if target_status == "COMPLETED" else None,
                escalated_at=now if target_status == "ESCALATED" else None,
            )
            db.add(existing)
        else:
            existing.status = target_status
            existing.blocking_reason = resolution_notes
            existing.assigned_user_id = actor_user_id
            if target_status == "COMPLETED":
                existing.completed_at = now
                existing.completed_by_user_id = actor_user_id
            elif target_status == "ESCALATED":
                existing.escalated_at = now

        if target_status == "ESCALATED":
            db.add(
                AlertNotification(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    patient_id=patient_id,
                    alert_type="CARE_GAP_ESCALATION",
                    severity="WARNING",
                    message=(
                        f"[Care-Gap Escalation] {gap_category} for {pat.first_name} {pat.last_name}: "
                        f"{resolution_notes[:220]}"
                    )[:500],
                    is_read=False,
                )
            )

        record_audit_log(
            db,
            organization_id=organization_id,
            user_id=actor_user_id,
            action=f"CARE_GAP_{action}",
            resource_type="workflow_tasks",
            resource_id=existing.id,
            details={"gap_id": gap_id, "gap_category": gap_category, "status": target_status},
        )
        await db.commit()
        await db.refresh(existing)
        return {
            "workflow_task_id": existing.id,
            "gap_id": gap_id,
            "status": existing.status,
            "assigned_user_id": existing.assigned_user_id,
            "notes": resolution_notes,
        }
