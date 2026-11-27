"""phase4a_care_companion_schema

Revision ID: 7c5d9e3f2a1b
Revises: 6f4e8d2a1c0b
Create Date: 2026-11-12 22:00:00.000000

Phase 4A.1 Corrected Schema Migration (MediVora Care Companion Blueprint v1.3.1):
- Part A (Parent Composite Integrity + 16 Extension Columns across 4 existing tables):
  * Exposes composite UNIQUE keys on existing parent tables so child tables
    enforce organization and patient ownership in PostgreSQL constraints:
    - patients(organization_id, id)
    - departments(organization_id, id)
    - users(organization_id, id)
    - encounters(organization_id, patient_id, id)
    - workflow_tasks(organization_id, patient_id, id)
    - patient_service_tickets(organization_id, patient_id, id)
    - safety_surveillance_alerts(organization_id, patient_id, id)
    - caregiver_authorizations(organization_id, patient_id, caregiver_user_id, id)
    - patient_discharge_instructions(organization_id, patient_id, id)
    - pending_result_follow_ups(organization_id, patient_id, id)
  * Extends 4 existing tables (+16 cols):
    1. caregiver_authorizations (+3, tenant-scoped granted_by_user_id + org/patient/user composite FKs)
    2. patient_consent_records (+4, internal pre-backfill ambiguity guard, deterministic backfill w/ id ASC tie-breaker,
       UNIQUE(organization_id, patient_id, consent_type, effective_seq), derivation index, append-only trigger)
    3. pending_result_follow_ups (+8, tenant-scoped reviewer/disposition FKs, CHECK on patient_understanding_state)
    4. patient_discharge_instructions (+1: understanding_status DEFAULT 'NOT_RECORDED',
       conservative backfill TRUE->ACKNOWLEDGED / FALSE->NOT_CONFIRMED / NULL->NOT_RECORDED, CHECK constraint)
- Part B (18 New Phase 4 Tables with 100% DateTime(timezone=True)):
  * Enforces composite (organization_id, ...) and (organization_id, patient_id, ...) FKs across all parent-child links.
  * Declares fk_patient_instructions_latest_outbox genuinely DEFERRABLE INITIALLY DEFERRED
    (matching ORM deferrable=True, initially="DEFERRED", use_alter=True), alongside documented insert-first sequence.
  * Hardens notification_outbox & notification_delivery_attempts with
    UNIQUE(organization_id, provider_name, provider_account_id, channel, provider_idempotency_key),
    UNIQUE(organization_id, id, provider_name, provider_account_id),
    FK(organization_id, outbox_id, provider_name, provider_account_id),
    UNIQUE(organization_id, provider_name, provider_account_id, provider_webhook_event_id),
    UNIQUE(outbox_id, attempt_no), CHECK(attempt_no >= 1), CHECK(attempt_count >= 0 AND max_attempts >= 1),
    and CHECK(patient_id IS NOT NULL) whenever patient-scoped outbox links are present.
  * Adds PostgreSQL BEFORE INSERT OR UPDATE integrity trigger enforce_prescription_item_tenant_patient()
    on patient_instruction_items, medication_reminder_schedules, and medication_dose_logs so prescription_item_id
    cannot reference another patient's or organization's prescription item.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7c5d9e3f2a1b"
down_revision: Union[str, Sequence[str], None] = "6f4e8d2a1c0b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _check_consent_backfill_ambiguities(bind: sa.engine.Connection) -> None:
    """Internal deployment gate: fail before mutating consent history if unreviewed ambiguities exist.

    Acquires explicit EXCLUSIVE table locks on patient_consent_records and caregiver_authorizations
    in deterministic order, ensuring concurrent transactions cannot insert or mutate consent rows
    between preflight validation and backfill completion within this migration transaction.
    """
    if bind.dialect.name == "postgresql":
        bind.execute(
            sa.text("LOCK TABLE patient_consent_records, caregiver_authorizations IN EXCLUSIVE MODE;")
        )

    try:
        from app.scripts.reconcile_consent_backfill import evaluate_consent_history_records
    except Exception:
        _scripts_dir = str(Path(__file__).resolve().parents[2] / "app" / "scripts")
        if _scripts_dir not in sys.path:
            sys.path.insert(0, _scripts_dir)
        from reconcile_consent_backfill import evaluate_consent_history_records

    rows = [
        dict(r)
        for r in bind.execute(
            sa.text(
                """
                SELECT id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at
                FROM patient_consent_records
                ORDER BY organization_id, patient_id, consent_type, id;
                """
            )
        ).mappings()
    ]

    unconsented_caregivers = [
        dict(r)
        for r in bind.execute(
            sa.text(
                """
                SELECT DISTINCT ca.organization_id, ca.patient_id
                FROM caregiver_authorizations ca
                WHERE ca.is_active IS TRUE
                  AND ca.revoked_at IS NULL
                  AND NOT EXISTS (
                      SELECT 1
                      FROM patient_consent_records pcr
                      WHERE pcr.organization_id = ca.organization_id
                        AND pcr.patient_id = ca.patient_id
                        AND pcr.consent_type = 'CAREGIVER_ACCESS'
                  )
                ORDER BY ca.organization_id, ca.patient_id;
                """
            )
        ).mappings()
    ]

    evaluation = evaluate_consent_history_records(
        rows=rows,
        unconsented_active_caregivers=unconsented_caregivers,
        has_phase4_cols=False,
    )

    if evaluation["status"] == "CLEAN":
        return

    digest = evaluation["ambiguity_digest"]
    flagged_record_ids = evaluation["flagged_record_ids"]
    flagged_groups = evaluation["flagged_groups"]

    if os.environ.get("MEDIVORA_ALLOW_DETERMINISTIC_CONSENT_OVERRIDE") == "1":
        raise RuntimeError(
            "MEDIVORA_ALLOW_DETERMINISTIC_CONSENT_OVERRIDE=1 is prohibited in production. "
            f"An explicit approval artifact matching ambiguity_digest='{digest}' is required "
            "via MEDIVORA_CONSENT_APPROVAL_ARTIFACT=<path>. "
            "Generate an unapproved review template with: python -m app.scripts.reconcile_consent_backfill --write-approval-template <path>"
        )

    artifact_path_str = os.environ.get("MEDIVORA_CONSENT_APPROVAL_ARTIFACT")
    if not artifact_path_str:
        raise RuntimeError(
            f"Consent migration preflight ambiguity guard blocked upgrade (ambiguity_digest={digest}, "
            f"flagged_groups={len(flagged_groups)}, flagged_records={len(flagged_record_ids)}, "
            f"unconsented_active_caregivers={len(unconsented_caregivers)}). "
            "To override after formal clinical sign-off, generate an approval template using "
            "backend/app/scripts/reconcile_consent_backfill.py --write-approval-template <path>, "
            "complete all required fields (approved_by, review_ticket_id, reviewed_at, rationale, "
            "acknowledged_semantics=True), and set MEDIVORA_CONSENT_APPROVAL_ARTIFACT=<path>."
        )

    artifact_path = Path(artifact_path_str)
    if not artifact_path.is_file():
        raise RuntimeError(f"Consent approval artifact not found at {artifact_path_str}")

    try:
        artifact_bytes = artifact_path.read_bytes()
        approval_artifact_file_sha256 = hashlib.sha256(artifact_bytes).hexdigest()
        artifact = json.loads(artifact_bytes.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Failed to read/parse consent approval artifact at {artifact_path_str}: {exc}") from exc

    # Validate exact state ambiguity digest
    if artifact.get("ambiguity_digest") != digest:
        raise RuntimeError(
            f"Consent approval artifact ambiguity_digest mismatch: artifact has "
            f"{artifact.get('ambiguity_digest')!r}, but current database produced {digest!r}."
        )

    for field in ("approved_by", "review_ticket_id", "rationale"):
        val = artifact.get(field)
        if not val or not isinstance(val, str) or not val.strip():
            raise RuntimeError(f"Consent approval artifact missing or empty required field: {field!r}")

    # Validate timezone-aware ISO reviewed_at timestamp
    reviewed_at_str = artifact.get("reviewed_at")
    if not reviewed_at_str or not isinstance(reviewed_at_str, str) or not reviewed_at_str.strip():
        raise RuntimeError("Consent approval artifact missing or empty required field: 'reviewed_at'")
    try:
        reviewed_at_dt = datetime.fromisoformat(reviewed_at_str)
    except Exception as exc:
        raise RuntimeError(f"Consent approval artifact 'reviewed_at' must be a valid ISO-8601 timestamp: {exc}") from exc
    if reviewed_at_dt.tzinfo is None:
        raise RuntimeError("Consent approval artifact 'reviewed_at' must be timezone-aware (e.g. UTC ISO string)")

    if artifact.get("acknowledged_semantics") is not True:
        raise RuntimeError(
            "Consent approval artifact requires 'acknowledged_semantics': true indicating affirmative sign-off."
        )

    # Validate reviewed record IDs list
    raw_reviewed_records = artifact.get("reviewed_record_ids")
    if not isinstance(raw_reviewed_records, list) or not all(isinstance(x, (str, int)) for x in raw_reviewed_records):
        raise RuntimeError("Consent approval artifact 'reviewed_record_ids' must be a list of string or integer IDs")
    reviewed_ids = {str(x) for x in raw_reviewed_records}
    flagged_ids = {str(x) for x in flagged_record_ids}
    if not flagged_ids.issubset(reviewed_ids):
        unreviewed = sorted(flagged_ids - reviewed_ids)
        raise RuntimeError(
            f"Consent approval artifact does not cover all flagged record IDs: missing {unreviewed}"
        )

    # Validate reviewed unconsented caregivers list of pairs
    raw_unconsented_cgs = artifact.get("reviewed_unconsented_caregivers")
    if not isinstance(raw_unconsented_cgs, list) or not all(
        isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(elem, (str, int)) for elem in p)
        for p in raw_unconsented_cgs
    ):
        raise RuntimeError(
            "Consent approval artifact 'reviewed_unconsented_caregivers' must be a list of [org_id, patient_id] pairs"
        )
    reviewed_cgs = {(str(p[0]), str(p[1])) for p in raw_unconsented_cgs}
    flagged_cgs = {(str(p["organization_id"]), str(p["patient_id"])) for p in unconsented_caregivers}
    if not flagged_cgs.issubset(reviewed_cgs):
        unreviewed_cgs = sorted(flagged_cgs - reviewed_cgs)
        raise RuntimeError(
            f"Consent approval artifact does not cover all unconsented caregiver pairs: missing {unreviewed_cgs}"
        )

    # Record the approved override in audit_logs inside the migration transaction
    affected_orgs = sorted(
        list(
            {str(r["organization_id"]) for r in rows if str(r["id"]) in flagged_ids}
            | {str(p["organization_id"]) for p in unconsented_caregivers}
        )
    )
    if not affected_orgs:
        affected_orgs = ["SYSTEM"]

    migration_exec_id = str(uuid.uuid4())
    exec_timestamp = datetime.now(timezone.utc).isoformat()

    for org_id in affected_orgs:
        bind.execute(
            sa.text(
                """
                INSERT INTO audit_logs (
                    organization_id, user_id, action, resource_type, resource_id, ip_address, details, timestamp
                ) VALUES (
                    :organization_id, NULL, :action, :resource_type, :resource_id, NULL, CAST(:details AS json), CURRENT_TIMESTAMP
                );
                """
            ),
            {
                "organization_id": org_id,
                "action": "CONSENT_MIGRATION_AMBIGUITY_OVERRIDE_APPROVED",
                "resource_type": "patient_consent_records",
                "resource_id": digest,
                "details": json.dumps(
                    {
                        "approved_by": artifact["approved_by"],
                        "review_ticket_id": artifact["review_ticket_id"],
                        "reviewed_at": artifact["reviewed_at"],
                        "rationale": artifact["rationale"],
                        "ambiguity_digest": digest,
                        "approval_artifact_file_sha256": approval_artifact_file_sha256,
                        "migration_revision": revision,
                        "migration_execution_id": migration_exec_id,
                        "execution_timestamp": exec_timestamp,
                        "attestation_method": "ADMINISTRATIVE_JSON_STATE_DIGEST_MATCH",
                        "reviewed_record_ids": sorted(list(flagged_ids)),
                        "reviewed_unconsented_caregiver_count": len(flagged_cgs),
                    }
                ),
            },
        )


def upgrade() -> None:
    """Apply Phase 4A composite parent keys, column extensions, deterministic backfills, triggers, and 18 new tables."""
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    # =========================================================================
    # PREFLIGHT CONCURRENCY GATE: ACQUIRE EXCLUSIVE LOCKS & VALIDATE AMBIGUITIES
    # Must run before ANY schema modification or data backfill.
    # =========================================================================
    _check_consent_backfill_ambiguities(bind)

    # =========================================================================
    # PART A.0: EXPOSE COMPOSITE UNIQUE KEYS ON EXISTING PARENT TABLES
    # Guarantees child composite FKs enforce tenant and patient ownership.
    # =========================================================================
    op.create_unique_constraint("uq_patients_org_id", "patients", ["organization_id", "id"])
    op.create_unique_constraint("uq_departments_org_id", "departments", ["organization_id", "id"])
    op.create_unique_constraint("uq_users_org_id", "users", ["organization_id", "id"])
    op.create_unique_constraint("uq_encounters_org_patient_id", "encounters", ["organization_id", "patient_id", "id"])
    op.create_unique_constraint("uq_lab_orders_org_patient_id", "lab_orders", ["organization_id", "patient_id", "id"])
    op.create_unique_constraint("uq_workflow_tasks_org_patient_id", "workflow_tasks", ["organization_id", "patient_id", "id"])
    op.create_unique_constraint("uq_service_tickets_org_patient_id", "patient_service_tickets", ["organization_id", "patient_id", "id"])
    op.create_unique_constraint("uq_safety_alerts_org_patient_id", "safety_surveillance_alerts", ["organization_id", "patient_id", "id"])

    # =========================================================================
    # PART A.1: EXTEND 4 EXISTING TABLES (+16 COLUMNS TOTAL)
    # =========================================================================

    # 1. caregiver_authorizations (+3 cols, composite tenant/patient/user keys)
    op.add_column("caregiver_authorizations", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("caregiver_authorizations", sa.Column("granted_by_user_id", sa.String(length=36), nullable=True))
    op.add_column("caregiver_authorizations", sa.Column("delegation_notes", sa.Text(), nullable=True))
    op.create_unique_constraint(
        "uq_caregiver_auth_org_patient_user_id",
        "caregiver_authorizations",
        ["organization_id", "patient_id", "caregiver_user_id", "id"],
    )
    op.create_foreign_key(
        "fk_caregiver_authorizations_org_patient",
        "caregiver_authorizations",
        "patients",
        ["organization_id", "patient_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_caregiver_authorizations_org_caregiver_user",
        "caregiver_authorizations",
        "users",
        ["organization_id", "caregiver_user_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_caregiver_authorizations_org_granted_by_user",
        "caregiver_authorizations",
        "users",
        ["organization_id", "granted_by_user_id"],
        ["organization_id", "id"],
    )
    op.create_index("ix_caregiver_authorizations_expires_at", "caregiver_authorizations", ["expires_at"], unique=False)

    # 2. patient_consent_records (+4 cols, deterministic backfill + append-only trigger)
    op.add_column("patient_consent_records", sa.Column("effective_seq", sa.BigInteger(), nullable=True))
    op.add_column("patient_consent_records", sa.Column("event_action", sa.String(length=20), nullable=True))
    op.add_column("patient_consent_records", sa.Column("created_by_user_id", sa.String(length=36), nullable=True))
    op.add_column("patient_consent_records", sa.Column("revocation_reason", sa.String(length=255), nullable=True))
    op.create_foreign_key(
        "fk_patient_consent_records_org_patient",
        "patient_consent_records",
        "patients",
        ["organization_id", "patient_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_patient_consent_records_org_created_by_user",
        "patient_consent_records",
        "users",
        ["organization_id", "created_by_user_id"],
        ["organization_id", "id"],
    )

    # Deterministic backfill using COALESCE(revoked_at, granted_at), granted_at, id ASC tie-breaker
    # Preserves legacy revoked-grant semantics: only (granted IS TRUE AND revoked_at IS NULL) -> 'GRANT'.
    op.execute(
        """
        WITH numbered AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY organization_id, patient_id, consent_type
                    ORDER BY COALESCE(revoked_at, granted_at) ASC,
                             granted_at ASC,
                             id ASC
                ) AS seq_num,
                CASE
                    WHEN granted IS TRUE AND revoked_at IS NULL THEN 'GRANT'
                    ELSE 'REVOKE'
                END AS derived_action
            FROM patient_consent_records
        )
        UPDATE patient_consent_records AS pcr
        SET
            effective_seq = numbered.seq_num,
            event_action = numbered.derived_action
        FROM numbered
        WHERE pcr.id = numbered.id;
        """
    )

    op.alter_column("patient_consent_records", "effective_seq", existing_type=sa.BigInteger(), nullable=False)
    op.alter_column("patient_consent_records", "event_action", existing_type=sa.String(length=20), nullable=False)
    op.create_check_constraint(
        "ck_patient_consent_records_event_action",
        "patient_consent_records",
        "event_action IN ('GRANT', 'REVOKE')",
    )
    op.create_unique_constraint(
        "uq_patient_consent_org_patient_type_seq",
        "patient_consent_records",
        ["organization_id", "patient_id", "consent_type", "effective_seq"],
    )
    op.create_index(
        "ix_patient_consent_derivation",
        "patient_consent_records",
        ["organization_id", "patient_id", "consent_type", sa.text("effective_seq DESC")],
        unique=False,
    )

    # PostgreSQL append-only protection trigger (created AFTER backfill)
    if dialect_name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_patient_consent_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'patient_consent_records is strictly append-only (% prohibited on historical rows)', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_patient_consent_records_append_only
            BEFORE UPDATE OR DELETE ON patient_consent_records
            FOR EACH ROW
            EXECUTE FUNCTION prevent_patient_consent_mutation();
            """
        )

    # 3. pending_result_follow_ups (+8 cols)
    op.add_column(
        "pending_result_follow_ups",
        sa.Column("clinical_review_status", sa.String(length=50), nullable=False, server_default="PENDING_RESULT"),
    )
    op.add_column("pending_result_follow_ups", sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True))
    op.add_column("pending_result_follow_ups", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "pending_result_follow_ups",
        sa.Column(
            "clinical_disposition_status",
            sa.String(length=50),
            nullable=False,
            server_default="PENDING_DISPOSITION",
        ),
    )
    op.add_column("pending_result_follow_ups", sa.Column("disposition_by_user_id", sa.String(length=36), nullable=True))
    op.add_column("pending_result_follow_ups", sa.Column("disposition_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "pending_result_follow_ups",
        sa.Column("communication_status", sa.String(length=50), nullable=False, server_default="NOT_INITIATED"),
    )
    op.add_column(
        "pending_result_follow_ups",
        sa.Column(
            "patient_understanding_state",
            sa.String(length=50),
            nullable=False,
            server_default="NOT_APPLICABLE",
        ),
    )
    op.create_unique_constraint(
        "uq_pending_followups_org_patient_id",
        "pending_result_follow_ups",
        ["organization_id", "patient_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_patient",
        "pending_result_follow_ups",
        "patients",
        ["organization_id", "patient_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_patient_encounter",
        "pending_result_follow_ups",
        "encounters",
        ["organization_id", "patient_id", "encounter_id"],
        ["organization_id", "patient_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_patient_lab_order",
        "pending_result_follow_ups",
        "lab_orders",
        ["organization_id", "patient_id", "lab_order_id"],
        ["organization_id", "patient_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_ordering_doctor",
        "pending_result_follow_ups",
        "users",
        ["organization_id", "ordering_doctor_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_reviewed_by",
        "pending_result_follow_ups",
        "users",
        ["organization_id", "reviewed_by_user_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_pending_result_follow_ups_org_disposition_by",
        "pending_result_follow_ups",
        "users",
        ["organization_id", "disposition_by_user_id"],
        ["organization_id", "id"],
    )
    op.create_check_constraint(
        "ck_pending_followups_understanding_state",
        "pending_result_follow_ups",
        "patient_understanding_state IN ('NOT_APPLICABLE', 'NOT_RECORDED', 'NOT_CONFIRMED', 'DELIVERED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
    )
    op.create_index(
        "ix_pending_result_follow_ups_clinical_review_status",
        "pending_result_follow_ups",
        ["clinical_review_status"],
        unique=False,
    )
    op.create_index(
        "ix_pending_result_follow_ups_communication_status",
        "pending_result_follow_ups",
        ["communication_status"],
        unique=False,
    )
    # Deterministic backfill from legacy Phase 3 status values
    op.execute(
        """
        UPDATE pending_result_follow_ups
        SET
            clinical_review_status = CASE
                WHEN status IN ('FOLLOW_UP_COMPLETED', 'CLINICIAN_ACKNOWLEDGED', 'PATIENT_COMMUNICATED')
                    THEN 'CLINICIAN_REVIEWED'
                WHEN status = 'RESULT_RECEIVED_UNREVIEWED'
                    THEN 'RESULT_RECEIVED_UNREVIEWED'
                ELSE 'PENDING_RESULT'
            END,
            clinical_disposition_status = CASE
                WHEN status = 'FOLLOW_UP_COMPLETED' THEN 'FOLLOW_UP_PLAN_RECORDED'
                ELSE 'PENDING_DISPOSITION'
            END,
            reviewed_at = CASE
                WHEN status IN ('FOLLOW_UP_COMPLETED', 'CLINICIAN_ACKNOWLEDGED', 'PATIENT_COMMUNICATED')
                    THEN COALESCE(closed_at, created_at)
                ELSE NULL
            END,
            disposition_at = CASE
                WHEN status = 'FOLLOW_UP_COMPLETED' THEN COALESCE(closed_at, created_at)
                ELSE NULL
            END,
            communication_status = CASE
                WHEN patient_notified IS TRUE OR status = 'PATIENT_COMMUNICATED' THEN 'CHANNEL_DELIVERED'
                ELSE 'NOT_INITIATED'
            END;
        """
    )

    # 4. patient_discharge_instructions (+1 col: conservative historical understanding mapping)
    op.add_column(
        "patient_discharge_instructions",
        sa.Column("understanding_status", sa.String(length=50), nullable=False, server_default="NOT_RECORDED"),
    )
    op.create_unique_constraint(
        "uq_discharge_instructions_org_patient_id",
        "patient_discharge_instructions",
        ["organization_id", "patient_id", "id"],
    )
    op.create_foreign_key(
        "fk_discharge_instructions_org_patient",
        "patient_discharge_instructions",
        "patients",
        ["organization_id", "patient_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_discharge_instructions_org_patient_enc",
        "patient_discharge_instructions",
        "encounters",
        ["organization_id", "patient_id", "encounter_id"],
        ["organization_id", "patient_id", "id"],
    )
    op.execute(
        """
        UPDATE patient_discharge_instructions
        SET understanding_status = CASE
            WHEN patient_understood IS TRUE THEN 'ACKNOWLEDGED'
            WHEN patient_understood IS FALSE THEN 'NOT_CONFIRMED'
            ELSE 'NOT_RECORDED'
        END;
        """
    )
    op.create_check_constraint(
        "ck_patient_discharge_instructions_understanding_status",
        "patient_discharge_instructions",
        "understanding_status IN ('NOT_RECORDED', 'NOT_CONFIRMED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
    )

    # =========================================================================
    # PART B: CREATE 18 NEW PHASE 4 TABLES WITH COMPOSITE TENANT/PATIENT FKs
    # =========================================================================

    # 1. hospital_emergency_profiles
    op.create_table(
        "hospital_emergency_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("department_id", sa.String(length=36), nullable=True),
        sa.Column("jurisdiction_code", sa.String(length=30), nullable=False),
        sa.Column("primary_emergency_number", sa.String(length=30), nullable=False),
        sa.Column("ambulance_dispatch_number", sa.String(length=30), nullable=True),
        sa.Column("hospital_ed_hotline", sa.String(length=30), nullable=True),
        sa.Column("er_routing_path", sa.String(length=255), nullable=False),
        sa.Column("localized_emergency_banners_json", sa.JSON(), nullable=False),
        sa.Column("emergency_trigger_keywords_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_emergency_profiles_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_emergency_profiles_org_dept",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "updated_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_emergency_profiles_org_updated_by",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_emergency_profiles_org_id"),
    )
    op.create_index("ix_hospital_emergency_profiles_organization_id", "hospital_emergency_profiles", ["organization_id"])
    op.create_index("ix_hospital_emergency_profiles_department_id", "hospital_emergency_profiles", ["department_id"])
    op.create_index(
        "uq_emergency_profile_active_org",
        "hospital_emergency_profiles",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("department_id IS NULL AND is_active IS TRUE"),
    )
    op.create_index(
        "uq_emergency_profile_active_dept",
        "hospital_emergency_profiles",
        ["organization_id", "department_id"],
        unique=True,
        postgresql_where=sa.text("department_id IS NOT NULL AND is_active IS TRUE"),
    )

    # 2. clinical_governance_policies
    op.create_table(
        "clinical_governance_policies",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("policy_code", sa.String(length=100), nullable=False),
        sa.Column("nurse_allowed_categories_json", sa.JSON(), nullable=False),
        sa.Column("wound_care_requires_competency", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("nurse_competency_user_ids_json", sa.JSON(), nullable=False),
        sa.Column("urgent_sla_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("moderate_sla_hours", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("routine_sla_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("is_synthetic_demo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("clinical_board_approved_by", sa.String(length=36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_governance_policies_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "clinical_board_approved_by"],
            ["users.organization_id", "users.id"],
            name="fk_governance_policies_org_approved_by",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_clinical_governance_org_id"),
        sa.UniqueConstraint("organization_id", "policy_code", name="uq_clinical_governance_org_policy_code"),
    )
    op.create_index("ix_clinical_governance_policies_organization_id", "clinical_governance_policies", ["organization_id"])

    # 3. patient_instructions
    op.create_table(
        "patient_instructions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("encounter_id", sa.String(length=36), nullable=True),
        sa.Column("legacy_discharge_instruction_id", sa.String(length=36), nullable=True),
        sa.Column("instruction_series_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("previous_version_id", sa.String(length=36), nullable=True),
        sa.Column("instruction_scope", sa.String(length=50), nullable=False),
        sa.Column("template_category", sa.String(length=100), nullable=False),
        sa.Column("clinical_content_classification", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("applicable_domains_json", sa.JSON(), nullable=False),
        sa.Column("emergency_profile_id", sa.String(length=36), nullable=True),
        sa.Column("responsible_department_id", sa.String(length=36), nullable=True),
        sa.Column("author_user_id", sa.String(length=36), nullable=False),
        sa.Column("approved_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("approved_by_role", sa.String(length=50), nullable=True),
        sa.Column("condition_summary_plain", sa.Text(), nullable=False),
        sa.Column("follow_up_summary", sa.Text(), nullable=False),
        sa.Column("warning_signs_json", sa.JSON(), nullable=False),
        sa.Column("source_content_hash", sa.String(length=64), nullable=False),
        sa.Column("revision_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest_notification_outbox_id", sa.String(length=36), nullable=True),
        sa.CheckConstraint("version_number >= 1", name="ck_patient_instructions_version_positive"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'SUPERSEDED')",
            name="ck_patient_instructions_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_patient_instructions_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_instructions_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_patient_instructions_org_patient_enc",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "legacy_discharge_instruction_id"],
            [
                "patient_discharge_instructions.organization_id",
                "patient_discharge_instructions.patient_id",
                "patient_discharge_instructions.id",
            ],
            name="fk_patient_instructions_org_patient_legacy",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "previous_version_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_patient_instructions_org_patient_prev",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_patient_instructions_org_emergency",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "responsible_department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_patient_instructions_org_dept",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "author_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_instructions_org_author",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_instructions_org_approver",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("legacy_discharge_instruction_id", name="uq_patient_instructions_legacy_bridge"),
        sa.UniqueConstraint(
            "organization_id",
            "instruction_series_id",
            "version_number",
            name="uq_patient_instructions_org_series_version",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_patient_instructions_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "id",
            "version_number",
            name="uq_patient_instructions_org_id_ver",
        ),
        sa.UniqueConstraint("organization_id", "patient_id", "id", name="uq_patient_instructions_org_patient_id"),
        sa.UniqueConstraint(
            "organization_id",
            "patient_id",
            "id",
            "version_number",
            name="uq_patient_instructions_org_patient_id_ver",
        ),
    )
    op.create_index("ix_patient_instructions_organization_id", "patient_instructions", ["organization_id"])
    op.create_index("ix_patient_instructions_patient_id", "patient_instructions", ["patient_id"])
    op.create_index("ix_patient_instructions_series_id", "patient_instructions", ["instruction_series_id"])
    op.create_index("ix_patient_instructions_status", "patient_instructions", ["status"])
    op.create_index(
        "uq_patient_instructions_active_series",
        "patient_instructions",
        ["organization_id", "instruction_series_id"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )

    # 4. patient_instruction_items
    op.create_table(
        "patient_instruction_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=False),
        sa.Column("item_type", sa.String(length=50), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("plain_language_text", sa.Text(), nullable=False),
        sa.Column("timing_instruction", sa.String(length=200), nullable=True),
        sa.Column("prescription_item_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_instruction_items_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.id"],
            name="fk_instruction_items_org_instruction",
        ),
        sa.ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_instruction_items_rx_item"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patient_instruction_items_organization_id", "patient_instruction_items", ["organization_id"])
    op.create_index("ix_patient_instruction_items_instruction_id", "patient_instruction_items", ["patient_instruction_id"])

    # 5. instruction_translations
    op.create_table(
        "instruction_translations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=False),
        sa.Column("authored_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("template_classification_status", sa.String(length=64), nullable=False),
        sa.Column("target_language", sa.String(length=10), nullable=False),
        sa.Column("instruction_version_number", sa.Integer(), nullable=False),
        sa.Column("source_content_hash", sa.String(length=64), nullable=False),
        sa.Column("translated_title", sa.String(length=255), nullable=False),
        sa.Column("translated_summary", sa.Text(), nullable=False),
        sa.Column("translated_items_json", sa.JSON(), nullable=False),
        sa.Column("translated_content_hash", sa.String(length=64), nullable=False),
        sa.Column("clinically_approved_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("clinically_approved_role", sa.String(length=50), nullable=True),
        sa.Column("clinically_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dual_meaning_review_confirmed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reviewer_language_attestation", sa.Text(), nullable=True),
        sa.Column("governance_policy_id", sa.String(length=36), nullable=True),
        sa.Column("governance_policy_ref", sa.String(length=100), nullable=True),
        sa.Column("content_validation_passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("preserved_tokens_json", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(length=40), nullable=False, server_default="DRAFT"),
        sa.Column("published_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "clinically_approved_by_user_id IS NULL OR clinically_approved_by_user_id <> authored_by_user_id",
            name="ck_instruction_translations_author_neq_approver",
        ),
        sa.CheckConstraint(
            "target_language IN ('en', 'hi', 'te', 'ta', 'kn', 'mr', 'bn')",
            name="ck_instruction_translations_target_language",
        ),
        sa.CheckConstraint(
            "review_status IN ('DRAFT', 'PENDING_REVIEW', 'CLINICALLY_REVIEWED', 'PUBLISHED', 'NEEDS_RE_REVIEW', 'REJECTED')",
            name="ck_instruction_translations_review_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_instruction_translations_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_instruction_id", "instruction_version_number"],
            [
                "patient_instructions.organization_id",
                "patient_instructions.id",
                "patient_instructions.version_number",
            ],
            name="fk_instruction_translations_org_instr_ver",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "governance_policy_id"],
            ["clinical_governance_policies.organization_id", "clinical_governance_policies.id"],
            name="fk_instruction_translations_org_policy",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "authored_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_author",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "clinically_approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_approver",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "published_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_instruction_translations_org_publisher",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "patient_instruction_id",
            "target_language",
            "instruction_version_number",
            name="uq_instruction_translations_instr_lang_ver",
        ),
    )
    op.create_index("ix_instruction_translations_organization_id", "instruction_translations", ["organization_id"])
    op.create_index("ix_instruction_translations_review_status", "instruction_translations", ["review_status"])

    # 6. patient_understanding_checks
    op.create_table(
        "patient_understanding_checks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=False),
        sa.Column("instruction_version_number", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=False),
        sa.Column("actor_role", sa.String(length=50), nullable=False),
        sa.Column("overall_status", sa.String(length=50), nullable=False),
        sa.Column("domain_applicability_json", sa.JSON(), nullable=False),
        sa.Column("domain_responses_json", sa.JSON(), nullable=False),
        sa.Column("comprehension_mode", sa.String(length=50), nullable=True),
        sa.Column("receipt_acknowledged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("receipt_acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("question_text", sa.Text(), nullable=True),
        sa.Column("teach_back_response_text", sa.Text(), nullable=True),
        sa.Column("teach_back_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("teach_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "overall_status IN ('VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_patient_understanding_overall_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_understanding_checks_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_understanding_checks_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id", "instruction_version_number"],
            [
                "patient_instructions.organization_id",
                "patient_instructions.patient_id",
                "patient_instructions.id",
                "patient_instructions.version_number",
            ],
            name="fk_understanding_checks_org_patient_instr_ver",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_understanding_checks_org_actor",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "teach_back_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_understanding_checks_org_teach_back",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "patient_id", "id", name="uq_understanding_checks_org_patient_id"),
    )
    op.create_index("ix_patient_understanding_checks_organization_id", "patient_understanding_checks", ["organization_id"])
    op.create_index("ix_patient_understanding_checks_patient_id", "patient_understanding_checks", ["patient_id"])
    op.create_index("ix_patient_understanding_checks_instruction_id", "patient_understanding_checks", ["patient_instruction_id"])

    # 7. care_escalations
    op.create_table(
        "care_escalations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=True),
        sa.Column("understanding_check_id", sa.String(length=36), nullable=True),
        sa.Column("pending_result_followup_id", sa.String(length=36), nullable=True),
        sa.Column("linked_workflow_task_id", sa.String(length=36), nullable=True),
        sa.Column("linked_service_ticket_id", sa.String(length=36), nullable=True),
        sa.Column("escalation_type", sa.String(length=80), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="OPEN"),
        sa.Column("reason_summary", sa.Text(), nullable=False),
        sa.Column("assigned_role", sa.String(length=50), nullable=True),
        sa.Column("assigned_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_care_escalations_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_care_escalations_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_care_escalations_org_patient_instr",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "understanding_check_id"],
            [
                "patient_understanding_checks.organization_id",
                "patient_understanding_checks.patient_id",
                "patient_understanding_checks.id",
            ],
            name="fk_care_escalations_org_patient_check",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_care_escalations_org_patient_followup",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "linked_workflow_task_id"],
            ["workflow_tasks.organization_id", "workflow_tasks.patient_id", "workflow_tasks.id"],
            name="fk_care_escalations_org_patient_task",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "linked_service_ticket_id"],
            [
                "patient_service_tickets.organization_id",
                "patient_service_tickets.patient_id",
                "patient_service_tickets.id",
            ],
            name="fk_care_escalations_org_patient_ticket",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assigned_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_care_escalations_org_assigned_user",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "patient_id", "id", name="uq_care_escalations_org_patient_id"),
    )
    op.create_index("ix_care_escalations_organization_id", "care_escalations", ["organization_id"])
    op.create_index("ix_care_escalations_patient_id", "care_escalations", ["patient_id"])
    op.create_index("ix_care_escalations_status", "care_escalations", ["status"])

    # 8. care_companion_interactions
    op.create_table(
        "care_companion_interactions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=False),
        sa.Column("actor_role", sa.String(length=50), nullable=False),
        sa.Column("language_code", sa.String(length=10), nullable=False, server_default="en"),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column("source_category", sa.String(length=50), nullable=False),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=True),
        sa.Column("emergency_intercepted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("emergency_profile_id", sa.String(length=36), nullable=True),
        sa.Column("safety_alert_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_companion_interactions_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_companion_interactions_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_companion_interactions_org_actor",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_companion_interactions_org_patient_instr",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_companion_interactions_org_emergency",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "safety_alert_id"],
            [
                "safety_surveillance_alerts.organization_id",
                "safety_surveillance_alerts.patient_id",
                "safety_surveillance_alerts.id",
            ],
            name="fk_companion_interactions_org_patient_alert",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_care_companion_interactions_organization_id", "care_companion_interactions", ["organization_id"])
    op.create_index("ix_care_companion_interactions_patient_id", "care_companion_interactions", ["patient_id"])
    op.create_index("ix_care_companion_interactions_created_at", "care_companion_interactions", ["created_at"])

    # 9. patient_communication_preferences
    op.create_table(
        "patient_communication_preferences",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("preferred_language", sa.String(length=10), nullable=False, server_default="en"),
        sa.Column("sms_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("push_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("quiet_hours_start", sa.String(length=5), nullable=True),
        sa.Column("quiet_hours_end", sa.String(length=5), nullable=True),
        sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_patient_comm_prefs_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_comm_prefs_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "updated_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_comm_prefs_org_updated_by",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("patient_id", name="uq_patient_comm_prefs_patient_id"),
    )
    op.create_index("ix_patient_comm_prefs_organization_id", "patient_communication_preferences", ["organization_id"])

    # 10. notification_outbox
    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=True),
        sa.Column("pending_result_followup_id", sa.String(length=36), nullable=True),
        sa.Column("patient_instruction_id", sa.String(length=36), nullable=True),
        sa.Column("care_escalation_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("provider_idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("source_entity_type", sa.String(length=80), nullable=False),
        sa.Column("source_entity_id", sa.String(length=36), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("provider_account_id", sa.String(length=64), nullable=False, server_default="DEFAULT"),
        sa.Column("recipient_user_id", sa.String(length=36), nullable=False),
        sa.Column("deep_link_ref", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="QUEUED"),
        sa.Column("subtask_status", sa.String(length=40), nullable=False, server_default="OPEN"),
        sa.Column("claimed_by_worker_id", sa.String(length=100), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("duplicate_risk_acknowledged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("redacted_preview_text", sa.String(length=255), nullable=False),
        sa.Column("payload_contains_phi", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("payload_contains_phi IS FALSE", name="ck_notification_outbox_zero_phi"),
        sa.CheckConstraint(
            "(pending_result_followup_id IS NULL AND patient_instruction_id IS NULL AND care_escalation_id IS NULL) OR patient_id IS NOT NULL",
            name="ck_notification_outbox_patient_required_for_links",
        ),
        sa.CheckConstraint("attempt_count >= 0 AND max_attempts >= 1", name="ck_notification_outbox_attempt_bounds"),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'CLAIMED', 'UNCERTAIN_RECONCILIATION_REQUIRED', 'SENT_UNCONFIRMED', 'DELIVERED', 'FAILED_RETRYABLE', 'DEAD_LETTER', 'OPTED_OUT_BLOCKED')",
            name="ck_notification_outbox_status",
        ),
        sa.CheckConstraint(
            "subtask_status IN ('OPEN', 'DELIVERY_COMPLETED', 'MANUAL_OUTREACH_COMPLETED')",
            name="ck_notification_outbox_subtask_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_notification_outbox_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_notification_outbox_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_notification_outbox_org_patient_followup",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "patient_instruction_id"],
            ["patient_instructions.organization_id", "patient_instructions.patient_id", "patient_instructions.id"],
            name="fk_notification_outbox_org_patient_instr",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_notification_outbox_org_patient_escalation",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "recipient_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_notification_outbox_org_recipient",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_notification_outbox_idempotency_key"),
        sa.UniqueConstraint(
            "organization_id",
            "provider_name",
            "provider_account_id",
            "channel",
            "provider_idempotency_key",
            name="uq_notification_outbox_org_provider_account_channel_idem_key",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_notification_outbox_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "id",
            "provider_name",
            "provider_account_id",
            name="uq_notification_outbox_org_id_provider_account",
        ),
        sa.UniqueConstraint("organization_id", "patient_id", "id", name="uq_notification_outbox_org_patient_id"),
    )
    op.create_index("ix_notification_outbox_organization_id", "notification_outbox", ["organization_id"])
    op.create_index("ix_notification_outbox_claim_poll", "notification_outbox", ["status", "next_attempt_at", "lease_expires_at"])
    op.create_index("ix_notification_outbox_provider_message_id", "notification_outbox", ["provider_message_id"])

    # Deferred composite FK from patient_instructions.latest_notification_outbox_id -> notification_outbox.
    # Declared DEFERRABLE INITIALLY DEFERRED so transaction-scoped circular flushes validate at COMMIT,
    # while canonical writes insert patient_instructions -> insert notification_outbox -> update link.
    op.create_foreign_key(
        "fk_patient_instructions_latest_outbox",
        "patient_instructions",
        "notification_outbox",
        ["organization_id", "patient_id", "latest_notification_outbox_id"],
        ["organization_id", "patient_id", "id"],
        deferrable=True,
        initially="DEFERRED",
    )

    # 11. notification_delivery_attempts
    op.create_table(
        "notification_delivery_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("outbox_id", sa.String(length=36), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("provider_account_id", sa.String(length=64), nullable=False, server_default="DEFAULT"),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("provider_webhook_event_id", sa.String(length=128), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("reconciliation_checked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reconciliation_outcome", sa.String(length=64), nullable=True),
        sa.Column("outcome", sa.String(length=64), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("redacted_response_meta", sa.JSON(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retention_purge_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempt_no >= 1", name="ck_delivery_attempts_attempt_positive"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_delivery_attempts_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "outbox_id", "provider_name", "provider_account_id"],
            [
                "notification_outbox.organization_id",
                "notification_outbox.id",
                "notification_outbox.provider_name",
                "notification_outbox.provider_account_id",
            ],
            name="fk_delivery_attempts_org_outbox_provider_account",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("outbox_id", "attempt_no", name="uq_notification_delivery_attempts_outbox_attempt"),
        sa.UniqueConstraint(
            "organization_id",
            "provider_name",
            "provider_account_id",
            "provider_webhook_event_id",
            name="uq_delivery_attempts_org_provider_account_webhook",
        ),
    )
    op.create_index("ix_notification_delivery_attempts_outbox_id", "notification_delivery_attempts", ["outbox_id"])
    op.create_index("ix_notification_delivery_attempts_organization_id", "notification_delivery_attempts", ["organization_id"])

    # 12. patient_contact_outreach_logs
    op.create_table(
        "patient_contact_outreach_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("pending_result_followup_id", sa.String(length=36), nullable=True),
        sa.Column("outbox_id", sa.String(length=36), nullable=True),
        sa.Column("care_escalation_id", sa.String(length=36), nullable=True),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("caller_user_id", sa.String(length=36), nullable=False),
        sa.Column("caller_role", sa.String(length=50), nullable=False),
        sa.Column("recipient_type", sa.String(length=20), nullable=False),
        sa.Column("recipient_user_id", sa.String(length=36), nullable=False),
        sa.Column("verification_method", sa.String(length=100), nullable=False),
        sa.Column("spoken_language", sa.String(length=10), nullable=False, server_default="en"),
        sa.Column("outcome", sa.String(length=60), nullable=False),
        sa.Column("summary_note", sa.Text(), nullable=False),
        sa.Column("contacted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("channel IN ('PHONE', 'SUPERVISED_PORTAL')", name="ck_outreach_logs_channel"),
        sa.CheckConstraint("recipient_type IN ('PATIENT', 'CAREGIVER')", name="ck_outreach_logs_recipient_type"),
        sa.CheckConstraint(
            "outcome IN ('CONTACT_CONFIRMED_PHONE', 'CONTACT_CONFIRMED_SUPERVISED_PORTAL', 'VOICEMAIL_LEFT_DOES_NOT_CLOSE', 'NO_ANSWER', 'CALL_FAILED', 'WRONG_NUMBER')",
            name="ck_outreach_logs_outcome",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_outreach_logs_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_outreach_logs_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "pending_result_followup_id"],
            [
                "pending_result_follow_ups.organization_id",
                "pending_result_follow_ups.patient_id",
                "pending_result_follow_ups.id",
            ],
            name="fk_outreach_logs_org_patient_followup",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "outbox_id"],
            ["notification_outbox.organization_id", "notification_outbox.patient_id", "notification_outbox.id"],
            name="fk_outreach_logs_org_patient_outbox",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_outreach_logs_org_patient_escalation",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "caller_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_outreach_logs_org_caller",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "recipient_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_outreach_logs_org_recipient",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outreach_logs_organization_id", "patient_contact_outreach_logs", ["organization_id"])
    op.create_index("ix_outreach_logs_patient_id", "patient_contact_outreach_logs", ["patient_id"])
    op.create_index("ix_outreach_logs_followup_id", "patient_contact_outreach_logs", ["pending_result_followup_id"])

    # 13. caregiver_activity_records
    op.create_table(
        "caregiver_activity_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("caregiver_authorization_id", sa.String(length=36), nullable=False),
        sa.Column("caregiver_user_id", sa.String(length=36), nullable=False),
        sa.Column("activity_type", sa.String(length=50), nullable=False),
        sa.Column("target_entity_type", sa.String(length=100), nullable=False),
        sa.Column("target_entity_id", sa.String(length=36), nullable=False),
        sa.Column("permission_scope_used", sa.String(length=50), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_caregiver_activity_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_caregiver_activity_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "caregiver_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_activity_org_user",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "caregiver_user_id", "caregiver_authorization_id"],
            [
                "caregiver_authorizations.organization_id",
                "caregiver_authorizations.patient_id",
                "caregiver_authorizations.caregiver_user_id",
                "caregiver_authorizations.id",
            ],
            name="fk_caregiver_activity_org_patient_user_auth",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_caregiver_activity_records_organization_id", "caregiver_activity_records", ["organization_id"])
    op.create_index("ix_caregiver_activity_records_patient_id", "caregiver_activity_records", ["patient_id"])

    # 14. medication_reminder_schedules
    op.create_table(
        "medication_reminder_schedules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("prescription_item_id", sa.String(length=36), nullable=False),
        sa.Column("owner_user_id", sa.String(length=36), nullable=False),
        sa.Column("reminder_times_json", sa.JSON(), nullable=False),
        sa.Column("timezone_iana", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("preferred_channel", sa.String(length=30), nullable=False, server_default="IN_APP"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_med_reminders_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_med_reminders_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "owner_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_med_reminders_org_owner",
        ),
        sa.ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_med_reminders_rx_item"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "patient_id",
            "prescription_item_id",
            "id",
            name="uq_med_reminder_schedules_org_patient_rx_id",
        ),
    )
    op.create_index("ix_med_reminder_schedules_organization_id", "medication_reminder_schedules", ["organization_id"])
    op.create_index("ix_med_reminder_schedules_patient_id", "medication_reminder_schedules", ["patient_id"])
    op.create_index("ix_med_reminder_schedules_rx_item_id", "medication_reminder_schedules", ["prescription_item_id"])

    # 15. medication_dose_logs
    op.create_table(
        "medication_dose_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("prescription_item_id", sa.String(length=36), nullable=False),
        sa.Column("reminder_schedule_id", sa.String(length=36), nullable=True),
        sa.Column("logged_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("logged_by_role", sa.String(length=50), nullable=False),
        sa.Column("attribution_source", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("concern_note", sa.Text(), nullable=True),
        sa.Column("care_escalation_id", sa.String(length=36), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "attribution_source IN ('PATIENT_CONFIRMED', 'CAREGIVER_REPORTED')",
            name="ck_medication_dose_logs_attribution",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_med_dose_logs_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_med_dose_logs_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "logged_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_med_dose_logs_org_logged_by",
        ),
        sa.ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], name="fk_med_dose_logs_rx_item"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "prescription_item_id", "reminder_schedule_id"],
            [
                "medication_reminder_schedules.organization_id",
                "medication_reminder_schedules.patient_id",
                "medication_reminder_schedules.prescription_item_id",
                "medication_reminder_schedules.id",
            ],
            name="fk_med_dose_logs_org_patient_rx_schedule",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_med_dose_logs_org_patient_escalation",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_medication_dose_logs_organization_id", "medication_dose_logs", ["organization_id"])
    op.create_index("ix_medication_dose_logs_patient_id", "medication_dose_logs", ["patient_id"])
    op.create_index("ix_medication_dose_logs_logged_at", "medication_dose_logs", ["logged_at"])

    # Enforce prescription_item_id -> prescriptions -> encounters ownership matches organization_id & patient_id
    if dialect_name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION enforce_prescription_item_tenant_patient()
            RETURNS TRIGGER AS $$
            DECLARE
                v_rx_patient_id VARCHAR(36);
                v_enc_org_id VARCHAR(36);
                v_enc_patient_id VARCHAR(36);
                v_target_org_id VARCHAR(36);
                v_target_patient_id VARCHAR(36);
            BEGIN
                IF NEW.prescription_item_id IS NULL THEN
                    RETURN NEW;
                END IF;

                SELECT p.patient_id, e.organization_id, e.patient_id
                  INTO v_rx_patient_id, v_enc_org_id, v_enc_patient_id
                  FROM prescription_items pi
                  JOIN prescriptions p ON p.id = pi.prescription_id
                  JOIN encounters e ON e.id = p.encounter_id
                 WHERE pi.id = NEW.prescription_item_id;

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Invalid prescription_item_id %: missing prescription or encounter', NEW.prescription_item_id
                        USING ERRCODE = '23503';
                END IF;

                IF TG_TABLE_NAME = 'patient_instruction_items' THEN
                    SELECT pin.organization_id, pin.patient_id
                      INTO v_target_org_id, v_target_patient_id
                      FROM patient_instructions pin
                     WHERE pin.id = NEW.patient_instruction_id
                       AND pin.organization_id = NEW.organization_id;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Parent patient_instruction % not found in organization %', NEW.patient_instruction_id, NEW.organization_id
                            USING ERRCODE = '23503';
                    END IF;
                ELSE
                    v_target_org_id := NEW.organization_id;
                    v_target_patient_id := NEW.patient_id;
                END IF;

                IF v_enc_org_id <> v_target_org_id OR v_rx_patient_id <> v_target_patient_id OR v_enc_patient_id <> v_target_patient_id THEN
                    RAISE EXCEPTION 'Tenant/patient integrity violation on %.prescription_item_id (%): expected org=%, patient=%, found org=%, rx_patient=%, enc_patient=%',
                        TG_TABLE_NAME, NEW.prescription_item_id, v_target_org_id, v_target_patient_id, v_enc_org_id, v_rx_patient_id, v_enc_patient_id
                        USING ERRCODE = '23503';
                END IF;

                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_patient_instruction_items_rx_integrity
            BEFORE INSERT OR UPDATE ON patient_instruction_items
            FOR EACH ROW
            EXECUTE FUNCTION enforce_prescription_item_tenant_patient();
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_med_reminder_schedules_rx_integrity
            BEFORE INSERT OR UPDATE ON medication_reminder_schedules
            FOR EACH ROW
            EXECUTE FUNCTION enforce_prescription_item_tenant_patient();
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_med_dose_logs_rx_integrity
            BEFORE INSERT OR UPDATE ON medication_dose_logs
            FOR EACH ROW
            EXECUTE FUNCTION enforce_prescription_item_tenant_patient();
            """
        )

    # 16. recovery_questionnaire_templates
    op.create_table(
        "recovery_questionnaire_templates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("department_id", sa.String(length=36), nullable=True),
        sa.Column("template_code", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("specialty", sa.String(length=100), nullable=False),
        sa.Column("questions_json", sa.JSON(), nullable=False),
        sa.Column("escalations_config_json", sa.JSON(), nullable=False),
        sa.Column("is_synthetic_demo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("approval_status", sa.String(length=50), nullable=False, server_default="SYNTHETIC_DEMO_DEFAULT"),
        sa.Column("approved_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_templates_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name="fk_recovery_templates_org_dept",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_templates_org_approver",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_recovery_template_org_id"),
        sa.UniqueConstraint("organization_id", "template_code", name="uq_recovery_template_org_code"),
    )
    op.create_index("ix_recovery_templates_organization_id", "recovery_questionnaire_templates", ["organization_id"])

    # 17. recovery_checkin_assignments
    op.create_table(
        "recovery_checkin_assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("encounter_id", sa.String(length=36), nullable=True),
        sa.Column("template_id", sa.String(length=36), nullable=False),
        sa.Column("assigned_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="ACTIVE"),
        sa.Column("cadence_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_assignments_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_recovery_assignments_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_recovery_assignments_org_patient_enc",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "template_id"],
            ["recovery_questionnaire_templates.organization_id", "recovery_questionnaire_templates.id"],
            name="fk_recovery_assignments_org_template",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assigned_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_assignments_org_assigned_by",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "patient_id", "id", name="uq_recovery_assignments_org_patient_id"),
    )
    op.create_index("ix_recovery_assignments_organization_id", "recovery_checkin_assignments", ["organization_id"])
    op.create_index("ix_recovery_assignments_patient_id", "recovery_checkin_assignments", ["patient_id"])

    # 18. recovery_checkin_submissions
    op.create_table(
        "recovery_checkin_submissions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("assignment_id", sa.String(length=36), nullable=False),
        sa.Column("submitted_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("submitted_by_role", sa.String(length=50), nullable=False),
        sa.Column("attribution_source", sa.String(length=30), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=False),
        sa.Column("triage_outcome", sa.String(length=60), nullable=False),
        sa.Column("emergency_triggered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("emergency_profile_id", sa.String(length=36), nullable=True),
        sa.Column("emergency_config_status", sa.String(length=50), nullable=True),
        sa.Column("safety_alert_id", sa.String(length=36), nullable=True),
        sa.Column("care_escalation_id", sa.String(length=36), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "attribution_source IN ('PATIENT_CONFIRMED', 'CAREGIVER_REPORTED')",
            name="ck_recovery_submissions_attribution",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_recovery_submissions_org"),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_recovery_submissions_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "assignment_id"],
            [
                "recovery_checkin_assignments.organization_id",
                "recovery_checkin_assignments.patient_id",
                "recovery_checkin_assignments.id",
            ],
            name="fk_recovery_submissions_org_patient_assignment",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "submitted_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_recovery_submissions_org_submitted_by",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "emergency_profile_id"],
            ["hospital_emergency_profiles.organization_id", "hospital_emergency_profiles.id"],
            name="fk_recovery_submissions_org_emergency",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "safety_alert_id"],
            [
                "safety_surveillance_alerts.organization_id",
                "safety_surveillance_alerts.patient_id",
                "safety_surveillance_alerts.id",
            ],
            name="fk_recovery_submissions_org_patient_alert",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id", "care_escalation_id"],
            ["care_escalations.organization_id", "care_escalations.patient_id", "care_escalations.id"],
            name="fk_recovery_submissions_org_patient_escalation",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recovery_submissions_organization_id", "recovery_checkin_submissions", ["organization_id"])
    op.create_index("ix_recovery_submissions_patient_id", "recovery_checkin_submissions", ["patient_id"])
    op.create_index("ix_recovery_submissions_submitted_at", "recovery_checkin_submissions", ["submitted_at"])


def downgrade() -> None:
    """Revert Phase 4A schema additions.

    IMPORTANT SAFETY NOTICE (Issue F):
    Downgrade DROPS all 18 Phase 4 tables, Phase 4 extension columns, and composite foreign keys.
    It is strictly designed for automated CI/CD migration drill testing (up -> down -> up) before
    production cutover. Once Phase 4 is live and operational care companion / notification data
    has been recorded, migration downgrade MUST NOT be used as a rollback mechanism because it
    destroys operational data. In production emergencies post-cutover, operators must recover
    using verified point-in-time database backups (pg_restore), not alembic downgrade.
    """
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    # Drop 18 new tables in strict reverse dependency order (breaking circular FK first)
    op.drop_table("recovery_checkin_submissions")
    op.drop_table("recovery_checkin_assignments")
    op.drop_table("recovery_questionnaire_templates")
    op.drop_table("medication_dose_logs")
    op.drop_table("medication_reminder_schedules")
    op.drop_table("caregiver_activity_records")
    op.drop_table("patient_contact_outreach_logs")
    op.drop_table("notification_delivery_attempts")
    op.drop_constraint("fk_patient_instructions_latest_outbox", "patient_instructions", type_="foreignkey")
    op.drop_table("notification_outbox")
    op.drop_table("patient_communication_preferences")
    op.drop_table("care_companion_interactions")
    op.drop_table("care_escalations")
    op.drop_table("patient_understanding_checks")
    op.drop_table("instruction_translations")
    op.drop_table("patient_instruction_items")
    op.drop_table("patient_instructions")
    op.drop_table("clinical_governance_policies")
    op.drop_table("hospital_emergency_profiles")

    if dialect_name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS enforce_prescription_item_tenant_patient();")

    # Revert patient_discharge_instructions (+1)
    op.drop_constraint(
        "fk_discharge_instructions_org_patient_enc",
        "patient_discharge_instructions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "ck_patient_discharge_instructions_understanding_status",
        "patient_discharge_instructions",
        type_="check",
    )
    op.drop_constraint(
        "fk_discharge_instructions_org_patient",
        "patient_discharge_instructions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_discharge_instructions_org_patient_id",
        "patient_discharge_instructions",
        type_="unique",
    )
    op.drop_column("patient_discharge_instructions", "understanding_status")

    # Revert pending_result_follow_ups (+8)
    op.drop_index("ix_pending_result_follow_ups_communication_status", table_name="pending_result_follow_ups")
    op.drop_index("ix_pending_result_follow_ups_clinical_review_status", table_name="pending_result_follow_ups")
    op.drop_constraint("ck_pending_followups_understanding_state", "pending_result_follow_ups", type_="check")
    op.drop_constraint("fk_pending_result_follow_ups_org_ordering_doctor", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("fk_pending_result_follow_ups_org_patient_lab_order", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("fk_pending_result_follow_ups_org_patient_encounter", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("fk_pending_result_follow_ups_org_disposition_by", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("fk_pending_result_follow_ups_org_reviewed_by", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("fk_pending_result_follow_ups_org_patient", "pending_result_follow_ups", type_="foreignkey")
    op.drop_constraint("uq_pending_followups_org_patient_id", "pending_result_follow_ups", type_="unique")
    op.drop_column("pending_result_follow_ups", "patient_understanding_state")
    op.drop_column("pending_result_follow_ups", "communication_status")
    op.drop_column("pending_result_follow_ups", "disposition_at")
    op.drop_column("pending_result_follow_ups", "disposition_by_user_id")
    op.drop_column("pending_result_follow_ups", "clinical_disposition_status")
    op.drop_column("pending_result_follow_ups", "reviewed_at")
    op.drop_column("pending_result_follow_ups", "reviewed_by_user_id")
    op.drop_column("pending_result_follow_ups", "clinical_review_status")

    # Revert patient_consent_records (+4) — drop trigger BEFORE dropping constraints/columns
    if dialect_name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_patient_consent_records_append_only ON patient_consent_records;")
        op.execute("DROP FUNCTION IF EXISTS prevent_patient_consent_mutation();")

    op.drop_index("ix_patient_consent_derivation", table_name="patient_consent_records")
    op.drop_constraint("uq_patient_consent_org_patient_type_seq", "patient_consent_records", type_="unique")
    op.drop_constraint("ck_patient_consent_records_event_action", "patient_consent_records", type_="check")
    op.drop_constraint("fk_patient_consent_records_org_created_by_user", "patient_consent_records", type_="foreignkey")
    op.drop_constraint("fk_patient_consent_records_org_patient", "patient_consent_records", type_="foreignkey")
    op.drop_column("patient_consent_records", "revocation_reason")
    op.drop_column("patient_consent_records", "created_by_user_id")
    op.drop_column("patient_consent_records", "event_action")
    op.drop_column("patient_consent_records", "effective_seq")

    # Revert caregiver_authorizations (+3)
    op.drop_index("ix_caregiver_authorizations_expires_at", table_name="caregiver_authorizations")
    op.drop_constraint("fk_caregiver_authorizations_org_granted_by_user", "caregiver_authorizations", type_="foreignkey")
    op.drop_constraint("fk_caregiver_authorizations_org_caregiver_user", "caregiver_authorizations", type_="foreignkey")
    op.drop_constraint("fk_caregiver_authorizations_org_patient", "caregiver_authorizations", type_="foreignkey")
    op.drop_constraint("uq_caregiver_auth_org_patient_user_id", "caregiver_authorizations", type_="unique")
    op.drop_column("caregiver_authorizations", "delegation_notes")
    op.drop_column("caregiver_authorizations", "granted_by_user_id")
    op.drop_column("caregiver_authorizations", "expires_at")

    # Revert composite UNIQUE constraints added to existing parent tables
    op.drop_constraint("uq_safety_alerts_org_patient_id", "safety_surveillance_alerts", type_="unique")
    op.drop_constraint("uq_service_tickets_org_patient_id", "patient_service_tickets", type_="unique")
    op.drop_constraint("uq_workflow_tasks_org_patient_id", "workflow_tasks", type_="unique")
    op.drop_constraint("uq_lab_orders_org_patient_id", "lab_orders", type_="unique")
    op.drop_constraint("uq_encounters_org_patient_id", "encounters", type_="unique")
    op.drop_constraint("uq_users_org_id", "users", type_="unique")
    op.drop_constraint("uq_departments_org_id", "departments", type_="unique")
    op.drop_constraint("uq_patients_org_id", "patients", type_="unique")
