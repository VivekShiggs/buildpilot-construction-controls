from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import BudgetItem, Commitment, Expense, Project, Supplier
from ..schemas import (
    CommitmentIn,
    CommitmentUpdate,
    ExpenseIn,
    ExpenseUpdate,
    PageOut,
)
from ..serializers import commitment_out, expense_out
from ..services import approvals, audit, finance

router = APIRouter(prefix="/finance", tags=["finance"])


def _project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _expense(db: Session, company_id: str, expense_id: str) -> Expense:
    expense = db.get(Expense, expense_id)
    if expense is None or expense.company_id != company_id:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


def _validate_links(
    db: Session,
    company_id: str,
    project_id: str,
    supplier_id: Optional[str],
    budget_item_id: Optional[str],
) -> None:
    if supplier_id:
        supplier = db.get(Supplier, supplier_id)
        if supplier is None or supplier.company_id != company_id:
            raise HTTPException(status_code=400, detail="Supplier not found")
    if budget_item_id:
        item = db.get(BudgetItem, budget_item_id)
        if item is None or item.company_id != company_id:
            raise HTTPException(status_code=400, detail="Budget item not found")
        from ..models import Budget

        budget = db.get(Budget, item.budget_id)
        if budget is None or budget.project_id != project_id:
            raise HTTPException(status_code=400, detail="Budget item belongs to another project")


