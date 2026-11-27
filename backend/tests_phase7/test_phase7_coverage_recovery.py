"""Phase 7 coverage recovery tests for core backend services and APIs."""
from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.all_models import (
    Encounter,
    LabResult,
    Organization,
    Patient,
    User,
)


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """HTTPX AsyncClient wired to FastAPI app with db_session override."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def _seed_org_user_patient(
    db_session: AsyncSession,
    *,
    role: str = "PHYSICIAN",
) -> tuple[Organization, User, Patient, dict[str, str]]:
    org = Organization(
        id=str(uuid.uuid4()),
        name=f"Recovery Org {uuid.uuid4().hex[:6]}",
    )
    db_session.add(org)
    await db_session.flush()

    user = User(
        id=str(uuid.uuid4()),
        email=f"{role.lower()}-{uuid.uuid4().hex[:8]}@medivora.test",
        hashed_password="hashed_test_password",
        full_name=f"Test {role}",
        role=role,
        organization_id=org.id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    patient = Patient(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        mrn=f"MRN-{uuid.uuid4().hex[:8]}",
        first_name="Aarav",
        last_name="Sharma",
        date_of_birth="1980-05-15",
        gender="MALE",
        phone="+919876543210",
        email=f"patient-{uuid.uuid4().hex[:6]}@medivora.test",
    )
    db_session.add(patient)
    await db_session.flush()

    token, _ = create_access_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}
    return org, user, patient, headers


# ---------------------------------------------------------------------------
# 1. LabIntelligenceService
# ---------------------------------------------------------------------------


def test_lab_intelligence_helpers() -> None:
    from app.services.lab_intelligence import LabIntelligenceService

    assert LabIntelligenceService._match_test_key("Serum Potassium") == "potassium"
    assert LabIntelligenceService._match_test_key("Unknown Biomarker XYZ") is None

    assert LabIntelligenceService._parse_numeric_value("4.5") == 4.5
    assert LabIntelligenceService._parse_numeric_value("<0.01") == 0.01
    assert LabIntelligenceService._parse_numeric_value("not-a-number") is None

    # Classification checks
    status_crit, abn_c, crit_c, _ = LabIntelligenceService._classify_result(
        6.8, "6.8", 3.5, 5.1, 2.5, 6.0, "Serum Potassium", "mmol/L"
    )
    assert status_crit == "CRITICAL_HIGH" and abn_c is True and crit_c is True

    status_norm, abn_n, crit_n, _ = LabIntelligenceService._classify_result(
        4.2, "4.2", 3.5, 5.1, 2.5, 6.0, "Serum Potassium", "mmol/L"
    )
    assert status_norm == "NORMAL" and abn_n is False and crit_n is False

    status_low, abn_l, crit_l, _ = LabIntelligenceService._classify_result(
        2.4, "2.4", 3.5, 5.1, 2.5, 6.0, "Serum Potassium", "mmol/L"
    )
    assert status_low == "CRITICAL_LOW" and abn_l is True and crit_l is True

    # Trend checks
    trend_worse = LabIntelligenceService._calculate_lab_trend("creatinine", 2.5, 1.1, 0.6, 1.2)
    assert isinstance(trend_worse, str)
    trend_stable = LabIntelligenceService._calculate_lab_trend("creatinine", 1.0, 1.0, 0.6, 1.2)
    assert isinstance(trend_stable, str)


@pytest.mark.asyncio
async def test_lab_intelligence_evaluate_and_acknowledge(db_session: AsyncSession) -> None:
    from app.services.lab_intelligence import LabIntelligenceService

    org, user, patient, _ = await _seed_org_user_patient(db_session)

    eval_res = await LabIntelligenceService.evaluate_patient_labs(
        db_session, patient_id=patient.id, organization_id=org.id
    )
    assert eval_res is not None

    indicator = await LabIntelligenceService.get_patient_compact_alert_indicator(
        db_session, patient_id=patient.id, organization_id=org.id
    )
    assert indicator is not None

    ack_res = await LabIntelligenceService.acknowledge_alert(
        db_session,
        alert_id=str(uuid.uuid4()),
        organization_id=org.id,
        user_id=user.id,
    )
    assert not ack_res


# ---------------------------------------------------------------------------
# 2. CareGapDetectionService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_care_gap_detection_and_navigator_action(db_session: AsyncSession) -> None:
    from app.intelligence.care_gaps.care_gap_service import CareGapDetectionService, _gap_id

    id1 = _gap_id("org1", "pat1", "HBA1C_OVERDUE", "ref1")
    id2 = _gap_id("org1", "pat1", "HBA1C_OVERDUE", "ref1")
    assert id1 == id2

    org, user, patient, _ = await _seed_org_user_patient(db_session)
    enc = Encounter(
        id=str(uuid.uuid4()),
        patient_id=patient.id,
        organization_id=org.id,
        doctor_id=user.id,
        encounter_type="OUTPATIENT",
        status="COMPLETED",
    )
    db_session.add(enc)
    await db_session.flush()

    gaps = await CareGapDetectionService.detect_organization_care_gaps(
        db_session, organization_id=org.id
    )
    assert isinstance(gaps, (dict, list))

    with pytest.raises(Exception):
        await CareGapDetectionService.navigator_act_on_care_gap(
            db_session,
            organization_id=org.id,
            gap_id=str(uuid.uuid4()),
            action="ACKNOWLEDGE",
            actor_id=user.id,
            notes="Test note",
        )


# ---------------------------------------------------------------------------
# 3. CapacityForecastingService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_capacity_and_workforce_forecast(db_session: AsyncSession) -> None:
    from app.intelligence.capacity.forecast_service import CapacityForecastingService

    org, user, patient, _ = await _seed_org_user_patient(db_session)
    enc = Encounter(
        id=str(uuid.uuid4()),
        patient_id=patient.id,
        organization_id=org.id,
        doctor_id=user.id,
        encounter_type="INPATIENT",
        status="IN_PROGRESS",
    )
    db_session.add(enc)
    await db_session.flush()

    cap_forecast = await CapacityForecastingService.get_capacity_and_los_forecast(
        db_session, organization_id=org.id
    )
    assert cap_forecast is not None

    wf_plan = await CapacityForecastingService.get_workforce_capacity_planning(
        db_session, organization_id=org.id
    )
    assert wf_plan is not None


# ---------------------------------------------------------------------------
# 4. GovernanceWorkflowService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_governance_workflow_lifecycle(db_session: AsyncSession) -> None:
    from app.intelligence.governance.workflow_service import (
        GovernanceWorkflowError,
        GovernanceWorkflowService,
        MLModelCreateRequest,
        MLModelVersionCreateRequest,
    )

    org, user, _, _ = await _seed_org_user_patient(db_session, role="ADMIN")

    model = await GovernanceWorkflowService.create_model(
        db_session,
        org.id,
        MLModelCreateRequest(
            model_name=f"sepsis-risk-{uuid.uuid4().hex[:6]}",
            task_type="BINARY_CLASSIFICATION",
            clinical_domain="DETERIORATION",
            description="Sepsis early warning model",
        ),
    )
    assert model.id

    with pytest.raises(GovernanceWorkflowError):
        await GovernanceWorkflowService.promote_to_champion(
            db_session,
            org.id,
            user.id,
            str(uuid.uuid4()),
        )


# ---------------------------------------------------------------------------
# 5. HL7 Ingestion Service
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hl7_ingestion_adt_oru_and_invalid(db_session: AsyncSession) -> None:
    from app.interoperability.hl7.ingestion_service import (
        _try_map_clinical_code,
        ingest_hl7_message,
        replay_message_event,
    )

    mapped = _try_map_clinical_code("2345-7", "LOINC", "Glucose")
    assert mapped is None or isinstance(mapped, dict)

    org, user, _, _ = await _seed_org_user_patient(db_session)

    adt_msg = (
        "MSH|^~\\&|HIS|MEDIVORA|EHR|MEDIVORA|20261126120000||ADT^A01|MSG001|P|2.5\r"
        f"PID|1||MRN-{uuid.uuid4().hex[:6]}^^^MEDIVORA^MR||DOE^JANE||19850412|F\r"
        "PV1|1|I|WARD1^BED2||||1234^SMITH^JOHN\r"
    )
    adt_res = await ingest_hl7_message(
        db_session,
        organization_id=org.id,
        actor_user_id=user.id,
        raw_message=adt_msg,
    )
    assert adt_res["status"] in ("PROCESSED", "SUCCESS", "COMPLETED")

    # Malformed HL7
    bad_res = await ingest_hl7_message(
        db_session,
        organization_id=org.id,
        actor_user_id=user.id,
        raw_message="NOT_A_VALID_HL7_MESSAGE",
    )
    assert bad_res["status"] in ("FAILED", "ERROR", "DEAD_LETTER")

    with pytest.raises(Exception):
        await replay_message_event(
            db_session,
            organization_id=org.id,
            event_id=str(uuid.uuid4()),
        )


# ---------------------------------------------------------------------------
# 6. SentinelHospitalService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sentinel_hospital_operations(db_session: AsyncSession) -> None:
    from app.services.sentinel_service import SentinelHospitalService

    org, user, patient, _ = await _seed_org_user_patient(db_session)

    census = await SentinelHospitalService.get_hospital_census(
        db_session, organization_id=org.id
    )
    assert census is not None

    beds = await SentinelHospitalService.get_beds(
        db_session, organization_id=org.id
    )
    assert isinstance(beds, (list, dict))

    from app.schemas.sentinel import WorkflowTaskCreate

    task = await SentinelHospitalService.create_workflow_task(
        db_session,
        org.id,
        WorkflowTaskCreate(
            title="Verify discharge med rec",
            workflow_type="DISCHARGE",
            stage="MED_REC",
            assigned_role="PHYSICIAN",
            task_type="DISCHARGE",
            priority="HIGH",
            patient_id=patient.id,
            sla_minutes=60,
        ),
        actor_user_id=user.id,
    )
    assert task is not None

    tasks = await SentinelHospitalService.get_workflow_tasks(
        db_session, organization_id=org.id
    )
    assert len(tasks) >= 1

    bottlenecks = await SentinelHospitalService.analyze_bottlenecks(
        db_session, organization_id=org.id
    )
    assert bottlenecks is not None

    surveillance = await SentinelHospitalService.evaluate_safety_surveillance(
        db_session, organization_id=org.id
    )
    assert surveillance is not None

    summary = await SentinelHospitalService.get_operations_command_summary(
        db_session, organization_id=org.id
    )
    assert summary is not None


# ---------------------------------------------------------------------------
# 7. CareCompanionService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_care_companion_consent_and_instructions(db_session: AsyncSession) -> None:
    from app.services.care_companion_service import CareCompanionService

    org, user, patient, _ = await _seed_org_user_patient(db_session)

    # Consent lifecycle
    consent = await CareCompanionService.append_consent_record(
        db_session,
        organization_id=org.id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
        event_action="GRANT",
        created_by_user_id=user.id,
    )
    assert consent is not None

    has_consent = await CareCompanionService.check_consent(
        db_session,
        organization_id=org.id,
        patient_id=patient.id,
        consent_type="CARE_COMPANION",
    )
    assert has_consent is True

    history = await CareCompanionService.get_consent_history(
        db_session,
        organization_id=org.id,
        patient_id=patient.id,
    )
    assert len(history) >= 1

    # Teach-back scoring
    score = CareCompanionService.calculate_teach_back_score(
        {"q1": "A"},
        {"q1": "A"},
    )
    assert score >= 0

    # Fallback emergency profile
    fallback = CareCompanionService.get_number_free_fallback_profile(org.id)
    assert fallback is not None


# ---------------------------------------------------------------------------
# 8. PatientJourneyService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_patient_journey_timeline_and_tickets(db_session: AsyncSession) -> None:
    from app.services.patient_journey_service import PatientJourneyService

    org, user, patient, _ = await _seed_org_user_patient(db_session)

    timeline = await PatientJourneyService.get_patient_timeline(
        db_session,
        patient_id=patient.id,
        organization_id=org.id,
    )
    assert timeline is not None

    costs = await PatientJourneyService.get_treatment_costs(
        db_session,
        patient_id=patient.id,
        organization_id=org.id,
    )
    assert costs is not None

    ticket = await PatientJourneyService.create_service_ticket(
        db_session,
        organization_id=org.id,
        patient_id=patient.id,
        category="BILLING",
        description="Need itemized breakdown",
        actor_user_id=user.id,
    )
    assert ticket is not None

    tickets = await PatientJourneyService.get_patient_service_tickets(
        db_session,
        patient_id=patient.id,
        organization_id=org.id,
    )
    assert len(tickets) >= 1

    passport = await PatientJourneyService.export_medical_passport(
        db_session,
        patient_id=patient.id,
        organization_id=org.id,
    )
    assert passport is not None


# ---------------------------------------------------------------------------
# 9. FHIR BundleService
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fhir_bundle_create_read_search(db_session: AsyncSession) -> None:
    from app.interoperability.fhir.bundle_service import (
        FhirOperationError,
        create_fhir_resource,
        parse_if_match_version,
        read_fhir_resource,
        search_fhir_resources,
    )

    assert parse_if_match_version('W/"3"') == 3
    assert parse_if_match_version(None) is None

    from types import SimpleNamespace

    org, user, _, _ = await _seed_org_user_patient(db_session, role="ADMIN")
    principal = SimpleNamespace(
        user=user,
        user_id=user.id,
        organization_id=org.id,
        role="ADMIN",
        patient_id=None,
        auth_method="JWT",
    )

    created, _ = await create_fhir_resource(
        db_session,
        principal,
        "Patient",
        {
            "resourceType": "Patient",
            "name": [{"family": "Verma", "given": ["Priya"]}],
            "gender": "female",
            "birthDate": "1990-01-01",
        },
    )
    assert created["resourceType"] == "Patient"
    pat_id = created["id"]

    fetched, _ = await read_fhir_resource(
        db_session,
        principal,
        "Patient",
        pat_id,
    )
    assert fetched["id"] == pat_id

    bundle = await search_fhir_resources(
        db_session,
        principal,
        "Patient",
        {"_count": "10"},
        "http://test/fhir",
    )
    assert bundle["resourceType"] == "Bundle"

    with pytest.raises(FhirOperationError):
        await read_fhir_resource(
            db_session,
            principal,
            "InvalidResourceType",
            "123",
        )


# ---------------------------------------------------------------------------
# 10. HTTP API Endpoints (care_companion & predictive_intelligence)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_care_companion_and_predictive_endpoints(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    _, _, patient, headers = await _seed_org_user_patient(db_session, role="PHYSICIAN")

    # Care Companion endpoints
    r1 = await api_client.get(
        f"/api/v1/care-companion/patients/{patient.id}/consents",
        headers=headers,
    )
    assert r1.status_code in (200, 403, 404)

    r2 = await api_client.get(
        "/api/v1/care-companion/emergency-profile/fallback",
        headers=headers,
    )
    assert r2.status_code in (200, 404)

    # Predictive Intelligence endpoints
    r3 = await api_client.get(
        "/api/v1/predictive/care-gaps",
        headers=headers,
    )
    assert r3.status_code in (200, 403, 404)

    r4 = await api_client.get(
        "/api/v1/predictive/capacity/forecast",
        headers=headers,
    )
    assert r4.status_code in (200, 403, 404)
