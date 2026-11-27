"""phase6d_mlops_production_governance

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-26 21:55:00.000000

Phase 6D: Adds MLOps deployment staging, MLflow tracking/signature metadata, dataset
lineage & fairness summaries on `ml_model_versions`, shadow/latency telemetry on
`ml_prediction_logs`, and calibration/fairness/missingness/decryption alert telemetry
on `ml_drift_metrics`.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_compat(bind) -> sa.types.TypeEngine:
    if bind.dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql

        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    bind = op.get_bind()
    json_type = _json_compat(bind)

    # 1. ml_model_versions MLOps staging, lineage & artifact signing fields
    op.add_column("ml_model_versions", sa.Column("deployment_stage", sa.String(length=32), nullable=False, server_default=sa.text("'NONE'")))
    op.add_column("ml_model_versions", sa.Column("traffic_split_pct", sa.Float(), nullable=False, server_default=sa.text("0.0")))
    op.add_column("ml_model_versions", sa.Column("mlflow_run_id", sa.String(length=64), nullable=True))
    op.add_column("ml_model_versions", sa.Column("mlflow_model_uri", sa.String(length=255), nullable=True))
    op.add_column("ml_model_versions", sa.Column("manifest_signature", sa.String(length=128), nullable=True))
    op.add_column("ml_model_versions", sa.Column("dataset_lineage", json_type, nullable=False, server_default=sa.text("'{}'")))
    op.add_column("ml_model_versions", sa.Column("fairness_summary", json_type, nullable=False, server_default=sa.text("'{}'")))
    op.create_index("ix_ml_model_versions_stage", "ml_model_versions", ["organization_id", "target_endpoint", "deployment_stage"])

    # 2. ml_prediction_logs shadow & inference latency telemetry
    op.add_column("ml_prediction_logs", sa.Column("deployment_role", sa.String(length=24), nullable=False, server_default=sa.text("'CHAMPION'")))
    op.add_column("ml_prediction_logs", sa.Column("inference_latency_ms", sa.Float(), nullable=True))
    op.add_column("ml_prediction_logs", sa.Column("cache_hit", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("ml_prediction_logs", sa.Column("shadow_parent_prediction_id", sa.String(length=36), nullable=True))
    op.create_index("ix_ml_prediction_logs_role", "ml_prediction_logs", ["organization_id", "deployment_role", "inference_timestamp"])

    # 3. ml_drift_metrics calibration, fairness, missingness & decryption telemetry
    op.add_column("ml_drift_metrics", sa.Column("decryption_error_count", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("ml_drift_metrics", sa.Column("calibration_bins", json_type, nullable=False, server_default=sa.text("'[]'")))
    op.add_column("ml_drift_metrics", sa.Column("subgroup_fairness_metrics", json_type, nullable=False, server_default=sa.text("'{}'")))
    op.add_column("ml_drift_metrics", sa.Column("missingness_drift_details", json_type, nullable=False, server_default=sa.text("'{}'")))
    op.add_column("ml_drift_metrics", sa.Column("alert_dispatched", sa.Boolean(), nullable=False, server_default=sa.text("false")))


def downgrade() -> None:
    op.drop_column("ml_drift_metrics", "alert_dispatched")
    op.drop_column("ml_drift_metrics", "missingness_drift_details")
    op.drop_column("ml_drift_metrics", "subgroup_fairness_metrics")
    op.drop_column("ml_drift_metrics", "calibration_bins")
    op.drop_column("ml_drift_metrics", "decryption_error_count")

    op.drop_index("ix_ml_prediction_logs_role", table_name="ml_prediction_logs")
    op.drop_column("ml_prediction_logs", "shadow_parent_prediction_id")
    op.drop_column("ml_prediction_logs", "cache_hit")
    op.drop_column("ml_prediction_logs", "inference_latency_ms")
    op.drop_column("ml_prediction_logs", "deployment_role")

    op.drop_index("ix_ml_model_versions_stage", table_name="ml_model_versions")
    op.drop_column("ml_model_versions", "fairness_summary")
    op.drop_column("ml_model_versions", "dataset_lineage")
    op.drop_column("ml_model_versions", "manifest_signature")
    op.drop_column("ml_model_versions", "mlflow_model_uri")
    op.drop_column("ml_model_versions", "mlflow_run_id")
    op.drop_column("ml_model_versions", "traffic_split_pct")
    op.drop_column("ml_model_versions", "deployment_stage")
