from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Company, Invitation, Membership, User
from ..schemas import (
    AcceptInvitationIn,
    AuthOut,
    InvitationOut,
    InvitationPreview,
    InviteIn,
)
from ..security import hash_invitation_token, hash_password, new_invitation_token, verify_password
from ..services import audit
from .auth import _auth_response

router = APIRouter(tags=["invitations"])


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _status(invitation: Invitation) -> str:
    if invitation.accepted_at:
        return "accepted"
    if invitation.revoked_at:
        return "revoked"
    if _aware(invitation.expires_at) <= datetime.now(timezone.utc):
        return "expired"
    return "pending"


def _find_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalars(
        select(Invitation).where(Invitation.token_hash == hash_invitation_token(token))
    ).first()
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    return invitation


@router.post("/invitations", response_model=InvitationOut, status_code=201)
def create_invitation(
    payload: InviteIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if payload.role == "owner" and ctx.role != "owner":
        raise HTTPException(status_code=403, detail="Only an owner can invite another owner")

    existing_user = db.scalars(select(User).where(User.email == email)).first()
    if existing_user:
        membership = db.scalars(
            select(Membership).where(
                Membership.company_id == ctx.company.id,
                Membership.user_id == existing_user.id,
                Membership.status == "active",
            )
        ).first()
        if membership:
            raise HTTPException(status_code=409, detail="This person is already on your team")

    pending = db.scalars(
        select(Invitation).where(
            Invitation.company_id == ctx.company.id,
            Invitation.email == email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ).all()
    for old in pending:
        if _status(old) == "pending":
            old.revoked_at = datetime.now(timezone.utc)

    raw, token_hash = new_invitation_token()
    invitation = Invitation(
        company_id=ctx.company.id,
        email=email,
        role=payload.role,
        token_hash=token_hash,
        invited_by=ctx.user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.invitation_expire_days),
    )
    db.add(invitation)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "invitation.created",
        "invitation",
        invitation.id,
        {"email": email, "role": payload.role},
        client_ip(request),
    )
    db.commit()
    db.refresh(invitation)
    return InvitationOut(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        status=_status(invitation),
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
        invite_token=raw,
        invited_by_name=ctx.user.full_name,
    )


@router.get("/invitations", response_model=List[InvitationOut])
def list_invitations(
    ctx: CompanyContext = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Invitation)
        .where(Invitation.company_id == ctx.company.id)
        .order_by(Invitation.created_at.desc())
    ).all()
    return [
        InvitationOut(
            id=row.id,
            email=row.email,
            role=row.role,
            status=_status(row),
            expires_at=row.expires_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation(
    invitation_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
):
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if _status(invitation) != "pending":
        raise HTTPException(status_code=409, detail="Only pending invitations can be revoked")
    invitation.revoked_at = datetime.now(timezone.utc)
    audit.record(
        db, ctx.company.id, ctx.user.id, "invitation.revoked", "invitation", invitation.id, {}, client_ip(request)
    )
    db.commit()
    db.refresh(invitation)
    return InvitationOut(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        status=_status(invitation),
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
    )


@router.get("/invitations/preview", response_model=InvitationPreview)
def preview_invitation(token: str = Query(min_length=20), db: Session = Depends(get_db)):
    invitation = _find_invitation(db, token)
    company = db.get(Company, invitation.company_id)
    status = _status(invitation)
    return InvitationPreview(
        company_name=company.name if company else "",
        email=invitation.email,
        role=invitation.role,
        valid=status == "pending",
        reason=None if status == "pending" else f"Invitation is {status}",
    )


@router.post("/invitations/accept", response_model=AuthOut)
def accept_invitation(
    payload: AcceptInvitationIn,
    request: Request,
    db: Session = Depends(get_db),
):
    invitation = _find_invitation(db, payload.token)
    status = _status(invitation)
    if status != "pending":
        raise HTTPException(status_code=400, detail=f"Invitation is {status}")

    email = invitation.email.lower()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user:
        if not payload.password or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=400,
                detail="An account already exists for this email. Enter your existing password to join.",
            )
        if not user.is_active:
            raise HTTPException(status_code=403, detail="Account is not active")
    else:
        if not payload.full_name or not payload.password:
            raise HTTPException(status_code=400, detail="Full name and password are required")
        user = User(
            email=email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        db.flush()

    membership = db.scalars(
        select(Membership).where(
            Membership.company_id == invitation.company_id, Membership.user_id == user.id
        )
    ).first()
    if membership:
        if membership.status == "active":
            raise HTTPException(status_code=409, detail="You are already a member of this company")
        membership.status = "active"
        membership.role = invitation.role
    else:
        db.add(
            Membership(
                company_id=invitation.company_id,
                user_id=user.id,
                role=invitation.role,
            )
        )
    invitation.accepted_at = datetime.now(timezone.utc)
    audit.record(
        db,
        invitation.company_id,
        user.id,
        "invitation.accepted",
        "invitation",
        invitation.id,
        {"email": email, "role": invitation.role},
        client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return _auth_response(db, user, invitation.company_id)
