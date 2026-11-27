"""normalize_phase1_2_timestamps_to_tz

Revision ID: 6f4e8d2a1c0b
Revises: 5e3d2c1b0a9f
Create Date: 2026-11-12 00:40:00.000000

Resolves schema drift between initial migration 1d3acaa93014 (naive TIMESTAMP)
and SQLAlchemy ORM definitions in app/models/all_models.py (TIMESTAMPTZ).
"""
from typing import Sequence, Union, List, Tuple

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6f4e8d2a1c0b'
down_revision: Union[str, Sequence[str], None] = '5e3d2c1b0a9f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (table_name, column_name, existing_nullable)
_PHASE1_2_TIMESTAMP_COLUMNS: List[Tuple[str, str, bool]] = [
    ('organizations', 'created_at', True),
    ('users', 'created_at', True),
    ('audit_logs', 'timestamp', True),
    ('patients', 'created_at', True),
    ('conditions', 'onset_date', True),
    ('conditions', 'recorded_at', True),
    ('encounters', 'started_at', True),
    ('encounters', 'ended_at', True),
    ('clinical_notes', 'updated_at', True),
    ('vital_signs', 'recorded_at', True),
    ('appointments', 'scheduled_start', False),
    ('appointments', 'scheduled_end', False),
    ('appointments', 'created_at', True),
    ('lab_orders', 'order_date', True),
    ('lab_orders', 'collected_at', True),
    ('lab_results', 'verified_at', True),
    ('prescriptions', 'signed_at', True),
    ('alert_notifications', 'created_at', True),
    ('model_versions', 'trained_at', True),
    ('inference_records', 'created_at', True),
    ('revoked_tokens', 'revoked_at', True),
    ('revoked_tokens', 'expires_at', False),
]


def _get_pg_column_data_type(table_name: str, column_name: str) -> Union[str, None]:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            """
            SELECT data_type
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = :table_name
              AND column_name = :column_name
            """
        ),
        {"table_name": table_name, "column_name": column_name},
    ).fetchone()
    return row[0] if row else None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for table_name, column_name, _nullable in _PHASE1_2_TIMESTAMP_COLUMNS:
            data_type = _get_pg_column_data_type(table_name, column_name)
            # Idempotent: legacy/populated DBs already converted to TIMESTAMPTZ remain untouched;
            # fresh DBs built from 1d3acaa93014 are normalized assuming naive timestamps are UTC.
            if data_type == 'timestamp without time zone':
                op.execute(
                    sa.text(
                        f'ALTER TABLE "{table_name}" '
                        f'ALTER COLUMN "{column_name}" TYPE TIMESTAMP WITH TIME ZONE '
                        f'USING "{column_name}" AT TIME ZONE \'UTC\''
                    )
                )
    else:
        for table_name, column_name, nullable in _PHASE1_2_TIMESTAMP_COLUMNS:
            op.alter_column(
                table_name,
                column_name,
                existing_type=sa.DateTime(),
                type_=sa.DateTime(timezone=True),
                existing_nullable=nullable,
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for table_name, column_name, _nullable in reversed(_PHASE1_2_TIMESTAMP_COLUMNS):
            data_type = _get_pg_column_data_type(table_name, column_name)
            if data_type == 'timestamp with time zone':
                op.execute(
                    sa.text(
                        f'ALTER TABLE "{table_name}" '
                        f'ALTER COLUMN "{column_name}" TYPE TIMESTAMP WITHOUT TIME ZONE '
                        f'USING "{column_name}" AT TIME ZONE \'UTC\''
                    )
                )
    else:
        for table_name, column_name, nullable in reversed(_PHASE1_2_TIMESTAMP_COLUMNS):
            op.alter_column(
                table_name,
                column_name,
                existing_type=sa.DateTime(timezone=True),
                type_=sa.DateTime(),
                existing_nullable=nullable,
            )

