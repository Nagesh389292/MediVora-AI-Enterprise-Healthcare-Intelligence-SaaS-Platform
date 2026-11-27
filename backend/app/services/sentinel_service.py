"""
MediVora Sentinel — Hospital Operations & Failure Prevention Engine
300-Bed Multi-Specialty Hospital Intelligence: Bed Turnover, Workflow Dependencies, Safety Surveillance
"""

import uuid
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Optional, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, and_, or_, desc, asc
from sqlalchemy.orm import selectinload, joinedload

from app.core.utils import ensure_utc, record_audit_log, record_hospital_event
from app.models.all_models import (
    Department, HospitalBed, HospitalEvent, WorkflowTask, WorkflowDependency,
    SafetySurveillanceAlert, SurgicalCase, MedicationReconciliation, RevenueIntegrityCase,
    PendingResultFollowUp, Patient, User, Encounter, LabOrder, LabResult, VitalSign
)
from app.schemas.sentinel import (
    DepartmentSummary, HospitalBedSummary, BottleneckNode,
    WorkflowTaskSummary, WorkflowTaskCreate, WorkflowTaskResolveRequest,
    SafetySurveillanceAlertSummary, SurgicalCaseSummary, SurgicalChecklistUpdate,
    DischargePipelineSummary, RevenueIntegritySummary,
    HospitalOperationsCommandSummary
)


