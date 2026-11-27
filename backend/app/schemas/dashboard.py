from typing import List, Optional, Dict
from datetime import datetime
from pydantic import BaseModel


class MetricCard(BaseModel):
    title: str
    value: str
    change: str
    trend: str  # up, down, neutral
    icon: str


class AlertItem(BaseModel):
    id: str
    alert_type: str
    severity: str  # INFO, WARNING, CRITICAL
    message: str
    patient_name: Optional[str] = None
    created_at: datetime


class ActivityItem(BaseModel):
    id: int
    user_name: str
    action: str
    resource: str
    details: Optional[str] = None
    timestamp: datetime


class ConditionDistributionItem(BaseModel):
    condition_name: str
    count: int
    percentage: float


class DashboardMetricsResponse(BaseModel):
    total_patients: int
    active_appointments_today: int
    critical_alerts: int
    completed_consultations: int
    metrics_cards: List[MetricCard]
    recent_alerts: List[AlertItem]
    recent_activity: List[ActivityItem]
    top_conditions: List[ConditionDistributionItem]
