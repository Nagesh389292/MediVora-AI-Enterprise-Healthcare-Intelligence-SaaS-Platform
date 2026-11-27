"""
Institutional Identity Provider (IdP) Validator (Phase 5 Task 1A / R-01).
Validates upstream OIDC / OAuth 2.0 JWTs with strict asymmetric algorithm allowlisting,
JWKS key-ID (kid) lookup + rotation support, issuer/audience checks, and fail-closed semantics.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional
from urllib.parse import urlparse

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm, ECAlgorithm

from app.core.config import settings


ALLOWED_IDP_ALGORITHMS = ("RS256", "RS384", "RS512", "ES256", "ES384")


class InstitutionalAuthError(PermissionError):
    """Raised when institutional IdP authentication or trust-chain validation fails."""


@dataclass(frozen=True)
class VerifiedInstitutionalIdentity:
    subject: str
    email: Optional[str]
    organization_hint: Optional[str]
    issuer: str
    audience: str
    kid: str
    claims: Dict[str, Any]
    mfa_verified: bool = False


class InstitutionalIdPValidator:
    """Fail-closed OIDC/JWKS validator with discovery, MFA verification, and key rotation."""

    def __init__(
        self,
        issuer: Optional[str] = None,
        audience: Optional[str] = None,
        jwks_url: Optional[str] = None,
        jwks_json: Optional[str] = None,
        discovery_url: Optional[str] = None,
        require_mfa: Optional[bool] = None,
        cache_ttl_seconds: Optional[int] = None,
        allowed_algorithms: Iterable[str] = ALLOWED_IDP_ALGORITHMS,
    ) -> None:
        self.issuer = (issuer or settings.INSTITUTIONAL_IDP_ISSUER).strip()
        self.audience = (audience or settings.INSTITUTIONAL_IDP_AUDIENCE).strip()
        self.discovery_url = (
            discovery_url if discovery_url is not None else settings.INSTITUTIONAL_IDP_DISCOVERY_URL
        )
        self.jwks_url = jwks_url if jwks_url is not None else settings.INSTITUTIONAL_IDP_JWKS_URL
        self.jwks_json = jwks_json if jwks_json is not None else settings.INSTITUTIONAL_IDP_JWKS_JSON
        self.require_mfa = settings.OIDC_REQUIRE_MFA if require_mfa is None else require_mfa
        self.cache_ttl_seconds = cache_ttl_seconds or settings.INSTITUTIONAL_IDP_JWKS_CACHE_TTL_SECONDS
        self.allowed_algorithms = tuple(allowed_algorithms)
        self._cached_keys: Dict[str, Any] = {}
        self._cache_expires_at: float = 0.0

    def _resolve_discovery_jwks_url(self) -> Optional[str]:
        if not self.discovery_url:
            return None
        scheme = urlparse(self.discovery_url).scheme.lower()
        if scheme not in {"https", "http"}:
            raise InstitutionalAuthError(f"Unsupported OIDC discovery URL scheme '{scheme}'.")
        resp = httpx.get(self.discovery_url, timeout=5.0)
        resp.raise_for_status()
        doc = resp.json()
        disc_issuer = str(doc.get("issuer") or "").strip()
        if not disc_issuer or disc_issuer != self.issuer:
            raise InstitutionalAuthError(
                f"OIDC discovery issuer mismatch: expected '{self.issuer}', got '{disc_issuer}'."
            )
        jwks_uri = str(doc.get("jwks_uri") or "").strip()
        if not jwks_uri:
            raise InstitutionalAuthError("OIDC discovery document missing 'jwks_uri'.")
        self.jwks_url = jwks_uri
        return jwks_uri

    def _parse_jwks(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        keys_out: Dict[str, Any] = {}
        for jwk_dict in payload.get("keys", []):
            kid = jwk_dict.get("kid")
            kty = jwk_dict.get("kty")
            if not kid or not kty:
                continue
            jwk_str = json.dumps(jwk_dict)
            if kty == "RSA":
                keys_out[kid] = RSAAlgorithm.from_jwk(jwk_str)
            elif kty == "EC":
                keys_out[kid] = ECAlgorithm.from_jwk(jwk_str)
        return keys_out

    def _load_jwks(self, force_refresh: bool = False) -> Dict[str, Any]:
        now = time.monotonic()
        if not force_refresh and self._cached_keys and now < self._cache_expires_at:
            return self._cached_keys

        raw_data: Optional[Dict[str, Any]] = None
        if self.jwks_json:
            raw_data = json.loads(self.jwks_json)
        else:
            if not self.jwks_url and self.discovery_url:
                self._resolve_discovery_jwks_url()
            if self.jwks_url:
                scheme = urlparse(self.jwks_url).scheme.lower()
                if scheme not in {"https", "http"}:
                    raise InstitutionalAuthError(f"Unsupported JWKS URL scheme '{scheme}'; only HTTP(S) is allowed.")
                resp = httpx.get(self.jwks_url, timeout=5.0)
                resp.raise_for_status()
                raw_data = resp.json()

        if not raw_data:
            raise InstitutionalAuthError("Institutional IdP JWKS is not configured; failing closed.")

        parsed = self._parse_jwks(raw_data)
        if not parsed:
            raise InstitutionalAuthError("Institutional IdP JWKS contains zero valid asymmetric keys.")

        self._cached_keys = parsed
        self._cache_expires_at = now + self.cache_ttl_seconds
        return self._cached_keys

    def verify_idp_token(self, token: str) -> VerifiedInstitutionalIdentity:
        if not token or not isinstance(token, str):
            raise InstitutionalAuthError("Missing institutional IdP bearer token.")

        try:
            unverified_header = jwt.get_unverified_header(token)
        except Exception as exc:
            raise InstitutionalAuthError(f"Malformed IdP JWT header: {exc}") from exc

        alg = unverified_header.get("alg")
        kid = unverified_header.get("kid")
        if not alg or alg not in self.allowed_algorithms:
            raise InstitutionalAuthError(
                f"Rejected IdP token algorithm '{alg}'. Only asymmetric algorithms {self.allowed_algorithms} are permitted."
            )
        if not kid:
            raise InstitutionalAuthError("Rejected IdP token: missing 'kid' header for key rotation validation.")

        keys = self._load_jwks(force_refresh=False)
        public_key = keys.get(kid)
        if public_key is None:
            # Handle key rotation by refreshing JWKS once on unknown kid
            keys = self._load_jwks(force_refresh=True)
            public_key = keys.get(kid)
        if public_key is None:
            raise InstitutionalAuthError(f"Unknown or rotated-out IdP key ID '{kid}'.")

        try:
            claims = jwt.decode(
                token,
                key=public_key,
                algorithms=list(self.allowed_algorithms),
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["iss", "aud", "sub", "exp", "iat"]},
                leeway=30,
            )
        except Exception as exc:
            raise InstitutionalAuthError(f"Institutional IdP JWT verification failed: {exc}") from exc

        subject = str(claims.get("sub") or "").strip()
        if not subject:
            raise InstitutionalAuthError("Institutional IdP JWT missing non-empty 'sub' claim.")

        amr_values = {str(x).lower() for x in (claims.get("amr") or []) if isinstance(x, str)}
        acr_val = str(claims.get("acr") or "").lower()
        mfa_ok = bool(
            amr_values & {"mfa", "totp", "otp", "hwk", "swk", "sms"}
            or claims.get("cognito:mfa") is True
            or "mfa" in acr_val
            or acr_val in {"2", "3", "aal2", "aal3"}
        )
        if self.require_mfa and not mfa_ok:
            raise InstitutionalAuthError("OIDC MFA enforcement rejected token lacking MFA assurance claims (amr/acr).")

        return VerifiedInstitutionalIdentity(
            subject=subject,
            email=claims.get("email"),
            organization_hint=claims.get("custom:organization_id") or claims.get("org") or claims.get("tenant_id"),
            issuer=self.issuer,
            audience=self.audience,
            kid=kid,
            claims=claims,
            mfa_verified=mfa_ok,
        )
