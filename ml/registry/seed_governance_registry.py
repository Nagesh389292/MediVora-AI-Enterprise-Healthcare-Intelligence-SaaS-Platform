"""
Phase 5 Governance Registry & Sample Operational Seeder.
Idempotently registers `feat-v1.0.0` (16 features), Model A (30D_UNPLANNED_READMISSION),
and Model B (30D_SEVERE_DETERIORATION) in `ml_models` / `ml_model_versions`, walks both through
3-way separation-of-duties approval (`SUBMITTED_FOR_REVIEW -> TECHNICAL_APPROVAL -> CLINICAL_APPROVAL`),
populates baseline governed predictions, Sentinel advisories, verified evidence, and initial PSI drift metrics.

Usage:
    python ml/registry/seed_governance_registry.py --sqlite
    python ml/registry/seed_governance_registry.py --pg
    python ml/registry/seed_governance_registry.py --both
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.future import select

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base
from app.core.security import hash_password
from app.intelligence.governance.workflow_service import GovernanceWorkflowService
from app.intelligence.inference.risk_service import RiskInferenceService
from app.intelligence.models.artifact_store import compute_manifest_signature
from app.intelligence.monitoring.drift_service import DriftMonitoringService
from app.intelligence.schemas.governance import (
    ClinicianReviewCreateRequest,
    EvidenceIngestRequest,
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
    OutcomeRecordCreateRequest,
)
from app.models.all_models import Encounter, Organization, User
from app.models.governance_models import (
    MLDriftMetric,
    MLFeatureDefinition,
    MLModel,
    MLModelVersion,
    MLPredictionLog,
)
from ml.preprocessing.feature_extractor import FEATURE_CATALOG, FEATURE_SET_VERSION


EVAL_REPORT_PATH = ROOT_DIR / "docs" / "ml" / "model_evaluation_report.json"


async def _ensure_user(
    db: AsyncSession,
    organization_id: str,
    email: str,
    full_name: str,
    role: str,
) -> User:
    existing = (
        await db.execute(
            select(User).where(
                User.organization_id == organization_id,
                User.email == email,
            )
        )
    ).scalars().first()
    if existing:
        return existing
    user = User(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        email=email,
        hashed_password=hash_password("MedivoraPhase5!2026"),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def seed_database(db_url: str, create_schema: bool = False, bootstrap_admin_url: str | None = None) -> None:
    print(f"\n[SEED] Connecting to {db_url.split('@')[-1]} ...")
    engine = create_async_engine(db_url, echo=False, future=True)
    if create_schema:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    report = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))

    # Bootstrap directory users & discharge timestamps under privileged admin connection when PostgreSQL
    # enforces least-privilege read-only `public.users` on `medivora_app`.
    bootstrap_engine = create_async_engine(bootstrap_admin_url, echo=False, future=True) if bootstrap_admin_url else engine
    bootstrap_factory = async_sessionmaker(bind=bootstrap_engine, class_=AsyncSession, expire_on_commit=False)

    async with bootstrap_factory() as boot_db:
        org = (
            await boot_db.execute(
                select(Organization).where(Organization.name.like("%Apollo%"))
            )
        ).scalars().first()
        if org is None:
            org = (await boot_db.execute(select(Organization))).scalars().first()
        if org is None:
            raise RuntimeError("No organization found in database.")
        org_id = org.id
        print(f"  Organization: {org.name} ({org_id})")

        tech_admin = await _ensure_user(boot_db, org_id, "admin@medivora.ai", "System Governance Admin", "ADMIN")
        clinical_doc = await _ensure_user(boot_db, org_id, "dr.sharma@medivora.ai", "Dr. Aarav Sharma", "DOCTOR")
        creator_user = await _ensure_user(boot_db, org_id, "ml.scientist@medivora.ai", "Dr. Maya Lin (ML Registry)", "DOCTOR")
        quality_director = await _ensure_user(
            boot_db, org_id, "quality.director@medivora.ai", "Dr. Elena Vance (Quality Director)", "QUALITY_DIRECTOR"
        )
        if clinical_doc.id == creator_user.id:
            creator_user = await _ensure_user(boot_db, org_id, "dr.patel@medivora.ai", "Dr. Priya Patel", "DOCTOR")

        inpatients_boot = (
            await boot_db.execute(
                select(Encounter)
                .where(
                    Encounter.organization_id == org_id,
                    Encounter.encounter_type == "INPATIENT",
                    Encounter.status == "COMPLETED",
                )
                .order_by(desc(Encounter.started_at))
                .limit(200)
            )
        ).scalars().all()
        backfilled = 0
        now_utc = datetime.now(timezone.utc)
        for enc in inpatients_boot:
            if enc.ended_at is None and enc.started_at is not None:
                st = enc.started_at if enc.started_at.tzinfo else enc.started_at.replace(tzinfo=timezone.utc)
                candidate_end = st + timedelta(hours=72)
                if candidate_end > now_utc:
                    enc.started_at = now_utc - timedelta(hours=73)
                    enc.ended_at = now_utc - timedelta(hours=1)
                else:
                    enc.ended_at = candidate_end
                backfilled += 1
        if backfilled:
            await boot_db.commit()
            print(f"  Backfilled discharge ended_at on {backfilled} completed inpatient encounters.")

    if bootstrap_admin_url:
        await bootstrap_engine.dispose()

    async with session_factory() as db:

        # 2. Seed immutable feat-v1.0.0 feature catalog
        added_features = 0
        for fdef in FEATURE_CATALOG:
            exists = (
                await db.execute(
                    select(MLFeatureDefinition).where(
                        MLFeatureDefinition.organization_id == org_id,
                        MLFeatureDefinition.feature_name == fdef.feature_name,
                        MLFeatureDefinition.feature_version == fdef.feature_version,
                    )
                )
            ).scalars().first()
            if not exists:
                row = MLFeatureDefinition(
                    id=str(uuid.uuid4()),
                    organization_id=org_id,
                    feature_name=fdef.feature_name,
                    feature_version=fdef.feature_version,
                    feature_group=fdef.feature_group,
                    data_type=fdef.data_type,
                    unit_of_measure=fdef.unit_of_measure,
                    source_table=fdef.source_table,
                    source_column=fdef.source_column,
                    temporal_window_hours=fdef.temporal_window_hours,
                    lookahead_restriction_hours=fdef.lookahead_restriction_hours,
                    is_available_at_prediction_time=fdef.is_available_at_prediction_time,
                    availability_latency_minutes=0,
                    missingness_handling=fdef.missingness_handling,
                    imputation_strategy=fdef.imputation_strategy,
                    default_imputation_value="0",
                    query_specification=f"SELECT {fdef.source_column} FROM {fdef.source_table} WHERE observed_at <= index_ts",
                    value_constraints={"min": fdef.min_plausible, "max": fdef.max_plausible},
                    clinical_rationale=fdef.clinical_rationale,
                    is_active=True,
                )
                db.add(row)
                added_features += 1
        await db.commit()
        print(f"  Feature definitions ({FEATURE_SET_VERSION}): {added_features} newly registered.")

        # 3. Query completed inpatient encounters (discharge ended_at already backfilled above)
        inpatients = (
            await db.execute(
                select(Encounter)
                .where(
                    Encounter.organization_id == org_id,
                    Encounter.encounter_type == "INPATIENT",
                    Encounter.status == "COMPLETED",
                )
                .order_by(desc(Encounter.started_at))
                .limit(200)
            )
        ).scalars().all()

        # 4. Register & Dual-Approve Model A and Model B
        model_configs = [
            (
                "30D_UNPLANNED_READMISSION",
                "medivora_readmission_30d",
                "BINARY_CLASSIFICATION",
                "READMISSION",
                "Predicts 30-day unplanned all-cause hospital readmission risk following inpatient discharge.",
                "Non-autonomous discharge planning decision support in adult inpatient cohorts.",
                "PROHIBITED from autonomous discharge, triage refusal, or insurer billing/coverage denial.",
            ),
            (
                "30D_SEVERE_DETERIORATION",
                "medivora_deterioration_30d",
                "BINARY_CLASSIFICATION",
                "DETERIORATION",
                "Predicts 30-day severe clinical deterioration (ICU transfer, emergency admission, or mortality proxy).",
                "Non-autonomous post-discharge rapid outreach & remote monitoring prioritization.",
                "PROHIBITED from autonomous clinical escalation without attending clinician review.",
            ),
        ]

        approved_versions: dict[str, MLModelVersion] = {}
        for endpoint, model_name, task_type, domain, purpose, intended, prohibited in model_configs:
            manifest = report["models"][endpoint]
            model_row = (
                await db.execute(
                    select(MLModel).where(
                        MLModel.organization_id == org_id,
                        MLModel.model_name == model_name,
                    )
                )
            ).scalars().first()
            if model_row is None:
                model_row = await GovernanceWorkflowService.create_model(
                    db,
                    org_id,
                    MLModelCreateRequest(
                        model_name=model_name,
                        task_type=task_type,
                        clinical_domain=domain,
                        description=purpose,
                    ),
                )

            ver_row = (
                await db.execute(
                    select(MLModelVersion).where(
                        MLModelVersion.organization_id == org_id,
                        MLModelVersion.model_id == model_row.id,
                        MLModelVersion.version == manifest["version"],
                    )
                )
            ).scalars().first()

            if ver_row is None:
                ver_row = await GovernanceWorkflowService.create_model_version(
                    db,
                    org_id,
                    creator_user.id,
                    MLModelVersionCreateRequest(
                        model_id=model_row.id,
                        version=manifest["version"],
                        model_purpose=purpose,
                        target_endpoint=endpoint,
                        target_definition=f"Synthea ground-truth label for {endpoint} within 30d post-discharge.",
                        intended_use_specification=intended,
                        prohibited_use_limitations=prohibited,
                        artifact_uri=manifest["artifact_uri"],
                        artifact_sha256=manifest["artifact_sha256"],
                        feature_set_version=manifest["feature_set_version"],
                        hyperparameters={
                            "base_algorithm": manifest["base_algorithm"],
                            "calibration_method": manifest["calibration_method"],
                            "operating_thresholds": manifest["operating_thresholds"],
                        },
                        training_dataset_summary=report["cohort_summary"],
                        evaluation_metrics={
                            "evidence_disclaimer": manifest["evidence_disclaimer"],
                            "calibrated_champion_holdout": manifest["calibrated_champion_holdout"],
                            "candidate_comparison": manifest["candidate_comparison"],
                            "global_shap_importance": manifest["global_shap_importance"],
                        },
                        training_code_repository="https://github.com/medivora-ai/medivora-phase5",
                        training_code_commit_hash=manifest["training_code_commit_hash"],
                        training_environment_spec={"python": "3.13", "sklearn": "calibrated", "xgboost": "enabled"},
                        training_dataset_uri=manifest["training_dataset_uri"],
                        training_dataset_sha256=manifest["training_dataset_sha256"],
                    ),
                )

            if ver_row.status == "DRAFT":
                ver_row = await GovernanceWorkflowService.transition_model_version(db, org_id, ver_row.id, "EVALUATED")
            if ver_row.status == "EVALUATED":
                ver_row = await GovernanceWorkflowService.transition_model_version(db, org_id, ver_row.id, "CANDIDATE")
            if ver_row.status == "CANDIDATE":
                res_app = await GovernanceWorkflowService.record_approval_event(
                    db,
                    org_id,
                    ver_row.id,
                    tech_admin.id,
                    ModelApprovalEventRequest(
                        event_type="SUBMITTED_FOR_REVIEW",
                        review_decision="SUBMITTED",
                        review_notes="Submitted Synthea-validated v1.0.0 artifact for dual technical & clinical review.",
                    ),
                )
                ver_row.status = res_app["new_status"]
            if ver_row.status == "TECHNICAL_REVIEW":
                res_app = await GovernanceWorkflowService.record_approval_event(
                    db,
                    org_id,
                    ver_row.id,
                    tech_admin.id,
                    ModelApprovalEventRequest(
                        event_type="TECHNICAL_APPROVAL",
                        review_decision="APPROVED",
                        review_notes="Verified leakage-free point-in-time extraction, isotonic calibration, and SHA-256 digest.",
                    ),
                )
                ver_row.status = res_app["new_status"]
            if ver_row.status == "CLINICAL_REVIEW":
                res_app = await GovernanceWorkflowService.record_approval_event(
                    db,
                    org_id,
                    ver_row.id,
                    clinical_doc.id,
                    ModelApprovalEventRequest(
                        event_type="CLINICAL_APPROVAL",
                        review_decision="APPROVED",
                        review_notes="Approved strictly as non-autonomous clinician advisory support.",
                        ethical_bias_attestation="Subgroup disparity & missingness sensitivity reviewed; non-efficacy synthetic scope documented.",
                    ),
                )
                ver_row.status = res_app["new_status"]
            if ver_row.status == "APPROVED":
                changed_stage = False
                if getattr(ver_row, "deployment_stage", "NONE") != "CHAMPION":
                    ver_row.deployment_stage = "CHAMPION"
                    changed_stage = True
                if float(getattr(ver_row, "traffic_split_pct", 0.0) or 0.0) != 100.0:
                    ver_row.traffic_split_pct = 100.0
                    changed_stage = True
                if not getattr(ver_row, "manifest_signature", None):
                    ver_row.manifest_signature = compute_manifest_signature(
                        target_endpoint=endpoint,
                        version=ver_row.version,
                        artifact_sha256=ver_row.artifact_sha256,
                    )
                    changed_stage = True
                if changed_stage:
                    await db.commit()
                    await db.refresh(ver_row)
            print(f"  Model {model_name} ({endpoint}) -> status={ver_row.status} stage={ver_row.deployment_stage}")

            approved_versions[endpoint] = ver_row

        # 5. Seed initial live governed predictions, clinician review, verified evidence, and drift
        existing_preds = (
            await db.execute(
                select(MLPredictionLog).where(MLPredictionLog.organization_id == org_id).limit(1)
            )
        ).scalars().first()

        eligible = [e for e in inpatients if e.ended_at is not None]
        if existing_preds is None and eligible:
            created_preds = []
            now_clamp = datetime.now(timezone.utc) - timedelta(minutes=1)
            for idx, enc in enumerate(eligible[:5]):
                ep = "30D_UNPLANNED_READMISSION" if idx % 2 == 0 else "30D_SEVERE_DETERIORATION"
                idx_ts = enc.ended_at if enc.ended_at.tzinfo else enc.ended_at.replace(tzinfo=timezone.utc)
                res = await RiskInferenceService.run_prediction(
                    db=db,
                    organization_id=org_id,
                    patient_id=enc.patient_id,
                    encounter_id=enc.id,
                    target_endpoint=ep,
                    prediction_index_timestamp=min(idx_ts, now_clamp),
                    simulate_insufficient_data=(idx == 4),
                    trigger_sentinel_alert=True,
                )
                created_preds.append(res["prediction"])
            print(f"  Generated {len(created_preds)} initial governed predictions (including 1 INSUFFICIENT_DATA guard).")

            # Submit one sample clinician review if first prediction scored
            first_scored = next((p for p in created_preds if p.calibrated_probability is not None), None)
            if first_scored:
                await GovernanceWorkflowService.submit_clinician_review(
                    db,
                    org_id,
                    first_scored.id,
                    clinical_doc.id,
                    ClinicianReviewCreateRequest(
                        disposition="AGREED_MONITORING_INTENSIFIED",
                        override_risk="NOT_APPLICABLE",
                        clinical_notes="Scheduled 72-hour post-discharge nurse tele-triage check; advisory score preserved.",
                    ),
                )

            # Seed one verified HIE follow-up evidence + linked ground-truth outcome
            sample_enc = eligible[0]
            start_ts = sample_enc.ended_at
            end_ts = start_ts + timedelta(days=35)
            ev = await GovernanceWorkflowService.ingest_evidence(
                db,
                org_id,
                EvidenceIngestRequest(
                    patient_id=sample_enc.patient_id,
                    index_encounter_id=sample_enc.id,
                    target_endpoint="30D_UNPLANNED_READMISSION",
                    evidence_source_type="REGIONAL_HIE_ADT_FEED",
                    source_feed_identifier=f"hie-adt-seed-{sample_enc.id[:8]}",
                    raw_payload={"source": "Regional HIE ADT", "events_within_30d": 0},
                    surveillance_start_timestamp=start_ts,
                    surveillance_end_timestamp=end_ts,
                ),
            )
            ev = await GovernanceWorkflowService.verify_evidence(
                db,
                org_id,
                ev.id,
                quality_director.id,
                external_receipt_id=f"HIE-RCPT-{sample_enc.id[:12].upper()}",
            )
            await GovernanceWorkflowService.record_ground_truth_outcome(
                db,
                org_id,
                OutcomeRecordCreateRequest(
                    patient_id=sample_enc.patient_id,
                    index_encounter_id=sample_enc.id,
                    prediction_id=created_preds[0].id,
                    evidence_record_id=ev.id,
                    target_endpoint="30D_UNPLANNED_READMISSION",
                    outcome_state="NO_EVENT_FULL_FOLLOWUP",
                    observation_window_days=30,
                    ascertainment_source="REGIONAL_HIE_ADT_FEED",
                ),
            )
            print("  Seeded VERIFIED follow-up evidence & linked ground-truth outcome.")

        # 6. Compute initial drift baselines if none recorded
        existing_drift = (
            await db.execute(
                select(MLDriftMetric).where(MLDriftMetric.organization_id == org_id).limit(1)
            )
        ).scalars().first()
        if existing_drift is None:
            for _ep, ver_row in approved_versions.items():
                await DriftMonitoringService.compute_and_record_drift(db, org_id, ver_row.id, window_days=30)
            print("  Computed initial PSI & calibration drift metrics for approved models.")

    await engine.dispose()
    print("[SEED] Completed successfully.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite", action="store_true")
    parser.add_argument("--pg", action="store_true")
    parser.add_argument("--both", action="store_true")
    parser.add_argument("--pg-url", default="postgresql+asyncpg://medivora_app:app_secure_pass@localhost:5433/medivora_db")
    parser.add_argument("--pg-admin-url", default="postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_db")
    args = parser.parse_args()

    async def _run() -> None:
        sqlite_url = f"sqlite+aiosqlite:///{(ROOT_DIR / 'medivora.db').as_posix()}"
        if args.sqlite or args.both or (not args.pg and not args.sqlite):
            await seed_database(sqlite_url, create_schema=True)
        if args.pg or args.both:
            await seed_database(args.pg_url, create_schema=False, bootstrap_admin_url=args.pg_admin_url)

    asyncio.run(_run())


if __name__ == "__main__":
    main()
