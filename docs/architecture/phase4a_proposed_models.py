"""
Proposed Phase 4A SQLAlchemy 2.0 ORM Extensions & New Models (Review Reference Only).

STATUS: PHASE 4A.1 REVIEW ARTIFACT ONLY — DO NOT IMPORT INTO app/models/__init__.py
UNTIL PHASE 4A.1 SCHEMA DIFF IS APPROVED AND MIGRATION EXECUTION IS AUTHORIZED.
Keeping live backend/app/models/all_models.py untouched at Phase 3.1 prevents
`Base.metadata.create_all()` in app/main.py and tests/conftest.py from bypassing
Alembic migrations on `medivora_db` prior to sign-off.

Phase 4A.1 Corrected Edition:
- Matches `7c5d9e3f2a1b_phase4a_care_companion_schema.py` 1:1 (54 tables total:
  36 existing including `alembic_version` / 35 existing `all_models` tables + 18 new Phase 4 tables).
- Enforces composite tenant & patient isolation FKs (`(organization_id, ...)` and
  `(organization_id, patient_id, ...)`) across extended and new tables.
- Conservative discharge instruction backfill/default (`understanding_status` defaults
  to `'NOT_RECORDED'`; legacy `FALSE` -> `'NOT_CONFIRMED'`, `TRUE` -> `'ACKNOWLEDGED'`).
- Genuinely `DEFERRABLE INITIALLY DEFERRED` FK `fk_patient_instructions_latest_outbox`
  (`deferrable=True, initially="DEFERRED", use_alter=True`).
- Hardened `notification_outbox` & `notification_delivery_attempts` constraints
  (`UNIQUE(provider_name, channel, provider_idempotency_key)`, `UNIQUE(outbox_id, attempt_no)`,
  `attempt_no >= 1`, `attempt_count >= 0 AND max_attempts >= 1`, `patient_id IS NOT NULL`
  when patient-scoped FKs are populated).
- Exposes `build_combined_phase4a_review_metadata()` using isolated cloned `MetaData`
  (never mutating `app.models.all_models.Base.metadata`) so `alembic.autogenerate.compare_metadata`
  verifies zero ORM-to-migration schema drift.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import declarative_base

ProposedPhase4Base = declarative_base()


def generate_uuid() -> str:
    return str(uuid.uuid4())


# =============================================================================
# PART A: PROPOSED COMPOSITE PARENT KEYS & +16 ADDITIVE COLUMNS ON 4 TABLES
# (To be merged into backend/app/models/all_models.py ONLY in Phase 4A.2 after approval)
# =============================================================================
#
# Parent composite UNIQUE constraints to add to existing Phase 3.1 models:
# - Patient: UniqueConstraint("organization_id", "id", name="uq_patients_org_id")
# - Department: UniqueConstraint("organization_id", "id", name="uq_departments_org_id")
# - User: UniqueConstraint("organization_id", "id", name="uq_users_org_id")
# - Encounter: UniqueConstraint("organization_id", "patient_id", "id", name="uq_encounters_org_patient_id")
# - WorkflowTask: UniqueConstraint("organization_id", "patient_id", "id", name="uq_workflow_tasks_org_patient_id")
# - PatientServiceTicket: UniqueConstraint("organization_id", "patient_id", "id", name="uq_service_tickets_org_patient_id")
# - SafetySurveillanceAlert: UniqueConstraint("organization_id", "patient_id", "id", name="uq_safety_alerts_org_patient_id")
#
# 1. CaregiverAuthorization (+3 columns + composite keys/FKs):
#    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
#    granted_by_user_id = Column(String(36), nullable=True)
#    delegation_notes = Column(Text, nullable=True)
#    __table_args__ = (
#        UniqueConstraint("organization_id", "patient_id", "caregiver_user_id", "id", name="uq_caregiver_auth_org_patient_user_id"),
#        ForeignKeyConstraint(["organization_id", "patient_id"], ["patients.organization_id", "patients.id"], name="fk_caregiver_authorizations_org_patient"),
#        ForeignKeyConstraint(["organization_id", "caregiver_user_id"], ["users.organization_id", "users.id"], name="fk_caregiver_authorizations_org_caregiver_user"),
#        ForeignKeyConstraint(["organization_id", "granted_by_user_id"], ["users.organization_id", "users.id"], name="fk_caregiver_authorizations_org_granted_by_user"),
#    )
#
# 2. PatientConsentRecord (+4 columns + composite FKs, Strictly Append-Only via DB trigger):
#    effective_seq = Column(BigInteger, nullable=False)
#    event_action = Column(String(20), nullable=False)
#    created_by_user_id = Column(String(36), nullable=True)
#    revocation_reason = Column(String(255), nullable=True)
#    __table_args__ = (
#        CheckConstraint("event_action IN ('GRANT', 'REVOKE')", name="ck_patient_consent_records_event_action"),
#        UniqueConstraint("organization_id", "patient_id", "consent_type", "effective_seq", name="uq_patient_consent_org_patient_type_seq"),
#        ForeignKeyConstraint(["organization_id", "patient_id"], ["patients.organization_id", "patients.id"], name="fk_patient_consent_records_org_patient"),
#        ForeignKeyConstraint(["organization_id", "created_by_user_id"], ["users.organization_id", "users.id"], name="fk_patient_consent_records_org_created_by_user"),
#        Index("ix_patient_consent_derivation", "organization_id", "patient_id", "consent_type", text("effective_seq DESC")),
#    )
#
# 3. PendingResultFollowUp (+8 columns + composite keys/FKs + CHECK):
#    clinical_review_status = Column(String(50), nullable=False, server_default="PENDING_RESULT", index=True)
#    reviewed_by_user_id = Column(String(36), nullable=True)
#    reviewed_at = Column(DateTime(timezone=True), nullable=True)
#    clinical_disposition_status = Column(String(50), nullable=False, server_default="PENDING_DISPOSITION")
#    disposition_by_user_id = Column(String(36), nullable=True)
#    disposition_at = Column(DateTime(timezone=True), nullable=True)
#    communication_status = Column(String(50), nullable=False, server_default="NOT_INITIATED", index=True)
#    patient_understanding_state = Column(String(50), nullable=False, server_default="NOT_APPLICABLE")
#    __table_args__ = (
#        UniqueConstraint("organization_id", "patient_id", "id", name="uq_pending_followups_org_patient_id"),
#        ForeignKeyConstraint(["organization_id", "patient_id"], ["patients.organization_id", "patients.id"], name="fk_pending_result_follow_ups_org_patient"),
#        ForeignKeyConstraint(["organization_id", "reviewed_by_user_id"], ["users.organization_id", "users.id"], name="fk_pending_result_follow_ups_org_reviewed_by"),
#        ForeignKeyConstraint(["organization_id", "disposition_by_user_id"], ["users.organization_id", "users.id"], name="fk_pending_result_follow_ups_org_disposition_by"),
#        CheckConstraint(
#            "patient_understanding_state IN ('NOT_APPLICABLE', 'NOT_RECORDED', 'NOT_CONFIRMED', 'DELIVERED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
#            name="ck_pending_followups_understanding_state",
#        ),
#    )
#
# 4. PatientDischargeInstruction (+1 column + composite key/FK + CHECK):
#    understanding_status = Column(String(50), nullable=False, server_default="NOT_RECORDED")
#    __table_args__ = (
#        UniqueConstraint("organization_id", "patient_id", "id", name="uq_discharge_instructions_org_patient_id"),
#        ForeignKeyConstraint(["organization_id", "patient_id"], ["patients.organization_id", "patients.id"], name="fk_discharge_instructions_org_patient"),
#        CheckConstraint(
#            "understanding_status IN ('NOT_RECORDED', 'NOT_CONFIRMED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
#            name="ck_patient_discharge_instructions_understanding_status",
#        ),
#    )
#
# PostgreSQL Trigger Enforcement (installed by 7c5d9e3f2a1b_phase4a_care_companion_schema.py):
# - trg_patient_consent_records_append_only -> prevent_patient_consent_mutation()
# - trg_patient_instruction_items_rx_integrity -> enforce_prescription_item_tenant_patient()
# - trg_med_reminder_schedules_rx_integrity -> enforce_prescription_item_tenant_patient()
# - trg_med_dose_logs_rx_integrity -> enforce_prescription_item_tenant_patient()


# =============================================================================
# PART B: 18 NEW PHASE 4 TABLES (ALL TIMESTAMPS DateTime(timezone=True))
# =============================================================================


class HospitalEmergencyProfile(ProposedPhase4Base):
    __tablename__ = "hospital_emergency_profiles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    department_id = Column(String(36), nullable=True)
    jurisdiction_code = Column(String(30), nullable=False)
    primary_emergency_number = Column(String(30), nullable=False)
    ambulance_dispatch_number = Column(String(30), nullable=True)
    hospital_ed_hotline = Column(String(30), nullable=True)
    er_routing_path = Column(String(255), nullable=False)
    localized_emergency_banners_json = Column(JSON, nullable=False)
    emergency_trigger_keywords_json = Column(JSON, nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    updated_by_user_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_emergency_profiles_org"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_emergency_profiles_org_dept",
        ),
        ForeignKeyConstraint(
            ["organization_id", "updated_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_emergency_profiles_org_updated_by",
        ),
        UniqueConstraint("organization_id", "id", name="uq_emergency_profiles_org_id"),
        Index("ix_hospital_emergency_profiles_organization_id", "organization_id"),
        Index("ix_hospital_emergency_profiles_department_id", "department_id"),
        Index(
            "uq_emergency_profile_active_org",
            "organization_id",
            unique=True,
            postgresql_where=text("department_id IS NULL AND is_active IS TRUE"),
        ),
        Index(
            "uq_emergency_profile_active_dept",
            "organization_id",
            "department_id",
            unique=True,
            postgresql_where=text("department_id IS NOT NULL AND is_active IS TRUE"),
        ),
    )


class ClinicalGovernancePolicy(ProposedPhase4Base):
    __tablename__ = "clinical_governance_policies"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    policy_code = Column(String(100), nullable=False)
    nurse_allowed_categories_json = Column(JSON, nullable=False)
    wound_care_requires_competency = Column(Boolean, nullable=False, server_default=text("true"))
    nurse_competency_user_ids_json = Column(JSON, nullable=False)
    urgent_sla_minutes = Column(Integer, nullable=False, server_default="15")
    moderate_sla_hours = Column(Integer, nullable=False, server_default="4")
    routine_sla_hours = Column(Integer, nullable=False, server_default="24")
    is_synthetic_demo = Column(Boolean, nullable=False, server_default=text("true"))
    clinical_board_approved_by = Column(String(36), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_governance_policies_org"),
        ForeignKeyConstraint(
            ["organization_id", "clinical_board_approved_by"],
            ["users.organization_id", "users.id"],
            name="fk_governance_policies_org_approved_by",
        ),
        UniqueConstraint("organization_id", "id", name="uq_clinical_governance_org_id"),
        UniqueConstraint("organization_id", "policy_code", name="uq_clinical_governance_org_policy_code"),
        Index("ix_clinical_governance_policies_organization_id", "organization_id"),
    )


class PatientInstruction(ProposedPhase4Base):
    """Canonical insert-before-link order: insert PatientInstruction (latest_notification_outbox_id=None)
    -> insert NotificationOutbox -> update PatientInstruction.latest_notification_outbox_id.
    `fk_patient_instructions_latest_outbox` is DEFERRABLE INITIALLY DEFERRED so transaction-scoped
    circular flushes still validate tenant + patient ownership at COMMIT."""

    __tablename__ = "patient_instructions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    encounter_id = Column(String(36), nullable=True)
    legacy_discharge_instruction_id = Column(String(36), nullable=True)
    instruction_series_id = Column(String(36), nullable=False)
    version_number = Column(Integer, nullable=False)
    previous_version_id = Column(String(36), nullable=True)
    instruction_scope = Column(String(50), nullable=False)
    template_category = Column(String(100), nullable=False)
    clinical_content_classification = Column(String(100), nullable=False)
    status = Column(String(30), nullable=False, server_default="DRAFT")
    applicable_domains_json = Column(JSON, nullable=False)
    emergency_profile_id = Column(String(36), nullable=True)
    responsible_department_id = Column(String(36), nullable=True)
    author_user_id = Column(String(36), nullable=False)
    approved_by_user_id = Column(String(36), nullable=True)
    approved_by_role = Column(String(50), nullable=True)
    condition_summary_plain = Column(Text, nullable=False)
    follow_up_summary = Column(Text, nullable=False)
    warning_signs_json = Column(JSON, nullable=False)
    source_content_hash = Column(String(64), nullable=False)
    revision_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    effective_at = Column(DateTime(timezone=True), nullable=True)
    superseded_at = Column(DateTime(timezone=True), nullable=True)
    latest_notification_outbox_id = Column(String(36), nullable=True)

    __table_args__ = (
        CheckConstraint("version_number >= 1", name="ck_patient_instructions_version_positive"),
        CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'SUPERSEDED')", name="ck_patient_instructions_status"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_patient_instructions_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_instructions_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_patient_instructions_org_patient_enc",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "legacy_discharge_instruction_id"],
            [
                "patient_discharge_instructions.organization_id",
                "patient_discharge_instructions.patient_id",
                "patient_discharge_instructions.id",
            ],
            name="fk_patient_instructions_org_patient_legacy",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "previous_version_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_patient_instructions_org_patient_prev",
        ),
        ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_patient_instructions_org_emergency",
        ),
        ForeignKeyConstraint(
            ["organization_id", "responsible_department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_patient_instructions_org_dept",
        ),
        ForeignKeyConstraint(
            ["organization_id", "author_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_instructions_org_author",
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_instructions_org_approver",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "latest_notification_outbox_id"],
            ["notification_outbox.organization_id", "notification_outbox.patient_id", "notification_outbox.id"],
            name="fk_patient_instructions_latest_outbox",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        UniqueConstraint("legacy_discharge_instruction_id", name="uq_patient_instructions_legacy_bridge"),
        UniqueConstraint(
            "organization_id",
            "instruction_series_id",
            "version_number",
            name="uq_patient_instructions_org_series_version",
        ),
        UniqueConstraint("organization_id", "id", name="uq_patient_instructions_org_id"),
        UniqueConstraint("organization_id", "id", "version_number", name="uq_patient_instructions_org_id_ver"),
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_patient_instructions_org_patient_id"),
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "id",
            "version_number",
            name="uq_patient_instructions_org_patient_id_ver",
        ),
        Index("ix_patient_instructions_organization_id", "organization_id"),
        Index("ix_patient_instructions_patient_id", "patient_id"),
        Index("ix_patient_instructions_series_id", "instruction_series_id"),
        Index("ix_patient_instructions_status", "status"),
        Index(
            "uq_patient_instructions_active_series",
            "organization_id",
            "instruction_series_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )


class PatientInstructionItem(ProposedPhase4Base):
    __tablename__ = "patient_instruction_items"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_instruction_id = Column(String(36), nullable=False)
    item_type = Column(String(50), nullable=False)
    display_order = Column(Integer, nullable=False, server_default="1")
    title = Column(String(200), nullable=False)
    plain_language_text = Column(Text, nullable=False)
    timing_instruction = Column(String(200), nullable=True)
    prescription_item_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_instruction_items_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.id"],
            name="fk_instruction_items_org_instruction",
        ),
        ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_instruction_items_rx_item"),
        Index("ix_patient_instruction_items_organization_id", "organization_id"),
        Index("ix_patient_instruction_items_instruction_id", "patient_instruction_id"),
    )


class InstructionTranslation(ProposedPhase4Base):
    __tablename__ = "instruction_translations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_instruction_id = Column(String(36), nullable=False)
    authored_by_user_id = Column(String(36), nullable=False)
    template_classification_status = Column(String(64), nullable=False)
    target_language = Column(String(10), nullable=False)
    instruction_version_number = Column(Integer, nullable=False)
    source_content_hash = Column(String(64), nullable=False)
    translated_title = Column(String(255), nullable=False)
    translated_summary = Column(Text, nullable=False)
    translated_items_json = Column(JSON, nullable=False)
    translated_content_hash = Column(String(64), nullable=False)
    clinically_approved_by_user_id = Column(String(36), nullable=True)
    clinically_approved_role = Column(String(50), nullable=True)
    clinically_approved_at = Column(DateTime(timezone=True), nullable=True)
    dual_meaning_review_confirmed = Column(Boolean, nullable=False, server_default=text("false"))
    reviewer_language_attestation = Column(Text, nullable=True)
    governance_policy_id = Column(String(36), nullable=True)
    governance_policy_ref = Column(String(100), nullable=True)
    content_validation_passed = Column(Boolean, nullable=False, server_default=text("false"))
    preserved_tokens_json = Column(JSON, nullable=False)
    review_status = Column(String(40), nullable=False, server_default="DRAFT")
    published_by_user_id = Column(String(36), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint(
            "clinically_approved_by_user_id IS NULL OR clinically_approved_by_user_id <> authored_by_user_id",
            name="ck_instruction_translations_author_neq_approver",
        ),
        CheckConstraint(
            "target_language IN ('en', 'hi', 'te', 'ta', 'kn', 'mr', 'bn')",
            name="ck_instruction_translations_target_language",
        ),
        CheckConstraint(
            "review_status IN ('DRAFT', 'PENDING_REVIEW', 'CLINICALLY_REVIEWED', 'PUBLISHED', 'NEEDS_RE_REVIEW', 'REJECTED')",
            name="ck_instruction_translations_review_status",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_instruction_translations_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_instruction_id", "instruction_version_number"],
            [
                "patient_instructions.organization_id",
                "patient_instructions.id",
                "patient_instructions.version_number",
            ],
            name="fk_instruction_translations_org_instr_ver",
        ),
        ForeignKeyConstraint(
            ["organization_id", "governance_policy_id"],
            ["clinical_governance_policies.organization_id", "clinical_governance_policies.id"],
            name="fk_instruction_translations_org_policy",
        ),
        ForeignKeyConstraint(
            ["organization_id", "authored_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_author",
        ),
        ForeignKeyConstraint(
            ["organization_id", "clinically_approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_approver",
        ),
        ForeignKeyConstraint(
            ["organization_id", "published_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_publisher",
        ),
        UniqueConstraint(
            "patient_instruction_id",
            "target_language",
            "instruction_version_number",
            name="uq_instruction_translations_instr_lang_ver",
        ),
        Index("ix_instruction_translations_organization_id", "organization_id"),
        Index("ix_instruction_translations_review_status", "review_status"),
    )


class PatientUnderstandingCheck(ProposedPhase4Base):
    __tablename__ = "patient_understanding_checks"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    patient_instruction_id = Column(String(36), nullable=False)
    instruction_version_number = Column(Integer, nullable=False)
    actor_user_id = Column(String(36), nullable=False)
    actor_role = Column(String(50), nullable=False)
    overall_status = Column(String(50), nullable=False)
    domain_applicability_json = Column(JSON, nullable=False)
    domain_responses_json = Column(JSON, nullable=False)
    comprehension_mode = Column(String(50), nullable=True)
    receipt_acknowledged = Column(Boolean, nullable=False, server_default=text("false"))
    receipt_acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    viewed_at = Column(DateTime(timezone=True), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    question_text = Column(Text, nullable=True)
    teach_back_response_text = Column(Text, nullable=True)
    teach_back_by_user_id = Column(String(36), nullable=True)
    teach_back_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint(
            "overall_status IN ('VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_patient_understanding_overall_status",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_understanding_checks_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_understanding_checks_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id", "instruction_version_number"],
            [
                "patient_instructions.organization_id",
                "patient_instructions.patient_id",
                "patient_instructions.id",
                "patient_instructions.version_number",
            ],
            name="fk_understanding_checks_org_patient_instr_ver",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_understanding_checks_org_actor",
        ),
        ForeignKeyConstraint(
            ["organization_id", "teach_back_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_understanding_checks_org_teach_back",
        ),
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_understanding_checks_org_patient_id"),
        Index("ix_patient_understanding_checks_organization_id", "organization_id"),
        Index("ix_patient_understanding_checks_patient_id", "patient_id"),
        Index("ix_patient_understanding_checks_instruction_id", "patient_instruction_id"),
    )


class CareEscalation(ProposedPhase4Base):
    __tablename__ = "care_escalations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    patient_instruction_id = Column(String(36), nullable=True)
    understanding_check_id = Column(String(36), nullable=True)
    pending_result_followup_id = Column(String(36), nullable=True)
    linked_workflow_task_id = Column(String(36), nullable=True)
    linked_service_ticket_id = Column(String(36), nullable=True)
    escalation_type = Column(String(80), nullable=False)
    severity = Column(String(20), nullable=False)
    status = Column(String(30), nullable=False, server_default="OPEN")
    reason_summary = Column(Text, nullable=False)
    assigned_role = Column(String(50), nullable=True)
    assigned_user_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_care_escalations_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_care_escalations_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_care_escalations_org_patient_instr",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "understanding_check_id"],
            [
                "patient_understanding_checks.organization_id",
                "patient_understanding_checks.patient_id",
                "patient_understanding_checks.id",
            ],
            name="fk_care_escalations_org_patient_check",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_care_escalations_org_patient_followup",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "linked_workflow_task_id"],
            ["workflow_tasks.organization_id", "workflow_tasks.patient_id", "workflow_tasks.id"],
            name="fk_care_escalations_org_patient_task",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "linked_service_ticket_id"],
            [
                "patient_service_tickets.organization_id",
                "patient_service_tickets.patient_id",
                "patient_service_tickets.id",
            ],
            name="fk_care_escalations_org_patient_ticket",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_care_escalations_org_assigned_user",
        ),
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_care_escalations_org_patient_id"),
        Index("ix_care_escalations_organization_id", "organization_id"),
        Index("ix_care_escalations_patient_id", "patient_id"),
        Index("ix_care_escalations_status", "status"),
    )


class CareCompanionInteraction(ProposedPhase4Base):
    __tablename__ = "care_companion_interactions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    actor_user_id = Column(String(36), nullable=False)
    actor_role = Column(String(50), nullable=False)
    language_code = Column(String(10), nullable=False, server_default="en")
    query_text = Column(Text, nullable=False)
    response_text = Column(Text, nullable=False)
    source_category = Column(String(50), nullable=False)
    patient_instruction_id = Column(String(36), nullable=True)
    emergency_intercepted = Column(Boolean, nullable=False, server_default=text("false"))
    emergency_profile_id = Column(String(36), nullable=True)
    safety_alert_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_companion_interactions_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_companion_interactions_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_companion_interactions_org_actor",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_companion_interactions_org_patient_instr",
        ),
        ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_companion_interactions_org_emergency",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "safety_alert_id"],
            [
                "safety_surveillance_alerts.organization_id",
                "safety_surveillance_alerts.patient_id",
                "safety_surveillance_alerts.id",
            ],
            name="fk_companion_interactions_org_patient_alert",
        ),
        Index("ix_care_companion_interactions_organization_id", "organization_id"),
        Index("ix_care_companion_interactions_patient_id", "patient_id"),
        Index("ix_care_companion_interactions_created_at", "created_at"),
    )


class PatientCommunicationPreference(ProposedPhase4Base):
    __tablename__ = "patient_communication_preferences"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    preferred_language = Column(String(10), nullable=False, server_default="en")
    sms_enabled = Column(Boolean, nullable=False, server_default=text("false"))
    email_enabled = Column(Boolean, nullable=False, server_default=text("false"))
    push_enabled = Column(Boolean, nullable=False, server_default=text("false"))
    in_app_enabled = Column(Boolean, nullable=False, server_default=text("true"))
    quiet_hours_start = Column(String(5), nullable=True)
    quiet_hours_end = Column(String(5), nullable=True)
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    updated_by_user_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_patient_comm_prefs_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_comm_prefs_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "updated_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_comm_prefs_org_updated_by",
        ),
        UniqueConstraint("patient_id", name="uq_patient_comm_prefs_patient_id"),
        Index("ix_patient_comm_prefs_organization_id", "organization_id"),
    )


class NotificationOutbox(ProposedPhase4Base):
    """Transactional at-least-once notification outbox with zero-PHI guarantee
    and composite tenant/patient FK enforcement."""

    __tablename__ = "notification_outbox"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=True)
    pending_result_followup_id = Column(String(36), nullable=True)
    patient_instruction_id = Column(String(36), nullable=True)
    care_escalation_id = Column(String(36), nullable=True)
    idempotency_key = Column(String(128), nullable=False)
    provider_idempotency_key = Column(String(128), nullable=False)
    event_type = Column(String(80), nullable=False)
    source_entity_type = Column(String(80), nullable=False)
    source_entity_id = Column(String(36), nullable=False)
    channel = Column(String(30), nullable=False)
    provider_name = Column(String(64), nullable=False)
    provider_account_id = Column(String(64), nullable=False, server_default="DEFAULT")
    recipient_user_id = Column(String(36), nullable=False)
    deep_link_ref = Column(String(255), nullable=False)
    status = Column(String(50), nullable=False, server_default="QUEUED")
    subtask_status = Column(String(40), nullable=False, server_default="OPEN")
    claimed_by_worker_id = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, nullable=False, server_default="0")
    max_attempts = Column(Integer, nullable=False, server_default="5")
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    provider_message_id = Column(String(128), nullable=True)
    duplicate_risk_acknowledged = Column(Boolean, nullable=False, server_default=text("false"))
    redacted_preview_text = Column(String(255), nullable=False)
    payload_contains_phi = Column(Boolean, nullable=False, server_default=text("false"))
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    retention_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint("payload_contains_phi IS FALSE", name="ck_notification_outbox_zero_phi"),
        CheckConstraint(
            "(pending_result_followup_id IS NULL AND patient_instruction_id IS NULL AND care_escalation_id IS NULL) OR patient_id IS NOT NULL",
            name="ck_notification_outbox_patient_required_for_links",
        ),
        CheckConstraint("attempt_count >= 0 AND max_attempts >= 1", name="ck_notification_outbox_attempt_bounds"),
        CheckConstraint(
            "status IN ('QUEUED', 'CLAIMED', 'UNCERTAIN_RECONCILIATION_REQUIRED', 'SENT_UNCONFIRMED', 'DELIVERED', 'FAILED_RETRYABLE', 'DEAD_LETTER', 'OPTED_OUT_BLOCKED')",
            name="ck_notification_outbox_status",
        ),
        CheckConstraint(
            "subtask_status IN ('OPEN', 'DELIVERY_COMPLETED', 'MANUAL_OUTREACH_COMPLETED')",
            name="ck_notification_outbox_subtask_status",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_notification_outbox_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_notification_outbox_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_notification_outbox_org_patient_followup",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_notification_outbox_org_patient_instr",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_notification_outbox_org_patient_escalation",
        ),
        ForeignKeyConstraint(
            ["organization_id", "recipient_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_notification_outbox_org_recipient",
        ),
        UniqueConstraint("idempotency_key", name="uq_notification_outbox_idempotency_key"),
        UniqueConstraint(
            "organization_id",
            "provider_name",
            "provider_account_id",
            "channel",
            "provider_idempotency_key",
            name="uq_notification_outbox_org_provider_account_channel_idem_key",
        ),
        UniqueConstraint("organization_id", "id", name="uq_notification_outbox_org_id"),
        UniqueConstraint(
            "organization_id",
            "id",
            "provider_name",
            "provider_account_id",
            name="uq_notification_outbox_org_id_provider_account",
        ),
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_notification_outbox_org_patient_id"),
        Index("ix_notification_outbox_organization_id", "organization_id"),
        Index("ix_notification_outbox_claim_poll", "status", "next_attempt_at", "lease_expires_at"),
        Index("ix_notification_outbox_provider_message_id", "provider_message_id"),
    )


class NotificationDeliveryAttempt(ProposedPhase4Base):
    __tablename__ = "notification_delivery_attempts"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    outbox_id = Column(String(36), nullable=False)
    attempt_no = Column(Integer, nullable=False)
    provider_name = Column(String(64), nullable=False)
    provider_account_id = Column(String(64), nullable=False, server_default="DEFAULT")
    provider_message_id = Column(String(128), nullable=True)
    provider_webhook_event_id = Column(String(128), nullable=True)
    http_status = Column(Integer, nullable=True)
    reconciliation_checked = Column(Boolean, nullable=False, server_default=text("false"))
    reconciliation_outcome = Column(String(64), nullable=True)
    outcome = Column(String(64), nullable=False)
    error_code = Column(String(64), nullable=True)
    redacted_response_meta = Column(JSON, nullable=True)
    attempted_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    retention_purge_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("attempt_no >= 1", name="ck_delivery_attempts_attempt_positive"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_delivery_attempts_org"),
        ForeignKeyConstraint(
            ["organization_id", "outbox_id", "provider_name", "provider_account_id"],
            [
                "notification_outbox.organization_id",
                "notification_outbox.id",
                "notification_outbox.provider_name",
                "notification_outbox.provider_account_id",
            ],
            name="fk_delivery_attempts_org_outbox_provider_account",
        ),
        UniqueConstraint("outbox_id", "attempt_no", name="uq_notification_delivery_attempts_outbox_attempt"),
        UniqueConstraint(
            "organization_id",
            "provider_name",
            "provider_account_id",
            "provider_webhook_event_id",
            name="uq_delivery_attempts_org_provider_account_webhook",
        ),
        Index("ix_notification_delivery_attempts_outbox_id", "outbox_id"),
        Index("ix_notification_delivery_attempts_organization_id", "organization_id"),
    )


class PatientContactOutreachLog(ProposedPhase4Base):
    __tablename__ = "patient_contact_outreach_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    pending_result_followup_id = Column(String(36), nullable=True)
    outbox_id = Column(String(36), nullable=True)
    care_escalation_id = Column(String(36), nullable=True)
    channel = Column(String(30), nullable=False)
    caller_user_id = Column(String(36), nullable=False)
    caller_role = Column(String(50), nullable=False)
    recipient_type = Column(String(20), nullable=False)
    recipient_user_id = Column(String(36), nullable=False)
    verification_method = Column(String(100), nullable=False)
    spoken_language = Column(String(10), nullable=False, server_default="en")
    outcome = Column(String(60), nullable=False)
    summary_note = Column(Text, nullable=False)
    contacted_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint("channel IN ('PHONE', 'SUPERVISED_PORTAL')", name="ck_outreach_logs_channel"),
        CheckConstraint("recipient_type IN ('PATIENT', 'CAREGIVER')", name="ck_outreach_logs_recipient_type"),
        CheckConstraint(
            "outcome IN ('CONTACT_CONFIRMED_PHONE', 'CONTACT_CONFIRMED_SUPERVISED_PORTAL', 'VOICEMAIL_LEFT_DOES_NOT_CLOSE', 'NO_ANSWER', 'CALL_FAILED', 'WRONG_NUMBER')",
            name="ck_outreach_logs_outcome",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_outreach_logs_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_outreach_logs_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_outreach_logs_org_patient_followup",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "outbox_id"],
            ["notification_outbox.organization_id", "notification_outbox.patient_id", "notification_outbox.id"],
            name="fk_outreach_logs_org_patient_outbox",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_outreach_logs_org_patient_escalation",
        ),
        ForeignKeyConstraint(
            ["organization_id", "caller_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_outreach_logs_org_caller",
        ),
        ForeignKeyConstraint(
            ["organization_id", "recipient_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_outreach_logs_org_recipient",
        ),
        Index("ix_outreach_logs_organization_id", "organization_id"),
        Index("ix_outreach_logs_patient_id", "patient_id"),
        Index("ix_outreach_logs_followup_id", "pending_result_followup_id"),
    )


class CaregiverActivityRecord(ProposedPhase4Base):
    __tablename__ = "caregiver_activity_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    caregiver_authorization_id = Column(String(36), nullable=False)
    caregiver_user_id = Column(String(36), nullable=False)
    activity_type = Column(String(50), nullable=False)
    target_entity_type = Column(String(100), nullable=False)
    target_entity_id = Column(String(36), nullable=False)
    permission_scope_used = Column(String(50), nullable=False)
    details_json = Column(JSON, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_caregiver_activity_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_caregiver_activity_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "caregiver_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_activity_org_user",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "caregiver_user_id", "caregiver_authorization_id"],
            [
                "caregiver_authorizations.organization_id",
                "caregiver_authorizations.patient_id",
                "caregiver_authorizations.caregiver_user_id",
                "caregiver_authorizations.id",
            ],
            name="fk_caregiver_activity_org_patient_user_auth",
        ),
        Index("ix_caregiver_activity_records_organization_id", "organization_id"),
        Index("ix_caregiver_activity_records_patient_id", "patient_id"),
    )


class MedicationReminderSchedule(ProposedPhase4Base):
    __tablename__ = "medication_reminder_schedules"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    prescription_item_id = Column(String(36), nullable=False)
    owner_user_id = Column(String(36), nullable=False)
    reminder_times_json = Column(JSON, nullable=False)
    timezone_iana = Column(String(64), nullable=False, server_default="UTC")
    preferred_channel = Column(String(30), nullable=False, server_default="IN_APP")
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_med_reminders_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_med_reminders_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "owner_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_med_reminders_org_owner",
        ),
        ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_med_reminders_rx_item"),
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "prescription_item_id",
            "id",
            name="uq_med_reminder_schedules_org_patient_rx_id",
        ),
        Index("ix_med_reminder_schedules_organization_id", "organization_id"),
        Index("ix_med_reminder_schedules_patient_id", "patient_id"),
        Index("ix_med_reminder_schedules_rx_item_id", "prescription_item_id"),
    )


class MedicationDoseLog(ProposedPhase4Base):
    __tablename__ = "medication_dose_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    prescription_item_id = Column(String(36), nullable=False)
    reminder_schedule_id = Column(String(36), nullable=True)
    logged_by_user_id = Column(String(36), nullable=False)
    logged_by_role = Column(String(50), nullable=False)
    attribution_source = Column(String(30), nullable=False)
    status = Column(String(40), nullable=False)
    concern_note = Column(Text, nullable=True)
    care_escalation_id = Column(String(36), nullable=True)
    scheduled_for = Column(DateTime(timezone=True), nullable=True)
    logged_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint(
            "attribution_source IN ('PATIENT_CONFIRMED', 'CAREGIVER_REPORTED')",
            name="ck_medication_dose_logs_attribution",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_med_dose_logs_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_med_dose_logs_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "logged_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_med_dose_logs_org_logged_by",
        ),
        ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_med_dose_logs_rx_item"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "prescription_item_id", "reminder_schedule_id"],
            [
                "medication_reminder_schedules.organization_id",
                "medication_reminder_schedules.patient_id",
                "medication_reminder_schedules.prescription_item_id",
                "medication_reminder_schedules.id",
            ],
            name="fk_med_dose_logs_org_patient_rx_schedule",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_med_dose_logs_org_patient_escalation",
        ),
        Index("ix_medication_dose_logs_organization_id", "organization_id"),
        Index("ix_medication_dose_logs_patient_id", "patient_id"),
        Index("ix_medication_dose_logs_logged_at", "logged_at"),
    )


class RecoveryQuestionnaireTemplate(ProposedPhase4Base):
    __tablename__ = "recovery_questionnaire_templates"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    department_id = Column(String(36), nullable=True)
    template_code = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    specialty = Column(String(100), nullable=False)
    questions_json = Column(JSON, nullable=False)
    escalations_config_json = Column(JSON, nullable=False)
    is_synthetic_demo = Column(Boolean, nullable=False, server_default=text("true"))
    approval_status = Column(String(50), nullable=False, server_default="SYNTHETIC_DEMO_DEFAULT")
    approved_by_user_id = Column(String(36), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_templates_org"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_recovery_templates_org_dept",
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_templates_org_approver",
        ),
        UniqueConstraint("organization_id", "id", name="uq_recovery_template_org_id"),
        UniqueConstraint("organization_id", "template_code", name="uq_recovery_template_org_code"),
        Index("ix_recovery_templates_organization_id", "organization_id"),
    )


class RecoveryCheckinAssignment(ProposedPhase4Base):
    __tablename__ = "recovery_checkin_assignments"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    encounter_id = Column(String(36), nullable=True)
    template_id = Column(String(36), nullable=False)
    assigned_by_user_id = Column(String(36), nullable=False)
    status = Column(String(30), nullable=False, server_default="ACTIVE")
    cadence_hours = Column(Integer, nullable=False, server_default="24")
    next_due_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_assignments_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_recovery_assignments_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_recovery_assignments_org_patient_enc",
        ),
        ForeignKeyConstraint(
            ["organization_id", "template_id"],
            ["recovery_questionnaire_templates.organization_id", "recovery_questionnaire_templates.id"],
            name="fk_recovery_assignments_org_template",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_assignments_org_assigned_by",
        ),
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_recovery_assignments_org_patient_id"),
        Index("ix_recovery_assignments_organization_id", "organization_id"),
        Index("ix_recovery_assignments_patient_id", "patient_id"),
    )


class RecoveryCheckinSubmission(ProposedPhase4Base):
    __tablename__ = "recovery_checkin_submissions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    assignment_id = Column(String(36), nullable=False)
    submitted_by_user_id = Column(String(36), nullable=False)
    submitted_by_role = Column(String(50), nullable=False)
    attribution_source = Column(String(30), nullable=False)
    answers_json = Column(JSON, nullable=False)
    triage_outcome = Column(String(60), nullable=False)
    emergency_triggered = Column(Boolean, nullable=False, server_default=text("false"))
    emergency_profile_id = Column(String(36), nullable=True)
    emergency_config_status = Column(String(50), nullable=True)
    safety_alert_id = Column(String(36), nullable=True)
    care_escalation_id = Column(String(36), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint(
            "attribution_source IN ('PATIENT_CONFIRMED', 'CAREGIVER_REPORTED')",
            name="ck_recovery_submissions_attribution",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_submissions_org"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_recovery_submissions_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "assignment_id"],
            [
                "recovery_checkin_assignments.organization_id",
                "recovery_checkin_assignments.patient_id",
                "recovery_checkin_assignments.id",
            ],
            name="fk_recovery_submissions_org_patient_assignment",
        ),
        ForeignKeyConstraint(
            ["organization_id", "submitted_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_submissions_org_submitted_by",
        ),
        ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_recovery_submissions_org_emergency",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "safety_alert_id"],
            [
                "safety_surveillance_alerts.organization_id",
                "safety_surveillance_alerts.patient_id",
                "safety_surveillance_alerts.id",
            ],
            name="fk_recovery_submissions_org_patient_alert",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_recovery_submissions_org_patient_escalation",
        ),
        Index("ix_recovery_submissions_organization_id", "organization_id"),
        Index("ix_recovery_submissions_patient_id", "patient_id"),
        Index("ix_recovery_submissions_submitted_at", "submitted_at"),
    )


def build_combined_phase4a_review_metadata(base_metadata: MetaData | None = None) -> MetaData:
    """Construct an isolated 54-table MetaData combining Phase 3.1 base models,
    Part A parent keys/+16 columns/constraints, and all 18 Part B proposed models
    WITHOUT mutating `app.models.all_models.Base.metadata`.

    Used by Phase 4A.1 verification scripts to prove 0-diff parity via
    `alembic.autogenerate.compare_metadata`.
    """
    if base_metadata is None:
        from app.models.all_models import Base as LivePhase3Base

        base_metadata = LivePhase3Base.metadata

    if "hospital_emergency_profiles" in base_metadata.tables:
        return base_metadata

    combined = MetaData()
    for table in base_metadata.tables.values():
        table.to_metadata(combined)

    # Part A.0 parent composite UNIQUE keys
    combined.tables["patients"].append_constraint(
        UniqueConstraint("organization_id", "id", name="uq_patients_org_id")
    )
    combined.tables["departments"].append_constraint(
        UniqueConstraint("organization_id", "id", name="uq_departments_org_id")
    )
    combined.tables["users"].append_constraint(
        UniqueConstraint("organization_id", "id", name="uq_users_org_id")
    )
    combined.tables["encounters"].append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_encounters_org_patient_id")
    )
    combined.tables["lab_orders"].append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_lab_orders_org_patient_id")
    )
    combined.tables["workflow_tasks"].append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_workflow_tasks_org_patient_id")
    )
    combined.tables["patient_service_tickets"].append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_service_tickets_org_patient_id")
    )
    combined.tables["safety_surveillance_alerts"].append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_safety_alerts_org_patient_id")
    )

    # Part A.1.1: caregiver_authorizations (+3)
    cg = combined.tables["caregiver_authorizations"]
    cg.append_column(Column("expires_at", DateTime(timezone=True), nullable=True))
    cg.append_column(Column("granted_by_user_id", String(36), nullable=True))
    cg.append_column(Column("delegation_notes", Text, nullable=True))
    cg.append_constraint(
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "caregiver_user_id",
            "id",
            name="uq_caregiver_auth_org_patient_user_id",
        )
    )
    cg.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_caregiver_authorizations_org_patient",
        )
    )
    cg.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "caregiver_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_authorizations_org_caregiver_user",
        )
    )
    cg.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "granted_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_authorizations_org_granted_by_user",
        )
    )
    Index("ix_caregiver_authorizations_expires_at", cg.c.expires_at)

    # Part A.1.2: patient_consent_records (+4)
    pcr = combined.tables["patient_consent_records"]
    pcr.append_column(Column("effective_seq", BigInteger, nullable=False))
    pcr.append_column(Column("event_action", String(20), nullable=False))
    pcr.append_column(Column("created_by_user_id", String(36), nullable=True))
    pcr.append_column(Column("revocation_reason", String(255), nullable=True))
    pcr.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_consent_records_org_patient",
        )
    )
    pcr.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_consent_records_org_created_by_user",
        )
    )
    pcr.append_constraint(
        CheckConstraint("event_action IN ('GRANT', 'REVOKE')", name="ck_patient_consent_records_event_action")
    )
    pcr.append_constraint(
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "consent_type",
            "effective_seq",
            name="uq_patient_consent_org_patient_type_seq",
        )
    )
    Index(
        "ix_patient_consent_derivation",
        pcr.c.organization_id,
        pcr.c.patient_id,
        pcr.c.consent_type,
        pcr.c.effective_seq.desc(),
    )

    # Part A.1.3: pending_result_follow_ups (+8)
    prf = combined.tables["pending_result_follow_ups"]
    prf.append_column(Column("clinical_review_status", String(50), nullable=False, server_default="PENDING_RESULT"))
    prf.append_column(Column("reviewed_by_user_id", String(36), nullable=True))
    prf.append_column(Column("reviewed_at", DateTime(timezone=True), nullable=True))
    prf.append_column(
        Column("clinical_disposition_status", String(50), nullable=False, server_default="PENDING_DISPOSITION")
    )
    prf.append_column(Column("disposition_by_user_id", String(36), nullable=True))
    prf.append_column(Column("disposition_at", DateTime(timezone=True), nullable=True))
    prf.append_column(Column("communication_status", String(50), nullable=False, server_default="NOT_INITIATED"))
    prf.append_column(Column("patient_understanding_state", String(50), nullable=False, server_default="NOT_APPLICABLE"))
    prf.append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_pending_followups_org_patient_id")
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_pending_result_follow_ups_org_patient",
        )
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_pending_result_follow_ups_org_patient_encounter",
        )
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "lab_order_id"],
            ["lab_orders.organization_id", "lab_orders.patient_id", "lab_orders.id"],
            name="fk_pending_result_follow_ups_org_patient_lab_order",
        )
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "ordering_doctor_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_ordering_doctor",
        )
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_reviewed_by",
        )
    )
    prf.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "disposition_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_disposition_by",
        )
    )
    prf.append_constraint(
        CheckConstraint(
            "patient_understanding_state IN ('NOT_APPLICABLE', 'NOT_RECORDED', 'NOT_CONFIRMED', 'DELIVERED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_pending_followups_understanding_state",
        )
    )
    Index("ix_pending_result_follow_ups_clinical_review_status", prf.c.clinical_review_status)
    Index("ix_pending_result_follow_ups_communication_status", prf.c.communication_status)

    # Part A.1.4: patient_discharge_instructions (+1)
    pdi = combined.tables["patient_discharge_instructions"]
    pdi.append_column(Column("understanding_status", String(50), nullable=False, server_default="NOT_RECORDED"))
    pdi.append_constraint(
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_discharge_instructions_org_patient_id")
    )
    pdi.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_discharge_instructions_org_patient",
        )
    )
    pdi.append_constraint(
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_discharge_instructions_org_patient_enc",
        )
    )
    pdi.append_constraint(
        CheckConstraint(
            "understanding_status IN ('NOT_RECORDED', 'NOT_CONFIRMED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_patient_discharge_instructions_understanding_status",
        )
    )

    # Part B: 18 new Phase 4 tables
    for table in ProposedPhase4Base.metadata.tables.values():
        table.to_metadata(combined)

    return combined
