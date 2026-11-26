from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Complaint, ComplaintPriority, ComplaintStatus, ComplaintStatusHistory, User
from app.schemas.commerce import (
    ComplaintAdminUpdateIn,
    ComplaintCreateIn,
    ComplaintPriority,
    ComplaintStatus as SchemaComplaintStatus,
)
from app.utils.ids import generate_complaint_tracking_id


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_public_message(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


async def create_complaint(
    db: AsyncSession,
    payload: ComplaintCreateIn,
    user: User | None = None,
) -> Complaint:
    for _ in range(10):
        tracking_id = generate_complaint_tracking_id()
        complaint = Complaint(
            tracking_id=tracking_id,
            user_id=str(user.id) if user is not None else None,
            full_name=payload.full_name.strip(),
            email=str(payload.email).strip().lower(),
            phone=payload.phone_number.strip() if payload.phone_number else None,
            subject=payload.subject.strip(),
            category=payload.category.value,
            description=payload.description.strip(),
            priority=ComplaintPriority(payload.priority.value),
            status=ComplaintStatus.submitted,
        )
        db.add(complaint)
        history = ComplaintStatusHistory(
            complaint=complaint,
            previous_status=None,
            new_status=ComplaintStatus.submitted,
            message="Complaint submitted by customer.",
            changed_by=str(user.id) if user is not None else None,
            changed_by_role="customer" if user is not None else "guest",
        )
        db.add(history)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            continue
        await db.commit()
        await db.refresh(complaint)
        loaded = await get_complaint_by_id(db, complaint.id, admin=False)
        if loaded is None:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Complaint could not be loaded")
        return loaded

    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to generate a unique tracking ID")


async def get_complaint_by_tracking(db: AsyncSession, tracking_id: str) -> Complaint | None:
    result = await db.scalars(
        select(Complaint)
        .where(Complaint.tracking_id == tracking_id.strip().upper())
        .options(selectinload(Complaint.history))
        .limit(1)
    )
    return result.unique().first()


async def get_complaint_by_id(db: AsyncSession, complaint_id: str, *, admin: bool = False) -> Complaint | None:
    options = [selectinload(Complaint.history)]
    if admin:
        options.append(selectinload(Complaint.user))
        options.append(selectinload(Complaint.assigned_admin))
    result = await db.scalars(select(Complaint).where(Complaint.id == complaint_id).options(*options).limit(1))
    return result.unique().first()


async def list_complaints(
    db: AsyncSession,
    *,
    skip: int = 0,
    limit: int = 50,
    status: SchemaComplaintStatus | None = None,
    category: str | None = None,
    search: str | None = None,
) -> tuple[list[Complaint], int]:
    filters = []
    if status is not None:
        filters.append(Complaint.status == status)
    if category:
        filters.append(Complaint.category == category.strip())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            (Complaint.tracking_id.ilike(pattern))
            | (Complaint.full_name.ilike(pattern))
            | (Complaint.email.ilike(pattern))
            | (Complaint.subject.ilike(pattern))
        )

    total = int(await db.scalar(select(func.count(Complaint.id)).where(*filters)) or 0)
    result = await db.scalars(
        select(Complaint)
        .where(*filters)
        .options(selectinload(Complaint.history), selectinload(Complaint.user), selectinload(Complaint.assigned_admin))
        .order_by(Complaint.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(result.unique()), total


async def update_complaint(
    db: AsyncSession,
    complaint_id: str,
    payload: ComplaintAdminUpdateIn,
    admin: User,
) -> Complaint | None:
    complaint = await get_complaint_by_id(db, complaint_id, admin=True)
    if complaint is None:
        return None

    changed = False
    if payload.status is not None and payload.status != complaint.status:
        previous = complaint.status
        complaint.status = payload.status
        if payload.status == ComplaintStatus.resolved:
            complaint.resolved_at = _utc_now()
        elif complaint.resolved_at is not None and payload.status != ComplaintStatus.closed:
            complaint.resolved_at = None
        history = ComplaintStatusHistory(
            complaint=complaint,
            previous_status=previous,
            new_status=payload.status,
            message=_safe_public_message(payload.message),
            changed_by=str(admin.id),
            changed_by_role="admin",
        )
        db.add(history)
        changed = True

    if payload.admin_note is not None and payload.admin_note.strip():
        note = payload.admin_note.strip()
        stamped = f"[{_utc_now().strftime('%Y-%m-%d %H:%M UTC')}] {admin.full_name}: {note}"
        complaint.admin_notes = f"{complaint.admin_notes}\n\n{stamped}" if complaint.admin_notes else stamped
        changed = True

    if payload.assigned_admin_id is not None:
        if payload.assigned_admin_id == "":
            complaint.assigned_admin_id = None
            changed = True
        else:
            assigned = await db.scalar(select(User).where(User.id == payload.assigned_admin_id).limit(1))
            if assigned is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned admin not found")
            complaint.assigned_admin_id = payload.assigned_admin_id
            changed = True

    if not changed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No complaint changes were provided")

    await db.commit()
    await db.refresh(complaint)
    loaded = await get_complaint_by_id(db, complaint.id, admin=True)
    return loaded


async def add_admin_note(db: AsyncSession, complaint_id: str, note: str, admin: User) -> Complaint | None:
    complaint = await get_complaint_by_id(db, complaint_id, admin=True)
    if complaint is None:
        return None
    stamped = f"[{_utc_now().strftime('%Y-%m-%d %H:%M UTC')}] {admin.full_name}: {note.strip()}"
    complaint.admin_notes = f"{complaint.admin_notes}\n\n{stamped}" if complaint.admin_notes else stamped
    await db.commit()
    await db.refresh(complaint)
    return await get_complaint_by_id(db, complaint.id, admin=True)