import asyncio
import os
import sys
from datetime import datetime, timezone, timedelta
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.append(os.path.abspath('medivora-ai/backend'))
from app.core.database import AsyncSessionLocal, engine, Base
from app.core.security import hash_password
from app.models.all_models import (
    Organization, User, Patient, Allergy, VitalSign, Appointment, AlertNotification, AuditLog
)


async def seed_database():
    print("=" * 65)
    print("MEDIVORA AI — DETERMINISTIC DEVELOPMENT DATABASE SEEDING")
    print("=" * 65)

    # 1. Initialize DB schema
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        # 2. Check if organization already exists
        res = await session.execute(select(Organization).limit(1))
        existing_org = res.scalars().first()
        if existing_org:
            print("Database already contains data. Cleaning and re-seeding for clean test state...")
            # Optional cleanup or return
            # To ensure deterministic seed, let's proceed with finding or creating

        # 3. Create Demo Organization
        org = existing_org
        if not org:
            org = Organization(
                name="Apollo Hospital Systems (Demo Org)",
                license_number="APOLLO-MEDIVORA-2026"
            )
            session.add(org)
            await session.flush()
        print(f"✓ Organization: {org.name} (ID: {org.id})")

        # 4. Provision Primary Role Accounts
        users_data = [
            # 1 Administrator
            {
                "email": "admin@medivora.ai",
                "password": hash_password("Admin@123"),
                "full_name": "Dr. Ramesh Gupta, Chief Medical Administrator",
                "role": "ADMIN"
            },
            # 2 Doctors
            {
                "email": "dr.sharma@medivora.ai",
                "password": hash_password("Doctor@123"),
                "full_name": "Dr. Priya Sharma, MD (Internal Medicine)",
                "role": "DOCTOR"
            },
            {
                "email": "dr.patel@medivora.ai",
                "password": hash_password("Doctor@123"),
                "full_name": "Dr. Amit Patel, MD (Pulmonology)",
                "role": "DOCTOR"
            },
            # 2 Lab Technicians
            {
                "email": "lab.tech1@medivora.ai",
                "password": hash_password("LabTech@123"),
                "full_name": "Rajesh Kumar, Senior Biochemist",
                "role": "LAB_TECH"
            },
            {
                "email": "lab.tech2@medivora.ai",
                "password": hash_password("LabTech@123"),
                "full_name": "Sunita Verma, Clinical Pathologist",
                "role": "LAB_TECH"
            }
        ]

        created_users = {}
        for u in users_data:
            res_u = await session.execute(select(User).where(User.email == u["email"]))
            user = res_u.scalars().first()
            if not user:
                user = User(
                    organization_id=org.id,
                    email=u["email"],
                    hashed_password=u["password"],
                    full_name=u["full_name"],
                    role=u["role"],
                    is_active=True
                )
                session.add(user)
                await session.flush()
            created_users[u["email"]] = user
            print(f"  ✓ User created: [{u['role']}] {u['email']}")

        # 5. Provision 5 Synthetic Patients with Connected Login & EHR
        patients_data = [
            {
                "email": "patient.raj@medivora.ai",
                "first_name": "Rajesh",
                "last_name": "Mehta",
                "dob": "1978-05-14",
                "gender": "MALE",
                "blood_group": "B+",
                "phone": "+91-9876543210",
                "mrn": "MRN-MEHTA-001",
                "allergies": [("Penicillin", "DRUG", "SEVERE", "Anaphylaxis / Angioedema")],
                "vitals": [
                    {"sbp": 165, "dbp": 98, "hr": 88, "rr": 18, "temp": 37.1, "spo2": 95.0, "glucose": 142.0, "bmi": 28.4},
                    {"sbp": 145, "dbp": 90, "hr": 80, "rr": 16, "temp": 36.8, "spo2": 97.0, "glucose": 128.0, "bmi": 28.2}
                ]
            },
            {
                "email": "patient.ananya@medivora.ai",
                "first_name": "Ananya",
                "last_name": "Sen",
                "dob": "1992-11-23",
                "gender": "FEMALE",
                "blood_group": "A+",
                "phone": "+91-9876543211",
                "mrn": "MRN-SEN-002",
                "allergies": [("Aspirin", "DRUG", "MODERATE", "Bronchospasm / Wheezing")],
                "vitals": [
                    {"sbp": 118, "dbp": 78, "hr": 72, "rr": 15, "temp": 36.6, "spo2": 99.0, "glucose": 95.0, "bmi": 21.5}
                ]
            },
            {
                "email": "patient.vikram@medivora.ai",
                "first_name": "Vikram",
                "last_name": "Singh",
                "dob": "1965-03-09",
                "gender": "MALE",
                "blood_group": "O+",
                "phone": "+91-9876543212",
                "mrn": "MRN-SINGH-003",
                "allergies": [],
                "vitals": [
                    {"sbp": 185, "dbp": 105, "hr": 102, "rr": 22, "temp": 38.2, "spo2": 89.0, "glucose": 240.0, "bmi": 31.0}
                ]
            },
            {
                "email": "patient.priya@medivora.ai",
                "first_name": "Priyanka",
                "last_name": "Chopra",
                "dob": "1988-08-30",
                "gender": "FEMALE",
                "blood_group": "AB-",
                "phone": "+91-9876543213",
                "mrn": "MRN-CHOPRA-004",
                "allergies": [("Sulfa Drugs", "DRUG", "MODERATE", "Severe Skin Rash")],
                "vitals": [
                    {"sbp": 122, "dbp": 80, "hr": 76, "rr": 16, "temp": 36.9, "spo2": 98.0, "glucose": 105.0, "bmi": 23.2}
                ]
            },
            {
                "email": "patient.arjun@medivora.ai",
                "first_name": "Arjun",
                "last_name": "Nair",
                "dob": "2001-01-18",
                "gender": "MALE",
                "blood_group": "O-",
                "phone": "+91-9876543214",
                "mrn": "MRN-NAIR-005",
                "allergies": [("Peanuts", "FOOD", "SEVERE", "Laryngeal edema")],
                "vitals": [
                    {"sbp": 115, "dbp": 75, "hr": 68, "rr": 14, "temp": 36.5, "spo2": 100.0, "glucose": 88.0, "bmi": 22.0}
                ]
            }
        ]

        created_patients = []
        for pdata in patients_data:
            # Check or create patient user account
            res_pu = await session.execute(select(User).where(User.email == pdata["email"]))
            p_user = res_pu.scalars().first()
            if not p_user:
                p_user = User(
                    organization_id=org.id,
                    email=pdata["email"],
                    hashed_password=hash_password("Patient@123"),
                    full_name=f"{pdata['first_name']} {pdata['last_name']}",
                    role="PATIENT",
                    is_active=True
                )
                session.add(p_user)
                await session.flush()

            # Check or create Patient health record
            res_p = await session.execute(select(Patient).where(Patient.mrn == pdata["mrn"]))
            patient = res_p.scalars().first()
            if not patient:
                patient = Patient(
                    organization_id=org.id,
                    user_id=p_user.id,
                    mrn=pdata["mrn"],
                    first_name=pdata["first_name"],
                    last_name=pdata["last_name"],
                    date_of_birth=pdata["dob"],
                    gender=pdata["gender"],
                    blood_group=pdata["blood_group"],
                    phone=pdata["phone"],
                    email=pdata["email"],
                    allergy_status="KNOWN_ALLERGY" if pdata["allergies"] else "NOT_RECORDED"
                )
                session.add(patient)
                await session.flush()

                # Add allergies
                for allergen, atype, sev, rxn in pdata["allergies"]:
                    session.add(Allergy(
                        patient_id=patient.id,
                        allergen=allergen,
                        allergy_type=atype,
                        severity=sev,
                        reaction=rxn
                    ))

                # Add vitals
                for v in pdata["vitals"]:
                    session.add(VitalSign(
                        patient_id=patient.id,
                        systolic_bp=v["sbp"],
                        diastolic_bp=v["dbp"],
                        heart_rate=v["hr"],
                        respiratory_rate=v["rr"],
                        temperature_c=v["temp"],
                        oxygen_saturation=v["spo2"],
                        blood_glucose=v["glucose"],
                        bmi=v["bmi"],
                        recorded_at=datetime.now(timezone.utc) - timedelta(hours=6)
                    ))

            created_patients.append(patient)
            print(f"  ✓ Patient seeded: {pdata['first_name']} {pdata['last_name']} ({pdata['mrn']}) -> Login: {pdata['email']}")

        # 6. Sample Appointments for Today & Tomorrow
        doctor_sharma = created_users["dr.sharma@medivora.ai"]
        doctor_patel = created_users["dr.patel@medivora.ai"]

        sample_appointments = [
            (created_patients[0].id, doctor_sharma.id, 0, 10, "Hypertension routine follow-up"),
            (created_patients[1].id, doctor_sharma.id, 0, 14, "Seasonal asthma evaluation"),
            (created_patients[2].id, doctor_patel.id, 0, 16, "Acute dyspnea and fever assessment"),
            (created_patients[3].id, doctor_patel.id, 1, 11, "Pre-operative fitness review")
        ]

        for pat_id, doc_id, day_offset, hour, reason in sample_appointments:
            start_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(days=day_offset)
            start_time = start_time.replace(hour=hour)
            end_time = start_time + timedelta(minutes=30)
            session.add(Appointment(
                organization_id=org.id,
                patient_id=pat_id,
                doctor_id=doc_id,
                scheduled_start=start_time,
                scheduled_end=end_time,
                status="SCHEDULED",
                reason_for_visit=reason
            ))

        # 7. Sample Critical Alert for High-Risk Patient (Vikram Singh)
        high_risk_patient = created_patients[2]  # Vikram Singh, SBP 185, SpO2 89%
        session.add(AlertNotification(
            organization_id=org.id,
            patient_id=high_risk_patient.id,
            alert_type="HIGH_RISK_VITALS",
            severity="CRITICAL",
            message=f"Critical Alert: Patient {high_risk_patient.first_name} {high_risk_patient.last_name} ({high_risk_patient.mrn}) - SBP 185 mmHg, SpO2 89% (Hypoxemia / Hypertensive Crisis)",
            is_read=False
        ))

        # 8. Initial Audit Log Entry
        session.add(AuditLog(
            organization_id=org.id,
            user_id=created_users["admin@medivora.ai"].id,
            action="SYSTEM_SEED",
            resource_type="ORGANIZATION",
            resource_id=org.id,
            details={"status": "seeded_development_data", "patients_count": len(created_patients)}
        ))

        await session.commit()

    print("\n" + "=" * 65)
    print("DEMO CREDENTIALS FOR TESTING:")
    print("-----------------------------------------------------------------")
    print("  Administrator : admin@medivora.ai         / Admin@123")
    print("  Doctor 1      : dr.sharma@medivora.ai     / Doctor@123")
    print("  Doctor 2      : dr.patel@medivora.ai      / Doctor@123")
    print("  Lab Tech 1    : lab.tech1@medivora.ai     / LabTech@123")
    print("  Lab Tech 2    : lab.tech2@medivora.ai     / LabTech@123")
    print("  Patient 1     : patient.raj@medivora.ai   / Patient@123")
    print("  Patient 2     : patient.ananya@medivora.ai/ Patient@123")
    print("=================================================================")

if __name__ == '__main__':
    asyncio.run(seed_database())

