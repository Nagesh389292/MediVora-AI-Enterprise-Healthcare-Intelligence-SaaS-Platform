"""
Phase 4A.1 Isolated Database Schema, Tenant Isolation, Backfill, Deferred FK,
Idempotency, and Consent Append-Only Verification Suite.

Safety Rules:
- Runs exclusively against an isolated temporary scratch PostgreSQL database
  (`medivora_phase4a1_pytest_db`), NEVER `medivora_db` or `medivora_test_db`.
- Does NOT mutate `backend/app/models/all_models.py` or `Base.metadata`.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import BigInteger, Boolean, Column, DateTime, MetaData, String, Table, create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
ARCH_DIR = ROOT_DIR / "docs" / "architecture"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ARCH_DIR) not in sys.path:
    sys.path.insert(0, str(ARCH_DIR))

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
import phase4a_proposed_models as pm

ADMIN_DB_URL = "postgresql+asyncpg://medivora:medivora_secure_pass@127.0.0.1:5433/postgres"
SCRATCH_DB_NAME = "medivora_phase4a1_pytest_db"
SCRATCH_ASYNC_URL = f"postgresql+asyncpg://medivora:medivora_secure_pass@127.0.0.1:5433/{SCRATCH_DB_NAME}"


def _uid() -> str:
    return str(uuid.uuid4())


async def _recreate_scratch_db(db_name: str = SCRATCH_DB_NAME) -> None:
    admin_engine = create_async_engine(ADMIN_DB_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with admin_engine.connect() as conn:
        await conn.execute(
            text(
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{db_name}' AND pid <> pg_backend_pid();"
            )
        )
        await conn.execute(text(f"DROP DATABASE IF EXISTS {db_name};"))
        await conn.execute(text(f"CREATE DATABASE {db_name} OWNER medivora;"))
    await admin_engine.dispose()


async def _drop_scratch_db(db_name: str = SCRATCH_DB_NAME) -> None:
    admin_engine = create_async_engine(ADMIN_DB_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with admin_engine.connect() as conn:
        await conn.execute(
            text(
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{db_name}' AND pid <> pg_backend_pid();"
            )
        )
        await conn.execute(text(f"DROP DATABASE IF EXISTS {db_name};"))
    await admin_engine.dispose()


def _run_alembic(
    *args: str,
    db_url: str = SCRATCH_ASYNC_URL,
    approval_artifact: Union[str, Path, None] = None,
    extra_env: Optional[Dict[str, str]] = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    if approval_artifact:
        env["MEDIVORA_CONSENT_APPROVAL_ARTIFACT"] = str(approval_artifact)
    else:
        env.pop("MEDIVORA_CONSENT_APPROVAL_ARTIFACT", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["alembic", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=check,
    )


@pytest.fixture(scope="module")
def migrated_scratch_db():
    """Provision `medivora_phase4a1_pytest_db` at revision `7c5d9e3f2a1b` and clean up on exit."""
    asyncio.run(_recreate_scratch_db(SCRATCH_DB_NAME))
    _run_alembic("upgrade", "7c5d9e3f2a1b", db_url=SCRATCH_ASYNC_URL)
    yield SCRATCH_ASYNC_URL
    asyncio.run(_drop_scratch_db(SCRATCH_DB_NAME))


async def _truncate_all(engine) -> None:
    async with engine.begin() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version';"
                )
            )
        ).scalars().all()
        if rows:
            joined = ", ".join(f'"{r}"' for r in rows)
            await conn.execute(text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE;"))


async def _seed_two_tenants(conn) -> dict[str, dict[str, str]]:
    """Seed two independent hospital organizations with patients, users, encounters, rx items, and Phase 3.1 links."""
    now = datetime.now(timezone.utc)
    data: dict[str, dict[str, str]] = {}

    for label in ("A", "B"):
        org_id = _uid()
        dept_id = _uid()
        doc_id = _uid()
        nurse_id = _uid()
        cg_id = _uid()
        await conn.execute(
            text("INSERT INTO organizations (id, name, created_at) VALUES (:id, :name, :ts)"),
            {"id": org_id, "name": f"Hospital_{label}_{org_id[:6]}", "ts": now},
        )
        await conn.execute(
            text(
                "INSERT INTO departments (id, organization_id, name, code, department_type, created_at) "
                "VALUES (:id, :org, :name, :code, 'CLINICAL', :ts)"
            ),
            {"id": dept_id, "org": org_id, "name": f"Cardiology_{label}", "code": f"CARD_{label}_{dept_id[:4]}", "ts": now},
        )
        for uid_key, u_id, role in (
            ("doc_id", doc_id, "doctor"),
            ("nurse_id", nurse_id, "nurse"),
            ("cg_id", cg_id, "patient"),
        ):
            await conn.execute(
                text(
                    "INSERT INTO users (id, organization_id, email, full_name, role, hashed_password, is_active, created_at) "
                    "VALUES (:id, :org, :email, :fn, :role, :hp, true, :ts)"
                ),
                {
                    "id": u_id,
                    "org": org_id,
                    "email": f"{uid_key}_{label}_{u_id[:6]}@example.test",
                    "fn": f"{uid_key}_{label}",
                    "role": role,
                    "hp": "hashed_test",
                    "ts": now,
                },
            )

        p1_id = _uid()
        p2_id = _uid()
        for idx, pid in enumerate((p1_id, p2_id), start=1):
            await conn.execute(
                text(
                    "INSERT INTO patients (id, organization_id, mrn, first_name, last_name, date_of_birth, gender, created_at) "
                    "VALUES (:id, :org, :mrn, :fn, :ln, :dob, :g, :ts)"
                ),
                {
                    "id": pid,
                    "org": org_id,
                    "mrn": f"MRN-{label}{idx}-{pid[:8]}",
                    "fn": f"Patient{label}{idx}",
                    "ln": "Test",
                    "dob": "1985-01-01",
                    "g": "F",
                    "ts": now,
                },
            )

        enc1_id = _uid()
        enc2_id = _uid()
        for enc_id, pid in ((enc1_id, p1_id), (enc2_id, p2_id)):
            await conn.execute(
                text(
                    "INSERT INTO encounters (id, organization_id, patient_id, doctor_id, encounter_type, status, chief_complaint, started_at) "
                    "VALUES (:id, :org, :pid, :doc, 'OUTPATIENT', 'ACTIVE', 'Followup', :ts)"
                ),
                {"id": enc_id, "org": org_id, "pid": pid, "doc": doc_id, "ts": now},
            )

        rx1_id, rx2_id = _uid(), _uid()
        rx_item1_id, rx_item2_id = _uid(), _uid()
        for rx_id, item_id, pid, enc_id in (
            (rx1_id, rx_item1_id, p1_id, enc1_id),
            (rx2_id, rx_item2_id, p2_id, enc2_id),
        ):
            await conn.execute(
                text(
                    "INSERT INTO prescriptions (id, encounter_id, patient_id, doctor_id, status, signed_at) "
                    "VALUES (:id, :enc, :pid, :doc, 'ACTIVE', :ts)"
                ),
                {"id": rx_id, "enc": enc_id, "pid": pid, "doc": doc_id, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO prescription_items (id, prescription_id, medication_name, dosage, frequency, duration_days) "
                    "VALUES (:id, :rx, 'Metformin', '500mg', 'BID', 30)"
                ),
                {"id": item_id, "rx": rx_id},
            )

        task1_id, task2_id = _uid(), _uid()
        ticket1_id, ticket2_id = _uid(), _uid()
        alert1_id, alert2_id = _uid(), _uid()
        lab1_id, lab2_id = _uid(), _uid()
        fu1_id, fu2_id = _uid(), _uid()
        pdi1_id, pdi2_id = _uid(), _uid()
        cg_auth1_id, cg_auth2_id = _uid(), _uid()
        for pid, enc_id, tid, tkid, alid, loid, fuid, pdi_id, cga_id in (
            (p1_id, enc1_id, task1_id, ticket1_id, alert1_id, lab1_id, fu1_id, pdi1_id, cg_auth1_id),
            (p2_id, enc2_id, task2_id, ticket2_id, alert2_id, lab2_id, fu2_id, pdi2_id, cg_auth2_id),
        ):
            await conn.execute(
                text(
                    "INSERT INTO workflow_tasks (id, organization_id, patient_id, encounter_id, workflow_type, stage, title, assigned_role, status, created_at) "
                    "VALUES (:id, :org, :pid, :enc, 'FOLLOWUP', 'REVIEW', 'Task', 'nurse', 'OPEN', :ts)"
                ),
                {"id": tid, "org": org_id, "pid": pid, "enc": enc_id, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO patient_service_tickets (id, organization_id, patient_id, category, description, status, priority, created_at) "
                    "VALUES (:id, :org, :pid, 'CLINICAL', 'Desc', 'OPEN', 'HIGH', :ts)"
                ),
                {"id": tkid, "org": org_id, "pid": pid, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO safety_surveillance_alerts (id, organization_id, patient_id, alert_category, severity, trigger_features, status, created_at) "
                    "VALUES (:id, :org, :pid, 'SYMPTOM', 'HIGH', '{\"reason\":\"test\"}'::json, 'OPEN', :ts)"
                ),
                {"id": alid, "org": org_id, "pid": pid, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO lab_orders (id, organization_id, encounter_id, patient_id, ordered_by, status, order_date) "
                    "VALUES (:id, :org, :enc, :pid, :doc, 'ORDERED', :ts)"
                ),
                {"id": loid, "org": org_id, "enc": enc_id, "pid": pid, "doc": doc_id, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO pending_result_follow_ups (id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
                    "VALUES (:id, :org, :pid, :enc, :lo, 'Troponin', :doc, 'PENDING', 'CRITICAL', false, :ts)"
                ),
                {"id": fuid, "org": org_id, "pid": pid, "enc": enc_id, "lo": loid, "doc": doc_id, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO patient_discharge_instructions "
                    "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, created_at) "
                    "VALUES (:id, :org, :pid, :enc, 'Rest well', '[]'::json, '[]'::json, 'Follow up in 7 days', :ts)"
                ),
                {"id": pdi_id, "org": org_id, "pid": pid, "enc": enc_id, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO caregiver_authorizations (id, organization_id, patient_id, caregiver_user_id, relationship_type, permissions, is_active, authorized_at) "
                    "VALUES (:id, :org, :pid, :cg, 'SPOUSE', 'VIEW_INSTRUCTIONS', true, :ts)"
                ),
                {"id": cga_id, "org": org_id, "pid": pid, "cg": cg_id, "ts": now},
            )

        data[label] = {
            "org_id": org_id,
            "dept_id": dept_id,
            "doc_id": doc_id,
            "nurse_id": nurse_id,
            "cg_id": cg_id,
            "p1_id": p1_id,
            "p2_id": p2_id,
            "enc1_id": enc1_id,
            "enc2_id": enc2_id,
            "rx_item1_id": rx_item1_id,
            "rx_item2_id": rx_item2_id,
            "task1_id": task1_id,
            "task2_id": task2_id,
            "ticket1_id": ticket1_id,
            "ticket2_id": ticket2_id,
            "alert1_id": alert1_id,
            "alert2_id": alert2_id,
            "lab1_id": lab1_id,
            "lab2_id": lab2_id,
            "fu1_id": fu1_id,
            "fu2_id": fu2_id,
            "pdi1_id": pdi1_id,
            "pdi2_id": pdi2_id,
            "cg_auth1_id": cg_auth1_id,
            "cg_auth2_id": cg_auth2_id,
        }
    return data


_POST_PHASE4A_TABLES = {
    "ml_models",
    "ml_model_versions",
    "ml_model_approvals",
    "ml_feature_definitions",
    "ml_prediction_logs",
    "clinical_prediction_reviews",
    "ml_ground_truth_outcomes",
    "ml_drift_metrics",
    "clinical_followup_evidence_records",
    "workforce_capacity_scenarios",
    "break_glass_access_grants",
    "patient_data_deletion_requests",
    "integration_endpoints",
    "external_identifier_mappings",
    "interoperability_message_events",
    "fhir_resource_versions",
    "terminology_mapping_records",
    "system_telemetry_events",
    # Phase 7 SaaS tables
    "billing_invoices",
    "feature_entitlements",
    "payment_events",
    "plan_versions",
    "platform_audit_logs",
    "subscription_events",
    "subscription_plans",
    "support_tickets",
    "tenant_branding",
    "tenant_offboarding_requests",
    "tenant_subscriptions",
    "usage_events",
    "usage_quotas",
}

_POST_PHASE4A_COLUMNS = {
    ("users", "oidc_subject"),
    ("users", "session_revoked_after"),
    ("audit_logs", "prev_event_hash"),
    ("audit_logs", "event_hash"),
    ("revoked_tokens", "organization_id"),
    ("revoked_tokens", "token_family_id"),
}


@pytest.mark.asyncio
async def test_orm_to_migration_zero_metadata_diff(migrated_scratch_db: str) -> None:
    """Verify build_combined_phase4a_review_metadata() has exact 0 diff against live upgraded PostgreSQL DB."""
    combined_md = pm.build_combined_phase4a_review_metadata()
    for tname in _POST_PHASE4A_TABLES:
        tbl = combined_md.tables.get(tname)
        if tbl is not None:
            combined_md.remove(tbl)
    for tname, col_name in _POST_PHASE4A_COLUMNS:
        tbl = combined_md.tables.get(tname)
        if tbl is not None:
            for ix in [i for i in list(tbl.indexes) if any(c.name == col_name for c in i.columns)]:
                tbl.indexes.discard(ix)
            col = tbl.columns.get(col_name)
            if col is not None:
                tbl._columns.remove(col)
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    async with engine.connect() as conn:
        diffs = await conn.run_sync(lambda sc: compare_metadata(MigrationContext.configure(sc), combined_md))
        naive = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_schema='public' AND data_type = 'timestamp without time zone';"
                )
            )
        ).scalar_one()
    await engine.dispose()
    assert diffs == []
    assert naive == 0


@pytest.mark.asyncio
async def test_tenant_and_patient_isolation_across_phase4_tables(migrated_scratch_db: str) -> None:
    """Verify PostgreSQL composite FKs and prescription triggers block cross-org and cross-patient links."""
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    await _truncate_all(engine)
    now = datetime.now(timezone.utc)

    async with engine.begin() as conn:
        tenants = await _seed_two_tenants(conn)
        A, B = tenants["A"], tenants["B"]

        # Valid parent Phase 4 fixtures for Org A (Patient A1) and Org B (Patient B1)
        prof_a, prof_b = _uid(), _uid()
        gov_a, gov_b = _uid(), _uid()
        instr_a1, instr_a2, instr_b1 = _uid(), _uid(), _uid()
        chk_a1, chk_a2 = _uid(), _uid()
        esc_a1, esc_a2 = _uid(), _uid()
        tpl_a, tpl_b = _uid(), _uid()
        asgn_a1, asgn_a2 = _uid(), _uid()
        sched_a1, sched_a2 = _uid(), _uid()
        outbox_a1, outbox_a2 = _uid(), _uid()

        for org_id, pid, doc_id in ((A["org_id"], prof_a, A["doc_id"]), (B["org_id"], prof_b, B["doc_id"])):
            await conn.execute(
                text(
                    "INSERT INTO hospital_emergency_profiles "
                    "(id, organization_id, jurisdiction_code, primary_emergency_number, er_routing_path, "
                    "localized_emergency_banners_json, emergency_trigger_keywords_json, updated_by_user_id, created_at, updated_at) "
                    "VALUES (:id, :org, 'IN', '112', '/er', '{\"en\":\"Call 112\"}'::json, '[\"chest pain\"]'::json, :u, :ts, :ts)"
                ),
                {"id": pid, "org": org_id, "u": doc_id, "ts": now},
            )
        for org_id, gid, doc_id, code in (
            (A["org_id"], gov_a, A["doc_id"], "POL_A"),
            (B["org_id"], gov_b, B["doc_id"], "POL_B"),
        ):
            await conn.execute(
                text(
                    "INSERT INTO clinical_governance_policies "
                    "(id, organization_id, policy_code, nurse_allowed_categories_json, nurse_competency_user_ids_json, "
                    "clinical_board_approved_by, created_at) "
                    "VALUES (:id, :org, :code, '[\"GENERAL\"]'::json, '[]'::json, :u, :ts)"
                ),
                {"id": gid, "org": org_id, "code": code, "u": doc_id, "ts": now},
            )
        for iid, org_id, pat_id, enc_id, dept_id, prof_id, doc_id in (
            (instr_a1, A["org_id"], A["p1_id"], A["enc1_id"], A["dept_id"], prof_a, A["doc_id"]),
            (instr_a2, A["org_id"], A["p2_id"], A["enc2_id"], A["dept_id"], prof_a, A["doc_id"]),
            (instr_b1, B["org_id"], B["p1_id"], B["enc1_id"], B["dept_id"], prof_b, B["doc_id"]),
        ):
            await conn.execute(
                text(
                    "INSERT INTO patient_instructions "
                    "(id, organization_id, patient_id, encounter_id, instruction_series_id, version_number, "
                    "instruction_scope, template_category, clinical_content_classification, applicable_domains_json, "
                    "emergency_profile_id, responsible_department_id, author_user_id, condition_summary_plain, "
                    "follow_up_summary, warning_signs_json, source_content_hash, created_at) "
                    "VALUES (:id, :org, :pid, :enc, :sid, 1, 'DISCHARGE', 'GENERAL', 'ROUTINE', '[\"MEDS\"]'::json, "
                    ":prof, :dept, :doc, 'Summary', 'Followup', '[]'::json, 'hash', :ts)"
                ),
                {
                    "id": iid,
                    "org": org_id,
                    "pid": pat_id,
                    "enc": enc_id,
                    "sid": _uid(),
                    "prof": prof_id,
                    "dept": dept_id,
                    "doc": doc_id,
                    "ts": now,
                },
            )
        for cid, pat_id, iid in ((chk_a1, A["p1_id"], instr_a1), (chk_a2, A["p2_id"], instr_a2)):
            await conn.execute(
                text(
                    "INSERT INTO patient_understanding_checks "
                    "(id, organization_id, patient_id, patient_instruction_id, instruction_version_number, "
                    "actor_user_id, actor_role, overall_status, domain_applicability_json, domain_responses_json, created_at, updated_at) "
                    "VALUES (:id, :org, :pid, :iid, 1, :actor, 'patient', 'VIEWED', '{}'::json, '{}'::json, :ts, :ts)"
                ),
                {"id": cid, "org": A["org_id"], "pid": pat_id, "iid": iid, "actor": A["cg_id"], "ts": now},
            )
        for eid, pat_id in ((esc_a1, A["p1_id"]), (esc_a2, A["p2_id"])):
            await conn.execute(
                text(
                    "INSERT INTO care_escalations "
                    "(id, organization_id, patient_id, escalation_type, severity, reason_summary, created_at) "
                    "VALUES (:id, :org, :pid, 'CONFUSION', 'HIGH', 'Need callback', :ts)"
                ),
                {"id": eid, "org": A["org_id"], "pid": pat_id, "ts": now},
            )
        for tid, org_id, dept_id, code in ((tpl_a, A["org_id"], A["dept_id"], "TPL_A"), (tpl_b, B["org_id"], B["dept_id"], "TPL_B")):
            await conn.execute(
                text(
                    "INSERT INTO recovery_questionnaire_templates "
                    "(id, organization_id, department_id, template_code, title, specialty, questions_json, escalations_config_json, created_at) "
                    "VALUES (:id, :org, :dept, :code, 'Recovery', 'Cardiology', '[]'::json, '{}'::json, :ts)"
                ),
                {"id": tid, "org": org_id, "dept": dept_id, "code": code, "ts": now},
            )
        for aid, pat_id in ((asgn_a1, A["p1_id"]), (asgn_a2, A["p2_id"])):
            await conn.execute(
                text(
                    "INSERT INTO recovery_checkin_assignments "
                    "(id, organization_id, patient_id, template_id, assigned_by_user_id, created_at) "
                    "VALUES (:id, :org, :pid, :tpl, :doc, :ts)"
                ),
                {"id": aid, "org": A["org_id"], "pid": pat_id, "tpl": tpl_a, "doc": A["doc_id"], "ts": now},
            )
        for sid, pat_id, rxi_id in ((sched_a1, A["p1_id"], A["rx_item1_id"]), (sched_a2, A["p2_id"], A["rx_item2_id"])):
            await conn.execute(
                text(
                    "INSERT INTO medication_reminder_schedules "
                    "(id, organization_id, patient_id, prescription_item_id, owner_user_id, reminder_times_json, created_at, updated_at) "
                    "VALUES (:id, :org, :pid, :rxi, :owner, '[\"08:00\"]'::json, :ts, :ts)"
                ),
                {"id": sid, "org": A["org_id"], "pid": pat_id, "rxi": rxi_id, "owner": A["cg_id"], "ts": now},
            )
        for oid, pat_id in ((outbox_a1, A["p1_id"]), (outbox_a2, A["p2_id"])):
            await conn.execute(
                text(
                    "INSERT INTO notification_outbox "
                    "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                    "source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
                    "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                    "VALUES (:id, :org, :pid, :ikey, :pkey, 'INSTR', 'patient_instructions', :pid, 'IN_APP', 'IN_APP', :rcpt, "
                    "'/companion/instructions/1', 'New care instruction available', false, :ts, :ts, :ts)"
                ),
                {
                    "id": oid,
                    "org": A["org_id"],
                    "pid": pat_id,
                    "ikey": f"idem-{oid}",
                    "pkey": f"pidem-{oid}",
                    "rcpt": A["cg_id"],
                    "ts": now,
                },
            )

        # Matching valid prescription_item link must succeed
        item_ok_id = _uid()
        await conn.execute(
            text(
                "INSERT INTO patient_instruction_items "
                "(id, organization_id, patient_instruction_id, item_type, title, plain_language_text, prescription_item_id, created_at) "
                "VALUES (:id, :org, :iid, 'MEDICATION', 'Metformin', 'Take with meal', :rxi, :ts)"
            ),
            {"id": item_ok_id, "org": A["org_id"], "iid": instr_a1, "rxi": A["rx_item1_id"], "ts": now},
        )
        # Matching org-level (patient_id=NULL, link FKs=NULL) outbox must succeed
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, NULL, :ikey, :pkey, 'ORG_ALERT', 'clinical_governance_policies', :gov, 'IN_APP', 'IN_APP', :rcpt, "
                "'/governance/policies/1', 'Policy update posted', false, :ts, :ts, :ts)"
            ),
            {
                "id": _uid(),
                "org": A["org_id"],
                "ikey": f"org-idem-{_uid()}",
                "pkey": f"org-pidem-{_uid()}",
                "gov": gov_a,
                "rcpt": A["doc_id"],
                "ts": now,
            },
        )

    async def assert_rejected(sql: str, params: dict) -> None:
        async with engine.begin() as c:
            with pytest.raises((IntegrityError, DBAPIError)):
                await c.execute(text(sql), params)

    # 1. Cross-org patient / department / user / policy rejections
    await assert_rejected(
        "INSERT INTO hospital_emergency_profiles "
        "(id, organization_id, department_id, jurisdiction_code, primary_emergency_number, er_routing_path, "
        "localized_emergency_banners_json, emergency_trigger_keywords_json, created_at, updated_at) "
        "VALUES (:id, :org, :dept, 'IN', '112', '/er', '{}'::json, '[]'::json, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "dept": B["dept_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_instructions "
        "(id, organization_id, patient_id, instruction_series_id, version_number, instruction_scope, "
        "template_category, clinical_content_classification, applicable_domains_json, author_user_id, "
        "condition_summary_plain, follow_up_summary, warning_signs_json, source_content_hash, created_at) "
        "VALUES (:id, :org, :pid, :sid, 1, 'DISCHARGE', 'GEN', 'ROUTINE', '[]'::json, :doc, 'S', 'F', '[]'::json, 'h', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": B["p1_id"], "sid": _uid(), "doc": A["doc_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_instructions "
        "(id, organization_id, patient_id, encounter_id, instruction_series_id, version_number, instruction_scope, "
        "template_category, clinical_content_classification, applicable_domains_json, author_user_id, "
        "condition_summary_plain, follow_up_summary, warning_signs_json, source_content_hash, created_at) "
        "VALUES (:id, :org, :pid, :enc, :sid, 1, 'DISCHARGE', 'GEN', 'ROUTINE', '[]'::json, :doc, 'S', 'F', '[]'::json, 'h', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc2_id"], "sid": _uid(), "doc": A["doc_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_instruction_items "
        "(id, organization_id, patient_instruction_id, item_type, title, plain_language_text, prescription_item_id, created_at) "
        "VALUES (:id, :org, :iid, 'MEDICATION', 'Rx', 'Text', :rxi, :ts)",
        {"id": _uid(), "org": A["org_id"], "iid": instr_a1, "rxi": A["rx_item2_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_instruction_items "
        "(id, organization_id, patient_instruction_id, item_type, title, plain_language_text, prescription_item_id, created_at) "
        "VALUES (:id, :org, :iid, 'MEDICATION', 'Rx', 'Text', :rxi, :ts)",
        {"id": _uid(), "org": A["org_id"], "iid": instr_a1, "rxi": B["rx_item1_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO instruction_translations "
        "(id, organization_id, patient_instruction_id, authored_by_user_id, template_classification_status, "
        "target_language, instruction_version_number, source_content_hash, translated_title, translated_summary, "
        "translated_items_json, translated_content_hash, governance_policy_id, preserved_tokens_json, created_at, updated_at) "
        "VALUES (:id, :org, :iid, :auth, 'SAFE', 'hi', 1, 'h1', 'T', 'S', '[]'::json, 'h2', :gov, '[]'::json, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "iid": instr_a1, "auth": A["doc_id"], "gov": gov_b, "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_understanding_checks "
        "(id, organization_id, patient_id, patient_instruction_id, instruction_version_number, actor_user_id, "
        "actor_role, overall_status, domain_applicability_json, domain_responses_json, created_at, updated_at) "
        "VALUES (:id, :org, :pid, :iid, 1, :actor, 'patient', 'VIEWED', '{}'::json, '{}'::json, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "iid": instr_a2, "actor": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO care_escalations "
        "(id, organization_id, patient_id, pending_result_followup_id, escalation_type, severity, reason_summary, created_at) "
        "VALUES (:id, :org, :pid, :fu, 'RESULT', 'HIGH', 'Mismatch followup', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "fu": A["fu2_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO care_companion_interactions "
        "(id, organization_id, patient_id, actor_user_id, actor_role, query_text, response_text, source_category, patient_instruction_id, created_at) "
        "VALUES (:id, :org, :pid, :actor, 'patient', 'q', 'a', 'INSTR', :iid, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "actor": A["cg_id"], "iid": instr_a2, "ts": now},
    )
    await assert_rejected(
        "INSERT INTO notification_outbox "
        "(id, organization_id, patient_id, patient_instruction_id, idempotency_key, provider_idempotency_key, "
        "event_type, source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
        "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
        "VALUES (:id, :org, NULL, :iid, :ik, :pk, 'INSTR', 'patient_instructions', :iid, 'IN_APP', 'IN_APP', :rcpt, "
        "'/x', 'Preview', false, :ts, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "iid": instr_a1, "ik": _uid(), "pk": _uid(), "rcpt": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO notification_outbox "
        "(id, organization_id, patient_id, patient_instruction_id, idempotency_key, provider_idempotency_key, "
        "event_type, source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
        "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
        "VALUES (:id, :org, :pid, :iid, :ik, :pk, 'INSTR', 'patient_instructions', :iid, 'IN_APP', 'IN_APP', :rcpt, "
        "'/x', 'Preview', false, :ts, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "iid": instr_a2, "ik": _uid(), "pk": _uid(), "rcpt": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 1, 'TWILIO', 'SENT', :ts)",
        {"id": _uid(), "org": B["org_id"], "oid": outbox_a1, "ts": now},
    )
    await assert_rejected(
        "INSERT INTO patient_contact_outreach_logs "
        "(id, organization_id, patient_id, outbox_id, channel, caller_user_id, caller_role, recipient_type, "
        "recipient_user_id, verification_method, outcome, summary_note, contacted_at, created_at) "
        "VALUES (:id, :org, :pid, :oid, 'PHONE', :doc, 'doctor', 'PATIENT', :cg, 'DOB', 'CONTACT_CONFIRMED_PHONE', 'Note', :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "oid": outbox_a2, "doc": A["doc_id"], "cg": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO caregiver_activity_records "
        "(id, organization_id, patient_id, caregiver_authorization_id, caregiver_user_id, activity_type, "
        "target_entity_type, target_entity_id, permission_scope_used, recorded_at) "
        "VALUES (:id, :org, :pid, :cga, :cg, 'VIEW', 'patient_instructions', :tgt, 'VIEW_INSTRUCTIONS', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "cga": A["cg_auth2_id"], "cg": A["cg_id"], "tgt": instr_a1, "ts": now},
    )
    await assert_rejected(
        "INSERT INTO medication_reminder_schedules "
        "(id, organization_id, patient_id, prescription_item_id, owner_user_id, reminder_times_json, created_at, updated_at) "
        "VALUES (:id, :org, :pid, :rxi, :owner, '[\"08:00\"]'::json, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rxi": A["rx_item2_id"], "owner": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO medication_dose_logs "
        "(id, organization_id, patient_id, prescription_item_id, reminder_schedule_id, logged_by_user_id, "
        "logged_by_role, attribution_source, status, logged_at) "
        "VALUES (:id, :org, :pid, :rxi, :sched, :u, 'patient', 'PATIENT_CONFIRMED', 'TAKEN', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rxi": A["rx_item1_id"], "sched": sched_a2, "u": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO medication_dose_logs "
        "(id, organization_id, patient_id, prescription_item_id, reminder_schedule_id, logged_by_user_id, "
        "logged_by_role, attribution_source, status, logged_at) "
        "VALUES (:id, :org, :pid, :rxi, NULL, :u, 'patient', 'PATIENT_CONFIRMED', 'TAKEN', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rxi": A["rx_item2_id"], "u": A["cg_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO recovery_checkin_assignments "
        "(id, organization_id, patient_id, template_id, assigned_by_user_id, created_at) "
        "VALUES (:id, :org, :pid, :tpl, :doc, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "tpl": tpl_b, "doc": A["doc_id"], "ts": now},
    )
    await assert_rejected(
        "INSERT INTO recovery_checkin_submissions "
        "(id, organization_id, patient_id, assignment_id, submitted_by_user_id, submitted_by_role, "
        "attribution_source, answers_json, triage_outcome, submitted_at) "
        "VALUES (:id, :org, :pid, :asgn, :u, 'patient', 'PATIENT_CONFIRMED', '{}'::json, 'OK', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "asgn": asgn_a2, "u": A["cg_id"], "ts": now},
    )

    # Issue A: Negative tests for clinical relationship isolation on existing tables
    # 1. patient_discharge_instructions cross-patient encounter (A/p1 referencing A/enc2)
    await assert_rejected(
        "INSERT INTO patient_discharge_instructions "
        "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, created_at) "
        "VALUES (:id, :org, :pid, :enc, 'Rest', '[]'::json, '[]'::json, 'Follow up', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc2_id"], "ts": now},
    )
    # 2. patient_discharge_instructions cross-tenant encounter (A/p1 referencing B/enc1)
    await assert_rejected(
        "INSERT INTO patient_discharge_instructions "
        "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, created_at) "
        "VALUES (:id, :org, :pid, :enc, 'Rest', '[]'::json, '[]'::json, 'Follow up', :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": B["enc1_id"], "ts": now},
    )
    # 3. pending_result_follow_ups cross-patient encounter (A/p1 referencing A/enc2)
    await assert_rejected(
        "INSERT INTO pending_result_follow_ups "
        "(id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
        "VALUES (:id, :org, :pid, :enc, :lo, 'CBC', :doc, 'PENDING', 'ROUTINE', false, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc2_id"], "lo": A["lab1_id"], "doc": A["doc_id"], "ts": now},
    )
    # 4. pending_result_follow_ups cross-patient lab order (A/p1 referencing A/lab2)
    await assert_rejected(
        "INSERT INTO pending_result_follow_ups "
        "(id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
        "VALUES (:id, :org, :pid, :enc, :lo, 'CBC', :doc, 'PENDING', 'ROUTINE', false, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "lo": A["lab2_id"], "doc": A["doc_id"], "ts": now},
    )
    # 5. pending_result_follow_ups cross-tenant lab order (A/p1 referencing B/lab1)
    await assert_rejected(
        "INSERT INTO pending_result_follow_ups "
        "(id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
        "VALUES (:id, :org, :pid, :enc, :lo, 'CBC', :doc, 'PENDING', 'ROUTINE', false, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "lo": B["lab1_id"], "doc": A["doc_id"], "ts": now},
    )
    # 6. pending_result_follow_ups cross-tenant ordering doctor (A referencing B/doc)
    await assert_rejected(
        "INSERT INTO pending_result_follow_ups "
        "(id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
        "VALUES (:id, :org, :pid, :enc, :lo, 'CBC', :doc, 'PENDING', 'ROUTINE', false, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "lo": A["lab1_id"], "doc": B["doc_id"], "ts": now},
    )
    # 7. Valid matching inserts into patient_discharge_instructions and pending_result_follow_ups must succeed
    async with engine.begin() as c:
        await c.execute(
            text(
                "INSERT INTO patient_discharge_instructions "
                "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, created_at) "
                "VALUES (:id, :org, :pid, :enc, 'Valid', '[]'::json, '[]'::json, 'Valid', :ts)"
            ),
            {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "ts": now},
        )
        await c.execute(
            text(
                "INSERT INTO pending_result_follow_ups "
                "(id, organization_id, patient_id, encounter_id, lab_order_id, test_name, ordering_doctor_id, status, urgency, patient_notified, created_at) "
                "VALUES (:id, :org, :pid, :enc, :lo, 'Valid Lab', :doc, 'PENDING', 'ROUTINE', false, :ts)"
            ),
            {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "lo": A["lab1_id"], "doc": A["doc_id"], "ts": now},
        )
    await engine.dispose()


@pytest.mark.asyncio
async def test_historical_understanding_state_backfill_and_constraints(migrated_scratch_db: str) -> None:
    """Verify legacy FALSE does NOT become VIEWED, defaults to NOT_RECORDED, and CHECKs enforce valid states."""
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    await _truncate_all(engine)

    # Step down to 6f4e8d2a1c0b so we can seed real Phase 3.1 rows
    _run_alembic("downgrade", "6f4e8d2a1c0b", db_url=migrated_scratch_db)
    now = datetime.now(timezone.utc)
    pdi_true_id, pdi_false_id, pdi_null_id = _uid(), _uid(), _uid()

    try:
        async with engine.begin() as conn:
            tenants = await _seed_two_tenants(conn)
            A = tenants["A"]
            await conn.execute(
                text("UPDATE patient_discharge_instructions SET patient_understood = true WHERE id = :id"),
                {"id": A["pdi1_id"]},
            )
            pdi_true_id = A["pdi1_id"]
            await conn.execute(
                text("UPDATE patient_discharge_instructions SET patient_understood = false WHERE id = :id"),
                {"id": A["pdi2_id"]},
            )
            pdi_false_id = A["pdi2_id"]
            await conn.execute(
                text(
                    "INSERT INTO patient_discharge_instructions "
                    "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, patient_understood, created_at) "
                    "VALUES (:id, :org, :pid, :enc, 'Null state row', '[]'::json, '[]'::json, 'Follow up', NULL, :ts)"
                ),
                {"id": pdi_null_id, "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "ts": now},
            )
            # Clear caregiver_authorizations so consent preflight guard does not block this backfill test
            await conn.execute(text("DELETE FROM caregiver_authorizations;"))
    finally:
        # Upgrade back to 7c5d9e3f2a1b so later tests never see 6f4e8d2a1c0b
        _run_alembic("upgrade", "7c5d9e3f2a1b", db_url=migrated_scratch_db)

    async with engine.begin() as conn:
        rows = {
            r.id: r.understanding_status
            for r in (
                await conn.execute(
                    text("SELECT id, understanding_status FROM patient_discharge_instructions")
                )
            ).all()
        }
        assert rows[pdi_true_id] == "ACKNOWLEDGED"
        assert rows[pdi_false_id] == "NOT_CONFIRMED"
        assert rows[pdi_false_id] != "VIEWED"
        assert rows[pdi_null_id] == "NOT_RECORDED"

        # Verify default value when inserted without understanding_status
        pdi_default_id = _uid()
        await conn.execute(
            text(
                "INSERT INTO patient_discharge_instructions "
                "(id, organization_id, patient_id, encounter_id, condition_summary_plain, warning_signs_json, medication_schedule_json, follow_up_instructions, created_at) "
                "VALUES (:id, :org, :pid, :enc, 'Default check', '[]'::json, '[]'::json, 'Follow up', :ts)"
            ),
            {"id": pdi_default_id, "org": A["org_id"], "pid": A["p1_id"], "enc": A["enc1_id"], "ts": now},
        )
        default_status = (
            await conn.execute(
                text("SELECT understanding_status FROM patient_discharge_instructions WHERE id = :id"),
                {"id": pdi_default_id},
            )
        ).scalar_one()
        assert default_status == "NOT_RECORDED"

        # Verify all 7 canonical states pass CHECK
        for state in (
            "NOT_RECORDED",
            "NOT_CONFIRMED",
            "VIEWED",
            "ACKNOWLEDGED",
            "UNDERSTANDING_CONFIRMED",
            "ASSISTANCE_REQUESTED",
            "CLARIFICATION_PROVIDED",
        ):
            await conn.execute(
                text("UPDATE patient_discharge_instructions SET understanding_status = :s WHERE id = :id"),
                {"s": state, "id": pdi_default_id},
            )

    # Invalid state must fail CHECK constraint
    async with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            await conn.execute(
                text("UPDATE patient_discharge_instructions SET understanding_status = 'INVALID_STATE' WHERE id = :id"),
                {"id": pdi_default_id},
            )

    await engine.dispose()


@pytest.mark.asyncio
async def test_deferred_fk_patient_instructions_latest_outbox(migrated_scratch_db: str) -> None:
    """Verify fk_patient_instructions_latest_outbox is DEFERRABLE INITIALLY DEFERRED & checks tenant/patient at COMMIT."""
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    await _truncate_all(engine)
    now = datetime.now(timezone.utc)

    async with engine.begin() as conn:
        meta = (
            await conn.execute(
                text(
                    "SELECT conname, condeferrable, condeferred FROM pg_constraint "
                    "WHERE conname = 'fk_patient_instructions_latest_outbox';"
                )
            )
        ).mappings().one()
        assert meta["condeferrable"] is True
        assert meta["condeferred"] is True

        tenants = await _seed_two_tenants(conn)
        A = tenants["A"]

        # Transaction 1: Out-of-order circular insert commits when org + patient match
        instr_id = _uid()
        outbox_id = _uid()
        await conn.execute(
            text(
                "INSERT INTO patient_instructions "
                "(id, organization_id, patient_id, instruction_series_id, version_number, instruction_scope, "
                "template_category, clinical_content_classification, applicable_domains_json, author_user_id, "
                "condition_summary_plain, follow_up_summary, warning_signs_json, source_content_hash, "
                "latest_notification_outbox_id, created_at) "
                "VALUES (:iid, :org, :pid, :sid, 1, 'DISCHARGE', 'GEN', 'ROUTINE', '[]'::json, :doc, "
                "'Summary', 'Followup', '[]'::json, 'h', :oid, :ts)"
            ),
            {"iid": instr_id, "org": A["org_id"], "pid": A["p1_id"], "sid": _uid(), "doc": A["doc_id"], "oid": outbox_id, "ts": now},
        )
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, patient_instruction_id, idempotency_key, provider_idempotency_key, "
                "event_type, source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:oid, :org, :pid, :iid, :ik, :pk, 'INSTR', 'patient_instructions', :iid, 'IN_APP', 'IN_APP', :rcpt, "
                "'/companion/instructions/1', 'Care update ready', false, :ts, :ts, :ts)"
            ),
            {
                "oid": outbox_id,
                "org": A["org_id"],
                "pid": A["p1_id"],
                "iid": instr_id,
                "ik": _uid(),
                "pk": _uid(),
                "rcpt": A["cg_id"],
                "ts": now,
            },
        )

    # Transaction 2: Mismatched patient outbox fails at COMMIT
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            bad_instr = _uid()
            other_outbox = _uid()
            await conn.execute(
                text(
                    "INSERT INTO patient_instructions "
                    "(id, organization_id, patient_id, instruction_series_id, version_number, instruction_scope, "
                    "template_category, clinical_content_classification, applicable_domains_json, author_user_id, "
                    "condition_summary_plain, follow_up_summary, warning_signs_json, source_content_hash, "
                    "latest_notification_outbox_id, created_at) "
                    "VALUES (:iid, :org, :pid, :sid, 1, 'DISCHARGE', 'GEN', 'ROUTINE', '[]'::json, :doc, "
                    "'Summary', 'Followup', '[]'::json, 'h', :oid, :ts)"
                ),
                {"iid": bad_instr, "org": A["org_id"], "pid": A["p1_id"], "sid": _uid(), "doc": A["doc_id"], "oid": other_outbox, "ts": now},
            )
            await conn.execute(
                text(
                    "INSERT INTO notification_outbox "
                    "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, "
                    "event_type, source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
                    "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                    "VALUES (:oid, :org, :p2, :ik, :pk, 'INSTR', 'patients', :p2, 'IN_APP', 'IN_APP', :rcpt, "
                    "'/companion/instructions/2', 'Care update ready', false, :ts, :ts, :ts)"
                ),
                {"oid": other_outbox, "org": A["org_id"], "p2": A["p2_id"], "ik": _uid(), "pk": _uid(), "rcpt": A["cg_id"], "ts": now},
            )

    await engine.dispose()


@pytest.mark.asyncio
async def test_notification_idempotency_attempts_and_zero_phi(migrated_scratch_db: str) -> None:
    """Verify outbox idempotency keys, org-scoped provider idempotency, FK bindings to outbox identity,
    attempt uniqueness, webhook dedupe per org/account, uncertain reconciliation, and zero-PHI."""
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    await _truncate_all(engine)
    now = datetime.now(timezone.utc)

    async with engine.begin() as conn:
        tenants = await _seed_two_tenants(conn)
        A = tenants["A"]
        B = tenants["B"]

        oid = _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, provider_account_id, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, :pid, 'idem-1', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', 'DEFAULT', :rcpt, "
                "'/companion/meds', 'Medication reminder ready', false, :ts, :ts, :ts)"
            ),
            {"id": oid, "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
        )

        # Test A: Two different orgs using provider_name=TWILIO, provider_account_id=DEFAULT, channel=SMS
        # and same provider_idempotency_key do NOT collide!
        oid_b = _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, provider_account_id, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, :pid, 'idem-b1', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', 'DEFAULT', :rcpt, "
                "'/companion/meds', 'Medication reminder ready', false, :ts, :ts, :ts)"
            ),
            {"id": oid_b, "org": B["org_id"], "pid": B["p1_id"], "rcpt": B["cg_id"], "ts": now},
        )

        # Same provider_idempotency_key across a DIFFERENT channel is permitted
        oid_email = _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, :pid, 'idem-2', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'EMAIL', 'TWILIO', :rcpt, "
                "'/companion/meds', 'Medication reminder ready', false, :ts, :ts, :ts)"
            ),
            {"id": oid_email, "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
        )

        # Same channel ('SMS') and same provider_idempotency_key with a DIFFERENT provider_name ('AWS_SNS') is permitted
        oid_diff_provider = _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, provider_account_id, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, :pid, 'idem-3', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'SMS', 'AWS_SNS', 'DEFAULT', :rcpt, "
                "'/companion/meds', 'Medication reminder ready', false, :ts, :ts, :ts)"
            ),
            {"id": oid_diff_provider, "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
        )

        # Same provider_name ('TWILIO'), channel ('SMS'), and provider_idempotency_key across a
        # DIFFERENT provider_account_id ('ORG_A_SUBACCOUNT') is permitted
        oid_diff_account = _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
                "source_entity_type, source_entity_id, channel, provider_name, provider_account_id, recipient_user_id, deep_link_ref, "
                "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
                "VALUES (:id, :org, :pid, 'idem-4', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', 'ORG_A_SUBACCOUNT', :rcpt, "
                "'/companion/meds', 'Medication reminder ready', false, :ts, :ts, :ts)"
            ),
            {"id": oid_diff_account, "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
        )

        # Test D: Valid attempt with matching (organization_id, outbox_id, provider_name, provider_account_id) succeeds!
        # Multiple NULL provider_webhook_event_id rows are permitted
        att1, att2 = _uid(), _uid()
        await conn.execute(
            text(
                "INSERT INTO notification_delivery_attempts "
                "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, provider_webhook_event_id, outcome, attempted_at) "
                "VALUES (:id, :org, :oid, 1, 'TWILIO', 'DEFAULT', NULL, 'TIMEOUT', :ts)"
            ),
            {"id": att1, "org": A["org_id"], "oid": oid, "ts": now},
        )
        await conn.execute(
            text(
                "INSERT INTO notification_delivery_attempts "
                "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, provider_webhook_event_id, outcome, attempted_at) "
                "VALUES (:id, :org, :oid, 2, 'TWILIO', 'DEFAULT', NULL, 'SENT', :ts)"
            ),
            {"id": att2, "org": A["org_id"], "oid": oid, "ts": now},
        )

        # Simulated uncertain timeout -> reconciliation before retry -> SENT_UNCONFIRMED (at-least-once safe)
        await conn.execute(
            text(
                "UPDATE notification_outbox SET status = 'UNCERTAIN_RECONCILIATION_REQUIRED', attempt_count = 1 "
                "WHERE id = :oid"
            ),
            {"oid": oid},
        )
        await conn.execute(
            text(
                "UPDATE notification_delivery_attempts "
                "SET reconciliation_checked = true, reconciliation_outcome = 'PROVIDER_ALREADY_SENT', "
                "provider_webhook_event_id = 'wh_123', provider_message_id = 'msg_123' "
                "WHERE id = :att"
            ),
            {"att": att1},
        )
        await conn.execute(
            text(
                "UPDATE notification_outbox SET status = 'SENT_UNCONFIRMED', provider_message_id = 'msg_123' "
                "WHERE id = :oid"
            ),
            {"oid": oid},
        )

    async def expect_fail(sql: str, params: dict) -> None:
        async with engine.begin() as c:
            with pytest.raises(IntegrityError):
                await c.execute(text(sql), params)

    # Duplicate idempotency_key
    await expect_fail(
        "INSERT INTO notification_outbox "
        "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
        "source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
        "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
        "VALUES (:id, :org, :pid, 'idem-1', 'p-idem-new', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', :rcpt, "
        "'/x', 'Preview', false, :ts, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
    )

    # Collision within same org for (organization_id, provider_name, provider_account_id, channel, provider_idempotency_key)
    # -> Org A + TWILIO + DEFAULT + SMS + p-idem-shared collides!
    await expect_fail(
        "INSERT INTO notification_outbox "
        "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
        "source_entity_type, source_entity_id, channel, provider_name, provider_account_id, recipient_user_id, deep_link_ref, "
        "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
        "VALUES (:id, :org, :pid, 'idem-diff', 'p-idem-shared', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', 'DEFAULT', :rcpt, "
        "'/x', 'Preview', false, :ts, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
    )

    # Zero-PHI DB check constraint rejects payload_contains_phi = TRUE
    await expect_fail(
        "INSERT INTO notification_outbox "
        "(id, organization_id, patient_id, idempotency_key, provider_idempotency_key, event_type, "
        "source_entity_type, source_entity_id, channel, provider_name, recipient_user_id, deep_link_ref, "
        "redacted_preview_text, payload_contains_phi, next_attempt_at, created_at, updated_at) "
        "VALUES (:id, :org, :pid, 'idem-phi', 'p-idem-phi', 'REMINDER', 'patients', :pid, 'SMS', 'TWILIO', :rcpt, "
        "'/x', 'Troponin positive', true, :ts, :ts, :ts)",
        {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "rcpt": A["cg_id"], "ts": now},
    )

    # Test B: Delivery attempt with correct outbox ID but mismatched provider_name is rejected by FK
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 3, 'AWS_SNS', 'DEFAULT', 'SENT', :ts)",
        {"id": _uid(), "org": A["org_id"], "oid": oid, "ts": now},
    )

    # Test C: Delivery attempt with correct outbox ID but mismatched provider_account_id is rejected by FK
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 3, 'TWILIO', 'ORG_A_SUBACCOUNT', 'SENT', :ts)",
        {"id": _uid(), "org": A["org_id"], "oid": oid, "ts": now},
    )

    # Delivery attempt with mismatched organization_id is rejected by FK
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 3, 'TWILIO', 'DEFAULT', 'SENT', :ts)",
        {"id": _uid(), "org": B["org_id"], "oid": oid, "ts": now},
    )

    # Duplicate (outbox_id, attempt_no)
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 1, 'TWILIO', 'DEFAULT', 'RETRY', :ts)",
        {"id": _uid(), "org": A["org_id"], "oid": oid, "ts": now},
    )

    # attempt_no = 0 rejected by CHECK
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 0, 'TWILIO', 'DEFAULT', 'RETRY', :ts)",
        {"id": _uid(), "org": A["org_id"], "oid": oid, "ts": now},
    )

    # Test E: Duplicate webhook IDs within same (organization_id, provider_name, provider_account_id) are rejected
    await expect_fail(
        "INSERT INTO notification_delivery_attempts "
        "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, provider_webhook_event_id, outcome, attempted_at) "
        "VALUES (:id, :org, :oid, 3, 'TWILIO', 'DEFAULT', 'wh_123', 'DELIVERED', :ts)",
        {"id": _uid(), "org": A["org_id"], "oid": oid, "ts": now},
    )

    # Test F1: Identical webhook ID across separate organisations succeeds!
    async with engine.begin() as c:
        await c.execute(
            text(
                "INSERT INTO notification_delivery_attempts "
                "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, provider_webhook_event_id, outcome, attempted_at) "
                "VALUES (:id, :org, :oid, 1, 'TWILIO', 'DEFAULT', 'wh_123', 'DELIVERED', :ts)"
            ),
            {"id": _uid(), "org": B["org_id"], "oid": oid_b, "ts": now},
        )

    # Test F2: Identical webhook ID across separate accounts within same organisation succeeds!
    async with engine.begin() as c:
        await c.execute(
            text(
                "INSERT INTO notification_delivery_attempts "
                "(id, organization_id, outbox_id, attempt_no, provider_name, provider_account_id, provider_webhook_event_id, outcome, attempted_at) "
                "VALUES (:id, :org, :oid, 1, 'TWILIO', 'ORG_A_SUBACCOUNT', 'wh_123', 'DELIVERED', :ts)"
            ),
            {"id": _uid(), "org": A["org_id"], "oid": oid_diff_account, "ts": now},
        )

    await engine.dispose()


@pytest.mark.asyncio
async def test_consent_append_only_orm_sql_concurrency_and_fail_closed(migrated_scratch_db: str) -> None:
    """Verify consent append-only via ORM + raw SQL, concurrent FOR UPDATE sequencing from 0 rows,
    legacy backfill ambiguity guard + override, and fail-closed caregiver authorization checks."""
    engine = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    await _truncate_all(engine)
    now = datetime.now(timezone.utc)

    async with engine.begin() as conn:
        tenants = await _seed_two_tenants(conn)
        A = tenants["A"]

    # Local ORM mapping ONLY in test memory (never modifying app.models.all_models)
    TestOrmBase = declarative_base()

    class ConsentEventRow(TestOrmBase):
        __tablename__ = "patient_consent_records"
        id = Column(String(36), primary_key=True)
        organization_id = Column(String(36), nullable=False)
        patient_id = Column(String(36), nullable=False)
        consent_type = Column(String(100), nullable=False)
        granted = Column(Boolean, nullable=False)
        granted_at = Column(DateTime(timezone=True), nullable=False)
        revoked_at = Column(DateTime(timezone=True), nullable=True)
        effective_seq = Column(BigInteger, nullable=False)
        event_action = Column(String(20), nullable=False)
        created_by_user_id = Column(String(36), nullable=True)
        revocation_reason = Column(String(255), nullable=True)

    SessionMaker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    seed_cid = _uid()

    async with SessionMaker() as sess:
        row = ConsentEventRow(
            id=seed_cid,
            organization_id=A["org_id"],
            patient_id=A["p1_id"],
            consent_type="DATA_SHARING",
            granted=True,
            granted_at=now,
            revoked_at=None,
            effective_seq=1,
            event_action="GRANT",
            created_by_user_id=A["doc_id"],
        )
        sess.add(row)
        await sess.commit()

    # 1. ORM UPDATE rejection
    async with SessionMaker() as sess:
        loaded = await sess.get(ConsentEventRow, seed_cid)
        assert loaded is not None
        loaded.revoked_at = now
        with pytest.raises(DBAPIError, match="strictly append-only"):
            await sess.flush()
        await sess.rollback()

    # 2. ORM DELETE rejection
    async with SessionMaker() as sess:
        loaded = await sess.get(ConsentEventRow, seed_cid)
        assert loaded is not None
        await sess.delete(loaded)
        with pytest.raises(DBAPIError, match="strictly append-only"):
            await sess.flush()
        await sess.rollback()

    # 3. Direct SQL UPDATE and DELETE rejection
    with pytest.raises(DBAPIError, match="strictly append-only"):
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE patient_consent_records SET revocation_reason = 'tamper' WHERE id = :id"),
                {"id": seed_cid},
            )

    with pytest.raises(DBAPIError, match="strictly append-only"):
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM patient_consent_records WHERE id = :id"),
                {"id": seed_cid},
            )

    # 4. Concurrent GRANT/REVOKE requests starting from 0 rows for CAREGIVER_ACCESS using Patient FOR UPDATE
    async def append_consent_concurrent(action: str, idx: int) -> int:
        async with engine.begin() as conn:
            # Lock parent patient row to serialize per-patient sequence allocation
            await conn.execute(
                text("SELECT id FROM patients WHERE id = :pid FOR UPDATE"),
                {"pid": A["p2_id"]},
            )
            max_seq = (
                await conn.execute(
                    text(
                        "SELECT COALESCE(MAX(effective_seq), 0) FROM patient_consent_records "
                        "WHERE organization_id = :org AND patient_id = :pid AND consent_type = 'CAREGIVER_ACCESS'"
                    ),
                    {"org": A["org_id"], "pid": A["p2_id"]},
                )
            ).scalar_one()
            next_seq = int(max_seq) + 1
            ts = now + timedelta(seconds=idx)
            await conn.execute(
                text(
                    "INSERT INTO patient_consent_records "
                    "(id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at, "
                    "effective_seq, event_action, created_by_user_id) "
                    "VALUES (:id, :org, :pid, 'CAREGIVER_ACCESS', :gr, :ts, :rev, :seq, :act, :u)"
                ),
                {
                    "id": _uid(),
                    "org": A["org_id"],
                    "pid": A["p2_id"],
                    "gr": action == "GRANT",
                    "ts": ts,
                    "rev": ts if action == "REVOKE" else None,
                    "seq": next_seq,
                    "act": action,
                    "u": A["doc_id"],
                },
            )
            return next_seq

    seqs = await asyncio.gather(
        append_consent_concurrent("GRANT", 1),
        append_consent_concurrent("REVOKE", 2),
        append_consent_concurrent("GRANT", 3),
        append_consent_concurrent("REVOKE", 4),
        append_consent_concurrent("GRANT", 5),
        append_consent_concurrent("REVOKE", 6),
    )
    assert sorted(seqs) == [1, 2, 3, 4, 5, 6]

    # 5. Reference Fail-Closed Caregiver Access Evaluator (Phase 4A spec verification)
    async def check_fail_closed_caregiver_access(org_id: str, patient_id: str, cg_user_id: str) -> tuple[bool, str]:
        async with engine.connect() as conn:
            latest = (
                await conn.execute(
                    text(
                        "SELECT event_action FROM patient_consent_records "
                        "WHERE organization_id = :org AND patient_id = :pid AND consent_type = 'CAREGIVER_ACCESS' "
                        "ORDER BY effective_seq DESC LIMIT 1"
                    ),
                    {"org": org_id, "pid": patient_id},
                )
            ).scalar_one_or_none()
            if latest != "GRANT":
                return False, f"consent_{latest or 'ABSENT'}"
            auth = (
                await conn.execute(
                    text(
                        "SELECT is_active, revoked_at, expires_at FROM caregiver_authorizations "
                        "WHERE organization_id = :org AND patient_id = :pid AND caregiver_user_id = :cg "
                        "ORDER BY authorized_at DESC LIMIT 1"
                    ),
                    {"org": org_id, "pid": patient_id, "cg": cg_user_id},
                )
            ).mappings().first()
            if not auth or not auth["is_active"] or auth["revoked_at"] is not None:
                return False, "auth_inactive_or_revoked"
            if auth["expires_at"] is not None and auth["expires_at"] <= datetime.now(timezone.utc):
                return False, "auth_expired"
            return True, "ALLOWED"

    # Patient A1 has 0 CAREGIVER_ACCESS consent records -> FAIL CLOSED even though caregiver_authorizations is active!
    allowed_p1, reason_p1 = await check_fail_closed_caregiver_access(A["org_id"], A["p1_id"], A["cg_id"])
    assert not allowed_p1 and reason_p1 == "consent_ABSENT"

    # Append GRANT for Patient A1 -> now ALLOWED
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO patient_consent_records "
                "(id, organization_id, patient_id, consent_type, granted, granted_at, effective_seq, event_action, created_by_user_id) "
                "VALUES (:id, :org, :pid, 'CAREGIVER_ACCESS', true, :ts, 1, 'GRANT', :u)"
            ),
            {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "ts": now, "u": A["doc_id"]},
        )
    allowed_grant, _ = await check_fail_closed_caregiver_access(A["org_id"], A["p1_id"], A["cg_id"])
    assert allowed_grant

    # Set CaregiverAuthorization.expires_at in the past -> DENIED even when consent is GRANT
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE caregiver_authorizations SET expires_at = :exp WHERE id = :id"),
            {"exp": now - timedelta(minutes=5), "id": A["cg_auth1_id"]},
        )
    allowed_exp, reason_exp = await check_fail_closed_caregiver_access(A["org_id"], A["p1_id"], A["cg_id"])
    assert not allowed_exp and reason_exp == "auth_expired"

    # Clear expires_at and append REVOKE event -> DENIED without mutating historical rows
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE caregiver_authorizations SET expires_at = NULL WHERE id = :id"),
            {"id": A["cg_auth1_id"]},
        )
        await conn.execute(
            text(
                "INSERT INTO patient_consent_records "
                "(id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at, effective_seq, event_action, created_by_user_id) "
                "VALUES (:id, :org, :pid, 'CAREGIVER_ACCESS', false, :ts, :ts, 2, 'REVOKE', :u)"
            ),
            {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "ts": now + timedelta(seconds=10), "u": A["doc_id"]},
        )
    allowed_rev, reason_rev = await check_fail_closed_caregiver_access(A["org_id"], A["p1_id"], A["cg_id"])
    assert not allowed_rev and reason_rev == "consent_REVOKE"

    # 6. Preflight ambiguity guard blocks ambiguous legacy consent rows unless valid approval artifact is provided
    _run_alembic("downgrade", "6f4e8d2a1c0b", db_url=migrated_scratch_db)
    await _truncate_all(engine)
    tmp_artifact_path = BACKEND_DIR / "temp_test_consent_approval.json"
    if tmp_artifact_path.exists():
        tmp_artifact_path.unlink()

    try:
        async with engine.begin() as conn:
            tenants = await _seed_two_tenants(conn)
            A = tenants["A"]
            await conn.execute(text("DELETE FROM caregiver_authorizations;"))
            # Seed conflicting identical-timestamp rows + mutated revoked grant row
            c_a, c_z = "00000000-0000-0000-0000-000000000001", "ffffffff-ffff-ffff-ffff-ffffffffffff"
            await conn.execute(
                text(
                    "INSERT INTO patient_consent_records "
                    "(id, organization_id, patient_id, consent_type, granted, granted_at, revoked_at) "
                    "VALUES (:id1, :org, :pid, 'CAREGIVER_ACCESS', true, :ts, NULL), "
                    "       (:id2, :org, :pid, 'CAREGIVER_ACCESS', true, :ts, :rev)"
                ),
                {
                    "id1": c_a,
                    "id2": c_z,
                    "org": A["org_id"],
                    "pid": A["p1_id"],
                    "ts": now,
                    "rev": now + timedelta(seconds=5),
                },
            )

        # 6a. Attempting upgrade with NO artifact must be blocked
        blocked = _run_alembic("upgrade", "7c5d9e3f2a1b", db_url=migrated_scratch_db, check=False)
        assert blocked.returncode != 0
        assert "Consent migration preflight ambiguity guard blocked upgrade" in (blocked.stderr + blocked.stdout)

        # 6b. Attempting upgrade with bare boolean env var MUST BE REJECTED
        blocked_bare_env = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            extra_env={"MEDIVORA_ALLOW_DETERMINISTIC_CONSENT_OVERRIDE": "1"},
            check=False,
        )
        assert blocked_bare_env.returncode != 0
        assert "MEDIVORA_ALLOW_DETERMINISTIC_CONSENT_OVERRIDE=1 is prohibited in production" in (
            blocked_bare_env.stderr + blocked_bare_env.stdout
        )

        # 6c. Generate approval template via reconcile_consent_backfill.py CLI
        sync_db_url = migrated_scratch_db.replace("+asyncpg", "")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "app.scripts.reconcile_consent_backfill",
                "--database-url",
                sync_db_url,
                "--write-approval-template",
                str(tmp_artifact_path),
            ],
            cwd=str(BACKEND_DIR),
            capture_output=True,
            text=True,
            check=True,
        )
        assert tmp_artifact_path.is_file()
        raw_artifact = json.loads(tmp_artifact_path.read_text(encoding="utf-8"))
        assert raw_artifact["acknowledged_semantics"] is False
        assert len(raw_artifact["ambiguity_digest"]) == 64

        # 6d. Attempting upgrade with raw template (missing reviewer fields) must be blocked
        blocked_unapproved = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            approval_artifact=tmp_artifact_path,
            check=False,
        )
        assert blocked_unapproved.returncode != 0
        assert "Consent approval artifact missing or empty required field: 'approved_by'" in (
            blocked_unapproved.stderr + blocked_unapproved.stdout
        )

        # 6e. Attempting upgrade with reviewer fields filled but acknowledged_semantics=False must be blocked
        semi_approved = {
            **raw_artifact,
            "approved_by": "dr_clara_lead@medivora.com",
            "review_ticket_id": "MED-4102-CONSENT-AUDIT",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "Pending clinical review",
            "acknowledged_semantics": False,
        }
        tmp_artifact_path.write_text(json.dumps(semi_approved, indent=2), encoding="utf-8")
        blocked_semi = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            approval_artifact=tmp_artifact_path,
            check=False,
        )
        assert blocked_semi.returncode != 0
        assert "requires 'acknowledged_semantics': true" in (blocked_semi.stderr + blocked_semi.stdout)

        # 6f. Attempting upgrade with naive (non-timezone-aware) timestamp must be blocked
        naive_ts_artifact = {
            **raw_artifact,
            "approved_by": "dr_clara_lead@medivora.com",
            "review_ticket_id": "MED-4102-CONSENT-AUDIT",
            "reviewed_at": "2026-11-12T10:00:00",  # naive ISO without tz
            "rationale": "Pending clinical review",
            "acknowledged_semantics": True,
        }
        tmp_artifact_path.write_text(json.dumps(naive_ts_artifact, indent=2), encoding="utf-8")
        blocked_naive = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            approval_artifact=tmp_artifact_path,
            check=False,
        )
        assert blocked_naive.returncode != 0
        assert "must be timezone-aware" in (blocked_naive.stderr + blocked_naive.stdout)

        # 6g. Attempting upgrade with malformed reviewed_record_ids (non-list) must be blocked
        bad_list_artifact = {
            **raw_artifact,
            "approved_by": "dr_clara_lead@medivora.com",
            "review_ticket_id": "MED-4102-CONSENT-AUDIT",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "Pending clinical review",
            "acknowledged_semantics": True,
            "reviewed_record_ids": "00000000-0000-0000-0000-000000000001",  # not a list
        }
        tmp_artifact_path.write_text(json.dumps(bad_list_artifact, indent=2), encoding="utf-8")
        blocked_bad_list = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            approval_artifact=tmp_artifact_path,
            check=False,
        )
        assert blocked_bad_list.returncode != 0
        assert "must be a list of string or integer IDs" in (blocked_bad_list.stderr + blocked_bad_list.stdout)

        # 6h. Fill in complete clinical sign-off fields with timezone-aware ISO and acknowledged_semantics=True
        signed_artifact = {
            **raw_artifact,
            "approved_by": "dr_clara_lead@medivora.com",
            "review_ticket_id": "MED-4102-CONSENT-AUDIT",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "Verified clinical audit: patient grant at t0 was revoked at t0+5s; deterministic id tie-breaker preserves final revoked state.",
            "acknowledged_semantics": True,
        }
        tmp_artifact_path.write_text(json.dumps(signed_artifact, indent=2), encoding="utf-8")

        # 6i. Upgrade with valid signed artifact must succeed AND record audit_logs entry
        allowed_upg = _run_alembic(
            "upgrade",
            "7c5d9e3f2a1b",
            db_url=migrated_scratch_db,
            approval_artifact=tmp_artifact_path,
            check=True,
        )
        assert allowed_upg.returncode == 0
    finally:
        if tmp_artifact_path.exists():
            tmp_artifact_path.unlink()

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT id, effective_seq, event_action FROM patient_consent_records "
                    "WHERE organization_id = :org AND patient_id = :pid ORDER BY effective_seq ASC"
                ),
                {"org": A["org_id"], "pid": A["p1_id"]},
            )
        ).mappings().all()
        assert [(r["id"], r["effective_seq"], r["event_action"]) for r in rows] == [
            (c_a, 1, "GRANT"),
            (c_z, 2, "REVOKE"),
        ]

        # Verify deployment audit log entry was created in audit_logs inside migration transaction
        audit_rows = (
            await conn.execute(
                text(
                    "SELECT organization_id, action, resource_type, resource_id, ip_address, details "
                    "FROM audit_logs "
                    "WHERE action = 'CONSENT_MIGRATION_AMBIGUITY_OVERRIDE_APPROVED';"
                )
            )
        ).mappings().all()
        assert len(audit_rows) >= 1
        audit_entry = audit_rows[0]
        assert audit_entry["organization_id"] == A["org_id"]
        assert audit_entry["resource_type"] == "patient_consent_records"
        assert audit_entry["resource_id"] == raw_artifact["ambiguity_digest"]
        assert audit_entry["ip_address"] is None  # Issue C: No hardcoded 127.0.0.1 IP
        details = audit_entry["details"] if isinstance(audit_entry["details"], dict) else json.loads(audit_entry["details"])
        assert details["approved_by"] == "dr_clara_lead@medivora.com"
        assert details["review_ticket_id"] == "MED-4102-CONSENT-AUDIT"
        assert details["attestation_method"] == "ADMINISTRATIVE_JSON_STATE_DIGEST_MATCH"
        assert len(details["approval_artifact_file_sha256"]) == 64
        assert len(details["migration_execution_id"]) > 0

    # 7. Concurrency Test: Verify actual migration preflight helper _check_consent_backfill_ambiguities
    # acquires EXCLUSIVE table locks and blocks concurrent writes until COMMIT/ROLLBACK
    await _truncate_all(engine)
    async with engine.begin() as conn:
        tenants = await _seed_two_tenants(conn)
        A = tenants["A"]
        # Clear caregiver_authorizations so evaluate_consent_history_records returns status 'CLEAN'
        await conn.execute(text("DELETE FROM caregiver_authorizations;"))

    import importlib.util
    mig_path = BACKEND_DIR / "migrations" / "versions" / "7c5d9e3f2a1b_phase4a_care_companion_schema.py"
    spec = importlib.util.spec_from_file_location("phase4a_mig_module", str(mig_path))
    phase4a_mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(phase4a_mig)

    engine_lock_test = create_async_engine(migrated_scratch_db, poolclass=NullPool)
    conn_locker = await engine_lock_test.connect()
    trans_locker = await conn_locker.begin()

    # Invoke the actual migration preflight helper!
    # Inside its active transaction, it executes:
    # LOCK TABLE patient_consent_records, caregiver_authorizations IN EXCLUSIVE MODE;
    # and evaluates clean historical records without releasing the transaction lock.
    await conn_locker.run_sync(phase4a_mig._check_consent_backfill_ambiguities)

    conn_writer = await engine_lock_test.connect()

    async def attempt_concurrent_consent_write():
        async with conn_writer.begin():
            await conn_writer.execute(
                text(
                    "INSERT INTO patient_consent_records "
                    "(id, organization_id, patient_id, consent_type, granted, granted_at, effective_seq, event_action) "
                    "VALUES (:id, :org, :pid, 'CAREGIVER_ACCESS', true, :ts, 999, 'GRANT')"
                ),
                {"id": _uid(), "org": A["org_id"], "pid": A["p1_id"], "ts": now},
            )

    # Must time out because _check_consent_backfill_ambiguities holds EXCLUSIVE table locks on conn_locker
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(attempt_concurrent_consent_write(), timeout=0.3)

    # Rolling back trans_locker releases the lock
    await trans_locker.rollback()
    await conn_locker.close()
    await conn_writer.close()
    await engine_lock_test.dispose()

    await engine.dispose()
