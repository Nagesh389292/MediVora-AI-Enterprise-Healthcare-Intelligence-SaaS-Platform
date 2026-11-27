"""phase6e_healthcare_interoperability

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-26 22:45:00.000000

Phase 6E: Adds tenant-isolated FHIR R4 / HL7 v2 / ABDM interoperability governance tables
(`integration_endpoints`, `external_identifier_mappings`, `interoperability_message_events`,
`fhir_resource_versions`, `terminology_mapping_records`) with PostgreSQL RLS policies and
least-privilege `medivora_app` grants.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INTEROP_TABLES = (
    "integration_endpoints",
    "external_identifier_mappings",
    "interoperability_message_events",
    "fhir_resource_versions",
    "terminology_mapping_records",
)


def _json_compat(bind) -> sa.types.TypeEngine:
    if bind.dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql

        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = _json_compat(bind)

    op.create_table(
        "integration_endpoints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("system_type", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=255), nullable=False),
        sa.Column("auth_type", sa.String(length=32), nullable=False),
        sa.Column("smart_scopes", json_type, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("health_status", sa.String(length=32), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_interop_endpoints_org", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id", "created_by_user_id"], ["users.organization_id", "users.id"], name="fk_interop_endpoints_creator", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_interop_endpoints_org_id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_interop_endpoints_org_name"),
    )
    op.create_index("idx_interop_endpoints_org_type", "integration_endpoints", ["organization_id", "system_type"])

    op.create_table(
        "external_identifier_mappings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("internal_resource_id", sa.String(length=64), nullable=False),
        sa.Column("system_uri", sa.String(length=255), nullable=False),
        sa.Column("external_value", sa.String(length=128), nullable=False),
        sa.Column("assigner_endpoint_id", sa.String(length=36), nullable=True),
        sa.Column("abdm_hint", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ext_ident_org", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "resource_type", "system_uri", "external_value", name="uq_ext_ident_org_res_sys_val"),
    )
    op.create_index("idx_ext_ident_internal", "external_identifier_mappings", ["organization_id", "resource_type", "internal_resource_id"])

    op.create_table(
        "interoperability_message_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("endpoint_id", sa.String(length=36), nullable=True),
        sa.Column("protocol", sa.String(length=32), nullable=False),
        sa.Column("message_type", sa.String(length=64), nullable=False),
        sa.Column("external_message_id", sa.String(length=128), nullable=True),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("raw_payload", sa.Text(), nullable=False),
        sa.Column("ack_code", sa.String(length=16), nullable=False),
        sa.Column("ack_payload", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("validation_errors", json_type, nullable=False),
        sa.Column("mapped_resource_refs", json_type, nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("replayed_from_event_id", sa.String(length=36), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_interop_events_org", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "protocol", "external_message_id", name="uq_interop_events_org_proto_msgid"),
    )
    op.create_index("idx_interop_events_org_status", "interoperability_message_events", ["organization_id", "status", "created_at"])

    op.create_table(
        "fhir_resource_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("change_source", sa.String(length=32), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_fhir_versions_org", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "resource_type", "resource_id", "version_id", name="uq_fhir_versions_org_res_ver"),
    )
    op.create_index("idx_fhir_versions_lookup", "fhir_resource_versions", ["organization_id", "resource_type", "resource_id", "version_id"])

    op.create_table(
        "terminology_mapping_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("source_code", sa.String(length=64), nullable=True),
        sa.Column("source_display", sa.String(length=255), nullable=True),
        sa.Column("target_system", sa.String(length=64), nullable=False),
        sa.Column("target_code", sa.String(length=64), nullable=True),
        sa.Column("target_display", sa.String(length=255), nullable=True),
        sa.Column("mapping_status", sa.String(length=32), nullable=False),
        sa.Column("provenance_source", sa.String(length=128), nullable=False),
        sa.Column("license_notice", sa.String(length=255), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_terminology_map_org", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_terminology_map_org_target", "terminology_mapping_records", ["organization_id", "target_system", "mapping_status"])

    if is_pg:
        for table_name in _INTEROP_TABLES:
            op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table_name};")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON public.{table_name}
                AS RESTRICTIVE
                FOR ALL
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
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_app') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table_name} TO medivora_app;
                    END IF;
                END
                $$;
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        for table_name in _INTEROP_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table_name};")
            op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY;")

    op.drop_index("idx_terminology_map_org_target", table_name="terminology_mapping_records")
    op.drop_table("terminology_mapping_records")
    op.drop_index("idx_fhir_versions_lookup", table_name="fhir_resource_versions")
    op.drop_table("fhir_resource_versions")
    op.drop_index("idx_interop_events_org_status", table_name="interoperability_message_events")
    op.drop_table("interoperability_message_events")
    op.drop_index("idx_ext_ident_internal", table_name="external_identifier_mappings")
    op.drop_table("external_identifier_mappings")
    op.drop_index("idx_interop_endpoints_org_type", table_name="integration_endpoints")
    op.drop_table("integration_endpoints")
