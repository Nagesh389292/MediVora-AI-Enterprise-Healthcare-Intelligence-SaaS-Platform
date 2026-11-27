from typing import Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.schemas.patient import PatientResponse
from app.schemas.user import UserResponse


class AppointmentBase(BaseModel):
    patient_id: str
    doctor_id: str
    scheduled_start: datetime
    scheduled_end: datetime
    status: str = "SCHEDULED"  # SCHEDULED, IN_CONSULTATION, COMPLETED, CANCELLED
    reason_for_visit: Optional[str] = None


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentResponse(AppointmentBase):
    id: str
    organization_id: str
    created_at: datetime
    patient: Optional[PatientResponse] = None
    doctor: Optional[UserResponse] = None

    model_config = ConfigDict(from_attributes=True)

