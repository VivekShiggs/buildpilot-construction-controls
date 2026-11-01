from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session


def next_number(db: Session, model, company_id: str, prefix: str) -> str:
    year = date.today().year
    stem = f"{prefix}-{year}-"
    rows = db.scalars(
        select(model.number).where(
            model.company_id == company_id, model.number.like(f"{stem}%")
        )
    ).all()
    highest = 0
    for number in rows:
        try:
            highest = max(highest, int(str(number).rsplit("-", 1)[-1]))
        except (ValueError, IndexError):
            continue
    return f"{stem}{highest + 1:04d}"
