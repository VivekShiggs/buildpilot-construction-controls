from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, require_permission
from ..models import (
    AuditLog,
    Document,
    LPO,
    Project,
    PurchaseRequest,
    SiteReport,
    Supplier,
    Task,
    User,
)
from ..serializers import approval_out
from ..services import finance

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _activity(db: Session, company_id: str, limit: int = 10):
    rows = db.execute(
        select(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.company_id == company_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": entry.id,
            "action": entry.action,
            "entity_type": entry.entity_type,
            "entity_id": entry.entity_id,
            "detail": entry.detail,
            "created_at": entry.created_at,
            "user_name": user.full_name if user else "System",
        }
        for entry, user in rows
    ]


@router.get("")
def dashboard(
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    today = date.today()
    projects = db.scalars(
        select(Project)
        .where(Project.company_id == ctx.company.id)
        .order_by(Project.created_at.desc())
    ).all()
    status_rows = db.execute(
        select(Project.status, func.count())
        .where(Project.company_id == ctx.company.id)
        .group_by(Project.status)
    ).all()
    by_status = {status: count for status, count in status_rows}

    financial = finance.company_summary(db, ctx.company.id)

    my_tasks = db.scalars(
        select(Task)
        .where(
            Task.company_id == ctx.company.id,
            Task.assignee_id == ctx.user.id,
            Task.status != "done",
        )
        .order_by(Task.due_date.is_(None), Task.due_date)
        .limit(8)
    ).all()
    overdue = db.scalar(
        select(func.count())
        .select_from(Task)
        .where(
            Task.company_id == ctx.company.id,
            Task.status != "done",
            Task.due_date < today,
        )
    )
    due_soon = db.scalar(
        select(func.count())
        .select_from(Task)
        .where(
            Task.company_id == ctx.company.id,
            Task.status != "done",
            Task.due_date >= today,
            Task.due_date <= today + timedelta(days=7),
        )
    )

    from ..models import ApprovalRequest

    pending = db.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.company_id == ctx.company.id,
            ApprovalRequest.status == "pending",
        )
        .order_by(ApprovalRequest.created_at.desc())
        .limit(20)
    ).all()
    actionable = []
    from ..services.approvals import current_step

    for request in pending:
        step = current_step(request) or {}
        if ctx.role in ("owner", "admin") or step.get("role") == ctx.role:
            actionable.append(approval_out(db, request))
        if len(actionable) >= 5:
            break

    project_rows = []
    for project in projects[:6]:
        totals = finance.project_totals(db, ctx.company.id, project.id)
        task_open = db.scalar(
            select(func.count())
            .select_from(Task)
            .where(
                Task.company_id == ctx.company.id,
                Task.project_id == project.id,
                Task.status != "done",
            )
        )
        project_rows.append(
            {
                "id": project.id,
                "code": project.code,
                "name": project.name,
                "status": project.status,
                "progress": project.progress,
                "contract_value": float(project.contract_value or 0),
                "open_tasks": task_open or 0,
                "budget": float(totals["budget_total"]),
                "actual": float(totals["actual_spend"]),
                "committed": float(totals["committed"]),
                "utilisation_pct": totals["utilisation_pct"],
            }
        )

    counts = {
        "projects": len(projects),
        "active_projects": by_status.get("active", 0),
        "tasks_open": db.scalar(
            select(func.count())
            .select_from(Task)
            .where(Task.company_id == ctx.company.id, Task.status != "done")
        )
        or 0,
        "tasks_overdue": overdue or 0,
        "tasks_due_soon": due_soon or 0,
        "suppliers": db.scalar(
            select(func.count())
            .select_from(Supplier)
            .where(Supplier.company_id == ctx.company.id)
        )
        or 0,
        "documents": db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.company_id == ctx.company.id)
        )
        or 0,
        "site_reports": db.scalar(
            select(func.count())
            .select_from(SiteReport)
            .where(SiteReport.company_id == ctx.company.id)
        )
        or 0,
        "purchase_requests_open": db.scalar(
            select(func.count())
            .select_from(PurchaseRequest)
            .where(
                PurchaseRequest.company_id == ctx.company.id,
                PurchaseRequest.status.in_(["draft", "submitted", "approved"]),
            )
        )
        or 0,
        "lpos_open": db.scalar(
            select(func.count())
            .select_from(LPO)
            .where(
                LPO.company_id == ctx.company.id,
                LPO.status.in_(["draft", "submitted", "approved", "issued"]),
            )
        )
        or 0,
        "pending_approvals": db.scalar(
            select(func.count())
            .select_from(ApprovalRequest)
            .where(
                ApprovalRequest.company_id == ctx.company.id,
                ApprovalRequest.status == "pending",
            )
        )
        or 0,
    }

    # Aggregate a 12-month cash-flow view across the portfolio.
    series_map = {}
    for project in projects[:12]:
        for point in finance.forecast(db, ctx.company.id, project.id)["series"]:
            bucket = series_map.setdefault(
                point["month"], {"month": point["month"], "actual": 0.0, "committed": 0.0, "forecast": 0.0}
            )
            bucket["actual"] += point["actual"]
            bucket["committed"] += point["committed"]
            bucket["forecast"] += point["forecast"]
    series = sorted(series_map.values(), key=lambda row: row["month"])

    recent_reports = db.scalars(
        select(SiteReport)
        .where(SiteReport.company_id == ctx.company.id)
        .order_by(SiteReport.report_date.desc(), SiteReport.created_at.desc())
        .limit(4)
    ).all()

    return {
        "role": ctx.role,
        "role_label": ctx.role_label,
        "permissions": sorted(ctx.permissions),
        "user": {"id": ctx.user.id, "full_name": ctx.user.full_name, "email": ctx.user.email},
        "company": {
            "id": ctx.company.id,
            "name": ctx.company.name,
            "currency": ctx.company.currency,
        },
        "counts": counts,
        "projects_by_status": by_status,
        "financials": {key: float(value) for key, value in financial.items()},
        "projects": project_rows,
        "my_tasks": [
            {
                "id": task.id,
                "title": task.title,
                "project_id": task.project_id,
                "status": task.status,
                "priority": task.priority,
                "due_date": task.due_date,
                "progress": task.progress,
            }
            for task in my_tasks
        ],
        "actionable_approvals": [item.model_dump() for item in actionable],
        "cash_flow": series,
        "recent_activity": _activity(db, ctx.company.id, 8),
        "recent_site_reports": [
            {
                "id": report.id,
                "project_id": report.project_id,
                "report_date": report.report_date,
                "progress_percent": report.progress_percent,
                "work_completed": report.work_completed[:160],
            }
            for report in recent_reports
        ],
    }


@router.get("/activity")
def activity(
    limit: int = Query(default=30, ge=1, le=100),
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    return {"items": _activity(db, ctx.company.id, limit)}
