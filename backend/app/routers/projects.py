from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import (
    Budget,
    Document,
    LPO,
    Membership,
    Project,
    ProjectMember,
    PurchaseRequest,
    SiteReport,
    Task,
    User,
)
from ..schemas import (
    BuildingModelIn,
    PageOut,
    ProjectIn,
    ProjectMemberIn,
    ProjectMemberOut,
    ProjectOut,
    ProjectUpdate,
)
from ..serializers import project_member_out, project_out
from ..services import audit, finance

router = APIRouter(prefix="/projects", tags=["projects"])


def get_project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def default_building_model(project: Project) -> dict:
    floors = []
    labels = ["Ground floor", "Level 1", "Level 2", "Level 3", "Level 4", "Level 5"]
    count = 4 if (project.contract_value or 0) < 1_000_000 else 6
    for index in range(count):
        floors.append(
            {
                "name": labels[index],
                "elevation": round(index * 3.2, 2),
                "width": 28 - index * 0.8,
                "depth": 18 - index * 0.5,
                "height": 3.2,
                "color": "#c9b79b" if index % 2 == 0 else "#d8c8ae",
            }
        )
    return {
        "name": project.name,
        "notes": "Concept massing generated from the project. Edit floors to match the design.",
        "floors": floors,
    }


@router.get("", response_model=PageOut)
def list_projects(
    search: Optional[str] = None,
    status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    query = select(Project).where(Project.company_id == ctx.company.id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(
                Project.name.ilike(pattern),
                Project.code.ilike(pattern),
                Project.client_name.ilike(pattern),
            )
        )
    if status:
        query = query.where(Project.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Project.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[project_out(project) for project in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(
    payload: ProjectIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("projects.write")),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    exists = db.scalars(
        select(Project).where(Project.company_id == ctx.company.id, Project.code == code)
    ).first()
    if exists:
        raise HTTPException(status_code=409, detail="A project with this code already exists")
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="End date cannot be before start date")
    data = payload.model_dump()
    data["code"] = code
    data["currency"] = (payload.currency or ctx.company.currency).upper()
    project = Project(company_id=ctx.company.id, created_by=ctx.user.id, **data)
    db.add(project)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.created",
        "project",
        project.id,
        {"name": project.name, "code": project.code},
        client_ip(request),
    )
    db.commit()
    db.refresh(project)
    return project_out(project)


@router.get("/{project_id}", response_model=ProjectOut)
def read_project(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    return project_out(get_project(db, ctx.company.id, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("projects.write")),
    db: Session = Depends(get_db),
):
    project = get_project(db, ctx.company.id, project_id)
    changes = payload.model_dump(exclude_unset=True)
    if "code" in changes and changes["code"]:
        code = changes["code"].strip().upper()
        duplicate = db.scalars(
            select(Project).where(
                Project.company_id == ctx.company.id,
                Project.code == code,
                Project.id != project.id,
            )
        ).first()
        if duplicate:
            raise HTTPException(status_code=409, detail="A project with this code already exists")
        changes["code"] = code
    if "currency" in changes and changes["currency"]:
        changes["currency"] = changes["currency"].upper()
    start = changes.get("start_date", project.start_date)
    end = changes.get("end_date", project.end_date)
    if start and end and end < start:
        raise HTTPException(status_code=400, detail="End date cannot be before start date")
    for field, value in changes.items():
        setattr(project, field, value)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.updated",
        "project",
        project.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(project)
    return project_out(project)


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("projects.delete")),
    db: Session = Depends(get_db),
):
    project = get_project(db, ctx.company.id, project_id)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.deleted",
        "project",
        project.id,
        {"name": project.name, "code": project.code},
        client_ip(request),
    )
    db.delete(project)
    db.commit()
    return None


