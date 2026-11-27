from typing import Optional
from datetime import datetime, timezone
from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    email: str
    full_name: str
    role: str
    organization_id: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class LogoutResponse(BaseModel):
    success: bool = True
    message: str = "Session successfully terminated"
    timestamp: datetime = datetime.now(timezone.utc)


class OidcExchangeRequest(BaseModel):
    id_token: str


class LogoutAllResponse(BaseModel):
    success: bool = True
    message: str = "All active sessions revoked for user"
    revoked_after: datetime
