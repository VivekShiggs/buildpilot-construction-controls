from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models import AuditLog


def record(
    db: Session,
    company_id: str,
    user_id: Optional[str],
    action: str,
    entity_type: str = "",
    entity_id: Optional[str] = None,
    detail: Optional[dict] = None,
    ip: str = "",
) -> AuditLog:
    entry = AuditLog(
        company_id=company_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
        ip=ip,
    )
    db.add(entry)
    return entry