@router.get("/{project_id}/summary")
def project_summary(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    project = get_project(db, ctx.company.id, project_id)
    totals = finance.project_totals(db, ctx.company.id, project.id)
    task_rows = db.execute(
        select(Task.status, func.count()).where(
            Task.company_id == ctx.company.id, Task.project_id == project.id
        ).group_by(Task.status)
    ).all()
    task_counts = {status: count for status, count in task_rows}
    open_tasks = sum(count for status, count in task_rows if status != "done")
    reports = db.scalars(
        select(SiteReport)
        .where(SiteReport.company_id == ctx.company.id, SiteReport.project_id == project.id)
        .order_by(SiteReport.report_date.desc())
        .limit(3)
    ).all()
    documents = db.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.company_id == ctx.company.id, Document.project_id == project.id)
    )
    prs = db.scalar(
        select(func.count())
        .select_from(PurchaseRequest)
        .where(
            PurchaseRequest.company_id == ctx.company.id,
            PurchaseRequest.project_id == project.id,
        )
    )
    lpos = db.scalar(
        select(func.count())
        .select_from(LPO)
        .where(LPO.company_id == ctx.company.id, LPO.project_id == project.id)
    )
    members = db.scalar(
        select(func.count())
        .select_from(ProjectMember)
        .where(
            ProjectMember.company_id == ctx.company.id,
            ProjectMember.project_id == project.id,
        )
    )
    budget_count = db.scalar(
        select(func.count())
        .select_from(Budget)
        .where(Budget.company_id == ctx.company.id, Budget.project_id == project.id)
    )
    return {
        "project": project_out(project),
        "financials": {k: float(v) if hasattr(v, "as_integer_ratio") else v for k, v in totals.items()},
        "tasks": {
            "total": sum(task_counts.values()),
            "open": open_tasks,
            "done": task_counts.get("done", 0),
            "blocked": task_counts.get("blocked", 0),
            "by_status": task_counts,
        },
        "counts": {
            "documents": documents or 0,
            "purchase_requests": prs or 0,
            "lpos": lpos or 0,
            "members": members or 0,
            "budgets": budget_count or 0,
            "site_reports": db.scalar(
                select(func.count())
                .select_from(SiteReport)
                .where(
                    SiteReport.company_id == ctx.company.id,
                    SiteReport.project_id == project.id,
                )
            )
            or 0,
        },
        "recent_reports": [
            {
                "id": report.id,
                "report_date": report.report_date,
                "progress_percent": report.progress_percent,
                "work_completed": report.work_completed,
            }
            for report in reports
        ],
    }


@router.get("/{project_id}/members", response_model=List[ProjectMemberOut])
def list_project_members(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("projects.read")),
    db: Session = Depends(get_db),
):
    get_project(db, ctx.company.id, project_id)
    rows = db.scalars(
        select(ProjectMember)
        .where(
            ProjectMember.company_id == ctx.company.id,
            ProjectMember.project_id == project_id,
        )
        .order_by(ProjectMember.created_at)
    ).all()
    return [project_member_out(db, row) for row in rows]


@router.post("/{project_id}/members", response_model=ProjectMemberOut, status_code=201)
def add_project_member(
    project_id: str,
    payload: ProjectMemberIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("projects.write")),
    db: Session = Depends(get_db),
):
    get_project(db, ctx.company.id, project_id)
    membership = db.scalars(
        select(Membership).where(
            Membership.company_id == ctx.company.id,
            Membership.user_id == payload.user_id,
            Membership.status == "active",
        )
    ).first()
    if membership is None:
        raise HTTPException(status_code=400, detail="User is not an active member of this company")
    existing = db.scalars(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == payload.user_id,
        )
    ).first()
    if existing:
        existing.project_role = payload.project_role
        row = existing
    else:
        row = ProjectMember(
            company_id=ctx.company.id,
            project_id=project_id,
            user_id=payload.user_id,
            project_role=payload.project_role,
        )
        db.add(row)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.member_added",
        "project",
        project_id,
        {"user_id": payload.user_id, "role": payload.project_role},
        client_ip(request),
    )
    db.commit()
    db.refresh(row)
    return project_member_out(db, row)


@router.delete("/{project_id}/members/{member_id}", status_code=204)
def remove_project_member(
    project_id: str,
    member_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("projects.write")),
    db: Session = Depends(get_db),
):
    get_project(db, ctx.company.id, project_id)
    row = db.get(ProjectMember, member_id)
    if row is None or row.project_id != project_id or row.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Project member not found")
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.member_removed",
        "project",
        project_id,
        {"user_id": row.user_id},
        client_ip(request),
    )
    db.delete(row)
    db.commit()
    return None


@router.get("/{project_id}/model")
def get_building_model(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("models.read")),
    db: Session = Depends(get_db),
):
    project = get_project(db, ctx.company.id, project_id)
    model = project.building_model or default_building_model(project)
    return {"model": model, "is_default": project.building_model is None}


@router.put("/{project_id}/model")
def save_building_model(
    project_id: str,
    payload: BuildingModelIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("models.write")),
    db: Session = Depends(get_db),
):
    project = get_project(db, ctx.company.id, project_id)
    project.building_model = payload.model_dump()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "project.model_updated",
        "project",
        project.id,
        {"floors": len(payload.floors)},
        client_ip(request),
    )
    db.commit()
    return {"model": project.building_model, "is_default": False}
