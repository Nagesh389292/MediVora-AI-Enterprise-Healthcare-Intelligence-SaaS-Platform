import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship
from app.core.database import Base


def generate_uuid():
    return str(uuid.uuid4())


# ============================================================================
# 1. IDENTITY & GOVERNANCE
# ============================================================================

class Organization(Base):
    __tablename__ = "organizations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    license_number = Column(String(100), unique=True, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    users = relationship("User", back_populates="organization")
    patients = relationship("Patient", back_populates="organization")


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_users_org_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="DOCTOR")  # DOCTOR, PATIENT, LAB_TECH, ADMIN
    is_active = Column(Boolean, default=True)
    oidc_subject = Column(String(255), nullable=True, index=True)
    session_revoked_after = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="users")
    audit_logs = relationship("AuditLog", back_populates="user")
    patient = relationship("Patient", back_populates="user", uselist=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    action = Column(String(100), nullable=False)  # READ, CREATE, UPDATE, DELETE, INFERENCE, SIGN_RX
    resource_type = Column(String(100), nullable=False)
    resource_id = Column(String(100), nullable=True)
    ip_address = Column(String(50), nullable=True)
    details = Column(JSON, nullable=True)
    prev_event_hash = Column(String(64), nullable=True)
    event_hash = Column(String(64), nullable=True, index=True)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    user = relationship("User", back_populates="audit_logs")


# ============================================================================
# 2. PATIENT DOMAIN
# ============================================================================

class Patient(Base):
    __tablename__ = "patients"

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_patients_org_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, unique=True)
    mrn = Column(String(50), unique=True, index=True, nullable=False)  # Medical Record Number
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    date_of_birth = Column(String(10), nullable=False)  # YYYY-MM-DD
    gender = Column(String(20), nullable=False)  # MALE, FEMALE, OTHER
    blood_group = Column(String(10), nullable=True)
    phone = Column(String(30), nullable=True)
    email = Column(String(255), nullable=True)
    allergy_status = Column(String(30), default="NOT_RECORDED")  # KNOWN_ALLERGY, NO_KNOWN_ALLERGIES, UNKNOWN, NOT_RECORDED
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="patients")
    user = relationship("User", back_populates="patient")
    allergies = relationship("Allergy", back_populates="patient", cascade="all, delete-orphan")
    vitals = relationship("VitalSign", back_populates="patient", cascade="all, delete-orphan")
    encounters = relationship("Encounter", back_populates="patient", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="patient", cascade="all, delete-orphan")
    conditions = relationship("Condition", back_populates="patient", cascade="all, delete-orphan")


class Allergy(Base):
    __tablename__ = "allergies"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    allergen = Column(String(200), nullable=False)
    allergy_type = Column(String(50), default="DRUG")  # DRUG, FOOD, ENVIRONMENTAL
    severity = Column(String(50), default="MODERATE")  # MILD, MODERATE, SEVERE
    reaction = Column(String(255), nullable=True)

    patient = relationship("Patient", back_populates="allergies")


class Condition(Base):
    __tablename__ = "conditions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    code = Column(String(50), nullable=True)  # e.g., ICD-10 / SNOMED
    description = Column(String(255), nullable=False)
    clinical_status = Column(String(50), default="ACTIVE")  # ACTIVE, RESOLVED, CHRONIC
    onset_date = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    recorded_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    patient = relationship("Patient", back_populates="conditions")
    encounter = relationship("Encounter", back_populates="conditions")


# ============================================================================
# 3. CLINICAL ENCOUNTERS, SOAP & VITALS
# ============================================================================

class Encounter(Base):
    __tablename__ = "encounters"

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_encounters_org_patient_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    doctor_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    encounter_type = Column(String(50), default="OUTPATIENT")
    status = Column(String(50), default="IN_PROGRESS")  # IN_PROGRESS, COMPLETED, CANCELLED
    chief_complaint = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ended_at = Column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient", back_populates="encounters")
    notes = relationship("ClinicalNote", back_populates="encounter", uselist=False, cascade="all, delete-orphan")
    vitals = relationship("VitalSign", back_populates="encounter")
    lab_orders = relationship("LabOrder", back_populates="encounter")
    prescriptions = relationship("Prescription", back_populates="encounter")
    conditions = relationship("Condition", back_populates="encounter")


