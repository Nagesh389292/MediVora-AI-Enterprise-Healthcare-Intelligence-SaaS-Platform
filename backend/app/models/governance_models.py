"""
MediVora Phase 5 Task 1A Governance SQLAlchemy 2.0 ORM Models.
Matches the reconciled PostgreSQL 17.4 schema (8d2e1c9b3a4f) across the 8 model governance
tables and the verified clinical follow-up evidence ledger.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


_JSONB_COMPAT = JSON().with_variant(JSONB, "postgresql")


class ClinicalFollowupEvidenceRecord(Base):
    __tablename__ = "clinical_followup_evidence_records"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    index_encounter_id = Column(String(36), nullable=False)
    target_endpoint = Column(String(64), nullable=False)
    evidence_source_type = Column(String(64), nullable=False)
    source_feed_identifier = Column(String(128), nullable=False)
    source_receipt_identifier = Column(String(128), nullable=True)
    raw_payload_sha256 = Column(String(64), nullable=False)
    surveillance_start_timestamp = Column(DateTime(timezone=True), nullable=False)
    surveillance_end_timestamp = Column(DateTime(timezone=True), nullable=False)
    coverage_days = Column(Integer, nullable=False)
    verification_status = Column(String(32), nullable=False, default="UNVERIFIED")
    verified_by_user_id = Column(String(36), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    superseded_by_evidence_id = Column(String(36), nullable=True)
    superseded_at = Column(DateTime(timezone=True), nullable=True)
    supersede_reason = Column(String(255), nullable=True)
    ingested_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    provenance_metadata = Column(_JSONB_COMPAT, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_evidence_org_id"),
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "index_encounter_id",
            "target_endpoint",
            "source_feed_identifier",
            name="uq_evidence_unique_feed",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_evidence_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_evidence_patient",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "index_encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_evidence_encounter",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_evidence_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "superseded_by_evidence_id"],
            ["clinical_followup_evidence_records.organization_id", "clinical_followup_evidence_records.id"],
            name="fk_evidence_supersede",
            ondelete="RESTRICT",
        ),
    )


class MLModel(Base):
    __tablename__ = "ml_models"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    model_name = Column(String(64), nullable=False)
    task_type = Column(String(64), nullable=False)
    clinical_domain = Column(String(64), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_models_org_id"),
        UniqueConstraint("organization_id", "model_name", name="uq_ml_models_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_models_org", ondelete="RESTRICT"),
        Index("idx_ml_models_org_domain", "organization_id", "clinical_domain"),
    )


class MLModelVersion(Base):
    __tablename__ = "ml_model_versions"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    model_id = Column(String(36), nullable=False)
    version = Column(String(32), nullable=False)
    model_purpose = Column(Text, nullable=False)
    target_endpoint = Column(String(64), nullable=False)
    target_definition = Column(Text, nullable=False)
    intended_use_specification = Column(Text, nullable=False)
    prohibited_use_limitations = Column(Text, nullable=False)
    artifact_uri = Column(String(255), nullable=False)
    artifact_sha256 = Column(String(64), nullable=False)
    feature_set_version = Column(String(32), nullable=False)
    hyperparameters = Column(_JSONB_COMPAT, nullable=False, default=dict)
    training_dataset_summary = Column(_JSONB_COMPAT, nullable=False, default=dict)
    evaluation_metrics = Column(_JSONB_COMPAT, nullable=False, default=dict)
    training_code_repository = Column(String(255), nullable=False)
    training_code_commit_hash = Column(String(40), nullable=False)
    training_environment_spec = Column(_JSONB_COMPAT, nullable=False, default=dict)
    training_dataset_uri = Column(String(255), nullable=False)
    training_dataset_sha256 = Column(String(64), nullable=False)
    created_by_user_id = Column(String(36), nullable=False)
    status = Column(String(32), nullable=False, default="DRAFT")
    deployment_stage = Column(String(32), nullable=False, default="NONE")
    traffic_split_pct = Column(Float, nullable=False, default=0.0)
    mlflow_run_id = Column(String(64), nullable=True)
    mlflow_model_uri = Column(String(255), nullable=True)
    manifest_signature = Column(String(128), nullable=True)
    dataset_lineage = Column(_JSONB_COMPAT, nullable=False, default=dict)
    fairness_summary = Column(_JSONB_COMPAT, nullable=False, default=dict)
    registered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_model_versions_org_id"),
        UniqueConstraint("organization_id", "model_id", "version", name="uq_ml_model_versions_model_ver"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_model_versions_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "model_id"],
            ["ml_models.organization_id", "ml_models.id"],
            name="fk_ml_model_versions_model",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_ml_model_versions_creator",
            ondelete="RESTRICT",
        ),
        Index("idx_ml_model_versions_lookup", "organization_id", "model_id", "status"),
    )


class MLModelApproval(Base):
    __tablename__ = "ml_model_approvals"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    model_version_id = Column(String(36), nullable=False)
    event_sequence = Column(Integer, nullable=False)
    event_type = Column(String(32), nullable=False)
    actor_user_id = Column(String(36), nullable=False)
    actor_role = Column(String(32), nullable=False)
    artifact_sha256 = Column(String(64), nullable=False)
    assertion_jti = Column(String(64), nullable=False, unique=True)
    assertion_receipt = Column(String(64), nullable=False)
    review_decision = Column(String(32), nullable=False)
    review_notes = Column(Text, nullable=False)
    ethical_bias_attestation = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "model_version_id", "event_sequence", name="uq_ml_model_approvals_version_seq"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_approvals_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "model_version_id"],
            ["ml_model_versions.organization_id", "ml_model_versions.id"],
            name="fk_ml_approvals_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_ml_approvals_actor",
            ondelete="RESTRICT",
        ),
        Index("idx_ml_model_approvals_version", "organization_id", "model_version_id", "event_sequence"),
    )


class MLFeatureDefinition(Base):
    __tablename__ = "ml_feature_definitions"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    feature_name = Column(String(64), nullable=False)
    feature_version = Column(String(32), nullable=False, default="v1")
    feature_group = Column(String(64), nullable=False)
    data_type = Column(String(32), nullable=False)
    unit_of_measure = Column(String(32), nullable=True)
    source_table = Column(String(64), nullable=False)
    source_column = Column(String(64), nullable=False)
    temporal_window_hours = Column(Integer, nullable=False)
    lookahead_restriction_hours = Column(Integer, nullable=False, default=0)
    is_available_at_prediction_time = Column(Boolean, nullable=False, default=True)
    availability_latency_minutes = Column(Integer, nullable=False, default=0)
    missingness_handling = Column(String(64), nullable=False)
    imputation_strategy = Column(String(64), nullable=False)
    default_imputation_value = Column(Text, nullable=True)
    query_specification = Column(Text, nullable=False)
    value_constraints = Column(_JSONB_COMPAT, nullable=False, default=dict)
    clinical_rationale = Column(Text, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_feature_defs_org_id"),
        UniqueConstraint("organization_id", "feature_name", "feature_version", name="uq_ml_feature_defs_org_name_ver"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_feature_defs_org", ondelete="RESTRICT"),
    )


class MLPredictionLog(Base):
    __tablename__ = "ml_prediction_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    encounter_id = Column(String(36), nullable=False)
    model_version_id = Column(String(36), nullable=False)
    prediction_endpoint = Column(String(64), nullable=False)
    prediction_index_timestamp = Column(DateTime(timezone=True), nullable=False)
    feature_availability_timestamp = Column(DateTime(timezone=True), nullable=False)
    feature_extraction_timestamp = Column(DateTime(timezone=True), nullable=False)
    inference_timestamp = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    feature_snapshot_payload = Column(_JSONB_COMPAT, nullable=False)
    input_snapshot_digest = Column(String(64), nullable=False)
    canonicalization_algorithm = Column(String(64), nullable=False, default="RFC_8785_CANONICAL_JSON_V1")
    feature_set_version = Column(String(32), nullable=False)
    extraction_code_version = Column(String(40), nullable=False)
    model_artifact_sha256 = Column(String(64), nullable=False)
    raw_score = Column(Float, nullable=True)
    calibrated_probability = Column(Float, nullable=True)
    risk_tier = Column(String(32), nullable=True)
    feature_completeness_score = Column(Float, nullable=False)
    top_shap_factors = Column(_JSONB_COMPAT, nullable=False, default=list)
    status = Column(String(32), nullable=False, default="SUCCESS")
    deployment_role = Column(String(24), nullable=False, default="CHAMPION")
    inference_latency_ms = Column(Float, nullable=True)
    cache_hit = Column(Boolean, nullable=False, default=False)
    shadow_parent_prediction_id = Column(String(36), nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_predictions_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_predictions_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_ml_predictions_patient",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_ml_predictions_encounter",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "model_version_id"],
            ["ml_model_versions.organization_id", "ml_model_versions.id"],
            name="fk_ml_predictions_model_version",
            ondelete="RESTRICT",
        ),
        Index("idx_ml_prediction_logs_patient_lookup", "organization_id", "patient_id", "inference_timestamp"),
        Index("idx_ml_prediction_logs_encounter_lookup", "organization_id", "encounter_id"),
    )


class ClinicalPredictionReview(Base):
    __tablename__ = "clinical_prediction_reviews"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    prediction_id = Column(String(36), nullable=False)
    reviewing_user_id = Column(String(36), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    disposition = Column(String(64), nullable=False)
    override_risk = Column(String(32), nullable=False)
    clinical_notes = Column(Text, nullable=True)
    override_rationale = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_clinical_prediction_reviews_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_reviews_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "prediction_id"],
            ["ml_prediction_logs.organization_id", "ml_prediction_logs.id"],
            name="fk_ml_reviews_prediction",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewing_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_ml_reviews_user",
            ondelete="RESTRICT",
        ),
        Index("idx_clinical_reviews_prediction_time", "organization_id", "prediction_id", "reviewed_at"),
    )


class MLGroundTruthOutcome(Base):
    __tablename__ = "ml_ground_truth_outcomes"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), nullable=False)
    index_encounter_id = Column(String(36), nullable=False)
    prediction_id = Column(String(36), nullable=True)
    evidence_record_id = Column(String(36), nullable=True)
    target_endpoint = Column(String(64), nullable=False)
    outcome_state = Column(String(32), nullable=False)
    event_timestamp = Column(DateTime(timezone=True), nullable=True)
    observation_window_days = Column(Integer, nullable=False, default=30)
    ascertainment_source = Column(String(64), nullable=False)
    component_mortality = Column(Boolean, nullable=False, default=False)
    component_icu_admission = Column(Boolean, nullable=False, default=False)
    component_ed_visit = Column(Boolean, nullable=False, default=False)
    is_censored = Column(Boolean, nullable=False, default=False)
    censoring_timestamp = Column(DateTime(timezone=True), nullable=True)
    censoring_reason = Column(String(64), nullable=True)
    indeterminate_reason = Column(String(64), nullable=True)
    exclusion_reason = Column(String(64), nullable=True)
    adjudication_status = Column(String(32), nullable=False, default="ACTIVE_VALID")
    is_training_eligible = Column(Boolean, nullable=False, default=True)
    invalidated_at = Column(DateTime(timezone=True), nullable=True)
    invalidation_reason = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_outcomes_org_id"),
        UniqueConstraint("organization_id", "index_encounter_id", "target_endpoint", name="uq_ml_outcomes_enc_endpoint"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_outcomes_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_ml_outcomes_patient",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "index_encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_ml_outcomes_encounter",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "prediction_id"],
            ["ml_prediction_logs.organization_id", "ml_prediction_logs.id"],
            name="fk_ml_outcomes_prediction",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "evidence_record_id"],
            ["clinical_followup_evidence_records.organization_id", "clinical_followup_evidence_records.id"],
            name="fk_ml_outcomes_evidence",
            ondelete="RESTRICT",
        ),
        Index("idx_ml_ground_truth_patient_time", "organization_id", "patient_id", "recorded_at"),
    )


class MLDriftMetric(Base):
    __tablename__ = "ml_drift_metrics"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    model_version_id = Column(String(36), nullable=False)
    drift_type = Column(String(32), nullable=False, default="COMPREHENSIVE_MONITORING")
    metric_definition = Column(String(128), nullable=False, default="PSI_CALIBRATION_SUITE_V1")
    psi_warning_threshold = Column(Float, nullable=False, default=0.10)
    psi_critical_threshold = Column(Float, nullable=False, default=0.25)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    population_stability_index = Column(Float, nullable=False)
    max_feature_psi = Column(Float, nullable=True)
    feature_drift_details = Column(_JSONB_COMPAT, nullable=False, default=dict)
    expected_calibration_error = Column(Float, nullable=True)
    brier_score = Column(Float, nullable=True)
    observed_to_expected_ratio = Column(Float, nullable=True)
    missingness_rates = Column(_JSONB_COMPAT, nullable=False, default=dict)
    decryption_error_count = Column(Integer, nullable=False, default=0)
    calibration_bins = Column(_JSONB_COMPAT, nullable=False, default=list)
    subgroup_fairness_metrics = Column(_JSONB_COMPAT, nullable=False, default=dict)
    missingness_drift_details = Column(_JSONB_COMPAT, nullable=False, default=dict)
    alert_dispatched = Column(Boolean, nullable=False, default=False)
    drift_alert_level = Column(String(32), nullable=False, default="NORMAL")
    review_status = Column(String(32), nullable=False, default="PENDING_REVIEW")
    reviewed_by_user_id = Column(String(36), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, nullable=True)
    computed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ml_drift_metrics_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ml_drift_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "model_version_id"],
            ["ml_model_versions.organization_id", "ml_model_versions.id"],
            name="fk_ml_drift_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_ml_drift_reviewer",
            ondelete="RESTRICT",
        ),
        Index("idx_ml_drift_metrics_version_time", "organization_id", "model_version_id", "computed_at"),
    )


class WorkforceCapacityScenario(Base):
    __tablename__ = "workforce_capacity_scenarios"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    created_by_user_id = Column(String(36), nullable=False)
    scenario_name = Column(String(120), nullable=False)
    practice_area = Column(String(64), nullable=False, default="ALL")
    demand_growth_pct = Column(Float, nullable=False, default=0.0)
    best_case_upside_pct = Column(Float, nullable=False, default=12.0)
    notes = Column(Text, nullable=True)
    forecast_snapshot = Column(_JSONB_COMPAT, nullable=False, default=dict)
    is_archived = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_wf_scenarios_org_id"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_wf_scenarios_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_wf_scenarios_creator",
            ondelete="RESTRICT",
        ),
        Index("idx_wf_scenarios_org_created", "organization_id", "created_at"),
    )
