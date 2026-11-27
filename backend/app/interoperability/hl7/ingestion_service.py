"""
Idempotent HL7 v2 Ingestion, Clinical Upsert, DLQ & Audited Replay Service (Phase 6E).

Persists every HL7 v2 transaction to `interoperability_message_events`, enforces
`(organization_id, protocol, external_message_id)` idempotency (`DUPLICATE_SKIPPED`),
routes `ADT^A01/A02/A03/A04/A08` & `ORU^R01` into authoritative PostgreSQL clinical tables
(`patients`, `encounters`, `lab_orders`, `lab_results`, `external_identifier_mappings`,
`fhir_resource_versions`, `audit_logs`), and handles `FAILED -> DEAD_LETTER` + audited replay.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import desc, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.core.utils import record_audit_log
from app.interoperability.hl7.parser import Hl7Message, build_hl7_ack, parse_hl7_message
from app.models.all_models import Encounter, LabOrder, LabResult, Patient, User
from app.models.interoperability_models import (
    ExternalIdentifierMapping,
    FhirResourceVersion,
    IntegrationEndpoint,
    InteroperabilityMessageEvent,
    TerminologyMappingRecord,
)

logger = logging.getLogger("medivora.interoperability.hl7")


def _try_map_clinical_code(
    source_system: str,
    source_code: Optional[str],
    source_display: Optional[str],
    target_system: str = "LOINC",
) -> Optional[Dict[str, Any]]:
    """Call Agent 4's `map_clinical_code` safely with graceful fallback if unavailable."""
    try:
        from app.interoperability.terminology import service as term_svc
    except ImportError:
        return None

    mapper = getattr(term_svc, "map_clinical_code", None)
    if mapper is None:
        return None
    try:
        res = mapper(
            source_system=source_system,
            source_code=source_code,
            source_display=source_display,
            target_system=target_system,
        )
    except TypeError:
        try:
            res = mapper(source_code or source_display or "", source_system=source_system, target_system=target_system)
        except Exception as exc:
            logger.debug("Terminology mapping fallback triggered: %s", exc)
            return None
    except Exception as exc:
        logger.debug("Terminology mapping fallback triggered: %s", exc)
        return None

    if isinstance(res, dict):
        return res
    if res is not None and hasattr(res, "__dict__"):
        return dict(vars(res))
    return None


async def _record_fhir_version(
    db: AsyncSession,
    *,
    organization_id: str,
    resource_type: str,
    resource_id: str,
    content_payload: Dict[str, Any],
    user_id: Optional[str],
    change_source: str = "HL7_V2",
) -> FhirResourceVersion:
    max_ver = (
        await db.execute(
            select(func.max(FhirResourceVersion.version_id)).where(
                FhirResourceVersion.organization_id == organization_id,
                FhirResourceVersion.resource_type == resource_type,
                FhirResourceVersion.resource_id == resource_id,
            )
        )
    ).scalar()
    next_ver = int(max_ver or 0) + 1
    canonical = json.dumps(content_payload, separators=(",", ":"), sort_keys=True, default=str).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    row = FhirResourceVersion(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        resource_type=resource_type,
        resource_id=resource_id,
        version_id=next_ver,
        content_sha256=digest,
        updated_by_user_id=user_id,
        change_source=change_source,
        recorded_at=datetime.now(timezone.utc),
    )
    db.add(row)
    return row


async def _resolve_clinician_actor_id(
    db: AsyncSession,
    organization_id: str,
    fallback_user_id: str,
) -> str:
    doc = (
        await db.execute(
            select(User)
            .where(
                User.organization_id == organization_id,
                User.is_active == True,  # noqa: E712
                User.role.in_(["DOCTOR", "ADMIN"]),
            )
            .order_by(User.created_at.asc())
            .limit(1)
        )
    ).scalars().first()
    return str(doc.id) if doc is not None else fallback_user_id