class ClinicalNote(Base):
    __tablename__ = "clinical_notes"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=False, unique=True)
    subjective = Column(Text, nullable=True)
    objective = Column(Text, nullable=True)
    assessment = Column(Text, nullable=True)
    plan = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    encounter = relationship("Encounter", back_populates="notes")


class VitalSign(Base):
    __tablename__ = "vital_signs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    systolic_bp = Column(Integer, nullable=True)  # mmHg
    diastolic_bp = Column(Integer, nullable=True)
    heart_rate = Column(Integer, nullable=True)  # bpm
    respiratory_rate = Column(Integer, nullable=True)  # breaths/min
    temperature_c = Column(Float, nullable=True)  # Celsius
    oxygen_saturation = Column(Float, nullable=True)  # %
    blood_glucose = Column(Float, nullable=True)  # mg/dL
    bmi = Column(Float, nullable=True)
    quality_flags = Column(String(255), nullable=True)
    recorded_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    patient = relationship("Patient", back_populates="vitals")
    encounter = relationship("Encounter", back_populates="vitals")


# ============================================================================
# 4. APPOINTMENTS
# ============================================================================

class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    doctor_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    scheduled_start = Column(DateTime(timezone=True), nullable=False, index=True)
    scheduled_end = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(50), default="SCHEDULED")  # SCHEDULED, CONFIRMED, ARRIVED, IN_PROGRESS, COMPLETED, CANCELLED
    reason_for_visit = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    patient = relationship("Patient", back_populates="appointments")
    doctor = relationship("User")


# ============================================================================
# 5. DIAGNOSTICS & LAB MANAGEMENT
# ============================================================================

class LabOrder(Base):
    __tablename__ = "lab_orders"

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_lab_orders_org_patient_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=False)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    ordered_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    status = Column(String(50), default="ORDERED")  # ORDERED, COLLECTED, IN_ANALYSIS, COMPLETED, CANCELLED
    specimen_type = Column(String(100), default="Venous Blood")
    priority = Column(String(20), default="ROUTINE")  # ROUTINE, URGENT, STAT
    collected_at = Column(DateTime(timezone=True), nullable=True)
    order_date = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    encounter = relationship("Encounter", back_populates="lab_orders")
    results = relationship("LabResult", back_populates="order", cascade="all, delete-orphan")


class LabTestCatalog(Base):
    __tablename__ = "lab_test_catalog"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    test_code = Column(String(50), unique=True, index=True, nullable=False)
    test_name = Column(String(150), nullable=False)
    category = Column(String(100), nullable=False)  # Hematology, Biochemistry, Immunology, Endocrinology
    specimen = Column(String(100), default="Venous Blood")
    unit = Column(String(50), nullable=True)
    ref_low = Column(Float, nullable=True)
    ref_high = Column(Float, nullable=True)
    critical_low = Column(Float, nullable=True)
    critical_high = Column(Float, nullable=True)
    description = Column(String(255), nullable=True)


class LabResult(Base):
    __tablename__ = "lab_results"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    order_id = Column(String(36), ForeignKey("lab_orders.id"), nullable=False)
    test_name = Column(String(150), nullable=False)
    category = Column(String(100), nullable=False)  # Hematology, Biochemistry, etc.
    result_value = Column(String(100), nullable=False)
    unit = Column(String(50), nullable=True)
    ref_low = Column(Float, nullable=True)
    ref_high = Column(Float, nullable=True)
    is_abnormal = Column(Boolean, default=False)
    is_critical = Column(Boolean, default=False)
    verified_by = Column(String(36), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)

    order = relationship("LabOrder", back_populates="results")


# ============================================================================
# 6. MEDICINE INTELLIGENCE & PRESCRIPTIONS
# ============================================================================

