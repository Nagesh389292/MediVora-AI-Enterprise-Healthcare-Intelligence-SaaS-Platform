"""
MediVora Care Companion — Pydantic Schemas (Phase 4A.2)
Instruction Versioning, Translations, Understanding Checks, Reminders,
Dose Logging, Notification Outbox, Caregiver Delegation, and Recovery Check-Ins.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class CareCompanionBaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# =============================================================================
# 1. CONSENT LIFECYCLE SCHEMAS
# =============================================================================

class ConsentEventCreate(BaseModel):
    consent_type: str = Field(..., description="GENERAL_TREATMENT, CAREGIVER_ACCESS, DATA_SHARING_PASSPORT, etc.")
    event_action: str = Field(..., description="GRANT or REVOKE")
    revocation_reason: Optional[str] = Field(None, description="Reason if action is REVOKE")
    notes: Optional[str] = Field(None, description="Administrative notes")
    signature_metadata: Optional[Dict[str, Any]] = Field(None, description="Signature details, user ID, auth metadata")


class ConsentRecordResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    consent_type: str
    event_action: str
    effective_seq: int
    granted: bool
    granted_at: datetime
    revoked_at: Optional[datetime] = None
    revocation_reason: Optional[str] = None
    created_by_user_id: Optional[str] = None
    notes: Optional[str] = None


# =============================================================================
# 2. CAREGIVER DELEGATION & ACTIVITY SCHEMAS
# =============================================================================

class CaregiverAuthorizationCreate(BaseModel):
    caregiver_user_id: str
    relationship_type: str = Field(..., description="SPOUSE, PARENT, CHILD, SIBLING, LEGAL_GUARDIAN")
    permissions: str = Field("VIEW_TIMELINE", description="APPOINTMENTS_ONLY, VIEW_TIMELINE, FULL_CARE_DELEGATE")
    expires_at: Optional[datetime] = None
    delegation_notes: Optional[str] = None


class CaregiverInviteCreate(BaseModel):
    caregiver_email: str
    first_name: str
    last_name: str
    relationship_type: str = Field(
        "SPOUSE",
        description="Descriptive family metadata only (SPOUSE, PARENT, CHILD, SIBLING, GUARDIAN, OTHER). Does not confer legal authority."
    )
    permissions: str = Field("VIEW_TIMELINE", description="APPOINTMENTS_ONLY, VIEW_TIMELINE, FULL_CARE_DELEGATE")
    expires_at: Optional[datetime] = None
    delegation_notes: Optional[str] = None


class CaregiverClaimInvitationCreate(BaseModel):
    invitation_token: str = Field(..., description="Cryptographically secure, single-use, time-limited invitation token.")
    email: str = Field(..., description="Must match the exact invited email address.")
    verification_code: Optional[str] = Field(None, description="6-digit verification challenge code sent to the invited email address to verify email ownership.")
    password: str = Field(..., min_length=8, description="Caregiver account password.")
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    patient_id: Optional[str] = Field(None, description="Optional target patient ID for tenant/patient claim verification.")


class CaregiverResendVerificationRequest(BaseModel):
    invitation_token: str = Field(..., description="Invitation token received in the URL or link.")
    email: str = Field(..., description="Must match the exact invited email address.")


class CaregiverResendVerificationResponse(BaseModel):
    success: bool = True
    message: str
    verification_challenge_dispatched: bool = False


class CaregiverClaimInvitationResponse(BaseModel):
    success: bool = True
    message: str
    caregiver_user_id: str
    patient_id: str
    permissions: str
    relationship_type: str
    legal_authority_verified: bool = False
    email_ownership_verified: bool = False


class CaregiverListItemResponse(CareCompanionBaseResponse):
    id: str
    patient_id: str
    caregiver_user_id: str
    caregiver_name: str
    caregiver_email: str
    relationship_type: str
    permissions: str
    is_active: bool
    authorized_at: datetime
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    granted_by_user_id: Optional[str] = None
    delegation_notes: Optional[str] = None
    legal_authority_verified: bool = False
    invitation_status: Optional[str] = None


class AssignedPatientResponse(CareCompanionBaseResponse):
    patient_id: str
    patient_name: Optional[str] = None
    first_name: str
    last_name: str
    mrn: str
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    relationship_type: str
    permissions: str
    authorization_id: str
    authorized_at: datetime
    expires_at: Optional[datetime] = None
    delegation_notes: Optional[str] = None
    is_active: bool = True
    consent_active: bool = True


class CaregiverPatientSummaryResponse(CareCompanionBaseResponse):
    patient_id: str
    patient_name: str
    mrn: str
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    relationship_type: str
    permissions: str
    is_active: bool = True
    expires_at: Optional[datetime] = None
    is_expired: bool = False
    consent_active: bool = True
    legal_authority_verified: bool = False
    instructions: List[PatientInstructionResponse] = []
    reminders: List[MedicationReminderScheduleResponse] = []
    upcoming_appointments: List[Dict[str, Any]] = []
    emergency_profile: Optional[HospitalEmergencyProfileResponse] = None
    emergency_guidance: Optional[HospitalEmergencyProfileResponse] = None


class CaregiverAuthorizationResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    caregiver_user_id: str
    relationship_type: str
    permissions: str
    is_active: bool
    authorized_at: datetime
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    granted_by_user_id: Optional[str] = None
    delegation_notes: Optional[str] = None
    invitation_token: Optional[str] = None
    invitation_status: Optional[str] = None
    legal_authority_verified: bool = False
    verification_challenge_dispatched: bool = False


class CaregiverActivityLogCreate(BaseModel):
    activity_type: str = Field(..., description="TIMELINE_VIEW, MEDICATION_VIEW, CHECKIN_ASSIST, etc.")
    accessed_resource_type: str
    accessed_resource_id: Optional[str] = None
    client_ip: Optional[str] = None
    user_agent: Optional[str] = None
    details: Optional[Dict[str, Any]] = None


class CaregiverActivityRecordResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    caregiver_user_id: str
    caregiver_authorization_id: str
    authorization_id: Optional[str] = None
    activity_type: str
    target_entity_type: str
    target_entity_id: str
    permission_scope_used: str
    details_json: Optional[Dict[str, Any]] = None
    recorded_at: datetime
    activity_timestamp: Optional[datetime] = None

    def model_post_init(self, __context: Any) -> None:
        if self.authorization_id is None:
            self.authorization_id = self.caregiver_authorization_id
        if self.activity_timestamp is None:
            self.activity_timestamp = self.recorded_at


# =============================================================================
# 3. PATIENT INSTRUCTION VERSIONING & TRANSLATION SCHEMAS
# =============================================================================

class InstructionItemCreate(BaseModel):
    sequence_number: int = 1
    display_order: Optional[int] = None
    item_type: str = Field("ACTIVITY", description="MEDICATION, ACTIVITY, WOUND_CARE, DIET, FOLLOW_UP, WARNING_SIGN")
    title: str
    instruction_body: str = ""
    plain_language_text: Optional[str] = None
    frequency_schedule: Optional[str] = None
    timing_instruction: Optional[str] = None
    priority_rank: int = 1
    prescription_item_id: Optional[str] = None


class InstructionItemResponse(CareCompanionBaseResponse):
    id: str
    organization_id: Optional[str] = None
    patient_instruction_id: Optional[str] = None
    instruction_id: Optional[str] = None
    sequence_number: Optional[int] = 1
    display_order: Optional[int] = 1
    item_type: str = "ACTIVITY"
    title: str = ""
    plain_language_text: Optional[str] = None
    instruction_body: Optional[str] = None
    timing_instruction: Optional[str] = None
    frequency_schedule: Optional[str] = None
    priority_rank: Optional[int] = 1
    prescription_item_id: Optional[str] = None

    def model_post_init(self, __context: Any) -> None:
        if self.instruction_id is None:
            self.instruction_id = self.patient_instruction_id
        if self.sequence_number is None:
            self.sequence_number = self.display_order
        if self.instruction_body is None:
            self.instruction_body = self.plain_language_text
        if self.plain_language_text is None:
            self.plain_language_text = self.instruction_body
        if self.frequency_schedule is None:
            self.frequency_schedule = self.timing_instruction
        if self.timing_instruction is None:
            self.timing_instruction = self.frequency_schedule


class PatientInstructionCreate(BaseModel):
    encounter_id: Optional[str] = None
    instruction_series_id: Optional[str] = None
    title: str = "Discharge Instructions"
    clinical_summary_plain: str = ""
    structured_action_plan_json: Dict[str, Any] = Field(default_factory=dict)
    red_flag_warnings_json: Dict[str, Any] = Field(default_factory=dict)
    emergency_instructions_plain: str = ""
    language_code: str = "en"
    legacy_discharge_instruction_id: Optional[str] = None
    items: List[InstructionItemCreate] = Field(default_factory=list)


class PatientInstructionResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    encounter_id: Optional[str] = None
    instruction_series_id: str
    version_number: int
    status: Optional[str] = None
    clinical_status: Optional[str] = None
    source_content_hash: Optional[str] = None
    content_hash: Optional[str] = None
    title: Optional[str] = None
    condition_summary_plain: Optional[str] = None
    clinical_summary_plain: Optional[str] = None
    follow_up_summary: Optional[str] = None
    emergency_instructions_plain: Optional[str] = None
    applicable_domains_json: Optional[Any] = None
    structured_action_plan_json: Optional[Any] = None
    warning_signs_json: Optional[Any] = None
    red_flag_warnings_json: Optional[Any] = None
    language_code: Optional[str] = "en"
    approved_by_user_id: Optional[str] = None
    approved_at: Optional[datetime] = None
    effective_at: Optional[datetime] = None
    revision_reason: Optional[str] = None
    created_at: datetime
    items: List[InstructionItemResponse] = Field(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        if self.clinical_status is None:
            self.clinical_status = self.status
        if self.status is None:
            self.status = self.clinical_status
        if self.content_hash is None:
            self.content_hash = self.source_content_hash
        if self.source_content_hash is None:
            self.source_content_hash = self.content_hash
        if self.clinical_summary_plain is None:
            self.clinical_summary_plain = self.condition_summary_plain
        if self.condition_summary_plain is None:
            self.condition_summary_plain = self.clinical_summary_plain
        if self.emergency_instructions_plain is None:
            self.emergency_instructions_plain = self.follow_up_summary
        if self.follow_up_summary is None:
            self.follow_up_summary = self.emergency_instructions_plain
        if self.red_flag_warnings_json is None:
            self.red_flag_warnings_json = self.warning_signs_json
        if self.warning_signs_json is None:
            self.warning_signs_json = self.red_flag_warnings_json
        if self.structured_action_plan_json is None:
            self.structured_action_plan_json = self.applicable_domains_json
        if self.applicable_domains_json is None:
            self.applicable_domains_json = self.structured_action_plan_json
        if self.approved_at is None:
            self.approved_at = self.effective_at
        if self.title is None:
            self.title = (self.condition_summary_plain[:50] + "...") if self.condition_summary_plain else "Care Instructions"


class TranslationRequestCreate(BaseModel):
    target_language: str
    translated_title: str
    translated_content_json: Dict[str, Any]
    translation_engine: str = "CLINICAL_TRANSLATOR"
    qualification_credentials: Optional[str] = None
    clinical_governance_policy_id: Optional[str] = None


class TranslationApprovalCreate(BaseModel):
    clinical_governance_policy_id: str
    qualification_credentials: str
    review_notes: Optional[str] = None


class InstructionTranslationResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_instruction_id: Optional[str] = None
    instruction_id: Optional[str] = None
    target_language: str
    translated_title: str
    translated_summary: Optional[str] = None
    translated_items_json: Optional[Dict[str, Any]] = None
    translated_content_json: Optional[Dict[str, Any]] = None
    review_status: Optional[str] = None
    translation_status: Optional[str] = None
    authored_by_user_id: Optional[str] = None
    author_user_id: Optional[str] = None
    clinically_approved_by_user_id: Optional[str] = None
    approved_by_user_id: Optional[str] = None
    clinically_approved_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None
    created_at: datetime

    def model_post_init(self, __context: Any) -> None:
        if self.instruction_id is None:
            self.instruction_id = self.patient_instruction_id
        if self.translation_status is None:
            if self.review_status in ("CLINICALLY_REVIEWED", "PUBLISHED", "APPROVED"):
                self.translation_status = "APPROVED"
            else:
                self.translation_status = self.review_status
        if self.author_user_id is None:
            self.author_user_id = self.authored_by_user_id
        if self.approved_by_user_id is None:
            self.approved_by_user_id = self.clinically_approved_by_user_id
        if self.approved_at is None:
            self.approved_at = self.clinically_approved_at
        if self.translated_content_json is None:
            self.translated_content_json = self.translated_items_json or {}


# =============================================================================
# 4. PATIENT UNDERSTANDING CHECK SCHEMAS
# =============================================================================

class PatientUnderstandingCheckCreate(BaseModel):
    check_type: str = Field("DISCHARGE_READINESS", description="TEACH_BACK, DISCHARGE_READINESS, MEDICATION_RECALL")
    questions_json: Dict[str, Any]
    responses_json: Dict[str, Any]
    comprehension_score: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Optional client-submitted score. Note: Server recalculates authoritative score from responses_json."
    )
    clarification_needed: bool = False
    clarification_notes: Optional[str] = None


class PatientUnderstandingCheckResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    patient_instruction_id: Optional[str] = None
    instruction_id: Optional[str] = None
    check_type: Optional[str] = "TEACH_BACK"
    overall_status: Optional[str] = None
    status: Optional[str] = None
    comprehension_score: Optional[float] = 1.0
    clarification_needed: Optional[bool] = False
    clarification_notes: Optional[str] = None
    evaluated_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    domain_responses_json: Optional[Dict[str, Any]] = None

    def model_post_init(self, __context: Any) -> None:
        if self.domain_responses_json and isinstance(self.domain_responses_json, dict):
            stored_score = (
                self.domain_responses_json.get("_server_calculated_score")
                if self.domain_responses_json.get("_server_calculated_score") is not None
                else self.domain_responses_json.get("_authoritative_score")
                if self.domain_responses_json.get("_authoritative_score") is not None
                else self.domain_responses_json.get("_final_comprehension_score")
            )
            if stored_score is not None:
                self.comprehension_score = float(stored_score)
        if self.status is None:
            self.status = self.overall_status
        if self.overall_status is None:
            self.overall_status = self.status
        if self.instruction_id is None:
            self.instruction_id = self.patient_instruction_id
        if self.evaluated_at is None:
            self.evaluated_at = self.created_at
        if self.overall_status == "ASSISTANCE_REQUESTED" or self.status == "ASSISTANCE_REQUESTED":
            self.clarification_needed = True
        elif self.comprehension_score is not None and self.comprehension_score < 0.70:
            self.clarification_needed = True


# =============================================================================
# 5. MEDICATION REMINDERS & DOSE LOGS SCHEMAS
# =============================================================================

class MedicationReminderScheduleCreate(BaseModel):
    prescription_id: Optional[str] = None
    prescription_item_id: str
    schedule_cron: Optional[str] = "0 8 * * *"
    dose_quantity: Optional[float] = 1.0
    dose_unit: Optional[str] = "tablet"
    instructions: Optional[str] = None
    reminder_times: Optional[List[str]] = Field(default_factory=lambda: ["08:00"])
    timezone_iana: Optional[str] = "UTC"
    preferred_channel: Optional[str] = "IN_APP"
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class MedicationReminderScheduleResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    prescription_id: Optional[str] = None
    prescription_item_id: str
    schedule_cron: Optional[str] = None
    reminder_times: Optional[List[str]] = None
    reminder_times_json: Optional[Any] = None
    dose_quantity: Optional[float] = 1.0
    dose_unit: Optional[str] = "tablet"
    instructions: Optional[str] = None
    is_active: bool = True
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    created_at: datetime

    def model_post_init(self, __context: Any) -> None:
        if self.reminder_times is None and isinstance(self.reminder_times_json, list):
            self.reminder_times = self.reminder_times_json
        elif self.reminder_times_json is None and isinstance(self.reminder_times, list):
            self.reminder_times_json = self.reminder_times


class MedicationDoseLogCreate(BaseModel):
    schedule_id: Optional[str] = None
    prescription_item_id: str
    scheduled_dose_time: Optional[datetime] = None
    action: str = Field(..., description="TAKEN, MISSED, SKIPPED, DELAYED")
    taken_at: Optional[datetime] = None
    action_reason: Optional[str] = None


class MedicationDoseLogResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    prescription_item_id: str
    reminder_schedule_id: Optional[str] = None
    schedule_id: Optional[str] = None
    status: Optional[str] = None
    action: Optional[str] = None
    attribution_source: Optional[str] = None
    logged_by_role: Optional[str] = None
    logged_by_user_id: Optional[str] = None
    scheduled_for: Optional[datetime] = None
    scheduled_dose_time: Optional[datetime] = None
    taken_at: Optional[datetime] = None
    concern_note: Optional[str] = None
    action_reason: Optional[str] = None
    logged_at: datetime

    def model_post_init(self, __context: Any) -> None:
        if self.action is None:
            self.action = self.status
        if self.status is None:
            self.status = self.action
        if self.schedule_id is None:
            self.schedule_id = self.reminder_schedule_id
        if self.scheduled_dose_time is None:
            self.scheduled_dose_time = self.scheduled_for
        if self.action_reason is None:
            self.action_reason = self.concern_note


class MedicationAdherenceSummary(BaseModel):
    patient_id: str
    total_doses: int
    taken_doses: int
    missed_doses: int
    skipped_doses: int
    adherence_percentage: float


# =============================================================================
# 6. NOTIFICATION OUTBOX & DELIVERY ATTEMPT SCHEMAS
# =============================================================================

class NotificationEnqueueRequest(BaseModel):
    patient_id: Optional[str] = None
    channel: str = Field(..., description="SMS, EMAIL, PUSH, WHATSAPP")
    provider_name: str
    provider_account_id: str = "DEFAULT"
    provider_idempotency_key: str
    message_type: str = "NOTIFICATION"
    destination: str
    payload_json: Dict[str, Any]
    scheduled_at: Optional[datetime] = None
    patient_instruction_id: Optional[str] = None
    pending_result_followup_id: Optional[str] = None
    care_escalation_id: Optional[str] = None


class NotificationOutboxResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: Optional[str] = None
    channel: str
    provider_name: str
    provider_account_id: str
    provider_idempotency_key: str
    event_type: Optional[str] = None
    message_type: Optional[str] = None
    destination: Optional[str] = None
    status: str
    attempt_count: int
    max_attempts: int
    created_at: datetime
    delivered_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    payload_contains_phi: bool = False
    redacted_preview_text: Optional[str] = None

    def model_post_init(self, __context: Any) -> None:
        if self.message_type is None:
            self.message_type = self.event_type
        if self.sent_at is None:
            self.sent_at = self.delivered_at


class NotificationDeliveryAttemptResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    outbox_id: str
    provider_name: str
    provider_account_id: str
    attempt_no: int
    attempted_at: datetime
    outcome: Optional[str] = None
    status: Optional[str] = None
    provider_message_id: Optional[str] = None
    latency_ms: Optional[int] = None

    def model_post_init(self, __context: Any) -> None:
        if self.status is None:
            self.status = self.outcome


# =============================================================================
# 7. RECOVERY CHECK-INS & ESCALATION SCHEMAS
# =============================================================================

class RecoveryAssignmentCreate(BaseModel):
    template_id: str
    encounter_id: Optional[str] = None
    due_at: Optional[datetime] = None


class RecoveryAssignmentResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    template_id: str
    template_title: Optional[str] = None
    questions_json: Optional[Any] = None
    encounter_id: Optional[str] = None
    status: str
    created_at: datetime
    assigned_at: Optional[datetime] = None
    next_due_at: Optional[datetime] = None
    due_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    def model_post_init(self, __context: Any) -> None:
        if self.assigned_at is None:
            self.assigned_at = self.created_at
        if self.due_at is None:
            self.due_at = self.next_due_at


class RecoverySubmissionCreate(BaseModel):
    responses_json: Dict[str, Any]
    symptom_severity_score: float = Field(
        0.0,
        ge=0.0,
        le=10.0,
        description="Self-reported post-discharge symptom distress score (0.0-10.0 scale). Scores >= 8.0 represent an unvalidated internal escalation heuristic triggering ED triage review; this is not a clinically validated triage instrument."
    )
    free_text_notes: Optional[str] = None


class RecoverySubmissionResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    assignment_id: str
    triage_outcome: Optional[str] = None
    triage_level: Optional[str] = None
    emergency_triggered: Optional[bool] = None
    emergency_detected: Optional[bool] = None
    symptom_severity_score: Optional[float] = 0.0
    submitted_at: datetime

    def model_post_init(self, __context: Any) -> None:
        if self.triage_level is None:
            self.triage_level = self.triage_outcome
        if self.triage_outcome is None:
            self.triage_outcome = self.triage_level
        if self.emergency_detected is None:
            self.emergency_detected = self.emergency_triggered or False
        if self.emergency_triggered is None:
            self.emergency_triggered = self.emergency_detected or False


class CareEscalationResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    patient_instruction_id: Optional[str] = None
    understanding_check_id: Optional[str] = None
    pending_result_followup_id: Optional[str] = None
    linked_workflow_task_id: Optional[str] = None
    linked_service_ticket_id: Optional[str] = None
    escalation_type: str
    severity: str
    status: str
    reason_summary: str
    assigned_role: Optional[str] = None
    assigned_user_id: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    hospital_emergency_profile_id: Optional[str] = None


class CareEscalationAcknowledgeRequest(BaseModel):
    assigned_user_id: Optional[str] = None
    note: Optional[str] = None


class CareEscalationResolveRequest(BaseModel):
    resolution_note: str = Field(..., min_length=3, description="Mandatory clinical resolution rationale")
    outreach_log_id: Optional[str] = Field(None, description="Optional linked telephone outreach log ID")


class PatientContactOutreachCreate(BaseModel):
    patient_id: str = Field(..., description="ID of patient being contacted")
    care_escalation_id: Optional[str] = Field(None, description="Linked care escalation ID if resolving an escalation")
    outbox_id: Optional[str] = Field(None, description="Linked failed outbox notification ID if resolving DLQ item")
    channel: str = Field(default="PHONE", description="Outreach channel ('PHONE' or 'SUPERVISED_PORTAL')")
    recipient_type: str = Field(default="PATIENT", description="Recipient type ('PATIENT' or 'CAREGIVER')")
    recipient_user_id: Optional[str] = Field(None, description="Recipient user UUID; derived from patient if omitted")
    verification_method: str = Field(..., min_length=3, description="Identity verification method used during call")
    spoken_language: str = Field(default="en", description="Language used during outreach call")
    outcome: str = Field(
        ...,
        description=(
            "Outcome of the call. Must be one of: 'CONTACT_CONFIRMED_PHONE', 'CONTACT_CONFIRMED_SUPERVISED_PORTAL', "
            "'VOICEMAIL_LEFT_DOES_NOT_CLOSE', 'NO_ANSWER', 'CALL_FAILED', 'WRONG_NUMBER'"
        ),
    )
    summary_note: str = Field(..., min_length=5, description="Clinical summary notes from the outreach conversation")
    resolve_escalation: bool = Field(
        default=False,
        description="Whether to mark the linked escalation as RESOLVED. Only valid if outcome is CONTACT_CONFIRMED_*"
    )


class PatientContactOutreachResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    patient_id: str
    care_escalation_id: Optional[str] = None
    outbox_id: Optional[str] = None
    channel: str
    caller_user_id: str
    caller_role: str
    recipient_type: str
    recipient_user_id: str
    verification_method: str
    spoken_language: str
    outcome: str
    summary_note: str
    contacted_at: datetime
    created_at: datetime
    escalation_resolved: bool = False


class NotificationOutboxRetryRequest(BaseModel):
    reason: Optional[str] = Field(None, description="Reason for triggering DLQ retry")


class NotificationOutboxRetryResponse(BaseModel):
    id: str
    status: str
    attempt_count: int
    next_attempt_at: datetime
    message: str


class HospitalEmergencyProfileResponse(CareCompanionBaseResponse):
    id: str
    organization_id: str
    department_id: Optional[str] = None
    jurisdiction_code: Optional[str] = None
    primary_emergency_number: Optional[str] = None
    ambulance_dispatch_number: Optional[str] = None
    hospital_ed_hotline: Optional[str] = None
    er_routing_path: Optional[str] = None
    localized_emergency_banners_json: Dict[str, Any]
    emergency_trigger_keywords_json: Optional[Any] = None
    is_active: bool = False
    operating_mode: str = "CONFIGURED"
    updated_at: Optional[datetime] = None


class HospitalEmergencyProfileUpdate(BaseModel):
    jurisdiction_code: Optional[str] = None
    primary_emergency_number: Optional[str] = None
    ambulance_dispatch_number: Optional[str] = None
    hospital_ed_hotline: Optional[str] = None
    er_routing_path: Optional[str] = None
    localized_emergency_banners_json: Optional[Dict[str, Any]] = None
    emergency_trigger_keywords_json: Optional[List[str]] = None
    is_active: Optional[bool] = None


class InstructionRejectionRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=3, description="Reason for rejecting the instruction draft")


class TranslationRejectionRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=3, description="Reason for rejecting the translation draft")


class GovernanceDashboardCounts(BaseModel):
    draft_instructions: int = 0
    pending_approvals: int = 0
    active_instructions: int = 0
    superseded_instructions: int = 0
    rejected_instructions: int = 0
    pending_translations: int = 0
    failed_notifications: int = 0
    open_escalations: int = 0


class GovernanceDashboardResponse(BaseModel):
    counts: GovernanceDashboardCounts
    pending_approvals: List[PatientInstructionResponse] = Field(default_factory=list)
    pending_translations: List[InstructionTranslationResponse] = Field(default_factory=list)
    failed_notifications: List[NotificationOutboxResponse] = Field(default_factory=list)
    open_escalations: List[CareEscalationResponse] = Field(default_factory=list)

