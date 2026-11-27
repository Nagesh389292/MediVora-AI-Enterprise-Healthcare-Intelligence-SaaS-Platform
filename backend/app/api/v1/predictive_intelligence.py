"""
Phase 5 Clinical Predictive Intelligence, Governance, Evidence & Monitoring Router.
Mounted at `/api/v1/predictive-intelligence`.
Every endpoint enforces JWT authentication, server-side tenant isolation (`organization_id`),
strict RBAC, and clinical non-autonomy safeguards.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import require_roles
from app.core.cache import tenant_cache
from app.core.database import get_db
from app.core.utils import record_audit_log
from app.intelligence.care_gaps.care_gap_service import CareGapDetectionService
from app.intelligence.capacity.forecast_service import CapacityForecastingService
from app.intelligence.governance.workflow_service import (
    GovernanceWorkflowError,
    GovernanceWorkflowService,
)
from app.intelligence.inference.risk_service import RiskInferenceService
from app.intelligence.models.loader import GovernanceModelError
from app.intelligence.monitoring.drift_service import DriftMonitoringService
from app.intelligence.schemas.governance import (
    CareGapActionRequest,
    ClinicianReviewCreateRequest,
    DriftComputeRequest,
    DriftReviewUpdateRequest,
    EvidenceIngestRequest,
    EvidenceSupersedeRequest,
    EvidenceVerifyRequest,
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
    ModelLifecycleTransitionRequest,
    ModelRollbackRequest,
    OutcomeRecordCreateRequest,
    PredictionRunRequest,
    WorkforceScenarioCreateRequest,
)
from app.intelligence.security.idp_validator import InstitutionalAuthError
from app.intelligence.sentinel.sentinel_bridge import SentinelBridge
from app.models.all_models import Encounter, Patient, User
from app.models.governance_models import (
    ClinicalFollowupEvidenceRecord,
    ClinicalPredictionReview,
    MLDriftMetric,
    MLFeatureDefinition,
    MLGroundTruthOutcome,
    MLModel,
    MLModelApproval,
    MLModelVersion,
    MLPredictionLog,
    WorkforceCapacityScenario,
)

router = APIRouter(prefix="/predictive-intelligence", tags=["Predictive Intelligence (Phase 5)"])

CLINICAL_OR_ADMIN = ["ADMIN", "DOCTOR", "NURSE", "CHIEF_MEDICAL_OFFICER", "ATTENDING_PHYSICIAN"]
GOVERNANCE_VIEWERS = ["ADMIN", "DOCTOR", "NURSE", "REGISTRAR", "QUALITY_DIRECTOR", "CHIEF_MEDICAL_OFFICER"]
EVIDENCE_AUTHORITY = ["REGISTRAR", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"]


def _serialize_model_version(v: MLModelVersion, model: Optional[MLModel] = None) -> Dict[str, Any]:
    return {
        "id": v.id,
        "organization_id": v.organization_id,
        "model_id": v.model_id,
        "model_name": model.model_name if model else None,
        "clinical_domain": model.clinical_domain if model else None,
        "version": v.version,
        "model_purpose": v.model_purpose,
        "target_endpoint": v.target_endpoint,
        "target_definition": v.target_definition,
        "intended_use_specification": v.intended_use_specification,
        "prohibited_use_limitations": v.prohibited_use_limitations,
        "artifact_uri": v.artifact_uri,
        "artifact_sha256": v.artifact_sha256,
        "feature_set_version": v.feature_set_version,
        "hyperparameters": v.hyperparameters,
        "training_dataset_summary": v.training_dataset_summary,
        "evaluation_metrics": v.evaluation_metrics,
        "training_code_repository": v.training_code_repository,
        "training_code_commit_hash": v.training_code_commit_hash,
        "training_dataset_uri": v.training_dataset_uri,
        "training_dataset_sha256": v.training_dataset_sha256,
        "status": v.status,
        "deployment_stage": getattr(v, "deployment_stage", "NONE"),
        "traffic_split_pct": getattr(v, "traffic_split_pct", 0.0),
        "mlflow_run_id": getattr(v, "mlflow_run_id", None),
        "mlflow_model_uri": getattr(v, "mlflow_model_uri", None),
        "manifest_signature": getattr(v, "manifest_signature", None),
        "dataset_lineage": getattr(v, "dataset_lineage", None) or {},
        "fairness_summary": getattr(v, "fairness_summary", None) or {},
        "created_by_user_id": v.created_by_user_id,
        "registered_at": v.registered_at.isoformat() if v.registered_at else None,
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


def _serialize_prediction(
    p: MLPredictionLog,
    patient_name: Optional[str] = None,
    reviews: Optional[List[ClinicalPredictionReview]] = None,
) -> Dict[str, Any]:
    return {
        "id": p.id,
        "organization_id": p.organization_id,
        "patient_id": p.patient_id,
        "patient_name": patient_name or p.patient_id,
        "encounter_id": p.encounter_id,
        "model_version_id": p.model_version_id,
        "prediction_endpoint": p.prediction_endpoint,
        "prediction_index_timestamp": p.prediction_index_timestamp.isoformat() if p.prediction_index_timestamp else None,
        "feature_availability_timestamp": p.feature_availability_timestamp.isoformat() if p.feature_availability_timestamp else None,
        "inference_timestamp": p.inference_timestamp.isoformat() if p.inference_timestamp else None,
        "input_snapshot_digest": p.input_snapshot_digest,
        "feature_snapshot_encrypted": True,
        "feature_snapshot_key_id": (p.feature_snapshot_payload or {}).get("key_id"),
        "feature_set_version": p.feature_set_version,
        "model_artifact_sha256": p.model_artifact_sha256,
        "raw_score": p.raw_score,
        "calibrated_probability": p.calibrated_probability,
        "risk_tier": p.risk_tier,
        "feature_completeness_score": p.feature_completeness_score,
        "top_shap_factors": p.top_shap_factors or [],
        "status": p.status,
        "deployment_role": getattr(p, "deployment_role", "CHAMPION"),
        "inference_latency_ms": getattr(p, "inference_latency_ms", None),
        "cache_hit": bool(getattr(p, "cache_hit", False)),
        "shadow_parent_prediction_id": getattr(p, "shadow_parent_prediction_id", None),
        "error_code": p.error_code,
        "error_message": p.error_message,
        "reviews": [
            {
                "id": r.id,
                "reviewing_user_id": r.reviewing_user_id,
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
                "disposition": r.disposition,
                "override_risk": r.override_risk,
                "clinical_notes": r.clinical_notes,
                "override_rationale": r.override_rationale,
            }
            for r in (reviews or [])
        ],
    }


def _serialize_drift_metric(r: MLDriftMetric) -> Dict[str, Any]:
    return {
        "id": r.id,
        "model_version_id": r.model_version_id,
        "drift_type": r.drift_type,
        "metric_definition": getattr(r, "metric_definition", "PSI_CALIBRATION_SUITE_V1"),
        "psi_warning_threshold": getattr(r, "psi_warning_threshold", 0.10),
        "psi_critical_threshold": getattr(r, "psi_critical_threshold", 0.25),
        "window_start": r.window_start.isoformat() if r.window_start else None,
        "window_end": r.window_end.isoformat() if r.window_end else None,
        "population_stability_index": r.population_stability_index,
        "max_feature_psi": r.max_feature_psi,
        "feature_drift_details": r.feature_drift_details,
        "expected_calibration_error": r.expected_calibration_error,
        "brier_score": r.brier_score,
        "observed_to_expected_ratio": r.observed_to_expected_ratio,
        "missingness_rates": r.missingness_rates,
        "decryption_error_count": getattr(r, "decryption_error_count", 0) or 0,
        "calibration_bins": getattr(r, "calibration_bins", None) or [],
        "subgroup_fairness_metrics": getattr(r, "subgroup_fairness_metrics", None) or {},
        "missingness_drift_details": getattr(r, "missingness_drift_details", None) or {},
        "alert_dispatched": bool(getattr(r, "alert_dispatched", False)),
        "drift_alert_level": r.drift_alert_level,
        "review_status": r.review_status,
        "reviewed_by_user_id": r.reviewed_by_user_id,
        "review_notes": r.review_notes,
        "computed_at": r.computed_at.isoformat() if r.computed_at else None,
    }


class Phase6DPredictionRunRequest(PredictionRunRequest):
    model_version_id: Optional[str] = None


class StageShadowRequest(BaseModel):
    traffic_split_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class PromoteChampionRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


@router.get("/evaluation-summary")
async def get_model_evaluation_summary(
    current_user: User = Depends(require_roles(GOVERNANCE_VIEWERS)),
):
    """Returns Task 1B offline evaluation metrics with explicit synthetic-data disclaimer."""
    report_path = Path(__file__).resolve().parents[4] / "docs" / "ml" / "model_evaluation_report.json"
    if not report_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation report not yet generated.")
    return json.loads(report_path.read_text(encoding="utf-8"))


@router.get("/models")
async def list_governed_models(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(GOVERNANCE_VIEWERS)),
):
    cached = tenant_cache.get("governed_models", current_user.organization_id)
    if cached is not None:
        return cached
    models = (
        await db.execute(
            select(MLModel)
            .where(MLModel.organization_id == current_user.organization_id)
            .order_by(MLModel.created_at.desc())
        )
    ).scalars().all()
    model_map = {m.id: m for m in models}

    versions = (
        await db.execute(
            select(MLModelVersion)
            .where(MLModelVersion.organization_id == current_user.organization_id)
            .order_by(desc(MLModelVersion.created_at))
        )
    ).scalars().all()

    approvals = (
        await db.execute(
            select(MLModelApproval)
            .where(MLModelApproval.organization_id == current_user.organization_id)
            .order_by(MLModelApproval.event_sequence.asc())
        )
    ).scalars().all()
    approvals_by_ver: Dict[str, List[Dict[str, Any]]] = {}
    for a in approvals:
        approvals_by_ver.setdefault(a.model_version_id, []).append(
            {
                "id": a.id,
                "event_sequence": a.event_sequence,
                "event_type": a.event_type,
                "actor_user_id": a.actor_user_id,
                "actor_role": a.actor_role,
                "review_decision": a.review_decision,
                "review_notes": a.review_notes,
                "ethical_bias_attestation": a.ethical_bias_attestation,
                "assertion_receipt": a.assertion_receipt,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
        )

    features = (
        await db.execute(
            select(MLFeatureDefinition)
            .where(MLFeatureDefinition.organization_id == current_user.organization_id)
            .order_by(MLFeatureDefinition.feature_name.asc())
        )
    ).scalars().all()

    result = {
        "models": [
            {
                "id": m.id,
                "model_name": m.model_name,
                "task_type": m.task_type,
                "clinical_domain": m.clinical_domain,
                "description": m.description,
                "is_active": m.is_active,
            }
            for m in models
        ],
        "versions": [
            {**_serialize_model_version(v, model_map.get(v.model_id)), "approvals": approvals_by_ver.get(v.id, [])}
            for v in versions
        ],
        "feature_definitions": [
            {
                "id": f.id,
                "feature_name": f.feature_name,
                "feature_version": f.feature_version,
                "feature_group": f.feature_group,
                "data_type": f.data_type,
                "unit_of_measure": f.unit_of_measure,
                "source_table": f.source_table,
                "source_column": f.source_column,
                "temporal_window_hours": f.temporal_window_hours,
                "lookahead_restriction_hours": f.lookahead_restriction_hours,
                "imputation_strategy": f.imputation_strategy,
                "clinical_rationale": f.clinical_rationale,
            }
            for f in features
        ],
    }
    tenant_cache.set("governed_models", current_user.organization_id, result, ttl_seconds=30.0)
    return result


@router.post("/models", status_code=status.HTTP_201_CREATED)
async def create_governed_model(
    payload: MLModelCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN"])),
):
    try:
        row = await GovernanceWorkflowService.create_model(db, current_user.organization_id, payload)
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        return {"id": row.id, "model_name": row.model_name, "task_type": row.task_type, "clinical_domain": row.clinical_domain}
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/models/versions", status_code=status.HTTP_201_CREATED)
async def register_model_version(
    payload: MLModelVersionCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR"])),
):
    try:
        ver = await GovernanceWorkflowService.create_model_version(
            db, current_user.organization_id, current_user.id, payload
        )
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        return _serialize_model_version(ver)
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/models/versions/{model_version_id}/transition")
async def transition_model_version(
    model_version_id: str,
    payload: ModelLifecycleTransitionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN"])),
):
    try:
        ver = await GovernanceWorkflowService.transition_model_version(
            db, current_user.organization_id, model_version_id, payload.target_status
        )
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        return _serialize_model_version(ver)
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/models/versions/{model_version_id}/approvals")
async def approve_or_review_model_version(
    model_version_id: str,
    payload: ModelApprovalEventRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER"])),
):
    try:
        res = await GovernanceWorkflowService.record_approval_event(
            db=db,
            organization_id=current_user.organization_id,
            model_version_id=model_version_id,
            actor_user_id=current_user.id,
            payload=payload,
        )
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        return res
    except (GovernanceWorkflowError, InstitutionalAuthError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.get("/eligible-encounters")
async def list_eligible_encounters(
    limit: int = Query(default=40, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """Lists completed inpatient/discharged encounters in caller's organization for governed prediction."""
    encs = (
        await db.execute(
            select(Encounter, Patient)
            .join(Patient, Encounter.patient_id == Patient.id)
            .where(
                Encounter.organization_id == current_user.organization_id,
                (Encounter.ended_at.isnot(None)) | (Encounter.status == "COMPLETED"),
            )
            .order_by(desc(Encounter.ended_at), desc(Encounter.started_at))
            .limit(limit)
        )
    ).all()

    return [
        {
            "encounter_id": e.id,
            "patient_id": p.id,
            "patient_name": f"{p.first_name} {p.last_name}",
            "mrn": p.mrn,
            "encounter_type": e.encounter_type,
            "started_at": e.started_at.isoformat() if e.started_at else None,
            "ended_at": (e.ended_at or e.started_at).isoformat() if (e.ended_at or e.started_at) else None,
            "chief_complaint": e.chief_complaint,
        }
        for e, p in encs
    ]