class SentinelHospitalService:
    """Core domain service for hospital operations, safety surveillance, and workflow dependencies."""

    # -----------------------------------------------------------------------
    # 1. BED CAPACITY & DEPARTMENT CENSUS
    # -----------------------------------------------------------------------

    @classmethod
    async def get_hospital_census(
        cls, session: AsyncSession, organization_id: str
    ) -> List[DepartmentSummary]:
        """Calculates real-time bed census and occupancy rates across all hospital departments."""
        dept_res = await session.execute(
            select(Department).where(Department.organization_id == organization_id).order_by(Department.name)
        )
        departments = dept_res.scalars().all()
        summaries: List[DepartmentSummary] = []

        for d in departments:
            # Query bed counts by status
            beds_res = await session.execute(
                select(HospitalBed.current_status, func.count(HospitalBed.id))
                .where(
                    HospitalBed.organization_id == organization_id,
                    HospitalBed.department_id == d.id,
                )
                .group_by(HospitalBed.current_status)
            )
            counts = {row[0]: row[1] for row in beds_res.all()}

            occupied = counts.get("OCCUPIED", 0)
            available = counts.get("AVAILABLE", 0) + counts.get("CLEANED_READY", 0)
            cleaning = counts.get("DISCHARGED_CLEANING", 0)
            reserved = counts.get("RESERVED", 0)
            maintenance = counts.get("MAINTENANCE", 0)
            total = occupied + available + cleaning + reserved + maintenance

            occupancy = round((occupied / total * 100.0), 1) if total > 0 else 0.0

            summaries.append(DepartmentSummary(
                id=d.id,
                name=d.name,
                code=d.code,
                department_type=d.department_type,
                floor=d.floor,
                total_capacity=d.total_capacity or total,
                occupied_beds=occupied,
                available_beds=available,
                cleaning_beds=cleaning,
                reserved_beds=reserved,
                maintenance_beds=maintenance,
                occupancy_rate=occupancy
            ))

        return summaries

    @classmethod
    async def get_beds(
        cls,
        session: AsyncSession,
        organization_id: str,
        department_id: Optional[str] = None,
        status: Optional[str] = None
    ) -> List[HospitalBedSummary]:
        """Lists beds with patient details, department info, and turnover status."""
        query = select(HospitalBed).options(selectinload(HospitalBed.department)).where(HospitalBed.organization_id == organization_id)
        if department_id:
            query = query.where(HospitalBed.department_id == department_id)
        if status:
            query = query.where(HospitalBed.current_status == status)

        query = query.order_by(HospitalBed.bed_number)
        res = await session.execute(query)
        beds = res.scalars().all()

        results: List[HospitalBedSummary] = []
        for b in beds:
            p_name, p_mrn = None, None
            if b.current_patient_id:
                p_res = await session.execute(
                    select(Patient).where(
                        Patient.id == b.current_patient_id,
                        Patient.organization_id == organization_id,
                    )
                )
                p = p_res.scalars().first()
                if p:
                    p_name = f"{p.first_name} {p.last_name}"
                    p_mrn = p.mrn

            d_name = b.department.name if b.department else "Unassigned"
            d_code = b.department.code if b.department else "GEN"

            results.append(HospitalBedSummary(
                id=b.id,
                department_id=b.department_id,
                department_name=d_name,
                department_code=d_code,
                bed_number=b.bed_number,
                bed_type=b.bed_type or "GENERAL",
                current_status=b.current_status or "AVAILABLE",
                current_patient_id=b.current_patient_id,
                patient_name=p_name,
                patient_mrn=p_mrn,
                last_cleaned_at=b.last_cleaned_at,
                notes=b.notes,
                updated_at=b.updated_at or datetime.now(timezone.utc)
            ))
        return results

    VALID_BED_STATUSES = {
        "AVAILABLE", "OCCUPIED", "DISCHARGED_CLEANING",
        "CLEANED_READY", "RESERVED", "MAINTENANCE"
    }
    VALID_TASK_STATUSES = {
        "PENDING", "IN_PROGRESS", "BLOCKED", "COMPLETED", "ESCALATED", "CANCELLED"
    }

    @classmethod
    async def update_bed_status(
        cls,
        session: AsyncSession,
        bed_id: str,
        organization_id: str,
        new_status: str,
        patient_id: Optional[str] = None,
        notes: Optional[str] = None,
        actor_user_id: Optional[str] = None,
    ) -> HospitalBedSummary:
        """Transitions bed status across turnover lifecycle with validation and audit logging."""
        if new_status not in cls.VALID_BED_STATUSES:
            raise ValueError(f"Invalid bed status '{new_status}'.")

        res = await session.execute(
            select(HospitalBed)
            .where(HospitalBed.id == bed_id, HospitalBed.organization_id == organization_id)
            .with_for_update()
        )
        bed = res.scalars().first()
        if not bed:
            raise ValueError(f"Bed {bed_id} not found.")

        if new_status in ("OCCUPIED", "RESERVED") and patient_id:
            p_res = await session.execute(
                select(Patient).where(Patient.id == patient_id, Patient.organization_id == organization_id)
            )
            if not p_res.scalars().first():
                raise ValueError(f"Patient {patient_id} not found in organization.")

        now = datetime.now(timezone.utc)
        previous_status = bed.current_status
        bed.current_status = new_status
        bed.updated_at = now
        if notes is not None:
            bed.notes = notes

        if new_status in ("AVAILABLE", "CLEANED_READY", "MAINTENANCE"):
            bed.current_patient_id = None
            if new_status == "CLEANED_READY":
                bed.last_cleaned_at = now
        elif new_status in ("OCCUPIED", "RESERVED") and patient_id:
            bed.current_patient_id = patient_id

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="UPDATE_BED_STATUS",
            resource_type="hospital_beds",
            resource_id=bed.id,
            details={
                "bed_number": bed.bed_number,
                "previous_status": previous_status,
                "new_status": new_status,
                "patient_id": bed.current_patient_id,
                "notes": notes,
            },
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            department_id=bed.department_id,
            patient_id=bed.current_patient_id,
            event_type="BED_STATUS_CHANGED",
            severity="ROUTINE",
            payload={"bed_id": bed.id, "bed_number": bed.bed_number, "from": previous_status, "to": new_status},
        )

        await session.commit()
        await session.refresh(bed)
        beds = await cls.get_beds(session, organization_id, department_id=bed.department_id, status=None)
        return next((b for b in beds if b.id == bed.id), beds[0])

    # -----------------------------------------------------------------------
    # 2. WORKFLOW ENGINE & ROOT BOTTLENECK ANALYZER
    # -----------------------------------------------------------------------

    @staticmethod
    def _task_timing(task: WorkflowTask, now: datetime) -> Tuple[bool, int]:
        """Calculates SLA overdue status and overdue minutes using timezone-safe UTC comparison."""
        created_utc = ensure_utc(task.created_at)
        due_utc = ensure_utc(task.due_at)
        sla = task.sla_minutes or 60
        if due_utc is not None:
            delta_min = int((now - due_utc).total_seconds() / 60.0)
            return delta_min > 0, max(0, delta_min)
        if created_utc is not None:
            age_min = int((now - created_utc).total_seconds() / 60.0)
            return age_min > sla, max(0, age_min - sla)
        return False, 0

    @classmethod
    def _to_task_summary(cls, t: WorkflowTask, now: datetime) -> WorkflowTaskSummary:
        is_overdue, overdue_minutes = (
            (False, 0) if t.status in ("COMPLETED", "CANCELLED") else cls._task_timing(t, now)
        )
        p_name = f"{t.patient.first_name} {t.patient.last_name}" if t.patient else None
        d_name = t.assigned_department.name if t.assigned_department else None
        u_name = t.assigned_user.full_name if t.assigned_user else None
        return WorkflowTaskSummary(
            id=t.id,
            workflow_type=t.workflow_type,
            stage=t.stage,
            title=t.title,
            status=t.status or "PENDING",
            blocking_reason=t.blocking_reason,
            root_dependency_task_id=t.root_dependency_task_id,
            patient_id=t.patient_id,
            patient_name=p_name,
            assigned_department_id=t.assigned_department_id,
            assigned_department_name=d_name,
            assigned_role=t.assigned_role,
            assigned_user_id=t.assigned_user_id,
            assigned_user_name=u_name,
            due_at=ensure_utc(t.due_at),
            sla_minutes=t.sla_minutes or 60,
            is_overdue=is_overdue,
            overdue_minutes=overdue_minutes,
            created_at=ensure_utc(t.created_at) or now,
            completed_at=ensure_utc(t.completed_at),
        )

    @classmethod
    async def get_workflow_tasks(
        cls,
        session: AsyncSession,
        organization_id: str,
        status: Optional[str] = None,
        workflow_type: Optional[str] = None,
        assigned_role: Optional[str] = None,
        patient_id: Optional[str] = None,
    ) -> List[WorkflowTaskSummary]:
        """Lists workflow tasks scoped to organization with live SLA overdue calculation."""
        query = (
            select(WorkflowTask)
            .options(
                selectinload(WorkflowTask.patient),
                selectinload(WorkflowTask.assigned_department),
                selectinload(WorkflowTask.assigned_user),
            )
            .where(WorkflowTask.organization_id == organization_id)
        )
        if status:
            query = query.where(WorkflowTask.status == status)
        if workflow_type:
            query = query.where(WorkflowTask.workflow_type == workflow_type)
        if assigned_role:
            query = query.where(WorkflowTask.assigned_role == assigned_role)
        if patient_id:
            query = query.where(WorkflowTask.patient_id == patient_id)

        query = query.order_by(asc(WorkflowTask.created_at))
        res = await session.execute(query)
        tasks = res.scalars().all()
        now = datetime.now(timezone.utc)
        summaries = [cls._to_task_summary(t, now) for t in tasks]
        return sorted(
            summaries,
            key=lambda s: (s.status == "ESCALATED", s.status == "BLOCKED", s.is_overdue, s.overdue_minutes),
            reverse=True,
        )

    @classmethod
    async def create_workflow_task(
        cls,
        session: AsyncSession,
        organization_id: str,
        payload: WorkflowTaskCreate,
        actor_user_id: Optional[str] = None,
    ) -> WorkflowTaskSummary:
        """Creates a workflow task and optional hard prerequisite dependency links."""
        if payload.sla_minutes <= 0:
            raise ValueError("sla_minutes must be positive.")

        if payload.patient_id:
            p_res = await session.execute(
                select(Patient).where(Patient.id == payload.patient_id, Patient.organization_id == organization_id)
            )
            if not p_res.scalars().first():
                raise ValueError(f"Patient {payload.patient_id} not found in organization.")

        if payload.assigned_department_id:
            d_res = await session.execute(
                select(Department).where(
                    Department.id == payload.assigned_department_id,
                    Department.organization_id == organization_id,
                )
            )
            if not d_res.scalars().first():
                raise ValueError(f"Department {payload.assigned_department_id} not found in organization.")

        if payload.assigned_user_id:
            u_res = await session.execute(
                select(User).where(User.id == payload.assigned_user_id, User.organization_id == organization_id)
            )
            if not u_res.scalars().first():
                raise ValueError(f"Assigned user {payload.assigned_user_id} not found in organization.")

        now = datetime.now(timezone.utc)
        prereq_tasks: List[WorkflowTask] = []
        if payload.depends_on_task_ids:
            dep_res = await session.execute(
                select(WorkflowTask).where(
                    WorkflowTask.id.in_(payload.depends_on_task_ids),
                    WorkflowTask.organization_id == organization_id,
                )
            )
            prereq_tasks = list(dep_res.scalars().all())
            if len(prereq_tasks) != len(set(payload.depends_on_task_ids)):
                raise ValueError("One or more prerequisite tasks were not found in organization.")

        open_prereqs = [p for p in prereq_tasks if p.status != "COMPLETED"]
        initial_status = "BLOCKED" if open_prereqs else ("IN_PROGRESS" if payload.assigned_user_id else "PENDING")
        blocking_reason = (
            f"Blocked on prerequisite: {open_prereqs[0].title}" if open_prereqs else None
        )

        task = WorkflowTask(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            workflow_type=payload.workflow_type,
            stage=payload.stage,
            title=payload.title,
            status=initial_status,
            blocking_reason=blocking_reason,
            root_dependency_task_id=open_prereqs[0].id if open_prereqs else None,
            assigned_department_id=payload.assigned_department_id,
            assigned_role=payload.assigned_role,
            assigned_user_id=payload.assigned_user_id,
            sla_minutes=payload.sla_minutes,
            due_at=now + timedelta(minutes=payload.sla_minutes),
            created_at=now,
        )
        session.add(task)
        await session.flush()

        for prereq in prereq_tasks:
            session.add(
                WorkflowDependency(
                    id=str(uuid.uuid4()),
                    task_id=task.id,
                    depends_on_task_id=prereq.id,
                    dependency_type="HARD_PREREQUISITE",
                )
            )

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="CREATE_WORKFLOW_TASK",
            resource_type="workflow_tasks",
            resource_id=task.id,
            details={"workflow_type": task.workflow_type, "stage": task.stage, "assigned_role": task.assigned_role},
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=task.patient_id,
            encounter_id=task.encounter_id,
            department_id=task.assigned_department_id,
            event_type="WORKFLOW_TASK_CREATED",
            payload={"task_id": task.id, "title": task.title, "status": initial_status},
        )
        await session.commit()
        tasks = await cls.get_workflow_tasks(session, organization_id, patient_id=task.patient_id)
        return next(item for item in tasks if item.id == task.id)

    @classmethod
    async def assign_workflow_task(
        cls,
        session: AsyncSession,
        task_id: str,
        organization_id: str,
        assigned_user_id: Optional[str],
        assigned_role: Optional[str] = None,
        actor_user_id: Optional[str] = None,
    ) -> WorkflowTaskSummary:
        """Assigns or reassigns ownership of an active workflow task within the same organization."""
        res = await session.execute(
            select(WorkflowTask)
            .where(WorkflowTask.id == task_id, WorkflowTask.organization_id == organization_id)
            .with_for_update()
        )
        task = res.scalars().first()
        if not task:
            raise ValueError(f"Workflow task {task_id} not found.")
        if task.status in ("COMPLETED", "CANCELLED"):
            raise ValueError(f"Cannot reassign a {task.status} workflow task.")

        if assigned_user_id:
            u_res = await session.execute(
                select(User).where(
                    User.id == assigned_user_id,
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                )
            )
            assignee = u_res.scalars().first()
            if not assignee:
                raise ValueError(f"Active user {assigned_user_id} not found in organization.")

        prev_user = task.assigned_user_id
        prev_role = task.assigned_role
        task.assigned_user_id = assigned_user_id
        if assigned_role:
            task.assigned_role = assigned_role
        if task.status == "PENDING" and assigned_user_id:
            task.status = "IN_PROGRESS"

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="ASSIGN_WORKFLOW_TASK",
            resource_type="workflow_tasks",
            resource_id=task.id,
            details={
                "previous_user_id": prev_user,
                "new_user_id": assigned_user_id,
                "previous_role": prev_role,
                "new_role": task.assigned_role,
            },
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=task.patient_id,
            department_id=task.assigned_department_id,
            event_type="WORKFLOW_TASK_ASSIGNED",
            payload={"task_id": task.id, "assigned_user_id": assigned_user_id, "assigned_role": task.assigned_role},
        )
        await session.commit()
        tasks = await cls.get_workflow_tasks(session, organization_id)
        return next(item for item in tasks if item.id == task.id)

    @classmethod
    async def escalate_workflow_task(
        cls,
        session: AsyncSession,
        task_id: str,
        organization_id: str,
        actor_user_id: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> WorkflowTaskSummary:
        """Escalates a single workflow task idempotently when SLA/clinical urgency demands it."""
        res = await session.execute(
            select(WorkflowTask)
            .where(WorkflowTask.id == task_id, WorkflowTask.organization_id == organization_id)
            .with_for_update()
        )
        task = res.scalars().first()
        if not task:
            raise ValueError(f"Workflow task {task_id} not found.")
        if task.status in ("COMPLETED", "CANCELLED"):
            raise ValueError(f"Cannot escalate a {task.status} workflow task.")

        now = datetime.now(timezone.utc)
        if task.status != "ESCALATED":
            task.status = "ESCALATED"
            task.escalated_at = now
            if reason:
                task.blocking_reason = reason
            elif not task.blocking_reason:
                task.blocking_reason = f"Escalated after exceeding SLA threshold ({task.sla_minutes} min)."

            record_audit_log(
                session,
                organization_id=organization_id,
                user_id=actor_user_id,
                action="ESCALATE_WORKFLOW_TASK",
                resource_type="workflow_tasks",
                resource_id=task.id,
                details={"reason": task.blocking_reason, "assigned_role": task.assigned_role},
            )
            record_hospital_event(
                session,
                organization_id=organization_id,
                patient_id=task.patient_id,
                department_id=task.assigned_department_id,
                event_type="SLA_BREACH_ESCALATION",
                severity="URGENT",
                payload={"task_id": task.id, "title": task.title, "reason": task.blocking_reason},
            )
            await session.commit()

        tasks = await cls.get_workflow_tasks(session, organization_id)
        return next(item for item in tasks if item.id == task.id)

    @classmethod
    async def escalate_overdue_tasks(
        cls,
        session: AsyncSession,
        organization_id: str,
        actor_user_id: Optional[str] = None,
    ) -> List[WorkflowTaskSummary]:
        """Escalates all overdue un-escalated workflow tasks once, preventing duplicate escalation storms."""
        now = datetime.now(timezone.utc)
        res = await session.execute(
            select(WorkflowTask)
            .where(
                WorkflowTask.organization_id == organization_id,
                WorkflowTask.status.in_(["PENDING", "IN_PROGRESS", "BLOCKED"]),
                WorkflowTask.escalated_at.is_(None),
            )
            .with_for_update(skip_locked=True)
        )
        candidates = res.scalars().all()
        escalated_ids: List[str] = []

        for task in candidates:
            is_overdue, overdue_min = cls._task_timing(task, now)
            if not is_overdue:
                continue
            task.status = "ESCALATED"
            task.escalated_at = now
            if not task.blocking_reason:
                task.blocking_reason = f"Auto-escalated: {overdue_min} min past SLA ({task.sla_minutes} min)."
            record_audit_log(
                session,
                organization_id=organization_id,
                user_id=actor_user_id,
                action="AUTO_ESCALATE_WORKFLOW_TASK",
                resource_type="workflow_tasks",
                resource_id=task.id,
                details={"overdue_minutes": overdue_min, "sla_minutes": task.sla_minutes},
            )
            record_hospital_event(
                session,
                organization_id=organization_id,
                patient_id=task.patient_id,
                department_id=task.assigned_department_id,
                event_type="SLA_BREACH_ESCALATION",
                severity="URGENT",
                payload={"task_id": task.id, "overdue_minutes": overdue_min},
            )
            escalated_ids.append(task.id)

        if escalated_ids:
            await session.commit()

        all_tasks = await cls.get_workflow_tasks(session, organization_id)
        return [item for item in all_tasks if item.id in escalated_ids]

    @classmethod
    async def resolve_workflow_task(
        cls,
        session: AsyncSession,
        task_id: str,
        organization_id: str,
        user_id: str,
        payload: WorkflowTaskResolveRequest,
    ) -> WorkflowTaskSummary:
        """Resolves a workflow task after validating prerequisite completion and recording evidence."""
        action_note = (payload.action_note or "").strip()
        if len(action_note) < 3:
            raise ValueError("Resolution action_note with operational/clinical evidence is required.")

        res = await session.execute(
            select(WorkflowTask)
            .where(WorkflowTask.id == task_id, WorkflowTask.organization_id == organization_id)
            .with_for_update()
        )
        task = res.scalars().first()
        if not task:
            raise ValueError(f"Workflow task {task_id} not found.")
        if task.status == "COMPLETED":
            raise ValueError(f"Workflow task {task_id} is already completed.")
        if task.status == "CANCELLED":
            raise ValueError(f"Cannot complete a CANCELLED workflow task.")

        # Enforce hard prerequisite dependency satisfaction
        prereq_res = await session.execute(
            select(WorkflowTask)
            .join(WorkflowDependency, WorkflowDependency.depends_on_task_id == WorkflowTask.id)
            .where(
                WorkflowDependency.task_id == task.id,
                WorkflowDependency.dependency_type == "HARD_PREREQUISITE",
                WorkflowTask.status != "COMPLETED",
            )
        )
        incomplete_prereqs = prereq_res.scalars().all()
        if incomplete_prereqs:
            raise ValueError(
                f"Cannot complete task while prerequisite '{incomplete_prereqs[0].title}' remains {incomplete_prereqs[0].status}."
            )

        now = datetime.now(timezone.utc)
        prev_status = task.status
        task.status = "COMPLETED"
        task.completed_at = now
        task.completed_by_user_id = user_id
        task.blocking_reason = None

        # Unblock downstream tasks whose hard prerequisites are now satisfied
        downstream_res = await session.execute(
            select(WorkflowTask)
            .join(WorkflowDependency, WorkflowDependency.task_id == WorkflowTask.id)
            .where(
                WorkflowDependency.depends_on_task_id == task.id,
                WorkflowTask.organization_id == organization_id,
                WorkflowTask.status == "BLOCKED",
            )
        )
        for downstream_task in downstream_res.scalars().all():
            rem_res = await session.execute(
                select(WorkflowTask.id)
                .join(WorkflowDependency, WorkflowDependency.depends_on_task_id == WorkflowTask.id)
                .where(
                    WorkflowDependency.task_id == downstream_task.id,
                    WorkflowDependency.dependency_type == "HARD_PREREQUISITE",
                    WorkflowTask.status != "COMPLETED",
                    WorkflowTask.id != task.id,
                )
            )
            if not rem_res.scalars().first():
                downstream_task.status = "IN_PROGRESS" if downstream_task.assigned_user_id else "PENDING"
                downstream_task.blocking_reason = None

        try:
            record_audit_log(
                session,
                organization_id=organization_id,
                user_id=user_id,
                action="RESOLVE_WORKFLOW_TASK",
                resource_type="workflow_tasks",
                resource_id=task.id,
                details={
                    "previous_status": prev_status,
                    "action_note": action_note,
                    "proof_reference_id": payload.proof_reference_id,
                },
            )
            record_hospital_event(
                session,
                organization_id=organization_id,
                patient_id=task.patient_id,
                encounter_id=task.encounter_id,
                department_id=task.assigned_department_id,
                event_type="WORKFLOW_TASK_RESOLVED",
                payload={
                    "task_id": task.id,
                    "title": task.title,
                    "action_note": action_note,
                    "proof_reference_id": payload.proof_reference_id,
                },
            )
            await session.flush()
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        tasks = await cls.get_workflow_tasks(session, organization_id)
        return next(item for item in tasks if item.id == task.id)

    @classmethod
    async def analyze_bottlenecks(
        cls, session: AsyncSession, organization_id: str
    ) -> List[BottleneckNode]:
        """
        Hospital Dependency Intelligence:
        Finds tasks that are BLOCKED, ESCALATED, or overdue using timezone-safe timestamps,
        and derives downstream impact strictly from persisted WorkflowDependency edges.
        """
        now = datetime.now(timezone.utc)
        tasks_res = await session.execute(
            select(WorkflowTask)
            .options(selectinload(WorkflowTask.assigned_department), selectinload(WorkflowTask.assigned_user))
            .where(
                WorkflowTask.organization_id == organization_id,
                WorkflowTask.status.in_(["PENDING", "IN_PROGRESS", "BLOCKED", "ESCALATED"])
            ).order_by(asc(WorkflowTask.created_at))
        )
        tasks = tasks_res.scalars().all()
        bottlenecks: List[BottleneckNode] = []

        for t in tasks:
            is_overdue, overdue_min = cls._task_timing(t, now)
            if is_overdue or t.status in ("BLOCKED", "ESCALATED"):
                dep_res = await session.execute(
                    select(WorkflowTask.title)
                    .join(WorkflowDependency, WorkflowDependency.task_id == WorkflowTask.id)
                    .where(WorkflowDependency.depends_on_task_id == t.id)
                )
                downstream = list(dep_res.scalars().all())
                sla = t.sla_minutes or 60
                impact = (
                    "CRITICAL"
                    if (t.status == "ESCALATED" or len(downstream) >= 2 or overdue_min > sla)
                    else "HIGH"
                )
                dept_name = t.assigned_department.name if t.assigned_department else "Operational Coordination"
                user_name = t.assigned_user.full_name if t.assigned_user else "Unassigned Staff"

                bottlenecks.append(BottleneckNode(
                    task_id=t.id,
                    workflow_type=t.workflow_type,
                    stage=t.stage,
                    title=t.title,
                    blocking_reason=t.blocking_reason or f"Exceeded operational SLA of {sla} minutes",
                    assigned_department=dept_name,
                    assigned_role=t.assigned_role,
                    assigned_user=user_name,
                    overdue_minutes=overdue_min,
                    impact_level=impact,
                    downstream_blocked_workflows=downstream,
                    suggested_resolution_action=f"Route urgent resolution request to {t.assigned_role} in {dept_name}",
                ))

        return sorted(bottlenecks, key=lambda b: (b.impact_level == "CRITICAL", b.overdue_minutes), reverse=True)

    # -----------------------------------------------------------------------
    # 3. PATIENT SAFETY SURVEILLANCE (NEWS2 & CRITICAL LABS)
    # -----------------------------------------------------------------------

    @classmethod
    async def evaluate_safety_surveillance(
        cls, session: AsyncSession, organization_id: str
    ) -> List[SafetySurveillanceAlertSummary]:
        """
        Evaluates active patient safety surveillance alerts.
        NEWS2-aligned physiological deterioration + unacknowledged critical lab panics.
        """
        res = await session.execute(
            select(SafetySurveillanceAlert)
            .options(selectinload(SafetySurveillanceAlert.patient), selectinload(SafetySurveillanceAlert.assigned_clinician))
            .where(
                SafetySurveillanceAlert.organization_id == organization_id,
                SafetySurveillanceAlert.status.in_(["ACTIVE", "ESCALATED"])
            )
            .order_by(desc(SafetySurveillanceAlert.created_at))
        )
        alerts = res.scalars().all()
        summaries: List[SafetySurveillanceAlertSummary] = []

        for a in alerts:
            p_name = f"{a.patient.first_name} {a.patient.last_name}" if a.patient else "Unknown"
            p_mrn = a.patient.mrn if a.patient else "MRN-000"
            c_name = a.assigned_clinician.full_name if a.assigned_clinician else "Attending Medical Officer"

            summaries.append(SafetySurveillanceAlertSummary(
                id=a.id,
                patient_id=a.patient_id,
                patient_name=p_name,
                patient_mrn=p_mrn,
                alert_category=a.alert_category,
                risk_score=a.risk_score,
                severity=a.severity or "WARNING",
                trigger_features=a.trigger_features or {},
                status=a.status or "ACTIVE",
                assigned_clinician_id=a.assigned_clinician_id,
                assigned_clinician_name=c_name,
                created_at=a.created_at or datetime.now(timezone.utc),
                acknowledged_at=a.acknowledged_at,
                action_taken=a.action_taken
            ))

        return summaries

    SEVERITY_RANK = {"INFO": 1, "WARNING": 2, "CRITICAL": 3}

    @classmethod
    async def create_or_update_safety_alert(
        cls,
        session: AsyncSession,
        *,
        organization_id: str,
        patient_id: str,
        alert_category: str,
        severity: str,
        trigger_features: Dict[str, Any],
        risk_score: Optional[float] = None,
        assigned_clinician_id: Optional[str] = None,
    ) -> Tuple[SafetySurveillanceAlert, bool]:
        """
        Creates a new safety alert or updates an existing open alert of the same category
        for the same patient to prevent duplicate alert storms.
        """
        # Lock patient row to serialize concurrent alert creation/deduplication for same patient
        await session.execute(
            select(Patient.id)
            .where(Patient.id == patient_id, Patient.organization_id == organization_id)
            .with_for_update()
        )
        existing_res = await session.execute(
            select(SafetySurveillanceAlert)
            .where(
                SafetySurveillanceAlert.organization_id == organization_id,
                SafetySurveillanceAlert.patient_id == patient_id,
                SafetySurveillanceAlert.alert_category == alert_category,
                SafetySurveillanceAlert.status.in_(["ACTIVE", "ESCALATED"]),
            )
            .with_for_update()
        )
        existing = existing_res.scalars().first()
        if existing:
            existing.trigger_features = trigger_features
            if risk_score is not None:
                existing.risk_score = max(existing.risk_score or 0.0, risk_score)
            if cls.SEVERITY_RANK.get(severity, 0) > cls.SEVERITY_RANK.get(existing.severity or "INFO", 0):
                existing.severity = severity
            if assigned_clinician_id and not existing.assigned_clinician_id:
                existing.assigned_clinician_id = assigned_clinician_id
            await session.flush()
            return existing, False

        alert = SafetySurveillanceAlert(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient_id,
            alert_category=alert_category,
            risk_score=risk_score,
            severity=severity,
            trigger_features=trigger_features,
            status="ACTIVE",
            assigned_clinician_id=assigned_clinician_id,
            created_at=datetime.now(timezone.utc),
        )
        session.add(alert)
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=patient_id,
            event_type="SAFETY_SURVEILLANCE_TRIGGERED",
            severity="CRITICAL" if severity == "CRITICAL" else "URGENT",
            payload={"alert_id": alert.id, "alert_category": alert_category, "risk_score": risk_score},
        )
        await session.flush()
        return alert, True

    @classmethod
    async def acknowledge_safety_alert(
        cls,
        session: AsyncSession,
        alert_id: str,
        organization_id: str,
        user_id: str,
        action_taken: str,
    ) -> SafetySurveillanceAlert:
        """Records clinician acknowledgement and bedside intervention with org check and audit log."""
        cleaned_action = (action_taken or "").strip()
        if len(cleaned_action) < 3:
            raise ValueError("Documented clinical assessment/intervention (action_taken) is required.")

        res = await session.execute(
            select(SafetySurveillanceAlert)
            .where(
                SafetySurveillanceAlert.id == alert_id,
                SafetySurveillanceAlert.organization_id == organization_id,
            )
            .with_for_update()
        )
        alert = res.scalars().first()
        if not alert:
            raise ValueError(f"Safety alert {alert_id} not found.")
        if alert.status == "RESOLVED":
            raise ValueError(f"Safety alert {alert_id} is already resolved.")

        now = datetime.now(timezone.utc)
        previous_status = alert.status
        alert.status = "ACKNOWLEDGED"
        alert.acknowledged_at = now
        alert.acknowledged_by = user_id
        alert.action_taken = cleaned_action

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=user_id,
            action="ACKNOWLEDGE_SAFETY_ALERT",
            resource_type="safety_surveillance_alerts",
            resource_id=alert.id,
            details={
                "patient_id": alert.patient_id,
                "alert_category": alert.alert_category,
                "previous_status": previous_status,
                "action_taken": cleaned_action,
            },
        )
        record_hospital_event(
            session,
            organization_id=organization_id,
            patient_id=alert.patient_id,
            event_type="SAFETY_ALERT_ACKNOWLEDGED",
            severity="URGENT" if alert.severity == "CRITICAL" else "ROUTINE",
            payload={"alert_id": alert.id, "acknowledged_by": user_id, "action_taken": cleaned_action},
        )

        await session.commit()
        await session.refresh(alert)
        return alert

    # -----------------------------------------------------------------------
    # 4. SURGICAL THEATRE READINESS
    # -----------------------------------------------------------------------

    @classmethod
    async def get_surgical_cases(
        cls, session: AsyncSession, organization_id: str
    ) -> List[SurgicalCaseSummary]:
        """Lists surgical suite schedule with 5-point pre-operative safety checklist."""
        res = await session.execute(
            select(SurgicalCase)
            .options(
                selectinload(SurgicalCase.patient),
                selectinload(SurgicalCase.lead_surgeon),
                selectinload(SurgicalCase.anesthesiologist)
            )
            .where(SurgicalCase.organization_id == organization_id)
            .order_by(asc(SurgicalCase.scheduled_start))
        )
        cases = res.scalars().all()
        summaries: List[SurgicalCaseSummary] = []

        for c in cases:
            summaries.append(cls._to_surgical_summary(c))

        return summaries

    @staticmethod
    def _to_surgical_summary(c: SurgicalCase) -> SurgicalCaseSummary:
        p_name = f"{c.patient.first_name} {c.patient.last_name}" if c.patient else "Patient"
        p_mrn = c.patient.mrn if c.patient else "MRN-000"
        s_name = c.lead_surgeon.full_name if c.lead_surgeon else "Surgeon"
        a_name = c.anesthesiologist.full_name if c.anesthesiologist else "Anesthesiologist"

        checks = [
            ("Surgical Informed Consent", bool(c.consent_verified)),
            ("Pre-Op Labs & Crossmatch", bool(c.preop_labs_verified)),
            ("Anesthesia Pre-Op Clearance", bool(c.anesthesia_cleared)),
            ("Sterile Instrument Trays", bool(c.equipment_sterilized)),
            ("PACU Recovery Bed Reservation", bool(c.postop_pacu_bed_reserved)),
        ]
        completed_count = sum(1 for _, ok in checks if ok)
        pct = int(completed_count / 5.0 * 100)
        ready = completed_count == 5
        missing = [label for label, ok in checks if not ok]

        return SurgicalCaseSummary(
            id=c.id,
            patient_id=c.patient_id,
            patient_name=p_name,
            patient_mrn=p_mrn,
            procedure_name=c.procedure_name,
            theatre_number=c.theatre_number,
            scheduled_start=c.scheduled_start,
            scheduled_end=c.scheduled_end,
            lead_surgeon_id=c.lead_surgeon_id,
            lead_surgeon_name=s_name,
            anesthesiologist_id=c.anesthesiologist_id,
            anesthesiologist_name=a_name,
            status=c.status or "SCHEDULED",
            delay_reason=c.delay_reason,
            consent_verified=bool(c.consent_verified),
            preop_labs_verified=bool(c.preop_labs_verified),
            anesthesia_cleared=bool(c.anesthesia_cleared),
            equipment_sterilized=bool(c.equipment_sterilized),
            postop_pacu_bed_reserved=bool(c.postop_pacu_bed_reserved),
            readiness_percentage=pct,
            is_ready_for_wheel_in=ready,
            missing_dependencies=missing,
        )

    @classmethod
    async def update_surgical_checklist(
        cls,
        session: AsyncSession,
        case_id: str,
        organization_id: str,
        payload: SurgicalChecklistUpdate,
        actor_user_id: Optional[str] = None,
    ) -> SurgicalCaseSummary:
        """Updates the 5-point pre-operative surgical safety checklist and readiness status."""
        res = await session.execute(
            select(SurgicalCase)
            .options(
                selectinload(SurgicalCase.patient),
                selectinload(SurgicalCase.lead_surgeon),
                selectinload(SurgicalCase.anesthesiologist),
            )
            .where(SurgicalCase.id == case_id, SurgicalCase.organization_id == organization_id)
        )
        case = res.scalars().first()
        if not case:
            raise ValueError(f"Surgical case {case_id} not found.")

        for field in (
            "consent_verified",
            "preop_labs_verified",
            "anesthesia_cleared",
            "equipment_sterilized",
            "postop_pacu_bed_reserved",
            "delay_reason",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(case, field, val)

        all_ready = all([
            bool(case.consent_verified),
            bool(case.preop_labs_verified),
            bool(case.anesthesia_cleared),
            bool(case.equipment_sterilized),
            bool(case.postop_pacu_bed_reserved),
        ])
        if all_ready and case.status in ("SCHEDULED", "DELAYED"):
            case.status = "READY_FOR_THEATRE"
            case.delay_reason = None
        elif not all_ready and case.delay_reason and case.status == "SCHEDULED":
            case.status = "DELAYED"

        record_audit_log(
            session,
            organization_id=organization_id,
            user_id=actor_user_id,
            action="UPDATE_SURGICAL_CHECKLIST",
            resource_type="surgical_cases",
            resource_id=case.id,
            details={"status": case.status, "all_ready": all_ready, "delay_reason": case.delay_reason},
        )
        await session.commit()
        await session.refresh(case)
        return cls._to_surgical_summary(case)

    # -----------------------------------------------------------------------
    # 5. DISCHARGE READINESS PIPELINE
    # -----------------------------------------------------------------------

    @classmethod
    async def get_discharge_pipeline(
        cls, session: AsyncSession, organization_id: str
    ) -> List[DischargePipelineSummary]:
        """Tracks the 6-stage discharge coordination pipeline strictly from persisted tasks and labs."""
        beds_res = await session.execute(
            select(HospitalBed)
            .options(selectinload(HospitalBed.department))
            .where(
                HospitalBed.organization_id == organization_id,
                HospitalBed.current_patient_id.isnot(None)
            )
        )
        occupied_beds = beds_res.scalars().all()
        summaries: List[DischargePipelineSummary] = []

        for b in occupied_beds:
            p_res = await session.execute(select(Patient).where(Patient.id == b.current_patient_id))
            patient = p_res.scalars().first()
            if not patient:
                continue

            tasks_res = await session.execute(
                select(WorkflowTask).where(
                    WorkflowTask.patient_id == patient.id,
                    WorkflowTask.organization_id == organization_id,
                    WorkflowTask.workflow_type == "DISCHARGE_PIPELINE"
                )
            )
            task_rows = tasks_res.scalars().all()
            tasks = {t.stage: t.status for t in task_rows}

            pending_lab_res = await session.execute(
                select(func.count(PendingResultFollowUp.id)).where(
                    PendingResultFollowUp.patient_id == patient.id,
                    PendingResultFollowUp.organization_id == organization_id,
                    PendingResultFollowUp.status.in_(["PENDING_REVIEW", "ESCALATED"]),
                )
            )
            pending_results_count = pending_lab_res.scalar() or 0

            doc_appr = tasks.get("DOCTOR_DISCHARGE_APPROVAL") == "COMPLETED"
            med_recon = tasks.get("MED_RECONCILIATION") == "COMPLETED"
            pharm_disp = tasks.get("PHARMACY_DISPENSE") == "COMPLETED"
            doc_clear = tasks.get("DOCUMENTATION_BILLING") == "COMPLETED"
            inst_ack = tasks.get("PATIENT_INSTRUCTIONS") == "COMPLETED"
            clean_disp = b.current_status == "DISCHARGED_CLEANING"

            blocking = None
            if not doc_appr: blocking = "Awaiting Attending Physician Discharge Authorization"
            elif not med_recon: blocking = "Medication Reconciliation Pending with Clinical Pharmacist"
            elif not pharm_disp: blocking = "Discharge Medications Pending Pharmacy Dispensing"
            elif not doc_clear: blocking = "Clinical Summary & Pre-Auth Documentation Clearance"
            elif not inst_ack: blocking = "Nursing Patient Education & Comprehension Sign-Off"

            all_clinical_steps_done = doc_appr and med_recon and pharm_disp and doc_clear and inst_ack
            if not task_rows:
                status = "NOT_DISCHARGING"
                blocking = None
            elif clean_disp and all_clinical_steps_done:
                status = "COMPLETED"
            elif all_clinical_steps_done:
                status = "READY_FOR_DEPARTURE"
            else:
                status = "IN_PIPELINE"

            started_times = [ensure_utc(t.created_at) for t in task_rows if t.created_at is not None]
            pipeline_started = min(started_times) if started_times else None

            summaries.append(DischargePipelineSummary(
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}",
                mrn=patient.mrn,
                bed_number=b.bed_number,
                department_name=b.department.name if b.department else "Ward",
                discharge_status=status,
                doctor_approval_done=doc_appr,
                med_reconciliation_done=med_recon,
                pharmacy_dispense_done=pharm_disp,
                documentation_cleared=doc_clear,
                instructions_acknowledged=inst_ack,
                bed_cleaning_dispatched=clean_disp,
                blocking_stage=blocking,
                pending_results_after_discharge_count=pending_results_count,
                pipeline_started_at=pipeline_started,
            ))

        return summaries

    # -----------------------------------------------------------------------
    # 6. REVENUE INTEGRITY & PRE-AUTH
    # -----------------------------------------------------------------------

    @classmethod
    async def get_revenue_integrity_cases(
        cls, session: AsyncSession, organization_id: str
    ) -> List[RevenueIntegritySummary]:
        """Audits insurance pre-authorizations and documentation completeness prior to discharge."""
        res = await session.execute(
            select(RevenueIntegrityCase).where(RevenueIntegrityCase.organization_id == organization_id)
            .order_by(desc(RevenueIntegrityCase.created_at))
        )
        cases = res.scalars().all()
        summaries: List[RevenueIntegritySummary] = []

        for c in cases:
            p_res = await session.execute(
                select(Patient).where(
                    Patient.id == c.patient_id,
                    Patient.organization_id == organization_id,
                )
            )
            patient = p_res.scalars().first()
            p_name = f"{patient.first_name} {patient.last_name}" if patient else "Patient"

            summaries.append(RevenueIntegritySummary(
                id=c.id,
                patient_id=c.patient_id,
                patient_name=p_name,
                encounter_id=c.encounter_id,
                insurance_provider=c.insurance_provider or "Cash / Self-Pay",
                preauth_status=c.preauth_status or "NOT_REQUIRED",
                documentation_status=c.documentation_status or "COMPLETE",
                estimated_amount=c.estimated_amount or 0.0,
                flagged_issues=c.flagged_issues or [],
                created_at=c.created_at or datetime.now(timezone.utc),
                resolved_at=c.resolved_at
            ))

        return summaries

    # -----------------------------------------------------------------------
    # 7. UNIFIED HOSPITAL OPERATIONS COMMAND CENTRE
    # -----------------------------------------------------------------------

    @classmethod
    async def get_operations_command_summary(
        cls, session: AsyncSession, organization_id: str
    ) -> HospitalOperationsCommandSummary:
        """Consolidates hospital-wide operational metrics for the executive and command centre."""
        census = await cls.get_hospital_census(session, organization_id)
        bottlenecks = await cls.analyze_bottlenecks(session, organization_id)
        safety_alerts = await cls.evaluate_safety_surveillance(session, organization_id)
        surgical_cases = await cls.get_surgical_cases(session, organization_id)
        revenue_cases = await cls.get_revenue_integrity_cases(session, organization_id)

        tot_beds = sum(d.total_capacity for d in census)
        occ_beds = sum(d.occupied_beds for d in census)
        avail_beds = sum(d.available_beds for d in census)
        clean_beds = sum(d.cleaning_beds for d in census)
        res_beds = sum(d.reserved_beds for d in census)
        occ_rate = round((occ_beds / tot_beds * 100.0), 1) if tot_beds > 0 else 0.0

        ed_pending = len([b for b in bottlenecks if "Emergency" in b.assigned_department or "Admission" in b.title])
        crit_unack = len([a for a in safety_alerts if a.status in ("ACTIVE", "ESCALATED") and a.severity == "CRITICAL"])
        deteriorating = len([a for a in safety_alerts if a.alert_category == "EARLY_DETERIORATION_NEWS2" and (a.risk_score or 0) >= 5.0])
        delayed_surg = len([s for s in surgical_cases if s.status == "DELAYED" or not s.is_ready_for_wheel_in])
        blocked_disc = len([b for b in bottlenecks if b.workflow_type == "DISCHARGE_PIPELINE"])
        rev_gaps = len([r for r in revenue_cases if r.documentation_status != "COMPLETE" or r.preauth_status in ("QUERY_RAISED", "REJECTED")])

        return HospitalOperationsCommandSummary(
            total_beds=tot_beds,
            occupied_beds=occ_beds,
            available_beds=avail_beds,
            cleaning_beds=clean_beds,
            reserved_beds=res_beds,
            occupancy_rate=occ_rate,
            ed_admissions_pending_bed=ed_pending,
            critical_unacknowledged_alerts=crit_unack,
            high_deterioration_patients=deteriorating,
            delayed_surgeries_count=delayed_surg,
            blocked_discharges_count=blocked_disc,
            revenue_documentation_gaps_count=rev_gaps,
            departments=census,
            top_bottlenecks=bottlenecks[:5],
            active_safety_alerts=safety_alerts[:5]
        )
