"""
MediVora Sentinel — Pydantic Schemas
Hospital Operations, Capacity Intelligence, Workflow Dependencies, Safety Surveillance
"""

from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 1. DEPARTMENTS & BED CAPACITY
# ---------------------------------------------------------------------------

class DepartmentSummary(BaseModel):
    id: str
    name: str
    code: str
    department_type: str
    floor: Optional[str] = None
    total_capacity: int
    occupied_beds: int
    available_beds: int
    cleaning_beds: int
    reserved_beds: int
    maintenance_beds: int
    occupancy_rate: float


class HospitalBedSummary(BaseModel):
    id: str
    department_id: str
    department_name: str
    department_code: str
    bed_number: str
    bed_type: str
    current_status: str  # AVAILABLE, OCCUPIED, DISCHARGED_CLEANING, CLEANED_READY, RESERVED, MAINTENANCE
    current_patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    patient_mrn: Optional[str] = None
    last_cleaned_at: Optional[datetime] = None
    notes: Optional[str] = None
    updated_at: datetime


class BedStatusUpdateRequest(BaseModel):
    new_status: str = Field(..., description="AVAILABLE, OCCUPIED, DISCHARGED_CLEANING, CLEANED_READY, RESERVED, MAINTENANCE")
    patient_id: Optional[str] = None
    notes: Optional[str] = None


class BedAllocationRequest(BaseModel):
    department_id: str
    patient_id: str
    bed_type: Optional[str] = "GENERAL"
    reason: Optional[str] = "Emergency Admission / Inpatient Transfer"


# ---------------------------------------------------------------------------
# 2. WORKFLOW ENGINE & DEPENDENCY INTELLIGENCE
# ---------------------------------------------------------------------------

class WorkflowTaskSummary(BaseModel):
    id: str
    workflow_type: str  # CRITICAL_RESULT_REVIEW, DISCHARGE_PIPELINE, ED_ADMISSION_FLOW, SURGICAL_PREP, MED_RECONCILIATION
    stage: str
    title: str
    status: str  # PENDING, IN_PROGRESS, BLOCKED, COMPLETED, ESCALATED, CANCELLED
    blocking_reason: Optional[str] = None
    root_dependency_task_id: Optional[str] = None
    patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    assigned_department_id: Optional[str] = None
    assigned_department_name: Optional[str] = None
    assigned_role: str
    assigned_user_id: Optional[str] = None
    assigned_user_name: Optional[str] = None
    due_at: Optional[datetime] = None
    sla_minutes: int
    is_overdue: bool
    overdue_minutes: int
    created_at: datetime
    completed_at: Optional[datetime] = None


class WorkflowTaskCreate(BaseModel):
    workflow_type: str
    stage: str
    title: str
    patient_id: Optional[str] = None
    encounter_id: Optional[str] = None
    assigned_department_id: Optional[str] = None
    assigned_role: str
    assigned_user_id: Optional[str] = None
    sla_minutes: int = 60
    depends_on_task_ids: Optional[List[str]] = None


class WorkflowTaskAssignRequest(BaseModel):
    assigned_user_id: Optional[str] = None
    assigned_role: Optional[str] = None


class WorkflowTaskEscalateRequest(BaseModel):
    reason: Optional[str] = None


class WorkflowTaskResolveRequest(BaseModel):
    action_note: str = Field(..., min_length=3, description="Completed by authorized clinician")
    proof_reference_id: Optional[str] = None


class BottleneckNode(BaseModel):
    task_id: str
    workflow_type: str
    stage: str
    title: str
    blocking_reason: str
    assigned_department: str
    assigned_role: str
    assigned_user: Optional[str] = None
    overdue_minutes: int
    impact_level: str  # CRITICAL, HIGH, MEDIUM
    downstream_blocked_workflows: List[str]
    suggested_resolution_action: str


# ---------------------------------------------------------------------------
# 3. PATIENT SAFETY SURVEILLANCE (NEWS2 & CRITICAL LABS)
# ---------------------------------------------------------------------------

