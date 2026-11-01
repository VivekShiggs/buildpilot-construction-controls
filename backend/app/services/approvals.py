from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    ApprovalAction,
    ApprovalRequest,
    ApprovalWorkflow,
    Commitment,
    Expense,
    LPO,
    PurchaseRequest,
)
from ..permissions import is_valid_role
from . import audit

ENTITY_LABELS = {
    "expense": "Expense",
    "purchase_request": "Purchase request",
    "lpo": "Local purchase order",
}

MODEL_MAP = {
    "expense": Expense,
    "purchase_request": PurchaseRequest,
    "lpo": LPO,
}


def validate_steps(steps: list) -> list:
    if not isinstance(steps, list) or not steps:
        raise HTTPException(status_code=400, detail="At least one approval step is required")
    cleaned = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            raise HTTPException(status_code=400, detail="Invalid approval step")
        role = str(step.get("role", "")).strip()
        if not is_valid_role(role) or role == "viewer":
            raise HTTPException(status_code=400, detail=f"Invalid approver role: {role or 'empty'}")
        cleaned.append(
            {
                "order": index,
                "role": role,
                "label": str(step.get("label") or role.replace("_", " ").title())[:80],
            }
        )
    return cleaned


def find_workflow(
    db: Session, company_id: str, entity_type: str, amount: Decimal
) -> Optional[ApprovalWorkflow]:
    workflows = db.scalars(
        select(ApprovalWorkflow)
        .where(
            ApprovalWorkflow.company_id == company_id,
            ApprovalWorkflow.entity_type == entity_type,
            ApprovalWorkflow.is_active.is_(True),
        )
        .order_by(ApprovalWorkflow.min_amount.desc())
    ).all()
    for workflow in workflows:
        if amount >= Decimal(workflow.min_amount or 0):
            return workflow
    return None


def _apply_approval(db: Session, entity_type: str, entity_id: str) -> None:
    if entity_type == "expense":
        entity = db.get(Expense, entity_id)
        if entity:
            entity.status = "approved"
            entity.approved_at = datetime.now(timezone.utc)
    elif entity_type == "purchase_request":
        entity = db.get(PurchaseRequest, entity_id)
        if entity:
            entity.status = "approved"
            entity.approved_at = datetime.now(timezone.utc)
    elif entity_type == "lpo":
        entity = db.get(LPO, entity_id)
        if entity:
            entity.status = "approved"
            entity.approved_at = datetime.now(timezone.utc)
            existing = db.scalars(
                select(Commitment).where(Commitment.lpo_id == entity.id)
            ).first()
            if existing is None:
                db.add(
                    Commitment(
                        company_id=entity.company_id,
                        project_id=entity.project_id,
                        supplier_id=entity.supplier_id,
                        lpo_id=entity.id,
                        description=f"{entity.number} — {entity.title}"[:400],
                        amount=entity.total_amount,
                        committed_date=entity.delivery_date or date.today(),
                        status="open",
                    )
                )
            else:
                existing.amount = entity.total_amount
                existing.status = "open"


def _apply_rejection(entity_type: str, entity_id: str, db: Session) -> None:
    model = MODEL_MAP[entity_type]
    entity = db.get(model, entity_id)
    if entity:
        entity.status = "rejected"


def submit_for_approval(
    db: Session,
    *,
    company_id: str,
    user_id: str,
    entity_type: str,
    entity_id: str,
    project_id: Optional[str],
    amount,
    ip: str = "",
) -> Optional[ApprovalRequest]:
    """Create an approval request, or auto-approve when no workflow applies."""
    amount = Decimal(str(amount or 0))
    existing = db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.company_id == company_id,
            ApprovalRequest.entity_type == entity_type,
            ApprovalRequest.entity_id == entity_id,
            ApprovalRequest.status == "pending",
        )
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="This item is already awaiting approval")

    workflow = find_workflow(db, company_id, entity_type, amount)
    if workflow is None:
        _apply_approval(db, entity_type, entity_id)
        audit.record(
            db,
            company_id,
            user_id,
            f"{entity_type}.auto_approved",
            entity_type,
            entity_id,
            {"amount": str(amount)},
            ip,
        )
        return None

    request = ApprovalRequest(
        company_id=company_id,
        workflow_id=workflow.id,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        amount=amount,
        status="pending",
        current_step=1,
        steps_snapshot=workflow.steps,
        requested_by=user_id,
    )
    db.add(request)
    db.flush()
    audit.record(
        db,
        company_id,
        user_id,
        f"{entity_type}.submitted",
        entity_type,
        entity_id,
        {"approval_request_id": request.id, "workflow": workflow.name},
        ip,
    )
    return request


def current_step(request: ApprovalRequest) -> Optional[dict]:
    steps = request.steps_snapshot or []
    if 1 <= request.current_step <= len(steps):
        return steps[request.current_step - 1]
    return None


def act(
    db: Session,
    *,
    company_id: str,
    actor_id: str,
    actor_role: str,
    request: ApprovalRequest,
    decision: str,
    comment: str = "",
    ip: str = "",
) -> ApprovalRequest:
    if request.company_id != company_id:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if request.status != "pending":
        raise HTTPException(status_code=409, detail="This approval request is already closed")
    step = current_step(request)
    if step is None:
        raise HTTPException(status_code=409, detail="Approval workflow is misconfigured")
    if decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="Decision must be approved or rejected")
    required_role = step.get("role")
    override = actor_role in ("owner", "admin") and actor_role != required_role
    if actor_role != required_role and not override:
        raise HTTPException(
            status_code=403,
            detail=f"This step must be approved by {required_role.replace('_', ' ')}",
        )

    action_comment = comment.strip()[:2000]
    if override:
        action_comment = (action_comment + f"\n[Owner/admin override by {actor_role}]").strip()

    db.add(
        ApprovalAction(
            company_id=company_id,
            approval_request_id=request.id,
            step=request.current_step,
            actor_id=actor_id,
            decision=decision,
            comment=action_comment,
        )
    )

    if decision == "rejected":
        request.status = "rejected"
        request.completed_at = datetime.now(timezone.utc)
        _apply_rejection(request.entity_type, request.entity_id, db)
    else:
        steps = request.steps_snapshot or []
        if request.current_step >= len(steps):
            request.status = "approved"
            request.completed_at = datetime.now(timezone.utc)
            _apply_approval(db, request.entity_type, request.entity_id)
        else:
            request.current_step += 1

    audit.record(
        db,
        company_id,
        actor_id,
        f"approval.{decision}",
        request.entity_type,
        request.entity_id,
        {"approval_request_id": request.id, "step": request.current_step, "override": override},
        ip,
    )
    return request


def entity_summary(db: Session, request: ApprovalRequest) -> dict:
    model = MODEL_MAP.get(request.entity_type)
    entity = db.get(model, request.entity_id) if model else None
    label = ""
    reference = ""
    if isinstance(entity, Expense):
        label, reference = entity.description, entity.reference
    elif isinstance(entity, PurchaseRequest):
        label, reference = entity.title, entity.number
    elif isinstance(entity, LPO):
        label, reference = entity.title, entity.number
    step = current_step(request)
    return {
        "label": label,
        "reference": reference,
        "current_role": step.get("role") if step else None,
        "current_role_label": (step.get("label") if step else None),
    }