class MedicationCatalog(Base):
    __tablename__ = "medication_catalog"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    drug_name = Column(String(200), nullable=False, unique=True, index=True)
    generic_name = Column(String(200), nullable=False)
    dosage_form = Column(String(50), nullable=False)  # Tablet, Syrup, Inhaler, Injection
    strength = Column(String(50), nullable=False)  # e.g. 500mg, 10mg/ml
    category = Column(String(100), nullable=True)
    contraindications = Column(JSON, nullable=True)  # List of contraindications
    interactions = Column(JSON, nullable=True)  # Known interacting drug classes


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=False)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    doctor_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    status = Column(String(50), default="ACTIVE")  # ACTIVE, COMPLETED, DISCONTINUED
    signed_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    encounter = relationship("Encounter", back_populates="prescriptions")
    items = relationship("PrescriptionItem", back_populates="prescription", cascade="all, delete-orphan")


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    prescription_id = Column(String(36), ForeignKey("prescriptions.id"), nullable=False)
    medication_name = Column(String(200), nullable=False)
    dosage = Column(String(100), nullable=False)
    frequency = Column(String(100), nullable=False)  # e.g., Twice daily after meals
    duration_days = Column(Integer, default=7)
    special_instructions = Column(String(255), nullable=True)

    prescription = relationship("Prescription", back_populates="items")


# ============================================================================
# 7. AI & MACHINE LEARNING GOVERNANCE
# ============================================================================

class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    model_name = Column(String(100), nullable=False)  # e.g., RiskAssessor, DiseaseClassifier
    version = Column(String(20), nullable=False)
    algorithm = Column(String(100), nullable=False)
    accuracy_metric = Column(Float, nullable=True)
    is_active = Column(Boolean, default=True)
    trained_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class InferenceRecord(Base):
    __tablename__ = "inference_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    model_version_id = Column(String(36), ForeignKey("model_versions.id"), nullable=True)
    input_features = Column(JSON, nullable=False)
    predictions = Column(JSON, nullable=False)
    shap_attributions = Column(JSON, nullable=True)
    risk_score = Column(Float, nullable=True)
    clinician_review = Column(String(50), default="PENDING")  # PENDING, ACCEPTED, MODIFIED, REJECTED
    clinician_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


# ============================================================================
# 8. ALERTS & NOTIFICATIONS
# ============================================================================

class AlertNotification(Base):
    __tablename__ = "alert_notifications"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=True)
    alert_type = Column(String(50), nullable=False)  # CRITICAL_LAB, HIGH_RISK_VITALS, APPOINTMENT
    severity = Column(String(20), default="INFO")  # INFO, WARNING, CRITICAL
    message = Column(String(500), nullable=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=True, index=True)
    jti = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    token_family_id = Column(String(64), nullable=True)
    revoked_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime(timezone=True), nullable=False)


# ============================================================================
# 9. MEDIVORA SENTINEL: HOSPITAL OPERATIONS & FAILURE PREVENTION
# ============================================================================

class Department(Base):
    __tablename__ = "departments"

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_departments_org_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    code = Column(String(50), nullable=False, index=True)  # ED, MICU, SICU, CICU, CARD, NEUR, ORTH, SURG, OR, LAB, PHARM
    department_type = Column(String(50), nullable=False)  # EMERGENCY, ICU, INPATIENT, SURGICAL, ANCILLARY
    floor = Column(String(20), nullable=True)
    total_capacity = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization")
    beds = relationship("HospitalBed", back_populates="department")


class HospitalBed(Base):
    __tablename__ = "hospital_beds"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=False, index=True)
    bed_number = Column(String(50), nullable=False, index=True)  # e.g., ED-01, ICU-04, CARD-201
    bed_type = Column(String(50), default="GENERAL")  # GENERAL, ICU, STEP_DOWN, ISOLATION, ED_BAY
    current_status = Column(String(50), default="AVAILABLE", index=True)  # AVAILABLE, OCCUPIED, DISCHARGED_CLEANING, CLEANED_READY, RESERVED, MAINTENANCE
    current_patient_id = Column(String(36), ForeignKey("patients.id"), nullable=True)
    last_cleaned_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    department = relationship("Department", back_populates="beds")
    current_patient = relationship("Patient")


