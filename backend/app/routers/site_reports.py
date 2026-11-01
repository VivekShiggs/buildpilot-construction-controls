from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import Project, SiteReport
from ..schemas import PageOut, SiteReportIn, SiteReportUpdate
from ..serializers import site_report_out
from ..services import audit

router = APIRouter(prefix="/site-reports", tags=["site reports"])


def _report(db: Session, company_id: str, report_id: str) -> SiteReport:
    report = db.get(SiteReport, report_id)
    if report is None or report.company_id != company_id:
        raise HTTPException(status_code=404, detail="Site report not found")
    return report


def _project(db: Session, company_id: str, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _sync_progress(db: Session, company_id: str, project: Project, report: SiteReport) -> None:
    latest = db.scalars(
        select(SiteReport)
        .where(
            SiteReport.company_id == company_id,
            SiteReport.project_id == project.id,
            SiteReport.report_date <= report.report_date,
            SiteReport.id != report.id,
        )
        .order_by(SiteReport.report_date.desc())
    ).first()
    if latest is None or report.report_date >= latest.report_date:
        project.progress = report.progress_percent


@router.get("", response_model=PageOut)
def list_reports(
    project_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("site_reports.read")),
    db: Session = Depends(get_db),
):
    query = select(SiteReport).where(SiteReport.company_id == ctx.company.id)
    if project_id:
        query = query.where(SiteReport.project_id == project_id)
    if start_date:
        query = query.where(SiteReport.report_date >= start_date)
    if end_date:
        query = query.where(SiteReport.report_date <= end_date)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(SiteReport.work_completed.ilike(pattern), SiteReport.issues.ilike(pattern))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(SiteReport.report_date.desc(), SiteReport.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[site_report_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=dict, status_code=201)
def create_report(
    payload: SiteReportIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("site_reports.write")),
    db: Session = Depends(get_db),
):
    project = _project(db, ctx.company.id, payload.project_id)
    if payload.report_date > date.today():
        raise HTTPException(status_code=400, detail="Report date cannot be in the future")
    report = SiteReport(company_id=ctx.company.id, created_by=ctx.user.id, **payload.model_dump())
    db.add(report)
    db.flush()
    _sync_progress(db, ctx.company.id, project, report)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "site_report.created",
        "site_report",
        report.id,
        {"project_id": project.id, "progress": report.progress_percent},
        client_ip(request),
    )
    db.commit()
    db.refresh(report)
    return site_report_out(db, report).model_dump()


@router.get("/{report_id}", response_model=dict)
def read_report(
    report_id: str,
    ctx: CompanyContext = Depends(require_permission("site_reports.read")),
    db: Session = Depends(get_db),
):
    report = _report(db, ctx.company.id, report_id)
    return site_report_out(db, report).model_dump()


@router.patch("/{report_id}", response_model=dict)
def update_report(
    report_id: str,
    payload: SiteReportUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("site_reports.write")),
    db: Session = Depends(get_db),
):
    report = _report(db, ctx.company.id, report_id)
    changes = payload.model_dump(exclude_unset=True)
    if "report_date" in changes and changes["report_date"] and changes["report_date"] > date.today():
        raise HTTPException(status_code=400, detail="Report date cannot be in the future")
    for field, value in changes.items():
        setattr(report, field, value)
    project = _project(db, ctx.company.id, report.project_id)
    _sync_progress(db, ctx.company.id, project, report)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "site_report.updated",
        "site_report",
        report.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(report)
    return site_report_out(db, report).model_dump()


@router.delete("/{report_id}", status_code=204)
def delete_report(
    report_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("site_reports.write")),
    db: Session = Depends(get_db),
):
    report = _report(db, ctx.company.id, report_id)
    audit.record(
        db, ctx.company.id, ctx.user.id, "site_report.deleted", "site_report", report.id, {}, client_ip(request)
    )
    db.delete(report)
    db.commit()
    return None
