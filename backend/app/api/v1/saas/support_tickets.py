"""SaaS Support Tickets API."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.models.saas_models import SupportTicket

router = APIRouter(prefix="/support-tickets", tags=["SaaS Support Tickets"])


class TicketCreateRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=500)
    description: str = Field(..., min_length=5)
    category: Optional[str] = None
    priority: str = Field(default="NORMAL")


class TicketResolveRequest(BaseModel):
    resolution: str = Field(..., min_length=3)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_ticket(
    payload: TicketCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    ticket = SupportTicket(
        id=str(uuid.uuid4()),
        organization_id=current_user.organization_id,
        submitted_by=current_user.id,
        ticket_number=f"TKT-{uuid.uuid4().hex[:8].upper()}",
        subject=payload.subject,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status="OPEN",
    )
    db.add(ticket)
    await db.commit()
    return {"id": ticket.id, "ticket_number": ticket.ticket_number, "status": ticket.status}


@router.get("")
async def list_tickets(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(SupportTicket)
    if current_user.role != "PLATFORM_SUPER_ADMIN":
        stmt = stmt.where(SupportTicket.organization_id == current_user.organization_id)
    res = await db.execute(stmt.order_by(SupportTicket.created_at.desc()))
    return [
        {
            "id": t.id,
            "ticket_number": t.ticket_number,
            "subject": t.subject,
            "priority": t.priority,
            "status": t.status,
            "created_at": t.created_at,
        }
        for t in res.scalars().all()
    ]


@router.post("/{ticket_id}/resolve")
async def resolve_ticket(
    ticket_id: str,
    payload: TicketResolveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    res = await db.execute(select(SupportTicket).where(SupportTicket.id == ticket_id))
    ticket = res.scalars().first()
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if current_user.role != "PLATFORM_SUPER_ADMIN" and ticket.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied")
    ticket.status = "RESOLVED"
    ticket.resolution = payload.resolution
    ticket.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": ticket.id, "status": ticket.status, "resolved_at": ticket.resolved_at}