class HospitalEvent(Base):
    __tablename__ = "hospital_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=True, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=True)
    event_type = Column(String(100), nullable=False, index=True)  # ED_ARRIVAL, TRIAGE_COMPLETED, LAB_ORDERED, RESULT_VERIFIED, DISCHARGE_ORDERED, etc.
    severity = Column(String(20), default="ROUTINE")  # ROUTINE, URGENT, CRITICAL
    payload = Column(JSON, nullable=True)
    occurred_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class WorkflowTask(Base):
    __tablename__ = "workflow_tasks"

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_workflow_tasks_org_patient_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=True, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    workflow_type = Column(String(50), nullable=False, index=True)  # CRITICAL_RESULT_REVIEW, DISCHARGE_PIPELINE, ED_ADMISSION_FLOW, SURGICAL_PREP, MED_RECONCILIATION
    stage = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    status = Column(String(50), default="PENDING", index=True)  # PENDING, IN_PROGRESS, BLOCKED, COMPLETED, ESCALATED, CANCELLED
    blocking_reason = Column(Text, nullable=True)
    root_dependency_task_id = Column(String(36), nullable=True)
    assigned_department_id = Column(String(36), ForeignKey("departments.id"), nullable=True)
    assigned_role = Column(String(50), nullable=False)  # DOCTOR, NURSE, PHARMACIST, LAB_TECH, ADMIN
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    due_at = Column(DateTime(timezone=True), nullable=True)
    sla_minutes = Column(Integer, default=60)
    escalated_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    completed_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    patient = relationship("Patient")
    assigned_department = relationship("Department")
    assigned_user = relationship("User", foreign_keys=[assigned_user_id])
    completed_by_user = relationship("User", foreign_keys=[completed_by_user_id])


class WorkflowDependency(Base):
    __tablename__ = "workflow_dependencies"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    task_id = Column(String(36), ForeignKey("workflow_tasks.id"), nullable=False, index=True)
    depends_on_task_id = Column(String(36), ForeignKey("workflow_tasks.id"), nullable=False, index=True)
    dependency_type = Column(String(50), default="HARD_PREREQUISITE")  # HARD_PREREQUISITE, PARALLEL_RECOMMENDED

    task = relationship("WorkflowTask", foreign_keys=[task_id])
    depends_on_task = relationship("WorkflowTask", foreign_keys=[depends_on_task_id])


class SafetySurveillanceAlert(Base):
    __tablename__ = "safety_surveillance_alerts"

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_safety_alerts_org_patient_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    alert_category = Column(String(100), nullable=False)  # EARLY_DETERIORATION_NEWS2, CRITICAL_LAB_UNREVIEWED, SEPSIS_WATCH, MEDICATION_CONFLICT
    risk_score = Column(Float, nullable=True)
    severity = Column(String(20), default="WARNING")  # INFO, WARNING, CRITICAL
    trigger_features = Column(JSON, nullable=False)
    status = Column(String(50), default="ACTIVE", index=True)  # ACTIVE, ACKNOWLEDGED, ESCALATED, RESOLVED
    assigned_clinician_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    action_taken = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    patient = relationship("Patient")
    assigned_clinician = relationship("User", foreign_keys=[assigned_clinician_id])
    acknowledged_by_user = relationship("User", foreign_keys=[acknowledged_by])


class SurgicalCase(Base):
    __tablename__ = "surgical_cases"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    procedure_name = Column(String(255), nullable=False)
    theatre_number = Column(String(50), nullable=False)  # OT-1, OT-2, etc.
    scheduled_start = Column(DateTime(timezone=True), nullable=False)
    scheduled_end = Column(DateTime(timezone=True), nullable=False)
    lead_surgeon_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    anesthesiologist_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    status = Column(String(50), default="SCHEDULED", index=True)  # SCHEDULED, READY_FOR_THEATRE, IN_PROGRESS, PACU_RECOVERY, COMPLETED, DELAYED, CANCELLED
    delay_reason = Column(Text, nullable=True)
    consent_verified = Column(Boolean, default=False)
    preop_labs_verified = Column(Boolean, default=False)
    anesthesia_cleared = Column(Boolean, default=False)
    equipment_sterilized = Column(Boolean, default=False)
    postop_pacu_bed_reserved = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    patient = relationship("Patient")
    lead_surgeon = relationship("User", foreign_keys=[lead_surgeon_id])
    anesthesiologist = relationship("User", foreign_keys=[anesthesiologist_id])


