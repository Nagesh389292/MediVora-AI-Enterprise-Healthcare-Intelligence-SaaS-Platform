"""
MLflow 3.18 Tracking & Governance Registry Bridge (Phase 6D).

Logs reproducible training runs, parameters, calibration/holdout metrics, and
model artifacts to MLflow when enabled, and links `mlflow_run_id` /
`mlflow_model_uri` into PostgreSQL `ml_models` / `ml_model_versions`.

SECURITY INVARIANT:
  MLflow is an observability and experiment-tracking system ONLY.
  It NEVER grants inference permission or bypasses PostgreSQL 3-way
  separation-of-duties (`SUBMITTED_FOR_REVIEW -> TECHNICAL_APPROVAL -> CLINICAL_APPROVAL`)
  or `MLModelVersion.status == 'APPROVED'`.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.intelligence.governance.workflow_service import GovernanceWorkflowService
from app.intelligence.models.artifact_store import compute_manifest_signature
from app.intelligence.schemas.governance import MLModelCreateRequest, MLModelVersionCreateRequest
from app.models.governance_models import MLModel, MLModelVersion

logger = logging.getLogger("medivora.ml.mlflow_bridge")


def extract_numeric_metrics(metrics_dict: Dict[str, Any], prefix: str = "") -> Dict[str, float]:
    """Flatten scalar numeric metrics for MLflow run logging."""
    flat: Dict[str, float] = {}
    for key, val in metrics_dict.items():
        metric_name = f"{prefix}{key}" if prefix else str(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            flat[metric_name] = float(val)
        elif isinstance(val, dict):
            flat.update(extract_numeric_metrics(val, prefix=f"{metric_name}_"))
    return flat


def log_training_run(
    target_endpoint: str,
    version: str,
    manifest: Dict[str, Any],
    artifact_dir: Optional[Path] = None,
    tracking_uri: Optional[str] = None,
    enabled: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Log a training run & SHA-256-indexed artifacts to MLflow if enabled.
    Returns `{"enabled": bool, "mlflow_run_id": Optional[str], "mlflow_model_uri": Optional[str]}`.
    """
    is_enabled = bool(settings.MLFLOW_ENABLED) if enabled is None else bool(enabled)
    if not is_enabled:
        return {
            "enabled": False,
            "mlflow_run_id": None,
            "mlflow_model_uri": None,
            "registered_model_name": manifest.get("model_name"),
        }

    import mlflow  # Lazy import so disabled environments pay zero startup cost

    resolved_uri = tracking_uri or settings.MLFLOW_TRACKING_URI
    mlflow.set_tracking_uri(resolved_uri)
    experiment_name = f"medivora-{target_endpoint.lower()}"
    mlflow.set_experiment(experiment_name)

    run_name = f"{target_endpoint}-{version}"
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tags(
            {
                "governance_authority": "postgresql_sod_required",
                "target_endpoint": target_endpoint,
                "version": version,
                "artifact_sha256": str(manifest.get("artifact_sha256", "")),
                "training_dataset_sha256": str(manifest.get("training_dataset_sha256", "")),
                "evidence_disclaimer": str(manifest.get("evidence_disclaimer", "SYNTHETIC_WORKFLOW_VALIDATION_ONLY")),
            }
        )
        mlflow.log_params(
            {
                "model_name": str(manifest.get("model_name", "")),
                "base_algorithm": str(manifest.get("base_algorithm", "")),
                "calibration_method": str(manifest.get("calibration_method", "")),
                "feature_set_version": str(manifest.get("feature_set_version", "")),
                "training_code_commit_hash": str(manifest.get("training_code_commit_hash", "")),
            }
        )

        holdout_metrics = manifest.get("calibrated_champion_holdout") or {}
        if isinstance(holdout_metrics, dict):
            scalar_metrics = extract_numeric_metrics(holdout_metrics, prefix="holdout_")
            if scalar_metrics:
                mlflow.log_metrics(scalar_metrics)

        if artifact_dir is not None and artifact_dir.exists():
            for fname in ("manifest.json", "baseline_profile.json", "model.joblib"):
                fpath = artifact_dir / fname
                if fpath.exists() and fpath.is_file():
                    mlflow.log_artifact(str(fpath), artifact_path="model_bundle")

        run_id = run.info.run_id
        model_uri = f"runs:/{run_id}/model_bundle"
        logger.info("Logged MLflow run %s for %s %s at %s", run_id, target_endpoint, version, resolved_uri)
        return {
            "enabled": True,
            "mlflow_run_id": run_id,
            "mlflow_model_uri": model_uri,
            "registered_model_name": manifest.get("model_name"),
        }


