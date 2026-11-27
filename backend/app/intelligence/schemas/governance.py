"""Pydantic v2 Schemas for Phase 5 Predictive Intelligence, Governance, Evidence & Monitoring."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class MLModelCreateRequest(BaseModel):
    model_name: str = Field(..., min_length=2, max_length=64)
    task_type: str = Field(..., pattern="^(BINARY_CLASSIFICATION|SURVIVAL_ANALYSIS|TIME_SERIES_FORECAST|REGRESSION)$")
    clinical_domain: str = Field(..., pattern="^(READMISSION|DETERIORATION|CARE_GAP|CAPACITY_FORECAST|MORTALITY)$")
    description: Optional[str] = None


class MLModelVersionCreateRequest(BaseModel):
    model_id: str
    version: str = Field(..., min_length=1, max_length=32)
    model_purpose: str = Field(..., min_length=5)
    target_endpoint: str = Field(
        ...,
        pattern="^(30D_UNPLANNED_READMISSION|30D_SEVERE_DETERIORATION|30D_POST_DISCHARGE_MORTALITY|30D_DIRECT_ICU_READMISSION|30D_ED_REPRESENTATION)$",
    )
    target_definition: str = Field(..., min_length=5)
    intended_use_specification: str = Field(..., min_length=5)
    prohibited_use_limitations: str = Field(..., min_length=5)
    artifact_uri: str = Field(..., min_length=1, max_length=255)
    artifact_sha256: str = Field(..., pattern="^[0-9a-f]{64}$")
    feature_set_version: str = Field(..., min_length=1, max_length=32)
    hyperparameters: Dict[str, Any] = Field(default_factory=dict)
    training_dataset_summary: Dict[str, Any] = Field(default_factory=dict)
    evaluation_metrics: Dict[str, Any] = Field(default_factory=dict)
    training_code_repository: str = Field(..., min_length=1, max_length=255)
    training_code_commit_hash: str = Field(..., pattern="^[0-9a-f]{40}$")
    training_environment_spec: Dict[str, Any] = Field(default_factory=dict)
    training_dataset_uri: str = Field(..., min_length=1, max_length=255)
    training_dataset_sha256: str = Field(..., pattern="^[0-9a-f]{64}$")


class ModelLifecycleTransitionRequest(BaseModel):
    target_status: str = Field(..., pattern="^(EVALUATED|CANDIDATE)$")


class ModelApprovalEventRequest(BaseModel):
    event_type: str = Field(
        ...,
        pattern="^(SUBMITTED_FOR_REVIEW|TECHNICAL_APPROVAL|CLINICAL_APPROVAL|REJECTED|REVOKED|SUPERSEDED)$",
    )
    review_decision: str = Field(..., pattern="^(SUBMITTED|APPROVED|REJECTED|REVOKED|SUPERSEDED)$")
    review_notes: str = Field(..., min_length=5)
    ethical_bias_attestation: Optional[str] = None
    idp_bearer_token: Optional[str] = None


class PredictionRunRequest(BaseModel):
    patient_id: str
    encounter_id: str
    target_endpoint: str = Field(
        default="30D_UNPLANNED_READMISSION",
        pattern="^(30D_UNPLANNED_READMISSION|30D_SEVERE_DETERIORATION|30D_POST_DISCHARGE_MORTALITY|30D_DIRECT_ICU_READMISSION|30D_ED_REPRESENTATION)$",
    )
    prediction_index_timestamp: Optional[datetime] = None
    simulate_insufficient_data: bool = False
    trigger_sentinel_alert: bool = True


class ClinicianReviewCreateRequest(BaseModel):
    disposition: str = Field(
        ...,
        pattern="^(AGREED_HIGH_RISK_INTERVENTION_PLANNED|AGREED_MONITORING_INTENSIFIED|DISMISSED_CLINICALLY_INAPPROPRIATE|DISMISSED_FALSE_POSITIVE|DEFERRED_FURTHER_ASSESSMENT_REQUIRED|REASSESSED_DISPOSITION_UPDATED)$",
    )
    override_risk: str = Field(
        ...,
        pattern="^(LOW|MODERATE|HIGH|ACCEPTABLE_RESIDUAL_RISK|NOT_APPLICABLE)$",
    )
    clinical_notes: Optional[str] = None
    override_rationale: Optional[str] = None


class EvidenceIngestRequest(BaseModel):
    patient_id: str
    index_encounter_id: str
    target_endpoint: str = Field(
        ...,
        pattern="^(30D_UNPLANNED_READMISSION|30D_SEVERE_DETERIORATION|30D_POST_DISCHARGE_MORTALITY)$",
    )
    evidence_source_type: str
    source_feed_identifier: str = Field(..., min_length=3, max_length=128)
    raw_payload: Dict[str, Any] = Field(default_factory=dict)
    surveillance_start_timestamp: datetime
    surveillance_end_timestamp: datetime


class EvidenceVerifyRequest(BaseModel):
    external_receipt_id: str = Field(..., min_length=8, max_length=128)
    idp_bearer_token: Optional[str] = None


class EvidenceSupersedeRequest(BaseModel):
    replacement_evidence_id: str
    reason: str = Field(..., min_length=5, max_length=255)
    idp_bearer_token: Optional[str] = None


class DriftComputeRequest(BaseModel):
    model_version_id: str
    window_days: int = Field(default=7, ge=1, le=90)


class DriftReviewUpdateRequest(BaseModel):
    review_status: str = Field(
        ...,
        pattern="^(REVIEWED_NORMAL|INVESTIGATION_TRIGGERED|RETRAINING_RECOMMENDED|MODEL_DEPRECATION_REQUESTED)$",
    )
    review_notes: str = Field(..., min_length=5)


class OutcomeRecordCreateRequest(BaseModel):
    patient_id: str
    index_encounter_id: str
    prediction_id: Optional[str] = None
    evidence_record_id: Optional[str] = None
    target_endpoint: str = Field(
        ...,
        pattern="^(30D_UNPLANNED_READMISSION|30D_SEVERE_DETERIORATION|30D_POST_DISCHARGE_MORTALITY|30D_DIRECT_ICU_READMISSION|30D_ED_REPRESENTATION)$",
    )
    outcome_state: str = Field(
        ...,
        pattern="^(EVENT_OBSERVED|NO_EVENT_FULL_FOLLOWUP|CENSORED|INDETERMINATE|EXCLUDED)$",
    )
    event_timestamp: Optional[datetime] = None
    observation_window_days: int = Field(default=30, ge=30)
    ascertainment_source: str = Field(..., min_length=3, max_length=64)
    component_mortality: bool = False
    component_icu_admission: bool = False
    component_ed_visit: bool = False
    is_censored: bool = False
    censoring_timestamp: Optional[datetime] = None
    censoring_reason: Optional[str] = None
    indeterminate_reason: Optional[str] = None
    exclusion_reason: Optional[str] = None


class CareGapActionRequest(BaseModel):
    patient_id: str
    gap_category: str = Field(..., min_length=3, max_length=64)
    action: str = Field(..., pattern="^(ACKNOWLEDGE|RESOLVE|ESCALATE)$")
    resolution_notes: str = Field(..., min_length=5, max_length=500)


class ModelRollbackRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class WorkforceScenarioCreateRequest(BaseModel):
    scenario_name: str = Field(..., min_length=3, max_length=120)
    practice_area: str = Field(default="ALL", min_length=1, max_length=64)
    demand_growth_pct: float = Field(default=0.0, ge=-30.0, le=50.0)
    best_case_upside_pct: float = Field(default=12.0, ge=0.0, le=50.0)
    notes: Optional[str] = Field(default=None, max_length=1000)


