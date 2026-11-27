from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, EmailStr, ConfigDict
from enum import Enum


class UserRole(str, Enum):
    DOCTOR = "DOCTOR"
    PATIENT = "PATIENT"
    LAB_TECH = "LAB_TECH"
    ADMIN = "ADMIN"
    NURSE = "NURSE"
    CAREGIVER = "CAREGIVER"


class UserBase(BaseModel):
    email: EmailStr
    full_name: str
    role: UserRole = UserRole.DOCTOR
    is_active: bool = True


class UserCreate(UserBase):
    password: str
    organization_id: Optional[str] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None


class UserResponse(UserBase):
    id: str
    organization_id: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaginatedUsersResponse(BaseModel):
    total: int
    items: List[UserResponse]
    page: int
    page_size: int