class SafetySurveillanceAlertSummary(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_mrn: str
    alert_category: str  # EARLY_DETERIORATION_NEWS2, CRITICAL_LAB_UNREVIEWED, SEPSIS_WATCH, MEDICATION_CONFLICT
    risk_score: Optional[float] = None
    severity: str  # INFO, WARNING, CRITICAL
    trigger_features: Dict[str, Any]
    status: str  # ACTIVE, ACKNOWLEDGED, ESCALATED, RESOLVED
    assigned_clinician_id: Optional[str] = None
    assigned_clinician_name: Optional[str] = None
    created_at: datetime
    acknowledged_at: Optional[datetime] = None
    action_taken: Optional[str] = None


class SafetyAlertAcknowledgeRequest(BaseModel):
    action_taken: str = Field(..., description="Documented clinical intervention or bedside reassessment")


# ---------------------------------------------------------------------------
# 4. SURGICAL THEATRE READINESS
# ---------------------------------------------------------------------------

class SurgicalCaseSummary(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_mrn: str
    procedure_name: str
    theatre_number: str
    scheduled_start: datetime
    scheduled_end: datetime
    lead_surgeon_id: str
    lead_surgeon_name: str
    anesthesiologist_id: Optional[str] = None
    anesthesiologist_name: Optional[str] = None
    status: str  # SCHEDULED, READY_FOR_THEATRE, IN_PROGRESS, PACU_RECOVERY, COMPLETED, DELAYED, CANCELLED
    delay_reason: Optional[str] = None
    consent_verified: bool
    preop_labs_verified: bool
    anesthesia_cleared: bool
    equipment_sterilized: bool
    postop_pacu_bed_reserved: bool
    readiness_percentage: int
    is_ready_for_wheel_in: bool
    missing_dependencies: List[str]


class SurgicalChecklistUpdate(BaseModel):
    consent_verified: Optional[bool] = None
    preop_labs_verified: Optional[bool] = None
    anesthesia_cleared: Optional[bool] = None
    equipment_sterilized: Optional[bool] = None
    postop_pacu_bed_reserved: Optional[bool] = None
    delay_reason: Optional[str] = None


# ---------------------------------------------------------------------------
# 5. DISCHARGE READINESS PIPELINE
# ---------------------------------------------------------------------------

class DischargePipelineSummary(BaseModel):
    patient_id: str
    patient_name: str
    mrn: str
    bed_number: str
    department_name: str
    discharge_status: str  # NOT_DISCHARGING, IN_PIPELINE, READY_FOR_DEPARTURE, COMPLETED
    doctor_approval_done: bool
    med_reconciliation_done: bool
    pharmacy_dispense_done: bool
    documentation_cleared: bool
    instructions_acknowledged: bool
    bed_cleaning_dispatched: bool
    blocking_stage: Optional[str] = None
    pending_results_after_discharge_count: int
    pipeline_started_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# 6. REVENUE INTEGRITY & PRE-AUTH
# ---------------------------------------------------------------------------

class RevenueIntegritySummary(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    encounter_id: str
    insurance_provider: Optional[str] = None
    preauth_status: str  # NOT_REQUIRED, PENDING_SUBMISSION, PREAUTH_SUBMITTED, APPROVED, QUERY_RAISED, REJECTED
    documentation_status: str  # COMPLETE, MISSING_CLINICAL_SUMMARY, MISSING_OPERATIVE_NOTE, MISSING_DIAGNOSTIC_REPORT
    estimated_amount: float
    flagged_issues: List[str]
    created_at: datetime
    resolved_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# 7. HOSPITAL OPERATIONS EXECUTIVE COMMAND CENTRE
# ---------------------------------------------------------------------------

class HospitalOperationsCommandSummary(BaseModel):
    total_beds: int
    occupied_beds: int
    available_beds: int
    cleaning_beds: int
    reserved_beds: int
    occupancy_rate: float
    ed_admissions_pending_bed: int
    critical_unacknowledged_alerts: int
    high_deterioration_patients: int
    delayed_surgeries_count: int
    blocked_discharges_count: int
    revenue_documentation_gaps_count: int
    departments: List[DepartmentSummary]
    top_bottlenecks: List[BottleneckNode]
    active_safety_alerts: List[SafetySurveillanceAlertSummary]

