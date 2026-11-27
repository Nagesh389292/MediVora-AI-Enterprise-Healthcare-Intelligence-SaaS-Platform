from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.schemas.vitals import VitalSignResponse
from app.schemas.patient import PatientResponse, AllergySchema


class ClinicalNoteCreate(BaseModel):
    subjective: Optional[str] = None
    objective: Optional[str] = None
    assessment: Optional[str] = None
    plan: Optional[str] = None


class ClinicalNoteResponse(ClinicalNoteCreate):
    id: str
    encounter_id: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConditionCreate(BaseModel):
    code: Optional[str] = None
    description: str
    clinical_status: str = "ACTIVE"  # ACTIVE, RESOLVED, CHRONIC
    onset_date: Optional[datetime] = None


class ConditionResponse(ConditionCreate):
    id: str
    patient_id: str
    encounter_id: Optional[str] = None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EncounterCreate(BaseModel):
    patient_id: str
    encounter_type: str = "OUTPATIENT"  # OUTPATIENT, INPATIENT, EMERGENCY
    chief_complaint: Optional[str] = None
    initial_notes: Optional[ClinicalNoteCreate] = None
    diagnoses: Optional[List[ConditionCreate]] = None


class EncounterSummary(BaseModel):
    id: str
    organization_id: str
    patient_id: str
    doctor_id: str
    encounter_type: str
    status: str
    chief_complaint: Optional[str] = None
    started_at: datetime
    ended_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class EncounterDetail(EncounterSummary):
    notes: Optional[ClinicalNoteResponse] = None
    vitals: List[VitalSignResponse] = []
    conditions: List[ConditionResponse] = []

    model_config = ConfigDict(from_attributes=True)


class LongitudinalPatientChart(BaseModel):
    patient: PatientResponse
    encounters: List[EncounterDetail]
    vitals_history: List[VitalSignResponse]
    active_allergies: List[AllergySchema]
    conditions: List[ConditionResponse]
    total_encounters: int

    model_config = ConfigDict(from_attributes=True)
