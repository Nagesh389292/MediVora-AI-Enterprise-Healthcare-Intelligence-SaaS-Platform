"""phase6a_workforce_scenarios

Revision ID: 9e4f2d1c8b0a
Revises: 8d2e1c9b3a4f
Create Date: 2026-11-26 01:45:00.000000

Phase 6A: Adds persisted `workforce_capacity_scenarios` table with multi-tenant
composite foreign keys, audit indexing, and `medivora_app` least-privilege grants.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "9e4f2d1c8b0a"
down_revision: Union[str, Sequence[str], None] = "8d2e1c9b3a4f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()

    op.create_table(
        "workforce_capacity_scenarios",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("scenario_name", sa.String(length=120), nullable=False),
        sa.Column("practice_area", sa.String(length=64), nullable=False, server_default="ALL"),
        sa.Column("demand_growth_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("best_case_upside_pct", sa.Float(), nullable=False, server_default="12"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("forecast_snapshot", json_type, nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_wf_scenarios_org_id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_wf_scenarios_org", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_wf_scenarios_creator",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "idx_wf_scenarios_org_created",
        "workforce_capacity_scenarios",
        ["organization_id", "created_at"],
    )

    if is_pg:
        op.execute(
            sa.text(
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medivora_app') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE workforce_capacity_scenarios TO medivora_app;
                    END IF;
                END
                $$;
                """
            )
        )


def downgrade() -> None:
    op.drop_index("idx_wf_scenarios_org_created", table_name="workforce_capacity_scenarios")
    op.drop_table("workforce_capacity_scenarios")
