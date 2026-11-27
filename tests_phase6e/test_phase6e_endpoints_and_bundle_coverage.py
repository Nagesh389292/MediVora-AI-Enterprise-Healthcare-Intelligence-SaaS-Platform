"""
Phase 6E API & FHIR Write-Path Integration Coverage Suite:
- Control Plane `/api/v1/interoperability/*` endpoints (CRUD, RBAC, summary, terminology lookup, ABDM assessment)
- Direct POST creation for Patient, Encounter, Observation (vitals & component), Condition, AllergyIntolerance, Appointment, Consent
- Strict FHIR 422 / 403 / 404 OperationOutcome validation boundaries
"""
from __future__ import annotations

import pytest

from tests_phase6e.conftest import make_auth_headers


@pytest.mark.asyncio
async def test_interoperability_control_plane_endpoints_terminology_and_abdm(seeded_interop_context, client):
    ctx = seeded_interop_context
    admin_hdrs = make_auth_headers(ctx["admin_a"].id)
    doc_hdrs = make_auth_headers(ctx["doc_a"].id)

    # 1. Non-admin cannot register or mutate endpoints
    doc_create = await client.post(
        "/api/v1/interoperability/endpoints",
        headers=doc_hdrs,
        json={
            "name": "Doc Blocked Endpoint",
            "system_type": "FHIR_R4",
            "base_url": "http://localhost:9000/fhir",
            "auth_type": "SMART_OIDC",
            "smart_scopes": ["system/Patient.read"],
        },
    )
    assert doc_create.status_code == 403

    # 2. Admin registers, lists, and patches a simulated local endpoint
    ep_res = await client.post(
        "/api/v1/interoperability/endpoints",
        headers=admin_hdrs,
        json={
            "name": "Local Phase6E FHIR Gateway",
            "system_type": "FHIR_R4",
            "base_url": "http://localhost:8090/fhir",
            "auth_type": "SMART_OIDC",
            "smart_scopes": ["system/Patient.read", "system/Observation.read"],
        },
    )
    assert ep_res.status_code == 201
    ep_id = ep_res.json()["id"]

    # Duplicate endpoint name rejected
    dup_res = await client.post(
        "/api/v1/interoperability/endpoints",
        headers=admin_hdrs,
        json={
            "name": "Local Phase6E FHIR Gateway",
            "system_type": "HL7_V2",
            "base_url": "mllp://localhost:2575",
            "auth_type": "MTLS_LOCAL",
            "smart_scopes": [],
        },
    )
    assert dup_res.status_code in {400, 409}

    list_res = await client.get("/api/v1/interoperability/endpoints", headers=doc_hdrs)
    assert list_res.status_code == 200
    assert any(item["id"] == ep_id for item in list_res.json())

    patch_res = await client.patch(
        f"/api/v1/interoperability/endpoints/{ep_id}",
        headers=admin_hdrs,
        json={"health_status": "HEALTHY", "is_active": True},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["health_status"] == "HEALTHY"

    # 3. Summary, terminology list + lookup, and ABDM readiness assessment
    sum_res = await client.get("/api/v1/interoperability/summary", headers=doc_hdrs)
    assert sum_res.status_code == 200
    assert "SYNTHETIC_WORKFLOW_VALIDATION_ONLY" in sum_res.json()["synthetic_boundary_notice"]
    assert sum_res.json()["healthy_endpoints"] >= 1

    term_list = await client.get("/api/v1/interoperability/terminology", headers=doc_hdrs)
    assert term_list.status_code == 200

    lookup_ok = await client.post(
        "/api/v1/interoperability/terminology/lookup",
        headers=doc_hdrs,
        json={
            "source_system": "LOCAL_LAB",
            "source_code": "GLU_LOCAL",
            "source_display": "Glucose",
            "target_system": "LOINC",
        },
    )
    assert lookup_ok.status_code == 200
    assert lookup_ok.json()["mapping_status"] == "MAPPED"
    assert lookup_ok.json()["target_code"] == "2345-7"

    lookup_unmapped = await client.post(
        "/api/v1/interoperability/terminology/lookup",
        headers=doc_hdrs,
        json={
            "source_system": "LOCAL_LAB",
            "source_code": "X-999",
            "source_display": "Completely Novel Bio-Marker",
            "target_system": "LOINC",
        },
    )
    assert lookup_unmapped.status_code == 200
    assert lookup_unmapped.json()["mapping_status"] == "UNMAPPED"

    abdm_res = await client.get("/api/v1/interoperability/abdm/assessment", headers=doc_hdrs)
    assert abdm_res.status_code == 200
    assert abdm_res.json()["live_nha_gateway_connected"] is False


@pytest.mark.asyncio
async def test_fhir_r4_direct_create_workflows_and_validation_outcomes(seeded_interop_context, client):
    ctx = seeded_interop_context
    doc_hdrs = make_auth_headers(ctx["doc_a"].id)
    pat_hdrs = make_auth_headers(ctx["pat_user_a"].id)

    # 1. Create Patient + mismatching resourceType error check
    bad_type = await client.post(
        "/api/v1/fhir/Patient",
        headers=doc_hdrs,
        json={"resourceType": "Encounter", "name": [{"family": "Bad", "given": ["User"]}], "birthDate": "1990-01-01"},
    )
    assert bad_type.status_code == 422
    assert bad_type.json()["resourceType"] == "OperationOutcome"

    pat_res = await client.post(
        "/api/v1/fhir/Patient",
        headers=doc_hdrs,
        json={
            "resourceType": "Patient",
            "identifier": [{"system": "urn:medivora:mrn", "value": "MRN-FHIR-NEW-1"}],
            "name": [{"family": "Kulkarni", "given": ["Meera"]}],
            "gender": "female",
            "birthDate": "1988-04-12",
            "telecom": [{"system": "phone", "value": "+91-9988776655"}],
        },
    )
    assert pat_res.status_code == 201
    new_pat_id = pat_res.json()["id"]

    # 2. Create Encounter
    enc_res = await client.post(
        "/api/v1/fhir/Encounter",
        headers=doc_hdrs,
        json={
            "resourceType": "Encounter",
            "status": "in-progress",
            "class": {"code": "AMB"},
            "subject": {"reference": f"Patient/{new_pat_id}"},
            "participant": [{"individual": {"reference": f"Practitioner/{ctx['doc_a'].id}"}}],
            "reasonCode": [{"text": "Hypertension follow-up"}],
        },
    )
    assert enc_res.status_code == 201
    new_enc_id = enc_res.json()["id"]

    # 3. Create Observation via component (BP) & single valueQuantity (HR) + invalid value check
    bp_res = await client.post(
        "/api/v1/fhir/Observation",
        headers=doc_hdrs,
        json={
            "resourceType": "Observation",
            "status": "final",
            "subject": {"reference": f"Patient/{new_pat_id}"},
            "encounter": {"reference": f"Encounter/{new_enc_id}"},
            "component": [
                {"code": {"coding": [{"code": "8480-6"}]}, "valueQuantity": {"value": 128, "unit": "mmHg"}},
                {"code": {"coding": [{"code": "8462-4"}]}, "valueQuantity": {"value": 82, "unit": "mmHg"}},
            ],
        },
    )
    assert bp_res.status_code == 201

    hr_res = await client.post(
        "/api/v1/fhir/Observation",
        headers=doc_hdrs,
        json={
            "resourceType": "Observation",
            "status": "final",
            "subject": {"reference": f"Patient/{new_pat_id}"},
            "code": {"text": "Heart Rate"},
            "valueQuantity": {"value": 74, "unit": "beats/min"},
        },
    )
    assert hr_res.status_code == 201

    bad_obs = await client.post(
        "/api/v1/fhir/Observation",
        headers=doc_hdrs,
        json={
            "resourceType": "Observation",
            "status": "final",
            "subject": {"reference": f"Patient/{new_pat_id}"},
            "code": {"text": "Unknown Metric"},
            "valueQuantity": {"value": "not-a-number"},
        },
    )
    assert bad_obs.status_code == 422

    # 4. Create Condition, AllergyIntolerance, Appointment, and Patient Consent
    cond_res = await client.post(
        "/api/v1/fhir/Condition",
        headers=doc_hdrs,
        json={
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{new_pat_id}"},
            "encounter": {"reference": f"Encounter/{new_enc_id}"},
            "code": {"coding": [{"code": "I10", "display": "Essential hypertension"}], "text": "Essential hypertension"},
            "clinicalStatus": {"coding": [{"code": "active"}]},
        },
    )
    assert cond_res.status_code == 201

    alg_res = await client.post(
        "/api/v1/fhir/AllergyIntolerance",
        headers=doc_hdrs,
        json={
            "resourceType": "AllergyIntolerance",
            "patient": {"reference": f"Patient/{new_pat_id}"},
            "category": ["medication"],
            "criticality": "high",
            "code": {"text": "Sulfonamides"},
            "reaction": [{"manifestation": [{"text": "Urticaria"}]}],
        },
    )
    assert alg_res.status_code == 201

    appt_res = await client.post(
        "/api/v1/fhir/Appointment",
        headers=doc_hdrs,
        json={
            "resourceType": "Appointment",
            "status": "booked",
            "start": "2026-12-01T09:00:00Z",
            "description": "Routine BP check",
            "participant": [
                {"actor": {"reference": f"Patient/{new_pat_id}"}},
                {"actor": {"reference": f"Practitioner/{ctx['doc_a'].id}"}},
            ],
        },
    )
    assert appt_res.status_code == 201

    # Patient posts Consent directly for their own Patient record
    cons_res = await client.post(
        "/api/v1/fhir/Consent",
        headers=pat_hdrs,
        json={
            "resourceType": "Consent",
            "status": "active",
            "patient": {"reference": f"Patient/{ctx['pat_a'].id}"},
            "category": [{"coding": [{"code": "DATA_SHARING_PASSPORT"}]}],
            "provision": {"type": "permit"},
        },
    )
    assert cons_res.status_code == 201
