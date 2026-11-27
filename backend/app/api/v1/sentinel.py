"""
MediVora Sentinel — API Router
Hospital Operations Command Centre, Capacity Intelligence, Workflow Dependencies, Safety Surveillance
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.all_models import User
from app.api.deps import get_current_user, require_roles
from app.schemas.sentinel import (
    DepartmentSummary, HospitalBedSummary, BedStatusUpdateRequest,
    WorkflowTaskSummary, WorkflowTaskCreate, WorkflowTaskAssignRequest,
    WorkflowTaskEscalateRequest, WorkflowTaskResolveRequest,
    BottleneckNode, SafetySurveillanceAlertSummary, SafetyAlertAcknowledgeRequest,
    SurgicalCaseSummary, SurgicalChecklistUpdate, DischargePipelineSummary,
    RevenueIntegritySummary, HospitalOperationsCommandSummary
)
from app.services.sentinel_service import SentinelHospitalService
from app.services.seed_300bed_hospital import seed_300bed_hospital_data

router = APIRouter(prefix="/sentinel", tags=["MediVora Sentinel — Hospital Operations"])


def _raise_domain_error(exc: ValueError) -> None:
    msg = str(exc)
    code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=code, detail=msg)


@router.post(
    "/demo-seed",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def seed_demo_hospital_operations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Explicit idempotent initializer for the SYNTHETIC_DEMO 300-bed hospital dataset."""
    result = await seed_300bed_hospital_data(db, current_user.organization_id, actor_user_id=current_user.id)
    return {"status": "SEEDED", "synthetic_label": "SYNTHETIC_DEMO", **result}


