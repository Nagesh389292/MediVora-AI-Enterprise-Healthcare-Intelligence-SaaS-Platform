"""
Clinical Terminology Provenance Service & ABDM Readiness Assessment (Phase 6E).

Provides tenant-isolated crosswalk seeding, lookup/recording into
`terminology_mapping_records`, and honest ABDM FHIR IG / ABHA readiness assessment
explicitly tagged as synthetic non-certified sandbox readiness.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.interoperability.terminology.catalog import (
    CURATED_CROSSWALK,
    ICD10_LICENSE_NOTICE,
    LOINC_LICENSE_NOTICE,
    SNOMED_LICENSE_NOTICE,
    TARGET_SYSTEM_META,
    map_clinical_code,
)
from app.models.all_models import LabOrder, Patient, PatientConsentRecord, Prescription
from app.models.care_companion_models import PatientInstruction
from app.models.interoperability_models import (
    ExternalIdentifierMapping,
    IntegrationEndpoint,
    TerminologyMappingRecord,
)

ABHA_HYPHENATED_REGEX = re.compile(r"^\d{2}-\d{4}-\d{4}-\d{4}$")
ABHA_COMPACT_REGEX = re.compile(r"^\d{14}$")


def validate_abha_identifier(abha_value: Optional[str]) -> bool:
    """
    Validate synthetic ABHA 14-digit format (`XX-XXXX-XXXX-XXXX` or 14 digits).
    NOTE: Format validation only — NOT live NHA ABDM verification.
    """
    if not abha_value:
        return False
    val = str(abha_value).strip()
    return bool(ABHA_HYPHENATED_REGEX.match(val) or ABHA_COMPACT_REGEX.match(val))


async def seed_default_terminology_crosswalk(
    db: AsyncSession,
    organization_id: str,
) -> List[TerminologyMappingRecord]:
    """Idempotently seed the curated crosswalk reference records for an organization."""
    existing = (
        await db.execute(
            select(TerminologyMappingRecord).where(
                TerminologyMappingRecord.organization_id == organization_id
            )
        )
    ).scalars().all()
    existing_keys = {
        (
            r.source_system,
            r.source_code or "",
            r.target_system,
            r.target_code or "",
        )
        for r in existing
    }

    created: List[TerminologyMappingRecord] = []
    for entry in CURATED_CROSSWALK:
        key = (
            entry.source_system,
            entry.source_code or "",
            entry.target_system,
            entry.target_code,
        )
        if key in existing_keys:
            continue
        _, license_notice = TARGET_SYSTEM_META.get(
            entry.target_system,
            ("", SNOMED_LICENSE_NOTICE),
        )
        rec = TerminologyMappingRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            source_system=entry.source_system,
            source_code=entry.source_code,
            source_display=entry.aliases[0] if entry.aliases else entry.target_display,
            target_system=entry.target_system,
            target_code=entry.target_code,
            target_display=entry.target_display,
            mapping_status="MAPPED",
            provenance_source=entry.provenance_source,
            license_notice=license_notice,
            confidence=entry.confidence,
        )
        db.add(rec)
        created.append(rec)
        existing_keys.add(key)

    if created:
        await db.commit()
        for rec in created:
            await db.refresh(rec)
    return created


async def list_terminology_records(
    db: AsyncSession,
    organization_id: str,
    target_system: Optional[str] = None,
    mapping_status: Optional[str] = None,
    limit: int = 100,
) -> List[TerminologyMappingRecord]:
    stmt = select(TerminologyMappingRecord).where(
        TerminologyMappingRecord.organization_id == organization_id
    )
    if target_system:
        stmt = stmt.where(TerminologyMappingRecord.target_system == target_system.strip().upper())
    if mapping_status:
        stmt = stmt.where(TerminologyMappingRecord.mapping_status == mapping_status.strip().upper())
    stmt = stmt.order_by(TerminologyMappingRecord.created_at.desc()).limit(max(1, min(limit, 500)))
    return list((await db.execute(stmt)).scalars().all())


async def lookup_and_record_mapping(
    db: AsyncSession,
    organization_id: str,
    *,
    source_system: str,
    source_code: Optional[str] = None,
    source_display: Optional[str] = None,
    target_system: str = "LOINC",
    actor_user_id: Optional[str] = None,
    persist: bool = True,
) -> Dict[str, Any]:
    """Resolve a terminology mapping and optionally record provenance in `terminology_mapping_records`."""
    result = map_clinical_code(
        source_system=source_system,
        source_code=source_code,
        source_display=source_display,
        target_system=target_system,
    )
    record_id: Optional[str] = None
    if persist:
        rec = TerminologyMappingRecord(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            source_system=source_system,
            source_code=source_code,
            source_display=source_display,
            target_system=result["target_system"],
            target_code=result["target_code"],
            target_display=result["target_display"],
            mapping_status=result["mapping_status"],
            provenance_source=result["provenance_source"],
            license_notice=result["license_notice"],
            confidence=float(result["confidence"]),
            reviewed_by_user_id=actor_user_id,
        )
        db.add(rec)
        await db.commit()
        await db.refresh(rec)
        record_id = rec.id

    return {**result, "record_id": record_id}


async def lookup_and_record_terminology(
    db: AsyncSession,
    organization_id: str,
    *,
    source_system: str,
    source_code: Optional[str] = None,
    source_display: Optional[str] = None,
    target_system: str = "LOINC",
    actor_user_id: Optional[str] = None,
) -> TerminologyMappingRecord:
    """Router-compatible helper that resolves & persists a `TerminologyMappingRecord`."""
    res = await lookup_and_record_mapping(
        db=db,
        organization_id=organization_id,
        source_system=source_system,
        source_code=source_code,
        source_display=source_display,
        target_system=target_system,
        actor_user_id=actor_user_id,
        persist=True,
    )
    row = (
        await db.execute(
            select(TerminologyMappingRecord).where(
                TerminologyMappingRecord.id == res["record_id"],
                TerminologyMappingRecord.organization_id == organization_id,
            )
        )
    ).scalars().first()
    assert row is not None
    return row


async def assess_abdm_readiness(
    db: AsyncSession,
    organization_id: str,
) -> Dict[str, Any]:
    """
    Assess technical ABDM FHIR IG / HI-Type & ABHA identifier readiness for an organization.
    Explicitly reports non-certification and zero live NHA ABDM sandbox/production connectivity.
    """
    ext_rows = (
        await db.execute(
            select(ExternalIdentifierMapping).where(
                ExternalIdentifierMapping.organization_id == organization_id
            )
        )
    ).scalars().all()
    abha_mappings = [
        r
        for r in ext_rows
        if (r.abdm_hint and "ABHA" in r.abdm_hint.upper())
        or "abdm" in (r.system_uri or "").lower()
        or "abha" in (r.system_uri or "").lower()
    ]
    valid_abha_syntax_count = sum(1 for r in abha_mappings if validate_abha_identifier(r.external_value))

    abdm_endpoints = (
        await db.execute(
            select(IntegrationEndpoint).where(
                IntegrationEndpoint.organization_id == organization_id,
                IntegrationEndpoint.system_type == "ABDM_GATEWAY",
            )
        )
    ).scalars().all()

    term_count = (
        await db.execute(
            select(func.count(TerminologyMappingRecord.id)).where(
                TerminologyMappingRecord.organization_id == organization_id,
                TerminologyMappingRecord.mapping_status == "MAPPED",
            )
        )
    ).scalar() or 0

    consent_count = (
        await db.execute(
            select(func.count(PatientConsentRecord.id)).where(
                PatientConsentRecord.organization_id == organization_id
            )
        )
    ).scalar() or 0

    lab_order_count = (
        await db.execute(
            select(func.count(LabOrder.id)).where(LabOrder.organization_id == organization_id)
        )
    ).scalar() or 0

    rx_count = (
        await db.execute(
            select(func.count(Prescription.id))
            .join(Patient, Prescription.patient_id == Patient.id)
            .where(Patient.organization_id == organization_id)
        )
    ).scalar() or 0

    instr_count = (
        await db.execute(
            select(func.count(PatientInstruction.id)).where(
                PatientInstruction.organization_id == organization_id
            )
        )
    ).scalar() or 0

    hi_types = {
        "DiagnosticReport": {
            "fhir_profile_target": "https://nrces.in/ndhm/fhir/r4/StructureDefinition/DiagnosticReportRecord",
            "medivora_backing_resources": ["DiagnosticReport", "Observation"],
            "org_record_count": int(lab_order_count),
            "readiness": "FHIR_R4_PROJECTION_READY_LOCAL",
        },
        "Prescription": {
            "fhir_profile_target": "https://nrces.in/ndhm/fhir/r4/StructureDefinition/PrescriptionRecord",
            "medivora_backing_resources": ["MedicationRequest"],
            "org_record_count": int(rx_count),
            "readiness": "FHIR_R4_PROJECTION_READY_LOCAL",
        },
        "OPConsultRecord": {
            "fhir_profile_target": "https://nrces.in/ndhm/fhir/r4/StructureDefinition/OPConsultRecord",
            "medivora_backing_resources": ["Encounter", "Condition", "AllergyIntolerance", "Observation"],
            "org_record_count": int(consent_count),
            "readiness": "COMPOSITION_WRAPPER_PENDING_M2",
        },
        "DischargeSummary": {
            "fhir_profile_target": "https://nrces.in/ndhm/fhir/r4/StructureDefinition/DischargeSummaryRecord",
            "medivora_backing_resources": ["Encounter", "CarePlan", "Condition", "Procedure"],
            "org_record_count": int(instr_count),
            "readiness": "COMPOSITION_WRAPPER_PENDING_M2",
        },
    }

    return {
        "organization_id": organization_id,
        "abdm_certification_status": "NOT_CERTIFIED_SYNTHETIC_SANDBOX_ONLY",
        "live_nha_gateway_connected": False,
        "clinical_safety_scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY",
        "abha_identifier_readiness": {
            "supported_format": "14-digit XX-XXXX-XXXX-XXXX",
            "regex_pattern": ABHA_HYPHENATED_REGEX.pattern,
            "synthetic_mappings_count": len(abha_mappings),
            "valid_format_count": valid_abha_syntax_count,
            "live_abha_verification": False,
        },
        "abdm_gateway_endpoints_configured": len(abdm_endpoints),
        "consent_artefact_records": int(consent_count),
        "mapped_terminology_records": int(term_count),
        "hi_type_mappings": hi_types,
        "terminology_license_notices": [
            LOINC_LICENSE_NOTICE,
            SNOMED_LICENSE_NOTICE,
            ICD10_LICENSE_NOTICE,
        ],
        "readiness_gaps": [
            "NHA ABDM M1/M2/M3 sandbox functional certification not started",
            "Live ABDM HIE-CM / HIP / HIU mTLS gateway credentials & webhook callbacks unprovisioned",
            "ABDM Composition bundle wrappers for OPConsultRecord & DischargeSummary deferred beyond local R4 baseline",
            "Institutional SNOMED International affiliate / NRC India license required before bulk SNOMED distribution",
        ],
    }
