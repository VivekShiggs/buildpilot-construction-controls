from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import Company, Membership, User
from .permissions import ROLE_LABELS, permissions_for
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class CompanyContext:
    user: User
    company: Company
    membership: Membership
    role: str

    @property
    def permissions(self):
        return permissions_for(self.role)

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is not active")
    if int(payload.get("ver", 0)) != int(user.token_version):
        raise HTTPException(status_code=401, detail="Session has been revoked")
    return user


def get_context(
    request: Request,
    x_company_id: Optional[str] = Header(default=None, alias="X-Company-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyContext:
    query = select(Membership).where(
        Membership.user_id == user.id, Membership.status == "active"
    )
    memberships = db.scalars(query).all()
    membership = None
    if x_company_id:
        membership = next(
            (m for m in memberships if m.company_id == x_company_id), None
        )
        if membership is None:
            raise HTTPException(status_code=403, detail="You do not have access to this company")
    elif len(memberships) == 1:
        membership = memberships[0]
    elif len(memberships) > 1:
        raise HTTPException(status_code=400, detail="X-Company-Id header is required")
    else:
        raise HTTPException(status_code=403, detail="No active company membership")

    company = db.get(Company, membership.company_id)
    if company is None or not company.is_active:
        raise HTTPException(status_code=403, detail="Company is not active")
    return CompanyContext(user=user, company=company, membership=membership, role=membership.role)


def require_permission(permission: str):
    def dependency(ctx: CompanyContext = Depends(get_context)) -> CompanyContext:
        if permission not in ctx.permissions:
            raise HTTPException(
                status_code=403,
                detail=f"Your role ({ctx.role_label}) cannot perform this action",
            )
        return ctx

    return dependency


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]
