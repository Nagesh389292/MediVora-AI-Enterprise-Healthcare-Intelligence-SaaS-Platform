"""phase6g_rls_safeguards_and_observability

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-27 00:35:00.000000

Phase 6G: Forward corrective RLS safeguard migration + telemetry audit metadata.
1. Replaces Phase 6E's RESTRICTIVE policies with a single verified PERMISSIVE policy
   on each interoperability table, eliminating PostgreSQL's zero-permissive default-deny deadlock.
2. Enforces FORCE ROW LEVEL SECURITY on all interoperability tables.
3. Provisions the tenant-isolated `system_telemetry_events` audit table for backup & telemetry run tracking.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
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

    # 1. Forward corrective RLS recreation: single PERMISSIVE policy + FORCE RLS
    if is_pg:
        for table_name in _INTEROP_TABLES:
            op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY;")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON public.{table_name};")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_policy ON public.{table_name}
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

    # 2. Observability audit metadata table
    op.create_table(
        "system_telemetry_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("service_name", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("metric_payload", json_type, nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_system_telemetry_org", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_system_telemetry_lookup", "system_telemetry_events", ["organization_id", "service_name", "recorded_at"])

    if is_pg:
        op.execute("ALTER TABLE public.system_telemetry_events ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE public.system_telemetry_events FORCE ROW LEVEL SECURITY;")
        op.execute(
            """
            CREATE POLICY tenant_isolation_policy ON public.system_telemetry_events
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
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.system_telemetry_events TO medivora_app;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    op.drop_index("idx_system_telemetry_lookup", table_name="system_telemetry_events")
    op.drop_table("system_telemetry_events")

    if is_pg:
        for table_name in _INTEROP_TABLES:
            op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY;")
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