async def _upsert_patient_from_hl7(
    db: AsyncSession,
    *,
    organization_id: str,
    parsed: Hl7Message,
    actor_user_id: str,
    endpoint_id: Optional[str],
) -> Patient:
    assert parsed.patient is not None
    p_info = parsed.patient

    ext_map = (
        await db.execute(
            select(ExternalIdentifierMapping).where(
                ExternalIdentifierMapping.organization_id == organization_id,
                ExternalIdentifierMapping.resource_type == "Patient",
                ExternalIdentifierMapping.system_uri == p_info.identifier_system,
                ExternalIdentifierMapping.external_value == p_info.external_id,
            )
        )
    ).scalars().first()

    patient: Optional[Patient] = None
    if ext_map is not None:
        patient = (
            await db.execute(
                select(Patient).where(
                    Patient.id == ext_map.internal_resource_id,
                    Patient.organization_id == organization_id,
                )
            )
        ).scalars().first()

    if patient is None:
        patient = (
            await db.execute(
                select(Patient).where(
                    Patient.organization_id == organization_id,
                    Patient.mrn == p_info.external_id,
                )
            )
        ).scalars().first()

    if patient is None:
        # Patient.mrn is globally unique in all_models.py; avoid cross-tenant collision cleanly.
        mrn_conflict = (
            await db.execute(select(Patient.id).where(Patient.mrn == p_info.external_id))
        ).scalar()
        assigned_mrn = (
            f"{organization_id[:6]}-{p_info.external_id}"[:50]
            if mrn_conflict is not None
            else p_info.external_id[:50]
        )
        patient = Patient(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            mrn=assigned_mrn,
            first_name=p_info.first_name[:100],
            last_name=p_info.last_name[:100],
            date_of_birth=p_info.date_of_birth,
            gender=p_info.gender,
            phone=p_info.phone[:30] if p_info.phone else None,
        )
        db.add(patient)
        await db.flush()
    else:
        if parsed.message_type in {"ADT^A01", "ADT^A04", "ADT^A08"}:
            if p_info.first_name and p_info.first_name != "Unknown":
                patient.first_name = p_info.first_name[:100]
            if p_info.last_name and p_info.last_name != "Unknown":
                patient.last_name = p_info.last_name[:100]
            if p_info.date_of_birth:
                patient.date_of_birth = p_info.date_of_birth
            if p_info.gender:
                patient.gender = p_info.gender
            if p_info.phone:
                patient.phone = p_info.phone[:30]

    if ext_map is None:
        db.add(
            ExternalIdentifierMapping(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                resource_type="Patient",
                internal_resource_id=patient.id,
                system_uri=p_info.identifier_system,
                external_value=p_info.external_id,
                assigner_endpoint_id=endpoint_id,
            )
        )

    await _record_fhir_version(
        db,
        organization_id=organization_id,
        resource_type="Patient",
        resource_id=patient.id,
        content_payload={
            "id": patient.id,
            "mrn": patient.mrn,
            "first_name": patient.first_name,
            "last_name": patient.last_name,
            "date_of_birth": patient.date_of_birth,
            "gender": patient.gender,
        },
        user_id=actor_user_id,
    )
    return patient


