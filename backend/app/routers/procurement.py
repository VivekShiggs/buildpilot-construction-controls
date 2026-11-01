from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import (
    ApprovalRequest,
    Commitment,
    LPO,
    LPOItem,
    Project,
    PurchaseRequest,
    PurchaseRequestItem,
    Supplier,
)
from ..schemas import LPOIn, LPOUpdate, PageOut, PurchaseRequestIn, PurchaseRequestUpdate
from ..serializers import lpo_out, purchase_request_out
from ..services import approvals, audit, finance
from ..services.numbering import next_number

router = APIRouter(prefix="/procurement", tags=["procurement"])


def _project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _supplier(db: Session, company_id: str, supplier_id: str) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.company_id != company_id:
        raise HTTPException(status_code=404, detail="Supplier not found")
    return supplier


def _pr(db: Session, company_id: str, pr_id: str) -> PurchaseRequest:
    pr = db.get(PurchaseRequest, pr_id)
    if pr is None or pr.company_id != company_id:
        raise HTTPException(status_code=404, detail="Purchase request not found")
    return pr


def _lpo(db: Session, company_id: str, lpo_id: str) -> LPO:
    lpo = db.get(LPO, lpo_id)
    if lpo is None or lpo.company_id != company_id:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return lpo


def _cancel_pending(db: Session, company_id: str, entity_type: str, entity_id: str) -> None:
    request = db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.company_id == company_id,
            ApprovalRequest.entity_type == entity_type,
            ApprovalRequest.entity_id == entity_id,
            ApprovalRequest.status == "pending",
        )
    ).first()
    if request:
        request.status = "cancelled"
        request.completed_at = datetime.now(timezone.utc)


def _set_pr_items(db: Session, company_id: str, pr: PurchaseRequest, items) -> None:
    pr.items.clear()
    db.flush()
    for index, item in enumerate(items, start=1):
        quantity = Decimal(str(item.quantity))
        rate = Decimal(str(item.estimated_unit_price))
        db.add(
            PurchaseRequestItem(
                company_id=company_id,
                purchase_request_id=pr.id,
                description=item.description,
                unit=item.unit,
                quantity=quantity,
                estimated_unit_price=rate,
                amount=finance.quantize(quantity * rate),
                sort_order=index,
            )
        )


def _set_lpo_items(db: Session, company_id: str, lpo: LPO, items) -> None:
    lpo.items.clear()
    db.flush()
    for index, item in enumerate(items, start=1):
        quantity = Decimal(str(item.quantity))
        price = Decimal(str(item.unit_price))
        db.add(
            LPOItem(
                company_id=company_id,
                lpo_id=lpo.id,
                description=item.description,
                unit=item.unit,
                quantity=quantity,
                unit_price=price,
                amount=finance.quantize(quantity * price),
                sort_order=index,
            )
        )
    db.flush()
    db.refresh(lpo)
    subtotal = sum((Decimal(i.amount) for i in lpo.items), Decimal("0"))
    tax = subtotal * Decimal(str(lpo.tax_rate or 0)) / Decimal("100")
    lpo.subtotal = finance.quantize(subtotal)
    lpo.tax_amount = finance.quantize(tax)
    lpo.total_amount = finance.quantize(subtotal + tax)


