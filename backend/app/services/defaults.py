from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from ..models import ApprovalWorkflow


DEFAULT_WORKFLOWS = [
    {
        "name": "Expense approval",
        "entity_type": "expense",
        "min_amount": Decimal("5000"),
        "steps": [
            {"order": 1, "role": "project_manager", "label": "Project manager"},
            {"order": 2, "role": "finance", "label": "Finance"},
        ],
    },
    {
        "name": "Purchase request approval",
        "entity_type": "purchase_request",
        "min_amount": Decimal("5000"),
        "steps": [
            {"order": 1, "role": "project_manager", "label": "Project manager"},
            {"order": 2, "role": "finance", "label": "Finance"},
        ],
    },
    {
        "name": "LPO approval",
        "entity_type": "lpo",
        "min_amount": Decimal("5000"),
        "steps": [
            {"order": 1, "role": "project_manager", "label": "Project manager"},
            {"order": 2, "role": "finance", "label": "Finance"},
        ],
    },
]


def create_default_workflows(db: Session, company_id: str) -> None:
    for spec in DEFAULT_WORKFLOWS:
        db.add(
            ApprovalWorkflow(
                company_id=company_id,
                name=spec["name"],
                entity_type=spec["entity_type"],
                min_amount=spec["min_amount"],
                steps=spec["steps"],
                is_active=True,
            )
        )
