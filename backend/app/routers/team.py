from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Membership, User
from ..permissions import ROLE_LABELS, is_valid_role
from ..schemas import MemberOut, MemberUpdate
from ..services import audit

router = APIRouter(prefix="/team", tags=["team"])


def _member(membership: Membership, user: User, current_user_id: str) -> MemberOut:
    return MemberOut(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        role_label=ROLE_LABELS.get(membership.role, membership.role),
        status=membership.status,
        created_at=membership.created_at,
        is_you=user.id == current_user_id,
    )


@router.get("", response_model=List[MemberOut])
def list_members(
    ctx: CompanyContext = Depends(require_permission("users.read")),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.company_id == ctx.company.id)
        .order_by(Membership.created_at)
    ).all()
    return [_member(m, u, ctx.user.id) for m, u in rows]


@router.patch("/{membership_id}", response_model=MemberOut)
def update_member(
    membership_id: str,
    payload: MemberUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
):
    membership = db.get(Membership, membership_id)
    if membership is None or membership.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Team member not found")
    user = db.get(User, membership.user_id)
    if membership.user_id == ctx.user.id:
        raise HTTPException(status_code=400, detail="You cannot change your own role")
    if not is_valid_role(payload.role):
        raise HTTPException(status_code=400, detail="Invalid role")
    if membership.role == "owner" and payload.role != "owner":
        owner_count = db.scalar(
            select(func.count()).select_from(Membership).where(
                Membership.company_id == ctx.company.id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(status_code=400, detail="The company must keep at least one owner")
    old_role = membership.role
    membership.role = payload.role
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "team.role_changed",
        "user",
        user.id,
        {"from": old_role, "to": payload.role},
        client_ip(request),
    )
    db.commit()
    db.refresh(membership)
    return _member(membership, user, ctx.user.id)


@router.delete("/{membership_id}", status_code=204)
def remove_member(
    membership_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
):
    membership = db.get(Membership, membership_id)
    if membership is None or membership.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Team member not found")
    if membership.user_id == ctx.user.id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself")
    if membership.role == "owner":
        owner_count = db.scalar(
            select(func.count()).select_from(Membership).where(
                Membership.company_id == ctx.company.id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(status_code=400, detail="The company must keep at least one owner")
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "team.member_removed",
        "user",
        membership.user_id,
        {"role": membership.role},
        client_ip(request),
    )
    db.delete(membership)
    db.commit()
    return None
