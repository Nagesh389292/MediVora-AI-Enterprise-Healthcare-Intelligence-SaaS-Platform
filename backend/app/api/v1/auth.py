from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Body, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.core.database import get_db
from app.core.config import settings
from app.core.privacy_security import append_tamper_evident_audit
from app.core.rate_limiter import auth_rate_limiter
from app.core.security import (
    verify_password, create_access_token, create_refresh_token, decode_token
)
from app.intelligence.security.idp_validator import InstitutionalAuthError, InstitutionalIdPValidator
from app.models.all_models import User, RevokedToken, AuditLog
from app.schemas.auth import (
    LoginRequest, TokenResponse, RefreshTokenRequest, LogoutRequest, LogoutResponse,
    OidcExchangeRequest, LogoutAllResponse,
)
from app.schemas.user import UserResponse
from app.api.deps import get_current_user, oauth2_scheme

router = APIRouter(prefix="/auth", tags=["Authentication"])


async def _revoke_token_jti(
    db: AsyncSession,
    jti: str,
    user_id: str,
    expires_at: datetime,
    organization_id: Optional[str] = None,
    token_family_id: Optional[str] = None,
) -> None:
    """Persist a JWT jti in the revocation list idempotently."""
    existing = await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))
    if existing.scalars().first() is None:
        db.add(
            RevokedToken(
                organization_id=organization_id,
                jti=jti,
                user_id=user_id,
                token_family_id=token_family_id,
                expires_at=expires_at,
            )
        )


@router.post("/login", response_model=TokenResponse)
async def login(
    req: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Authenticate user with email & password, returning signed JWT tokens."""
    if not settings.ALLOW_LOCAL_PASSWORD_AUTH:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local password authentication is disabled; authenticate via enterprise OIDC provider.",
        )
    client_ip = request.client.host if request.client else "unknown"
    ip_ok, ip_retry = auth_rate_limiter.check_ip_burst(
        client_ip, settings.AUTH_IP_BURST_LIMIT, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
    )
    if not ip_ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication requests. Please retry shortly.",
            headers={"Retry-After": str(ip_retry)},
        )

    blocked, acct_retry = auth_rate_limiter.is_login_blocked(
        client_ip, req.email, settings.AUTH_RATE_LIMIT_MAX_FAILURES, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
    )
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please retry later.",
            headers={"Retry-After": str(acct_retry)},
        )

    res = await db.execute(select(User).where(User.email == req.email))
    user = res.scalars().first()

    # Generic error message to prevent account enumeration
    invalid_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
        headers={"WWW-Authenticate": "Bearer"}
    )

    if not user or not user.is_active:
        auth_rate_limiter.record_login_failure(client_ip, req.email, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS)
        # Audit failed login attempt without sensitive data or credential input
        audit = AuditLog(
            organization_id="UNKNOWN",
            action="LOGIN_FAILURE",
            resource_type="USER",
            resource_id="UNKNOWN",
            ip_address=client_ip,
            details={"reason": "User not found or inactive"}
        )
        db.add(audit)
        await db.commit()
        raise invalid_exc

    if not verify_password(req.password, user.hashed_password):
        auth_rate_limiter.record_login_failure(client_ip, req.email, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS)
        audit = AuditLog(
            organization_id=user.organization_id,
            user_id=user.id,
            action="LOGIN_FAILURE",
            resource_type="USER",
            resource_id=user.id,
            ip_address=client_ip,
            details={"reason": "Password mismatch"}
        )
        db.add(audit)
        await db.commit()
        raise invalid_exc

    auth_rate_limiter.clear_login_failures(client_ip, req.email)

    # Create tokens with unique jti identifiers
    access_token, access_jti = create_access_token(subject=user.id)
    refresh_token, _ = create_refresh_token(subject=user.id)

    # Audit successful login
    audit = AuditLog(
        organization_id=user.organization_id,
        user_id=user.id,
        action="LOGIN_SUCCESS",
        resource_type="USER",
        resource_id=user.id,
        ip_address=client_ip,
        details={"jti": access_jti, "role": user.role}
    )
    db.add(audit)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization_id=user.organization_id
    )


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(
    current_user: User = Depends(get_current_user)
):
    """Retrieve profile and scope of currently authenticated user."""
    return current_user


@router.post("/refresh", response_model=TokenResponse)
async def refresh_access_token(
    req: RefreshTokenRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Exchange valid unrevoked refresh token for freshly rotated access and refresh tokens."""
    client_ip = request.client.host if request.client else "unknown"
    ip_ok, ip_retry = auth_rate_limiter.check_ip_burst(
        client_ip, settings.AUTH_IP_BURST_LIMIT, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
    )
    if not ip_ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many token refresh requests. Please retry shortly.",
            headers={"Retry-After": str(ip_retry)},
        )

    payload = decode_token(req.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    jti = payload.get("jti")
    user_id = payload.get("sub")
    if not jti or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token claims",
            headers={"WWW-Authenticate": "Bearer"}
        )

    fid = payload.get("fid")
    revoked_res = await db.execute(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked_res.scalars().first() is not None:
        # Refresh token reuse detected: compromise the entire token family (fid) immediately
        reused_user = (await db.execute(select(User).where(User.id == user_id))).scalars().first()
        if reused_user is not None:
            if fid:
                await _revoke_token_jti(
                    db,
                    f"family-compromised:{fid}",
                    reused_user.id,
                    datetime.fromtimestamp(
                        payload.get("exp", datetime.now(timezone.utc).timestamp() + 86400 * 7),
                        tz=timezone.utc,
                    ),
                    organization_id=reused_user.organization_id,
                    token_family_id=fid,
                )
            await append_tamper_evident_audit(
                db,
                organization_id=reused_user.organization_id,
                user_id=reused_user.id,
                action="REFRESH_TOKEN_REUSE_DETECTED",
                resource_type="USER",
                resource_id=reused_user.id,
                ip_address=client_ip,
                details={"replayed_jti": jti, "token_family_id": fid},
            )
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if fid:
        comp_res = await db.execute(
            select(RevokedToken).where(RevokedToken.jti == f"family-compromised:{fid}")
        )
        if comp_res.scalars().first() is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token family invalidated due to token reuse detection",
                headers={"WWW-Authenticate": "Bearer"},
            )

    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalars().first()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account inactive or not found"
        )

    if user.session_revoked_after is not None:
        rev_after = (
            user.session_revoked_after.replace(tzinfo=timezone.utc).timestamp()
            if user.session_revoked_after.tzinfo is None
            else user.session_revoked_after.timestamp()
        )
        rf_issued = float(payload.get("issued_at_ts") or payload.get("iat") or 0.0)
        if rf_issued <= rev_after:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token invalidated by global session revocation",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Rotate refresh token: revoke consumed refresh jti atomically before issuing new pair in same family
    exp_ts = payload.get("exp", datetime.now(timezone.utc).timestamp() + 86400 * 7)
    await _revoke_token_jti(
        db,
        jti,
        user.id,
        datetime.fromtimestamp(exp_ts, tz=timezone.utc),
        organization_id=user.organization_id,
        token_family_id=fid,
    )

    new_access_token, _ = create_access_token(subject=user.id)
    new_refresh_token, _ = create_refresh_token(subject=user.id, family_id=fid)

    db.add(AuditLog(
        organization_id=user.organization_id,
        user_id=user.id,
        action="TOKEN_REFRESH_ROTATED",
        resource_type="USER",
        resource_id=user.id,
        ip_address=client_ip,
        details={"rotated_jti": jti},
    ))
    await db.commit()

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization_id=user.organization_id
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    req: Optional[LogoutRequest] = Body(default=None),
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Revoke active JWT access token (and optional refresh token)."""
    payload = decode_token(token)
    if payload and "jti" in payload:
        exp_timestamp = payload.get("exp", datetime.now(timezone.utc).timestamp() + 3600)
        expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
        await _revoke_token_jti(
            db,
            payload["jti"],
            current_user.id,
            expires_at,
            organization_id=current_user.organization_id,
        )

    if req and req.refresh_token:
        rf_payload = decode_token(req.refresh_token)
        if rf_payload and "jti" in rf_payload:
            rf_exp = datetime.fromtimestamp(
                rf_payload.get("exp", datetime.now(timezone.utc).timestamp() + 86400 * 7),
                tz=timezone.utc
            )
            await _revoke_token_jti(
                db,
                rf_payload["jti"],
                current_user.id,
                rf_exp,
                organization_id=current_user.organization_id,
            )

    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="LOGOUT",
        resource_type="USER",
        resource_id=current_user.id,
        details={"status": "revoked"},
    )
    await db.commit()

    return LogoutResponse()


@router.post("/logout-all", response_model=LogoutAllResponse)
async def logout_all_sessions(
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke every active access and refresh token previously minted for the authenticated user."""
    now = datetime.now(timezone.utc)
    current_user.session_revoked_after = now
    payload = decode_token(token)
    if payload and "jti" in payload:
        exp_timestamp = payload.get("exp", now.timestamp() + 3600)
        await _revoke_token_jti(
            db,
            payload["jti"],
            current_user.id,
            datetime.fromtimestamp(exp_timestamp, tz=timezone.utc),
            organization_id=current_user.organization_id,
        )

    await append_tamper_evident_audit(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="LOGOUT_ALL_SESSIONS",
        resource_type="USER",
        resource_id=current_user.id,
        details={"revoked_after": now.isoformat()},
    )
    await db.commit()
    return LogoutAllResponse(revoked_after=now)


