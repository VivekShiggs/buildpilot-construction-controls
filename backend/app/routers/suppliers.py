from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Commitment, LPO, Supplier
from ..schemas import PageOut, SupplierIn, SupplierUpdate
from ..serializers import supplier_out
from ..services import audit

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


@router.get("", response_model=PageOut)
def list_suppliers(
    search: Optional[str] = None,
    category: Optional[str] = None,
    active: Optional[bool] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("suppliers.read")),
    db: Session = Depends(get_db),
):
    query = select(Supplier).where(Supplier.company_id == ctx.company.id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(
                Supplier.name.ilike(pattern),
                Supplier.contact_name.ilike(pattern),
                Supplier.email.ilike(pattern),
                Supplier.category.ilike(pattern),
            )
        )
    if category:
        query = query.where(Supplier.category == category)
    if active is not None:
        query = query.where(Supplier.is_active == active)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Supplier.name).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return PageOut(
        items=[supplier_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=dict, status_code=201)
def create_supplier(
    payload: SupplierIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("suppliers.write")),
    db: Session = Depends(get_db),
):
    data = payload.model_dump()
    data["email"] = str(data.get("email") or "")
    supplier = Supplier(company_id=ctx.company.id, **data)
    db.add(supplier)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "supplier.created",
        "supplier",
        supplier.id,
        {"name": supplier.name},
        client_ip(request),
    )
    db.commit()
    db.refresh(supplier)
    return supplier_out(db, supplier).model_dump()


@router.get("/{supplier_id}")
def read_supplier(
    supplier_id: str,
    ctx: CompanyContext = Depends(require_permission("suppliers.read")),
    db: Session = Depends(get_db),
):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Supplier not found")
    lpos = db.scalars(
        select(LPO)
        .where(LPO.company_id == ctx.company.id, LPO.supplier_id == supplier.id)
        .order_by(LPO.created_at.desc())
        .limit(20)
    ).all()
    return {
        "supplier": supplier_out(db, supplier).model_dump(),
        "recent_lpos": [
            {
                "id": lpo.id,
                "number": lpo.number,
                "title": lpo.title,
                "status": lpo.status,
                "total_amount": float(lpo.total_amount),
                "created_at": lpo.created_at,
            }
            for lpo in lpos
        ],
    }


@router.patch("/{supplier_id}", response_model=dict)
def update_supplier(
    supplier_id: str,
    payload: SupplierUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("suppliers.write")),
    db: Session = Depends(get_db),
):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Supplier not found")
    changes = payload.model_dump(exclude_unset=True)
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"])
    for field, value in changes.items():
        setattr(supplier, field, value)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "supplier.updated",
        "supplier",
        supplier.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(supplier)
    return supplier_out(db, supplier).model_dump()


@router.delete("/{supplier_id}", status_code=204)
def delete_supplier(
    supplier_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("suppliers.write")),
    db: Session = Depends(get_db),
):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Supplier not found")
    open_commitment = db.scalars(
        select(Commitment).where(
            Commitment.company_id == ctx.company.id,
            Commitment.supplier_id == supplier.id,
            Commitment.status.in_(["open", "partially_invoiced"]),
        )
    ).first()
    if open_commitment:
        raise HTTPException(
            status_code=409, detail="Supplier has open commitments. Close them before deleting."
        )
    lpo = db.scalars(
        select(LPO).where(LPO.company_id == ctx.company.id, LPO.supplier_id == supplier.id)
    ).first()
    if lpo:
        raise HTTPException(
            status_code=409, detail="Supplier has purchase orders. Archive the supplier instead."
        )
    audit.record(
        db, ctx.company.id, ctx.user.id, "supplier.deleted", "supplier", supplier.id, {"name": supplier.name}, client_ip(request)
    )
    db.delete(supplier)
    db.commit()
    return None


@router.get("/meta/categories")
def supplier_categories(
    ctx: CompanyContext = Depends(require_permission("suppliers.read")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Supplier.category)
        .where(Supplier.company_id == ctx.company.id)
        .distinct()
        .order_by(Supplier.category)
    ).all()
    defaults = ["Materials", "Concrete", "Steel", "MEP", "Equipment hire", "Subcontractors", "Logistics", "General"]
    return {"categories": sorted(set([*defaults, *[r for r in rows if r]]))}
