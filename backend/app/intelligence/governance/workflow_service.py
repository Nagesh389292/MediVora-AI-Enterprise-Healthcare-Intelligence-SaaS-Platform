"""
Model Governance, Clinician Review, Follow-Up Evidence & Outcome Adjudication Service (Phase 5 Tasks 2, 3, 5, 6).
Supports PostgreSQL 17.4 SECURITY DEFINER trust gateways (`model_governance.*`, `clinical_evidence.*`)
when running on the governed PostgreSQL schema, while maintaining equivalent cryptographic & role/SOD checks
under SQLite / unit test databases.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.utils import record_audit_log
from app.intelligence.models.artifact_store import verify_manifest_signature
from app.intelligence.models.loader import clear_model_cache
from app.intelligence.schemas.governance import (
    ClinicianReviewCreateRequest,
    EvidenceIngestRequest,
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
    OutcomeRecordCreateRequest,
)
from app.intelligence.security.assertion_minter import InstitutionalAssertionMinter
from app.intelligence.security.idp_validator import InstitutionalAuthError, InstitutionalIdPValidator
from app.intelligence.security.snapshot_crypto import canonicalize_json
from app.models.all_models import Encounter, User
from app.models.governance_models import (
    ClinicalFollowupEvidenceRecord,
    ClinicalPredictionReview,
    MLGroundTruthOutcome,
    MLModel,
    MLModelApproval,
    MLModelVersion,
    MLPredictionLog,
)


EVIDENCE_AUTHORITY_ROLES = {"REGISTRAR", "CHIEF_MEDICAL_OFFICER", "QUALITY_DIRECTOR"}
CLINICAL_REVIEW_ROLES = {"DOCTOR", "CHIEF_MEDICAL_OFFICER", "ATTENDING_PHYSICIAN"}


class GovernanceWorkflowError(ValueError):
    """Raised when governance, lifecycle, or separation-of-duties policy rejects an action."""


async def _has_pg_stored_proc(db: AsyncSession, proc_sig: str) -> bool:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False
    res = await db.execute(text("SELECT to_regprocedure(:sig)"), {"sig": proc_sig})
    return res.scalar() is not None


class GovernanceWorkflowService:
    """Orchestrates governed model lifecycle, clinician reviews, and verified clinical evidence."""

    @staticmethod
    async def create_model(
        db: AsyncSession,
        organization_id: str,
        payload: MLModelCreateRequest,
    ) -> MLModel:
        existing = (
            await db.execute(
                select(MLModel).where(
                    MLModel.organization_id == organization_id,
                    MLModel.model_name == payload.model_name,
                )
            )
        ).scalars().first()
        if existing is not None:
            raise GovernanceWorkflowError(
                f"Model '{payload.model_name}' already exists in organization '{organization_id}'."
            )
        row = MLModel(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            model_name=payload.model_name,
            task_type=payload.task_type,
            clinical_domain=payload.clinical_domain,
            description=payload.description,
            is_active=True,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row

    @staticmethod
    async def create_model_version(
        db: AsyncSession,
        organization_id: str,
        creator_user_id: str,
        payload: MLModelVersionCreateRequest,
    ) -> MLModelVersion:
        parent = (
            await db.execute(
                select(MLModel).where(
                    MLModel.id == payload.model_id,
                    MLModel.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if parent is None:
            raise GovernanceWorkflowError("Parent model not found in organization.")

        manifest_signature = getattr(payload, "manifest_signature", None)
        if manifest_signature and not verify_manifest_signature(
            target_endpoint=payload.target_endpoint,
            version=payload.version,
            artifact_sha256=payload.artifact_sha256,
            signature=manifest_signature,
        ):
            raise GovernanceWorkflowError("Provided manifest_signature failed HMAC verification.")

        version_row = MLModelVersion(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            model_id=payload.model_id,
            version=payload.version,
            model_purpose=payload.model_purpose,
            target_endpoint=payload.target_endpoint,
            target_definition=payload.target_definition,
            intended_use_specification=payload.intended_use_specification,
            prohibited_use_limitations=payload.prohibited_use_limitations,
            artifact_uri=payload.artifact_uri,
            artifact_sha256=payload.artifact_sha256,
            feature_set_version=payload.feature_set_version,
            hyperparameters=payload.hyperparameters,
            training_dataset_summary=payload.training_dataset_summary,
            evaluation_metrics=payload.evaluation_metrics,
            training_code_repository=payload.training_code_repository,
            training_code_commit_hash=payload.training_code_commit_hash,
            training_environment_spec=payload.training_environment_spec,
            training_dataset_uri=payload.training_dataset_uri,
            training_dataset_sha256=payload.training_dataset_sha256,
            created_by_user_id=creator_user_id,
            status="DRAFT",
            deployment_stage="NONE",
            traffic_split_pct=0.0,
            mlflow_run_id=getattr(payload, "mlflow_run_id", None),
            mlflow_model_uri=getattr(payload, "mlflow_model_uri", None),
            manifest_signature=manifest_signature,
            dataset_lineage=getattr(payload, "dataset_lineage", None) or {},
            fairness_summary=getattr(payload, "fairness_summary", None) or {},
        )
        db.add(version_row)
        await db.commit()
        await db.refresh(version_row)
        return version_row

    @staticmethod
    async def transition_model_version(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        target_status: str,
    ) -> MLModelVersion:
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceWorkflowError("Model version not found in organization.")

        allowed = {("DRAFT", "EVALUATED"), ("EVALUATED", "CANDIDATE")}
        if (ver.status, target_status) not in allowed:
            raise GovernanceWorkflowError(
                f"Illegal transition '{ver.status}' -> '{target_status}'. Allowed via endpoint: DRAFT->EVALUATED->CANDIDATE."
            )

        ver.status = target_status
        if target_status == "CANDIDATE":
            ver.registered_at = datetime.now(timezone.utc)
        ver.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(ver)
        return ver

    @staticmethod
    async def record_approval_event(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        actor_user_id: str,
        payload: ModelApprovalEventRequest,
        idp_validator: Optional[InstitutionalIdPValidator] = None,
        minter: Optional[InstitutionalAssertionMinter] = None,
    ) -> Dict[str, Any]:
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceWorkflowError("Model version not found in organization.")

        if payload.idp_bearer_token:
            validator = idp_validator or InstitutionalIdPValidator()
            claims = validator.verify_idp_token(payload.idp_bearer_token)
            if claims.sub != actor_user_id and claims.sub != getattr(claims, "email", claims.sub):
                raise InstitutionalAuthError("Institutional IdP subject does not match authenticated user.")

        actor_minter = minter or InstitutionalAssertionMinter()
        trusted_actor = await actor_minter.resolve_trusted_actor(db, actor_user_id, organization_id)

        # Enforce role + decision pairing identically in Python before DB round-trip
        valid_pairs = {
            ("SUBMITTED_FOR_REVIEW", "SUBMITTED"): {"ADMIN"},
            ("TECHNICAL_APPROVAL", "APPROVED"): {"ADMIN"},
            ("CLINICAL_APPROVAL", "APPROVED"): {"DOCTOR", "CHIEF_MEDICAL_OFFICER"},
            ("REJECTED", "REJECTED"): {"ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER"},
            ("REVOKED", "REVOKED"): {"ADMIN", "DOCTOR", "CHIEF_MEDICAL_OFFICER"},
            ("SUPERSEDED", "SUPERSEDED"): {"ADMIN"},
        }
        allowed_roles = valid_pairs.get((payload.event_type, payload.review_decision))
        if not allowed_roles:
            raise GovernanceWorkflowError(
                f"Invalid event/decision pair: ({payload.event_type}, {payload.review_decision})."
            )
        if trusted_actor.role not in allowed_roles:
            raise GovernanceWorkflowError(
                f"Role '{trusted_actor.role}' is not authorized for {payload.event_type}."
            )
        if payload.event_type in {"TECHNICAL_APPROVAL", "CLINICAL_APPROVAL"} and trusted_actor.user_id == ver.created_by_user_id:
            raise GovernanceWorkflowError(
                "Anti-self-approval violation: Model version creator cannot approve their own artifact."
            )

        token, jti, receipt = actor_minter.mint_assertion(
            actor=trusted_actor,
            action=payload.event_type,
            purpose="model_governance",
            target_id=ver.id,
            audience="medivora-model-governance",
            payload_hash=ver.artifact_sha256,
        )

        approval_id = str(uuid.uuid4())
        use_pg_proc = await _has_pg_stored_proc(
            db,
            "model_governance.record_model_approval_event(varchar,varchar,varchar,varchar,varchar,varchar,text,text,text)",
        )
        if use_pg_proc:
            await db.execute(
                text(
                    "SELECT model_governance.record_model_approval_event("
                    ":approval_id, :org_id, :ver_id, :event_type, :sha, :decision, :notes, :token, :attestation)"
                ),
                {
                    "approval_id": approval_id,
                    "org_id": organization_id,
                    "ver_id": ver.id,
                    "event_type": payload.event_type,
                    "sha": ver.artifact_sha256,
                    "decision": payload.review_decision,
                    "notes": payload.review_notes,
                    "token": token,
                    "attestation": payload.ethical_bias_attestation,
                },
            )
        else:
            # Equivalent state machine & SOD enforcement for SQLite / unit schema
            expected_from = {
                "SUBMITTED_FOR_REVIEW": {"CANDIDATE"},
                "TECHNICAL_APPROVAL": {"TECHNICAL_REVIEW"},
                "CLINICAL_APPROVAL": {"CLINICAL_REVIEW"},
                "REJECTED": {"TECHNICAL_REVIEW", "CLINICAL_REVIEW"},
                "SUPERSEDED": {"APPROVED"},
                "REVOKED": {"APPROVED", "DEPRECATED"},
            }
            if ver.status not in expected_from[payload.event_type]:
                raise GovernanceWorkflowError(
                    f"State violation: cannot record {payload.event_type} when model status is {ver.status}."
                )

            existing_events = (
                await db.execute(
                    select(MLModelApproval)
                    .where(
                        MLModelApproval.organization_id == organization_id,
                        MLModelApproval.model_version_id == ver.id,
                    )
                    .order_by(MLModelApproval.event_sequence.asc())
                )
            ).scalars().all()
            if payload.event_type == "CLINICAL_APPROVAL":
                tech = [e for e in existing_events if e.event_type == "TECHNICAL_APPROVAL" and e.review_decision == "APPROVED"]
                if not tech:
                    raise GovernanceWorkflowError("Missing prior TECHNICAL_APPROVAL.")
                if tech[-1].actor_user_id == trusted_actor.user_id:
                    raise GovernanceWorkflowError(
                        "Separation-of-duties violation: CLINICAL_APPROVAL must be performed by a different actor than TECHNICAL_APPROVAL."
                    )

            next_seq = (existing_events[-1].event_sequence + 1) if existing_events else 1
            approval_row = MLModelApproval(
                id=approval_id,
                organization_id=organization_id,
                model_version_id=ver.id,
                event_sequence=next_seq,
                event_type=payload.event_type,
                actor_user_id=trusted_actor.user_id,
                actor_role=trusted_actor.role,
                artifact_sha256=ver.artifact_sha256,
                assertion_jti=jti,
                assertion_receipt=receipt,
                review_decision=payload.review_decision,
                review_notes=payload.review_notes,
                ethical_bias_attestation=payload.ethical_bias_attestation,
            )
            db.add(approval_row)
            status_map = {
                "SUBMITTED_FOR_REVIEW": "TECHNICAL_REVIEW",
                "TECHNICAL_APPROVAL": "CLINICAL_REVIEW",
                "CLINICAL_APPROVAL": "APPROVED",
                "SUPERSEDED": "DEPRECATED",
                "REVOKED": "RETIRED",
                "REJECTED": "REJECTED",
            }
            ver.status = status_map[payload.event_type]
            ver.updated_at = datetime.now(timezone.utc)

        if payload.event_type in {"REVOKED", "SUPERSEDED"}:
            ver.deployment_stage = "RETIRED"
            ver.traffic_split_pct = 0.0

        record_audit_log(
            db,
            action=f"MODEL_{payload.event_type}",
            resource_type="ml_model_versions",
            resource_id=ver.id,
            organization_id=organization_id,
            user_id=trusted_actor.user_id,
            details={"decision": payload.review_decision, "receipt_prefix": receipt[:16]},
        )
        await db.commit()
        await db.refresh(ver)
        if payload.event_type in {"REVOKED", "SUPERSEDED"}:
            clear_model_cache()
        return {
            "approval_id": approval_id,
            "model_version_id": ver.id,
            "new_status": ver.status,
            "event_type": payload.event_type,
            "assertion_jti": jti,
            "assertion_receipt": receipt,
        }

    @staticmethod
    async def stage_shadow_version(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        traffic_split_pct: float = 0.0,
        actor_user_id: Optional[str] = None,
    ) -> MLModelVersion:
        """Stage an APPROVED model version as SHADOW for non-blocking comparison inference."""
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceWorkflowError("Model version not found in organization.")
        if ver.status != "APPROVED":
            raise GovernanceWorkflowError(
                f"Only APPROVED model versions can be staged as SHADOW (current: {ver.status})."
            )
        if not 0.0 <= float(traffic_split_pct) <= 100.0:
            raise GovernanceWorkflowError("traffic_split_pct must be between 0.0 and 100.0.")

        ver.deployment_stage = "SHADOW"
        ver.traffic_split_pct = float(traffic_split_pct)
        ver.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            db,
            action="MODEL_STAGED_SHADOW",
            resource_type="ml_model_versions",
            resource_id=ver.id,
            organization_id=organization_id,
            user_id=actor_user_id,
            details={"target_endpoint": ver.target_endpoint, "traffic_split_pct": float(traffic_split_pct)},
        )
        await db.commit()
        await db.refresh(ver)
        clear_model_cache()
        return ver

    @staticmethod
    async def promote_to_champion(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        actor_user_id: Optional[str] = None,
        review_notes: str = "Promoted governed APPROVED model version to active CHAMPION.",
        traffic_split_pct: float = 100.0,
        minter: Optional[InstitutionalAssertionMinter] = None,
    ) -> MLModelVersion:
        """
        Atomically promote an APPROVED version to CHAMPION and demote any prior CHAMPION
        to DEPRECATED / deployment_stage='RETIRED', then clear the loader cache.
        """
        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceWorkflowError("Model version not found in organization.")
        if ver.status != "APPROVED":
            raise GovernanceWorkflowError(
                f"Only APPROVED model versions can be promoted to CHAMPION (current: {ver.status})."
            )
        if not 0.0 <= float(traffic_split_pct) <= 100.0:
            raise GovernanceWorkflowError("traffic_split_pct must be between 0.0 and 100.0.")

        prior_champions = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.organization_id == organization_id,
                    MLModelVersion.target_endpoint == ver.target_endpoint,
                    MLModelVersion.deployment_stage == "CHAMPION",
                    MLModelVersion.id != ver.id,
                )
            )
        ).scalars().all()

        use_pg_proc = await _has_pg_stored_proc(
            db,
            "model_governance.record_model_approval_event(varchar,varchar,varchar,varchar,varchar,varchar,text,text,text)",
        )
        now_ts = datetime.now(timezone.utc)
        demoted_ids: list[str] = []
        for prior in prior_champions:
            if prior.status == "APPROVED":
                if actor_user_id:
                    await GovernanceWorkflowService.record_approval_event(
                        db=db,
                        organization_id=organization_id,
                        model_version_id=prior.id,
                        actor_user_id=actor_user_id,
                        payload=ModelApprovalEventRequest(
                            event_type="SUPERSEDED",
                            review_decision="SUPERSEDED",
                            review_notes=review_notes,
                        ),
                        minter=minter,
                    )
                elif use_pg_proc:
                    raise GovernanceWorkflowError(
                        "actor_user_id (ADMIN) is required on PostgreSQL to record SUPERSEDED event when demoting prior CHAMPION."
                    )
                else:
                    prior.status = "DEPRECATED"
            prior.deployment_stage = "RETIRED"
            prior.traffic_split_pct = 0.0
            prior.updated_at = now_ts
            demoted_ids.append(prior.id)

        ver.deployment_stage = "CHAMPION"
        ver.traffic_split_pct = float(traffic_split_pct)
        ver.updated_at = now_ts
        record_audit_log(
            db,
            action="MODEL_PROMOTED_CHAMPION",
            resource_type="ml_model_versions",
            resource_id=ver.id,
            organization_id=organization_id,
            user_id=actor_user_id,
            details={
                "target_endpoint": ver.target_endpoint,
                "demoted_champion_ids": demoted_ids,
                "traffic_split_pct": float(traffic_split_pct),
            },
        )
        await db.commit()
        await db.refresh(ver)
        clear_model_cache()
        return ver

    @staticmethod
    async def rollback_model_version(
        db: AsyncSession,
        organization_id: str,
        model_version_id: str,
        actor_user_id: str,
        reason: str,
        restore_version_id: Optional[str] = None,
        minter: Optional[InstitutionalAssertionMinter] = None,
    ) -> Dict[str, Any]:
        """
        Revoke an active/deprecated model version (`REVOKED` -> `RETIRED`), restore a prior
        APPROVED version (or explicit `restore_version_id`) as `CHAMPION` when available,
        or fall back cleanly to `RULE_BASED_LACE_BENCHMARK_FALLBACK`.
        """
        res = await GovernanceWorkflowService.record_approval_event(
            db=db,
            organization_id=organization_id,
            model_version_id=model_version_id,
            actor_user_id=actor_user_id,
            payload=ModelApprovalEventRequest(
                event_type="REVOKED",
                review_decision="REVOKED",
                review_notes=f"Governed rollback triggered: {reason}",
            ),
            minter=minter,
        )

        ver = (
            await db.execute(
                select(MLModelVersion).where(
                    MLModelVersion.id == model_version_id,
                    MLModelVersion.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ver is None:
            raise GovernanceWorkflowError("Model version not found in organization.")

        ver.deployment_stage = "RETIRED"
        ver.traffic_split_pct = 0.0

        fallback: Optional[MLModelVersion] = None
        if restore_version_id:
            if restore_version_id == model_version_id:
                raise GovernanceWorkflowError("Cannot restore the rolled-back model version itself.")
            fallback = (
                await db.execute(
                    select(MLModelVersion).where(
                        MLModelVersion.id == restore_version_id,
                        MLModelVersion.organization_id == organization_id,
                        MLModelVersion.target_endpoint == ver.target_endpoint,
                        MLModelVersion.status == "APPROVED",
                    )
                )
            ).scalars().first()
            if fallback is None:
                raise GovernanceWorkflowError(
                    "Requested restore_version_id is missing, wrong endpoint, or not APPROVED."
                )
        else:
            fallback = (
                await db.execute(
                    select(MLModelVersion)
                    .where(
                        MLModelVersion.organization_id == organization_id,
                        MLModelVersion.target_endpoint == ver.target_endpoint,
                        MLModelVersion.status == "APPROVED",
                        MLModelVersion.id != model_version_id,
                    )
                    .order_by(MLModelVersion.created_at.desc())
                )
            ).scalars().first()

        if fallback is not None:
            fallback.deployment_stage = "CHAMPION"
            fallback.traffic_split_pct = 100.0
            fallback.updated_at = datetime.now(timezone.utc)

        record_audit_log(
            db,
            action="MODEL_ROLLBACK_COMPLETED",
            resource_type="ml_model_versions",
            resource_id=ver.id,
            organization_id=organization_id,
            user_id=actor_user_id,
            details={
                "reason": reason,
                "fallback_mode": "PRIOR_APPROVED_VERSION" if fallback else "RULE_BASED_LACE_BENCHMARK_FALLBACK",
                "fallback_version_id": fallback.id if fallback else None,
            },
        )
        await db.commit()
        clear_model_cache()
        return {
            **res,
            "fallback_mode": "PRIOR_APPROVED_VERSION" if fallback else "RULE_BASED_LACE_BENCHMARK_FALLBACK",
            "fallback_version_id": fallback.id if fallback else None,
            "fallback_version": fallback.version if fallback else "LACE_RULE_FALLBACK",
        }

    @staticmethod
    async def submit_clinician_review(
        db: AsyncSession,
        organization_id: str,
        prediction_id: str,
        reviewer_user_id: str,
        payload: ClinicianReviewCreateRequest,
    ) -> ClinicalPredictionReview:
        pred = (
            await db.execute(
                select(MLPredictionLog).where(
                    MLPredictionLog.id == prediction_id,
                    MLPredictionLog.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if pred is None:
            raise GovernanceWorkflowError("Prediction log not found in organization.")

        reviewer = (
            await db.execute(
                select(User).where(
                    User.id == reviewer_user_id,
                    User.organization_id == organization_id,
                    User.is_active == True,  # noqa: E712
                )
            )
        ).scalars().first()
        if reviewer is None or reviewer.role not in CLINICAL_REVIEW_ROLES:
            raise GovernanceWorkflowError(
                "Only active licensed clinicians (DOCTOR, CHIEF_MEDICAL_OFFICER, ATTENDING_PHYSICIAN) may review predictions."
            )

        if payload.disposition.startswith("DISMISSED"):
            if not payload.override_rationale or len(payload.override_rationale.strip()) < 10 or payload.override_risk == "NOT_APPLICABLE":
                raise GovernanceWorkflowError(
                    "Dismissing an advisory alert requires override_rationale (>= 10 chars) and explicit override_risk != NOT_APPLICABLE."
                )

        review = ClinicalPredictionReview(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            prediction_id=prediction_id,
            reviewing_user_id=reviewer.id,
            reviewed_at=datetime.now(timezone.utc),
            disposition=payload.disposition,
            override_risk=payload.override_risk,
            clinical_notes=payload.clinical_notes,
            override_rationale=payload.override_rationale,
        )
        db.add(review)
        record_audit_log(
            db,
            action="CLINICAL_PREDICTION_REVIEW_SUBMITTED",
            resource_type="clinical_prediction_reviews",
            resource_id=review.id,
            organization_id=organization_id,
            user_id=reviewer.id,
            details={"prediction_id": prediction_id, "disposition": payload.disposition, "original_pred_preserved": True},
        )
        await db.commit()
        await db.refresh(review)
        return review

    @staticmethod
    async def ingest_evidence(
        db: AsyncSession,
        organization_id: str,
        payload: EvidenceIngestRequest,
    ) -> ClinicalFollowupEvidenceRecord:
        start_ts = payload.surveillance_start_timestamp
        end_ts = payload.surveillance_end_timestamp
        if start_ts.tzinfo is None:
            start_ts = start_ts.replace(tzinfo=timezone.utc)
        if end_ts.tzinfo is None:
            end_ts = end_ts.replace(tzinfo=timezone.utc)
        if end_ts < start_ts:
            raise GovernanceWorkflowError("surveillance_end_timestamp must be >= surveillance_start_timestamp.")

        enc = (
            await db.execute(
                select(Encounter).where(
                    Encounter.id == payload.index_encounter_id,
                    Encounter.patient_id == payload.patient_id,
                    Encounter.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if enc is None or enc.ended_at is None:
            raise GovernanceWorkflowError("Index encounter missing or lacks verified ended_at timestamp.")

        coverage_days = max(0, (end_ts - start_ts).days)
        raw_digest = hashlib.sha256(canonicalize_json(payload.raw_payload).encode("utf-8")).hexdigest()

        row = ClinicalFollowupEvidenceRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=payload.patient_id,
            index_encounter_id=payload.index_encounter_id,
            target_endpoint=payload.target_endpoint,
            evidence_source_type=payload.evidence_source_type,
            source_feed_identifier=payload.source_feed_identifier,
            source_receipt_identifier=None,
            raw_payload_sha256=raw_digest,
            surveillance_start_timestamp=start_ts,
            surveillance_end_timestamp=end_ts,
            coverage_days=coverage_days,
            verification_status="UNVERIFIED",
            provenance_metadata={"ingested_payload_keys": sorted(list(payload.raw_payload.keys()))},
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row

    @staticmethod
    async def verify_evidence(
        db: AsyncSession,
        organization_id: str,
        evidence_id: str,
        actor_user_id: str,
        external_receipt_id: str,
        idp_bearer_token: Optional[str] = None,
        idp_validator: Optional[InstitutionalIdPValidator] = None,
        minter: Optional[InstitutionalAssertionMinter] = None,
    ) -> ClinicalFollowupEvidenceRecord:
        ev = (
            await db.execute(
                select(ClinicalFollowupEvidenceRecord).where(
                    ClinicalFollowupEvidenceRecord.id == evidence_id,
                    ClinicalFollowupEvidenceRecord.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ev is None:
            raise GovernanceWorkflowError("Evidence record not found in organization.")
        if ev.verification_status != "UNVERIFIED":
            raise GovernanceWorkflowError(f"Only UNVERIFIED evidence can be verified (current: {ev.verification_status}).")

        if idp_bearer_token:
            (idp_validator or InstitutionalIdPValidator()).verify_idp_token(idp_bearer_token)

        actor_minter = minter or InstitutionalAssertionMinter()
        actor = await actor_minter.resolve_trusted_actor(db, actor_user_id, organization_id)
        if actor.role not in EVIDENCE_AUTHORITY_ROLES:
            raise GovernanceWorkflowError(
                f"Role '{actor.role}' lacks evidence certification authority ({sorted(EVIDENCE_AUTHORITY_ROLES)})."
            )

        token, _, _ = actor_minter.mint_assertion(
            actor=actor,
            action="VERIFY_EVIDENCE",
            purpose="evidence_verification",
            target_id=ev.id,
            audience="medivora-clinical-evidence",
            payload_hash=ev.raw_payload_sha256,
        )

        use_pg_proc = await _has_pg_stored_proc(
            db, "clinical_evidence.promote_evidence_to_verified(varchar,varchar,text,varchar,varchar)"
        )
        if use_pg_proc:
            await db.execute(
                text(
                    "SELECT clinical_evidence.promote_evidence_to_verified("
                    ":ev_id, :org_id, :token, :receipt, :sha)"
                ),
                {
                    "ev_id": ev.id,
                    "org_id": organization_id,
                    "token": token,
                    "receipt": external_receipt_id,
                    "sha": ev.raw_payload_sha256,
                },
            )
        else:
            ev.verification_status = "VERIFIED"
            ev.verified_by_user_id = actor.user_id
            ev.verified_at = datetime.now(timezone.utc)
            ev.source_receipt_identifier = external_receipt_id

        await db.commit()
        await db.refresh(ev)
        return ev

    @staticmethod
    async def supersede_evidence(
        db: AsyncSession,
        organization_id: str,
        old_evidence_id: str,
        replacement_evidence_id: str,
        actor_user_id: str,
        reason: str,
        idp_bearer_token: Optional[str] = None,
        idp_validator: Optional[InstitutionalIdPValidator] = None,
        minter: Optional[InstitutionalAssertionMinter] = None,
    ) -> ClinicalFollowupEvidenceRecord:
        if old_evidence_id == replacement_evidence_id:
            raise GovernanceWorkflowError("Cannot supersede an evidence record with itself.")

        old_ev = (
            await db.execute(
                select(ClinicalFollowupEvidenceRecord).where(
                    ClinicalFollowupEvidenceRecord.id == old_evidence_id,
                    ClinicalFollowupEvidenceRecord.organization_id == organization_id,
                )
            )
        ).scalars().first()
        new_ev = (
            await db.execute(
                select(ClinicalFollowupEvidenceRecord).where(
                    ClinicalFollowupEvidenceRecord.id == replacement_evidence_id,
                    ClinicalFollowupEvidenceRecord.organization_id == organization_id,
                )
            )
        ).scalars().first()

        if old_ev is None or new_ev is None:
            raise GovernanceWorkflowError("Target or replacement evidence record not found in organization.")
        if old_ev.verification_status != "VERIFIED" or new_ev.verification_status != "VERIFIED":
            raise GovernanceWorkflowError("Both old and replacement evidence records must be VERIFIED.")
        if new_ev.superseded_by_evidence_id is not None:
            raise GovernanceWorkflowError("Replacement evidence must not already be superseded.")
        if (
            old_ev.patient_id != new_ev.patient_id
            or old_ev.index_encounter_id != new_ev.index_encounter_id
            or old_ev.target_endpoint != new_ev.target_endpoint
        ):
            raise GovernanceWorkflowError("Replacement evidence linkage does not match target evidence.")

        if idp_bearer_token:
            (idp_validator or InstitutionalIdPValidator()).verify_idp_token(idp_bearer_token)

        actor_minter = minter or InstitutionalAssertionMinter()
        actor = await actor_minter.resolve_trusted_actor(db, actor_user_id, organization_id)
        if actor.role not in EVIDENCE_AUTHORITY_ROLES:
            raise GovernanceWorkflowError(f"Role '{actor.role}' lacks evidence supersede authority.")

        token, _, _ = actor_minter.mint_assertion(
            actor=actor,
            action="SUPERSEDE_EVIDENCE",
            purpose="evidence_superseding",
            target_id=old_ev.id,
            audience="medivora-clinical-evidence",
            replacement_id=new_ev.id,
        )

        use_pg_proc = await _has_pg_stored_proc(
            db, "clinical_evidence.supersede_verified_evidence(varchar,varchar,varchar,text,varchar)"
        )
        if use_pg_proc:
            await db.execute(
                text(
                    "SELECT clinical_evidence.supersede_verified_evidence("
                    ":old_id, :new_id, :org_id, :token, :reason)"
                ),
                {
                    "old_id": old_ev.id,
                    "new_id": new_ev.id,
                    "org_id": organization_id,
                    "token": token,
                    "reason": reason,
                },
            )
        else:
            now_ts = datetime.now(timezone.utc)
            old_ev.verification_status = "SUPERSEDED"
            old_ev.superseded_by_evidence_id = new_ev.id
            old_ev.superseded_at = now_ts
            old_ev.supersede_reason = reason

            linked_outcomes = (
                await db.execute(
                    select(MLGroundTruthOutcome).where(
                        MLGroundTruthOutcome.organization_id == organization_id,
                        MLGroundTruthOutcome.evidence_record_id == old_ev.id,
                        MLGroundTruthOutcome.adjudication_status == "ACTIVE_VALID",
                    )
                )
            ).scalars().all()
            for out in linked_outcomes:
                out.adjudication_status = "NEEDS_READJUDICATION"
                out.is_training_eligible = False
                out.invalidated_at = now_ts
                out.invalidation_reason = f"Supporting evidence ({old_ev.id}) superseded by ({new_ev.id}): {reason}"

        await db.commit()
        await db.refresh(old_ev)
        return old_ev

    @staticmethod
    async def record_ground_truth_outcome(
        db: AsyncSession,
        organization_id: str,
        payload: OutcomeRecordCreateRequest,
    ) -> MLGroundTruthOutcome:
        if payload.outcome_state in {"EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP"}:
            if not payload.evidence_record_id:
                raise GovernanceWorkflowError(
                    f"Outcome state '{payload.outcome_state}' requires a VERIFIED evidence_record_id."
                )
            ev = (
                await db.execute(
                    select(ClinicalFollowupEvidenceRecord).where(
                        ClinicalFollowupEvidenceRecord.id == payload.evidence_record_id,
                        ClinicalFollowupEvidenceRecord.organization_id == organization_id,
                    )
                )
            ).scalars().first()
            if ev is None or ev.verification_status != "VERIFIED":
                raise GovernanceWorkflowError("Linked evidence record must exist and have status VERIFIED.")
            if payload.outcome_state == "NO_EVENT_FULL_FOLLOWUP":
                if ev.coverage_days < payload.observation_window_days:
                    raise GovernanceWorkflowError(
                        f"Evidence coverage ({ev.coverage_days}d) < observation window ({payload.observation_window_days}d)."
                    )
                if payload.target_endpoint == "30D_UNPLANNED_READMISSION" and ev.evidence_source_type not in {
                    "REGIONAL_HIE_ADT_FEED",
                    "ADJUDICATED_CLAIMS_POST_RUNOUT",
                }:
                    raise GovernanceWorkflowError(
                        "Asymmetric negative-label integrity violation: 30D_UNPLANNED_READMISSION NO_EVENT requires HIE ADT or adjudicated claims."
                    )

        row = MLGroundTruthOutcome(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=payload.patient_id,
            index_encounter_id=payload.index_encounter_id,
            prediction_id=payload.prediction_id,
            evidence_record_id=payload.evidence_record_id,
            target_endpoint=payload.target_endpoint,
            outcome_state=payload.outcome_state,
            event_timestamp=payload.event_timestamp,
            observation_window_days=payload.observation_window_days,
            ascertainment_source=payload.ascertainment_source,
            component_mortality=payload.component_mortality,
            component_icu_admission=payload.component_icu_admission,
            component_ed_visit=payload.component_ed_visit,
            is_censored=payload.is_censored,
            censoring_timestamp=payload.censoring_timestamp,
            censoring_reason=payload.censoring_reason,
            indeterminate_reason=payload.indeterminate_reason,
            exclusion_reason=payload.exclusion_reason,
            adjudication_status="ACTIVE_VALID",
            is_training_eligible=payload.outcome_state in {"EVENT_OBSERVED", "NO_EVENT_FULL_FOLLOWUP", "CENSORED"},
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row