async def _upsert_encounter_from_adt(
    db: AsyncSession,
    *,
    organization_id: str,
    patient: Patient,
    parsed: Hl7Message,
    actor_user_id: str,
    endpoint_id: Optional[str],
) -> Encounter:
    visit = parsed.visit
    visit_num = visit.visit_number if visit else None
    encounter: Optional[Encounter] = None
    enc_map: Optional[ExternalIdentifierMapping] = None

    if visit_num:
        enc_map = (
            await db.execute(
                select(ExternalIdentifierMapping).where(
                    ExternalIdentifierMapping.organization_id == organization_id,
                    ExternalIdentifierMapping.resource_type == "Encounter",
                    ExternalIdentifierMapping.system_uri == "urn:medivora:hl7:pv1-19",
                    ExternalIdentifierMapping.external_value == visit_num,
                )
            )
        ).scalars().first()
        if enc_map is not None:
            encounter = (
                await db.execute(
                    select(Encounter).where(
                        Encounter.id == enc_map.internal_resource_id,
                        Encounter.organization_id == organization_id,
                    )
                )
            ).scalars().first()

    if encounter is None and parsed.message_type in {"ADT^A02", "ADT^A03", "ADT^A08"}:
        encounter = (
            await db.execute(
                select(Encounter)
                .where(
                    Encounter.organization_id == organization_id,
                    Encounter.patient_id == patient.id,
                    Encounter.status == "IN_PROGRESS",
                )
                .order_by(desc(Encounter.started_at))
                .limit(1)
            )
        ).scalars().first()

    doctor_id = await _resolve_clinician_actor_id(db, organization_id, actor_user_id)
    now_ts = datetime.now(timezone.utc)
    enc_type = (
        visit.patient_class
        if visit and visit.patient_class
        else ("INPATIENT" if parsed.message_type == "ADT^A01" else "OUTPATIENT")
    )
    loc_note = f"HL7 {parsed.message_type}"
    if visit and visit.assigned_location:
        loc_note = f"{loc_note} ({visit.assigned_location})"

    if encounter is None:
        started = (visit.admit_datetime if visit and visit.admit_datetime else parsed.message_datetime) or now_ts
        is_discharge = parsed.message_type == "ADT^A03"
        ended = (visit.discharge_datetime if visit and visit.discharge_datetime else now_ts) if is_discharge else None
        encounter = Encounter(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient.id,
            doctor_id=doctor_id,
            encounter_type=enc_type,
            status="COMPLETED" if is_discharge else "IN_PROGRESS",
            chief_complaint=loc_note,
            started_at=started,
            ended_at=ended,
        )
        db.add(encounter)
        await db.flush()
    else:
        if parsed.message_type == "ADT^A03":
            encounter.status = "COMPLETED"
            encounter.ended_at = (visit.discharge_datetime if visit and visit.discharge_datetime else now_ts)
        elif parsed.message_type in {"ADT^A01", "ADT^A04"}:
            encounter.status = "IN_PROGRESS"
            encounter.encounter_type = enc_type
        if visit and visit.assigned_location:
            encounter.chief_complaint = loc_note

    if visit_num and enc_map is None:
        db.add(
            ExternalIdentifierMapping(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                resource_type="Encounter",
                internal_resource_id=encounter.id,
                system_uri="urn:medivora:hl7:pv1-19",
                external_value=visit_num,
                assigner_endpoint_id=endpoint_id,
            )
        )

    await _record_fhir_version(
        db,
        organization_id=organization_id,
        resource_type="Encounter",
        resource_id=encounter.id,
        content_payload={
            "id": encounter.id,
            "patient_id": encounter.patient_id,
            "encounter_type": encounter.encounter_type,
            "status": encounter.status,
            "started_at": encounter.started_at.isoformat() if encounter.started_at else None,
            "ended_at": encounter.ended_at.isoformat() if encounter.ended_at else None,
        },
        user_id=actor_user_id,
    )
    return encounter


async def _ingest_oru_from_hl7(
    db: AsyncSession,
    *,
    organization_id: str,
    patient: Patient,
    parsed: Hl7Message,
    actor_user_id: str,
) -> List[Dict[str, str]]:
    encounter = (
        await db.execute(
            select(Encounter)
            .where(
                Encounter.organization_id == organization_id,
                Encounter.patient_id == patient.id,
            )
            .order_by(desc(Encounter.started_at))
            .limit(1)
        )
    ).scalars().first()

    doctor_id = await _resolve_clinician_actor_id(db, organization_id, actor_user_id)
    now_ts = datetime.now(timezone.utc)
    refs: List[Dict[str, str]] = []

    if encounter is None:
        encounter = Encounter(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            patient_id=patient.id,
            doctor_id=doctor_id,
            encounter_type="OUTPATIENT",
            status="COMPLETED",
            chief_complaint="HL7 ORU^R01 Diagnostic Result Encounter",
            started_at=parsed.message_datetime or now_ts,
            ended_at=now_ts,
        )
        db.add(encounter)
        await db.flush()
        refs.append({"resource_type": "Encounter", "id": encounter.id})

    primary_order = parsed.orders[0] if parsed.orders else None
    collected_at = (primary_order.observation_datetime if primary_order else None) or parsed.message_datetime or now_ts
    order = LabOrder(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        encounter_id=encounter.id,
        patient_id=patient.id,
        ordered_by=doctor_id,
        status="COMPLETED",
        specimen_type="Venous Blood",
        priority="ROUTINE",
        collected_at=collected_at,
        order_date=collected_at,
    )
    db.add(order)
    await db.flush()
    refs.append({"resource_type": "LabOrder", "id": order.id})

    for obs in parsed.observations:
        mapped = _try_map_clinical_code(
            source_system=obs.coding_system or "HL7_OBX",
            source_code=obs.code,
            source_display=obs.text,
            target_system="LOINC",
        )
        if mapped and mapped.get("target_code"):
            db.add(
                TerminologyMappingRecord(
                    id=str(uuid.uuid4()),
                    organization_id=organization_id,
                    source_system=obs.coding_system or "HL7_OBX",
                    source_code=obs.code,
                    source_display=obs.text[:255],
                    target_system=str(mapped.get("target_system") or "LOINC"),
                    target_code=str(mapped.get("target_code")),
                    target_display=str(mapped.get("target_display") or obs.text)[:255],
                    mapping_status=str(mapped.get("mapping_status") or "MAPPED"),
                    provenance_source=str(mapped.get("provenance_source") or "MEDIVORA_LOCAL_CROSSWALK"),
                    license_notice=str(
                        mapped.get("license_notice") or "Non-commercial synthetic crosswalk; LOINC license required for prod."
                    )[:255],
                    confidence=float(mapped.get("confidence", 1.0)),
                    reviewed_by_user_id=actor_user_id,
                )
            )

        lab_result = LabResult(
            id=str(uuid.uuid4()),
            order_id=order.id,
            test_name=obs.text[:150],
            category="HL7_ORU",
            result_value=obs.value[:100],
            unit=obs.unit[:50] if obs.unit else None,
            ref_low=obs.ref_low,
            ref_high=obs.ref_high,
            is_abnormal=obs.is_abnormal,
            is_critical=obs.is_critical,
            verified_by=actor_user_id,
            verified_at=now_ts,
        )
        db.add(lab_result)
        await db.flush()
        refs.append({"resource_type": "LabResult", "id": lab_result.id})

    await _record_fhir_version(
        db,
        organization_id=organization_id,
        resource_type="DiagnosticReport",
        resource_id=order.id,
        content_payload={
            "order_id": order.id,
            "patient_id": patient.id,
            "observation_count": len(parsed.observations),
        },
        user_id=actor_user_id,
    )
    return refs