@router.get(
    "/operations/summary",
    response_model=HospitalOperationsCommandSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_hospital_operations_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Unified operational summary across beds, bottlenecks, safety alerts, and surgery."""
    return await SentinelHospitalService.get_operations_command_summary(db, current_user.organization_id)


@router.get(
    "/census",
    response_model=List[DepartmentSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_department_census(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns department-by-department bed occupancy and capacity."""
    return await SentinelHospitalService.get_hospital_census(db, current_user.organization_id)


@router.get(
    "/beds",
    response_model=List[HospitalBedSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def list_hospital_beds(
    department_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists beds with patient details, department info, and turnover status."""
    return await SentinelHospitalService.get_beds(db, current_user.organization_id, department_id, status_filter)


@router.put(
    "/beds/{bed_id}/status",
    response_model=HospitalBedSummary,
    dependencies=[Depends(require_roles(["ADMIN", "NURSE", "DOCTOR"]))]
)
async def update_bed_status(
    bed_id: str,
    payload: BedStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Transitions bed status across turnover lifecycle with validation and audit trail."""
    try:
        return await SentinelHospitalService.update_bed_status(
            db,
            bed_id,
            current_user.organization_id,
            payload.new_status,
            payload.patient_id,
            payload.notes,
            actor_user_id=current_user.id,
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/tasks",
    response_model=List[WorkflowTaskSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def list_workflow_tasks(
    status_filter: Optional[str] = Query(None, alias="status"),
    workflow_type: Optional[str] = Query(None),
    assigned_role: Optional[str] = Query(None),
    patient_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists workflow coordination tasks scoped to the organization."""
    return await SentinelHospitalService.get_workflow_tasks(
        db,
        current_user.organization_id,
        status=status_filter,
        workflow_type=workflow_type,
        assigned_role=assigned_role,
        patient_id=patient_id,
    )


@router.post(
    "/tasks",
    response_model=WorkflowTaskSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def create_workflow_task(
    payload: WorkflowTaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Creates an auditable operational workflow task with optional prerequisite dependencies."""
    try:
        return await SentinelHospitalService.create_workflow_task(
            db, current_user.organization_id, payload, actor_user_id=current_user.id
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.put(
    "/tasks/{task_id}/assign",
    response_model=WorkflowTaskSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def assign_workflow_task(
    task_id: str,
    payload: WorkflowTaskAssignRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Assigns or reassigns an active workflow task to an organization staff member."""
    try:
        return await SentinelHospitalService.assign_workflow_task(
            db,
            task_id,
            current_user.organization_id,
            payload.assigned_user_id,
            assigned_role=payload.assigned_role,
            actor_user_id=current_user.id,
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.post(
    "/tasks/escalate-overdue",
    response_model=List[WorkflowTaskSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def escalate_overdue_tasks(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Evaluates SLA thresholds across open tasks and escalates overdue items once."""
    return await SentinelHospitalService.escalate_overdue_tasks(
        db, current_user.organization_id, actor_user_id=current_user.id
    )


@router.post(
    "/tasks/{task_id}/escalate",
    response_model=WorkflowTaskSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def escalate_single_task(
    task_id: str,
    payload: WorkflowTaskEscalateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Manually escalates a blocked or overdue workflow task."""
    try:
        return await SentinelHospitalService.escalate_workflow_task(
            db, task_id, current_user.organization_id, actor_user_id=current_user.id, reason=payload.reason
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.post(
    "/tasks/{task_id}/resolve",
    response_model=WorkflowTaskSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def resolve_workflow_task(
    task_id: str,
    payload: WorkflowTaskResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Completes a workflow task with documented evidence and unblocks downstream dependents."""
    try:
        return await SentinelHospitalService.resolve_workflow_task(
            db, task_id, current_user.organization_id, current_user.id, payload
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/bottlenecks",
    response_model=List[BottleneckNode],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_active_bottlenecks(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Hospital Dependency Intelligence: Identifies root blockers and downstream impacts."""
    return await SentinelHospitalService.analyze_bottlenecks(db, current_user.organization_id)


@router.get(
    "/safety-alerts",
    response_model=List[SafetySurveillanceAlertSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_safety_surveillance_alerts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Surfaces high-risk deteriorating patients (NEWS2 >= 5) and unacknowledged critical lab panics."""
    return await SentinelHospitalService.evaluate_safety_surveillance(db, current_user.organization_id)


@router.post(
    "/safety-alerts/{alert_id}/acknowledge",
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))]
)
async def acknowledge_safety_alert(
    alert_id: str,
    payload: SafetyAlertAcknowledgeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Records physician bedside assessment or clinical intervention for safety alerts."""
    try:
        alert = await SentinelHospitalService.acknowledge_safety_alert(
            db, alert_id, current_user.organization_id, current_user.id, payload.action_taken
        )
        return {"status": "SUCCESS", "alert_id": alert.id, "acknowledged_at": alert.acknowledged_at}
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/surgeries",
    response_model=List[SurgicalCaseSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_surgical_theatre_schedule(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Operating Theatre Schedule with 5-point Pre-Operative Safety Checklist."""
    return await SentinelHospitalService.get_surgical_cases(db, current_user.organization_id)


@router.put(
    "/surgeries/{case_id}/checklist",
    response_model=SurgicalCaseSummary,
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def update_surgical_checklist(
    case_id: str,
    payload: SurgicalChecklistUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Updates 5-point pre-operative safety checklist items and recalculates theatre readiness."""
    try:
        return await SentinelHospitalService.update_surgical_checklist(
            db, case_id, current_user.organization_id, payload, actor_user_id=current_user.id
        )
    except ValueError as e:
        _raise_domain_error(e)


@router.get(
    "/discharge/pipeline",
    response_model=List[DischargePipelineSummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR", "NURSE"]))]
)
async def get_discharge_pipeline(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Tracks the 6-stage discharge coordination pipeline."""
    return await SentinelHospitalService.get_discharge_pipeline(db, current_user.organization_id)


@router.get(
    "/revenue/cases",
    response_model=List[RevenueIntegritySummary],
    dependencies=[Depends(require_roles(["ADMIN", "DOCTOR"]))]
)
async def get_revenue_integrity_cases(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Audits clinical documentation completeness and insurance pre-auth prior to discharge."""
    return await SentinelHospitalService.get_revenue_integrity_cases(db, current_user.organization_id)
