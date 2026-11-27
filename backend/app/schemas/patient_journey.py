"""
MediVora Patient — Pydantic Schemas
Patient Journey Intelligence, Care Companion, Follow-Up Guardian, Financial Transparency, Service Recovery
"""

from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 1. LIVE PATIENT JOURNEY TIMELINE
# ---------------------------------------------------------------------------

class JourneyTimelineStep(BaseModel):
    step_id: str
    stage_name: str
    title: str
    department: str
    status: str  # COMPLETED, IN_PROGRESS, AWAITING_ACTION, UPCOMING
    timestamp: Optional[datetime] = None
    display_time: str
    details: str
    action_required_by_patient: Optional[str] = None
    next_step_preview: Optional[str] = None


class PatientJourneyTimeline(BaseModel):
    patient_id: str
    patient_name: str
    mrn: str
    current_status: str  # ADMITTED, OPD_VISIT, DISCHARGED_RECOVERING
    current_department: Optional[str] = None
    attending_doctor_name: Optional[str] = None
    steps: List[JourneyTimelineStep]
    what_happens_next_summary: str
    last_updated: datetime


# ---------------------------------------------------------------------------
# 2. MEDIVORA CARE COMPANION (PATIENT FAQ & SAFE GUIDANCE)
# ---------------------------------------------------------------------------

class CompanionQueryRequest(BaseModel):
    query: str = Field(..., description="Patient natural language question")
    language: Optional[str] = "en"  # "en", "hi", "te", "ta", "kn"


class CompanionQueryResponse(BaseModel):
    query: str
    answer: str
    source_category: str  # APPOINTMENTS, MEDICATIONS, LAB_REPORTS, DISCHARGE_INSTRUCTIONS, HOSPITAL_CONTACT, EMERGENCY
    action_link: Optional[str] = None
    safety_disclaimer: str
    is_emergency_routed: bool = False


# ---------------------------------------------------------------------------
# 3. PENDING RESULT & FOLLOW-UP GUARDIAN
# ---------------------------------------------------------------------------

class PendingResultFollowUpSummary(BaseModel):
    id: str
    lab_order_id: str
    patient_id: str
    patient_name: str
    test_name: str
    ordering_doctor_name: str
    status: str  # ORDERED_PENDING_SPECIMEN, SAMPLE_IN_LAB, RESULT_RECEIVED_UNREVIEWED, CLINICIAN_ACKNOWLEDGED, PATIENT_COMMUNICATED, FOLLOW_UP_COMPLETED
    urgency: str  # ROUTINE, URGENT, CRITICAL
    patient_notified: bool
    patient_contacted_at: Optional[datetime] = None
    clinician_action_note: Optional[str] = None
    created_at: datetime
    closed_at: Optional[datetime] = None
    days_pending: int


class PendingResultActionRequest(BaseModel):
    action_note: str = Field(..., description="Physician clinical note regarding the result and follow-up")
    notify_patient: bool = True
    patient_message: Optional[str] = None


# ---------------------------------------------------------------------------
# 4. PATIENT-FRIENDLY DISCHARGE PLAN
# ---------------------------------------------------------------------------

class MedicationScheduleItem(BaseModel):
    medication_name: str
    dosage: str
    timing: str  # e.g., "After breakfast", "Before bed"
    purpose_plain_language: str
    duration_days: int
    precautions: Optional[str] = None


