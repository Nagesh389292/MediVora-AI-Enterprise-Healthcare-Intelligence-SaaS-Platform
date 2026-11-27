"""
Shared authorization helpers for tenant- and delegation-scoped queries.
Ensures consistent caregiver permission hierarchy and consent enforcement across endpoints.
"""

from datetime import datetime, timezone
from typing import List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc, or_

from app.api.deps import CAREGIVER_PERMISSION_RANK
from app.models.all_models import User, CaregiverAuthorization, PatientConsentRecord


async def get_caregiver_delegated_patient_ids(
    db: AsyncSession,
    user: User,
    required_permission: str = "APPOINTMENTS_ONLY",
) -> List[str]:
    """
    Returns patient IDs within the user's organization for which the user holds
    an active, unexpired, unrevoked CaregiverAuthorization meeting required_permission and
    backed by an active GRANT CAREGIVER_ACCESS consent record (fail-closed).
    """
    now = datetime.now(timezone.utc)
    required_rank = CAREGIVER_PERMISSION_RANK.get(required_permission, 99)

    auth_res = await db.execute(
        select(CaregiverAuthorization).where(
            CaregiverAuthorization.organization_id == user.organization_id,
            CaregiverAuthorization.caregiver_user_id == user.id,
            CaregiverAuthorization.is_active == True,
            CaregiverAuthorization.revoked_at.is_(None),
            or_(
                CaregiverAuthorization.expires_at.is_(None),
                CaregiverAuthorization.expires_at > now,
            ),
        )
    )
    candidate_ids: List[str] = []
    seen = set()
    for auth in auth_res.scalars().all():
        if auth.patient_id in seen:
            continue
        if CAREGIVER_PERMISSION_RANK.get(auth.permissions or "", 0) >= required_rank:
            candidate_ids.append(auth.patient_id)
            seen.add(auth.patient_id)

    if not candidate_ids:
        return []

    consent_res = await db.execute(
        select(PatientConsentRecord)
        .where(
            PatientConsentRecord.organization_id == user.organization_id,
            PatientConsentRecord.patient_id.in_(candidate_ids),
            PatientConsentRecord.consent_type == "CAREGIVER_ACCESS",
        )
        .order_by(desc(PatientConsentRecord.effective_seq))
    )
    latest_consent_by_patient = {}
    for rec in consent_res.scalars().all():
        if rec.patient_id not in latest_consent_by_patient:
            latest_consent_by_patient[rec.patient_id] = rec

    allowed: List[str] = []
    for pid in candidate_ids:
        latest = latest_consent_by_patient.get(pid)
        # Fail closed: must exist and have event_action == "GRANT" and not revoked
        if latest is None or latest.event_action != "GRANT" or latest.granted is False or latest.revoked_at is not None:
            continue
        allowed.append(pid)
    return allowed