# --------------------------------------------------------------------------- #
# Purchase requests
# --------------------------------------------------------------------------- #
@router.get("/purchase-requests", response_model=PageOut)
def list_purchase_requests(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("procurement.read")),
    db: Session = Depends(get_db),
):
    query = select(PurchaseRequest).where(PurchaseRequest.company_id == ctx.company.id)
    if project_id:
        query = query.where(PurchaseRequest.project_id == project_id)
    if status:
        query = query.where(PurchaseRequest.status == status)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(PurchaseRequest.title.ilike(pattern), PurchaseRequest.number.ilike(pattern))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(PurchaseRequest.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[purchase_request_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/purchase-requests", response_model=dict, status_code=201)
def create_purchase_request(
    payload: PurchaseRequestIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    pr = PurchaseRequest(
        company_id=ctx.company.id,
        project_id=payload.project_id,
        number=next_number(db, PurchaseRequest, ctx.company.id, "PR"),
        title=payload.title,
        justification=payload.justification,
        required_by=payload.required_by,
        status="draft",
        requested_by=ctx.user.id,
    )
    db.add(pr)
    db.flush()
    _set_pr_items(db, ctx.company.id, pr, payload.items)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "purchase_request.created",
        "purchase_request",
        pr.id,
        {"number": pr.number, "title": pr.title},
        client_ip(request),
    )
    db.commit()
    db.refresh(pr)
    return purchase_request_out(db, pr).model_dump()


@router.get("/purchase-requests/{pr_id}")
def read_purchase_request(
    pr_id: str,
    ctx: CompanyContext = Depends(require_permission("procurement.read")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    return purchase_request_out(db, pr).model_dump()


@router.patch("/purchase-requests/{pr_id}", response_model=dict)
def update_purchase_request(
    pr_id: str,
    payload: PurchaseRequestUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    if pr.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected requests can be edited")
    changes = payload.model_dump(exclude_unset=True)
    items = changes.pop("items", None)
    for field, value in changes.items():
        setattr(pr, field, value)
    if items is not None:
        _set_pr_items(db, ctx.company.id, pr, payload.items)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "purchase_request.updated",
        "purchase_request",
        pr.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(pr)
    return purchase_request_out(db, pr).model_dump()


@router.delete("/purchase-requests/{pr_id}", status_code=204)
def delete_purchase_request(
    pr_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    if pr.status in ("approved", "converted"):
        raise HTTPException(status_code=409, detail="Approved requests cannot be deleted")
    _cancel_pending(db, ctx.company.id, "purchase_request", pr.id)
    audit.record(
        db, ctx.company.id, ctx.user.id, "purchase_request.deleted", "purchase_request", pr.id, {"number": pr.number}, client_ip(request)
    )
    db.delete(pr)
    db.commit()
    return None


@router.post("/purchase-requests/{pr_id}/submit", response_model=dict)
def submit_purchase_request(
    pr_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    if pr.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected requests can be submitted")
    if not pr.items:
        raise HTTPException(status_code=400, detail="Add at least one item before submitting")
    pr.status = "submitted"
    total = sum(Decimal(item.amount) for item in pr.items)
    approvals.submit_for_approval(
        db,
        company_id=ctx.company.id,
        user_id=ctx.user.id,
        entity_type="purchase_request",
        entity_id=pr.id,
        project_id=pr.project_id,
        amount=total,
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(pr)
    return purchase_request_out(db, pr).model_dump()


@router.post("/purchase-requests/{pr_id}/cancel", response_model=dict)
def cancel_purchase_request(
    pr_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    if pr.status in ("converted", "cancelled"):
        raise HTTPException(status_code=409, detail="Request cannot be cancelled")
    _cancel_pending(db, ctx.company.id, "purchase_request", pr.id)
    pr.status = "cancelled"
    audit.record(
        db, ctx.company.id, ctx.user.id, "purchase_request.cancelled", "purchase_request", pr.id, {}, client_ip(request)
    )
    db.commit()
    db.refresh(pr)
    return purchase_request_out(db, pr).model_dump()


@router.post("/purchase-requests/{pr_id}/convert", response_model=dict, status_code=201)
def convert_purchase_request(
    pr_id: str,
    supplier_id: str,
    request: Request,
    tax_rate: float = 0,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    pr = _pr(db, ctx.company.id, pr_id)
    if pr.status != "approved":
        raise HTTPException(status_code=409, detail="Only approved requests can be converted to an LPO")
    _supplier(db, ctx.company.id, supplier_id)
    lpo = LPO(
        company_id=ctx.company.id,
        project_id=pr.project_id,
        supplier_id=supplier_id,
        purchase_request_id=pr.id,
        number=next_number(db, LPO, ctx.company.id, "LPO"),
        title=pr.title,
        notes=pr.justification,
        delivery_date=pr.required_by,
        status="draft",
        tax_rate=max(0.0, min(float(tax_rate), 100.0)),
        created_by=ctx.user.id,
    )
    db.add(lpo)
    db.flush()
    from ..schemas import LPOItemIn

    _set_lpo_items(
        db,
        ctx.company.id,
        lpo,
        [
            LPOItemIn(
                description=item.description,
                unit=item.unit,
                quantity=float(item.quantity),
                unit_price=float(item.estimated_unit_price),
            )
            for item in pr.items
        ],
    )
    pr.status = "converted"
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "purchase_request.converted",
        "purchase_request",
        pr.id,
        {"lpo_id": lpo.id, "number": lpo.number},
        client_ip(request),
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()


# --------------------------------------------------------------------------- #
# LPOs
# --------------------------------------------------------------------------- #
@router.get("/lpos", response_model=PageOut)
def list_lpos(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    supplier_id: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("procurement.read")),
    db: Session = Depends(get_db),
):
    query = select(LPO).where(LPO.company_id == ctx.company.id)
    if project_id:
        query = query.where(LPO.project_id == project_id)
    if status:
        query = query.where(LPO.status == status)
    if supplier_id:
        query = query.where(LPO.supplier_id == supplier_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(LPO.title.ilike(pattern), LPO.number.ilike(pattern)))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(LPO.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return PageOut(
        items=[lpo_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/lpos", response_model=dict, status_code=201)
def create_lpo(
    payload: LPOIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    _supplier(db, ctx.company.id, payload.supplier_id)
    if payload.purchase_request_id:
        pr = _pr(db, ctx.company.id, payload.purchase_request_id)
        if pr.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="Purchase request belongs to another project")
    lpo = LPO(
        company_id=ctx.company.id,
        project_id=payload.project_id,
        supplier_id=payload.supplier_id,
        purchase_request_id=payload.purchase_request_id,
        number=next_number(db, LPO, ctx.company.id, "LPO"),
        title=payload.title,
        notes=payload.notes,
        delivery_date=payload.delivery_date,
        tax_rate=payload.tax_rate,
        status="draft",
        created_by=ctx.user.id,
    )
    db.add(lpo)
    db.flush()
    _set_lpo_items(db, ctx.company.id, lpo, payload.items)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "lpo.created",
        "lpo",
        lpo.id,
        {"number": lpo.number, "total": str(lpo.total_amount)},
        client_ip(request),
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()


@router.get("/lpos/{lpo_id}")
def read_lpo(
    lpo_id: str,
    ctx: CompanyContext = Depends(require_permission("procurement.read")),
    db: Session = Depends(get_db),
):
    return lpo_out(db, _lpo(db, ctx.company.id, lpo_id)).model_dump()


@router.patch("/lpos/{lpo_id}", response_model=dict)
def update_lpo(
    lpo_id: str,
    payload: LPOUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    lpo = _lpo(db, ctx.company.id, lpo_id)
    if lpo.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected LPOs can be edited")
    changes = payload.model_dump(exclude_unset=True)
    items = changes.pop("items", None)
    if "supplier_id" in changes:
        _supplier(db, ctx.company.id, changes["supplier_id"])
    for field, value in changes.items():
        setattr(lpo, field, value)
    if items is not None:
        _set_lpo_items(db, ctx.company.id, lpo, payload.items)
    else:
        db.flush()
        db.refresh(lpo)
        subtotal = sum((Decimal(i.amount) for i in lpo.items), Decimal("0"))
        lpo.subtotal = finance.quantize(subtotal)
        lpo.tax_amount = finance.quantize(
            subtotal * Decimal(str(lpo.tax_rate or 0)) / Decimal("100")
        )
        lpo.total_amount = finance.quantize(subtotal + lpo.tax_amount)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "lpo.updated",
        "lpo",
        lpo.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()


@router.delete("/lpos/{lpo_id}", status_code=204)
def delete_lpo(
    lpo_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    lpo = _lpo(db, ctx.company.id, lpo_id)
    if lpo.status in ("approved", "issued"):
        raise HTTPException(status_code=409, detail="Approved purchase orders cannot be deleted")
    _cancel_pending(db, ctx.company.id, "lpo", lpo.id)
    audit.record(
        db, ctx.company.id, ctx.user.id, "lpo.deleted", "lpo", lpo.id, {"number": lpo.number}, client_ip(request)
    )
    db.delete(lpo)
    db.commit()
    return None


@router.post("/lpos/{lpo_id}/submit", response_model=dict)
def submit_lpo(
    lpo_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    lpo = _lpo(db, ctx.company.id, lpo_id)
    if lpo.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected LPOs can be submitted")
    if not lpo.items:
        raise HTTPException(status_code=400, detail="Add at least one item before submitting")
    lpo.status = "submitted"
    approvals.submit_for_approval(
        db,
        company_id=ctx.company.id,
        user_id=ctx.user.id,
        entity_type="lpo",
        entity_id=lpo.id,
        project_id=lpo.project_id,
        amount=lpo.total_amount,
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()


@router.post("/lpos/{lpo_id}/issue", response_model=dict)
def issue_lpo(
    lpo_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    lpo = _lpo(db, ctx.company.id, lpo_id)
    if lpo.status != "approved":
        raise HTTPException(status_code=409, detail="Only approved LPOs can be issued")
    lpo.status = "issued"
    lpo.issued_at = datetime.now(timezone.utc)
    commitment = db.scalars(select(Commitment).where(Commitment.lpo_id == lpo.id)).first()
    if commitment is None:
        db.add(
            Commitment(
                company_id=ctx.company.id,
                project_id=lpo.project_id,
                supplier_id=lpo.supplier_id,
                lpo_id=lpo.id,
                description=f"{lpo.number} — {lpo.title}"[:400],
                amount=lpo.total_amount,
                committed_date=lpo.delivery_date or datetime.now(timezone.utc).date(),
                status="open",
            )
        )
    else:
        commitment.amount = lpo.total_amount
    audit.record(
        db, ctx.company.id, ctx.user.id, "lpo.issued", "lpo", lpo.id, {"number": lpo.number}, client_ip(request)
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()


@router.post("/lpos/{lpo_id}/cancel", response_model=dict)
def cancel_lpo(
    lpo_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("procurement.write")),
    db: Session = Depends(get_db),
):
    lpo = _lpo(db, ctx.company.id, lpo_id)
    if lpo.status in ("issued", "closed", "cancelled"):
        raise HTTPException(status_code=409, detail="Issued LPOs cannot be cancelled")
    _cancel_pending(db, ctx.company.id, "lpo", lpo.id)
    lpo.status = "cancelled"
    commitment = db.scalars(select(Commitment).where(Commitment.lpo_id == lpo.id)).first()
    if commitment:
        commitment.status = "cancelled"
    audit.record(
        db, ctx.company.id, ctx.user.id, "lpo.cancelled", "lpo", lpo.id, {}, client_ip(request)
    )
    db.commit()
    db.refresh(lpo)
    return lpo_out(db, lpo).model_dump()
