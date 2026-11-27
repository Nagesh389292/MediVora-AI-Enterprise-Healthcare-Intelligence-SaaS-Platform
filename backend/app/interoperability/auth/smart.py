"""
SMART on FHIR v1/v2 Authorization & Tenant Context Enforcement (Phase 6E).

Supports dual-mode fail-closed authentication:
  1. MediVora internal HS256 bearer JWT (`decode_token`), deriving conservative
     SMART scopes from the verified `User.role` (and honoring optional explicit
     `scope` restriction claims if present).
  2. External SMART OAuth2/OIDC asymmetric bearer JWT (`RS*`/`ES*` with `kid`),
     validated fail-closed via `InstitutionalIdPValidator` (`iss`, `aud`, JWKS),
     requiring a valid `organization_id` tenant claim matching `Organization`
     membership + an active mapped `User` / service principal and explicit
     `system|user|patient/<ResourceType>.(read|write|*)` scopes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from typing import Any, Callable, Coroutine, Dict, Iterable, Optional, Tuple

import jwt
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from app.api.deps import oauth2_scheme
from app.core.config import settings
from app.core.database import get_db
from app.core.privacy_security import set_tenant_rls_context
from app.core.security import decode_token
from app.intelligence.security.idp_validator import (
    ALLOWED_IDP_ALGORITHMS,
    InstitutionalAuthError,
    InstitutionalIdPValidator,
)
from app.models.all_models import Organization, RevokedToken, User

_ROLE_SMART_SCOPES: Dict[str, Tuple[str, ...]] = {
    "ADMIN": (
        "user/*.read",
        "user/*.write",
        "system/*.read",
        "system/*.write",
    ),
    "DOCTOR": (
        "user/Patient.read",
        "user/Patient.write",
        "user/Practitioner.read",
        "user/Organization.read",
        "user/Encounter.read",
        "user/Encounter.write",
        "user/Observation.read",
        "user/Observation.write",
        "user/Condition.read",
        "user/Condition.write",
        "user/DiagnosticReport.read",
        "user/DiagnosticReport.write",
        "user/MedicationRequest.read",
        "user/MedicationRequest.write",
        "user/AllergyIntolerance.read",
        "user/AllergyIntolerance.write",
        "user/Appointment.read",
        "user/Appointment.write",
        "user/Procedure.read",
        "user/CarePlan.read",
        "user/Consent.read",
        "user/Consent.write",
        "user/Provenance.read",
        "user/Bundle.read",
        "user/Bundle.write",
    ),
    "NURSE": (
        "user/Patient.read",
        "user/Practitioner.read",
        "user/Encounter.read",
        "user/Encounter.write",
        "user/Observation.read",
        "user/Observation.write",
        "user/Condition.read",
        "user/DiagnosticReport.read",
        "user/MedicationRequest.read",
        "user/AllergyIntolerance.read",
        "user/Appointment.read",
        "user/Procedure.read",
        "user/CarePlan.read",
        "user/Consent.read",
        "user/Bundle.read",
    ),
    "LAB_TECH": (
        "user/Patient.read",
        "user/Encounter.read",
        "user/Observation.read",
        "user/Observation.write",
        "user/DiagnosticReport.read",
        "user/DiagnosticReport.write",
        "user/Bundle.read",
    ),
    "PHARMACIST": (
        "user/Patient.read",
        "user/Encounter.read",
        "user/MedicationRequest.read",
        "user/MedicationRequest.write",
        "user/AllergyIntolerance.read",
        "user/Condition.read",
        "user/Observation.read",
    ),
    "PATIENT": (
        "patient/*.read",
        "patient/Consent.write",
    ),
    "CAREGIVER": (
        "patient/*.read",
    ),
}


@dataclass(frozen=True)
class SmartPrincipal:
    user: User
    organization_id: str
    scopes: Tuple[str, ...]
    auth_method: str
    patient_id: Optional[str] = None


def _parse_scope_claims(claims: Dict[str, Any]) -> Tuple[str, ...]:
    raw_scope = claims.get("scope")
    tokens: list[str] = []
    if isinstance(raw_scope, str) and raw_scope.strip():
        tokens.extend(part.strip() for part in raw_scope.split() if part.strip())
    elif isinstance(raw_scope, list):
        tokens.extend(str(part).strip() for part in raw_scope if str(part).strip())

    raw_scp = claims.get("scp")
    if isinstance(raw_scp, str) and raw_scp.strip():
        tokens.extend(part.strip() for part in raw_scp.split() if part.strip())
    elif isinstance(raw_scp, list):
        tokens.extend(str(part).strip() for part in raw_scp if str(part).strip())

    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            ordered.append(tok)
    return tuple(ordered)


def _scope_grants(scope: str, resource_type: str, action: str) -> bool:
    """
    Match SMART v1/v2 scopes (`system|user|patient/<ResourceType|*>.[read|write|*|cruds]`).
    """
    if "/" not in scope or "." not in scope:
        return False
    context_part, rest = scope.split("/", 1)
    if context_part not in {"system", "user", "patient"}:
        return False
    res_part, perm_part = rest.split(".", 1)
    if res_part != "*" and res_part != resource_type:
        return False

    norm_action = action.strip().lower()
    norm_perm = perm_part.strip().lower()
    if norm_perm == "*":
        return True
    if norm_perm in {"read", "write"}:
        return norm_perm == norm_action
    if set(norm_perm) <= {"c", "r", "u", "d", "s"}:
        if norm_action == "read":
            return "r" in norm_perm or "s" in norm_perm
        if norm_action == "write":
            return any(ch in norm_perm for ch in ("c", "u", "d"))
    return False


def has_smart_scope(scopes: Iterable[str], resource_type: str, action: str = "read") -> bool:
    return any(_scope_grants(sc, resource_type, action) for sc in scopes)


async def _authenticate_internal_jwt(token: str, db: AsyncSession) -> SmartPrincipal:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials or token expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if payload is None:
        raise credentials_exception

    user_id = payload.get("sub")
    token_type = payload.get("type")
    jti = payload.get("jti")
    if not user_id or token_type != "access" or not jti:
        raise credentials_exception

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

    role_scopes = _ROLE_SMART_SCOPES.get(str(user.role or "").upper(), ())
    explicit_scopes = _parse_scope_claims(payload)
    if explicit_scopes:
        effective_scopes = tuple(
            sc for sc in explicit_scopes
            if any(
                _scope_grants(r_sc, sc.split("/", 1)[1].split(".", 1)[0], "read")
                or _scope_grants(r_sc, sc.split("/", 1)[1].split(".", 1)[0], "write")
                for r_sc in role_scopes
                if "/" in sc and "." in sc
            )
        )
    else:
        effective_scopes = role_scopes

    patient_id = user.patient.id if user.patient else None
    return SmartPrincipal(
        user=user,
        organization_id=user.organization_id,
        scopes=effective_scopes,
        auth_method="INTERNAL_JWT",
        patient_id=patient_id,
    )


async def _authenticate_external_smart_oidc(token: str, db: AsyncSession) -> SmartPrincipal:
    if not settings.SMART_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SMART on FHIR OAuth2/OIDC authentication is disabled.",
        )

    issuer = (settings.SMART_ISSUER or settings.INSTITUTIONAL_IDP_ISSUER).strip()
    validator = InstitutionalIdPValidator(
        issuer=issuer,
        audience=settings.INSTITUTIONAL_IDP_AUDIENCE,
    )
    try:
        identity = validator.verify_idp_token(token)
    except InstitutionalAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"SMART OIDC validation failed: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    claims = identity.claims
    org_claim = str(
        claims.get("organization_id")
        or identity.organization_hint
        or ""
    ).strip()
    if not org_claim:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SMART token rejected: missing required organization_id tenant claim.",
        )

    org_row = (
        await db.execute(select(Organization).where(Organization.id == org_claim))
    ).scalars().first()
    if org_row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SMART token rejected: organization_id does not match any active tenant.",
        )

    # Resolve active mapped User or service principal strictly inside org_claim
    user = (
        await db.execute(
            select(User)
            .options(selectinload(User.patient))
            .where(
                User.organization_id == org_claim,
                User.oidc_subject == identity.subject,
            )
        )
    ).scalars().first()

    if user is None and identity.email:
        user = (
            await db.execute(
                select(User)
                .options(selectinload(User.patient))
                .where(
                    User.organization_id == org_claim,
                    User.email == identity.email,
                )
            )
        ).scalars().first()

    if user is None:
        user = (
            await db.execute(
                select(User)
                .options(selectinload(User.patient))
                .where(
                    User.organization_id == org_claim,
                    User.id == identity.subject,
                )
            )
        ).scalars().first()

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SMART token rejected: subject has no active user/service principal in organization.",
        )

    scopes = _parse_scope_claims(claims)
    if not scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SMART token rejected: missing explicit SMART 'scope' claim.",
        )

    patient_claim = claims.get("patient")
    patient_id = str(patient_claim).strip() if patient_claim else (user.patient.id if user.patient else None)
    return SmartPrincipal(
        user=user,
        organization_id=org_claim,
        scopes=scopes,
        auth_method="SMART_OIDC",
        patient_id=patient_id,
    )


def require_smart_scope(
    resource_type: str,
    action: str = "read",
) -> Callable[..., Coroutine[Any, Any, SmartPrincipal]]:
    """
    FastAPI dependency enforcing SMART on FHIR scopes (`<ResourceType>.<read|write>`)
    and PostgreSQL transaction-local tenant RLS context.
    """
    norm_action = action.strip().lower()
    if norm_action not in {"read", "write"}:
        raise ValueError(f"Unsupported SMART action '{action}'; expected 'read' or 'write'.")

    async def _smart_guard(
        token: str = Depends(oauth2_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> SmartPrincipal:
        try:
            header = jwt.get_unverified_header(token)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Malformed bearer token header: {exc}",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        alg = str(header.get("alg") or "")
        kid = header.get("kid")
        if alg in ALLOWED_IDP_ALGORITHMS or kid:
            principal = await _authenticate_external_smart_oidc(token, db)
        else:
            principal = await _authenticate_internal_jwt(token, db)

        if not has_smart_scope(principal.scopes, resource_type, norm_action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Insufficient SMART scope for {resource_type}.{norm_action} "
                    f"(auth_method={principal.auth_method})."
                ),
            )

        await set_tenant_rls_context(db, principal.organization_id)
        return principal

    return _smart_guard