class MedicationReconciliation(Base):
    __tablename__ = "medication_reconciliations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    stage = Column(String(50), default="DISCHARGE")  # ADMISSION, TRANSFER, DISCHARGE
    status = Column(String(50), default="IN_REVIEW", index=True)  # IN_REVIEW, FLAGGED_DISCREPANCY, APPROVED
    discrepancy_count = Column(Integer, default=0)
    findings = Column(JSON, nullable=True)
    reviewed_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    patient = relationship("Patient", foreign_keys=[patient_id])
    encounter = relationship("Encounter", foreign_keys=[encounter_id])
    reviewer = relationship("User", foreign_keys=[reviewed_by])


class RevenueIntegrityCase(Base):
    __tablename__ = "revenue_integrity_cases"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=False)
    insurance_provider = Column(String(200), nullable=True)
    preauth_status = Column(String(50), default="NOT_REQUIRED", index=True)  # NOT_REQUIRED, PENDING_SUBMISSION, PREAUTH_SUBMITTED, APPROVED, QUERY_RAISED, REJECTED
    documentation_status = Column(String(50), default="COMPLETE", index=True)  # COMPLETE, MISSING_CLINICAL_SUMMARY, MISSING_OPERATIVE_NOTE, MISSING_DIAGNOSTIC_REPORT
    estimated_amount = Column(Float, default=0.0)
    flagged_issues = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient", foreign_keys=[patient_id])
    encounter = relationship("Encounter", foreign_keys=[encounter_id])


# ============================================================================
# 10. MEDIVORA PATIENT: JOURNEY INTELLIGENCE & EXPERIENCE PLATFORM
# ============================================================================

class CaregiverAuthorization(Base):
    __tablename__ = "caregiver_authorizations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    caregiver_user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    relationship_type = Column(String(50), nullable=False)  # SPOUSE, PARENT, CHILD, SIBLING, LEGAL_GUARDIAN
    permissions = Column(String(50), default="VIEW_TIMELINE")  # APPOINTMENTS_ONLY, VIEW_TIMELINE, FULL_CARE_DELEGATE
    is_active = Column(Boolean, default=True)
    authorized_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    granted_by_user_id = Column(String(36), nullable=True)
    delegation_notes = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "caregiver_user_id",
            "id",
            name="uq_caregiver_auth_org_patient_user_id",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_caregiver_authorizations_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "caregiver_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_authorizations_org_caregiver_user",
        ),
        ForeignKeyConstraint(
            ["organization_id", "granted_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_caregiver_authorizations_org_granted_by_user",
        ),
    )

    patient = relationship("Patient", foreign_keys=[patient_id])
    caregiver_user = relationship("User", foreign_keys=[caregiver_user_id])
    granted_by_user = relationship("User", foreign_keys=[granted_by_user_id])


class PatientDischargeInstruction(Base):
    __tablename__ = "patient_discharge_instructions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=False, index=True)
    condition_summary_plain = Column(Text, nullable=False)
    warning_signs_json = Column(JSON, nullable=False)  # List of symptoms requiring immediate ER visit
    medication_schedule_json = Column(JSON, nullable=False)  # Reconciled list with meals, timing, purpose
    follow_up_instructions = Column(Text, nullable=False)
    emergency_contact_info = Column(String(255), nullable=True)
    patient_understood = Column(Boolean, default=False)
    understanding_status = Column(String(50), nullable=False, server_default="NOT_RECORDED", default="NOT_RECORDED")
    patient_signature_date = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_discharge_instructions_org_patient_id"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_discharge_instructions_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_discharge_instructions_org_patient_enc",
        ),
        CheckConstraint(
            "understanding_status IN ('NOT_RECORDED', 'NOT_CONFIRMED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_patient_discharge_instructions_understanding_status",
        ),
    )

    patient = relationship("Patient", foreign_keys=[patient_id])
    encounter = relationship("Encounter", foreign_keys=[encounter_id])


