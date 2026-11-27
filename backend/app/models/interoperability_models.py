"""
Phase 6E Healthcare Interoperability Governance & Messaging Models.

Reuses existing authoritative PostgreSQL clinical tables (`patients`, `encounters`,
`vital_signs`, `lab_orders`, `lab_results`, `conditions`, `prescriptions`,
`allergies`, `appointments`, `surgical_cases`, `patient_instructions`,
`patient_consent_records`, `audit_logs`) without creating a duplicate EHR database.
Adds tenant-isolated interoperability endpoints, external MPI/identifier crosswalks,
idempotent HL7 v2/FHIR message ledger with DLQ/replay tracking, FHIR resource ETag/history
versions, and licensed-aware terminology mapping provenance.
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

_JSONB_COMPAT = JSONB().with_variant(JSON(), "sqlite")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class IntegrationEndpoint(Base):
    __tablename__ = "integration_endpoints"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    name = Column(String(120), nullable=False)
    system_type = Column(String(32), nullable=False)  # FHIR_R4, HL7_V2, ABDM_GATEWAY
    base_url = Column(String(255), nullable=False)
    auth_type = Column(String(32), nullable=False, default="SMART_OIDC")
    smart_scopes = Column(_JSONB_COMPAT, nullable=False, default=list)
    is_active = Column(Boolean, nullable=False, default=True)
    health_status = Column(String(32), nullable=False, default="SIMULATED_LOCAL")
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    created_by_user_id = Column(String(36), nullable=False)
    metadata_json = Column(_JSONB_COMPAT, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_interop_endpoints_org_id"),
        UniqueConstraint("organization_id", "name", name="uq_interop_endpoints_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_interop_endpoints_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_interop_endpoints_creator",
            ondelete="RESTRICT",
        ),
        Index("idx_interop_endpoints_org_type", "organization_id", "system_type"),
    )


class ExternalIdentifierMapping(Base):
    __tablename__ = "external_identifier_mappings"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    resource_type = Column(String(64), nullable=False)
    internal_resource_id = Column(String(64), nullable=False)
    system_uri = Column(String(255), nullable=False)
    external_value = Column(String(128), nullable=False)
    assigner_endpoint_id = Column(String(36), nullable=True)
    abdm_hint = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "resource_type",
            "system_uri",
            "external_value",
            name="uq_ext_ident_org_res_sys_val",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_ext_ident_org", ondelete="RESTRICT"),
        Index("idx_ext_ident_internal", "organization_id", "resource_type", "internal_resource_id"),
    )


class InteroperabilityMessageEvent(Base):
    __tablename__ = "interoperability_message_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    endpoint_id = Column(String(36), nullable=True)
    protocol = Column(String(32), nullable=False)  # HL7_V2, FHIR_BUNDLE
    message_type = Column(String(64), nullable=False)  # ADT^A01, ADT^A03, ORU^R01, BUNDLE_TRANSACTION
    external_message_id = Column(String(128), nullable=True)  # MSH-10 or Bundle.identifier
    payload_sha256 = Column(String(64), nullable=False)
    raw_payload = Column(Text, nullable=False)
    ack_code = Column(String(16), nullable=False, default="AA")
    ack_payload = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="PROCESSED")  # PROCESSED, DUPLICATE_SKIPPED, FAILED, DEAD_LETTER, REPLAYED
    retry_count = Column(Integer, nullable=False, default=0)
    max_retries = Column(Integer, nullable=False, default=3)
    validation_errors = Column(_JSONB_COMPAT, nullable=False, default=list)
    mapped_resource_refs = Column(_JSONB_COMPAT, nullable=False, default=list)
    error_message = Column(Text, nullable=True)
    replayed_from_event_id = Column(String(36), nullable=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "protocol",
            "external_message_id",
            name="uq_interop_events_org_proto_msgid",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_interop_events_org", ondelete="RESTRICT"),
        Index("idx_interop_events_org_status", "organization_id", "status", "created_at"),
    )


class FhirResourceVersion(Base):
    __tablename__ = "fhir_resource_versions"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    resource_type = Column(String(64), nullable=False)
    resource_id = Column(String(64), nullable=False)
    version_id = Column(Integer, nullable=False, default=1)
    content_sha256 = Column(String(64), nullable=False)
    updated_by_user_id = Column(String(36), nullable=True)
    change_source = Column(String(32), nullable=False, default="API")
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "resource_type",
            "resource_id",
            "version_id",
            name="uq_fhir_versions_org_res_ver",
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_fhir_versions_org", ondelete="RESTRICT"),
        Index("idx_fhir_versions_lookup", "organization_id", "resource_type", "resource_id", "version_id"),
    )


class TerminologyMappingRecord(Base):
    __tablename__ = "terminology_mapping_records"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    source_system = Column(String(64), nullable=False)
    source_code = Column(String(64), nullable=True)
    source_display = Column(String(255), nullable=True)
    target_system = Column(String(64), nullable=False)  # LOINC, SNOMED_CT, ICD_10, ABDM_SNOMED
    target_code = Column(String(64), nullable=True)
    target_display = Column(String(255), nullable=True)
    mapping_status = Column(String(32), nullable=False, default="MAPPED")  # MAPPED, UNMAPPED, AMBIGUOUS
    provenance_source = Column(String(128), nullable=False)
    license_notice = Column(String(255), nullable=False)
    confidence = Column(Float, nullable=False, default=1.0)
    reviewed_by_user_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_terminology_map_org", ondelete="RESTRICT"),
        Index("idx_terminology_map_org_target", "organization_id", "target_system", "mapping_status"),
    )


class SystemTelemetryEvent(Base):
    __tablename__ = "system_telemetry_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    organization_id = Column(String(36), nullable=False)
    service_name = Column(String(64), nullable=False)
    event_type = Column(String(64), nullable=False)
    metric_payload = Column(_JSONB_COMPAT, nullable=False, default=dict)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_system_telemetry_org", ondelete="RESTRICT"),
        Index("idx_system_telemetry_lookup", "organization_id", "service_name", "recorded_at"),
    )