@router.post("/predictions/run")
async def run_governed_prediction(
    payload: Phase6DPredictionRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    try:
        res = await RiskInferenceService.run_prediction(
            db=db,
            organization_id=current_user.organization_id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            target_endpoint=payload.target_endpoint,
            prediction_index_timestamp=payload.prediction_index_timestamp,
            simulate_insufficient_data=payload.simulate_insufficient_data,
            trigger_sentinel_alert=payload.trigger_sentinel_alert,
            model_version_id=payload.model_version_id,
        )
        pat = (
            await db.execute(
                select(Patient).where(
                    Patient.id == payload.patient_id,
                    Patient.organization_id == current_user.organization_id,
                )
            )
        ).scalars().first()
        pat_name = f"{pat.first_name} {pat.last_name}" if pat else payload.patient_id
        return {
            "prediction": _serialize_prediction(res["prediction"], patient_name=pat_name),
            "sentinel_alert": res["sentinel_alert"],
            "model_version": res["model_version"],
            "model_base_algorithm": res["model_base_algorithm"],
            "inference_latency_ms": res.get("inference_latency_ms"),
            "cache_hit": res.get("cache_hit", False),
            "deployment_role": res.get("deployment_role", "CHAMPION"),
            "shadow_count": res.get("shadow_count", 0),
            "clinical_advisory_notice": res["clinical_advisory_notice"],
        }
    except GovernanceModelError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/predictions")
async def list_predictions(
    risk_tier: Optional[str] = Query(default=None),
    target_endpoint: Optional[str] = Query(default=None),
    deployment_role: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    stmt = select(MLPredictionLog).where(
        MLPredictionLog.organization_id == current_user.organization_id
    )
    if risk_tier:
        stmt = stmt.where(MLPredictionLog.risk_tier == risk_tier)
    if target_endpoint:
        stmt = stmt.where(MLPredictionLog.prediction_endpoint == target_endpoint)
    if deployment_role:
        stmt = stmt.where(MLPredictionLog.deployment_role == deployment_role)
    stmt = stmt.order_by(desc(MLPredictionLog.inference_timestamp)).limit(limit)

    preds = (await db.execute(stmt)).scalars().all()
    if not preds:
        return []

    pat_ids = list({p.patient_id for p in preds})
    pat_rows = (
        await db.execute(
            select(Patient).where(
                Patient.organization_id == current_user.organization_id,
                Patient.id.in_(pat_ids),
            )
        )
    ).scalars().all()
    pat_map = {p.id: f"{p.first_name} {p.last_name}" for p in pat_rows}

    pred_ids = [p.id for p in preds]
    rev_rows = (
        await db.execute(
            select(ClinicalPredictionReview)
            .where(
                ClinicalPredictionReview.organization_id == current_user.organization_id,
                ClinicalPredictionReview.prediction_id.in_(pred_ids),
            )
            .order_by(desc(ClinicalPredictionReview.reviewed_at))
        )
    ).scalars().all()
    rev_map: Dict[str, List[ClinicalPredictionReview]] = {}
    for r in rev_rows:
        rev_map.setdefault(r.prediction_id, []).append(r)

    return [
        _serialize_prediction(p, patient_name=pat_map.get(p.patient_id), reviews=rev_map.get(p.id, []))
        for p in preds
    ]


@router.post("/predictions/{prediction_id}/reviews", status_code=status.HTTP_201_CREATED)
async def submit_clinician_prediction_review(
    prediction_id: str,
    payload: ClinicianReviewCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["DOCTOR", "CHIEF_MEDICAL_OFFICER", "ATTENDING_PHYSICIAN"])),
):
    try:
        rev = await GovernanceWorkflowService.submit_clinician_review(
            db=db,
            organization_id=current_user.organization_id,
            prediction_id=prediction_id,
            reviewer_user_id=current_user.id,
            payload=payload,
        )
        return {
            "id": rev.id,
            "prediction_id": rev.prediction_id,
            "reviewing_user_id": rev.reviewing_user_id,
            "disposition": rev.disposition,
            "override_risk": rev.override_risk,
            "override_rationale": rev.override_rationale,
            "reviewed_at": rev.reviewed_at.isoformat() if rev.reviewed_at else None,
        }
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/sentinel-overview")
async def get_sentinel_predictive_overview(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    return await SentinelBridge.get_sentinel_overview(db, current_user.organization_id)


@router.get("/evidence")
async def list_followup_evidence(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(GOVERNANCE_VIEWERS)),
):
    rows = (
        await db.execute(
            select(ClinicalFollowupEvidenceRecord)
            .where(ClinicalFollowupEvidenceRecord.organization_id == current_user.organization_id)
            .order_by(desc(ClinicalFollowupEvidenceRecord.ingested_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "patient_id": r.patient_id,
            "index_encounter_id": r.index_encounter_id,
            "target_endpoint": r.target_endpoint,
            "evidence_source_type": r.evidence_source_type,
            "source_feed_identifier": r.source_feed_identifier,
            "source_receipt_identifier": r.source_receipt_identifier,
            "raw_payload_sha256": r.raw_payload_sha256,
            "coverage_days": r.coverage_days,
            "verification_status": r.verification_status,
            "verified_by_user_id": r.verified_by_user_id,
            "superseded_by_evidence_id": r.superseded_by_evidence_id,
            "supersede_reason": r.supersede_reason,
            "ingested_at": r.ingested_at.isoformat() if r.ingested_at else None,
        }
        for r in rows
    ]


@router.post("/evidence", status_code=status.HTTP_201_CREATED)
async def ingest_followup_evidence(
    payload: EvidenceIngestRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "REGISTRAR", "QUALITY_DIRECTOR", "CHIEF_MEDICAL_OFFICER"])),
):
    try:
        r = await GovernanceWorkflowService.ingest_evidence(db, current_user.organization_id, payload)
        return {"id": r.id, "verification_status": r.verification_status, "raw_payload_sha256": r.raw_payload_sha256, "coverage_days": r.coverage_days}
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/evidence/{evidence_id}/verify")
async def verify_followup_evidence(
    evidence_id: str,
    payload: EvidenceVerifyRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(EVIDENCE_AUTHORITY)),
):
    try:
        r = await GovernanceWorkflowService.verify_evidence(
            db=db,
            organization_id=current_user.organization_id,
            evidence_id=evidence_id,
            actor_user_id=current_user.id,
            external_receipt_id=payload.external_receipt_id,
            idp_bearer_token=payload.idp_bearer_token,
        )
        return {"id": r.id, "verification_status": r.verification_status, "source_receipt_identifier": r.source_receipt_identifier}
    except (GovernanceWorkflowError, InstitutionalAuthError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.post("/evidence/{evidence_id}/supersede")
async def supersede_followup_evidence(
    evidence_id: str,
    payload: EvidenceSupersedeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(EVIDENCE_AUTHORITY)),
):
    try:
        r = await GovernanceWorkflowService.supersede_evidence(
            db=db,
            organization_id=current_user.organization_id,
            old_evidence_id=evidence_id,
            replacement_evidence_id=payload.replacement_evidence_id,
            actor_user_id=current_user.id,
            reason=payload.reason,
            idp_bearer_token=payload.idp_bearer_token,
        )
        return {"id": r.id, "verification_status": r.verification_status, "superseded_by_evidence_id": r.superseded_by_evidence_id}
    except (GovernanceWorkflowError, InstitutionalAuthError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.get("/outcomes")
async def list_ground_truth_outcomes(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(GOVERNANCE_VIEWERS)),
):
    rows = (
        await db.execute(
            select(MLGroundTruthOutcome)
            .where(MLGroundTruthOutcome.organization_id == current_user.organization_id)
            .order_by(desc(MLGroundTruthOutcome.recorded_at))
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "patient_id": r.patient_id,
            "index_encounter_id": r.index_encounter_id,
            "evidence_record_id": r.evidence_record_id,
            "target_endpoint": r.target_endpoint,
            "outcome_state": r.outcome_state,
            "ascertainment_source": r.ascertainment_source,
            "adjudication_status": r.adjudication_status,
            "is_training_eligible": r.is_training_eligible,
            "invalidation_reason": r.invalidation_reason,
            "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
        }
        for r in rows
    ]