@router.post("/oidc/exchange", response_model=TokenResponse)
async def exchange_oidc_token(
    req: OidcExchangeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Validate an upstream OIDC/Cognito JWT via InstitutionalIdPValidator (discovery/JWKS/alg/MFA),
    bind strictly to an active authoritative user directory membership, and issue session tokens.
    """
    client_ip = request.client.host if request.client else "unknown"
    ip_ok, ip_retry = auth_rate_limiter.check_ip_burst(
        client_ip, settings.AUTH_IP_BURST_LIMIT, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
    )
    if not ip_ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication requests.",
            headers={"Retry-After": str(ip_retry)},
        )

    try:
        identity = InstitutionalIdPValidator().verify_idp_token(req.id_token)
    except InstitutionalAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"OIDC token verification failed: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = (await db.execute(select(User).where(User.oidc_subject == identity.subject))).scalars().first()
    if user is None and identity.email:
        user = (await db.execute(select(User).where(User.email == identity.email))).scalars().first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OIDC identity is not provisioned as an active user in directory.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if identity.organization_hint and identity.organization_hint != user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="OIDC tenant claim mismatch against directory organization membership.",
        )
    if not user.oidc_subject:
        user.oidc_subject = identity.subject

    access_token, access_jti = create_access_token(subject=user.id)
    refresh_token, _ = create_refresh_token(subject=user.id)
    await append_tamper_evident_audit(
        db,
        organization_id=user.organization_id,
        user_id=user.id,
        action="OIDC_LOGIN_SUCCESS",
        resource_type="USER",
        resource_id=user.id,
        ip_address=client_ip,
        details={"jti": access_jti, "kid": identity.kid, "mfa_verified": identity.mfa_verified},
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization_id=user.organization_id,
    )
