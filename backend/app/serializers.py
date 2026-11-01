from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    ApprovalAction,
    ApprovalRequest,
    Budget,
    Commitment,
    Document,
    Expense,
    LPO,
    Membership,
    Project,
    PurchaseRequest,
    SiteReport,
    Supplier,
    Task,
    User,
)
from .schemas import (
    ApprovalActionOut,
    ApprovalOut,
    BudgetDetailOut,
    BudgetOut,
    CommitmentOut,
    DocumentOut,
    ExpenseOut,
    LPOOut,
    ProjectMemberOut,
    PurchaseRequestOut,
    SiteReportOut,
    SupplierOut,
    TaskOut,
)
from .services import storage


def _f(value) -> float:
    return float(Decimal(str(value or 0)))


def project_out(project: Project) -> dict:
    return {
        "id": project.id,
        "code": project.code,
        "name": project.name,
        "description": project.description,
        "client_name": project.client_name,
        "location": project.location,
        "status": project.status,
        "start_date": project.start_date,
        "end_date": project.end_date,
        "contract_value": _f(project.contract_value),
        "progress": project.progress,
        "currency": project.currency,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


def task_out(db: Session, task: Task) -> TaskOut:
    project = db.get(Project, task.project_id)
    assignee = db.get(User, task.assignee_id) if task.assignee_id else None
    return TaskOut(
        id=task.id,
        project_id=task.project_id,
        title=task.title,
        description=task.description,
        assignee_id=task.assignee_id,
        status=task.status,
        priority=task.priority,
        due_date=task.due_date,
        progress=task.progress,
        created_at=task.created_at,
        updated_at=task.updated_at,
        project_name=project.name if project else "",
        assignee_name=assignee.full_name if assignee else "",
    )


def budget_out(db: Session, budget: Budget) -> BudgetOut:
    project = db.get(Project, budget.project_id)
    return BudgetOut(
        id=budget.id,
        project_id=budget.project_id,
        name=budget.name,
        version=budget.version,
        status=budget.status,
        contingency_pct=budget.contingency_pct,
        total_amount=_f(budget.total_amount),
        notes=budget.notes,
        created_at=budget.created_at,
        updated_at=budget.updated_at,
        project_name=project.name if project else "",
        item_count=len(budget.items),
    )


def budget_detail_out(db: Session, budget: Budget) -> BudgetDetailOut:
    base = budget_out(db, budget).model_dump()
    return BudgetDetailOut(
        **base,
        items=[
            {
                "id": item.id,
                "budget_id": item.budget_id,
                "code": item.code,
                "description": item.description,
                "category": item.category,
                "unit": item.unit,
                "quantity": _f(item.quantity),
                "rate": _f(item.rate),
                "amount": _f(item.amount),
                "sort_order": item.sort_order,
            }
            for item in sorted(budget.items, key=lambda i: (i.sort_order, i.created_at))
        ],
    )


def supplier_out(db: Session, supplier: Supplier) -> SupplierOut:
    open_total = db.scalar(
        select(func.coalesce(func.sum(Commitment.amount), 0)).where(
            Commitment.company_id == supplier.company_id,
            Commitment.supplier_id == supplier.id,
            Commitment.status.in_(["open", "partially_invoiced"]),
        )
    )
    return SupplierOut(
        id=supplier.id,
        name=supplier.name,
        contact_name=supplier.contact_name,
        email=supplier.email,
        phone=supplier.phone,
        address=supplier.address,
        category=supplier.category,
        tax_id=supplier.tax_id,
        notes=supplier.notes,
        rating=supplier.rating,
        is_active=supplier.is_active,
        created_at=supplier.created_at,
        open_commitments=_f(open_total),
    )


def expense_out(db: Session, expense: Expense) -> ExpenseOut:
    project = db.get(Project, expense.project_id)
    supplier = db.get(Supplier, expense.supplier_id) if expense.supplier_id else None
    return ExpenseOut(
        id=expense.id,
        project_id=expense.project_id,
        budget_item_id=expense.budget_item_id,
        supplier_id=expense.supplier_id,
        description=expense.description,
        category=expense.category,
        amount=_f(expense.amount),
        expense_date=expense.expense_date,
        status=expense.status,
        reference=expense.reference,
        approved_at=expense.approved_at,
        created_at=expense.created_at,
        project_name=project.name if project else "",
        supplier_name=supplier.name if supplier else "",
    )


def commitment_out(db: Session, commitment: Commitment) -> CommitmentOut:
    project = db.get(Project, commitment.project_id)
    supplier = db.get(Supplier, commitment.supplier_id) if commitment.supplier_id else None
    return CommitmentOut(
        id=commitment.id,
        project_id=commitment.project_id,
        supplier_id=commitment.supplier_id,
        lpo_id=commitment.lpo_id,
        description=commitment.description,
        amount=_f(commitment.amount),
        committed_date=commitment.committed_date,
        status=commitment.status,
        created_at=commitment.created_at,
        project_name=project.name if project else "",
        supplier_name=supplier.name if supplier else "",
    )


def _approval_status(db: Session, entity_type: str, entity_id: str) -> Optional[str]:
    return db.scalars(
        select(ApprovalRequest.status)
        .where(
            ApprovalRequest.entity_type == entity_type,
            ApprovalRequest.entity_id == entity_id,
        )
        .order_by(ApprovalRequest.created_at.desc())
    ).first()


def purchase_request_out(db: Session, pr: PurchaseRequest) -> PurchaseRequestOut:
    project = db.get(Project, pr.project_id)
    return PurchaseRequestOut(
        id=pr.id,
        project_id=pr.project_id,
        number=pr.number,
        title=pr.title,
        justification=pr.justification,
        required_by=pr.required_by,
        status=pr.status,
        approved_at=pr.approved_at,
        created_at=pr.created_at,
        updated_at=pr.updated_at,
        total_amount=sum(_f(item.amount) for item in pr.items),
        project_name=project.name if project else "",
        item_count=len(pr.items),
        items=[
            {
                "id": item.id,
                "description": item.description,
                "unit": item.unit,
                "quantity": _f(item.quantity),
                "estimated_unit_price": _f(item.estimated_unit_price),
                "amount": _f(item.amount),
            }
            for item in sorted(pr.items, key=lambda i: (i.sort_order, i.created_at))
        ],
        approval_status=_approval_status(db, "purchase_request", pr.id),
    )


def lpo_out(db: Session, lpo: LPO) -> LPOOut:
    project = db.get(Project, lpo.project_id)
    supplier = db.get(Supplier, lpo.supplier_id)
    return LPOOut(
        id=lpo.id,
        project_id=lpo.project_id,
        supplier_id=lpo.supplier_id,
        purchase_request_id=lpo.purchase_request_id,
        number=lpo.number,
        title=lpo.title,
        notes=lpo.notes,
        delivery_date=lpo.delivery_date,
        status=lpo.status,
        subtotal=_f(lpo.subtotal),
        tax_rate=lpo.tax_rate,
        tax_amount=_f(lpo.tax_amount),
        total_amount=_f(lpo.total_amount),
        approved_at=lpo.approved_at,
        issued_at=lpo.issued_at,
        created_at=lpo.created_at,
        updated_at=lpo.updated_at,
        project_name=project.name if project else "",
        supplier_name=supplier.name if supplier else "",
        items=[
            {
                "id": item.id,
                "description": item.description,
                "unit": item.unit,
                "quantity": _f(item.quantity),
                "unit_price": _f(item.unit_price),
                "amount": _f(item.amount),
            }
            for item in sorted(lpo.items, key=lambda i: (i.sort_order, i.created_at))
        ],
        approval_status=_approval_status(db, "lpo", lpo.id),
    )


def approval_out(db: Session, request: ApprovalRequest) -> ApprovalOut:
    from .services.approvals import entity_summary

    summary = entity_summary(db, request)
    project = db.get(Project, request.project_id) if request.project_id else None
    requester = db.get(User, request.requested_by) if request.requested_by else None
    rows = db.execute(
        select(ApprovalAction, User)
        .outerjoin(User, User.id == ApprovalAction.actor_id)
        .where(ApprovalAction.approval_request_id == request.id)
        .order_by(ApprovalAction.created_at)
    ).all()
    actions = [
        ApprovalActionOut(
            id=action.id,
            step=action.step,
            actor_id=action.actor_id,
            decision=action.decision,
            comment=action.comment,
            created_at=action.created_at,
            actor_name=user.full_name if user else "System",
        )
        for action, user in rows
    ]
    return ApprovalOut(
        id=request.id,
        workflow_id=request.workflow_id,
        entity_type=request.entity_type,
        entity_id=request.entity_id,
        project_id=request.project_id,
        amount=_f(request.amount),
        status=request.status,
        current_step=request.current_step,
        steps_snapshot=request.steps_snapshot or [],
        requested_by=request.requested_by,
        created_at=request.created_at,
        updated_at=request.updated_at,
        completed_at=request.completed_at,
        label=summary["label"],
        reference=summary["reference"],
        current_role=summary["current_role"],
        current_role_label=summary["current_role_label"],
        project_name=project.name if project else "",
        requested_by_name=requester.full_name if requester else "",
        actions=actions,
    )


def site_report_out(db: Session, report: SiteReport) -> SiteReportOut:
    project = db.get(Project, report.project_id)
    author = db.get(User, report.created_by) if report.created_by else None
    photo_count = db.scalar(
        select(func.count())
        .select_from(Document)
        .where(
            Document.company_id == report.company_id,
            Document.entity_type == "site_report",
            Document.entity_id == report.id,
        )
    )
    return SiteReportOut(
        id=report.id,
        project_id=report.project_id,
        report_date=report.report_date,
        weather=report.weather,
        workforce_count=report.workforce_count,
        work_completed=report.work_completed,
        issues=report.issues,
        materials=report.materials,
        progress_percent=report.progress_percent,
        created_at=report.created_at,
        project_name=project.name if project else "",
        author_name=author.full_name if author else "",
        photo_count=photo_count or 0,
    )


def document_out(db: Session, document: Document) -> DocumentOut:
    project = db.get(Project, document.project_id) if document.project_id else None
    uploader = db.get(User, document.uploaded_by) if document.uploaded_by else None
    return DocumentOut(
        id=document.id,
        project_id=document.project_id,
        entity_type=document.entity_type,
        entity_id=document.entity_id,
        name=document.name,
        category=document.category,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum=document.checksum,
        uploaded_by=document.uploaded_by,
        created_at=document.created_at,
        project_name=project.name if project else "",
        uploaded_by_name=uploader.full_name if uploader else "",
        download_url=storage.presigned_url(document.storage_key, document.name),
    )


def project_member_out(db: Session, row) -> ProjectMemberOut:
    user = db.get(User, row.user_id)
    return ProjectMemberOut(
        id=row.id,
        user_id=row.user_id,
        full_name=user.full_name if user else "",
        email=user.email if user else "",
        project_role=row.project_role,
    )