@router.post("/outcomes", status_code=status.HTTP_201_CREATED)
async def create_ground_truth_outcome(
    payload: OutcomeRecordCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "REGISTRAR", "QUALITY_DIRECTOR", "CHIEF_MEDICAL_OFFICER"])),
):
    try:
        r = await GovernanceWorkflowService.record_ground_truth_outcome(
            db, current_user.organization_id, payload
        )
        return {"id": r.id, "outcome_state": r.outcome_state, "adjudication_status": r.adjudication_status}
    except GovernanceWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/drift/compute", status_code=status.HTTP_201_CREATED)
async def compute_model_drift(
    payload: DriftComputeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR"])),
):
    try:
        row = await DriftMonitoringService.compute_and_record_drift(
            db=db,
            organization_id=current_user.organization_id,
            model_version_id=payload.model_version_id,
            window_days=payload.window_days,
        )
        return _serialize_drift_metric(row)
    except GovernanceModelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/drift")
async def list_model_drift(
    model_version_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "NURSE", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"])),
):
    rows = await DriftMonitoringService.list_drift_metrics(
        db, current_user.organization_id, model_version_id=model_version_id
    )
    return [_serialize_drift_metric(r) for r in rows]


@router.post("/drift/{drift_id}/review")
async def review_drift_metric(
    drift_id: str,
    payload: DriftReviewUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER"])),
):
    row = (
        await db.execute(
            select(MLDriftMetric).where(
                MLDriftMetric.id == drift_id,
                MLDriftMetric.organization_id == current_user.organization_id,
            )
        )
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drift metric record not found.")

    row.review_status = payload.review_status
    row.reviewed_by_user_id = current_user.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_notes = payload.review_notes
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "review_status": row.review_status, "reviewed_by_user_id": row.reviewed_by_user_id}


