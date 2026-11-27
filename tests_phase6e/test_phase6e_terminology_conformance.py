"""
Phase 6E Terminology Crosswalk, License Provenance, Unmapped/Ambiguous Honesty,
and ABDM Readiness Assessment Verification Tests.
"""
from __future__ import annotations

import pytest

from app.interoperability.terminology.catalog import (
    ICD10_LICENSE_NOTICE,
    LOINC_LICENSE_NOTICE,
    SNOMED_LICENSE_NOTICE,
)
from app.interoperability.terminology.service import (
    assess_abdm_readiness,
    list_terminology_records,
    lookup_and_record_mapping,
    map_clinical_code,
    seed_default_terminology_crosswalk,
    validate_abha_identifier,
)
from app.models.interoperability_models import ExternalIdentifierMapping
from tests_phase6e.conftest import make_auth_headers


def test_validated_loinc_icd10_snomed_crosswalk_and_license_notices():
    # LOINC vitals & labs
    sbp = map_clinical_code("LOCAL_VITAL", "systolic_bp", "Systolic Blood Pressure", "LOINC")
    assert sbp["mapping_status"] == "MAPPED"
    assert sbp["code"] == "8480-6"
    assert sbp["system"] == "http://loinc.org"
    assert sbp["license_notice"] == LOINC_LICENSE_NOTICE
    assert sbp["original_code"] == "systolic_bp"
    assert sbp["original_text"] == "Systolic Blood Pressure"

    potassium = map_clinical_code("LOCAL_LAB", None, "Potassium", "LOINC")
    assert potassium["mapping_status"] == "MAPPED"
    assert potassium["code"] == "2823-3"

    creatinine = map_clinical_code("LOCAL_LAB", "creatinine", "Creatinine", "LOINC")
    assert creatinine["mapping_status"] == "MAPPED"
    assert creatinine["code"] == "2160-0"

    # ICD-10 & SNOMED CT conditions
    htn_icd = map_clinical_code("LOCAL_CONDITION", "I10", "Essential hypertension", "ICD_10")
    assert htn_icd["mapping_status"] == "MAPPED"
    assert htn_icd["code"] == "I10"
    assert htn_icd["license_notice"] == ICD10_LICENSE_NOTICE

    htn_snomed = map_clinical_code("LOCAL_CONDITION", "I10", "Essential hypertension", "SNOMED_CT")
    assert htn_snomed["mapping_status"] == "MAPPED"
    assert htn_snomed["code"] == "59621000"
    assert htn_snomed["license_notice"] == SNOMED_LICENSE_NOTICE


def test_unmapped_and_ambiguous_concepts_preserve_originals_without_guessing():
    # Unknown code -> UNMAPPED with preserved original_code & original_text
    unk = map_clinical_code("LOCAL_LAB", "X-CUSTOM-999", "Experimental Biomarker Z", "LOINC")
    assert unk["mapping_status"] == "UNMAPPED"
    assert unk["code"] is None
    assert unk["system"] is None
    assert unk["original_code"] == "X-CUSTOM-999"
    assert unk["original_text"] == "Experimental Biomarker Z"

    # Underspecified / ambiguous term -> AMBIGUOUS with alternatives (never force-picks one)
    amb_dm = map_clinical_code("LOCAL_CONDITION", None, "Diabetes", "ICD_10")
    assert amb_dm["mapping_status"] == "AMBIGUOUS"
    assert amb_dm["code"] is None
    assert len(amb_dm["alternatives"]) >= 2
    assert {alt["code"] for alt in amb_dm["alternatives"]} == {"E10.9", "E11.9"}
    assert amb_dm["original_text"] == "Diabetes"

    amb_bp = map_clinical_code("LOCAL_VITAL", None, "Blood Pressure", "LOINC")
    assert amb_bp["mapping_status"] == "AMBIGUOUS"
    assert {alt["code"] for alt in amb_bp["alternatives"]} == {"8480-6", "8462-4"}


@pytest.mark.asyncio
async def test_terminology_seeding_lookup_api_and_abdm_readiness(seeded_interop_context, client):
    ctx = seeded_interop_context
    db = ctx["db"]
    headers = make_auth_headers(ctx["doc_a"].id)

    # 1. Seed curated crosswalk idempotently
    seeded_1 = await seed_default_terminology_crosswalk(db, ctx["org_a"].id)
    seeded_2 = await seed_default_terminology_crosswalk(db, ctx["org_a"].id)
    assert len(seeded_1) > 15
    assert seeded_2 == []

    loinc_rows = await list_terminology_records(db, ctx["org_a"].id, target_system="LOINC")
    assert len(loinc_rows) >= 10
    assert all(r.license_notice == LOINC_LICENSE_NOTICE for r in loinc_rows)

    # 2. Service lookup & API endpoint persistence (including UNMAPPED)
    rec = await lookup_and_record_mapping(
        db,
        ctx["org_a"].id,
        source_system="LOCAL_LAB",
        source_code="troponin_i",
        source_display="Troponin I",
        target_system="LOINC",
        actor_user_id=ctx["doc_a"].id,
    )
    assert rec["mapping_status"] == "MAPPED" and rec["code"] == "10839-9" and rec["record_id"] is not None

    api_lookup = await client.post(
        "/api/v1/interoperability/terminology/lookup",
        headers=headers,
        json={
            "source_system": "LOCAL_LAB",
            "source_code": "UNKNOWN_PANEL",
            "source_display": "Nonexistent Assay",
            "target_system": "LOINC",
        },
    )
    assert api_lookup.status_code == 200, api_lookup.text
    l_body = api_lookup.json()
    assert l_body["mapping_status"] == "UNMAPPED"
    assert l_body["target_code"] is None
    assert "Regenstrief LOINC" in l_body["license_notice"]

    api_list = await client.get("/api/v1/interoperability/terminology?target_system=LOINC", headers=headers)
    assert api_list.status_code == 200
    assert len(api_list.json()) >= 10

    # 3. ABHA syntax regex validation & ABDM readiness non-certification boundary
    assert validate_abha_identifier("27-1234-5678-9012") is True
    assert validate_abha_identifier("27123456789012") is True
    assert validate_abha_identifier("INVALID-ABHA") is False

    db.add(
        ExternalIdentifierMapping(
            organization_id=ctx["org_a"].id,
            resource_type="Patient",
            internal_resource_id=ctx["pat_a"].id,
            system_uri="urn:abdm:abha",
            external_value="27-1234-5678-9012",
            abdm_hint="SYNTHETIC_ABHA_FORMAT_ONLY",
        )
    )
    await db.commit()

    abdm_svc = await assess_abdm_readiness(db, ctx["org_a"].id)
    assert abdm_svc["abdm_certification_status"] == "NOT_CERTIFIED_SYNTHETIC_SANDBOX_ONLY"
    assert abdm_svc["live_nha_gateway_connected"] is False
    assert abdm_svc["abha_identifier_readiness"]["valid_format_count"] == 1
    assert set(abdm_svc["hi_type_mappings"].keys()) == {
        "DiagnosticReport",
        "Prescription",
        "OPConsultRecord",
        "DischargeSummary",
    }

    abdm_api = await client.get("/api/v1/interoperability/abdm/assessment", headers=headers)
    assert abdm_api.status_code == 200
    assert abdm_api.json()["abdm_certification_status"] == "NOT_CERTIFIED_SYNTHETIC_SANDBOX_ONLY"
    assert abdm_api.json()["live_nha_gateway_connected"] is False
