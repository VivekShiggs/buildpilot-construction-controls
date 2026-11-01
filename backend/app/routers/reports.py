from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, require_permission
from ..models import (
    ApprovalRequest,
    Expense,
    LPO,
    Project,
    PurchaseRequest,
    SiteReport,
    Supplier,
    Task,
    User,
)
from ..services import finance
from ..services.csvutil import csv_response

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/projects.csv")
def projects_csv(
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    rows = []
    projects = db.scalars(
        select(Project).where(Project.company_id == ctx.company.id).order_by(Project.code)
    ).all()
    for project in projects:
        totals = finance.project_totals(db, ctx.company.id, project.id)
        rows.append(
            [
                project.code,
                project.name,
                project.status,
                project.client_name,
                project.location,
                project.start_date,
                project.end_date,
                project.contract_value,
                project.progress,
                totals["budget_total"],
                totals["actual_spend"],
                totals["committed"],
                totals["available"],
                totals["utilisation_pct"],
            ]
        )
    return csv_response(
        "buildpilot-projects.csv",
        [
            "Code",
            "Project",
            "Status",
            "Client",
            "Location",
            "Start",
            "End",
            "Contract value",
            "Progress %",
            "Budget",
            "Actual spend",
            "Committed",
            "Available",
            "Utilisation %",
        ],
        rows,
    )


@router.get("/financial.csv")
def financial_csv(
    project_id: Optional[str] = None,
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    query = (
        select(Expense, Project.name, Supplier.name)
        .join(Project, Project.id == Expense.project_id)
        .outerjoin(Supplier, Supplier.id == Expense.supplier_id)
        .where(Expense.company_id == ctx.company.id)
    )
    if project_id:
        query = query.where(Expense.project_id == project_id)
    rows = [
        [
            expense.expense_date,
            project_name,
            expense.category,
            expense.description,
            supplier_name or "",
            expense.reference,
            expense.amount,
            expense.status,
            expense.approved_at,
        ]
        for expense, project_name, supplier_name in db.execute(
            query.order_by(Expense.expense_date.desc())
        ).all()
    ]
    return csv_response(
        "buildpilot-expenses.csv",
        [
            "Date",
            "Project",
            "Category",
            "Description",
            "Supplier",
            "Reference",
            "Amount",
            "Status",
            "Approved at",
        ],
        rows,
    )


@router.get("/tasks.csv")
def tasks_csv(
    project_id: Optional[str] = None,
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    query = (
        select(Task, Project.name, Project.code, User.full_name)
        .join(Project, Project.id == Task.project_id)
        .outerjoin(User, User.id == Task.assignee_id)
        .where(Task.company_id == ctx.company.id)
    )
    if project_id:
        query = query.where(Task.project_id == project_id)
    rows = [
        [
            project_code,
            project_name,
            task.title,
            task.status,
            task.priority,
            assignee_name or "Unassigned",
            task.due_date,
            task.progress,
            task.created_at,
        ]
        for task, project_name, project_code, assignee_name in db.execute(
            query.order_by(Project.code, Task.created_at)
        ).all()
    ]
    return csv_response(
        "buildpilot-tasks.csv",
        [
            "Project code",
            "Project",
            "Task",
            "Status",
            "Priority",
            "Assignee",
            "Due date",
            "Progress %",
            "Created",
        ],
        rows,
    )


@router.get("/procurement.csv")
def procurement_csv(
    project_id: Optional[str] = None,
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    pr_query = (
        select(PurchaseRequest, Project.name)
        .join(Project, Project.id == PurchaseRequest.project_id)
        .where(PurchaseRequest.company_id == ctx.company.id)
    )
    lpo_query = (
        select(LPO, Project.name, Supplier.name)
        .join(Project, Project.id == LPO.project_id)
        .outerjoin(Supplier, Supplier.id == LPO.supplier_id)
        .where(LPO.company_id == ctx.company.id)
    )
    if project_id:
        pr_query = pr_query.where(PurchaseRequest.project_id == project_id)
        lpo_query = lpo_query.where(LPO.project_id == project_id)
    rows = []
    for pr, project_name in db.execute(pr_query).all():
        total = sum(float(item.amount) for item in pr.items)
        rows.append(
            ["Purchase request", pr.number, project_name, "", pr.status, total, pr.created_at]
        )
    for lpo, project_name, supplier_name in db.execute(lpo_query).all():
        rows.append(
            ["LPO", lpo.number, project_name, supplier_name or "", lpo.status, lpo.total_amount, lpo.created_at]
        )
    rows.sort(key=lambda row: row[6], reverse=True)
    return csv_response(
        "buildpilot-procurement.csv",
        ["Type", "Number", "Project", "Supplier", "Status", "Amount", "Created"],
        rows,
    )


@router.get("/approvals.csv")
def approvals_csv(
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    rows = []
    requests = db.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.company_id == ctx.company.id)
        .order_by(ApprovalRequest.created_at.desc())
    ).all()
    from ..services.approvals import entity_summary

    for request in requests:
        summary = entity_summary(db, request)
        rows.append(
            [
                request.created_at,
                request.entity_type,
                summary["reference"],
                summary["label"],
                request.amount,
                request.status,
                request.current_step,
                summary["current_role_label"] or "",
                request.completed_at,
            ]
        )
    return csv_response(
        "buildpilot-approvals.csv",
        [
            "Requested",
            "Type",
            "Reference",
            "Description",
            "Amount",
            "Status",
            "Current step",
            "Waiting on",
            "Completed",
        ],
        rows,
    )


@router.get("/site-reports.csv")
def site_reports_csv(
    project_id: Optional[str] = None,
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    query = (
        select(SiteReport, Project.name, User.full_name)
        .join(Project, Project.id == SiteReport.project_id)
        .outerjoin(User, User.id == SiteReport.created_by)
        .where(SiteReport.company_id == ctx.company.id)
    )
    if project_id:
        query = query.where(SiteReport.project_id == project_id)
    rows = [
        [
            report.report_date,
            project_name,
            report.weather,
            report.workforce_count,
            report.progress_percent,
            report.work_completed,
            report.issues,
            report.materials,
            author_name or "",
        ]
        for report, project_name, author_name in db.execute(
            query.order_by(SiteReport.report_date.desc())
        ).all()
    ]
    return csv_response(
        "buildpilot-site-reports.csv",
        [
            "Date",
            "Project",
            "Weather",
            "Workforce",
            "Progress %",
            "Work completed",
            "Issues",
            "Materials",
            "Author",
        ],
        rows,
    )


@router.get("/overview")
def reports_overview(
    ctx: CompanyContext = Depends(require_permission("reports.read")),
    db: Session = Depends(get_db),
):
    return {
        "available_exports": [
            {"key": "projects", "label": "Project register", "path": "/reports/projects.csv"},
            {"key": "financial", "label": "Expense ledger", "path": "/reports/financial.csv"},
            {"key": "tasks", "label": "Task register", "path": "/reports/tasks.csv"},
            {"key": "procurement", "label": "Procurement register", "path": "/reports/procurement.csv"},
            {"key": "approvals", "label": "Approval audit", "path": "/reports/approvals.csv"},
            {"key": "site-reports", "label": "Site reports", "path": "/reports/site-reports.csv"},
        ],
        "company": ctx.company.name,
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(),
    }