class PatientDischargeInstructionSummary(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    encounter_id: str
    condition_summary_plain: str
    warning_signs: List[str]
    medications: List[MedicationScheduleItem]
    follow_up_instructions: str
    emergency_contact_info: str
    patient_understood: bool
    patient_signature_date: Optional[datetime] = None
    created_at: datetime


class PatientDischargeAcknowledgementRequest(BaseModel):
    patient_understood: bool = True
    confirm_text: str = Field(..., description="Confirmation statement from patient or verified caregiver")


# ---------------------------------------------------------------------------
# 5. PATIENT FINANCIAL TRANSPARENCY & BILLING
# ---------------------------------------------------------------------------

class ChargeItem(BaseModel):
    item_name: str
    category: str  # CONSULTATION, BED_CHARGE, LAB_INVESTIGATION, PHARMACY, SURGERY_THEATRE
    amount: float


class TreatmentCostEstimateSummary(BaseModel):
    id: str
    patient_id: str
    encounter_id: Optional[str] = None
    service_category: str
    estimated_total: float
    insurance_covered_estimate: float
    patient_estimated_share: float
    actual_billed_amount: Optional[float] = None
    cost_variance: Optional[float] = None
    insurance_preauth_status: str  # NOT_REQUIRED, PENDING, APPROVED, REJECTED
    cost_variance_notified: bool
    dispute_status: str  # NONE, DISPUTED, RESOLVED
    dispute_reason: Optional[str] = None
    itemized_charges: List[ChargeItem]
    created_at: datetime


class BillingDisputeRequest(BaseModel):
    dispute_reason: str = Field(..., description="Detailed description of charge disputed by patient")


# ---------------------------------------------------------------------------
# 6. PATIENT VOICE & SERVICE RECOVERY
# ---------------------------------------------------------------------------

class PatientServiceTicketSummary(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    category: str  # WAIT_TIME, COMMUNICATION, BILLING, CLEANLINESS, STAFF_BEHAVIOR, NURSING_CARE, FACILITY
    priority: str  # LOW, MEDIUM, HIGH, URGENT
    description: str
    department_name: Optional[str] = None
    assigned_staff_name: Optional[str] = None
    status: str  # OPEN, INVESTIGATING, RESOLVED, CLOSED
    sla_hours: int
    hours_open: int
    resolution_summary: Optional[str] = None
    patient_satisfied: Optional[bool] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None


class ServiceTicketCreateRequest(BaseModel):
    category: str = Field(..., description="WAIT_TIME, COMMUNICATION, BILLING, CLEANLINESS, STAFF_BEHAVIOR, NURSING_CARE, FACILITY")
    description: str = Field(..., description="Detailed explanation of the issue encountered")
    department_code: Optional[str] = None


class ServiceTicketResolveRequest(BaseModel):
    resolution_summary: str
    patient_satisfied: bool = True


# ---------------------------------------------------------------------------
# 7. CAREGIVER AUTHORIZATION & MEDICAL PASSPORT
# ---------------------------------------------------------------------------

class CaregiverAuthorizationSummary(BaseModel):
    id: str
    patient_id: str
    caregiver_user_id: str
    caregiver_name: str
    caregiver_email: str
    relationship_type: str
    permissions: str
    is_active: bool
    authorized_at: datetime


class CaregiverAuthorizationCreate(BaseModel):
    caregiver_email: str
    relationship_type: str  # SPOUSE, PARENT, CHILD, SIBLING, LEGAL_GUARDIAN
    permissions: str = "VIEW_TIMELINE"  # APPOINTMENTS_ONLY, VIEW_TIMELINE, FULL_CARE_DELEGATE


class ConsentRecordSummary(BaseModel):
    id: str
    patient_id: str
    consent_type: str
    granted: bool
    granted_at: datetime
    revoked_at: Optional[datetime] = None
    notes: Optional[str] = None


class ConsentRecordCreate(BaseModel):
    consent_type: str  # GENERAL_TREATMENT, SURGICAL_PROCEDURE, DATA_SHARING_PASSPORT, CAREGIVER_ACCESS, RESEARCH_USE
    granted: bool = True
    notes: Optional[str] = None


class MedicalPassportSummary(BaseModel):
    passport_id: str
    patient_id: str
    patient_name: str
    mrn: str
    date_of_birth: str
    blood_group: Optional[str] = None
    allergies: List[str]
    active_conditions: List[str]
    current_prescriptions: List[Dict[str, Any]]
    recent_vitals: Optional[Dict[str, Any]] = None
    recent_lab_results: List[Dict[str, Any]]
    active_care_commitments: List[str]
    authorized_caregivers: List[str]
    generated_at: datetime
    digital_signature: str

