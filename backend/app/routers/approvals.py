from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import ApprovalRequest, ApprovalWorkflow
from ..schemas import (
    ApprovalDecisionIn,
    ApprovalOut,
    PageOut,
    WorkflowIn,
    WorkflowOut,
    WorkflowUpdate,
)
from ..serializers import approval_out
from ..services import approvals as approval_service
from ..services import audit

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("/workflows", response_model=list[WorkflowOut])
def list_workflows(
    ctx: CompanyContext = Depends(require_permission("approvals.read")),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(ApprovalWorkflow)
        .where(ApprovalWorkflow.company_id == ctx.company.id)
        .order_by(ApprovalWorkflow.entity_type, ApprovalWorkflow.min_amount)
    ).all()


@router.post("/workflows", response_model=WorkflowOut, status_code=201)
def create_workflow(
    payload: WorkflowIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("company.manage")),
    db: Session = Depends(get_db),
):
    steps = approval_service.validate_steps([step.model_dump() for step in payload.steps])
    workflow = ApprovalWorkflow(
        company_id=ctx.company.id,
        name=payload.name,
        entity_type=payload.entity_type,
        min_amount=payload.min_amount,
        steps=steps,
    )
    db.add(workflow)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "workflow.created",
        "approval_workflow",
        workflow.id,
        {"name": workflow.name, "entity_type": workflow.entity_type},
        client_ip(request),
    )
    db.commit()
    db.refresh(workflow)
    return workflow


@router.patch("/workflows/{workflow_id}", response_model=WorkflowOut)
def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("company.manage")),
    db: Session = Depends(get_db),
):
    workflow = db.get(ApprovalWorkflow, workflow_id)
    if workflow is None or workflow.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Workflow not found")
    changes = payload.model_dump(exclude_unset=True)
    if "steps" in changes and changes["steps"] is not None:
        changes["steps"] = approval_service.validate_steps(changes["steps"])
    for field, value in changes.items():
        setattr(workflow, field, value)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "workflow.updated",
        "approval_workflow",
        workflow.id,
        {"fields": list(changes.keys())},
        client_ip(request),
    )
    db.commit()
    db.refresh(workflow)
    return workflow


@router.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(
    workflow_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("company.manage")),
    db: Session = Depends(get_db),
):
    workflow = db.get(ApprovalWorkflow, workflow_id)
    if workflow is None or workflow.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Workflow not found")
    used = db.scalar(
        select(func.count())
        .select_from(ApprovalRequest)
        .where(ApprovalRequest.workflow_id == workflow.id)
    )
    if used:
        raise HTTPException(
            status_code=409,
            detail="This workflow has approval history. Deactivate it instead of deleting.",
        )
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "workflow.deleted",
        "approval_workflow",
        workflow.id,
        {"name": workflow.name},
        client_ip(request),
    )
    db.delete(workflow)
    db.commit()
    return None


@router.get("", response_model=PageOut)
def list_approvals(
    status: Optional[str] = None,
    entity_type: Optional[str] = None,
    project_id: Optional[str] = None,
    mine: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("approvals.read")),
    db: Session = Depends(get_db),
):
    query = select(ApprovalRequest).where(ApprovalRequest.company_id == ctx.company.id)
    if status:
        query = query.where(ApprovalRequest.status == status)
    if entity_type:
        query = query.where(ApprovalRequest.entity_type == entity_type)
    if project_id:
        query = query.where(ApprovalRequest.project_id == project_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(ApprovalRequest.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [approval_out(db, row).model_dump() for row in rows]
    if mine:
        items = [
            item
            for item in items
            if item["status"] == "pending"
            and (
                item["current_role"] == ctx.role
                or ctx.role in ("owner", "admin")
            )
        ]
        total = len(items)
    return PageOut(items=items, total=total, page=page, page_size=page_size)


@router.get("/summary")
def approval_summary(
    ctx: CompanyContext = Depends(require_permission("approvals.read")),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(ApprovalRequest.status, func.count())
        .where(ApprovalRequest.company_id == ctx.company.id)
        .group_by(ApprovalRequest.status)
    ).all()
    counts = {status: count for status, count in rows}
    actionable = db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.company_id == ctx.company.id,
            ApprovalRequest.status == "pending",
        )
    ).all()
    mine = sum(
        1
        for request in actionable
        if ctx.role in ("owner", "admin")
        or (approval_service.current_step(request) or {}).get("role") == ctx.role
    )
    return {
        "counts": counts,
        "pending": counts.get("pending", 0),
        "actionable_for_me": mine,
    }


@router.get("/{request_id}", response_model=ApprovalOut)
def read_approval(
    request_id: str,
    ctx: CompanyContext = Depends(require_permission("approvals.read")),
    db: Session = Depends(get_db),
):
    request = db.get(ApprovalRequest, request_id)
    if request is None or request.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return approval_out(db, request)


@router.post("/{request_id}/decision", response_model=ApprovalOut)
def decide(
    request_id: str,
    payload: ApprovalDecisionIn,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("approvals.act")),
    db: Session = Depends(get_db),
):
    approval_request = db.get(ApprovalRequest, request_id)
    if approval_request is None or approval_request.company_id != ctx.company.id:
        raise HTTPException(status_code=404, detail="Approval request not found")
    approval_service.act(
        db,
        company_id=ctx.company.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        request=approval_request,
        decision=payload.decision,
        comment=payload.comment,
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(approval_request)
    return approval_out(db, approval_request)
