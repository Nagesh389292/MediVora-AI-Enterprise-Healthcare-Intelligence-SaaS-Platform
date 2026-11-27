"""Shared datetime and immutable audit/event utilities across MediVora services."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import AuditLog, HospitalEvent


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalizes naive or timezone-aware datetimes to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def record_audit_log(
    session: AsyncSession,
    *,
    organization_id: str,
    user_id: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    """Stages an immutable AuditLog entry on the active database session."""
    entry = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        details=details or {},
        timestamp=datetime.now(timezone.utc),
    )
    session.add(entry)
    return entry


def record_hospital_event(
    session: AsyncSession,
    *,
    organization_id: str,
    event_type: str,
    severity: str = "ROUTINE",
    patient_id: Optional[str] = None,
    encounter_id: Optional[str] = None,
    department_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> HospitalEvent:
    """Stages a persisted HospitalEvent on the active database session."""
    event = HospitalEvent(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        patient_id=patient_id,
        encounter_id=encounter_id,
        department_id=department_id,
        event_type=event_type,
        severity=severity,
        payload=payload or {},
        occurred_at=datetime.now(timezone.utc),
    )
    session.add(event)
    return event

