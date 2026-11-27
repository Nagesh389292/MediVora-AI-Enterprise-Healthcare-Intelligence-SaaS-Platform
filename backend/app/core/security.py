import os
import uuid
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Union, Optional, Tuple
from app.core.config import settings

# Attempt Argon2, fallback to hashlib PBKDF2-HMAC-SHA256
_ph: Any = None
try:
    from argon2 import PasswordHasher
    _ph = PasswordHasher()
    _HAS_ARGON2 = True
except ImportError:
    _ph = None
    _HAS_ARGON2 = False


def hash_password(password: str) -> str:
    """Hash password using Argon2id or secure PBKDF2 fallback."""
    if _HAS_ARGON2 and _ph:
        return _ph.hash(password)
    
    # Secure PBKDF2-SHA256 fallback
    salt = os.urandom(16).hex()
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return f"pbkdf2:sha256:100000${salt}${key.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against stored hash."""
    if _HAS_ARGON2 and _ph and not hashed_password.startswith("pbkdf2:"):
        try:
            return _ph.verify(hashed_password, plain_password)
        except Exception:
            return False

    if hashed_password.startswith("pbkdf2:"):
        try:
            parts = hashed_password.split("$")
            salt = parts[1]
            stored_key = parts[2]
            computed = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 100000)
            return hmac.compare_digest(computed.hex(), stored_key)
        except Exception:
            return False

    return False


# JWT Token handling with PyJWT (primary) or jose fallback
jwt: Any = None
try:
    import jwt as _pyjwt
    jwt = _pyjwt
    _HAS_JOSE = True
except ImportError:
    try:
        from jose import jwt as _jose_jwt
        jwt = _jose_jwt
        _HAS_JOSE = True
    except ImportError:
        _HAS_JOSE = False


def create_access_token(
    subject: Union[str, Any],
    expires_delta: Optional[timedelta] = None,
    jti: Optional[str] = None
) -> Tuple[str, str]:
    """Create signed JWT access token, returning (token, jti)."""
    token_jti = jti or str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {
        "exp": int(expire.timestamp()),
        "iat": int(now.timestamp()),
        "issued_at_ts": now.timestamp(),
        "sub": str(subject),
        "type": "access",
        "jti": token_jti
    }
    
    if _HAS_JOSE:
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    else:
        import base64
        import json
        header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
        body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        sig = hmac.new(settings.SECRET_KEY.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        token = f"{header}.{body}.{sig_b64}"
        
    return token, token_jti


def create_refresh_token(
    subject: Union[str, Any],
    expires_delta: Optional[timedelta] = None,
    jti: Optional[str] = None,
    family_id: Optional[str] = None,
) -> Tuple[str, str]:
    """Create signed JWT refresh token, returning (token, jti)."""
    token_jti = jti or str(uuid.uuid4())
    token_fid = family_id or str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    payload = {
        "exp": int(expire.timestamp()),
        "iat": int(now.timestamp()),
        "issued_at_ts": now.timestamp(),
        "sub": str(subject),
        "type": "refresh",
        "jti": token_jti,
        "fid": token_fid,
    }
    
    if _HAS_JOSE:
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    else:
        import base64
        import json
        header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
        body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        sig = hmac.new(settings.SECRET_KEY.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        token = f"{header}.{body}.{sig_b64}"
        
    return token, token_jti


def decode_token(token: str) -> Optional[dict]:
    """Decode and validate JWT token with strict algorithm enforcement."""
    try:
        if _HAS_JOSE:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != settings.ALGORITHM:
                return None
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            if not payload.get("sub") or not payload.get("exp"):
                return None
            return payload

        import base64
        import json
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, body, sig_b64 = parts
        header_padded = header_b64 + "=" * ((4 - len(header_b64) % 4) % 4)
        header_data = json.loads(base64.urlsafe_b64decode(header_padded).decode())
        if header_data.get("alg") != settings.ALGORITHM:
            return None
        sig = hmac.new(settings.SECRET_KEY.encode(), f"{header_b64}.{body}".encode(), hashlib.sha256).digest()
        computed_sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        if not hmac.compare_digest(sig_b64, computed_sig_b64):
            return None

        body += "=" * ((4 - len(body) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(body).decode())
        exp = payload.get("exp")
        if not payload.get("sub") or not exp or datetime.now(timezone.utc).timestamp() > exp:
            return None
        return payload
    except Exception:
        return None
