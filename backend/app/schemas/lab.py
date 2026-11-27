from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class LabCatalogResponse(BaseModel):
    id: str
    test_code: str
    test_name: str
    category: str
    specimen: str
    unit: Optional[str] = None
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    critical_low: Optional[float] = None
    critical_high: Optional[float] = None
    description: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class LabTestItem(BaseModel):
    test_name: str
    category: str = "Biochemistry"
    unit: Optional[str] = None
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None


class LabOrderCreate(BaseModel):
    patient_id: str
    encounter_id: str
    specimen_type: str = "Venous Blood"
    priority: str = "ROUTINE"  # ROUTINE, URGENT, STAT
    tests: List[LabTestItem]


class LabResultInput(BaseModel):
    test_name: str
    category: str = "Biochemistry"
    result_value: str
    unit: Optional[str] = None
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None


class LabResultResponse(LabResultInput):
    id: str
    order_id: str
    is_abnormal: bool = False
    is_critical: bool = False
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class LabOrderResponse(BaseModel):
    id: str
    organization_id: str
    encounter_id: str
    patient_id: str
    ordered_by: str
    status: str
    specimen_type: str
    priority: str
    collected_at: Optional[datetime] = None
    order_date: datetime
    results: List[LabResultResponse] = []

    model_config = ConfigDict(from_attributes=True)


class SubmitLabResultsRequest(BaseModel):
    results: List[LabResultInput]
    order_status: str = "COMPLETED"