def _format_ingest_response(event: InteroperabilityMessageEvent, *, status_override: Optional[str] = None) -> Dict[str, Any]:
    return {
        "event_id": event.id,
        "message_type": event.message_type,
        "external_message_id": event.external_message_id,
        "ack_code": event.ack_code,
        "ack_payload": event.ack_payload or "",
        "status": status_override or event.status,
        "validation_errors": list(event.validation_errors or []),
        "mapped_resource_refs": list(event.mapped_resource_refs or []),
    }


async def _record_failure_event(
    db: AsyncSession,
    *,
    organization_id: str,
    actor_user_id: str,
    endpoint_id: Optional[str],
    parsed: Hl7Message,
    raw_message: str,
    payload_sha256: str,
    errors: List[str],
    ack_code: str,
    existing_event: Optional[InteroperabilityMessageEvent] = None,
) -> Dict[str, Any]:
    err_msg = "; ".join(errors)
    ack_payload = build_hl7_ack(parsed, ack_code=ack_code, error_message=err_msg)
    max_retries = int(existing_event.max_retries if existing_event else settings.HL7_MAX_RETRIES)

    if existing_event is not None:
        next_retry = int(existing_event.retry_count or 0) + 1
        new_status = "DEAD_LETTER" if next_retry >= max_retries else "FAILED"
        existing_event.endpoint_id = endpoint_id or existing_event.endpoint_id
        existing_event.message_type = parsed.message_type
        existing_event.payload_sha256 = payload_sha256
        existing_event.raw_payload = raw_message
        existing_event.ack_code = ack_code
        existing_event.ack_payload = ack_payload
        existing_event.status = new_status
        existing_event.retry_count = next_retry
        existing_event.validation_errors = list(errors)
        existing_event.error_message = err_msg
        existing_event.processed_at = datetime.now(timezone.utc)
        event_row = existing_event
    else:
        retry_count = 1
        new_status = "DEAD_LETTER" if retry_count >= max_retries else "FAILED"
        event_row = InteroperabilityMessageEvent(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            endpoint_id=endpoint_id,
            protocol="HL7_V2",
            message_type=parsed.message_type,
            external_message_id=parsed.message_control_id,
            payload_sha256=payload_sha256,
            raw_payload=raw_message,
            ack_code=ack_code,
            ack_payload=ack_payload,
            status=new_status,
            retry_count=retry_count,
            max_retries=max_retries,
            validation_errors=list(errors),
            mapped_resource_refs=[],
            error_message=err_msg,
            processed_at=datetime.now(timezone.utc),
        )
        db.add(event_row)
        await db.flush()

    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=actor_user_id,
        action=f"HL7_{event_row.status}",
        resource_type="interoperability_message_events",
        resource_id=event_row.id,
        details={
            "external_message_id": parsed.message_control_id,
            "message_type": parsed.message_type,
            "ack_code": ack_code,
            "retry_count": event_row.retry_count,
            "errors": errors,
        },
    )
    await db.commit()
    await db.refresh(event_row)
    return _format_ingest_response(event_row)


