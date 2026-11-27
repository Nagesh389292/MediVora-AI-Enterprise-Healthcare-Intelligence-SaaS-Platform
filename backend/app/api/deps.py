from datetime import datetime, timezone
from typing import List, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.core.privacy_security import set_tenant_rls_context
from app.core.security import decode_token
from sqlalchemy import desc
from app.models.all_models import (
    User, Patient, RevokedToken, CaregiverAuthorization, PatientConsentRecord
)

CLINICAL_STAFF_ROLES = {"DOCTOR", "NURSE", "LAB_TECH", "PHARMACIST", "ADMIN"}
CAREGIVER_PERMISSION_RANK = {
    "APPOINTMENTS_ONLY": 1,
    "VIEW_TIMELINE": 2,
    "FULL_CARE_DELEGATE": 3,
}

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials or token expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if payload is None:
        raise credentials_exception
    
    user_id: str = payload.get("sub")
    token_type: str = payload.get("type")
    jti: str = payload.get("jti")

    if user_id is None or token_type != "access" or jti is None:
        raise credentials_exception

    # Check if token has been revoked
    revoked = await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    result = await db.execute(
        select(User).options(selectinload(User.patient)).where(User.id == user_id)
    )
    user = result.scalars().first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Inactive user account")

    if user.session_revoked_after is not None:
        revoked_after_ts = (
            user.session_revoked_after.replace(tzinfo=timezone.utc).timestamp()
            if user.session_revoked_after.tzinfo is None
            else user.session_revoked_after.timestamp()
        )
        token_issued = float(payload.get("issued_at_ts") or payload.get("iat") or 0.0)
        if token_issued <= revoked_after_ts:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been globally revoked; please re-authenticate",
                headers={"WWW-Authenticate": "Bearer"},
            )

    await set_tenant_rls_context(db, user.organization_id)
    return user


def require_roles(allowed_roles: List[str]):
    """Enforce role-based access control (RBAC)."""
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted for role '{current_user.role}'. Required one of: {allowed_roles}"
            )
        return current_user
    return role_checker


async def verify_patient_access(
    patient_id: str,
    current_user: User,
    db: AsyncSession,
    required_permission: str = "VIEW_TIMELINE",
    allow_caregiver: bool = True,
    options: Optional[list] = None,
) -> Patient:
    """Enforce patient data isolation, tenant boundaries, consent, and caregiver permission scoping."""
    stmt = select(Patient).where(Patient.id == patient_id)
    if options:
        stmt = stmt.options(*options)
    res = await db.execute(stmt)
    patient = res.scalars().first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID '{patient_id}' not found"
        )

    # 1. Tenant boundary enforcement: Cross-organization access denial
    if patient.organization_id != current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-organization access denied: Patient belongs to another organization"
        )

    # 2. Organization-scoped clinical/admin staff access
    if current_user.role in CLINICAL_STAFF_ROLES:
        return patient

    # 3. Patient self-access or authorized caregiver check
    if current_user.role in ("PATIENT", "CAREGIVER"):
        if current_user.patient and current_user.patient.id == patient.id:
            return patient

        if allow_caregiver:
            # Verify global CAREGIVER_ACCESS consent has not been explicitly revoked
            consent_res = await db.execute(
                select(PatientConsentRecord)
                .where(
                    PatientConsentRecord.organization_id == patient.organization_id,
                    PatientConsentRecord.patient_id == patient.id,
                    PatientConsentRecord.consent_type == "CAREGIVER_ACCESS",
                )
                .order_by(desc(PatientConsentRecord.effective_seq))
            )
            latest_consent = consent_res.scalars().first()
            if latest_consent and (latest_consent.event_action != "GRANT" or not latest_consent.granted or latest_consent.revoked_at is not None):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: Patient has revoked caregiver access consent"
                )

            auth_res = await db.execute(
                select(CaregiverAuthorization).where(
                    CaregiverAuthorization.organization_id == patient.organization_id,
                    CaregiverAuthorization.patient_id == patient.id,
                    CaregiverAuthorization.caregiver_user_id == current_user.id,
                    CaregiverAuthorization.is_active.is_(True),
                    CaregiverAuthorization.revoked_at.is_(None),
                )
            )
            auth = auth_res.scalars().first()
            if auth:
                now = datetime.now(timezone.utc)
                expires_at = (
                    auth.expires_at.replace(tzinfo=timezone.utc)
                    if auth.expires_at is not None and auth.expires_at.tzinfo is None
                    else auth.expires_at
                )
                if expires_at is not None and expires_at <= now:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Access denied: Caregiver delegation has expired"
                    )
                granted_rank = CAREGIVER_PERMISSION_RANK.get(auth.permissions or "", 0)
                needed_rank = CAREGIVER_PERMISSION_RANK.get(required_permission, 99)
                if granted_rank >= needed_rank:
                    return patient
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        f"Access denied: Caregiver permission '{auth.permissions}' is insufficient; "
                        f"'{required_permission}' required"
                    ),
                )

        if current_user.role == "PATIENT":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Patients are strictly restricted to their own health records"
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Restricted to the patient, authorized caregiver, or treating clinical team"
        )

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Access denied for role '{current_user.role}'"
    )