@router.get("/telemetry/inference")
async def get_inference_telemetry(
    target_endpoint: Optional[str] = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(list(set(CLINICAL_OR_ADMIN + GOVERNANCE_VIEWERS)))),
):
    """Returns inference latency percentiles (p50/p95), cache hit rate, abstention rate, and Champion vs Shadow parity."""
    since_ts = datetime.now(timezone.utc) - timedelta(days=window_days)
    stmt = select(MLPredictionLog).where(
        MLPredictionLog.organization_id == current_user.organization_id,
        MLPredictionLog.inference_timestamp >= since_ts,
    )
    if target_endpoint:
        stmt = stmt.where(MLPredictionLog.prediction_endpoint == target_endpoint)
    stmt = stmt.order_by(desc(MLPredictionLog.inference_timestamp)).limit(500)
    logs = (await db.execute(stmt)).scalars().all()

    total = len(logs)
    champion_logs = [p for p in logs if getattr(p, "deployment_role", "CHAMPION") == "CHAMPION"]
    shadow_logs = [p for p in logs if getattr(p, "deployment_role", "CHAMPION") == "SHADOW"]
    latencies = [float(p.inference_latency_ms) for p in logs if getattr(p, "inference_latency_ms", None) is not None]
    cache_hits = sum(1 for p in logs if bool(getattr(p, "cache_hit", False)))
    abstentions = sum(1 for p in champion_logs if p.status == "INSUFFICIENT_DATA")
    degraded = sum(1 for p in champion_logs if p.status == "DEGRADED_FALLBACK")
    failed = sum(1 for p in champion_logs if p.status == "FAILED")

    p50_ms = round(float(np.percentile(latencies, 50)), 2) if latencies else 0.0
    p95_ms = round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0
    mean_ms = round(float(np.mean(latencies)), 2) if latencies else 0.0

    ver_rows = (
        await db.execute(
            select(MLModelVersion).where(MLModelVersion.organization_id == current_user.organization_id)
        )
    ).scalars().all()
    ver_label_map = {v.id: v.version for v in ver_rows}

    by_id = {p.id: p for p in logs}
    comparisons: List[Dict[str, Any]] = []
    disagreements = 0
    abs_deltas: List[float] = []
    for sh in shadow_logs:
        parent_id = getattr(sh, "shadow_parent_prediction_id", None)
        ch = by_id.get(parent_id) if parent_id else None
        if ch is None:
            continue
        tier_diff = sh.risk_tier != ch.risk_tier
        if tier_diff:
            disagreements += 1
        prob_delta: Optional[float] = None
        if sh.calibrated_probability is not None and ch.calibrated_probability is not None:
            prob_delta = round(abs(float(sh.calibrated_probability) - float(ch.calibrated_probability)), 4)
            abs_deltas.append(prob_delta)
        comparisons.append(
            {
                "champion_prediction_id": ch.id,
                "shadow_prediction_id": sh.id,
                "patient_id": ch.patient_id,
                "target_endpoint": ch.prediction_endpoint,
                "champion_version": ver_label_map.get(ch.model_version_id, ch.model_version_id[:8]),
                "shadow_version": ver_label_map.get(sh.model_version_id, sh.model_version_id[:8]),
                "champion_prob": ch.calibrated_probability,
                "shadow_prob": sh.calibrated_probability,
                "champion_tier": ch.risk_tier,
                "shadow_tier": sh.risk_tier,
                "tier_disagreement": tier_diff,
                "abs_prob_delta": prob_delta,
                "shadow_latency_ms": getattr(sh, "inference_latency_ms", None),
                "inference_timestamp": sh.inference_timestamp.isoformat() if sh.inference_timestamp else None,
            }
        )

    paired_count = len(comparisons)
    return {
        "window_days": window_days,
        "target_endpoint": target_endpoint or "ALL",
        "total_predictions": total,
        "champion_predictions": len(champion_logs),
        "shadow_predictions": len(shadow_logs),
        "cache_hits": cache_hits,
        "cache_hit_rate": round(cache_hits / total, 4) if total > 0 else 0.0,
        "abstention_count": abstentions,
        "abstention_rate": round(abstentions / len(champion_logs), 4) if champion_logs else 0.0,
        "degraded_fallback_count": degraded,
        "failed_count": failed,
        "latency_p50_ms": p50_ms,
        "latency_p95_ms": p95_ms,
        "latency_mean_ms": mean_ms,
        "shadow_paired_count": paired_count,
        "shadow_disagreement_count": disagreements,
        "shadow_disagreement_rate": round(disagreements / paired_count, 4) if paired_count > 0 else 0.0,
        "mean_abs_prob_delta": round(float(np.mean(abs_deltas)), 4) if abs_deltas else 0.0,
        "recent_shadow_comparisons": comparisons[:20],
        "validation_scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
    }


