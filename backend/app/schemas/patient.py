from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, EmailStr, ConfigDict


class AllergySchema(BaseModel):
    id: Optional[str] = None
    allergen: str
    allergy_type: str = "DRUG"
    severity: str = "MODERATE"
    reaction: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PatientBase(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: str  # YYYY-MM-DD
    gender: str
    blood_group: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    allergy_status: str = "NOT_RECORDED"  # KNOWN_ALLERGY, NO_KNOWN_ALLERGIES, UNKNOWN, NOT_RECORDED


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    allergy_status: Optional[str] = None


class PatientResponse(PatientBase):
    id: str
    mrn: str
    organization_id: str
    created_at: datetime
    allergies: List[AllergySchema] = []

    model_config = ConfigDict(from_attributes=True)


class PaginatedPatientsResponse(BaseModel):
    total: int
    items: List[PatientResponse]
    page: int
    page_size: int
