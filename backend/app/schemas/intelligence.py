from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class VitalMetricSummary(BaseModel):
    parameter: str
    display_name: str
    unit: str
    latest_value: Optional[float] = None
    latest_recorded_at: Optional[datetime] = None
    previous_value: Optional[float] = None
    previous_recorded_at: Optional[datetime] = None
    delta_previous: Optional[float] = None
    rolling_mean: Optional[float] = None
    rolling_std: Optional[float] = None
    measurement_count: int = 0
    days_since_last: Optional[float] = None
    annual_frequency: Optional[float] = None
    trend_direction: str = "INSUFFICIENT_DATA"  # RISING, FALLING, STABLE, VOLATILE, INSUFFICIENT_DATA
    clinical_interpretation: str = "Normal physiological parameter"
    quality_flags: List[str] = Field(default_factory=list)


class VitalAlert(BaseModel):
    alert_id: str
    patient_id: str
    parameter: str
    severity: str  # CRITICAL, WARNING, INFO
    message: str
    explanation: str
    source_vital_id: Optional[str] = None
    recorded_at: datetime
    rule_version: str = "vital-intel-v1.0.0"
    is_read: bool = False
    is_acknowledged: bool = False
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    acknowledgement_note: Optional[str] = None


class VitalTrajectoryPoint(BaseModel):
    vital_id: str
    recorded_at: datetime
    systolic_bp: Optional[int] = None
    diastolic_bp: Optional[int] = None
    heart_rate: Optional[int] = None
    respiratory_rate: Optional[int] = None
    temperature_c: Optional[float] = None
    oxygen_saturation: Optional[float] = None
    bmi: Optional[float] = None
    blood_glucose: Optional[float] = None
    quality_flags: Optional[str] = None
    abnormal_markers: List[str] = Field(default_factory=list)


class VitalIntelligenceSummary(BaseModel):
    patient_id: str
    evaluation_timestamp: datetime
    as_of_timestamp: datetime
    metrics: Dict[str, VitalMetricSummary]
    active_alerts: List[VitalAlert]
    data_quality_warnings: List[str] = Field(default_factory=list)
    historical_trajectory: List[VitalTrajectoryPoint] = Field(default_factory=list)
    service_version: str = "vital-intel-v1.0.0"
    disclaimer: str = "Advisory clinical intelligence decision support only. Requires attending clinician verification."


class LabResultEvaluation(BaseModel):
    result_id: str
    order_id: str
    patient_id: str
    test_name: str
    loinc_code: Optional[str] = None
    category: str
    raw_value: str
    numeric_value: Optional[float] = None
    unit: Optional[str] = None
    canonical_unit: Optional[str] = None
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    critical_low: Optional[float] = None
    critical_high: Optional[float] = None
    range_provenance: str = "Hospital Standard / Clinical Pathology Guidelines"
    classification: str = "NORMAL"  # NORMAL, ABNORMAL_LOW, ABNORMAL_HIGH, CRITICAL_LOW, CRITICAL_HIGH, INDETERMINATE
    is_abnormal: bool = False
    is_critical: bool = False
    delta_previous: Optional[float] = None
    trend_direction: Optional[str] = None  # WORSENING, IMPROVING, STABLE, INSUFFICIENT_DATA
    clinical_explanation: str
    verified_at: Optional[datetime] = None
    verified_by: Optional[str] = None


class LabAlert(BaseModel):
    alert_id: str
    order_id: str
    patient_id: str
    test_name: str
    severity: str  # CRITICAL, WARNING, INFO
    message: str
    explanation: str
    source_result_id: str
    result_value: str
    unit: Optional[str] = None
    timestamp: datetime
    rule_version: str = "lab-intel-v1.0.0"
    is_acknowledged: bool = False
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    acknowledgement_note: Optional[str] = None


class LabIntelligenceSummary(BaseModel):
    patient_id: str
    evaluation_timestamp: datetime
    evaluated_results_count: int
    abnormal_count: int
    critical_count: int
    results: List[LabResultEvaluation]
    active_alerts: List[LabAlert]
    service_version: str = "lab-intel-v1.0.0"
    disclaimer: str = "Clinical laboratory decision support rules. Not an autonomous diagnostic report."


class AlertAcknowledgeRequest(BaseModel):
    acknowledgement_note: Optional[str] = None


class CompactPatientAlertIndicator(BaseModel):
    patient_id: str
    has_active_alerts: bool
    highest_severity: Optional[str] = None  # CRITICAL, WARNING, INFO, None
    active_alert_count: int = 0
    latest_alert_timestamp: Optional[datetime] = None
    latest_alert_summary: Optional[str] = None
    alert_types: List[str] = Field(default_factory=list)