async def link_mlflow_metadata(
    db: AsyncSession,
    organization_id: str,
    model_version_id: str,
    mlflow_run_id: Optional[str],
    mlflow_model_uri: Optional[str],
) -> MLModelVersion:
    """Attach MLflow tracking metadata to an existing `MLModelVersion` without altering lifecycle status."""
    ver = (
        await db.execute(
            select(MLModelVersion).where(
                MLModelVersion.id == model_version_id,
                MLModelVersion.organization_id == organization_id,
            )
        )
    ).scalars().first()
    if ver is None:
        raise ValueError(f"Model version '{model_version_id}' not found in organization '{organization_id}'.")

    if mlflow_run_id:
        ver.mlflow_run_id = mlflow_run_id
    if mlflow_model_uri:
        ver.mlflow_model_uri = mlflow_model_uri
    await db.commit()
    await db.refresh(ver)
    return ver


async def register_manifest_in_governance(
    db: AsyncSession,
    organization_id: str,
    creator_user_id: str,
    *,
    model_name: str,
    task_type: str,
    clinical_domain: str,
    model_purpose: str,
    intended_use_specification: str,
    prohibited_use_limitations: str,
    manifest: Dict[str, Any],
    training_dataset_summary: Optional[Dict[str, Any]] = None,
    mlflow_run_id: Optional[str] = None,
    mlflow_model_uri: Optional[str] = None,
    sign_manifest: bool = True,
    training_code_repository: str = "https://github.com/medivora-ai/medivora-phase6d",
) -> MLModelVersion:
    """
    Register an MLflow-tracked training manifest in PostgreSQL governance as `DRAFT`.
    Never approves or promotes to CHAMPION — dual technical + clinical approval remains mandatory.
    """
    model_row = (
        await db.execute(
            select(MLModel).where(
                MLModel.organization_id == organization_id,
                MLModel.model_name == model_name,
            )
        )
    ).scalars().first()
    if model_row is None:
        model_row = await GovernanceWorkflowService.create_model(
            db,
            organization_id,
            MLModelCreateRequest(
                model_name=model_name,
                task_type=task_type,
                clinical_domain=clinical_domain,
                description=model_purpose,
            ),
        )

    existing_ver = (
        await db.execute(
            select(MLModelVersion).where(
                MLModelVersion.organization_id == organization_id,
                MLModelVersion.model_id == model_row.id,
                MLModelVersion.version == str(manifest["version"]),
            )
        )
    ).scalars().first()
    if existing_ver is not None:
        return await link_mlflow_metadata(
            db,
            organization_id,
            existing_ver.id,
            mlflow_run_id=mlflow_run_id,
            mlflow_model_uri=mlflow_model_uri,
        )

    endpoint = str(manifest["target_endpoint"])
    version = str(manifest["version"])
    artifact_sha256 = str(manifest["artifact_sha256"])
    signature = (
        compute_manifest_signature(endpoint, version, artifact_sha256)
        if sign_manifest
        else None
    )

    ver_row = await GovernanceWorkflowService.create_model_version(
        db,
        organization_id,
        creator_user_id,
        MLModelVersionCreateRequest(
            model_id=model_row.id,
            version=version,
            model_purpose=model_purpose,
            target_endpoint=endpoint,
            target_definition=f"Governed ground-truth label for {endpoint} within 30d post-discharge.",
            intended_use_specification=intended_use_specification,
            prohibited_use_limitations=prohibited_use_limitations,
            artifact_uri=str(manifest["artifact_uri"]),
            artifact_sha256=artifact_sha256,
            feature_set_version=str(manifest["feature_set_version"]),
            hyperparameters={
                "base_algorithm": manifest.get("base_algorithm"),
                "calibration_method": manifest.get("calibration_method"),
                "operating_thresholds": manifest.get("operating_thresholds", {}),
            },
            training_dataset_summary=training_dataset_summary or manifest.get("split_counts", {}),
            evaluation_metrics={
                "evidence_disclaimer": manifest.get("evidence_disclaimer"),
                "calibrated_champion_holdout": manifest.get("calibrated_champion_holdout", {}),
                "candidate_comparison": manifest.get("candidate_comparison", {}),
                "global_shap_importance": manifest.get("global_shap_importance", {}),
            },
            training_code_repository=training_code_repository,
            training_code_commit_hash=str(manifest.get("training_code_commit_hash", "0" * 40)),
            training_environment_spec={"python": "3.13", "mlflow_enabled": bool(mlflow_run_id)},
            training_dataset_uri=str(manifest["training_dataset_uri"]),
            training_dataset_sha256=str(manifest["training_dataset_sha256"]),
        ),
    )

    ver_row.deployment_stage = "NONE"
    ver_row.traffic_split_pct = 0.0
    ver_row.mlflow_run_id = mlflow_run_id
    ver_row.mlflow_model_uri = mlflow_model_uri
    ver_row.manifest_signature = signature
    ver_row.dataset_lineage = {
        "training_dataset_uri": manifest.get("training_dataset_uri"),
        "training_dataset_sha256": manifest.get("training_dataset_sha256"),
        "split_counts": manifest.get("split_counts", {}),
    }
    ver_row.fairness_summary = manifest.get("subgroup_performance", {})
    await db.commit()
    await db.refresh(ver_row)
    return ver_row
