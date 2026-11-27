"""
FHIR R4 Persistence, Search, Versioning (ETag/_history), and Batch/Transaction Bundle Service (Phase 6E).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
import uuid

from fastapi import HTTPException
from sqlalchemy import desc, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from app.api.deps import CLINICAL_STAFF_ROLES, verify_patient_access
from app.core.access_helpers import get_caregiver_delegated_patient_ids
from app.core.utils import record_audit_log
from app.interoperability.auth.smart import has_smart_scope
from app.interoperability.fhir.mappers import (
    PRACTITIONER_ROLES,
    SUPPORTED_RESOURCE_TYPES,
    WRITABLE_POST_RESOURCE_TYPES,
    WRITABLE_PUT_RESOURCE_TYPES,
    map_allergy_to_fhir,
    map_appointment_to_fhir,
    map_audit_to_fhir_audit_event,
    map_audit_to_fhir_provenance,
    map_condition_to_fhir,
    map_consent_to_fhir,
    map_encounter_to_fhir,
    map_evidence_to_fhir_provenance,
    map_instruction_to_fhir_care_plan,
    map_lab_order_to_fhir_diagnostic_report,
    map_lab_result_to_fhir_observation,
    map_organization_to_fhir,
    map_patient_to_fhir,
    map_practitioner_to_fhir,
    map_prescription_to_fhir_medication_request,
    map_surgical_case_to_fhir_procedure,
    map_vital_to_fhir_observation,
)
from app.models.all_models import (
    Allergy,
    Appointment,
    AuditLog,
    Condition,
    Encounter,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    PatientConsentRecord,
    Prescription,
    SurgicalCase,
    User,
    VitalSign,
)
from app.models.care_companion_models import PatientInstruction, PatientInstructionItem
from app.models.governance_models import ClinicalFollowupEvidenceRecord
from app.models.interoperability_models import (
    ExternalIdentifierMapping,
    FhirResourceVersion,
    InteroperabilityMessageEvent,
)


class FhirOperationError(Exception):
    """Structured FHIR R4 error mapped directly to OperationOutcome + HTTP status."""

    def __init__(
        self,
        status_code: int,
        issue_code: str,
        diagnostics: str,
        severity: str = "error",
        expression: Optional[List[str]] = None,
    ) -> None:
        super().__init__(diagnostics)
        self.status_code = status_code
        self.issue_code = issue_code
        self.diagnostics = diagnostics
        self.severity = severity
        self.expression = expression


def _parse_iso_datetime(raw: Optional[str], field_name: str) -> Optional[datetime]:
    if not raw:
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise FhirOperationError(422, "value", f"Invalid ISO datetime for '{field_name}': {raw}") from exc
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def parse_if_match_version(if_match: Optional[str]) -> Optional[int]:
    if not if_match:
        return None
    cleaned = if_match.strip()
    if cleaned == "*":
        return None
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip()
    cleaned = cleaned.strip('"').strip("'")
    if not cleaned.isdigit():
        raise FhirOperationError(400, "invalid", f"Malformed If-Match ETag header: {if_match}")
    return int(cleaned)


def _extract_ref_id(
    ref: Optional[str],
    expected_type: str,
    uuid_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    if not ref:
        return None
    raw = str(ref).strip()
    if uuid_map and raw in uuid_map:
        raw = uuid_map[raw]
    if "/" in raw:
        rtype, rid = raw.rsplit("/", 1)
        if rtype.split("/")[-1] != expected_type:
            raise FhirOperationError(
                422,
                "value",
                f"Expected reference to '{expected_type}', got '{raw}'.",
            )
        return rid
    return raw


def _rewrite_local_uuid_refs(obj: Any, uuid_map: Dict[str, str]) -> Any:
    if not uuid_map:
        return obj
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            if k == "reference" and isinstance(v, str) and v in uuid_map:
                out[k] = uuid_map[v]
            else:
                out[k] = _rewrite_local_uuid_refs(v, uuid_map)
        return out
    if isinstance(obj, list):
        return [_rewrite_local_uuid_refs(item, uuid_map) for item in obj]
    return obj


async def _get_latest_version_info(
    db: AsyncSession,
    organization_id: str,
    resource_type: str,
    resource_id: str,
) -> Tuple[int, Optional[datetime]]:
    res = await db.execute(
        select(FhirResourceVersion)
        .where(
            FhirResourceVersion.organization_id == organization_id,
            FhirResourceVersion.resource_type == resource_type,
            FhirResourceVersion.resource_id == resource_id,
        )
        .order_by(desc(FhirResourceVersion.version_id))
        .limit(1)
    )
    row = res.scalars().first()
    if row is None:
        return 1, None
    return int(row.version_id), row.recorded_at


async def _record_version(
    db: AsyncSession,
    organization_id: str,
    resource_type: str,
    resource_id: str,
    resource_payload: Dict[str, Any],
    user_id: Optional[str],
    change_source: str = "API",
    expected_version: Optional[int] = None,
    is_create: bool = False,
) -> int:
    current_ver, _ = await _get_latest_version_info(db, organization_id, resource_type, resource_id)
    if expected_version is not None and expected_version != current_ver:
        raise FhirOperationError(
            412,
            "conflict",
            f"Precondition Failed: expected versionId '{expected_version}', current versionId is '{current_ver}'.",
        )

    latest_exists = (
        await db.execute(
            select(FhirResourceVersion.id).where(
                FhirResourceVersion.organization_id == organization_id,
                FhirResourceVersion.resource_type == resource_type,
                FhirResourceVersion.resource_id == resource_id,
            ).limit(1)
        )
    ).scalars().first()

    next_ver = 1 if (is_create and latest_exists is None) else (current_ver + 1 if not is_create else current_ver + 1)
    resource_payload.setdefault("meta", {})["versionId"] = str(next_ver)
    digest = hashlib.sha256(
        json.dumps(resource_payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()

    db.add(
        FhirResourceVersion(
            id=str(uuid.uuid4()),
            organization_id=organization_id,
            resource_type=resource_type,
            resource_id=resource_id,
            version_id=next_ver,
            content_sha256=digest,
            updated_by_user_id=user_id,
            change_source=change_source,
        )
    )
    return next_ver


async def _enforce_patient_access_and_consent(
    db: AsyncSession,
    principal: Any,
    patient_id: str,
    *,
    required_permission: str = "VIEW_TIMELINE",
    allow_caregiver: bool = True,
    resource_type: str = "",
) -> Patient:
    if principal.patient_id and principal.patient_id != patient_id:
        raise FhirOperationError(
            403,
            "forbidden",
            "SMART token patient launch context restricts access to another patient.",
        )
    try:
        patient = await verify_patient_access(
            patient_id,
            principal.user,
            db,
            required_permission=required_permission,
            allow_caregiver=allow_caregiver,
        )
    except HTTPException as exc:
        code = "not-found" if exc.status_code == 404 else "forbidden"
        raise FhirOperationError(exc.status_code, code, str(exc.detail)) from exc

    # External SMART OAuth/OIDC client reads respect explicit DATA_SHARING_PASSPORT revocations (except Consent resource itself)
    if principal.auth_method == "SMART_OIDC" and resource_type != "Consent":
        consent_res = await db.execute(
            select(PatientConsentRecord)
            .where(
                PatientConsentRecord.organization_id == principal.organization_id,
                PatientConsentRecord.patient_id == patient.id,
                PatientConsentRecord.consent_type == "DATA_SHARING_PASSPORT",
            )
            .order_by(desc(PatientConsentRecord.effective_seq))
            .limit(1)
        )
        latest = consent_res.scalars().first()
        if latest and (latest.event_action != "GRANT" or not latest.granted or latest.revoked_at is not None):
            raise FhirOperationError(
                403,
                "forbidden",
                "Patient has revoked external data sharing consent (DATA_SHARING_PASSPORT).",
            )
    return patient


async def _resolve_allowed_patient_ids(
    db: AsyncSession,
    principal: Any,
    requested_patient_param: Optional[str],
    resource_type: str,
) -> Optional[List[str]]:
    """
    Determine patient ID filter for search endpoints.
    Returns None when clinical staff searches across the whole tenant without ?patient=.
    """
    if requested_patient_param:
        pid = _extract_ref_id(requested_patient_param, "Patient")
        if not pid:
            raise FhirOperationError(400, "invalid", "Invalid 'patient' search parameter.")
        await _enforce_patient_access_and_consent(db, principal, pid, resource_type=resource_type)
        return [pid]

    if principal.patient_id:
        await _enforce_patient_access_and_consent(db, principal, principal.patient_id, resource_type=resource_type)
        return [principal.patient_id]

    if principal.user.role == "PATIENT":
        if principal.user.patient:
            await _enforce_patient_access_and_consent(db, principal, principal.user.patient.id, resource_type=resource_type)
            return [principal.user.patient.id]
        return []

    if principal.user.role == "CAREGIVER":
        return await get_caregiver_delegated_patient_ids(db, principal.user, required_permission="VIEW_TIMELINE")

    if principal.user.role not in CLINICAL_STAFF_ROLES:
        raise FhirOperationError(403, "forbidden", f"Role '{principal.user.role}' cannot search {resource_type}.")
    return None


def _validate_resource_type(resource_type: str) -> str:
    if resource_type not in SUPPORTED_RESOURCE_TYPES:
        raise FhirOperationError(
            404,
            "not-supported",
            f"FHIR resource type '{resource_type}' is not supported by this server.",
        )
    return resource_type


async def read_fhir_resource(
    db: AsyncSession,
    principal: Any,
    resource_type: str,
    resource_id: str,
) -> Tuple[Dict[str, Any], int]:
    """Read a single tenant-scoped FHIR R4 resource and return (resource_dict, version_id)."""
    _validate_resource_type(resource_type)
    org_id = principal.organization_id
    ver_id, ver_ts = await _get_latest_version_info(db, org_id, resource_type, resource_id)

    if resource_type == "Patient":
        pat = (
            await db.execute(select(Patient).where(Patient.id == resource_id, Patient.organization_id == org_id))
        ).scalars().first()
        if not pat:
            raise FhirOperationError(404, "not-found", f"Patient/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, pat.id, resource_type="Patient")
        exts = (
            await db.execute(
                select(ExternalIdentifierMapping).where(
                    ExternalIdentifierMapping.organization_id == org_id,
                    ExternalIdentifierMapping.resource_type == "Patient",
                    ExternalIdentifierMapping.internal_resource_id == pat.id,
                )
            )
        ).scalars().all()
        return map_patient_to_fhir(pat, version_id=ver_id, last_updated=ver_ts, external_identifiers=exts), ver_id

    if resource_type == "Practitioner":
        user = (
            await db.execute(
                select(User).where(
                    User.id == resource_id,
                    User.organization_id == org_id,
                    User.role.in_(PRACTITIONER_ROLES),
                )
            )
        ).scalars().first()
        if not user:
            raise FhirOperationError(404, "not-found", f"Practitioner/{resource_id} not found.")
        return map_practitioner_to_fhir(user, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Organization":
        if resource_id != org_id:
            raise FhirOperationError(404, "not-found", f"Organization/{resource_id} not found.")
        org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().first()
        if not org:
            raise FhirOperationError(404, "not-found", f"Organization/{resource_id} not found.")
        return map_organization_to_fhir(org, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Encounter":
        enc = (
            await db.execute(select(Encounter).where(Encounter.id == resource_id, Encounter.organization_id == org_id))
        ).scalars().first()
        if not enc:
            raise FhirOperationError(404, "not-found", f"Encounter/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, enc.patient_id, resource_type="Encounter")
        return map_encounter_to_fhir(enc, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Observation":
        if resource_id.startswith("lab-"):
            raw_id = resource_id[4:]
            row = (
                await db.execute(
                    select(LabResult, LabOrder)
                    .join(LabOrder, LabResult.order_id == LabOrder.id)
                    .where(LabResult.id == raw_id, LabOrder.organization_id == org_id)
                )
            ).first()
            if not row:
                raise FhirOperationError(404, "not-found", f"Observation/{resource_id} not found.")
            lab_res, lab_ord = row
            await _enforce_patient_access_and_consent(db, principal, lab_ord.patient_id, resource_type="Observation")
            return map_lab_result_to_fhir_observation(lab_res, lab_ord, version_id=ver_id, last_updated=ver_ts), ver_id

        raw_vital_id = resource_id[6:] if resource_id.startswith("vital-") else resource_id
        v_row = (
            await db.execute(
                select(VitalSign)
                .join(Patient, VitalSign.patient_id == Patient.id)
                .where(VitalSign.id == raw_vital_id, Patient.organization_id == org_id)
            )
        ).scalars().first()
        if not v_row:
            raise FhirOperationError(404, "not-found", f"Observation/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, v_row.patient_id, resource_type="Observation")
        return map_vital_to_fhir_observation(v_row, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Condition":
        cond = (
            await db.execute(
                select(Condition)
                .join(Patient, Condition.patient_id == Patient.id)
                .where(Condition.id == resource_id, Patient.organization_id == org_id)
            )
        ).scalars().first()
        if not cond:
            raise FhirOperationError(404, "not-found", f"Condition/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, cond.patient_id, resource_type="Condition")
        return map_condition_to_fhir(cond, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "DiagnosticReport":
        order = (
            await db.execute(
                select(LabOrder)
                .options(selectinload(LabOrder.results))
                .where(LabOrder.id == resource_id, LabOrder.organization_id == org_id)
            )
        ).scalars().first()
        if not order:
            raise FhirOperationError(404, "not-found", f"DiagnosticReport/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, order.patient_id, resource_type="DiagnosticReport")
        return map_lab_order_to_fhir_diagnostic_report(order, order.results, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "MedicationRequest":
        rx = (
            await db.execute(
                select(Prescription)
                .options(selectinload(Prescription.items))
                .join(Patient, Prescription.patient_id == Patient.id)
                .where(Prescription.id == resource_id, Patient.organization_id == org_id)
            )
        ).scalars().first()
        if not rx:
            raise FhirOperationError(404, "not-found", f"MedicationRequest/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, rx.patient_id, resource_type="MedicationRequest")
        return map_prescription_to_fhir_medication_request(rx, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "AllergyIntolerance":
        alg = (
            await db.execute(
                select(Allergy)
                .join(Patient, Allergy.patient_id == Patient.id)
                .where(Allergy.id == resource_id, Patient.organization_id == org_id)
            )
        ).scalars().first()
        if not alg:
            raise FhirOperationError(404, "not-found", f"AllergyIntolerance/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, alg.patient_id, resource_type="AllergyIntolerance")
        return map_allergy_to_fhir(alg, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Appointment":
        appt = (
            await db.execute(
                select(Appointment).where(Appointment.id == resource_id, Appointment.organization_id == org_id)
            )
        ).scalars().first()
        if not appt:
            raise FhirOperationError(404, "not-found", f"Appointment/{resource_id} not found.")
        await _enforce_patient_access_and_consent(
            db, principal, appt.patient_id, required_permission="APPOINTMENTS_ONLY", resource_type="Appointment"
        )
        return map_appointment_to_fhir(appt, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Procedure":
        sc = (
            await db.execute(
                select(SurgicalCase).where(SurgicalCase.id == resource_id, SurgicalCase.organization_id == org_id)
            )
        ).scalars().first()
        if not sc:
            raise FhirOperationError(404, "not-found", f"Procedure/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, sc.patient_id, resource_type="Procedure")
        return map_surgical_case_to_fhir_procedure(sc, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "CarePlan":
        instr = (
            await db.execute(
                select(PatientInstruction).where(
                    PatientInstruction.id == resource_id,
                    PatientInstruction.organization_id == org_id,
                )
            )
        ).scalars().first()
        if not instr:
            raise FhirOperationError(404, "not-found", f"CarePlan/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, instr.patient_id, resource_type="CarePlan")
        items = (
            await db.execute(
                select(PatientInstructionItem)
                .where(
                    PatientInstructionItem.organization_id == org_id,
                    PatientInstructionItem.patient_instruction_id == instr.id,
                )
                .order_by(PatientInstructionItem.display_order.asc())
            )
        ).scalars().all()
        return map_instruction_to_fhir_care_plan(instr, items, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Consent":
        rec = (
            await db.execute(
                select(PatientConsentRecord).where(
                    PatientConsentRecord.id == resource_id,
                    PatientConsentRecord.organization_id == org_id,
                )
            )
        ).scalars().first()
        if not rec:
            raise FhirOperationError(404, "not-found", f"Consent/{resource_id} not found.")
        await _enforce_patient_access_and_consent(db, principal, rec.patient_id, allow_caregiver=False, resource_type="Consent")
        return map_consent_to_fhir(rec, version_id=ver_id, last_updated=ver_ts), ver_id

    if resource_type == "Provenance":
        if resource_id.startswith("ev-"):
            ev_id = resource_id[3:]
            ev = (
                await db.execute(
                    select(ClinicalFollowupEvidenceRecord).where(
                        ClinicalFollowupEvidenceRecord.id == ev_id,
                        ClinicalFollowupEvidenceRecord.organization_id == org_id,
                    )
                )
            ).scalars().first()
            if not ev:
                raise FhirOperationError(404, "not-found", f"Provenance/{resource_id} not found.")
            await _enforce_patient_access_and_consent(db, principal, ev.patient_id, resource_type="Provenance")
            return map_evidence_to_fhir_provenance(ev, version_id=ver_id, last_updated=ver_ts), ver_id

        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Access to AuditLog Provenance requires clinical/admin role.")
        audit_id_str = resource_id[6:] if resource_id.startswith("audit-") else resource_id
        if not audit_id_str.isdigit():
            raise FhirOperationError(404, "not-found", f"Provenance/{resource_id} not found.")
        audit = (
            await db.execute(
                select(AuditLog).where(AuditLog.id == int(audit_id_str), AuditLog.organization_id == org_id)
            )
        ).scalars().first()
        if not audit:
            raise FhirOperationError(404, "not-found", f"Provenance/{resource_id} not found.")
        return map_audit_to_fhir_provenance(audit, version_id=ver_id, last_updated=ver_ts), ver_id

    # AuditEvent
    if principal.user.role not in CLINICAL_STAFF_ROLES:
        raise FhirOperationError(403, "forbidden", "AuditEvent access is restricted to clinical/admin staff.")
    if not resource_id.isdigit():
        raise FhirOperationError(404, "not-found", f"AuditEvent/{resource_id} not found.")
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.id == int(resource_id), AuditLog.organization_id == org_id))
    ).scalars().first()
    if not audit:
        raise FhirOperationError(404, "not-found", f"AuditEvent/{resource_id} not found.")
    return map_audit_to_fhir_audit_event(audit, version_id=ver_id, last_updated=ver_ts), ver_id


def _wrap_searchset_bundle(
    resources: List[Dict[str, Any]],
    total: int,
    base_url: str,
    resource_type: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": "searchset",
        "total": total,
        "link": [{"relation": "self", "url": f"{root}/api/v1/fhir/{resource_type}"}],
        "entry": [
            {
                "fullUrl": f"{root}/api/v1/fhir/{resource_type}/{res['id']}",
                "resource": res,
                "search": {"mode": "match"},
            }
            for res in resources
        ],
    }


async def search_fhir_resources(
    db: AsyncSession,
    principal: Any,
    resource_type: str,
    params: Dict[str, str],
    base_url: str,
    count: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    _validate_resource_type(resource_type)
    if count < 1 or count > 200 or offset < 0:
        raise FhirOperationError(400, "invalid", "_count must be 1..200 and _offset >= 0.")

    org_id = principal.organization_id
    resources: List[Dict[str, Any]] = []
    total = 0

    if resource_type == "Patient":
        allowed_pids = await _resolve_allowed_patient_ids(db, principal, params.get("_id"), "Patient")
        stmt = select(Patient).where(Patient.organization_id == org_id)
        if allowed_pids is not None:
            if not allowed_pids:
                return _wrap_searchset_bundle([], 0, base_url, resource_type)
            stmt = stmt.where(Patient.id.in_(allowed_pids))
        if params.get("identifier"):
            ident = params["identifier"].split("|")[-1].strip()
            ext_ids = (
                await db.execute(
                    select(ExternalIdentifierMapping.internal_resource_id).where(
                        ExternalIdentifierMapping.organization_id == org_id,
                        ExternalIdentifierMapping.resource_type == "Patient",
                        ExternalIdentifierMapping.external_value == ident,
                    )
                )
            ).scalars().all()
            stmt = stmt.where(or_(Patient.mrn == ident, Patient.id.in_(list(ext_ids) or ["__none__"])))
        if params.get("name"):
            term = f"%{params['name'].strip()}%"
            stmt = stmt.where(or_(Patient.first_name.ilike(term), Patient.last_name.ilike(term)))

        all_rows = (await db.execute(stmt.order_by(Patient.created_at.desc()))).scalars().all()
        total = len(all_rows)
        for pat in all_rows[offset : offset + count]:
            ver_id, ver_ts = await _get_latest_version_info(db, org_id, "Patient", pat.id)
            resources.append(map_patient_to_fhir(pat, version_id=ver_id, last_updated=ver_ts))
        return _wrap_searchset_bundle(resources, total, base_url, resource_type)

    if resource_type == "Practitioner":
        stmt = select(User).where(User.organization_id == org_id, User.role.in_(PRACTITIONER_ROLES))
        if params.get("name"):
            stmt = stmt.where(User.full_name.ilike(f"%{params['name'].strip()}%"))
        rows = (await db.execute(stmt.order_by(User.created_at.desc()))).scalars().all()
        total = len(rows)
        for u in rows[offset : offset + count]:
            resources.append(map_practitioner_to_fhir(u))
        return _wrap_searchset_bundle(resources, total, base_url, resource_type)

    if resource_type == "Organization":
        org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().first()
        rows = [map_organization_to_fhir(org)] if org else []
        return _wrap_searchset_bundle(rows[offset : offset + count], len(rows), base_url, resource_type)

    if resource_type == "AuditEvent":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "AuditEvent search is restricted to clinical/admin staff.")
        rows = (
            await db.execute(select(AuditLog).where(AuditLog.organization_id == org_id).order_by(desc(AuditLog.id)))
        ).scalars().all()
        total = len(rows)
        resources = [map_audit_to_fhir_audit_event(r) for r in rows[offset : offset + count]]
        return _wrap_searchset_bundle(resources, total, base_url, resource_type)

    # Patient-scoped clinical resources
    allowed_pids = await _resolve_allowed_patient_ids(db, principal, params.get("patient"), resource_type)
    if allowed_pids is not None and not allowed_pids:
        return _wrap_searchset_bundle([], 0, base_url, resource_type)

    if resource_type == "Encounter":
        stmt = select(Encounter).where(Encounter.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(Encounter.patient_id.in_(allowed_pids))
        if params.get("status"):
            rev_status = {"in-progress": "IN_PROGRESS", "finished": "COMPLETED", "cancelled": "CANCELLED"}
            target_st = rev_status.get(params["status"].lower(), params["status"].upper())
            stmt = stmt.where(Encounter.status == target_st)
        rows = (await db.execute(stmt.order_by(desc(Encounter.started_at)))).scalars().all()
        total = len(rows)
        for e in rows[offset : offset + count]:
            ver_id, ver_ts = await _get_latest_version_info(db, org_id, "Encounter", e.id)
            resources.append(map_encounter_to_fhir(e, version_id=ver_id, last_updated=ver_ts))
        return _wrap_searchset_bundle(resources, total, base_url, resource_type)

    if resource_type == "Observation":
        cat = (params.get("category") or "").strip().lower()
        obs_items: List[Dict[str, Any]] = []
        if cat in ("", "vital-signs"):
            v_stmt = (
                select(VitalSign)
                .join(Patient, VitalSign.patient_id == Patient.id)
                .where(Patient.organization_id == org_id)
            )
            if allowed_pids is not None:
                v_stmt = v_stmt.where(VitalSign.patient_id.in_(allowed_pids))
            for v in (await db.execute(v_stmt.order_by(desc(VitalSign.recorded_at)))).scalars().all():
                obs_items.append(map_vital_to_fhir_observation(v))
        if cat in ("", "laboratory"):
            l_stmt = (
                select(LabResult, LabOrder)
                .join(LabOrder, LabResult.order_id == LabOrder.id)
                .where(LabOrder.organization_id == org_id)
            )
            if allowed_pids is not None:
                l_stmt = l_stmt.where(LabOrder.patient_id.in_(allowed_pids))
            for lr, lo in (await db.execute(l_stmt.order_by(desc(LabOrder.order_date)))).all():
                obs_items.append(map_lab_result_to_fhir_observation(lr, lo))
        total = len(obs_items)
        return _wrap_searchset_bundle(obs_items[offset : offset + count], total, base_url, resource_type)

    if resource_type == "Condition":
        stmt = select(Condition).join(Patient, Condition.patient_id == Patient.id).where(Patient.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(Condition.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(Condition.recorded_at)))).scalars().all()
        return _wrap_searchset_bundle([map_condition_to_fhir(r) for r in rows[offset : offset + count]], len(rows), base_url, resource_type)

    if resource_type == "DiagnosticReport":
        stmt = select(LabOrder).options(selectinload(LabOrder.results)).where(LabOrder.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(LabOrder.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(LabOrder.order_date)))).scalars().all()
        return _wrap_searchset_bundle(
            [map_lab_order_to_fhir_diagnostic_report(o, o.results) for o in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    if resource_type == "MedicationRequest":
        stmt = (
            select(Prescription)
            .options(selectinload(Prescription.items))
            .join(Patient, Prescription.patient_id == Patient.id)
            .where(Patient.organization_id == org_id)
        )
        if allowed_pids is not None:
            stmt = stmt.where(Prescription.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(Prescription.signed_at)))).scalars().all()
        return _wrap_searchset_bundle(
            [map_prescription_to_fhir_medication_request(rx) for rx in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    if resource_type == "AllergyIntolerance":
        stmt = select(Allergy).join(Patient, Allergy.patient_id == Patient.id).where(Patient.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(Allergy.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt)).scalars().all()
        return _wrap_searchset_bundle(
            [map_allergy_to_fhir(a) for a in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    if resource_type == "Appointment":
        stmt = select(Appointment).where(Appointment.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(Appointment.patient_id.in_(allowed_pids))
        if params.get("status"):
            rev = {"booked": "SCHEDULED", "arrived": "ARRIVED", "checked-in": "IN_PROGRESS", "fulfilled": "COMPLETED", "cancelled": "CANCELLED"}
            stmt = stmt.where(Appointment.status == rev.get(params["status"].lower(), params["status"].upper()))
        rows = (await db.execute(stmt.order_by(desc(Appointment.scheduled_start)))).scalars().all()
        return _wrap_searchset_bundle(
            [map_appointment_to_fhir(a) for a in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    if resource_type == "Procedure":
        stmt = select(SurgicalCase).where(SurgicalCase.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(SurgicalCase.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(SurgicalCase.scheduled_start)))).scalars().all()
        return _wrap_searchset_bundle(
            [map_surgical_case_to_fhir_procedure(sc) for sc in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    if resource_type == "CarePlan":
        stmt = select(PatientInstruction).where(PatientInstruction.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(PatientInstruction.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(PatientInstruction.created_at)))).scalars().all()
        cp_list: List[Dict[str, Any]] = []
        for instr in rows[offset : offset + count]:
            items = (
                await db.execute(
                    select(PatientInstructionItem)
                    .where(
                        PatientInstructionItem.organization_id == org_id,
                        PatientInstructionItem.patient_instruction_id == instr.id,
                    )
                    .order_by(PatientInstructionItem.display_order.asc())
                )
            ).scalars().all()
            cp_list.append(map_instruction_to_fhir_care_plan(instr, items))
        return _wrap_searchset_bundle(cp_list, len(rows), base_url, resource_type)

    if resource_type == "Consent":
        stmt = select(PatientConsentRecord).where(PatientConsentRecord.organization_id == org_id)
        if allowed_pids is not None:
            stmt = stmt.where(PatientConsentRecord.patient_id.in_(allowed_pids))
        rows = (await db.execute(stmt.order_by(desc(PatientConsentRecord.effective_seq)))).scalars().all()
        return _wrap_searchset_bundle(
            [map_consent_to_fhir(c) for c in rows[offset : offset + count]],
            len(rows),
            base_url,
            resource_type,
        )

    # Provenance
    ev_stmt = select(ClinicalFollowupEvidenceRecord).where(ClinicalFollowupEvidenceRecord.organization_id == org_id)
    if allowed_pids is not None:
        ev_stmt = ev_stmt.where(ClinicalFollowupEvidenceRecord.patient_id.in_(allowed_pids))
    ev_rows = (await db.execute(ev_stmt.order_by(desc(ClinicalFollowupEvidenceRecord.ingested_at)))).scalars().all()
    prov_items = [map_evidence_to_fhir_provenance(ev) for ev in ev_rows]
    if allowed_pids is None and principal.user.role in CLINICAL_STAFF_ROLES:
        aud_rows = (
            await db.execute(select(AuditLog).where(AuditLog.organization_id == org_id).order_by(desc(AuditLog.id)).limit(50))
        ).scalars().all()
        prov_items.extend(map_audit_to_fhir_provenance(a) for a in aud_rows)
    return _wrap_searchset_bundle(prov_items[offset : offset + count], len(prov_items), base_url, resource_type)


async def read_fhir_resource_history(
    db: AsyncSession,
    principal: Any,
    resource_type: str,
    resource_id: str,
    base_url: str,
) -> Dict[str, Any]:
    current_res, current_ver = await read_fhir_resource(db, principal, resource_type, resource_id)
    org_id = principal.organization_id
    versions = (
        await db.execute(
            select(FhirResourceVersion)
            .where(
                FhirResourceVersion.organization_id == org_id,
                FhirResourceVersion.resource_type == resource_type,
                FhirResourceVersion.resource_id == resource_id,
            )
            .order_by(desc(FhirResourceVersion.version_id))
        )
    ).scalars().all()

    root = base_url.rstrip("/")
    entries: List[Dict[str, Any]] = []
    if versions:
        for v in versions:
            snapshot = json.loads(json.dumps(current_res))
            snapshot["meta"] = {
                "versionId": str(v.version_id),
                "lastUpdated": v.recorded_at.isoformat() if v.recorded_at else None,
            }
            entries.append({
                "fullUrl": f"{root}/api/v1/fhir/{resource_type}/{resource_id}/_history/{v.version_id}",
                "resource": snapshot,
                "request": {"method": "POST" if v.version_id == 1 else "PUT", "url": f"{resource_type}/{resource_id}"},
                "response": {"status": "201" if v.version_id == 1 else "200", "etag": f'W/"{v.version_id}"'},
            })
    else:
        entries.append({
            "fullUrl": f"{root}/api/v1/fhir/{resource_type}/{resource_id}/_history/{current_ver}",
            "resource": current_res,
            "request": {"method": "POST", "url": f"{resource_type}/{resource_id}"},
            "response": {"status": "201", "etag": f'W/"{current_ver}"'},
        })

    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": "history",
        "total": len(entries),
        "entry": entries,
    }


def _extract_vital_fields(payload: Dict[str, Any]) -> Dict[str, Optional[float]]:
    code_map = {
        "8480-6": "systolic_bp",
        "systolic_bp": "systolic_bp",
        "8462-4": "diastolic_bp",
        "diastolic_bp": "diastolic_bp",
        "8867-4": "heart_rate",
        "heart_rate": "heart_rate",
        "9279-1": "respiratory_rate",
        "respiratory_rate": "respiratory_rate",
        "8310-5": "temperature_c",
        "temperature_c": "temperature_c",
        "2708-6": "oxygen_saturation",
        "59408-5": "oxygen_saturation",
        "oxygen_saturation": "oxygen_saturation",
        "2339-0": "blood_glucose",
        "blood_glucose": "blood_glucose",
        "39156-5": "bmi",
        "bmi": "bmi",
    }
    extracted: Dict[str, Optional[float]] = {}

    def _consume_item(code_obj: Dict[str, Any], vq: Dict[str, Any]) -> None:
        if "value" not in vq or vq["value"] is None:
            return
        try:
            num = float(vq["value"])
        except (TypeError, ValueError) as exc:
            raise FhirOperationError(422, "value", f"Invalid numeric Observation value: {vq['value']}") from exc
        codings = code_obj.get("coding") or []
        candidates = [str(c.get("code", "")).strip().lower() for c in codings]
        text_val = str(code_obj.get("text") or "").strip().lower().replace(" ", "_")
        candidates.append(text_val)
        for key in candidates:
            if key in code_map:
                extracted[code_map[key]] = num
                return
        if "systolic" in text_val:
            extracted["systolic_bp"] = num
        elif "diastolic" in text_val:
            extracted["diastolic_bp"] = num
        elif "heart" in text_val or "pulse" in text_val:
            extracted["heart_rate"] = num
        elif "respir" in text_val:
            extracted["respiratory_rate"] = num
        elif "temp" in text_val:
            extracted["temperature_c"] = num
        elif "oxygen" in text_val or "spo2" in text_val:
            extracted["oxygen_saturation"] = num
        elif "glucose" in text_val:
            extracted["blood_glucose"] = num
        elif "bmi" in text_val or "mass_index" in text_val:
            extracted["bmi"] = num

    if payload.get("component"):
        for comp in payload["component"]:
            _consume_item(comp.get("code") or {}, comp.get("valueQuantity") or {})
    elif payload.get("valueQuantity"):
        _consume_item(payload.get("code") or {}, payload["valueQuantity"])

    if not extracted:
        raise FhirOperationError(
            422,
            "required",
            "Observation POST requires at least one recognized vital-sign valueQuantity (or component).",
        )
    return extracted


async def create_fhir_resource(
    db: AsyncSession,
    principal: Any,
    resource_type: str,
    payload: Dict[str, Any],
    uuid_map: Optional[Dict[str, str]] = None,
    change_source: str = "API",
) -> Tuple[Dict[str, Any], int]:
    _validate_resource_type(resource_type)
    if resource_type not in WRITABLE_POST_RESOURCE_TYPES:
        raise FhirOperationError(
            422,
            "not-supported",
            f"POST creation for '{resource_type}' is not supported; supported types: {sorted(WRITABLE_POST_RESOURCE_TYPES)}.",
        )
    if payload.get("resourceType") and payload["resourceType"] != resource_type:
        raise FhirOperationError(
            422,
            "invariant",
            f"Payload resourceType '{payload.get('resourceType')}' does not match endpoint '{resource_type}'.",
        )

    org_id = principal.organization_id
    actor_id = principal.user.id

    if resource_type == "Patient":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Creating Patient requires clinical/admin role.")
        names = payload.get("name") or []
        if not names or not isinstance(names, list):
            raise FhirOperationError(422, "required", "Patient.name is required.")
        first_name = " ".join(names[0].get("given") or []) or names[0].get("text") or "Unknown"
        last_name = names[0].get("family") or "Unknown"
        dob = str(payload.get("birthDate") or "").strip()
        if not dob or len(dob) < 10:
            raise FhirOperationError(422, "required", "Patient.birthDate (YYYY-MM-DD) is required.")
        gender_rev = {"male": "MALE", "female": "FEMALE", "other": "OTHER", "unknown": "OTHER"}
        gender = gender_rev.get(str(payload.get("gender") or "other").lower(), "OTHER")

        mrn: Optional[str] = None
        for ident in payload.get("identifier") or []:
            if ident.get("system") == "urn:medivora:mrn" or (ident.get("type", {}).get("text") == "MRN"):
                mrn = str(ident.get("value") or "").strip() or None
                break
        if not mrn:
            mrn = f"FHIR-{uuid.uuid4().hex[:10].upper()}"

        phone = next((t.get("value") for t in (payload.get("telecom") or []) if t.get("system") == "phone"), None)
        email = next((t.get("value") for t in (payload.get("telecom") or []) if t.get("system") == "email"), None)

        pat = Patient(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            mrn=mrn,
            first_name=first_name[:100],
            last_name=last_name[:100],
            date_of_birth=dob[:10],
            gender=gender,
            phone=phone,
            email=email,
        )
        db.add(pat)
        await db.flush()
        fhir_res = map_patient_to_fhir(pat, version_id=1, last_updated=pat.created_at)
        ver = await _record_version(db, org_id, "Patient", pat.id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_PATIENT", resource_type="Patient", resource_id=pat.id)
        return fhir_res, ver

    if resource_type == "Encounter":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Creating Encounter requires clinical/admin role.")
        pat_id = _extract_ref_id((payload.get("subject") or {}).get("reference"), "Patient", uuid_map)
        if not pat_id:
            raise FhirOperationError(422, "required", "Encounter.subject.reference is required.")
        await _enforce_patient_access_and_consent(db, principal, pat_id, resource_type="Encounter")

        doctor_id = actor_id
        for part in payload.get("participant") or []:
            doc_ref = _extract_ref_id((part.get("individual") or {}).get("reference"), "Practitioner", uuid_map)
            if doc_ref:
                doc_row = (
                    await db.execute(select(User).where(User.id == doc_ref, User.organization_id == org_id))
                ).scalars().first()
                if not doc_row:
                    raise FhirOperationError(404, "not-found", f"Practitioner/{doc_ref} not found in organization.")
                doctor_id = doc_ref
                break

        status_rev = {"in-progress": "IN_PROGRESS", "finished": "COMPLETED", "cancelled": "CANCELLED"}
        cls_code = str((payload.get("class") or {}).get("code") or "AMB").upper()
        cls_rev = {"IMP": "INPATIENT", "EMER": "EMERGENCY", "AMB": "OUTPATIENT"}
        period = payload.get("period") or {}
        started_at = _parse_iso_datetime(period.get("start"), "period.start") or datetime.now(timezone.utc)
        ended_at = _parse_iso_datetime(period.get("end"), "period.end")
        reasons = payload.get("reasonCode") or []
        complaint = reasons[0].get("text") if reasons and isinstance(reasons[0], dict) else None

        enc = Encounter(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            patient_id=pat_id,
            doctor_id=doctor_id,
            encounter_type=cls_rev.get(cls_code, cls_code),
            status=status_rev.get(str(payload.get("status") or "in-progress").lower(), "IN_PROGRESS"),
            chief_complaint=complaint,
            started_at=started_at,
            ended_at=ended_at,
        )
        db.add(enc)
        await db.flush()
        fhir_res = map_encounter_to_fhir(enc, version_id=1, last_updated=enc.started_at)
        ver = await _record_version(db, org_id, "Encounter", enc.id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_ENCOUNTER", resource_type="Encounter", resource_id=enc.id)
        return fhir_res, ver

    if resource_type == "Observation":
        pat_id = _extract_ref_id((payload.get("subject") or {}).get("reference"), "Patient", uuid_map)
        if not pat_id:
            raise FhirOperationError(422, "required", "Observation.subject.reference is required.")
        await _enforce_patient_access_and_consent(db, principal, pat_id, required_permission="FULL_CARE_DELEGATE", resource_type="Observation")
        enc_id = _extract_ref_id((payload.get("encounter") or {}).get("reference"), "Encounter", uuid_map)
        if enc_id:
            enc_row = (
                await db.execute(select(Encounter).where(Encounter.id == enc_id, Encounter.organization_id == org_id, Encounter.patient_id == pat_id))
            ).scalars().first()
            if not enc_row:
                raise FhirOperationError(404, "not-found", f"Encounter/{enc_id} not found for Patient/{pat_id}.")

        vitals = _extract_vital_fields(payload)
        eff_dt = _parse_iso_datetime(payload.get("effectiveDateTime"), "effectiveDateTime") or datetime.now(timezone.utc)

        def _opt_int(key: str) -> Optional[int]:
            v = vitals.get(key)
            return int(v) if v is not None else None

        vital_row = VitalSign(
            id=str(uuid.uuid4()),
            patient_id=pat_id,
            encounter_id=enc_id,
            systolic_bp=_opt_int("systolic_bp"),
            diastolic_bp=_opt_int("diastolic_bp"),
            heart_rate=_opt_int("heart_rate"),
            respiratory_rate=_opt_int("respiratory_rate"),
            temperature_c=vitals.get("temperature_c"),
            oxygen_saturation=vitals.get("oxygen_saturation"),
            blood_glucose=vitals.get("blood_glucose"),
            bmi=vitals.get("bmi"),
            recorded_at=eff_dt,
        )
        db.add(vital_row)
        await db.flush()
        fhir_id = f"vital-{vital_row.id}"
        fhir_res = map_vital_to_fhir_observation(vital_row, version_id=1, last_updated=vital_row.recorded_at)
        ver = await _record_version(db, org_id, "Observation", fhir_id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_OBSERVATION", resource_type="Observation", resource_id=fhir_id)
        return fhir_res, ver

    if resource_type == "Condition":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Creating Condition requires clinical/admin role.")
        pat_id = _extract_ref_id((payload.get("subject") or {}).get("reference"), "Patient", uuid_map)
        if not pat_id:
            raise FhirOperationError(422, "required", "Condition.subject.reference is required.")
        await _enforce_patient_access_and_consent(db, principal, pat_id, resource_type="Condition")
        enc_id = _extract_ref_id((payload.get("encounter") or {}).get("reference"), "Encounter", uuid_map)
        code_obj = payload.get("code") or {}
        codings = code_obj.get("coding") or []
        raw_code = codings[0].get("code") if codings and isinstance(codings[0], dict) else None
        desc_text = code_obj.get("text") or (codings[0].get("display") if codings else None)
        if not desc_text:
            raise FhirOperationError(422, "required", "Condition.code.text or coding.display is required.")

        clin_codings = (payload.get("clinicalStatus") or {}).get("coding") or []
        clin_raw = str(clin_codings[0].get("code") if clin_codings else "active").lower()
        clin_map = {"active": "ACTIVE", "resolved": "RESOLVED", "remission": "RESOLVED", "inactive": "RESOLVED"}

        cond = Condition(
            id=str(uuid.uuid4()),
            patient_id=pat_id,
            encounter_id=enc_id,
            code=str(raw_code)[:50] if raw_code else None,
            description=str(desc_text)[:255],
            clinical_status=clin_map.get(clin_raw, "ACTIVE"),
            onset_date=_parse_iso_datetime(payload.get("onsetDateTime"), "onsetDateTime") or datetime.now(timezone.utc),
            recorded_at=datetime.now(timezone.utc),
        )
        db.add(cond)
        await db.flush()
        fhir_res = map_condition_to_fhir(cond, version_id=1, last_updated=cond.recorded_at)
        ver = await _record_version(db, org_id, "Condition", cond.id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_CONDITION", resource_type="Condition", resource_id=cond.id)
        return fhir_res, ver

    if resource_type == "AllergyIntolerance":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Creating AllergyIntolerance requires clinical/admin role.")
        pat_id = _extract_ref_id((payload.get("patient") or {}).get("reference"), "Patient", uuid_map)
        if not pat_id:
            raise FhirOperationError(422, "required", "AllergyIntolerance.patient.reference is required.")
        await _enforce_patient_access_and_consent(db, principal, pat_id, resource_type="AllergyIntolerance")
        code_obj = payload.get("code") or {}
        codings = code_obj.get("coding") or []
        allergen = code_obj.get("text") or (codings[0].get("display") if codings else None)
        if not allergen:
            raise FhirOperationError(422, "required", "AllergyIntolerance.code.text or coding.display is required.")

        cats = payload.get("category") or ["medication"]
        cat_rev = {"medication": "DRUG", "food": "FOOD", "environment": "ENVIRONMENTAL"}
        crit_rev = {"high": "SEVERE", "low": "MODERATE", "unable-to-assess": "MODERATE"}
        reactions = payload.get("reaction") or []
        reaction_txt = None
        if reactions and isinstance(reactions[0], dict):
            mans = reactions[0].get("manifestation") or []
            if mans and isinstance(mans[0], dict):
                reaction_txt = mans[0].get("text")

        alg = Allergy(
            id=str(uuid.uuid4()),
            patient_id=pat_id,
            allergen=str(allergen)[:200],
            allergy_type=cat_rev.get(str(cats[0]).lower(), "DRUG"),
            severity=crit_rev.get(str(payload.get("criticality") or "low").lower(), "MODERATE"),
            reaction=reaction_txt,
        )
        db.add(alg)
        await db.flush()
        fhir_res = map_allergy_to_fhir(alg, version_id=1)
        ver = await _record_version(db, org_id, "AllergyIntolerance", alg.id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_ALLERGY", resource_type="AllergyIntolerance", resource_id=alg.id)
        return fhir_res, ver

    if resource_type == "Appointment":
        pat_id = None
        doc_id: Optional[str] = None
        for part in payload.get("participant") or []:
            ref = (part.get("actor") or {}).get("reference") or ""
            if ref.startswith("Patient/") or (uuid_map and ref in uuid_map and uuid_map[ref].startswith("Patient/")):
                pat_id = _extract_ref_id(ref, "Patient", uuid_map)
            elif ref.startswith("Practitioner/"):
                doc_id = _extract_ref_id(ref, "Practitioner", uuid_map)
        if not pat_id:
            raise FhirOperationError(422, "required", "Appointment.participant must include a Patient reference.")
        await _enforce_patient_access_and_consent(
            db, principal, pat_id, required_permission="APPOINTMENTS_ONLY", resource_type="Appointment"
        )
        if not doc_id:
            doc_row = (
                await db.execute(
                    select(User).where(User.organization_id == org_id, User.role.in_(PRACTITIONER_ROLES), User.is_active.is_(True))
                )
            ).scalars().first()
            if not doc_row:
                raise FhirOperationError(422, "required", "No active Practitioner available in organization.")
            doc_id = doc_row.id
        else:
            doc_row = (
                await db.execute(select(User).where(User.id == doc_id, User.organization_id == org_id))
            ).scalars().first()
            if not doc_row:
                raise FhirOperationError(404, "not-found", f"Practitioner/{doc_id} not found in organization.")

        start_dt = _parse_iso_datetime(payload.get("start"), "start")
        if start_dt is None:
            raise FhirOperationError(422, "required", "Appointment.start is required.")
        end_dt = _parse_iso_datetime(payload.get("end"), "end") or (start_dt + timedelta(minutes=30))
        status_rev = {"booked": "SCHEDULED", "arrived": "ARRIVED", "checked-in": "IN_PROGRESS", "fulfilled": "COMPLETED", "cancelled": "CANCELLED"}

        appt = Appointment(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            patient_id=pat_id,
            doctor_id=doc_id,
            scheduled_start=start_dt,
            scheduled_end=end_dt,
            status=status_rev.get(str(payload.get("status") or "booked").lower(), "SCHEDULED"),
            reason_for_visit=payload.get("description"),
        )
        db.add(appt)
        await db.flush()
        fhir_res = map_appointment_to_fhir(appt, version_id=1, last_updated=appt.created_at)
        ver = await _record_version(db, org_id, "Appointment", appt.id, fhir_res, actor_id, change_source=change_source, is_create=True)
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_APPOINTMENT", resource_type="Appointment", resource_id=appt.id)
        return fhir_res, ver

    # Consent
    pat_id = _extract_ref_id((payload.get("patient") or {}).get("reference"), "Patient", uuid_map)
    if not pat_id:
        raise FhirOperationError(422, "required", "Consent.patient.reference is required.")
    await _enforce_patient_access_and_consent(db, principal, pat_id, allow_caregiver=False, resource_type="Consent")

    cats = payload.get("category") or []
    consent_type = "DATA_SHARING_PASSPORT"
    if cats and isinstance(cats[0], dict):
        cods = cats[0].get("coding") or []
        if cods and isinstance(cods[0], dict) and cods[0].get("code"):
            consent_type = str(cods[0]["code"]).upper()[:50]

    prov_type = str((payload.get("provision") or {}).get("type") or "").lower()
    st_val = str(payload.get("status") or "active").lower()
    granted = (prov_type == "permit") if prov_type in {"permit", "deny"} else (st_val == "active")

    seq_res = await db.execute(
        select(func.coalesce(func.max(PatientConsentRecord.effective_seq), 0) + 1).where(
            PatientConsentRecord.organization_id == org_id,
            PatientConsentRecord.patient_id == pat_id,
            PatientConsentRecord.consent_type == consent_type,
        )
    )
    next_seq = int(seq_res.scalar_one())
    now = datetime.now(timezone.utc)
    rec = PatientConsentRecord(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=pat_id,
        consent_type=consent_type,
        granted=granted,
        granted_at=now,
        revoked_at=None if granted else now,
        effective_seq=next_seq,
        event_action="GRANT" if granted else "REVOKE",
        created_by_user_id=actor_id,
        notes="Recorded via FHIR R4 Consent endpoint",
    )
    db.add(rec)
    await db.flush()
    fhir_res = map_consent_to_fhir(rec, version_id=1, last_updated=rec.granted_at)
    ver = await _record_version(db, org_id, "Consent", rec.id, fhir_res, actor_id, change_source=change_source, is_create=True)
    record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_POST_CONSENT", resource_type="Consent", resource_id=rec.id)
    return fhir_res, ver


async def update_fhir_resource(
    db: AsyncSession,
    principal: Any,
    resource_type: str,
    resource_id: str,
    payload: Dict[str, Any],
    if_match: Optional[str] = None,
    change_source: str = "API",
) -> Tuple[Dict[str, Any], int]:
    _validate_resource_type(resource_type)
    if resource_type not in WRITABLE_PUT_RESOURCE_TYPES:
        raise FhirOperationError(
            422,
            "not-supported",
            f"PUT update for '{resource_type}' is not supported; supported types: {sorted(WRITABLE_PUT_RESOURCE_TYPES)}.",
        )
    if payload.get("resourceType") and payload["resourceType"] != resource_type:
        raise FhirOperationError(
            422,
            "invariant",
            f"Payload resourceType '{payload.get('resourceType')}' does not match '{resource_type}'.",
        )
    if payload.get("id") and str(payload["id"]) != resource_id:
        raise FhirOperationError(400, "invalid", "Payload id must match URL resource_id.")

    expected_ver = parse_if_match_version(if_match)
    org_id = principal.organization_id
    actor_id = principal.user.id

    if resource_type == "Patient":
        if principal.user.role not in CLINICAL_STAFF_ROLES:
            raise FhirOperationError(403, "forbidden", "Updating Patient requires clinical/admin role.")
        pat = (
            await db.execute(select(Patient).where(Patient.id == resource_id, Patient.organization_id == org_id))
        ).scalars().first()
        if not pat:
            raise FhirOperationError(404, "not-found", f"Patient/{resource_id} not found.")

        names = payload.get("name") or []
        if names and isinstance(names, list):
            if names[0].get("given"):
                pat.first_name = " ".join(names[0]["given"])[:100]
            if names[0].get("family"):
                pat.last_name = str(names[0]["family"])[:100]
        if payload.get("birthDate"):
            pat.date_of_birth = str(payload["birthDate"])[:10]
        if payload.get("gender"):
            gender_rev = {"male": "MALE", "female": "FEMALE", "other": "OTHER", "unknown": "OTHER"}
            pat.gender = gender_rev.get(str(payload["gender"]).lower(), pat.gender)
        for t in payload.get("telecom") or []:
            if t.get("system") == "phone" and t.get("value"):
                pat.phone = str(t["value"])[:30]
            elif t.get("system") == "email" and t.get("value"):
                pat.email = str(t["value"])[:255]

        await db.flush()
        fhir_res = map_patient_to_fhir(pat, version_id=1, last_updated=datetime.now(timezone.utc))
        ver = await _record_version(
            db, org_id, "Patient", pat.id, fhir_res, actor_id, change_source=change_source, expected_version=expected_ver, is_create=False
        )
        record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_PUT_PATIENT", resource_type="Patient", resource_id=pat.id)
        return fhir_res, ver

    # Encounter
    if principal.user.role not in CLINICAL_STAFF_ROLES:
        raise FhirOperationError(403, "forbidden", "Updating Encounter requires clinical/admin role.")
    enc = (
        await db.execute(select(Encounter).where(Encounter.id == resource_id, Encounter.organization_id == org_id))
    ).scalars().first()
    if not enc:
        raise FhirOperationError(404, "not-found", f"Encounter/{resource_id} not found.")

    if payload.get("status"):
        status_rev = {"in-progress": "IN_PROGRESS", "finished": "COMPLETED", "cancelled": "CANCELLED"}
        enc.status = status_rev.get(str(payload["status"]).lower(), enc.status)
    period = payload.get("period") or {}
    if period.get("end"):
        enc.ended_at = _parse_iso_datetime(period["end"], "period.end")
    reasons = payload.get("reasonCode") or []
    if reasons and isinstance(reasons[0], dict) and reasons[0].get("text"):
        enc.chief_complaint = str(reasons[0]["text"])

    await db.flush()
    fhir_res = map_encounter_to_fhir(enc, version_id=1, last_updated=datetime.now(timezone.utc))
    ver = await _record_version(
        db, org_id, "Encounter", enc.id, fhir_res, actor_id, change_source=change_source, expected_version=expected_ver, is_create=False
    )
    record_audit_log(db, organization_id=org_id, user_id=actor_id, action="FHIR_PUT_ENCOUNTER", resource_type="Encounter", resource_id=enc.id)
    return fhir_res, ver


async def process_fhir_bundle(
    db: AsyncSession,
    principal: Any,
    bundle_payload: Dict[str, Any],
    base_url: str,
) -> Dict[str, Any]:
    if bundle_payload.get("resourceType") != "Bundle":
        raise FhirOperationError(422, "invariant", "Bundle payload must declare resourceType='Bundle'.")
    bundle_type = str(bundle_payload.get("type") or "").lower()
    if bundle_type not in {"batch", "transaction"}:
        raise FhirOperationError(
            422,
            "value",
            f"Unsupported Bundle.type '{bundle_payload.get('type')}'. Supported: 'batch', 'transaction'.",
        )

    entries = bundle_payload.get("entry") or []
    if not isinstance(entries, list):
        raise FhirOperationError(422, "structure", "Bundle.entry must be a list.")

    root = base_url.rstrip("/")
    is_transaction = bundle_type == "transaction"
    response_entries: List[Dict[str, Any]] = []
    uuid_map: Dict[str, str] = {}

    async def _execute_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
        req = entry.get("request") or {}
        method = str(req.get("method") or "").upper()
        url_part = str(req.get("url") or "").strip().lstrip("/")
        if not method or not url_part:
            raise FhirOperationError(400, "required", "Bundle.entry.request.method and url are required.")

        path_only, _, query_str = url_part.partition("?")
        segments = [s for s in path_only.split("/") if s]
        if not segments:
            raise FhirOperationError(400, "invalid", f"Invalid Bundle entry request.url '{url_part}'.")
        rtype = segments[0]
        rid = segments[1] if len(segments) >= 2 else None
        req_action = "read" if method == "GET" else "write"
        if rtype in SUPPORTED_RESOURCE_TYPES and not has_smart_scope(principal.scopes, rtype, req_action):
            raise FhirOperationError(
                403,
                "forbidden",
                f"Insufficient SMART scope for {rtype}.{req_action} inside Bundle.",
            )

        if method == "GET":
            if rid:
                res_dict, ver = await read_fhir_resource(db, principal, rtype, rid)
                return {
                    "fullUrl": f"{root}/api/v1/fhir/{rtype}/{rid}",
                    "resource": res_dict,
                    "response": {"status": "200 OK", "etag": f'W/"{ver}"'},
                }
            q_params: Dict[str, str] = {}
            if query_str:
                for pair in query_str.split("&"):
                    if "=" in pair:
                        k, v = pair.split("=", 1)
                        q_params[k] = v
            search_bundle = await search_fhir_resources(db, principal, rtype, q_params, base_url)
            return {"resource": search_bundle, "response": {"status": "200 OK"}}

        raw_res = _rewrite_local_uuid_refs(entry.get("resource") or {}, uuid_map)
        if method == "POST":
            created, ver = await create_fhir_resource(
                db, principal, rtype, raw_res, uuid_map=uuid_map, change_source="BUNDLE"
            )
            full_url = entry.get("fullUrl")
            if full_url and str(full_url).startswith("urn:uuid:"):
                uuid_map[str(full_url)] = f"{rtype}/{created['id']}"
            return {
                "fullUrl": f"{root}/api/v1/fhir/{rtype}/{created['id']}",
                "resource": created,
                "response": {
                    "status": "201 Created",
                    "location": f"{rtype}/{created['id']}/_history/{ver}",
                    "etag": f'W/"{ver}"',
                },
            }

        if method == "PUT":
            if not rid:
                raise FhirOperationError(400, "invalid", f"PUT entry requires '{rtype}/{{id}}' in request.url.")
            updated, ver = await update_fhir_resource(
                db,
                principal,
                rtype,
                rid,
                raw_res,
                if_match=req.get("ifMatch"),
                change_source="BUNDLE",
            )
            return {
                "fullUrl": f"{root}/api/v1/fhir/{rtype}/{updated['id']}",
                "resource": updated,
                "response": {
                    "status": "200 OK",
                    "location": f"{rtype}/{updated['id']}/_history/{ver}",
                    "etag": f'W/"{ver}"',
                },
            }

        raise FhirOperationError(405, "not-supported", f"Unsupported Bundle entry HTTP method '{method}'.")

    if is_transaction:
        async with db.begin_nested():
            for entry in entries:
                response_entries.append(await _execute_entry(entry))
    else:
        for entry in entries:
            try:
                async with db.begin_nested():
                    response_entries.append(await _execute_entry(entry))
            except FhirOperationError as exc:
                response_entries.append({
                    "resource": {
                        "resourceType": "OperationOutcome",
                        "issue": [{"severity": exc.severity, "code": exc.issue_code, "diagnostics": exc.diagnostics}],
                    },
                    "response": {"status": str(exc.status_code)},
                })

    raw_bytes = json.dumps(bundle_payload, sort_keys=True, default=str).encode("utf-8")
    payload_sha = hashlib.sha256(raw_bytes).hexdigest()
    bundle_ident = (bundle_payload.get("identifier") or {}).get("value")
    db.add(
        InteroperabilityMessageEvent(
            id=str(uuid.uuid4()),
            organization_id=principal.organization_id,
            protocol="FHIR_BUNDLE",
            message_type=f"BUNDLE_{bundle_type.upper()}",
            external_message_id=str(bundle_ident) if bundle_ident else None,
            payload_sha256=payload_sha,
            raw_payload=raw_bytes.decode("utf-8")[:50000],
            ack_code="AA",
            status="PROCESSED",
            mapped_resource_refs=[e.get("response", {}).get("location") for e in response_entries if e.get("response", {}).get("location")],
            processed_at=datetime.now(timezone.utc),
        )
    )

    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": f"{bundle_type}-response",
        "entry": response_entries,
    }