@router.post("/models/versions/{model_version_id}/stage-shadow")
async def stage_shadow_model_version(
    model_version_id: str,
    payload: StageShadowRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "CHIEF_MEDICAL_OFFICER", "DOCTOR"])),
):
    """Stages an APPROVED model version as SHADOW with optional traffic split metadata."""
    stage_fn = getattr(GovernanceWorkflowService, "stage_shadow_version", None)
    if not callable(stage_fn):
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Shadow staging workflow service is unavailable.",
        )
    try:
        res = await stage_fn(
            db,
            current_user.organization_id,
            model_version_id,
            payload.traffic_split_pct,
            current_user.id,
        )
        return res if isinstance(res, dict) else _serialize_model_version(res)
    except InstitutionalAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except (GovernanceWorkflowError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/models/versions/{model_version_id}/promote-champion")
async def promote_champion_model_version(
    model_version_id: str,
    payload: PromoteChampionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "CHIEF_MEDICAL_OFFICER", "DOCTOR"])),
):
    """Promotes an APPROVED/SHADOW model version to active CHAMPION for its endpoint."""
    promote_fn = getattr(GovernanceWorkflowService, "promote_to_champion", None)
    if not callable(promote_fn):
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Champion promotion workflow service is unavailable.",
        )
    try:
        res = await promote_fn(
            db,
            current_user.organization_id,
            model_version_id,
            current_user.id,
            payload.reason,
        )
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        return res if isinstance(res, dict) else _serialize_model_version(res)
    except InstitutionalAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except (GovernanceWorkflowError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/models/versions/{model_version_id}/rollback")
async def rollback_governed_model_version(
    model_version_id: str,
    payload: ModelRollbackRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER"])),
):
    """Retires a degraded APPROVED/DEPRECATED model version via governed REVOKED event and identifies prior fallback."""
    try:
        res = await GovernanceWorkflowService.record_approval_event(
            db=db,
            organization_id=current_user.organization_id,
            model_version_id=model_version_id,
            actor_user_id=current_user.id,
            payload=ModelApprovalEventRequest(
                event_type="REVOKED",
                review_decision="REVOKED",
                review_notes=f"Governed rollback triggered: {payload.reason}",
            ),
        )
        tenant_cache.invalidate("governed_models", current_user.organization_id)
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == current_user.organization_id,
                )
            )
        ).scalars().first()
        fallback = None
        if ver:
            fallback = (
                await db.execute(
                    select(MLModelVersion).where(
                        MLModelVersion.organization_id == current_user.organization_id,
                        MLModelVersion.target_endpoint == ver.target_endpoint,
                        MLModelVersion.status == "APPROVED",
                        MLModelVersion.id != model_version_id,
                    ).order_by(desc(MLModelVersion.created_at))
                )
            ).scalars().first()
        return {
            **res,
            "fallback_mode": "PRIOR_APPROVED_VERSION" if fallback else "RULE_BASED_LACE_BENCHMARK_FALLBACK",
            "fallback_version_id": fallback.id if fallback else None,
            "fallback_version": fallback.version if fallback else "LACE_RULE_FALLBACK",
        }
    except (GovernanceWorkflowError, InstitutionalAuthError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.get("/care-gaps")
async def list_proactive_care_gaps(
    patient_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """Detects overdue labs, missing post-discharge follow-ups, and chronic care-monitoring gaps."""
    return await CareGapDetectionService.detect_organization_care_gaps(
        db=db,
        organization_id=current_user.organization_id,
        patient_id=patient_id,
        limit=limit,
    )


@router.post("/care-gaps/{gap_id}/action")
async def act_on_proactive_care_gap(
    gap_id: str,
    payload: CareGapActionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """Audited Nurse Navigator / Clinician action on a detected care gap."""
    try:
        return await CareGapDetectionService.navigator_act_on_care_gap(
            db=db,
            organization_id=current_user.organization_id,
            actor_user_id=current_user.id,
            gap_id=gap_id,
            patient_id=payload.patient_id,
            gap_category=payload.gap_category,
            action=payload.action,
            resolution_notes=payload.resolution_notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/capacity-forecast")
async def get_capacity_and_los_forecast(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """24h/48h/7d departmental occupancy forecast and ELOS vs ALOS discharge bottlenecks."""
    return await CapacityForecastingService.get_capacity_and_los_forecast(
        db=db,
        organization_id=current_user.organization_id,
    )


@router.get("/workforce-capacity")
async def get_workforce_capacity_planning(
    demand_growth_pct: float = Query(default=0.0, ge=-30.0, le=50.0),
    best_case_upside_pct: float = Query(default=12.0, ge=0.0, le=50.0),
    practice: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """
    Workforce & Practice Capacity Planning API:
      - Data cleansing & IQR outlier dampening ledger
      - Rolling 3-quarter forecast (2 high-likelihood + 1 best-case runway)
      - Role & practice supply/demand slicing with hiring vs cross-skill guidance
      - Forecast accuracy vs actuals (MAPE & Bias)
    """
    return await CapacityForecastingService.get_workforce_capacity_planning(
        db=db,
        organization_id=current_user.organization_id,
        demand_growth_pct=demand_growth_pct,
        best_case_upside_pct=best_case_upside_pct,
        practice_filter=practice,
    )


def _serialize_workforce_scenario(row: WorkforceCapacityScenario) -> Dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "created_by_user_id": row.created_by_user_id,
        "scenario_name": row.scenario_name,
        "practice_area": row.practice_area,
        "demand_growth_pct": row.demand_growth_pct,
        "best_case_upside_pct": row.best_case_upside_pct,
        "notes": row.notes,
        "forecast_snapshot": row.forecast_snapshot or {},
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("/workforce-capacity/scenarios")
async def list_workforce_scenarios(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """List saved Workforce & Capacity planning scenarios for the caller's organization."""
    rows = (
        await db.execute(
            select(WorkforceCapacityScenario)
            .where(
                WorkforceCapacityScenario.organization_id == current_user.organization_id,
                WorkforceCapacityScenario.is_archived == False,
            )
            .order_by(desc(WorkforceCapacityScenario.created_at))
            .limit(50)
        )
    ).scalars().all()
    return [_serialize_workforce_scenario(r) for r in rows]


@router.post("/workforce-capacity/scenarios", status_code=status.HTTP_201_CREATED)
async def create_workforce_scenario(
    payload: WorkforceScenarioCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"])),
):
    """Compute a reproducible Workforce & Capacity snapshot server-side and persist it with audit logging."""
    practice_arg = None if payload.practice_area.upper() == "ALL" else payload.practice_area
    computed = await CapacityForecastingService.get_workforce_capacity_planning(
        db=db,
        organization_id=current_user.organization_id,
        demand_growth_pct=payload.demand_growth_pct,
        best_case_upside_pct=payload.best_case_upside_pct,
        practice_filter=practice_arg,
    )
    roles = computed.get("practice_roles", [])
    snapshot = {
        "rolling_quarters": computed.get("rolling_quarters", []),
        "hiring_signals": sum(1 for r in roles if r.get("recommended_action") == "IN_HOUSE_HIRING"),
        "cross_skill_signals": sum(1 for r in roles if r.get("recommended_action") == "CROSS_SKILL_INTERNAL"),
        "mape": computed.get("forecast_accuracy", {}).get("mean_abs_pct_error_mape"),
        "anomalies_corrected": computed.get("data_preparation", {}).get("anomalies_corrected"),
    }
    now = datetime.now(timezone.utc)
    scenario = WorkforceCapacityScenario(
        id=str(uuid.uuid4()),
        organization_id=current_user.organization_id,
        created_by_user_id=current_user.id,
        scenario_name=payload.scenario_name.strip(),
        practice_area=payload.practice_area.strip(),
        demand_growth_pct=payload.demand_growth_pct,
        best_case_upside_pct=payload.best_case_upside_pct,
        notes=payload.notes.strip() if payload.notes else None,
        forecast_snapshot=snapshot,
        is_archived=False,
        created_at=now,
        updated_at=now,
    )
    db.add(scenario)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="WORKFORCE_SCENARIO_CREATED",
        resource_type="WORKFORCE_CAPACITY_SCENARIO",
        resource_id=scenario.id,
        ip_address=request.client.host if request.client else None,
        details={
            "scenario_name": scenario.scenario_name,
            "practice_area": scenario.practice_area,
            "demand_growth_pct": scenario.demand_growth_pct,
            "best_case_upside_pct": scenario.best_case_upside_pct,
        },
    )
    await db.commit()
    await db.refresh(scenario)
    return _serialize_workforce_scenario(scenario)


@router.delete("/workforce-capacity/scenarios/{scenario_id}")
async def archive_workforce_scenario(
    scenario_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"])),
):
    """Archive a saved Workforce & Capacity scenario (creator or administrative leadership only)."""
    row = (
        await db.execute(
            select(WorkforceCapacityScenario).where(
                WorkforceCapacityScenario.id == scenario_id,
                WorkforceCapacityScenario.organization_id == current_user.organization_id,
                WorkforceCapacityScenario.is_archived == False,
            )
        )
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workforce scenario not found.")

    role_upper = (current_user.role or "").upper()
    if role_upper not in {"ADMIN", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"} and row.created_by_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the scenario creator or administrative leadership can archive this scenario.",
        )

    row.is_archived = True
    row.updated_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="WORKFORCE_SCENARIO_ARCHIVED",
        resource_type="WORKFORCE_CAPACITY_SCENARIO",
        resource_id=row.id,
        ip_address=request.client.host if request.client else None,
        details={"scenario_name": row.scenario_name},
    )
    await db.commit()
    return {"status": "archived", "id": row.id}


@router.get("/patient/{patient_id}/summary")
async def get_patient_predictive_summary(
    patient_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(CLINICAL_OR_ADMIN)),
):
    """Returns patient-scoped predictions, latest SHAP factors, eligible encounters, and care gaps for inline chart cards."""
    pat = (
        await db.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.organization_id == current_user.organization_id,
            )
        )
    ).scalars().first()
    if pat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found in organization.")

    preds = (
        await db.execute(
            select(MLPredictionLog)
            .where(
                MLPredictionLog.organization_id == current_user.organization_id,
                MLPredictionLog.patient_id == patient_id,
            )
            .order_by(desc(MLPredictionLog.inference_timestamp))
            .limit(10)
        )
    ).scalars().all()
    pred_ids = [p.id for p in preds]
    rev_map: Dict[str, List[ClinicalPredictionReview]] = {}
    if pred_ids:
        rev_rows = (
            await db.execute(
                select(ClinicalPredictionReview)
                .where(
                    ClinicalPredictionReview.organization_id == current_user.organization_id,
                    ClinicalPredictionReview.prediction_id.in_(pred_ids),
                )
                .order_by(desc(ClinicalPredictionReview.reviewed_at))
            )
        ).scalars().all()
        for r in rev_rows:
            rev_map.setdefault(r.prediction_id, []).append(r)

    encs = (
        await db.execute(
            select(Encounter)
            .where(
                Encounter.organization_id == current_user.organization_id,
                Encounter.patient_id == patient_id,
            )
            .order_by(desc(Encounter.ended_at), desc(Encounter.started_at))
            .limit(5)
        )
    ).scalars().all()

    care_gaps = await CareGapDetectionService.detect_organization_care_gaps(
        db=db,
        organization_id=current_user.organization_id,
        patient_id=patient_id,
        limit=10,
    )

    pat_name = f"{pat.first_name} {pat.last_name}"
    return {
        "patient_id": patient_id,
        "patient_name": pat_name,
        "predictions": [_serialize_prediction(p, patient_name=pat_name, reviews=rev_map.get(p.id, [])) for p in preds],
        "recent_encounters": [
            {
                "encounter_id": e.id,
                "encounter_type": e.encounter_type,
                "status": e.status,
                "started_at": e.started_at.isoformat() if e.started_at else None,
                "ended_at": (e.ended_at or e.started_at).isoformat() if (e.ended_at or e.started_at) else None,
            }
            for e in encs
        ],
        "care_gaps": care_gaps,
    }