class PendingResultFollowUp(Base):
    __tablename__ = "pending_result_follow_ups"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    lab_order_id = Column(String(36), ForeignKey("lab_orders.id"), nullable=False, index=True)
    test_name = Column(String(150), nullable=False)
    ordering_doctor_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    status = Column(String(50), default="ORDERED_PENDING_SPECIMEN", index=True)  # ORDERED_PENDING_SPECIMEN, SAMPLE_IN_LAB, RESULT_RECEIVED_UNREVIEWED, CLINICIAN_ACKNOWLEDGED, PATIENT_COMMUNICATED, FOLLOW_UP_COMPLETED
    urgency = Column(String(20), default="ROUTINE")  # ROUTINE, URGENT, CRITICAL
    patient_notified = Column(Boolean, default=False)
    patient_contacted_at = Column(DateTime(timezone=True), nullable=True)
    clinician_action_note = Column(Text, nullable=True)
    clinical_review_status = Column(String(50), nullable=False, server_default="PENDING_RESULT", default="PENDING_RESULT", index=True)
    reviewed_by_user_id = Column(String(36), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    clinical_disposition_status = Column(String(50), nullable=False, server_default="PENDING_DISPOSITION", default="PENDING_DISPOSITION")
    disposition_by_user_id = Column(String(36), nullable=True)
    disposition_at = Column(DateTime(timezone=True), nullable=True)
    communication_status = Column(String(50), nullable=False, server_default="NOT_INITIATED", default="NOT_INITIATED", index=True)
    patient_understanding_state = Column(String(50), nullable=False, server_default="NOT_APPLICABLE", default="NOT_APPLICABLE")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_pending_followups_org_patient_id"),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_pending_result_follow_ups_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "encounter_id"],
            ["encounters.organization_id", "encounters.patient_id", "encounters.id"],
            name="fk_pending_result_follow_ups_org_patient_encounter",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id", "lab_order_id"],
            ["lab_orders.organization_id", "lab_orders.patient_id", "lab_orders.id"],
            name="fk_pending_result_follow_ups_org_patient_lab_order",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ordering_doctor_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_ordering_doctor",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_reviewed_by",
        ),
        ForeignKeyConstraint(
            ["organization_id", "disposition_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_pending_result_follow_ups_org_disposition_by",
        ),
        CheckConstraint(
            "patient_understanding_state IN ('NOT_APPLICABLE', 'NOT_RECORDED', 'NOT_CONFIRMED', 'DELIVERED', 'VIEWED', 'ACKNOWLEDGED', 'UNDERSTANDING_CONFIRMED', 'ASSISTANCE_REQUESTED', 'CLARIFICATION_PROVIDED')",
            name="ck_pending_followups_understanding_state",
        ),
    )

    patient = relationship("Patient", foreign_keys=[patient_id])
    encounter = relationship("Encounter", foreign_keys=[encounter_id])
    lab_order = relationship("LabOrder", foreign_keys=[lab_order_id])
    ordering_doctor = relationship("User", foreign_keys=[ordering_doctor_id])
    reviewed_by_user = relationship("User", foreign_keys=[reviewed_by_user_id])
    disposition_by_user = relationship("User", foreign_keys=[disposition_by_user_id])


class TreatmentCostEstimate(Base):
    __tablename__ = "treatment_cost_estimates"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    encounter_id = Column(String(36), ForeignKey("encounters.id"), nullable=True)
    service_category = Column(String(100), nullable=False)  # CARDIOLOGY_ADMISSION, SURGERY_PACKAGE, OPD_INVESTIGATION
    estimated_total = Column(Float, nullable=False)
    insurance_covered_estimate = Column(Float, default=0.0)
    patient_estimated_share = Column(Float, nullable=False)
    actual_billed_amount = Column(Float, nullable=True)
    insurance_preauth_status = Column(String(50), default="NOT_REQUIRED")  # NOT_REQUIRED, PENDING, APPROVED, REJECTED
    cost_variance_notified = Column(Boolean, default=False)
    dispute_status = Column(String(50), default="NONE")  # NONE, DISPUTED, RESOLVED
    dispute_reason = Column(Text, nullable=True)
    itemized_charges = Column(JSON, nullable=True)  # List of charges: {item, category, cost}
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    patient = relationship("Patient", foreign_keys=[patient_id])
    encounter = relationship("Encounter", foreign_keys=[encounter_id])