async def ingest_hl7_message(
    db: AsyncSession,
    *,
    organization_id: str,
    actor_user_id: str,
    raw_message: str,
    endpoint_id: Optional[str] = None,
    replayed_event: Optional[InteroperabilityMessageEvent] = None,
) -> Dict[str, Any]:
    """
    Validate, deduplicate, and ingest an HL7 v2 message into clinical tables.
    """
    payload_sha256 = hashlib.sha256(raw_message.encode("utf-8")).hexdigest()
    parsed = parse_hl7_message(raw_message)

    existing_same_id: Optional[InteroperabilityMessageEvent] = None
    if parsed.message_control_id:
        existing_same_id = (
            await db.execute(
                select(InteroperabilityMessageEvent).where(
                    InteroperabilityMessageEvent.organization_id == organization_id,
                    InteroperabilityMessageEvent.protocol == "HL7_V2",
                    InteroperabilityMessageEvent.external_message_id == parsed.message_control_id,
                )
            )
        ).scalars().first()

    if replayed_event is None and existing_same_id is not None:
        if existing_same_id.status in {"PROCESSED", "REPLAYED", "DUPLICATE_SKIPPED"}:
            record_audit_log(
                db,
                organization_id=organization_id,
                user_id=actor_user_id,
                action="HL7_DUPLICATE_SKIPPED",
                resource_type="interoperability_message_events",
                resource_id=existing_same_id.id,
                details={
                    "external_message_id": parsed.message_control_id,
                    "message_type": existing_same_id.message_type,
                },
            )
            await db.commit()
            ack_payload = build_hl7_ack(parsed, ack_code="AA")
            resp = _format_ingest_response(existing_same_id, status_override="DUPLICATE_SKIPPED")
            resp["ack_code"] = "AA"
            resp["ack_payload"] = ack_payload
            return resp

    target_event = replayed_event or existing_same_id

    errors = list(parsed.validation_errors)
    if endpoint_id:
        ep = (
            await db.execute(
                select(IntegrationEndpoint).where(
                    IntegrationEndpoint.id == endpoint_id,
                    IntegrationEndpoint.organization_id == organization_id,
                )
            )
        ).scalars().first()
        if ep is None:
            errors.append(f"Integration endpoint '{endpoint_id}' not found in organization.")

    if errors:
        ack_code = "AR" if (not parsed.message_control_id or parsed.message_type == "UNKNOWN") else "AE"
        return await _record_failure_event(
            db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            endpoint_id=endpoint_id,
            parsed=parsed,
            raw_message=raw_message,
            payload_sha256=payload_sha256,
            errors=errors,
            ack_code=ack_code,
            existing_event=target_event,
        )

    mapped_refs: List[Dict[str, str]] = []
    try:
        patient = await _upsert_patient_from_hl7(
            db,
            organization_id=organization_id,
            parsed=parsed,
            actor_user_id=actor_user_id,
            endpoint_id=endpoint_id,
        )
        mapped_refs.append({"resource_type": "Patient", "id": patient.id})

        if parsed.message_type.startswith("ADT^"):
            encounter = await _upsert_encounter_from_adt(
                db,
                organization_id=organization_id,
                patient=patient,
                parsed=parsed,
                actor_user_id=actor_user_id,
                endpoint_id=endpoint_id,
            )
            mapped_refs.append({"resource_type": "Encounter", "id": encounter.id})
            audit_action = "HL7_ADT_INGESTED"
        else:
            oru_refs = await _ingest_oru_from_hl7(
                db,
                organization_id=organization_id,
                patient=patient,
                parsed=parsed,
                actor_user_id=actor_user_id,
            )
            mapped_refs.extend(oru_refs)
            audit_action = "HL7_ORU_INGESTED"

        ack_payload = build_hl7_ack(parsed, ack_code="AA")
        now_ts = datetime.now(timezone.utc)
        final_status = "REPLAYED" if replayed_event is not None else "PROCESSED"

        can_insert_new = (
            target_event is None
            or (
                replayed_event is not None
                and parsed.message_control_id != replayed_event.external_message_id
                and existing_same_id is None
            )
        )
        if can_insert_new:
            event_row = InteroperabilityMessageEvent(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                endpoint_id=endpoint_id or (replayed_event.endpoint_id if replayed_event else None),
                protocol="HL7_V2",
                message_type=parsed.message_type,
                external_message_id=parsed.message_control_id,
                payload_sha256=payload_sha256,
                raw_payload=raw_message,
                ack_code="AA",
                ack_payload=ack_payload,
                status=final_status,
                retry_count=0,
                max_retries=int(settings.HL7_MAX_RETRIES),
                validation_errors=[],
                mapped_resource_refs=mapped_refs,
                error_message=None,
                replayed_from_event_id=replayed_event.id if replayed_event else None,
                processed_at=now_ts,
            )
            db.add(event_row)
            await db.flush()
        else:
            assert target_event is not None
            target_event.endpoint_id = endpoint_id or target_event.endpoint_id
            target_event.message_type = parsed.message_type
            target_event.external_message_id = parsed.message_control_id
            target_event.payload_sha256 = payload_sha256
            target_event.raw_payload = raw_message
            target_event.ack_code = "AA"
            target_event.ack_payload = ack_payload
            target_event.status = final_status
            target_event.validation_errors = []
            target_event.mapped_resource_refs = mapped_refs
            target_event.error_message = None
            if replayed_event is not None:
                target_event.replayed_from_event_id = replayed_event.id
            target_event.processed_at = now_ts
            event_row = target_event

        record_audit_log(
            db,
            organization_id=organization_id,
            user_id=actor_user_id,
            action=audit_action,
            resource_type="interoperability_message_events",
            resource_id=event_row.id,
            details={
                "external_message_id": parsed.message_control_id,
                "message_type": parsed.message_type,
                "mapped_resource_refs": mapped_refs,
                "replayed_from_event_id": replayed_event.id if replayed_event else None,
            },
        )
        await db.commit()
        await db.refresh(event_row)
        return _format_ingest_response(event_row)
    except Exception as exc:
        logger.exception("HL7 clinical ingestion failed for MSH-10=%s: %s", parsed.message_control_id, exc)
        await db.rollback()
        return await _record_failure_event(
            db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            endpoint_id=endpoint_id,
            parsed=parsed,
            raw_message=raw_message,
            payload_sha256=payload_sha256,
            errors=[f"Clinical ingestion error: {exc}"],
            ack_code="AE",
            existing_event=target_event,
        )


