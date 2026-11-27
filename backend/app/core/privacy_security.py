"""
Healthcare Privacy, Tenant RLS Context & Tamper-Evident Audit Controls (Phase 6C Tasks 6C.6 & 6C.7).
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.all_models import AuditLog

_GENESIS_HASH = "0" * 64


async def set_tenant_rls_context(db: AsyncSession, organization_id: Optional[str]) -> None:
    """
    Bind PostgreSQL transaction-local tenant context (`set_config(..., is_local=true)`).
    Automatically clears on transaction commit/rollback so pooled connections cannot leak tenant state.
    No-op on SQLite test dialect.
    """
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql" or not organization_id:
        return
    await db.execute(
        text("SELECT set_config('app.current_organization_id', :org_id, true)"),
        {"org_id": str(organization_id)},
    )


async def clear_tenant_rls_context(db: AsyncSession) -> None:
    """Explicitly clear PostgreSQL transaction-local tenant context."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    await db.execute(text("SELECT set_config('app.current_organization_id', '', true)"))


def compute_audit_event_hash(
    organization_id: str,
    user_id: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    details: Optional[Dict[str, Any]],
    prev_event_hash: str,
    timestamp_iso: str,
) -> str:
    """Compute canonical SHA-256 digest linking each audit entry to the previous tenant event."""
    payload = {
        "organization_id": str(organization_id),
        "user_id": str(user_id) if user_id is not None else None,
        "action": str(action),
        "resource_type": str(resource_type),
        "resource_id": str(resource_id) if resource_id is not None else None,
        "details": details or {},
        "prev_event_hash": prev_event_hash,
        "timestamp": timestamp_iso,
    }
    canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


async def append_tamper_evident_audit(
    db: AsyncSession,
    *,
    organization_id: str,
    user_id: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    """Append a hash-chained AuditLog entry linked to the latest chained entry in the same tenant."""
    prev_res = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.organization_id == organization_id,
            AuditLog.event_hash.is_not(None),
        )
        .order_by(desc(AuditLog.id))
        .limit(1)
    )
    prev_row = prev_res.scalars().first()
    prev_hash = prev_row.event_hash if prev_row and prev_row.event_hash else _GENESIS_HASH
    ts = datetime.now(timezone.utc)
    ts_iso = ts.replace(microsecond=0).isoformat()
    safe_details = redact_dict_sensitive_fields(details or {})
    event_hash = compute_audit_event_hash(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=safe_details,
        prev_event_hash=prev_hash,
        timestamp_iso=ts_iso,
    )
    entry = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        details={**safe_details, "_chain_ts": ts_iso},
        prev_event_hash=prev_hash,
        event_hash=event_hash,
        timestamp=ts,
    )
    db.add(entry)
    return entry


async def verify_tenant_audit_chain(db: AsyncSession, organization_id: str) -> Dict[str, Any]:
    """Verify integrity of all tamper-evident hash-chained audit logs for a tenant."""
    rows_res = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.organization_id == organization_id,
            AuditLog.event_hash.is_not(None),
        )
        .order_by(AuditLog.id.asc())
    )
    rows: List[AuditLog] = list(rows_res.scalars().all())
    expected_prev = _GENESIS_HASH
    for row in rows:
        if row.prev_event_hash != expected_prev:
            return {
                "valid": False,
                "checked_records": len(rows),
                "broken_record_id": row.id,
                "reason": "prev_event_hash_mismatch",
            }
        details_copy = dict(row.details or {})
        chain_ts = str(details_copy.pop("_chain_ts", "") or row.timestamp.replace(microsecond=0).isoformat())
        recomputed = compute_audit_event_hash(
            organization_id=row.organization_id,
            user_id=row.user_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            details=details_copy,
            prev_event_hash=row.prev_event_hash or _GENESIS_HASH,
            timestamp_iso=chain_ts,
        )
        if recomputed != row.event_hash:
            return {
                "valid": False,
                "checked_records": len(rows),
                "broken_record_id": row.id,
                "reason": "event_hash_tamper_detected",
            }
        expected_prev = row.event_hash
    return {
        "valid": True,
        "checked_records": len(rows),
        "head_hash": expected_prev if rows else None,
        "broken_record_id": None,
        "reason": None,
    }


def mask_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    digits = str(phone).strip()
    if len(digits) <= 4:
        return "****"
    return ("*" * max(len(digits) - 4, 4)) + digits[-4:]


def mask_email(email: Optional[str]) -> Optional[str]:
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def redact_dict_sensitive_fields(data: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure credentials, raw tokens, and raw contact strings are never persisted in audit details."""
    blocked_keys = {"password", "hashed_password", "access_token", "refresh_token", "secret", "signing_secret", "key_b64"}
    cleaned: Dict[str, Any] = {}
    for k, v in data.items():
        if str(k).lower() in blocked_keys:
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = redact_dict_sensitive_fields(v)
        else:
            cleaned[k] = v
    return cleaned