class PatientServiceTicket(Base):
    __tablename__ = "patient_service_tickets"

    __table_args__ = (
        UniqueConstraint("organization_id", "patient_id", "id", name="uq_service_tickets_org_patient_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    category = Column(String(50), nullable=False)  # WAIT_TIME, COMMUNICATION, BILLING, CLEANLINESS, STAFF_BEHAVIOR, NURSING_CARE, FACILITY
    priority = Column(String(20), default="MEDIUM")  # LOW, MEDIUM, HIGH, URGENT
    description = Column(Text, nullable=False)
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=True)
    assigned_staff_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    status = Column(String(50), default="OPEN", index=True)  # OPEN, INVESTIGATING, RESOLVED, CLOSED
    sla_hours = Column(Integer, default=24)
    resolution_summary = Column(Text, nullable=True)
    patient_satisfied = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient")
    department = relationship("Department")
    assigned_staff = relationship("User", foreign_keys=[assigned_staff_id])


class PatientConsentRecord(Base):
    __tablename__ = "patient_consent_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False, index=True)
    consent_type = Column(String(50), nullable=False)  # GENERAL_TREATMENT, SURGICAL_PROCEDURE, DATA_SHARING_PASSPORT, CAREGIVER_ACCESS, RESEARCH_USE
    granted = Column(Boolean, default=True)
    granted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    effective_seq = Column(BigInteger, nullable=False)
    event_action = Column(String(20), nullable=False)
    created_by_user_id = Column(String(36), nullable=True)
    revocation_reason = Column(String(255), nullable=True)
    signature_metadata = Column(JSON, nullable=True)
    notes = Column(String(255), nullable=True)

    __table_args__ = (
        CheckConstraint("event_action IN ('GRANT', 'REVOKE')", name="ck_patient_consent_records_event_action"),
        UniqueConstraint(
            "organization_id",
            "patient_id",
            "consent_type",
            "effective_seq",
            name="uq_patient_consent_org_patient_type_seq",
        ),
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_patient_consent_records_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_patient_consent_records_org_created_by_user",
        ),
        Index("ix_patient_consent_derivation", "organization_id", "patient_id", "consent_type", text("effective_seq DESC")),
    )

    patient = relationship("Patient", foreign_keys=[patient_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class BreakGlassAccessGrant(Base):
    """Emergency clinical break-glass override with mandatory justification, bounded TTL, and review."""

    __tablename__ = "break_glass_access_grants"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    actor_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    reason_code = Column(String(64), nullable=False)
    clinical_justification = Column(Text, nullable=False)
    granted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    review_status = Column(String(32), nullable=False, default="PENDING_REVIEW")
    reviewed_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_break_glass_org_patient",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["users.organization_id", "users.id"],
            name="fk_break_glass_org_actor",
        ),
    )


class PatientDataDeletionRequest(Base):
    """Tenant-scoped patient PHI deletion & retention hold governance request (Phase 6C Task 6C.7)."""

    __tablename__ = "patient_data_deletion_requests"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=False)
    requested_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    reason = Column(Text, nullable=False)
    legal_basis = Column(String(64), nullable=False, default="PATIENT_RIGHT_TO_ERASURE_REVIEW")
    status = Column(String(32), nullable=False, default="PENDING_COMPLIANCE_REVIEW")
    retention_hold_until = Column(DateTime(timezone=True), nullable=True)
    reviewed_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "patient_id"],
            ["patients.organization_id", "patients.id"],
            name="fk_deletion_req_org_patient",
        ),
    )





# ============================================================================
# 11. CARE COMPANION MODELS (PHASE 4A)
# ============================================================================
from app.models.care_companion_models import (
    HospitalEmergencyProfile,
    ClinicalGovernancePolicy,
    PatientInstruction,
    PatientInstructionItem,
    InstructionTranslation,
    PatientUnderstandingCheck,
    CareEscalation,
    CareCompanionInteraction,
    PatientCommunicationPreference,
    NotificationOutbox,
    NotificationDeliveryAttempt,
    PatientContactOutreachLog,
    CaregiverActivityRecord,
    MedicationReminderSchedule,
    MedicationDoseLog,
    RecoveryQuestionnaireTemplate,
    RecoveryCheckinAssignment,
    RecoveryCheckinSubmission,
)
