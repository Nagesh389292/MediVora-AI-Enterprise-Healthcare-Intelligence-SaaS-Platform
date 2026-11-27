"""
MediVora AI Local Release & Demo Deterministic Idempotent Seeder (v1.7.0-local.1).

Scope: SYNTHETIC_WORKFLOW_VALIDATION_ONLY / ABDM_MODE=SYNTHETIC_READINESS_ONLY.
Requires:
  - ALLOW_SYNTHETIC_DEMO_SEED=true
  - DEMO_ACCOUNT_PASSWORD (>= 12 chars, generated at runtime by `medivora-local.ps1 -Action init-env`)
  - POSTGRES_ADMIN_URL (privileged bootstrap role)
  - APP_RUNTIME_DATABASE_URL / DATABASE_URL (`medivora_app` least-privilege runtime role)
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

from sqlalchemy import desc, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.future import select

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_ROOT = _REPO_ROOT / "backend"
for _p in (str(_REPO_ROOT), str(_BACKEND_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core.privacy_security import set_tenant_rls_context  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.intelligence.capacity.forecast_service import CapacityForecastingService  # noqa: E402
from app.intelligence.governance.workflow_service import GovernanceWorkflowService  # noqa: E402
from app.intelligence.inference.risk_service import RiskInferenceService  # noqa: E402
from app.intelligence.models.artifact_store import compute_manifest_signature  # noqa: E402
from app.intelligence.monitoring.drift_service import DriftMonitoringService  # noqa: E402
from app.intelligence.schemas.governance import (  # noqa: E402
    ClinicianReviewCreateRequest,
    EvidenceIngestRequest,
    MLModelCreateRequest,
    MLModelVersionCreateRequest,
    ModelApprovalEventRequest,
    OutcomeRecordCreateRequest,
)
from app.models.all_models import (  # noqa: E402
    AlertNotification,
    Allergy,
    Appointment,
    AuditLog,
    CaregiverAuthorization,
    ClinicalNote,
    Condition,
    Department,
    Encounter,
    HospitalBed,
    LabOrder,
    LabResult,
    Organization,
    Patient,
    PatientConsentRecord,
    User,
    VitalSign,
    WorkflowTask,
)
from app.models.care_companion_models import (  # noqa: E402
    ClinicalGovernancePolicy,
    HospitalEmergencyProfile,
    PatientInstruction,
    PatientInstructionItem,
)
from app.models.governance_models import (  # noqa: E402
    MLDriftMetric,
    MLFeatureDefinition,
    MLModel,
    MLModelVersion,
    MLPredictionLog,
    WorkforceCapacityScenario,
)
from app.models.interoperability_models import (  # noqa: E402
    IntegrationEndpoint,
    InteroperabilityMessageEvent,
    TerminologyMappingRecord,
)
from app.models.saas_models import (  # noqa: E402
    BillingInvoice,
    FeatureEntitlement,
    PaymentEvent,
    PlanVersion,
    SubscriptionEvent,
    SubscriptionPlan,
    TenantBranding,
    TenantSubscription,
    UsageEvent,
    UsageQuota,
)
from app.services.seed_300bed_hospital import seed_300bed_hospital_data  # noqa: E402
from ml.preprocessing.feature_extractor import FEATURE_CATALOG, FEATURE_SET_VERSION  # noqa: E402

EVAL_REPORT_PATH = _REPO_ROOT / "docs" / "ml" / "model_evaluation_report.json"


def _asyncpg_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


async def _ensure_org(
    db: AsyncSession,
    *,
    name: str,
    license_number: str,
    contact_email: str,
    country_code: str,
    timezone_name: str,
    lifecycle_state: str = "ACTIVE",
) -> Organization:
    existing = (
        await db.execute(select(Organization).where(Organization.license_number == license_number))
    ).scalars().first()
    now = datetime.now(timezone.utc)
    if existing:
        await db.execute(
            text(
                "UPDATE organizations SET name = :name, lifecycle_state = :state, "
                "contact_email = :email, country_code = :cc, timezone = :tz "
                "WHERE id = :org_id"
            ),
            {
                "name": name,
                "state": lifecycle_state,
                "email": contact_email,
                "cc": country_code,
                "tz": timezone_name,
                "org_id": existing.id,
            },
        )
        await db.flush()
        return existing

    org_id = str(uuid.uuid4())
    await db.execute(
        text(
            "INSERT INTO organizations "
            "(id, name, license_number, created_at, lifecycle_state, contact_email, "
            "country_code, timezone, onboarding_submitted_at, onboarding_approved_at) "
            "VALUES (:id, :name, :license, :now, :state, :email, :cc, :tz, :now, :now)"
        ),
        {
            "id": org_id,
            "name": name,
            "license": license_number,
            "now": now,
            "state": lifecycle_state,
            "email": contact_email,
            "cc": country_code,
            "tz": timezone_name,
        },
    )
    await db.flush()
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().one()
    return org


async def _ensure_user(
    db: AsyncSession,
    *,
    organization_id: str,
    email: str,
    full_name: str,
    role: str,
    pw_hash: str,
) -> User:
    user = (await db.execute(select(User).where(User.email == email))).scalars().first()
    if user:
        user.organization_id = organization_id
        user.full_name = full_name
        user.role = role
        user.hashed_password = pw_hash
        user.is_active = True
        await db.flush()
        return user
    user = User(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        email=email,
        hashed_password=pw_hash,
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _ensure_patient_bundle(
    db: AsyncSession,
    *,
    org_id: str,
    doctor_id: str,
    mrn: str,
    first_name: str,
    last_name: str,
    dob: str,
    gender: str,
    blood_group: str,
    phone: str,
    email: str,
    vitals: dict,
    allergy: tuple[str, str, str, str] | None,
    condition_desc: str,
    condition_code: str,
    complaint: str,
    patient_user_id: str | None = None,
) -> tuple[Patient, Encounter]:
    now = datetime.now(timezone.utc)
    patient = (await db.execute(select(Patient).where(Patient.mrn == mrn))).scalars().first()
    if patient is None:
        patient = Patient(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            user_id=patient_user_id,
            mrn=mrn,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=dob,
            gender=gender,
            blood_group=blood_group,
            phone=phone,
            email=email,
            allergy_status="KNOWN_ALLERGY" if allergy else "NO_KNOWN_ALLERGIES",
        )
        db.add(patient)
        await db.flush()
    elif patient_user_id and patient.user_id != patient_user_id:
        patient.user_id = patient_user_id
        await db.flush()

    existing_allergy = (
        await db.execute(select(Allergy).where(Allergy.patient_id == patient.id).limit(1))
    ).scalars().first()
    if allergy and existing_allergy is None:
        allergen, atype, sev, rxn = allergy
        db.add(
            Allergy(
                id=str(uuid.uuid4()),
                patient_id=patient.id,
                allergen=allergen,
                allergy_type=atype,
                severity=sev,
                reaction=rxn,
            )
        )

    enc = (
        await db.execute(
            select(Encounter)
            .where(
                Encounter.organization_id == org_id,
                Encounter.patient_id == patient.id,
                Encounter.encounter_type == "INPATIENT",
            )
            .limit(1)
        )
    ).scalars().first()
    if enc is None:
        started_at = now - timedelta(days=4)
        ended_at = now - timedelta(days=1)
        enc = Encounter(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            patient_id=patient.id,
            doctor_id=doctor_id,
            encounter_type="INPATIENT",
            status="COMPLETED",
            chief_complaint=f"[SYNTHETIC_DEMO] {complaint}",
            started_at=started_at,
            ended_at=ended_at,
        )
        db.add(enc)
        await db.flush()

        db.add(
            ClinicalNote(
                id=str(uuid.uuid4()),
                encounter_id=enc.id,
                subjective=f"[SYNTHETIC_DEMO] {complaint}",
                objective=f"BP {vitals['sbp']}/{vitals['dbp']} mmHg, HR {vitals['hr']} bpm, SpO2 {vitals['spo2']}%",
                assessment=condition_desc,
                plan="Medication optimization, lab trending, and structured post-discharge tele-triage follow-up.",
            )
        )
        db.add(
            Condition(
                id=str(uuid.uuid4()),
                patient_id=patient.id,
                encounter_id=enc.id,
                code=condition_code,
                description=condition_desc,
                clinical_status="ACTIVE",
                onset_date=started_at,
                recorded_at=started_at,
            )
        )

    existing_vital = (
        await db.execute(select(VitalSign).where(VitalSign.patient_id == patient.id).limit(1))
    ).scalars().first()
    if existing_vital is None:
        db.add(
            VitalSign(
                id=str(uuid.uuid4()),
                patient_id=patient.id,
                encounter_id=enc.id,
                systolic_bp=vitals["sbp"],
                diastolic_bp=vitals["dbp"],
                heart_rate=vitals["hr"],
                respiratory_rate=vitals["rr"],
                temperature_c=vitals["temp"],
                oxygen_saturation=vitals["spo2"],
                blood_glucose=vitals["glucose"],
                bmi=vitals["bmi"],
                recorded_at=now - timedelta(days=2),
            )
        )

    existing_lab = (
        await db.execute(
            select(LabOrder).where(LabOrder.organization_id == org_id, LabOrder.patient_id == patient.id).limit(1)
        )
    ).scalars().first()
    if existing_lab is None:
        lo = LabOrder(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            encounter_id=enc.id,
            patient_id=patient.id,
            ordered_by=doctor_id,
            status="COMPLETED",
            specimen_type="Venous Blood",
            priority="URGENT",
            collected_at=now - timedelta(days=3),
            order_date=now - timedelta(days=3),
        )
        db.add(lo)
        await db.flush()
        db.add(
            LabResult(
                id=str(uuid.uuid4()),
                order_id=lo.id,
                test_name="Serum Creatinine",
                category="Biochemistry",
                result_value="1.35",
                unit="mg/dL",
                ref_low=0.7,
                ref_high=1.2,
                is_abnormal=True,
                is_critical=False,
                verified_by=doctor_id,
                verified_at=now - timedelta(days=2),
            )
        )
        db.add(
            LabResult(
                id=str(uuid.uuid4()),
                order_id=lo.id,
                test_name="Hemoglobin A1c",
                category="Endocrinology",
                result_value="7.4",
                unit="%",
                ref_low=4.0,
                ref_high=5.6,
                is_abnormal=True,
                is_critical=False,
                verified_by=doctor_id,
                verified_at=now - timedelta(days=2),
            )
        )

    existing_appt = (
        await db.execute(
            select(Appointment).where(Appointment.organization_id == org_id, Appointment.patient_id == patient.id).limit(1)
        )
    ).scalars().first()
    if existing_appt is None:
        start_ts = (now + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
        db.add(
            Appointment(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                patient_id=patient.id,
                doctor_id=doctor_id,
                scheduled_start=start_ts,
                scheduled_end=start_ts + timedelta(minutes=30),
                status="SCHEDULED",
                reason_for_visit=f"[SYNTHETIC_DEMO] Post-discharge review: {condition_desc}",
            )
        )

    await db.flush()
    return patient, enc


async def _seed_saas_catalog_and_subscriptions(
    db: AsyncSession,
    *,
    platform_admin_id: str,
    aurora_org: Organization,
    veritas_org: Organization,
) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    plan_specs = [
        {
            "name": "starter-local-monthly",
            "display_name": "MediVora Starter",
            "tier": "STARTER",
            "max_users": 25,
            "max_patients": 1000,
            "max_api_calls_per_month": 50000,
            "max_storage_gb": 50,
            "max_ai_inferences_per_month": 500,
            "price_minor_units": 4900,
            "trial_days": 14,
            "features": {
                "ehr_core": True,
                "sentinel_ops": True,
                "ai_clinical_copilot": False,
                "fhir_interoperability": True,
                "workforce_capacity": False,
            },
            "entitlements": [
                ("ehr_core", True, None, "MONTHLY"),
                ("sentinel_ops", True, 5000, "MONTHLY"),
                ("ai_clinical_copilot", False, 0, "MONTHLY"),
                ("fhir_interoperability", True, 10000, "MONTHLY"),
            ],
        },
        {
            "name": "professional-local-monthly",
            "display_name": "MediVora Professional",
            "tier": "PROFESSIONAL",
            "max_users": 150,
            "max_patients": 15000,
            "max_api_calls_per_month": 500000,
            "max_storage_gb": 250,
            "max_ai_inferences_per_month": 10000,
            "price_minor_units": 19900,
            "trial_days": 14,
            "features": {
                "ehr_core": True,
                "sentinel_ops": True,
                "ai_clinical_copilot": True,
                "fhir_interoperability": True,
                "workforce_capacity": True,
            },
            "entitlements": [
                ("ehr_core", True, None, "MONTHLY"),
                ("sentinel_ops", True, None, "MONTHLY"),
                ("ai_clinical_copilot", True, 10000, "MONTHLY"),
                ("fhir_interoperability", True, 100000, "MONTHLY"),
                ("workforce_capacity", True, 200, "MONTHLY"),
            ],
        },
        {
            "name": "enterprise-local-monthly",
            "display_name": "MediVora Enterprise",
            "tier": "ENTERPRISE",
            "max_users": 1000,
            "max_patients": 100000,
            "max_api_calls_per_month": 5000000,
            "max_storage_gb": 2000,
            "max_ai_inferences_per_month": 100000,
            "price_minor_units": 49900,
            "trial_days": 30,
            "features": {
                "ehr_core": True,
                "sentinel_ops": True,
                "ai_clinical_copilot": True,
                "fhir_interoperability": True,
                "workforce_capacity": True,
                "dedicated_rls_isolation": True,
            },
            "entitlements": [
                ("ehr_core", True, None, "MONTHLY"),
                ("sentinel_ops", True, None, "MONTHLY"),
                ("ai_clinical_copilot", True, 100000, "MONTHLY"),
                ("fhir_interoperability", True, None, "MONTHLY"),
                ("workforce_capacity", True, None, "MONTHLY"),
            ],
        },
    ]

    plan_ids: dict[str, str] = {}
    for spec in plan_specs:
        plan = (
            await db.execute(select(SubscriptionPlan).where(SubscriptionPlan.name == spec["name"]))
        ).scalars().first()
        if plan is None:
            plan = SubscriptionPlan(
                id=str(uuid.uuid4()),
                name=spec["name"],
                display_name=spec["display_name"],
                tier=spec["tier"],
                is_active=True,
                max_users=spec["max_users"],
                max_patients=spec["max_patients"],
                max_api_calls_per_month=spec["max_api_calls_per_month"],
                max_storage_gb=spec["max_storage_gb"],
                max_ai_inferences_per_month=spec["max_ai_inferences_per_month"],
                price_minor_units=spec["price_minor_units"],
                currency_code="USD",
                billing_interval="MONTHLY",
                trial_days=spec["trial_days"],
                features=spec["features"],
            )
            db.add(plan)
            await db.flush()
            db.add(
                PlanVersion(
                    id=str(uuid.uuid4()),
                    plan_id=plan.id,
                    version_number=1,
                    snapshot={"name": spec["name"], "tier": spec["tier"], "price_minor_units": spec["price_minor_units"]},
                    changed_by=platform_admin_id,
                )
            )
        plan_ids[spec["tier"]] = plan.id

        for fkey, enabled, qval, qperiod in spec["entitlements"]:
            fe = (
                await db.execute(
                    select(FeatureEntitlement).where(
                        FeatureEntitlement.plan_id == plan.id,
                        FeatureEntitlement.feature_key == fkey,
                    )
                )
            ).scalars().first()
            if fe is None:
                db.add(
                    FeatureEntitlement(
                        id=str(uuid.uuid4()),
                        plan_id=plan.id,
                        feature_key=fkey,
                        is_enabled=enabled,
                        quota_value=qval,
                        quota_period=qperiod,
                    )
                )
    await db.flush()

    tenant_configs = [
        (aurora_org, plan_ids["PROFESSIONAL"], 19900, "INV-LOCAL-AUR-2026-001", "#0F766E", "#1E293B", "Aurora General Hospital — MediVora", "ops@aurora.medivora.ai", "ai_clinical_copilot", 12, 10000),
        (veritas_org, plan_ids["STARTER"], 4900, "INV-LOCAL-VER-2026-001", "#1D4ED8", "#0F172A", "Veritas Clinical Center — MediVora", "ops@veritas.medivora.ai", "sentinel_ops", 45, 5000),
    ]

    for org, pid, amount_minor, inv_num, pcolor, scolor, title, sup_email, fkey, used_qty, quota_lim in tenant_configs:
        idem_sub = f"local-demo-sub-{org.license_number}"
        sub = (
            await db.execute(select(TenantSubscription).where(TenantSubscription.idempotency_key == idem_sub))
        ).scalars().first()
        if sub is None:
            sub = TenantSubscription(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                plan_id=pid,
                status="ACTIVE",
                current_period_start=now,
                current_period_end=now + timedelta(days=30),
                billing_provider="MOCK",
                external_subscription_id=f"mock_sub_{org.license_number.lower()}",
                idempotency_key=idem_sub,
            )
            db.add(sub)
            await db.flush()
            db.add(
                SubscriptionEvent(
                    id=str(uuid.uuid4()),
                    subscription_id=sub.id,
                    organization_id=org.id,
                    event_type="SUBSCRIPTION_ACTIVATED",
                    from_status=None,
                    to_status="ACTIVE",
                    actor_id=platform_admin_id,
                    actor_type="PLATFORM_SUPER_ADMIN",
                    details={"billing_provider": "MOCK", "scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY"},
                )
            )
        await db.execute(
            text("UPDATE organizations SET active_subscription_id = :sid, lifecycle_state = 'ACTIVE' WHERE id = :oid"),
            {"sid": sub.id, "oid": org.id},
        )

        inv = (
            await db.execute(select(BillingInvoice).where(BillingInvoice.invoice_number == inv_num))
        ).scalars().first()
        if inv is None:
            inv = BillingInvoice(
                id=str(uuid.uuid4()),
                organization_id=org.id,
                subscription_id=sub.id,
                invoice_number=inv_num,
                status="PAID",
                amount_minor_units=amount_minor,
                currency_code="USD",
                period_start=now,
                period_end=now + timedelta(days=30),
                due_date=now + timedelta(days=7),
                paid_at=now,
                external_invoice_id=f"mock_inv_{org.license_number.lower()}",
                line_items=[{"description": f"Monthly SaaS Subscription ({org.name})", "amount_minor_units": amount_minor}],
            )
            db.add(inv)
            await db.flush()
            db.add(
                PaymentEvent(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    invoice_id=inv.id,
                    provider="MOCK",
                    event_type="payment.succeeded",
                    external_event_id=f"mock_evt_{inv_num.lower()}",
                    amount_minor_units=amount_minor,
                    currency_code="USD",
                    status="PROCESSED",
                    raw_payload={"synthetic": True, "invoice_number": inv_num},
                    processed_at=now,
                )
            )

        period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        period_end = (period_start + timedelta(days=32)).replace(day=1)
        uq = (
            await db.execute(
                select(UsageQuota).where(
                    UsageQuota.organization_id == org.id,
                    UsageQuota.feature_key == fkey,
                    UsageQuota.period_start == period_start,
                )
            )
        ).scalars().first()
        if uq is None:
            db.add(
                UsageQuota(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    feature_key=fkey,
                    period_start=period_start,
                    period_end=period_end,
                    used_quantity=used_qty,
                    quota_limit=quota_lim,
                )
            )
        idem_use = f"local-demo-usage-{org.license_number}-{fkey}"
        ue = (
            await db.execute(select(UsageEvent).where(UsageEvent.idempotency_key == idem_use))
        ).scalars().first()
        if ue is None:
            db.add(
                UsageEvent(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    subscription_id=sub.id,
                    feature_key=fkey,
                    quantity=used_qty,
                    unit="INFERENCE" if "ai" in fkey else "API_CALL",
                    period_start=period_start,
                    period_end=period_end,
                    idempotency_key=idem_use,
                )
            )

        branding = (
            await db.execute(select(TenantBranding).where(TenantBranding.organization_id == org.id))
        ).scalars().first()
        if branding is None:
            db.add(
                TenantBranding(
                    id=str(uuid.uuid4()),
                    organization_id=org.id,
                    primary_color=pcolor,
                    secondary_color=scolor,
                    portal_title=title,
                    support_email=sup_email,
                )
            )

    await db.flush()
    return plan_ids


async def _seed_care_companion_and_interop(
    db: AsyncSession,
    *,
    aurora_org_id: str,
    admin_id: str,
    doctor_id: str,
    nurse_id: str,
    primary_patient: Patient,
    primary_encounter: Encounter,
    caregiver_user_id: str,
) -> None:
    now = datetime.now(timezone.utc)

    # 1. Caregiver authorization + explicit CAREGIVER_ACCESS consent
    existing_cg = (
        await db.execute(
            select(CaregiverAuthorization).where(
                CaregiverAuthorization.organization_id == aurora_org_id,
                CaregiverAuthorization.patient_id == primary_patient.id,
                CaregiverAuthorization.caregiver_user_id == caregiver_user_id,
            )
        )
    ).scalars().first()
    if existing_cg is None:
        db.add(
            CaregiverAuthorization(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                patient_id=primary_patient.id,
                caregiver_user_id=caregiver_user_id,
                relationship_type="SPOUSE",
                permissions="FULL_CARE_DELEGATE",
                is_active=True,
                granted_by_user_id=primary_patient.user_id or admin_id,
                delegation_notes="[SYNTHETIC_DEMO] Authorized spouse caregiver delegate",
            )
        )

    existing_consent = (
        await db.execute(
            select(PatientConsentRecord).where(
                PatientConsentRecord.organization_id == aurora_org_id,
                PatientConsentRecord.patient_id == primary_patient.id,
                PatientConsentRecord.consent_type == "CAREGIVER_ACCESS",
            )
        )
    ).scalars().first()
    if existing_consent is None:
        db.add(
            PatientConsentRecord(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                patient_id=primary_patient.id,
                consent_type="CAREGIVER_ACCESS",
                granted=True,
                effective_seq=1,
                event_action="GRANT",
                created_by_user_id=primary_patient.user_id or admin_id,
                notes="[SYNTHETIC_DEMO] Initial caregiver access consent grant",
            )
        )

    # 2. Emergency Profile + Governance Policy + Active Patient Instruction
    ep = (
        await db.execute(
            select(HospitalEmergencyProfile).where(
                HospitalEmergencyProfile.organization_id == aurora_org_id,
                HospitalEmergencyProfile.department_id.is_(None),
            )
        )
    ).scalars().first()
    if ep is None:
        ep = HospitalEmergencyProfile(
            id=str(uuid.uuid4()),
            organization_id=aurora_org_id,
            jurisdiction_code="IN-KA-BLR",
            primary_emergency_number="112",
            ambulance_dispatch_number="108",
            hospital_ed_hotline="+91-80-4567-8911",
            er_routing_path="/care-companion/emergency",
            localized_emergency_banners_json={"en": "Call 112 or proceed to Emergency Department immediately for chest pain or severe dyspnea."},
            emergency_trigger_keywords_json=["chest pain", "shortness of breath", "fainting", "severe bleeding"],
            is_active=True,
            updated_by_user_id=admin_id,
        )
        db.add(ep)
        await db.flush()

    pol = (
        await db.execute(
            select(ClinicalGovernancePolicy).where(
                ClinicalGovernancePolicy.organization_id == aurora_org_id,
                ClinicalGovernancePolicy.policy_code == "DEFAULT_CARE_COMPANION_POLICY",
            )
        )
    ).scalars().first()
    if pol is None:
        db.add(
            ClinicalGovernancePolicy(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                policy_code="DEFAULT_CARE_COMPANION_POLICY",
                nurse_allowed_categories_json=["MEDICATION_GUIDANCE", "FOLLOW_UP_PREP", "DIET_ACTIVITY"],
                wound_care_requires_competency=True,
                nurse_competency_user_ids_json=[nurse_id],
                is_synthetic_demo=True,
                clinical_board_approved_by=doctor_id,
                approved_at=now,
                is_active=True,
            )
        )

    existing_instr = (
        await db.execute(
            select(PatientInstruction).where(
                PatientInstruction.organization_id == aurora_org_id,
                PatientInstruction.patient_id == primary_patient.id,
            )
        )
    ).scalars().first()
    if existing_instr is None:
        summary_text = "[SYNTHETIC_DEMO] Post-discharge cardiology care plan: blood pressure control and daily weight check."
        content_hash = hashlib.sha256(summary_text.encode("utf-8")).hexdigest()
        instr = PatientInstruction(
            id=str(uuid.uuid4()),
            organization_id=aurora_org_id,
            patient_id=primary_patient.id,
            encounter_id=primary_encounter.id,
            instruction_series_id=str(uuid.uuid4()),
            version_number=1,
            instruction_scope="DISCHARGE",
            template_category="CARDIOLOGY_DISCHARGE",
            clinical_content_classification="APPROVED_CLINICAL_TEMPLATE",
            status="ACTIVE",
            applicable_domains_json=["MEDICATION", "FOLLOW_UP", "WARNING_SIGNS"],
            emergency_profile_id=ep.id,
            author_user_id=doctor_id,
            approved_by_user_id=doctor_id,
            approved_by_role="DOCTOR",
            condition_summary_plain=summary_text,
            follow_up_summary="Follow up with Internal Medicine / Cardiology in 14 days with repeat lipid panel.",
            warning_signs_json=["Chest tightness or radiating pain", "Resting SpO2 < 92%", "Sudden dizziness"],
            source_content_hash=content_hash,
            effective_at=now - timedelta(hours=12),
        )
        db.add(instr)
        await db.flush()
        db.add(
            PatientInstructionItem(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                patient_instruction_id=instr.id,
                item_type="MEDICATION",
                display_order=1,
                title="Amlodipine 5mg Oral Tablet",
                plain_language_text="Take one 5mg tablet every morning after breakfast to manage blood pressure.",
                timing_instruction="08:00 AM daily",
            )
        )

    # 3. Interoperability Endpoints, HL7 Events & Terminology Crosswalks
    ep_fhir = (
        await db.execute(
            select(IntegrationEndpoint).where(
                IntegrationEndpoint.organization_id == aurora_org_id,
                IntegrationEndpoint.name == "Local Synthetic FHIR R4 Gateway",
            )
        )
    ).scalars().first()
    if ep_fhir is None:
        ep_fhir = IntegrationEndpoint(
            id=str(uuid.uuid4()),
            organization_id=aurora_org_id,
            name="Local Synthetic FHIR R4 Gateway",
            system_type="FHIR_R4",
            base_url="http://127.0.0.1:8080/api/v1/fhir",
            auth_type="SMART_OIDC",
            smart_scopes=["user/Patient.read", "user/Observation.read", "user/Bundle.write"],
            is_active=True,
            health_status="SIMULATED_LOCAL",
            last_heartbeat_at=now,
            created_by_user_id=admin_id,
            metadata_json={"mode": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY", "abdm_mode": "SYNTHETIC_READINESS_ONLY"},
        )
        db.add(ep_fhir)

    ep_hl7 = (
        await db.execute(
            select(IntegrationEndpoint).where(
                IntegrationEndpoint.organization_id == aurora_org_id,
                IntegrationEndpoint.name == "Synthetic HL7 v2 MLLP Listener",
            )
        )
    ).scalars().first()
    if ep_hl7 is None:
        ep_hl7 = IntegrationEndpoint(
            id=str(uuid.uuid4()),
            organization_id=aurora_org_id,
            name="Synthetic HL7 v2 MLLP Listener",
            system_type="HL7_V2",
            base_url="mllp://127.0.0.1:2575",
            auth_type="MTLS_SANDBOX",
            smart_scopes=[],
            is_active=True,
            health_status="SIMULATED_LOCAL",
            last_heartbeat_at=now,
            created_by_user_id=admin_id,
            metadata_json={"mode": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY"},
        )
        db.add(ep_hl7)
    await db.flush()

    adt_raw = f"MSH|^~\\&|AURORA_ADT|AURORA|MEDIVORA|LOCAL|20261127120000||ADT^A01|MSG-AUR-ADT-001|P|2.5.1\rPID|1||{primary_patient.mrn}^^^AURORA^MR||Mehta^Rajesh||19780514|M\r"
    oru_raw = f"MSH|^~\\&|AURORA_LIS|AURORA|MEDIVORA|LOCAL|20261127121500||ORU^R01|MSG-AUR-ORU-001|P|2.5.1\rPID|1||{primary_patient.mrn}^^^AURORA^MR||Mehta^Rajesh||19780514|M\rOBX|1|NM|2160-0^Serum Creatinine^LN||1.35|mg/dL|0.7-1.2|H|||F\r"

    for ext_id, msg_type, raw_msg in (
        ("MSG-AUR-ADT-001", "ADT^A01", adt_raw),
        ("MSG-AUR-ORU-001", "ORU^R01", oru_raw),
    ):
        ev = (
            await db.execute(
                select(InteroperabilityMessageEvent).where(
                    InteroperabilityMessageEvent.organization_id == aurora_org_id,
                    InteroperabilityMessageEvent.protocol == "HL7_V2",
                    InteroperabilityMessageEvent.external_message_id == ext_id,
                )
            )
        ).scalars().first()
        if ev is None:
            db.add(
                InteroperabilityMessageEvent(
                    id=str(uuid.uuid4()),
                    organization_id=aurora_org_id,
                    endpoint_id=ep_hl7.id,
                    protocol="HL7_V2",
                    message_type=msg_type,
                    external_message_id=ext_id,
                    payload_sha256=hashlib.sha256(raw_msg.encode("utf-8")).hexdigest(),
                    raw_payload=raw_msg,
                    ack_code="AA",
                    ack_payload=f"MSH|^~\\&|MEDIVORA|LOCAL|AURORA|AURORA|20261127120001||ACK|{ext_id}|P|2.5.1\rMSA|AA|{ext_id}\r",
                    status="PROCESSED",
                    mapped_resource_refs=[f"Patient/{primary_patient.id}", f"Encounter/{primary_encounter.id}"],
                    processed_at=now,
                )
            )

    existing_term = (
        await db.execute(
            select(TerminologyMappingRecord).where(
                TerminologyMappingRecord.organization_id == aurora_org_id,
            ).limit(1)
        )
    ).scalars().first()
    if existing_term is None:
        db.add_all([
            TerminologyMappingRecord(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                source_system="LOCAL_LIS",
                source_code="CREAT",
                source_display="Serum Creatinine",
                target_system="LOINC",
                target_code="2160-0",
                target_display="Creatinine [Mass/volume] in Serum or Plasma",
                mapping_status="MAPPED",
                provenance_source="MEDIVORA_LOCAL_CROSSWALK",
                license_notice="SYNTHETIC_DEMO crosswalk — verify local LOINC/SNOMED licensing before clinical production.",
                confidence=0.99,
                reviewed_by_user_id=doctor_id,
            ),
            TerminologyMappingRecord(
                id=str(uuid.uuid4()),
                organization_id=aurora_org_id,
                source_system="LOCAL_LIS",
                source_code="HBA1C",
                source_display="Hemoglobin A1c",
                target_system="LOINC",
                target_code="4548-4",
                target_display="Hemoglobin A1c/Hemoglobin.total in Blood",
                mapping_status="MAPPED",
                provenance_source="MEDIVORA_LOCAL_CROSSWALK",
                license_notice="SYNTHETIC_DEMO crosswalk — verify local LOINC/SNOMED licensing before clinical production.",
                confidence=0.99,
                reviewed_by_user_id=doctor_id,
            ),
        ])
    await db.flush()


async def _seed_governance_and_workforce(
    *,
    app_url: str,
    admin_url: str,
    aurora_org_id: str,
    tech_admin_id: str,
    clinical_doc_id: str,
    creator_user_id: str,
    quality_director_id: str,
) -> None:
    app_engine = create_async_engine(app_url, echo=False, future=True)
    admin_engine = create_async_engine(admin_url, echo=False, future=True)
    app_factory = async_sessionmaker(bind=app_engine, class_=AsyncSession, expire_on_commit=False)
    admin_factory = async_sessionmaker(bind=admin_engine, class_=AsyncSession, expire_on_commit=False)
    report = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))

    try:
        async with app_factory() as db:
            await set_tenant_rls_context(db, aurora_org_id)

            # 1. Feature definitions
            added_features = 0
            for fdef in FEATURE_CATALOG:
                exists = (
                    await db.execute(
                        select(MLFeatureDefinition).where(
                            MLFeatureDefinition.organization_id == aurora_org_id,
                            MLFeatureDefinition.feature_name == fdef.feature_name,
                            MLFeatureDefinition.feature_version == fdef.feature_version,
                        )
                    )
                ).scalars().first()
                if not exists:
                    db.add(
                        MLFeatureDefinition(
                            id=str(uuid.uuid4()),
                            organization_id=aurora_org_id,
                            feature_name=fdef.feature_name,
                            feature_version=fdef.feature_version,
                            feature_group=fdef.feature_group,
                            data_type=fdef.data_type,
                            unit_of_measure=fdef.unit_of_measure,
                            source_table=fdef.source_table,
                            source_column=fdef.source_column,
                            temporal_window_hours=fdef.temporal_window_hours,
                            lookahead_restriction_hours=fdef.lookahead_restriction_hours,
                            is_available_at_prediction_time=fdef.is_available_at_prediction_time,
                            availability_latency_minutes=0,
                            missingness_handling=fdef.missingness_handling,
                            imputation_strategy=fdef.imputation_strategy,
                            default_imputation_value="0",
                            query_specification=f"SELECT {fdef.source_column} FROM {fdef.source_table} WHERE observed_at <= index_ts",
                            value_constraints={"min": fdef.min_plausible, "max": fdef.max_plausible},
                            clinical_rationale=fdef.clinical_rationale,
                            is_active=True,
                        )
                    )
                    added_features += 1
            await db.commit()
            print(f"  [ML] Feature definitions ({FEATURE_SET_VERSION}): {added_features} newly registered.")

            # 2. Register + dual-approve Model A and Model B
            model_configs = [
                (
                    "30D_UNPLANNED_READMISSION",
                    "medivora_readmission_30d",
                    "BINARY_CLASSIFICATION",
                    "READMISSION",
                    "Predicts 30-day unplanned all-cause hospital readmission risk following inpatient discharge.",
                    "Non-autonomous discharge planning decision support in adult inpatient cohorts.",
                    "PROHIBITED from autonomous discharge, triage refusal, or insurer billing/coverage denial.",
                ),
                (
                    "30D_SEVERE_DETERIORATION",
                    "medivora_deterioration_30d",
                    "BINARY_CLASSIFICATION",
                    "DETERIORATION",
                    "Predicts 30-day severe clinical deterioration (ICU transfer, emergency admission, or mortality proxy).",
                    "Non-autonomous post-discharge rapid outreach & remote monitoring prioritization.",
                    "PROHIBITED from autonomous clinical escalation without attending clinician review.",
                ),
            ]
            approved_versions: dict[str, MLModelVersion] = {}
            for endpoint, model_name, task_type, domain, purpose, intended, prohibited in model_configs:
                manifest = report["models"][endpoint]
                model_row = (
                    await db.execute(
                        select(MLModel).where(
                            MLModel.organization_id == aurora_org_id,
                            MLModel.model_name == model_name,
                        )
                    )
                ).scalars().first()
                if model_row is None:
                    model_row = await GovernanceWorkflowService.create_model(
                        db,
                        aurora_org_id,
                        MLModelCreateRequest(
                            model_name=model_name,
                            task_type=task_type,
                            clinical_domain=domain,
                            description=purpose,
                        ),
                    )
                ver_row = (
                    await db.execute(
                        select(MLModelVersion).where(
                            MLModelVersion.organization_id == aurora_org_id,
                            MLModelVersion.model_id == model_row.id,
                            MLModelVersion.version == manifest["version"],
                        )
                    )
                ).scalars().first()
                if ver_row is None:
                    ver_row = await GovernanceWorkflowService.create_model_version(
                        db,
                        aurora_org_id,
                        creator_user_id,
                        MLModelVersionCreateRequest(
                            model_id=model_row.id,
                            version=manifest["version"],
                            model_purpose=purpose,
                            target_endpoint=endpoint,
                            target_definition=f"Synthea ground-truth label for {endpoint} within 30d post-discharge.",
                            intended_use_specification=intended,
                            prohibited_use_limitations=prohibited,
                            artifact_uri=manifest["artifact_uri"],
                            artifact_sha256=manifest["artifact_sha256"],
                            feature_set_version=manifest["feature_set_version"],
                            hyperparameters={
                                "base_algorithm": manifest["base_algorithm"],
                                "calibration_method": manifest["calibration_method"],
                                "operating_thresholds": manifest["operating_thresholds"],
                            },
                            training_dataset_summary=report["cohort_summary"],
                            evaluation_metrics={
                                "evidence_disclaimer": manifest["evidence_disclaimer"],
                                "calibrated_champion_holdout": manifest["calibrated_champion_holdout"],
                                "candidate_comparison": manifest["candidate_comparison"],
                                "global_shap_importance": manifest["global_shap_importance"],
                            },
                            training_code_repository="https://github.com/medivora-ai/medivora-phase5",
                            training_code_commit_hash=manifest["training_code_commit_hash"],
                            training_environment_spec={"python": "3.13", "sklearn": "calibrated", "xgboost": "enabled"},
                            training_dataset_uri=manifest["training_dataset_uri"],
                            training_dataset_sha256=manifest["training_dataset_sha256"],
                        ),
                    )
                if ver_row.status == "DRAFT":
                    ver_row = await GovernanceWorkflowService.transition_model_version(db, aurora_org_id, ver_row.id, "EVALUATED")
                if ver_row.status == "EVALUATED":
                    ver_row = await GovernanceWorkflowService.transition_model_version(db, aurora_org_id, ver_row.id, "CANDIDATE")
                if ver_row.status == "CANDIDATE":
                    res_app = await GovernanceWorkflowService.record_approval_event(
                        db,
                        aurora_org_id,
                        ver_row.id,
                        tech_admin_id,
                        ModelApprovalEventRequest(
                            event_type="SUBMITTED_FOR_REVIEW",
                            review_decision="SUBMITTED",
                            review_notes="Submitted Synthea-validated v1.0.0 artifact for dual technical & clinical review.",
                        ),
                    )
                    ver_row.status = res_app["new_status"]
                if ver_row.status == "TECHNICAL_REVIEW":
                    res_app = await GovernanceWorkflowService.record_approval_event(
                        db,
                        aurora_org_id,
                        ver_row.id,
                        tech_admin_id,
                        ModelApprovalEventRequest(
                            event_type="TECHNICAL_APPROVAL",
                            review_decision="APPROVED",
                            review_notes="Verified leakage-free point-in-time extraction, isotonic calibration, and SHA-256 digest.",
                        ),
                    )
                    ver_row.status = res_app["new_status"]
                if ver_row.status == "CLINICAL_REVIEW":
                    res_app = await GovernanceWorkflowService.record_approval_event(
                        db,
                        aurora_org_id,
                        ver_row.id,
                        clinical_doc_id,
                        ModelApprovalEventRequest(
                            event_type="CLINICAL_APPROVAL",
                            review_decision="APPROVED",
                            review_notes="Approved strictly as non-autonomous clinician advisory support.",
                            ethical_bias_attestation="Subgroup disparity & missingness sensitivity reviewed; non-efficacy synthetic scope documented.",
                        ),
                    )
                    ver_row.status = res_app["new_status"]
                approved_versions[endpoint] = ver_row

            # Ensure CHAMPION stage + manifest_signature using admin connection if column grants restrict medivora_app
            async with admin_factory() as adm_db:
                for endpoint, ver_row in approved_versions.items():
                    if ver_row.status == "APPROVED" and (
                        getattr(ver_row, "deployment_stage", "NONE") != "CHAMPION"
                        or not getattr(ver_row, "manifest_signature", None)
                    ):
                        sig = compute_manifest_signature(
                            target_endpoint=endpoint,
                            version=ver_row.version,
                            artifact_sha256=ver_row.artifact_sha256,
                        )
                        await adm_db.execute(
                            text(
                                "UPDATE ml_model_versions SET deployment_stage = 'CHAMPION', "
                                "traffic_split_pct = 100.0, manifest_signature = :sig "
                                "WHERE id = :vid AND organization_id = :oid"
                            ),
                            {"sig": sig, "vid": ver_row.id, "oid": aurora_org_id},
                        )
                await adm_db.commit()

            # 3. Run initial governed predictions + clinician review + evidence + drift
            inpatients = (
                await db.execute(
                    select(Encounter)
                    .where(
                        Encounter.organization_id == aurora_org_id,
                        Encounter.encounter_type == "INPATIENT",
                        Encounter.status == "COMPLETED",
                        Encounter.ended_at.isnot(None),
                    )
                    .order_by(desc(Encounter.started_at))
                    .limit(20)
                )
            ).scalars().all()

            existing_preds = (
                await db.execute(
                    select(MLPredictionLog).where(MLPredictionLog.organization_id == aurora_org_id).limit(1)
                )
            ).scalars().first()
            if existing_preds is None and inpatients:
                created_preds = []
                now_clamp = datetime.now(timezone.utc) - timedelta(minutes=1)
                for idx, enc in enumerate(inpatients[:5]):
                    ep = "30D_UNPLANNED_READMISSION" if idx % 2 == 0 else "30D_SEVERE_DETERIORATION"
                    idx_ts = enc.ended_at if enc.ended_at.tzinfo else enc.ended_at.replace(tzinfo=timezone.utc)
                    res = await RiskInferenceService.run_prediction(
                        db=db,
                        organization_id=aurora_org_id,
                        patient_id=enc.patient_id,
                        encounter_id=enc.id,
                        target_endpoint=ep,
                        prediction_index_timestamp=min(idx_ts, now_clamp),
                        simulate_insufficient_data=(idx == 4),
                        trigger_sentinel_alert=True,
                    )
                    created_preds.append(res["prediction"])
                print(f"  [ML] Generated {len(created_preds)} governed predictions.")

                first_scored = next((p for p in created_preds if p.calibrated_probability is not None), None)
                if first_scored:
                    await GovernanceWorkflowService.submit_clinician_review(
                        db,
                        aurora_org_id,
                        first_scored.id,
                        clinical_doc_id,
                        ClinicianReviewCreateRequest(
                            disposition="AGREED_MONITORING_INTENSIFIED",
                            override_risk="NOT_APPLICABLE",
                            clinical_notes="[SYNTHETIC_DEMO] Scheduled 72-hour post-discharge nurse tele-triage check.",
                        ),
                    )

                sample_enc = inpatients[0]
                start_ts = sample_enc.ended_at
                end_ts = start_ts + timedelta(days=35)
                ev = await GovernanceWorkflowService.ingest_evidence(
                    db,
                    aurora_org_id,
                    EvidenceIngestRequest(
                        patient_id=sample_enc.patient_id,
                        index_encounter_id=sample_enc.id,
                        target_endpoint="30D_UNPLANNED_READMISSION",
                        evidence_source_type="REGIONAL_HIE_ADT_FEED",
                        source_feed_identifier=f"hie-adt-local-{sample_enc.id[:8]}",
                        raw_payload={"source": "Local Synthetic HIE ADT", "events_within_30d": 0},
                        surveillance_start_timestamp=start_ts,
                        surveillance_end_timestamp=end_ts,
                    ),
                )
                ev = await GovernanceWorkflowService.verify_evidence(
                    db,
                    aurora_org_id,
                    ev.id,
                    quality_director_id,
                    external_receipt_id=f"HIE-RCPT-{sample_enc.id[:12].upper()}",
                )
                await GovernanceWorkflowService.record_ground_truth_outcome(
                    db,
                    aurora_org_id,
                    OutcomeRecordCreateRequest(
                        patient_id=sample_enc.patient_id,
                        index_encounter_id=sample_enc.id,
                        prediction_id=created_preds[0].id,
                        evidence_record_id=ev.id,
                        target_endpoint="30D_UNPLANNED_READMISSION",
                        outcome_state="NO_EVENT_FULL_FOLLOWUP",
                        observation_window_days=30,
                        ascertainment_source="REGIONAL_HIE_ADT_FEED",
                    ),
                )

            existing_drift = (
                await db.execute(
                    select(MLDriftMetric).where(MLDriftMetric.organization_id == aurora_org_id).limit(1)
                )
            ).scalars().first()
            if existing_drift is None:
                for _ep, ver_row in approved_versions.items():
                    await DriftMonitoringService.compute_and_record_drift(db, aurora_org_id, ver_row.id, window_days=30)

        # 4. Workforce capacity scenarios (using admin_factory with bypass_rls or tenant RLS)
        async with admin_factory() as adm_db:
            await adm_db.execute(text("SET LOCAL app.bypass_rls = 'true'"))
            existing_wf = (
                await adm_db.execute(
                    select(WorkforceCapacityScenario).where(
                        WorkforceCapacityScenario.organization_id == aurora_org_id,
                    ).limit(1)
                )
            ).scalars().first()
            if existing_wf is None:
                computed = await CapacityForecastingService.get_workforce_capacity_planning(
                    db=adm_db,
                    organization_id=aurora_org_id,
                    demand_growth_pct=8.5,
                    best_case_upside_pct=15.0,
                )
                roles = computed.get("practice_roles", [])
                snapshot = {
                    "rolling_quarters": computed.get("rolling_quarters", []),
                    "hiring_signals": sum(1 for r in roles if r.get("recommended_action") == "IN_HOUSE_HIRING"),
                    "cross_skill_signals": sum(1 for r in roles if r.get("recommended_action") == "CROSS_SKILL_INTERNAL"),
                    "mape": computed.get("forecast_accuracy", {}).get("mean_abs_pct_error_mape"),
                }
                adm_db.add_all([
                    WorkforceCapacityScenario(
                        id=str(uuid.uuid4()),
                        organization_id=aurora_org_id,
                        created_by_user_id=tech_admin_id,
                        scenario_name="Q1 Cardiology & ICU Demand Surge (+8.5%)",
                        practice_area="ALL",
                        demand_growth_pct=8.5,
                        best_case_upside_pct=15.0,
                        notes="[SYNTHETIC_DEMO] Baseline winter respiratory + cardiology volume scenario.",
                        forecast_snapshot=snapshot,
                        is_archived=False,
                    ),
                    WorkforceCapacityScenario(
                        id=str(uuid.uuid4()),
                        organization_id=aurora_org_id,
                        created_by_user_id=clinical_doc_id,
                        scenario_name="Baseline Steady-State Staffing Plan",
                        practice_area="ALL",
                        demand_growth_pct=0.0,
                        best_case_upside_pct=10.0,
                        notes="[SYNTHETIC_DEMO] Current shift capacity benchmark.",
                        forecast_snapshot=snapshot,
                        is_archived=False,
                    ),
                ])
                await adm_db.commit()
                print("  [WORKFORCE] Seeded 2 WorkforceCapacityScenario records for Aurora General Hospital.")
    finally:
        await app_engine.dispose()
        await admin_engine.dispose()


async def seed_local_demo() -> None:
    if os.environ.get("ALLOW_SYNTHETIC_DEMO_SEED", "").strip().lower() != "true":
        raise RuntimeError("Refusing synthetic seed: ALLOW_SYNTHETIC_DEMO_SEED=true must be explicitly set.")

    demo_password = os.environ.get("DEMO_ACCOUNT_PASSWORD", "").strip()
    if len(demo_password) < 12:
        raise RuntimeError(
            "DEMO_ACCOUNT_PASSWORD must be provided via environment (>=12 chars; run init-env first)."
        )

    admin_url = _asyncpg_url(os.environ["POSTGRES_ADMIN_URL"])
    app_url = _asyncpg_url(os.environ.get("APP_RUNTIME_DATABASE_URL") or os.environ["DATABASE_URL"])

    print("=" * 70)
    print("MEDIVORA AI — LOCAL RELEASE DETERMINISTIC SEED (SYNTHETIC_DEMO)")
    print("=" * 70)

    admin_engine = create_async_engine(admin_url, echo=False, future=True)
    admin_factory = async_sessionmaker(bind=admin_engine, class_=AsyncSession, expire_on_commit=False)
    pw_hash = hash_password(demo_password)

    try:
        async with admin_factory() as db:
            await db.execute(text("SET LOCAL app.bypass_rls = 'true'"))

            # 1. Organizations (Platform Control + 2 Multi-Tenant Hospitals)
            platform_org = await _ensure_org(
                db,
                name="MediVora Platform Control",
                license_number="PLATFORM-CONTROL-2026",
                contact_email="platform@medivora.ai",
                country_code="US",
                timezone_name="UTC",
            )
            aurora_org = await _ensure_org(
                db,
                name="Aurora General Hospital",
                license_number="AURORA-MEDIVORA-2026",
                contact_email="admin.aurora@medivora.ai",
                country_code="IN",
                timezone_name="Asia/Kolkata",
            )
            veritas_org = await _ensure_org(
                db,
                name="Veritas Clinical Center",
                license_number="VERITAS-MEDIVORA-2026",
                contact_email="admin.veritas@medivora.ai",
                country_code="US",
                timezone_name="America/New_York",
            )

            # 2. Users across all 6 core roles + governance separation-of-duties + second org
            platform_admin = await _ensure_user(
                db,
                organization_id=platform_org.id,
                email="platform.admin@medivora.ai",
                full_name="Samira Khan (Platform Super Admin)",
                role="PLATFORM_SUPER_ADMIN",
                pw_hash=pw_hash,
            )
            admin_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="admin.aurora@medivora.ai",
                full_name="Dr. Ramesh Gupta (Hospital Admin — Aurora)",
                role="ADMIN",
                pw_hash=pw_hash,
            )
            doctor_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="doctor.aurora@medivora.ai",
                full_name="Dr. Priya Sharma, MD (Internal Medicine — Aurora)",
                role="DOCTOR",
                pw_hash=pw_hash,
            )
            nurse_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="nurse.aurora@medivora.ai",
                full_name="Anjali Rao, RN (Care Coordinator — Aurora)",
                role="NURSE",
                pw_hash=pw_hash,
            )
            patient_user_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="patient.aurora@medivora.ai",
                full_name="Rajesh Mehta (Patient Portal — Aurora)",
                role="PATIENT",
                pw_hash=pw_hash,
            )
            caregiver_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="caregiver.aurora@medivora.ai",
                full_name="Meera Mehta (Authorized Caregiver — Aurora)",
                role="CAREGIVER",
                pw_hash=pw_hash,
            )
            quality_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="quality.aurora@medivora.ai",
                full_name="Dr. Elena Vance (Quality Director — Aurora)",
                role="QUALITY_DIRECTOR",
                pw_hash=pw_hash,
            )
            ml_creator_aurora = await _ensure_user(
                db,
                organization_id=aurora_org.id,
                email="ml.scientist.aurora@medivora.ai",
                full_name="Dr. Maya Lin (ML Registry — Aurora)",
                role="DOCTOR",
                pw_hash=pw_hash,
            )

            admin_veritas = await _ensure_user(
                db,
                organization_id=veritas_org.id,
                email="admin.veritas@medivora.ai",
                full_name="Marcus Vance (Hospital Admin — Veritas)",
                role="ADMIN",
                pw_hash=pw_hash,
            )
            doctor_veritas = await _ensure_user(
                db,
                organization_id=veritas_org.id,
                email="doctor.veritas@medivora.ai",
                full_name="Dr. Kabir Verma, MD (Cardiology — Veritas)",
                role="DOCTOR",
                pw_hash=pw_hash,
            )
            patient_user_veritas = await _ensure_user(
                db,
                organization_id=veritas_org.id,
                email="patient.veritas@medivora.ai",
                full_name="Vikram Patel (Patient Portal — Veritas)",
                role="PATIENT",
                pw_hash=pw_hash,
            )

            # 3. Synthetic patients + encounters + labs + vitals for Aurora (5) and Veritas (2)
            aurora_patients_specs = [
                ("MRN-MEHTA-001", "Rajesh", "Mehta", "1978-05-14", "MALE", "B+", "+91-9876543210", "patient.aurora@medivora.ai",
                 {"sbp": 158, "dbp": 94, "hr": 86, "rr": 18, "temp": 37.1, "spo2": 95.0, "glucose": 144.0, "bmi": 28.4},
                 ("Penicillin", "DRUG", "SEVERE", "Anaphylaxis / Angioedema"), "Hypertensive Urgency & Type 2 Diabetes", "I10", "Acute hypertensive urgency with chest tightness", patient_user_aurora.id),
                ("MRN-AUR-002", "Ananya", "Sen", "1992-11-23", "FEMALE", "A+", "+91-9876543211", "ananya.sen@aurora.medivora.ai",
                 {"sbp": 118, "dbp": 76, "hr": 72, "rr": 15, "temp": 36.6, "spo2": 99.0, "glucose": 96.0, "bmi": 21.8},
                 ("Aspirin", "DRUG", "MODERATE", "Bronchospasm"), "Persistent Bronchial Asthma", "J45.909", "Seasonal asthma exacerbation", None),
                ("MRN-AUR-003", "Vikram", "Singh", "1965-03-09", "MALE", "O+", "+91-9876543212", "vikram.singh@aurora.medivora.ai",
                 {"sbp": 182, "dbp": 104, "hr": 102, "rr": 22, "temp": 38.2, "spo2": 90.0, "glucose": 225.0, "bmi": 31.0},
                 None, "Congestive Heart Failure & COPD", "I50.9", "Acute dyspnea and hypoxemia", None),
                ("MRN-AUR-004", "Priyanka", "Nair", "1988-08-30", "FEMALE", "AB-", "+91-9876543213", "priyanka.nair@aurora.medivora.ai",
                 {"sbp": 124, "dbp": 80, "hr": 76, "rr": 16, "temp": 36.8, "spo2": 98.0, "glucose": 102.0, "bmi": 23.2},
                 ("Sulfa Drugs", "DRUG", "MODERATE", "Maculopapular Rash"), "Post-Operative Recovery Monitoring", "Z48.8", "Post-arthroplasty inpatient observation", None),
                ("MRN-AUR-005", "Arjun", "Rao", "2001-01-18", "MALE", "O-", "+91-9876543214", "arjun.rao@aurora.medivora.ai",
                 {"sbp": 116, "dbp": 74, "hr": 68, "rr": 14, "temp": 36.5, "spo2": 99.5, "glucose": 88.0, "bmi": 22.0},
                 ("Peanuts", "FOOD", "SEVERE", "Laryngeal edema"), "Community-Acquired Pneumonia (Resolved)", "J18.9", "Fever and productive cough", None),
            ]
            aurora_patients = []
            aurora_encs = []
            for spec in aurora_patients_specs:
                p, e = await _ensure_patient_bundle(
                    db,
                    org_id=aurora_org.id,
                    doctor_id=doctor_aurora.id,
                    mrn=spec[0], first_name=spec[1], last_name=spec[2], dob=spec[3], gender=spec[4],
                    blood_group=spec[5], phone=spec[6], email=spec[7], vitals=spec[8], allergy=spec[9],
                    condition_desc=spec[10], condition_code=spec[11], complaint=spec[12], patient_user_id=spec[13],
                )
                aurora_patients.append(p)
                aurora_encs.append(e)

            veritas_pat1, _ = await _ensure_patient_bundle(
                db,
                org_id=veritas_org.id,
                doctor_id=doctor_veritas.id,
                mrn="MRN-VER-001", first_name="Vikram", last_name="Patel", dob="1974-09-12", gender="MALE",
                blood_group="A+", phone="+1-212-555-0101", email="patient.veritas@medivora.ai",
                vitals={"sbp": 136, "dbp": 86, "hr": 78, "rr": 16, "temp": 36.9, "spo2": 97.0, "glucose": 118.0, "bmi": 26.4},
                allergy=None, condition_desc="Stable Angina Pectoris", condition_code="I20.9",
                complaint="Exertional chest discomfort evaluation", patient_user_id=patient_user_veritas.id,
            )
            await _ensure_patient_bundle(
                db,
                org_id=veritas_org.id,
                doctor_id=doctor_veritas.id,
                mrn="MRN-VER-002", first_name="Elena", last_name="Brooks", dob="1985-04-21", gender="FEMALE",
                blood_group="O+", phone="+1-212-555-0102", email="elena.brooks@veritas.medivora.ai",
                vitals={"sbp": 120, "dbp": 78, "hr": 70, "rr": 15, "temp": 36.7, "spo2": 99.0, "glucose": 92.0, "bmi": 22.4},
                allergy=None, condition_desc="Atrial Fibrillation (Paroxysmal)", condition_code="I48.0",
                complaint="Palpitations follow-up", patient_user_id=None,
            )

            # High-risk alert for Aurora
            existing_alert = (
                await db.execute(
                    select(AlertNotification).where(AlertNotification.organization_id == aurora_org.id).limit(1)
                )
            ).scalars().first()
            if existing_alert is None:
                db.add(
                    AlertNotification(
                        id=str(uuid.uuid4()),
                        organization_id=aurora_org.id,
                        patient_id=aurora_patients[2].id,
                        alert_type="HIGH_RISK_VITALS",
                        severity="CRITICAL",
                        message=f"[SYNTHETIC_DEMO] Critical Alert: {aurora_patients[2].first_name} {aurora_patients[2].last_name} ({aurora_patients[2].mrn}) — SBP 182 mmHg, SpO2 90%",
                        is_read=False,
                    )
                )

            # 4. Veritas compact Sentinel departments/beds + task (Aurora gets full 300-bed seed below)
            veritas_dept = (
                await db.execute(select(Department).where(Department.organization_id == veritas_org.id).limit(1))
            ).scalars().first()
            if veritas_dept is None:
                v_ed = Department(
                    id=str(uuid.uuid4()), organization_id=veritas_org.id,
                    name="Veritas Emergency Department", code="V-ED", department_type="EMERGENCY",
                    floor="Ground", total_capacity=5,
                )
                v_card = Department(
                    id=str(uuid.uuid4()), organization_id=veritas_org.id,
                    name="Veritas Cardiac Care", code="V-CARD", department_type="INPATIENT",
                    floor="2nd Floor", total_capacity=5,
                )
                db.add_all([v_ed, v_card])
                await db.flush()
                for idx in range(1, 6):
                    db.add(HospitalBed(
                        id=str(uuid.uuid4()), organization_id=veritas_org.id, department_id=v_ed.id,
                        bed_number=f"V-ED-{idx:02d}", bed_type="ED_BAY",
                        current_status="OCCUPIED" if idx == 1 else "AVAILABLE",
                        current_patient_id=veritas_pat1.id if idx == 1 else None,
                        notes="SYNTHETIC_DEMO",
                    ))
                    db.add(HospitalBed(
                        id=str(uuid.uuid4()), organization_id=veritas_org.id, department_id=v_card.id,
                        bed_number=f"V-CARD-{idx:02d}", bed_type="GENERAL",
                        current_status="AVAILABLE", notes="SYNTHETIC_DEMO",
                    ))
                db.add(WorkflowTask(
                    id=str(uuid.uuid4()), organization_id=veritas_org.id, patient_id=veritas_pat1.id,
                    workflow_type="ED_ADMISSION_FLOW", stage="TRIAGE",
                    title="[SYNTHETIC_DEMO] Cardiology Telemetry Transfer",
                    status="PENDING", assigned_department_id=v_card.id, assigned_role="NURSE", sla_minutes=45,
                ))

            # 5. SaaS catalog, subscriptions, invoices, usage quotas, branding
            await _seed_saas_catalog_and_subscriptions(
                db,
                platform_admin_id=platform_admin.id,
                aurora_org=aurora_org,
                veritas_org=veritas_org,
            )

            # 6. Care Companion & Interoperability for Aurora
            await _seed_care_companion_and_interop(
                db,
                aurora_org_id=aurora_org.id,
                admin_id=admin_aurora.id,
                doctor_id=doctor_aurora.id,
                nurse_id=nurse_aurora.id,
                primary_patient=aurora_patients[0],
                primary_encounter=aurora_encs[0],
                caregiver_user_id=caregiver_aurora.id,
            )

            # 7. Aurora 300-bed Sentinel operational dataset
            sentinel_res = await seed_300bed_hospital_data(db, aurora_org.id, actor_user_id=admin_aurora.id)
            print(f"  [SENTINEL] Aurora General Hospital: {sentinel_res}")

            # Ensure audit log marker
            existing_audit = (
                await db.execute(
                    select(AuditLog).where(
                        AuditLog.organization_id == aurora_org.id,
                        AuditLog.action == "LOCAL_DEMO_SEED",
                    ).limit(1)
                )
            ).scalars().first()
            if existing_audit is None:
                db.add(
                    AuditLog(
                        organization_id=aurora_org.id,
                        user_id=admin_aurora.id,
                        action="LOCAL_DEMO_SEED",
                        resource_type="ORGANIZATION",
                        resource_id=aurora_org.id,
                        details={"scope": "SYNTHETIC_WORKFLOW_VALIDATION_ONLY", "tenants": 2},
                    )
                )
            await db.commit()

        # 8. Phase 5 ML Governance Registry + Predictions + Workforce Scenarios
        await _seed_governance_and_workforce(
            app_url=app_url,
            admin_url=admin_url,
            aurora_org_id=aurora_org.id,
            tech_admin_id=admin_aurora.id,
            clinical_doc_id=doctor_aurora.id,
            creator_user_id=ml_creator_aurora.id,
            quality_director_id=quality_aurora.id,
        )

        print("\n[SEED] Local demo dataset seeded cleanly and idempotently.")
        print("  Tenants:")
        print(f"    1. Aurora General Hospital ({aurora_org.id}) — PROFESSIONAL (ACTIVE)")
        print(f"    2. Veritas Clinical Center ({veritas_org.id}) — STARTER (ACTIVE)")
        print("  Accounts (password stored in gitignored .env.local-demo / .local-demo-credentials.txt):")
        print("    - platform.admin@medivora.ai         [PLATFORM_SUPER_ADMIN]")
        print("    - admin.aurora@medivora.ai           [ADMIN]")
        print("    - doctor.aurora@medivora.ai          [DOCTOR]")
        print("    - nurse.aurora@medivora.ai           [NURSE]")
        print("    - patient.aurora@medivora.ai         [PATIENT]")
        print("    - caregiver.aurora@medivora.ai       [CAREGIVER]")
        print("    - quality.aurora@medivora.ai         [QUALITY_DIRECTOR]")
        print("    - admin.veritas@medivora.ai          [ADMIN - Tenant 2]")
        print("    - doctor.veritas@medivora.ai         [DOCTOR - Tenant 2]")
        print("    - patient.veritas@medivora.ai        [PATIENT - Tenant 2]")
    finally:
        await admin_engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_local_demo())
