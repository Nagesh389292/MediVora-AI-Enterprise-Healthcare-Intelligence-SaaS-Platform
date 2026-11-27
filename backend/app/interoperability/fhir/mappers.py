"""
Authoritative FHIR R4 Resource Mappers (Phase 6E).

Projects strictly from persisted PostgreSQL ORM clinical & governance rows without
fabricating unsupported clinical observations, codes, or encounters.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.config import settings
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
from app.models.interoperability_models import ExternalIdentifierMapping

try:
    from app.interoperability.terminology.service import map_clinical_code
except ImportError:

    def map_clinical_code(
        source_system: str,
        source_code: Optional[str],
        source_display: Optional[str],
        target_system: str,
    ) -> Dict[str, Any]:
        return {
            "system": None,
            "code": None,
            "display": None,
            "mapping_status": "UNMAPPED",
            "original_code": source_code,
            "original_text": source_display,
        }


FHIR_MEDIA_TYPE = "application/fhir+json"
PRACTITIONER_ROLES = {"DOCTOR", "NURSE", "LAB_TECH", "PHARMACIST", "ADMIN"}

SUPPORTED_RESOURCE_TYPES: Tuple[str, ...] = (
    "Patient",
    "Practitioner",
    "Organization",
    "Encounter",
    "Observation",
    "Condition",
    "DiagnosticReport",
    "MedicationRequest",
    "AllergyIntolerance",
    "Appointment",
    "Procedure",
    "CarePlan",
    "Consent",
    "Provenance",
    "AuditEvent",
)

WRITABLE_POST_RESOURCE_TYPES = {
    "Patient",
    "Encounter",
    "Observation",
    "Condition",
    "AllergyIntolerance",
    "Appointment",
    "Consent",
}

WRITABLE_PUT_RESOURCE_TYPES = {"Patient", "Encounter"}


def _iso_dt(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    dt = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return dt.isoformat()


def _meta_block(version_id: int = 1, last_updated: Optional[datetime] = None) -> Dict[str, Any]:
    meta: Dict[str, Any] = {"versionId": str(version_id)}
    ts = _iso_dt(last_updated)
    if ts:
        meta["lastUpdated"] = ts
    return meta


def _codeable_concept_from_mapping(
    mapping: Dict[str, Any],
    fallback_system: Optional[str] = None,
    fallback_code: Optional[str] = None,
    fallback_text: Optional[str] = None,
) -> Dict[str, Any]:
    codings: List[Dict[str, str]] = []
    if mapping.get("mapping_status") == "MAPPED" and mapping.get("system") and mapping.get("code"):
        c: Dict[str, str] = {"system": str(mapping["system"]), "code": str(mapping["code"])}
        if mapping.get("display"):
            c["display"] = str(mapping["display"])
        codings.append(c)
    elif fallback_code:
        c = {"code": str(fallback_code)}
        if fallback_system:
            c["system"] = fallback_system
        if fallback_text:
            c["display"] = fallback_text
        codings.append(c)

    concept: Dict[str, Any] = {}
    if codings:
        concept["coding"] = codings
    text_val = fallback_text or mapping.get("original_text") or mapping.get("display")
    if text_val:
        concept["text"] = str(text_val)
    return concept


def build_operation_outcome(
    severity: str,
    code: str,
    diagnostics: str,
    expression: Optional[List[str]] = None,
) -> Dict[str, Any]:
    issue: Dict[str, Any] = {
        "severity": severity,
        "code": code,
        "diagnostics": diagnostics,
    }
    if expression:
        issue["expression"] = expression
    return {"resourceType": "OperationOutcome", "issue": [issue]}


def map_patient_to_fhir(
    patient: Patient,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
    external_identifiers: Optional[Sequence[ExternalIdentifierMapping]] = None,
) -> Dict[str, Any]:
    identifiers: List[Dict[str, Any]] = [
        {
            "use": "usual",
            "type": {"text": "MRN"},
            "system": "urn:medivora:mrn",
            "value": patient.mrn,
        }
    ]
    for ext in external_identifiers or ():
        identifiers.append({"system": ext.system_uri, "value": ext.external_value})

    gender_map = {"MALE": "male", "FEMALE": "female", "OTHER": "other"}
    fhir_gender = gender_map.get((patient.gender or "").upper(), "unknown")

    telecom: List[Dict[str, str]] = []
    if patient.phone:
        telecom.append({"system": "phone", "value": patient.phone})
    if patient.email:
        telecom.append({"system": "email", "value": patient.email})

    res: Dict[str, Any] = {
        "resourceType": "Patient",
        "id": patient.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or patient.created_at),
        "identifier": identifiers,
        "active": True,
        "name": [{"use": "official", "family": patient.last_name, "given": [patient.first_name]}],
        "gender": fhir_gender,
        "birthDate": patient.date_of_birth,
        "managingOrganization": {"reference": f"Organization/{patient.organization_id}"},
    }
    if telecom:
        res["telecom"] = telecom
    if patient.blood_group:
        res["extension"] = [
            {"url": "urn:medivora:extension:blood-group", "valueString": patient.blood_group}
        ]
    return res


def map_practitioner_to_fhir(
    user: User,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "resourceType": "Practitioner",
        "id": user.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or user.created_at),
        "active": bool(user.is_active),
        "name": [{"use": "official", "text": user.full_name}],
        "telecom": [{"system": "email", "value": user.email}],
        "qualification": [{"code": {"text": user.role}}],
    }


def map_organization_to_fhir(
    org: Organization,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    res: Dict[str, Any] = {
        "resourceType": "Organization",
        "id": org.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or org.created_at),
        "active": True,
        "name": org.name,
    }
    if org.license_number:
        res["identifier"] = [{"system": "urn:medivora:license", "value": org.license_number}]
    return res


def map_encounter_to_fhir(
    enc: Encounter,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "IN_PROGRESS": "in-progress",
        "COMPLETED": "finished",
        "CANCELLED": "cancelled",
    }
    cls_map = {
        "INPATIENT": ("IMP", "inpatient encounter"),
        "EMERGENCY": ("EMER", "emergency"),
        "OUTPATIENT": ("AMB", "ambulatory"),
        "AMBULATORY": ("AMB", "ambulatory"),
    }
    raw_type = (enc.encounter_type or "OUTPATIENT").upper()
    cls_code, cls_disp = cls_map.get(raw_type, (raw_type, raw_type.title()))

    period: Dict[str, str] = {}
    if enc.started_at:
        period["start"] = _iso_dt(enc.started_at) or ""
    if enc.ended_at:
        period["end"] = _iso_dt(enc.ended_at) or ""

    res: Dict[str, Any] = {
        "resourceType": "Encounter",
        "id": enc.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or enc.started_at),
        "status": status_map.get((enc.status or "").upper(), "unknown"),
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": cls_code,
            "display": cls_disp,
        },
        "subject": {"reference": f"Patient/{enc.patient_id}"},
        "serviceProvider": {"reference": f"Organization/{enc.organization_id}"},
    }
    if enc.doctor_id:
        res["participant"] = [{"individual": {"reference": f"Practitioner/{enc.doctor_id}"}}]
    if period:
        res["period"] = period
    if enc.chief_complaint:
        res["reasonCode"] = [{"text": enc.chief_complaint}]
    return res


_VITAL_COMPONENT_META: Tuple[Tuple[str, str, str, str], ...] = (
    ("systolic_bp", "Systolic Blood Pressure", "mmHg", "mm[Hg]"),
    ("diastolic_bp", "Diastolic Blood Pressure", "mmHg", "mm[Hg]"),
    ("heart_rate", "Heart rate", "/min", "/min"),
    ("respiratory_rate", "Respiratory rate", "/min", "/min"),
    ("temperature_c", "Body temperature", "Cel", "Cel"),
    ("oxygen_saturation", "Oxygen saturation", "%", "%"),
    ("blood_glucose", "Blood Glucose", "mg/dL", "mg/dL"),
    ("bmi", "Body Mass Index", "kg/m2", "kg/m2"),
)


def map_vital_to_fhir_observation(
    vital: VitalSign,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    panel_map = map_clinical_code("LOCAL_VITAL", "vital_signs_panel", "Vital signs panel", "LOINC")
    components: List[Dict[str, Any]] = []
    for attr, display, unit, ucum_code in _VITAL_COMPONENT_META:
        val = getattr(vital, attr, None)
        if val is None:
            continue
        comp_map = map_clinical_code("LOCAL_VITAL", attr, display, "LOINC")
        components.append({
            "code": _codeable_concept_from_mapping(comp_map, fallback_text=display),
            "valueQuantity": {
                "value": float(val),
                "unit": unit,
                "system": "http://unitsofmeasure.org",
                "code": ucum_code,
            },
        })

    res: Dict[str, Any] = {
        "resourceType": "Observation",
        "id": f"vital-{vital.id}",
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or vital.recorded_at),
        "status": "final",
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                        "code": "vital-signs",
                        "display": "Vital Signs",
                    }
                ]
            }
        ],
        "code": _codeable_concept_from_mapping(panel_map, fallback_text="Vital signs panel"),
        "subject": {"reference": f"Patient/{vital.patient_id}"},
    }
    if vital.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{vital.encounter_id}"}
    if vital.recorded_at:
        res["effectiveDateTime"] = _iso_dt(vital.recorded_at)
    if components:
        res["component"] = components
    return res


def map_lab_result_to_fhir_observation(
    result: LabResult,
    order: LabOrder,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    code_map = map_clinical_code("LOCAL_LAB", result.test_name, result.test_name, "LOINC")
    is_pending = (result.result_value or "").strip().upper() == "PENDING" and result.verified_at is None
    eff_ts = result.verified_at or order.collected_at or order.order_date

    res: Dict[str, Any] = {
        "resourceType": "Observation",
        "id": f"lab-{result.id}",
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or eff_ts),
        "status": "registered" if is_pending else "final",
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                        "code": "laboratory",
                        "display": "Laboratory",
                    }
                ]
            }
        ],
        "code": _codeable_concept_from_mapping(code_map, fallback_text=result.test_name),
        "subject": {"reference": f"Patient/{order.patient_id}"},
    }
    if order.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{order.encounter_id}"}
    if eff_ts:
        res["effectiveDateTime"] = _iso_dt(eff_ts)

    try:
        numeric_val = float(str(result.result_value).strip())
        vq: Dict[str, Any] = {"value": numeric_val}
        if result.unit:
            vq["unit"] = result.unit
        res["valueQuantity"] = vq
    except (TypeError, ValueError):
        res["valueString"] = str(result.result_value)

    if result.ref_low is not None or result.ref_high is not None:
        rr: Dict[str, Any] = {}
        if result.ref_low is not None:
            rr["low"] = {"value": float(result.ref_low), **({"unit": result.unit} if result.unit else {})}
        if result.ref_high is not None:
            rr["high"] = {"value": float(result.ref_high), **({"unit": result.unit} if result.unit else {})}
        res["referenceRange"] = [rr]

    if result.is_critical or result.is_abnormal:
        interp_code = "HH" if result.is_critical else "A"
        interp_disp = "Critical" if result.is_critical else "Abnormal"
        res["interpretation"] = [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
                        "code": interp_code,
                        "display": interp_disp,
                    }
                ]
            }
        ]
    return res


def map_condition_to_fhir(
    cond: Condition,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {"ACTIVE": "active", "CHRONIC": "active", "RESOLVED": "resolved"}
    clin_status = status_map.get((cond.clinical_status or "ACTIVE").upper(), "active")
    code_map = map_clinical_code("LOCAL_CONDITION", cond.code, cond.description, "ICD_10")

    res: Dict[str, Any] = {
        "resourceType": "Condition",
        "id": cond.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or cond.recorded_at),
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                    "code": clin_status,
                }
            ]
        },
        "verificationStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-ver-status",
                    "code": "confirmed",
                }
            ]
        },
        "code": _codeable_concept_from_mapping(
            code_map,
            fallback_system="urn:medivora:condition-code" if cond.code else None,
            fallback_code=cond.code,
            fallback_text=cond.description,
        ),
        "subject": {"reference": f"Patient/{cond.patient_id}"},
    }
    if cond.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{cond.encounter_id}"}
    if cond.onset_date:
        res["onsetDateTime"] = _iso_dt(cond.onset_date)
    if cond.recorded_at:
        res["recordedDate"] = _iso_dt(cond.recorded_at)
    return res


def map_lab_order_to_fhir_diagnostic_report(
    order: LabOrder,
    results: Sequence[LabResult],
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "ORDERED": "registered",
        "COLLECTED": "partial",
        "IN_ANALYSIS": "preliminary",
        "COMPLETED": "final",
        "CANCELLED": "cancelled",
    }
    eff_ts = order.collected_at or order.order_date
    panel_name = ", ".join(r.test_name for r in results) if results else f"Lab Order ({order.specimen_type or 'Specimen'})"
    panel_map = map_clinical_code("LOCAL_LAB", panel_name, panel_name, "LOINC")

    res: Dict[str, Any] = {
        "resourceType": "DiagnosticReport",
        "id": order.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or eff_ts),
        "status": status_map.get((order.status or "ORDERED").upper(), "registered"),
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
                        "code": "LAB",
                        "display": "Laboratory",
                    }
                ]
            }
        ],
        "code": _codeable_concept_from_mapping(panel_map, fallback_text=panel_name),
        "subject": {"reference": f"Patient/{order.patient_id}"},
        "result": [{"reference": f"Observation/lab-{r.id}", "display": r.test_name} for r in results],
    }
    if order.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{order.encounter_id}"}
    if eff_ts:
        res["effectiveDateTime"] = _iso_dt(eff_ts)
    if order.order_date:
        res["issued"] = _iso_dt(order.order_date)
    if order.ordered_by:
        res["performer"] = [{"reference": f"Practitioner/{order.ordered_by}"}]
    return res


def map_prescription_to_fhir_medication_request(
    rx: Prescription,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "ACTIVE": "active",
        "COMPLETED": "completed",
        "DISCONTINUED": "stopped",
    }
    items = list(rx.items or [])
    primary_name = items[0].medication_name if items else "Medication Prescription"
    med_map = map_clinical_code("LOCAL_MEDICATION", None, primary_name, "SNOMED_CT")

    dosages: List[Dict[str, Any]] = []
    for it in items:
        entry: Dict[str, Any] = {
            "text": f"{it.medication_name} {it.dosage} {it.frequency} ({it.duration_days} days)".strip(),
        }
        if it.special_instructions:
            entry["patientInstruction"] = it.special_instructions
        dosages.append(entry)

    res: Dict[str, Any] = {
        "resourceType": "MedicationRequest",
        "id": rx.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or rx.signed_at),
        "status": status_map.get((rx.status or "ACTIVE").upper(), "active"),
        "intent": "order",
        "medicationCodeableConcept": _codeable_concept_from_mapping(med_map, fallback_text=primary_name),
        "subject": {"reference": f"Patient/{rx.patient_id}"},
    }
    if rx.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{rx.encounter_id}"}
    if rx.doctor_id:
        res["requester"] = {"reference": f"Practitioner/{rx.doctor_id}"}
    if rx.signed_at:
        res["authoredOn"] = _iso_dt(rx.signed_at)
    if dosages:
        res["dosageInstruction"] = dosages
    return res


def map_allergy_to_fhir(
    allergy: Allergy,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    cat_map = {"DRUG": "medication", "FOOD": "food", "ENVIRONMENTAL": "environment"}
    crit_map = {"SEVERE": "high", "MODERATE": "low", "MILD": "low"}
    alg_map = map_clinical_code("LOCAL_ALLERGY", None, allergy.allergen, "SNOMED_CT")

    res: Dict[str, Any] = {
        "resourceType": "AllergyIntolerance",
        "id": allergy.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated),
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical",
                    "code": "active",
                }
            ]
        },
        "category": [cat_map.get((allergy.allergy_type or "DRUG").upper(), "medication")],
        "criticality": crit_map.get((allergy.severity or "MODERATE").upper(), "low"),
        "code": _codeable_concept_from_mapping(alg_map, fallback_text=allergy.allergen),
        "patient": {"reference": f"Patient/{allergy.patient_id}"},
    }
    if allergy.reaction:
        sev = (allergy.severity or "MODERATE").lower()
        res["reaction"] = [
            {
                "manifestation": [{"text": allergy.reaction}],
                **({"severity": sev} if sev in {"mild", "moderate", "severe"} else {}),
            }
        ]
    return res


def map_appointment_to_fhir(
    appt: Appointment,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "SCHEDULED": "booked",
        "CONFIRMED": "booked",
        "ARRIVED": "arrived",
        "IN_PROGRESS": "checked-in",
        "COMPLETED": "fulfilled",
        "CANCELLED": "cancelled",
    }
    res: Dict[str, Any] = {
        "resourceType": "Appointment",
        "id": appt.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or appt.created_at),
        "status": status_map.get((appt.status or "SCHEDULED").upper(), "booked"),
        "start": _iso_dt(appt.scheduled_start),
        "end": _iso_dt(appt.scheduled_end),
        "participant": [
            {"actor": {"reference": f"Patient/{appt.patient_id}"}, "status": "accepted"},
            {"actor": {"reference": f"Practitioner/{appt.doctor_id}"}, "status": "accepted"},
        ],
    }
    if appt.reason_for_visit:
        res["description"] = appt.reason_for_visit
    return res


def map_surgical_case_to_fhir_procedure(
    case: SurgicalCase,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "SCHEDULED": "preparation",
        "READY_FOR_THEATRE": "preparation",
        "DELAYED": "on-hold",
        "IN_PROGRESS": "in-progress",
        "PACU_RECOVERY": "in-progress",
        "COMPLETED": "completed",
        "CANCELLED": "not-done",
    }
    proc_map = map_clinical_code("LOCAL_PROCEDURE", None, case.procedure_name, "SNOMED_CT")
    performers: List[Dict[str, Any]] = []
    if case.lead_surgeon_id:
        performers.append({"actor": {"reference": f"Practitioner/{case.lead_surgeon_id}"}})
    if case.anesthesiologist_id:
        performers.append({"actor": {"reference": f"Practitioner/{case.anesthesiologist_id}"}})

    res: Dict[str, Any] = {
        "resourceType": "Procedure",
        "id": case.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or case.created_at),
        "status": status_map.get((case.status or "SCHEDULED").upper(), "unknown"),
        "category": {"text": "Surgical Procedure"},
        "code": _codeable_concept_from_mapping(proc_map, fallback_text=case.procedure_name),
        "subject": {"reference": f"Patient/{case.patient_id}"},
        "performedPeriod": {
            "start": _iso_dt(case.scheduled_start),
            "end": _iso_dt(case.scheduled_end),
        },
        "location": {"display": case.theatre_number},
    }
    if performers:
        res["performer"] = performers
    return res


def map_instruction_to_fhir_care_plan(
    instr: PatientInstruction,
    items: Sequence[PatientInstructionItem],
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    status_map = {
        "DRAFT": "draft",
        "ACTIVE": "active",
        "SUPERSEDED": "revoked",
    }
    act_status = "in-progress" if instr.status == "ACTIVE" else "not-started"
    activities = [
        {
            "detail": {
                "status": act_status,
                "description": f"{it.title}: {it.plain_language_text}"
                + (f" ({it.timing_instruction})" if it.timing_instruction else ""),
            }
        }
        for it in items
    ]
    res: Dict[str, Any] = {
        "resourceType": "CarePlan",
        "id": instr.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or instr.created_at),
        "status": status_map.get((instr.status or "DRAFT").upper(), "draft"),
        "intent": "plan",
        "title": f"{instr.template_category} ({instr.instruction_scope})",
        "description": instr.condition_summary_plain,
        "subject": {"reference": f"Patient/{instr.patient_id}"},
        "created": _iso_dt(instr.created_at),
    }
    if instr.encounter_id:
        res["encounter"] = {"reference": f"Encounter/{instr.encounter_id}"}
    if instr.author_user_id:
        res["author"] = {"reference": f"Practitioner/{instr.author_user_id}"}
    if activities:
        res["activity"] = activities
    return res


def map_consent_to_fhir(
    rec: PatientConsentRecord,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    is_granted = bool(rec.granted and rec.event_action == "GRANT" and rec.revoked_at is None)
    res: Dict[str, Any] = {
        "resourceType": "Consent",
        "id": rec.id,
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or rec.granted_at),
        "status": "active" if is_granted else "inactive",
        "scope": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/consentscope",
                    "code": "patient-privacy",
                    "display": "Privacy Consent",
                }
            ]
        },
        "category": [
            {
                "coding": [
                    {
                        "system": "urn:medivora:consent-type",
                        "code": rec.consent_type,
                    }
                ]
            }
        ],
        "patient": {"reference": f"Patient/{rec.patient_id}"},
        "dateTime": _iso_dt(rec.granted_at),
        "organization": [{"reference": f"Organization/{rec.organization_id}"}],
        "provision": {"type": "permit" if is_granted else "deny"},
    }
    return res


def map_evidence_to_fhir_provenance(
    ev: ClinicalFollowupEvidenceRecord,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    who_ref = f"Practitioner/{ev.verified_by_user_id}" if ev.verified_by_user_id else f"Organization/{ev.organization_id}"
    return {
        "resourceType": "Provenance",
        "id": f"ev-{ev.id}",
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or ev.ingested_at),
        "target": [
            {"reference": f"Patient/{ev.patient_id}"},
            {"reference": f"Encounter/{ev.index_encounter_id}"},
        ],
        "recorded": _iso_dt(ev.ingested_at),
        "activity": {
            "coding": [{"system": "urn:medivora:evidence-source", "code": ev.evidence_source_type}]
        },
        "agent": [{"who": {"reference": who_ref}}],
        "extension": [
            {"url": "urn:medivora:extension:raw-payload-sha256", "valueString": ev.raw_payload_sha256},
            {"url": "urn:medivora:extension:verification-status", "valueString": ev.verification_status},
        ],
    }


def map_audit_to_fhir_provenance(
    audit: AuditLog,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    who_ref = f"Practitioner/{audit.user_id}" if audit.user_id else f"Organization/{audit.organization_id}"
    targets: List[Dict[str, str]] = []
    if audit.resource_id:
        targets.append({"reference": f"{audit.resource_type}/{audit.resource_id}"})
    else:
        targets.append({"reference": f"Organization/{audit.organization_id}"})
    res: Dict[str, Any] = {
        "resourceType": "Provenance",
        "id": f"audit-{audit.id}",
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or audit.timestamp),
        "target": targets,
        "recorded": _iso_dt(audit.timestamp),
        "activity": {"text": audit.action},
        "agent": [{"who": {"reference": who_ref}}],
    }
    if audit.event_hash:
        res["extension"] = [{"url": "urn:medivora:extension:audit-event-hash", "valueString": audit.event_hash}]
    return res


def map_audit_to_fhir_audit_event(
    audit: AuditLog,
    version_id: int = 1,
    last_updated: Optional[datetime] = None,
) -> Dict[str, Any]:
    act_upper = (audit.action or "").upper()
    if "CREATE" in act_upper or "GRANT" in act_upper or "POST" in act_upper:
        rest_action = "C"
    elif "UPDATE" in act_upper or "PUT" in act_upper or "REVOKE" in act_upper:
        rest_action = "U"
    elif "DELETE" in act_upper:
        rest_action = "D"
    elif "READ" in act_upper or "EXPORT" in act_upper:
        rest_action = "R"
    else:
        rest_action = "E"

    agent_entry: Dict[str, Any] = {
        "who": {
            "reference": f"Practitioner/{audit.user_id}" if audit.user_id else f"Organization/{audit.organization_id}"
        },
        "requestor": bool(audit.user_id),
    }
    if audit.ip_address:
        agent_entry["network"] = {"address": audit.ip_address}

    res: Dict[str, Any] = {
        "resourceType": "AuditEvent",
        "id": str(audit.id),
        "meta": _meta_block(version_id=version_id, last_updated=last_updated or audit.timestamp),
        "type": {
            "system": "http://terminology.hl7.org/CodeSystem/audit-event-type",
            "code": "rest",
            "display": audit.action,
        },
        "action": rest_action,
        "recorded": _iso_dt(audit.timestamp),
        "outcome": "4" if "FAIL" in act_upper or "DENIED" in act_upper else "0",
        "agent": [agent_entry],
        "source": {"observer": {"reference": f"Organization/{audit.organization_id}"}},
    }
    if audit.resource_id:
        res["entity"] = [{"what": {"reference": f"{audit.resource_type}/{audit.resource_id}"}}]
    return res


def build_capability_statement(base_url: str) -> Dict[str, Any]:
    """Build authoritative FHIR R4 CapabilityStatement with SMART extensions & honest ORM limitations."""
    search_params_by_type: Dict[str, List[Dict[str, str]]] = {
        "Patient": [{"name": "identifier", "type": "token"}, {"name": "name", "type": "string"}],
        "Practitioner": [{"name": "name", "type": "string"}],
        "Organization": [],
        "Encounter": [{"name": "patient", "type": "reference"}, {"name": "status", "type": "token"}],
        "Observation": [{"name": "patient", "type": "reference"}, {"name": "category", "type": "token"}],
        "Condition": [{"name": "patient", "type": "reference"}],
        "DiagnosticReport": [{"name": "patient", "type": "reference"}],
        "MedicationRequest": [{"name": "patient", "type": "reference"}],
        "AllergyIntolerance": [{"name": "patient", "type": "reference"}],
        "Appointment": [{"name": "patient", "type": "reference"}, {"name": "status", "type": "token"}],
        "Procedure": [{"name": "patient", "type": "reference"}],
        "CarePlan": [{"name": "patient", "type": "reference"}],
        "Consent": [{"name": "patient", "type": "reference"}],
        "Provenance": [{"name": "patient", "type": "reference"}],
        "AuditEvent": [],
    }

    resources_meta: List[Dict[str, Any]] = []
    for rtype in SUPPORTED_RESOURCE_TYPES:
        interactions = [{"code": "read"}, {"code": "search-type"}, {"code": "history-instance"}]
        if rtype in WRITABLE_POST_RESOURCE_TYPES:
            interactions.append({"code": "create"})
        if rtype in WRITABLE_PUT_RESOURCE_TYPES:
            interactions.append({"code": "update"})
        entry: Dict[str, Any] = {
            "type": rtype,
            "interaction": interactions,
            "versioning": "versioned",
            "readHistory": True,
            "conditionalUpdate": rtype in WRITABLE_PUT_RESOURCE_TYPES,
        }
        if rtype == "Procedure":
            entry["documentation"] = (
                "Mapped strictly from persisted `surgical_cases` rows; non-surgical outpatient "
                "procedures are not stored as separate procedure rows in the current ORM."
            )
        if search_params_by_type.get(rtype):
            entry["searchParam"] = search_params_by_type[rtype]
        resources_meta.append(entry)

    smart_oauth_uris = {
        "url": "http://fhir-registry.smarthealthit.org/StructureDefinition/oauth-uris",
        "extension": [
            {"url": "authorize", "valueUri": f"{base_url.rstrip('/')}/api/v1/auth/smart/authorize"},
            {"url": "token", "valueUri": f"{base_url.rstrip('/')}/api/v1/auth/smart/token"},
        ],
    }

    return {
        "resourceType": "CapabilityStatement",
        "id": "medivora-fhir-r4",
        "status": "active",
        "date": datetime.now(timezone.utc).date().isoformat(),
        "publisher": "MediVora AI Clinical Interoperability Engine",
        "kind": "instance",
        "software": {
            "name": "MediVora FHIR R4 Facade",
            "version": settings.FHIR_SERVER_VERSION,
        },
        "implementation": {
            "description": (
                "Tenant-isolated FHIR R4 facade over MediVora PostgreSQL clinical tables. "
                "Synthetic/non-clinical validation scope; Procedure resource covers SurgicalCase only; "
                "ABDM mode=" + settings.ABDM_MODE
            ),
            "url": f"{base_url.rstrip('/')}/api/v1/fhir",
        },
        "fhirVersion": settings.FHIR_SERVER_VERSION,
        "format": ["json", FHIR_MEDIA_TYPE],
        "rest": [
            {
                "mode": "server",
                "security": {
                    "cors": True,
                    "service": [
                        {
                            "coding": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/restful-security-service",
                                    "code": "SMART-on-FHIR",
                                    "display": "SMART on FHIR",
                                }
                            ]
                        }
                    ],
                    "extension": [smart_oauth_uris],
                },
                "resource": resources_meta,
                "interaction": [{"code": "transaction"}, {"code": "batch"}],
            }
        ],
    }
