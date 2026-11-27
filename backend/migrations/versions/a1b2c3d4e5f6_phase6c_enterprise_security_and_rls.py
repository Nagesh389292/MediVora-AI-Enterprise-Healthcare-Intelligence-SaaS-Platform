"""phase6c_enterprise_security_and_rls

Revision ID: a1b2c3d4e5f6
Revises: 9e4f2d1c8b0a
Create Date: 2026-11-26 17:35:00.000000

Phase 6C: Adds OIDC subject / bulk session revocation timestamp, tamper-evident audit hash chains,
emergency break-glass access grants, patient data deletion governance requests, and PostgreSQL
Row-Level Security (RLS) tenant isolation policies across core PHI & predictive tables.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "9e4f2d1c8b0a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_RLS_TABLES = (
    "patients",
    "encounters",
    "appointments",
    "lab_orders",
    "patient_discharge_instructions",
    "treatment_cost_estimates",
    "ml_prediction_logs",
    "workforce_capacity_scenarios",
    "break_glass_access_grants",
    "patient_data_deletion_requests",
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    op.add_column("users", sa.Column("oidc_subject", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("session_revoked_after", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_oidc_subject", "users", ["oidc_subject"], unique=False)

    op.add_column("audit_logs", sa.Column("prev_event_hash", sa.String(length=64), nullable=True))
    op.add_column("audit_logs", sa.Column("event_hash", sa.String(length=64), nullable=True))
    op.create_index("ix_audit_logs_event_hash", "audit_logs", ["event_hash"], unique=False)

    op.add_column("revoked_tokens", sa.Column("organization_id", sa.String(length=36), nullable=True))
    op.add_column("revoked_tokens", sa.Column("token_family_id", sa.String(length=64), nullable=True))
    op.create_index("ix_revoked_tokens_organization_id", "revoked_tokens", ["organization_id"], unique=False)

    op.create_table(
        "break_glass_access_grants",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("clinical_justification", sa.Text(), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_break_glass_org_patient",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_break_glass_org_actor",
        ),
    )
    op.create_index("ix_break_glass_access_grants_organization_id", "break_glass_access_grants", ["organization_id"], unique=False)

    op.create_table(
        "patient_data_deletion_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("requested_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("legal_basis", sa.String(length=64), nullable=False, server_default="PATIENT_RIGHT_TO_ERASURE_REVIEW"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING_COMPLIANCE_REVIEW"),
        sa.Column("retention_hold_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_deletion_req_org_patient",
        ),
    )
    op.create_index("ix_patient_data_deletion_requests_organization_id", "patient_data_deletion_requests", ["organization_id"], unique=False)

    if is_pg:
        for table_name in _RLS_TABLES:
            op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table_name};")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON public.{table_name}
                USING (
                    (
                        NULLIF(current_setting('app.current_organization_id', true), '') IS NOT NULL
                        AND organization_id = current_setting('app.current_organization_id', true)
                    )
                    OR (
                        NULLIF(current_setting('app.current_organization_id', true), '') IS NULL
                        AND COALESCE(NULLIF(current_setting('app.rls_strict', true), ''), 'off') <> 'on'
                    )
                )
                WITH CHECK (
                    (
                        NULLIF(current_setting('app.current_organization_id', true), '') IS NOT NULL
                        AND organization_id = current_setting('app.current_organization_id', true)
                    )
                    OR (
                        NULLIF(current_setting('app.current_organization_id', true), '') IS NULL
                        AND COALESCE(NULLIF(current_setting('app.rls_strict', true), ''), 'off') <> 'on'
                    )
                );
                """
            )
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.break_glass_access_grants TO medivora_app;
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.patient_data_deletion_requests TO medivora_app;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        for table_name in _RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table_name};")
            op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY;")

    op.drop_index("ix_patient_data_deletion_requests_organization_id", table_name="patient_data_deletion_requests")
    op.drop_table("patient_data_deletion_requests")
    op.drop_index("ix_break_glass_access_grants_organization_id", table_name="break_glass_access_grants")
    op.drop_table("break_glass_access_grants")

    op.drop_index("ix_revoked_tokens_organization_id", table_name="revoked_tokens")
    op.drop_column("revoked_tokens", "token_family_id")
    op.drop_column("revoked_tokens", "organization_id")

    op.drop_index("ix_audit_logs_event_hash", table_name="audit_logs")
    op.drop_column("audit_logs", "event_hash")
    op.drop_column("audit_logs", "prev_event_hash")

    op.drop_index("ix_users_oidc_subject", table_name="users")
    op.drop_column("users", "session_revoked_after")
    op.drop_column("users", "oidc_subject")
