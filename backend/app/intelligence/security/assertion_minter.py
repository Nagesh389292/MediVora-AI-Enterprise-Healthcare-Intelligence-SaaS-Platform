"""
Institutional Assertion Minter & Trusted Database Directory Resolver (Phase 5 Task 1A / R-01).
Resolves active user, organization_id, and current authoritative role directly from `public.users`,
never trusting client-supplied role/tenant claims, and mints short-lived (<=300s) operation-bound
MEDIVORA-ASSERTION-V1 tokens verified by PostgreSQL auth_governance SECURITY DEFINER functions.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.intelligence.security.idp_validator import InstitutionalAuthError
from app.models.all_models import User


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class TrustedDatabaseActor:
    user_id: str
    organization_id: str
    role: str
    email: str


class InstitutionalAssertionMinter:
    """Resolves database directory identity and mints operation-bound MEDIVORA-ASSERTION-V1 tokens."""

    def __init__(
        self,
        signing_key_id: Optional[str] = None,
        signing_secret: Optional[str] = None,
        issuer: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        self.signing_key_id = (signing_key_id or settings.GOVERNANCE_ASSERTION_SIGNING_KEY_ID).strip()
        secret_str = signing_secret if signing_secret is not None else settings.GOVERNANCE_ASSERTION_SIGNING_SECRET
        self.signing_secret = secret_str.encode("utf-8")
        self.issuer = (issuer or settings.GOVERNANCE_ASSERTION_ISSUER).strip()
        self.ttl_seconds = min(int(ttl_seconds or settings.GOVERNANCE_ASSERTION_TTL_SECONDS), 300)

    @staticmethod
    async def resolve_trusted_actor(
        db: AsyncSession,
        user_id: str,
        organization_id: Optional[str] = None,
    ) -> TrustedDatabaseActor:
        """Look up authoritative active user, tenant organization, and role from public.users."""
        res = await db.execute(select(User).where(User.id == user_id))
        user = res.scalars().first()
        if user is None or not user.is_active:
            raise InstitutionalAuthError(f"Actor '{user_id}' does not exist or is inactive in public.users.")
        if organization_id and user.organization_id != organization_id:
            raise InstitutionalAuthError(
                f"Tenant isolation violation: actor '{user_id}' belongs to '{user.organization_id}', not '{organization_id}'."
            )
        return TrustedDatabaseActor(
            user_id=user.id,
            organization_id=user.organization_id,
            role=user.role,
            email=user.email,
        )

    def mint_assertion(
        self,
        actor: TrustedDatabaseActor,
        action: str,
        purpose: str,
        target_id: str,
        audience: str,
        payload_hash: Optional[str] = None,
        replacement_id: Optional[str] = None,
        jti: Optional[str] = None,
    ) -> tuple[str, str, str]:
        """
        Mint an RFC 7519 HS256 MEDIVORA-ASSERTION-V1 token.
        Returns (token, jti, sha256_receipt).
        """
        if len(self.signing_secret) < 32:
            raise InstitutionalAuthError("Governance assertion signing key must be >= 32 bytes.")
        if self.ttl_seconds <= 0 or self.ttl_seconds > 300:
            raise InstitutionalAuthError("Assertion lifetime must be between 1 and 300 seconds.")

        now = int(time.time())
        token_jti = jti or f"jti-{uuid.uuid4().hex}"
        payload: Dict[str, Any] = {
            "iss": self.issuer,
            "aud": audience,
            "sub": actor.user_id,
            "org": actor.organization_id,
            "role": actor.role,
            "act": action,
            "pur": purpose,
            "target": target_id,
            "jti": token_jti,
            "iat": now,
            "nbf": now,
            "exp": now + self.ttl_seconds,
        }
        if payload_hash:
            payload["pld_hash"] = payload_hash
        if replacement_id:
            payload["replacement"] = replacement_id

        header = {"alg": "HS256", "typ": "MEDIVORA-ASSERTION-V1", "kid": self.signing_key_id}
        h_b64 = _b64url(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        p_b64 = _b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        signing_input = f"{h_b64}.{p_b64}".encode("utf-8")
        sig_hex = hmac.new(self.signing_secret, signing_input, hashlib.sha256).hexdigest()
        token = f"{h_b64}.{p_b64}.{sig_hex}"
        receipt = hashlib.sha256(token.encode("utf-8")).hexdigest()
        return token, token_jti, receipt

    def verify_local_assertion(
        self,
        token: str,
        expected_org_id: str,
        expected_action: str,
        expected_target_id: str,
        expected_audience: str,
        expected_payload_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Local fallback verification (used on SQLite dev/unit tests when PostgreSQL SECURITY DEFINER is absent)."""
        parts = token.split(".")
        if len(parts) != 3:
            raise InstitutionalAuthError("Malformed assertion token structure.")
        expected_sig = hmac.new(self.signing_secret, f"{parts[0]}.{parts[1]}".encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, parts[2]):
            raise InstitutionalAuthError("Invalid assertion HMAC signature.")

        def _decode_seg(seg: str) -> Dict[str, Any]:
            pad = "=" * ((4 - len(seg) % 4) % 4)
            return json.loads(base64.urlsafe_b64decode(seg + pad).decode("utf-8"))

        header = _decode_seg(parts[0])
        payload = _decode_seg(parts[1])
        if header.get("alg") != "HS256" or header.get("typ") != "MEDIVORA-ASSERTION-V1":
            raise InstitutionalAuthError("Unsupported assertion header.")

        now = int(time.time())
        if int(payload.get("exp", 0)) < now or int(payload.get("nbf", 0)) > now:
            raise InstitutionalAuthError("Assertion token expired or not yet valid.")
        if payload.get("iss") != self.issuer or payload.get("aud") != expected_audience:
            raise InstitutionalAuthError("Assertion issuer or audience mismatch.")
        if payload.get("org") != expected_org_id or payload.get("act") != expected_action or payload.get("target") != expected_target_id:
            raise InstitutionalAuthError("Assertion tenant, action, or target binding mismatch.")
        if expected_payload_hash and payload.get("pld_hash") != expected_payload_hash:
            raise InstitutionalAuthError("Assertion payload digest mismatch.")
        return payload
