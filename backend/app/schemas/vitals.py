from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class VitalSignCreate(BaseModel):
    patient_id: str
    encounter_id: Optional[str] = None
    systolic_bp: Optional[int] = Field(None, ge=40, le=300, description="Systolic Blood Pressure (mmHg)")
    diastolic_bp: Optional[int] = Field(None, ge=20, le=200, description="Diastolic Blood Pressure (mmHg)")
    heart_rate: Optional[int] = Field(None, ge=30, le=250, description="Heart Rate (bpm)")
    respiratory_rate: Optional[int] = Field(None, ge=5, le=80, description="Respiratory Rate (breaths/min)")
    temperature_c: Optional[float] = Field(None, ge=30.0, le=45.0, description="Body Temperature (°C)")
    oxygen_saturation: Optional[float] = Field(None, ge=50.0, le=100.0, description="SpO2 (%)")
    blood_glucose: Optional[float] = Field(None, ge=10.0, le=1000.0, description="Blood Glucose (mg/dL)")
    bmi: Optional[float] = Field(None, ge=10.0, le=80.0, description="Body Mass Index")
    quality_flags: Optional[str] = None


class VitalSignResponse(VitalSignCreate):
    id: str
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaginatedVitalsResponse(BaseModel):
    total: int
    items: List[VitalSignResponse]
    page: int
    page_size: int