@router.get("/expenses", response_model=PageOut)
def list_expenses(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("finance.read")),
    db: Session = Depends(get_db),
):
    query = select(Expense).where(Expense.company_id == ctx.company.id)
    if project_id:
        query = query.where(Expense.project_id == project_id)
    if status:
        query = query.where(Expense.status == status)
    if category:
        query = query.where(Expense.category == category)
    if search:
        query = query.where(
            or_(Expense.description.ilike(f"%{search}%"), Expense.reference.ilike(f"%{search}%"))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Expense.expense_date.desc(), Expense.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[expense_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/expenses", response_model=dict, status_code=201)
def create_expense(
    payload: ExpenseIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    _validate_links(db, ctx.company.id, payload.project_id, payload.supplier_id, payload.budget_item_id)
    expense = Expense(
        company_id=ctx.company.id,
        created_by=ctx.user.id,
        status="draft",
        **payload.model_dump(),
    )
    db.add(expense)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "expense.created",
        "expense",
        expense.id,
        {"description": expense.description, "amount": str(expense.amount)},
        client_ip(request),
    )
    db.commit()
    db.refresh(expense)
    return expense_out(db, expense).model_dump()


@router.patch("/expenses/{expense_id}", response_model=dict)
def update_expense(
    expense_id: str,
    payload: ExpenseUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    expense = _expense(db, ctx.company.id, expense_id)
    if expense.status in ("approved", "paid"):
        raise HTTPException(status_code=409, detail="Approved expenses cannot be edited")
    changes = payload.model_dump(exclude_unset=True)
    _validate_links(
        db,
        ctx.company.id,
        expense.project_id,
        changes.get("supplier_id", expense.supplier_id),
        changes.get("budget_item_id", expense.budget_item_id),
    )
    for field, value in changes.items():
        setattr(expense, field, value)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "expense.updated",
        "expense",
        expense.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(expense)
    return expense_out(db, expense).model_dump()


@router.delete("/expenses/{expense_id}", status_code=204)
def delete_expense(
    expense_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    expense = _expense(db, ctx.company.id, expense_id)
    if expense.status in ("approved", "paid"):
        raise HTTPException(status_code=409, detail="Approved expenses cannot be deleted")
    audit.record(
        db, ctx.company.id, ctx.user.id, "expense.deleted", "expense", expense.id, {"amount": str(expense.amount)}, client_ip(request)
    )
    db.delete(expense)
    db.commit()
    return None


@router.post("/expenses/{expense_id}/submit", response_model=dict)
def submit_expense(
    expense_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    expense = _expense(db, ctx.company.id, expense_id)
    if expense.status not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail="Only draft or rejected expenses can be submitted")
    expense.status = "submitted"
    approvals.submit_for_approval(
        db,
        company_id=ctx.company.id,
        user_id=ctx.user.id,
        entity_type="expense",
        entity_id=expense.id,
        project_id=expense.project_id,
        amount=expense.amount,
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(expense)
    return expense_out(db, expense).model_dump()


@router.post("/expenses/{expense_id}/pay", response_model=dict)
def mark_paid(
    expense_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    expense = _expense(db, ctx.company.id, expense_id)
    if expense.status != "approved":
        raise HTTPException(status_code=409, detail="Only approved expenses can be marked paid")
    expense.status = "paid"
    audit.record(
        db, ctx.company.id, ctx.user.id, "expense.paid", "expense", expense.id, {}, client_ip(request)
    )
    db.commit()
    db.refresh(expense)
    return expense_out(db, expense).model_dump()


@router.get("/commitments", response_model=PageOut)
def list_commitments(
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("finance.read")),
    db: Session = Depends(get_db),
):
    query = select(Commitment).where(Commitment.company_id == ctx.company.id)
    if project_id:
        query = query.where(Commitment.project_id == project_id)
    if status:
        query = query.where(Commitment.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Commitment.committed_date.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[commitment_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/commitments", response_model=dict, status_code=201)
def create_commitment(
    payload: CommitmentIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, payload.project_id)
    _validate_links(db, ctx.company.id, payload.project_id, payload.supplier_id, None)
    commitment = Commitment(company_id=ctx.company.id, **payload.model_dump())
    db.add(commitment)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "commitment.created",
        "commitment",
        commitment.id,
        {"description": commitment.description, "amount": str(commitment.amount)},
        client_ip(request),
    )
    db.commit()
    db.refresh(commitment)
    return commitment_out(db, commitment).model_dump()


@router.patch("/commitments/{commitment_id}", response_model=dict)
def update_commitment(
    commitment_id: str,
    payload: CommitmentUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    commitment = db.get(Commitment, commitment_id)
    if commitment is None or commitment.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Commitment not found")
    changes = payload.model_dump(exclude_unset=True)
    _validate_links(
        db,
        ctx.company.id,
        commitment.project_id,
        changes.get("supplier_id", commitment.supplier_id),
        None,
    )
    for field, value in changes.items():
        setattr(commitment, field, value)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "commitment.updated",
        "commitment",
        commitment.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(commitment)
    return commitment_out(db, commitment).model_dump()


@router.delete("/commitments/{commitment_id}", status_code=204)
def delete_commitment(
    commitment_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("finance.write")),
    db: Session = Depends(get_db),
):
    commitment = db.get(Commitment, commitment_id)
    if commitment is None or commitment.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Commitment not found")
    if commitment.lpo_id:
        raise HTTPException(status_code=409, detail="Commitments created by an LPO cannot be deleted")
    audit.record(
        db, ctx.company.id, ctx.user.id, "commitment.deleted", "commitment", commitment.id, {}, client_ip(request)
    )
    db.delete(commitment)
    db.commit()
    return None


@router.get("/forecast")
def project_forecast(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("finance.read")),
    db: Session = Depends(get_db),
):
    _project(db, ctx.company.id, project_id)
    return finance.forecast(db, ctx.company.id, project_id)


@router.get("/summary")
def finance_summary(
    ctx: CompanyContext = Depends(require_permission("finance.read")),
    db: Session = Depends(get_db),
):
    summary = finance.company_summary(db, ctx.company.id)
    projects = db.scalars(
        select(Project)
        .where(Project.company_id == ctx.company.id)
        .order_by(Project.created_at.desc())
    ).all()
    return {
        **{key: float(value) for key, value in summary.items()},
        "projects": [
            {
                "id": project.id,
                "name": project.name,
                "code": project.code,
                **{
                    key: float(value) if isinstance(value, Decimal) else value
                    for key, value in finance.project_totals(db, ctx.company.id, project.id).items()
                },
            }
            for project in projects
        ],
    }


@router.get("/categories")
def expense_categories(
    ctx: CompanyContext = Depends(require_permission("finance.read")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Expense.category)
        .where(Expense.company_id == ctx.company.id)
        .distinct()
        .order_by(Expense.category)
    ).all()
    defaults = ["Materials", "Labour", "Equipment", "Subcontractors", "Transport", "Professional fees", "General"]
    return {"categories": sorted(set([*defaults, *[r for r in rows if r]]))}
