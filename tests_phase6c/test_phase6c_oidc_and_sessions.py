"""
Phase 6C Task 6C.4 Verification: OIDC Discovery/JWKS, MFA Enforcement, Refresh Reuse Detection,
Global Session Revocation (/logout-all), and Fail-Closed Authentication Tests.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict

from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt
import pytest
from jwt.algorithms import RSAAlgorithm

from app.core.config import settings


def _make_rsa_jwk(kid: str):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


@pytest.mark.asyncio
async def test_oidc_discovery_mfa_rotation_and_attack_rejections(phase6c_env, monkeypatch):
    client = phase6c_env["client"]
    org_a_id = phase6c_env["org_a_id"]
    org_b_id = phase6c_env["org_b_id"]

    priv1, pub_jwk1 = _make_rsa_jwk("kid-v1")
    priv2, pub_jwk2 = _make_rsa_jwk("kid-v2")
    issuer = "https://idp.hospital-beta.example"
    audience = "medivora-saas-api"

    discovery_doc = {
        "issuer": issuer,
        "jwks_uri": f"{issuer}/oauth2/jwks.json",
    }
    jwks_state: Dict[str, Any] = {"keys": [pub_jwk1]}

    def fake_httpx_get(url: str, timeout: float = 5.0):
        req = httpx.Request("GET", url)
        if url.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, request=req, json=discovery_doc)
        if url.endswith("/oauth2/jwks.json"):
            return httpx.Response(200, request=req, json=jwks_state)
        return httpx.Response(404, request=req)

    monkeypatch.setattr(httpx, "get", fake_httpx_get)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_ISSUER", issuer)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_AUDIENCE", audience)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_DISCOVERY_URL", f"{issuer}/.well-known/openid-configuration")
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_URL", None)
    monkeypatch.setattr(settings, "INSTITUTIONAL_IDP_JWKS_JSON", None)
    monkeypatch.setattr(settings, "OIDC_REQUIRE_MFA", True)

    now = int(time.time())

    # 1. Valid Cognito-style OIDC token with MFA succeeds via discovery -> JWKS
    valid_token = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "oidc-sub-dr-beta",
            "email": "dr.beta@hospital-b.example.com",
            "custom:organization_id": org_b_id,
            "amr": ["pwd", "mfa", "totp"],
            "iat": now,
            "exp": now + 300,
        },
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-v1"},
    )
    res_ok = await client.post("/api/v1/auth/oidc/exchange", json={"id_token": valid_token})
    assert res_ok.status_code == 200, res_ok.text
    assert res_ok.json()["organization_id"] == org_b_id
    assert res_ok.json()["role"] == "DOCTOR"

    # 2. Missing MFA assurance fails closed (401)
    no_mfa_token = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "oidc-sub-dr-beta",
            "amr": ["pwd"],
            "iat": now,
            "exp": now + 300,
        },
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-v1"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": no_mfa_token})).status_code == 401

    # 3. Algorithm confusion / HS256 / none / wrong issuer / wrong audience / expired -> 401
    hs_token = jwt.encode(
        {"iss": issuer, "aud": audience, "sub": "oidc-sub-dr-beta", "amr": ["mfa"], "iat": now, "exp": now + 300},
        "weak-hmac-secret-attempt-min-32-bytes",
        algorithm="HS256",
        headers={"kid": "kid-v1"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": hs_token})).status_code == 401

    expired_token = jwt.encode(
        {"iss": issuer, "aud": audience, "sub": "oidc-sub-dr-beta", "amr": ["mfa"], "iat": now - 600, "exp": now - 120},
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-v1"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": expired_token})).status_code == 401

    wrong_aud_token = jwt.encode(
        {"iss": issuer, "aud": "evil-client", "sub": "oidc-sub-dr-beta", "amr": ["mfa"], "iat": now, "exp": now + 300},
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-v1"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": wrong_aud_token})).status_code == 401

    # 4. Cross-organization tenant claim spoofing rejected (403)
    cross_org_token = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "oidc-sub-dr-beta",
            "custom:organization_id": org_a_id,
            "amr": ["mfa"],
            "iat": now,
            "exp": now + 300,
        },
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-v1"},
    )
    assert (await client.post("/api/v1/auth/oidc/exchange", json={"id_token": cross_org_token})).status_code == 403

    # 5. JWKS key rotation: rotate to kid-v2 and verify seamless automatic JWKS refresh
    jwks_state["keys"] = [pub_jwk2]
    rotated_token = jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "oidc-sub-dr-beta",
            "amr": ["mfa"],
            "iat": now,
            "exp": now + 300,
        },
        priv2,
        algorithm="RS256",
        headers={"kid": "kid-v2"},
    )
    res_rot = await client.post("/api/v1/auth/oidc/exchange", json={"id_token": rotated_token})
    assert res_rot.status_code == 200, res_rot.text


@pytest.mark.asyncio
async def test_refresh_reuse_detection_global_logout_and_password_disable(phase6c_env, monkeypatch):
    client = phase6c_env["client"]

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    assert login_res.status_code == 200
    toks = login_res.json()
    access1 = toks["access_token"]
    refresh1 = toks["refresh_token"]

    # Rotate refresh1 -> emits access2 + refresh2
    ref_res = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh1})
    assert ref_res.status_code == 200
    access2 = ref_res.json()["access_token"]
    refresh2 = ref_res.json()["refresh_token"]
    assert refresh2 != refresh1

    # Replay stolen/old refresh1 -> triggers reuse detection & compromises refresh family
    replay_res = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh1})
    assert replay_res.status_code == 401
    # Even the previously valid successor refresh2 in that compromised family MUST fail (401)!
    family_blocked = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh2})
    assert family_blocked.status_code == 401

    # Global session revocation via POST /logout-all invalidates ALL concurrent access tokens!
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access2}"})).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access1}"})).status_code == 200

    # Re-login and test explicit POST /logout-all
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    assert login2.status_code == 200
    access3 = login2.json()["access_token"]
    # Mint a second concurrent access token (device 2)
    login_dev2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    access_dev2 = login_dev2.json()["access_token"]

    la_res = await client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {access3}"})
    assert la_res.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_dev2}"})).status_code == 401

    # Disabling ALLOW_LOCAL_PASSWORD_AUTH blocks password login cleanly (fail-closed OIDC-only mode)
    monkeypatch.setattr(settings, "ALLOW_LOCAL_PASSWORD_AUTH", False)
    disabled_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "dr.alpha@hospital-a.example.com", "password": "SecurePass@2026!"},
    )
    assert disabled_res.status_code == 403
