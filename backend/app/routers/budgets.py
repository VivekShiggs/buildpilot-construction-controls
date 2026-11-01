from __future__ import annotations

from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Budget, BudgetItem, Project
from ..schemas import (
    BudgetDetailOut,
    BudgetIn,
    BudgetItemIn,
    BudgetItemUpdate,
    BudgetUpdate,
    PageOut,
)
from ..serializers import budget_detail_out, budget_out
from ..services import audit, finance
from ..services.csvutil import csv_response

router = APIRouter(prefix="/budgets", tags=["budgets"])


def _budget(db: Session, company_id: str, budget_id: str) -> Budget:
    budget = db.get(Budget, budget_id)
    if budget is None or budget.company_id != company_id:
        raise HTTPException(status_code=404, detail="Budget not found")
    return budget


def _project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _item_amount(quantity, rate) -> Decimal:
    return finance.quantize(Decimal(str(quantity)) * Decimal(str(rate)))


@router.get("", response_model=PageOut)
def list_budgets(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("budgets.read")),
    db: Session = Depends(get_db),
):
    query = select(Budget).where(Budget.company_id == ctx.company.id)
    if project_id:
        query = query.where(Budget.project_id == project_id)
    if status:
        query = query.where(Budget.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Budget.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[budget_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=BudgetDetailOut, status_code=201)
def create_budget(
    payload: BudgetIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    budget = Budget(
        company_id=ctx.company.id,
        created_by=ctx.user.id,
        **payload.model_dump(),
    )
    db.add(budget)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "budget.created",
        "budget",
        budget.id,
        {"name": budget.name, "project_id": budget.project_id},
        client_ip(request),
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.get("/{budget_id}", response_model=BudgetDetailOut)
def read_budget(
    budget_id: str,
    ctx: CompanyContext = Depends(require_permission("budgets.read")),
    db: Session = Depends(get_db),
):
    return budget_detail_out(db, _budget(db, ctx.company.id, budget_id))


@router.patch("/{budget_id}", response_model=BudgetDetailOut)
def update_budget(
    budget_id: str,
    payload: BudgetUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(budget, field, value)
    finance.recalc_budget(budget)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "budget.updated",
        "budget",
        budget.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.delete("/{budget_id}", status_code=204)
def delete_budget(
    budget_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    audit.record(
        db, ctx.company.id, ctx.user.id, "budget.deleted", "budget", budget.id, {"name": budget.name}, client_ip(request)
    )
    db.delete(budget)
    db.commit()
    return None


@router.post("/{budget_id}/items", response_model=BudgetDetailOut, status_code=201)
def add_item(
    budget_id: str,
    payload: BudgetItemIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    order = max((item.sort_order for item in budget.items), default=0) + 1
    item = BudgetItem(
        company_id=ctx.company.id,
        budget_id=budget.id,
        code=payload.code,
        description=payload.description,
        category=payload.category,
        unit=payload.unit,
        quantity=Decimal(str(payload.quantity)),
        rate=Decimal(str(payload.rate)),
        amount=_item_amount(payload.quantity, payload.rate),
        sort_order=order,
    )
    db.add(item)
    db.flush()
    db.refresh(budget)
    finance.recalc_budget(budget)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "budget.item_added",
        "budget",
        budget.id,
        {"item": item.description, "amount": str(item.amount)},
        client_ip(request),
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.patch("/{budget_id}/items/{item_id}", response_model=BudgetDetailOut)
def update_item(
    budget_id: str,
    item_id: str,
    payload: BudgetItemUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    item = db.get(BudgetItem, item_id)
    if item is None or item.budget_id != budget.id or item.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Budget item not found")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(item, field, value)
    item.amount = _item_amount(item.quantity, item.rate)
    db.flush()
    db.refresh(budget)
    finance.recalc_budget(budget)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "budget.item_updated",
        "budget",
        budget.id,
        {"item_id": item.id},
        client_ip(request),
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.delete("/{budget_id}/items/{item_id}", response_model=BudgetDetailOut)
def delete_item(
    budget_id: str,
    item_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    item = db.get(BudgetItem, item_id)
    if item is None or item.budget_id != budget.id or item.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Budget item not found")
    db.delete(item)
    db.flush()
    db.refresh(budget)
    finance.recalc_budget(budget)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "budget.item_deleted",
        "budget",
        budget.id,
        {"item_id": item_id},
        client_ip(request),
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.post("/{budget_id}/approve", response_model=BudgetDetailOut)
def approve_budget(
    budget_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("budgets.write")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    if not budget.items:
        raise HTTPException(status_code=400, detail="Add at least one BOQ item before approval")
    budget.status = "approved"
    audit.record(
        db, ctx.company.id, ctx.user.id, "budget.approved", "budget", budget.id, {}, client_ip(request)
    )
    db.commit()
    db.refresh(budget)
    return budget_detail_out(db, budget)


@router.get("/{budget_id}/export.csv")
def export_budget(
    budget_id: str,
    ctx: CompanyContext = Depends(require_permission("budgets.read")),
    db: Session = Depends(get_db),
):
    budget = _budget(db, ctx.company.id, budget_id)
    project = db.get(Project, budget.project_id)
    rows = [
        [
            item.code,
            item.description,
            item.category,
            item.unit,
            item.quantity,
            item.rate,
            item.amount,
        ]
        for item in sorted(budget.items, key=lambda i: (i.sort_order, i.created_at))
    ]
    rows.append(["", "Contingency", "", "", "", f"{budget.contingency_pct}%", budget.total_amount])
    return csv_response(
        f"BOQ-{project.code if project else 'project'}-{budget.version}.csv",
        ["Code", "Description", "Category", "Unit", "Quantity", "Rate", "Amount"],
        rows,
    )
