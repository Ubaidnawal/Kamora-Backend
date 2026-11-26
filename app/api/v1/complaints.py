from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_admin, token_from_request, decode_token, TOKEN_TYPE_ACCESS
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.connection import get_db
from app.models import User
from app.schemas.commerce import (
    ComplaintAdminOut,
    ComplaintAdminUpdateIn,
    ComplaintCreateIn,
    ComplaintSubmissionOut,
    ComplaintTrackOut,
)
from app.services import complaint_service

try:
    from app.core.security import verify_csrf_token as csrf_guard
except ImportError:

    async def csrf_guard() -> None:
        return None

router = APIRouter(prefix="/complaints", tags=["complaints"])
admin_router = APIRouter(prefix="/admin/complaints", tags=["admin-complaints"], dependencies=[Depends(get_current_admin)])

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_optional_user(request: Request, db: DbSession) -> User | None:
    token = token_from_request(request)
    if not token:
        return None
    try:
        payload = decode_token(token, TOKEN_TYPE_ACCESS)
        result = await db.execute(select(User).where(User.id == str(payload["sub"])))
        user = result.scalar_one_or_none()
        if user is None or not user.is_active:
            return None
        return user
    except HTTPException:
        return None


@router.post("", response_model=ComplaintSubmissionOut, status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    payload: ComplaintCreateIn,
    request: Request,
    db: DbSession,
) -> ComplaintSubmissionOut:
    user = await get_optional_user(request, db)
    complaint = await complaint_service.create_complaint(db, payload, user)
    return ComplaintSubmissionOut(
        tracking_id=complaint.tracking_id,
        status=complaint.status,
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
        message="Your complaint has been successfully registered. Our team will review your issue and prioritize urgent concerns. Use your Tracking ID to check the latest complaint status.",
    )


@router.get("/track/{tracking_id}", response_model=ComplaintTrackOut)
async def track_complaint(tracking_id: str, db: DbSession) -> ComplaintTrackOut:
    complaint = await complaint_service.get_complaint_by_tracking(db, tracking_id)
    if complaint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    return ComplaintTrackOut(
        tracking_id=complaint.tracking_id,
        subject=complaint.subject,
        category=complaint.category,
        priority=complaint.priority,
        status=complaint.status,
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
        resolved_at=complaint.resolved_at,
        timeline=[
            ComplaintHistoryOut(
                id=entry.id,
                previous_status=entry.previous_status,
                new_status=entry.new_status,
                message=entry.message,
                changed_by_role=entry.changed_by_role,
                created_at=entry.created_at,
            )
            for entry in complaint.history
        ],
    )


@admin_router.get("", response_model=list[ComplaintAdminOut])
async def list_admin_complaints(
    db: DbSession,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[ComplaintAdminOut]:
    from app.schemas.commerce import ComplaintStatus as SchemaComplaintStatus

    parsed_status = SchemaComplaintStatus(status) if status else None
    complaints, _ = await complaint_service.list_complaints(
        db, skip=skip, limit=limit, status=parsed_status, category=category, search=search
    )
    return [ComplaintAdminOut.model_validate(complaint) for complaint in complaints]


@admin_router.get("/{complaint_id}", response_model=ComplaintAdminOut)
async def get_admin_complaint(complaint_id: str, db: DbSession) -> ComplaintAdminOut:
    complaint = await complaint_service.get_complaint_by_id(db, complaint_id, admin=True)
    if complaint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    return ComplaintAdminOut.model_validate(complaint)


@admin_router.patch("/{complaint_id}", response_model=ComplaintAdminOut, dependencies=[Depends(csrf_guard)])
async def update_admin_complaint(
    complaint_id: str,
    payload: ComplaintAdminUpdateIn,
    request: Request,
    db: DbSession,
    admin: Annotated[User, Depends(get_current_admin)],
) -> ComplaintAdminOut:
    complaint = await complaint_service.update_complaint(db, complaint_id, payload, admin)
    if complaint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found")
    return ComplaintAdminOut.model_validate(complaint)