async def replay_message_event(
    db: AsyncSession,
    *,
    organization_id: str,
    event_id: str,
    actor_user_id: str,
    raw_payload_override: Optional[str] = None,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Replay a stored HL7 v2 event (optionally with corrected payload) with full audit trail."""
    existing = (
        await db.execute(
            select(InteroperabilityMessageEvent).where(
                InteroperabilityMessageEvent.id == event_id,
                InteroperabilityMessageEvent.organization_id == organization_id,
            )
        )
    ).scalars().first()
    if existing is None:
        raise LookupError(f"Interoperability message event '{event_id}' not found in organization.")
    if existing.protocol != "HL7_V2":
        raise ValueError(f"Replay is currently supported only for HL7_V2 events (got '{existing.protocol}').")

    payload_to_run = raw_payload_override if (raw_payload_override and raw_payload_override.strip()) else existing.raw_payload
    result = await ingest_hl7_message(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        raw_message=payload_to_run,
        endpoint_id=existing.endpoint_id,
        replayed_event=existing,
    )
    record_audit_log(
        db,
        organization_id=organization_id,
        user_id=actor_user_id,
        action="HL7_EVENT_REPLAYED",
        resource_type="interoperability_message_events",
        resource_id=result["event_id"],
        details={
            "source_event_id": existing.id,
            "reason": reason or "Authorized operator replay",
            "override_used": bool(raw_payload_override and raw_payload_override.strip()),
            "outcome_status": result["status"],
        },
    )
    await db.commit()
    return {
        **result,
        "replayed_from_event_id": existing.id,
        "reason": reason,
    }
