from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import CompanyContext, client_ip, get_context, get_current_user, require_permission
from ..models import Company, Invitation, Membership, User
from ..permissions import ROLE_LABELS, permissions_for
from ..schemas import (
    AuthOut,
    ChangePasswordIn,
    CompanyOut,
    CompanyUpdate,
    LoginIn,
    MeOut,
    MembershipOut,
    RegisterIn,
    UserOut,
)
from ..security import (
    create_access_token,
    hash_password,
    login_throttle,
    slugify,
    verify_password,
)
from ..services import audit
from ..services.defaults import create_default_workflows

router = APIRouter(tags=["auth"])

# A valid hash used to equalise timing when the account does not exist.
_DUMMY_HASH = hash_password("not-a-real-password-000")


def _memberships(db: Session, user: User):
    rows = db.execute(
        select(Membership, Company)
        .join(Company, Company.id == Membership.company_id)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Company.name)
    ).all()
    return [
        MembershipOut(
            id=m.id,
            company_id=m.company_id,
            role=m.role,
            status=m.status,
            company_name=c.name,
        )
        for m, c in rows
    ]


def _auth_response(db: Session, user: User, active_company_id: Optional[str] = None) -> AuthOut:
    memberships = _memberships(db, user)
    if active_company_id is None and memberships:
        active_company_id = memberships[0].company_id
    return AuthOut(
        access_token=create_access_token(user.id, user.token_version),
        expires_in=settings.access_token_minutes * 60,
        user=UserOut.model_validate(user),
        memberships=memberships,
        active_company_id=active_company_id,
    )


@router.post("/auth/register", response_model=AuthOut, status_code=201)
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Sign in or accept your invitation.",
        )

    base_slug = slugify(payload.company_slug or payload.company_name)
    slug = base_slug
    suffix = 2
    while db.scalars(select(Company).where(Company.slug == slug)).first():
        slug = f"{base_slug}-{suffix}"
        suffix += 1

    company = Company(
        name=payload.company_name.strip(),
        slug=slug,
        currency=payload.currency.upper(),
        country=payload.country.strip(),
        settings={"working_week": "mon-fri"},
    )
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
    )
    db.add_all([company, user])
    db.flush()
    membership = Membership(company_id=company.id, user_id=user.id, role="owner")
    db.add(membership)
    create_default_workflows(db, company.id)
    audit.record(
        db,
        company.id,
        user.id,
        "company.registered",
        "company",
        company.id,
        {"slug": company.slug},
        client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return _auth_response(db, user, company.id)


@router.post("/auth/login", response_model=AuthOut)
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    throttle_key = f"{email}:{client_ip(request)}"
    allowed, retry_after = login_throttle.check(throttle_key)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed attempts. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalars(select(User).where(User.email == email)).first()
    password_ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok or not user.is_active:
        login_throttle.fail(throttle_key)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    login_throttle.reset(throttle_key)
    from ..models import utcnow

    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)
    return _auth_response(db, user)


@router.get("/auth/me", response_model=MeOut)
def me(
    x_company_id: Optional[str] = Header(default=None, alias="X-Company-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memberships = _memberships(db, user)
    active_company = None
    role = None
    permissions = []
    candidates = [m for m in memberships if m.status == "active"]
    if x_company_id:
        chosen = next((m for m in memberships if m.company_id == x_company_id), None)
        if chosen is None:
            raise HTTPException(status_code=403, detail="You do not have access to this company")
    else:
        chosen = candidates[0] if len(candidates) == 1 else None
    if chosen:
        company = db.get(Company, chosen.company_id)
        if company:
            active_company = CompanyOut.model_validate(company)
            role = chosen.role
            permissions = sorted(permissions_for(chosen.role))
    return MeOut(
        user=UserOut.model_validate(user),
        memberships=memberships,
        active_company=active_company,
        role=role,
        role_label=ROLE_LABELS.get(role or "", None),
        permissions=permissions,
    )


@router.post("/auth/change-password", response_model=AuthOut)
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    memberships = db.scalars(
        select(Membership).where(Membership.user_id == user.id, Membership.status == "active")
    ).all()
    for membership in memberships:
        audit.record(
            db,
            membership.company_id,
            user.id,
            "auth.password_changed",
            "user",
            user.id,
            {},
            client_ip(request),
        )
    db.commit()
    db.refresh(user)
    return _auth_response(db, user)


@router.post("/auth/logout", status_code=204)
def logout(_: User = Depends(get_current_user)):
    # Stateless JWT: the client discards the token. Revoke all sessions by
    # changing the password, which rotates token_version.
    return None


@router.get("/company", response_model=CompanyOut)
def get_company(ctx: CompanyContext = Depends(require_permission("company.read"))):
    return ctx.company


@router.patch("/company", response_model=CompanyOut)
def update_company(
    payload: CompanyUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("company.manage")),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if "currency" in changes and changes["currency"]:
        changes["currency"] = changes["currency"].upper()
    for field, value in changes.items():
        setattr(ctx.company, field, value)
    audit.record(
        db, ctx.company.id, ctx.user.id, "company.updated", "company", ctx.company.id, changes, client_ip(request)
    )
    db.commit()
    db.refresh(ctx.company)
    return ctx.company
