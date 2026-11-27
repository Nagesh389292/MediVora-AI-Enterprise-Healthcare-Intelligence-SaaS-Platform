from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from app.core.database import get_db
from app.core.security import hash_password
from app.models.all_models import User, AuditLog
from app.schemas.user import UserCreate, UserUpdate, UserResponse, PaginatedUsersResponse
from app.api.deps import get_current_user, require_roles

router = APIRouter(prefix="/users", tags=["User Management"])


@router.get("", response_model=PaginatedUsersResponse)
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    role: Optional[str] = None,
    search: Optional[str] = None,
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """List users within the administrator's organization (Admin only)."""
    query = select(User).where(User.organization_id == current_user.organization_id)
    count_query = select(func.count(User.id)).where(User.organization_id == current_user.organization_id)

    if role:
        query = query.where(User.role == role.upper())
        count_query = count_query.where(User.role == role.upper())

    if search:
        term = f"%{search}%"
        query = query.where(User.full_name.ilike(term) | User.email.ilike(term))
        count_query = count_query.where(User.full_name.ilike(term) | User.email.ilike(term))

    total = (await db.execute(count_query)).scalar() or 0
    query = query.offset((page - 1) * page_size).limit(page_size)
    users = (await db.execute(query)).scalars().all()

    return PaginatedUsersResponse(
        total=total,
        items=list(users),
        page=page,
        page_size=page_size
    )


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    req: UserCreate,
    current_user: User = Depends(require_roles(["ADMIN"])),
    db: AsyncSession = Depends(get_db)
):
    """Provision a new user within the administrator's organization (Admin only)."""
    # Check if email is already taken
    existing = (await db.execute(select(User).where(User.email == req.email))).scalars().first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{req.email}' already exists"
        )

    new_user = User(
        organization_id=current_user.organization_id,
        email=req.email,
        hashed_password=hash_password(req.password),
        full_name=req.full_name,
        role=req.role.value if hasattr(req.role, "value") else str(req.role),
        is_active=req.is_active
    )
    db.add(new_user)
    await db.flush()

    audit = AuditLog(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="CREATE_USER",
        resource_type="USER",
        resource_id=new_user.id,
        details={"email": new_user.email, "role": new_user.role}
    )
    db.add(audit)
    await db.commit()

    return new_user


@router.get("/{user_id}", response_model=UserResponse)
async def get_user_by_id(
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve user details (Self or Admin within same organization)."""
    if current_user.id != user_id and current_user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied: Access limited to self or administrator"
        )

    res = await db.execute(
        select(User).where(
            User.id == user_id,
            User.organization_id == current_user.organization_id
        )
    )
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user

