from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Budget, Commitment, Expense, Project

ZERO = Decimal("0.00")


def quantize(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def recalc_budget(budget: Budget) -> None:
    subtotal = sum((Decimal(item.amount or 0) for item in budget.items), ZERO)
    contingency = subtotal * Decimal(str(budget.contingency_pct or 0)) / Decimal("100")
    budget.total_amount = quantize(subtotal + contingency)


def active_budget(db: Session, company_id: str, project_id: str) -> Optional[Budget]:
    approved = db.scalars(
        select(Budget)
        .where(
            Budget.company_id == company_id,
            Budget.project_id == project_id,
            Budget.status == "approved",
        )
        .order_by(Budget.created_at.desc())
    ).first()
    if approved:
        return approved
    return db.scalars(
        select(Budget)
        .where(Budget.company_id == company_id, Budget.project_id == project_id)
        .order_by(Budget.created_at.desc())
    ).first()


def project_totals(db: Session, company_id: str, project_id: str) -> Dict:
    budget = active_budget(db, company_id, project_id)
    budget_total = quantize(budget.total_amount) if budget else ZERO

    actual = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.company_id == company_id,
            Expense.project_id == project_id,
            Expense.status.in_(["approved", "paid"]),
        )
    )
    committed = db.scalar(
        select(func.coalesce(func.sum(Commitment.amount), 0)).where(
            Commitment.company_id == company_id,
            Commitment.project_id == project_id,
            Commitment.status.in_(["open", "partially_invoiced"]),
        )
    )
    pending = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.company_id == company_id,
            Expense.project_id == project_id,
            Expense.status == "submitted",
        )
    )
    actual = quantize(actual)
    committed = quantize(committed)
    pending = quantize(pending)
    available = budget_total - actual - committed
    utilisation = float((actual + committed) / budget_total * 100) if budget_total else 0.0

    return {
        "budget_id": budget.id if budget else None,
        "budget_name": budget.name if budget else None,
        "budget_total": budget_total,
        "actual_spend": actual,
        "committed": committed,
        "pending_expenses": pending,
        "available": available,
        "utilisation_pct": round(utilisation, 1),
        "forecast_final_cost": quantize(actual + committed + max(available, ZERO)),
        "variance": quantize(budget_total - (actual + committed)) if budget_total else ZERO,
    }


def monthly_series(months_back: int = 5, months_forward: int = 6) -> List[date]:
    today = date.today()
    start = date(today.year, today.month, 1)
    for _ in range(months_back):
        start = date(start.year - 1, 12, 1) if start.month == 1 else date(start.year, start.month - 1, 1)
    points: List[date] = []
    cursor = start
    for _ in range(months_back + 1 + months_forward):
        points.append(cursor)
        cursor = date(cursor.year + 1, 1, 1) if cursor.month == 12 else date(cursor.year, cursor.month + 1, 1)
    return points


def _add_month(month: date, count: int) -> date:
    year = month.year + (month.month - 1 + count) // 12
    m = (month.month - 1 + count) % 12 + 1
    return date(year, m, 1)


def forecast(db: Session, company_id: str, project_id: str) -> Dict:
    totals = project_totals(db, company_id, project_id)
    today = date.today()
    current = date(today.year, today.month, 1)

    expense_rows = db.execute(
        select(Expense.expense_date, Expense.amount).where(
            Expense.company_id == company_id,
            Expense.project_id == project_id,
            Expense.status.in_(["approved", "paid"]),
        )
    ).all()
    commitment_rows = db.execute(
        select(Commitment.committed_date, Commitment.amount).where(
            Commitment.company_id == company_id,
            Commitment.project_id == project_id,
            Commitment.status.in_(["open", "partially_invoiced"]),
        )
    ).all()

    actual_by_month: Dict[str, Decimal] = {}
    for row_date, amount in expense_rows:
        key = row_date.strftime("%Y-%m")
        actual_by_month[key] = actual_by_month.get(key, ZERO) + Decimal(amount or 0)

    committed_by_month: Dict[str, Decimal] = {}
    for row_date, amount in commitment_rows:
        key = row_date.strftime("%Y-%m")
        committed_by_month[key] = committed_by_month.get(key, ZERO) + Decimal(amount or 0)

    remaining = max(totals["budget_total"] - totals["actual_spend"] - totals["committed"], ZERO)
    spread = quantize(remaining / Decimal("6")) if remaining else ZERO
    points = monthly_series()
    series = []
    cumulative = ZERO
    for point in points:
        key = point.strftime("%Y-%m")
        actual = quantize(actual_by_month.get(key, ZERO)) if point <= current else ZERO
        committed = quantize(committed_by_month.get(key, ZERO))
        forecast_amount = ZERO
        if point > current:
            forecast_amount = committed + spread
        elif point == current:
            forecast_amount = committed
        projected = actual + forecast_amount
        cumulative += projected
        series.append(
            {
                "month": key,
                "actual": actual,
                "committed": committed,
                "forecast": quantize(forecast_amount),
                "projected_total": quantize(projected),
                "cumulative": quantize(cumulative),
            }
        )

    by_category = [
        {
            "category": category or "Uncategorised",
            "amount": quantize(amount),
        }
        for category, amount in db.execute(
            select(Expense.category, func.sum(Expense.amount))
            .where(
                Expense.company_id == company_id,
                Expense.project_id == project_id,
                Expense.status.in_(["approved", "paid"]),
            )
            .group_by(Expense.category)
            .order_by(func.sum(Expense.amount).desc())
        ).all()
    ]

    return {
        "totals": {k: (float(v) if isinstance(v, Decimal) else v) for k, v in totals.items()},
        "series": [
            {
                **row,
                "actual": float(row["actual"]),
                "committed": float(row["committed"]),
                "forecast": float(row["forecast"]),
                "projected_total": float(row["projected_total"]),
                "cumulative": float(row["cumulative"]),
            }
            for row in series
        ],
        "by_category": [{"category": c["category"], "amount": float(c["amount"])} for c in by_category],
    }


def company_summary(db: Session, company_id: str) -> Dict:
    projects = db.scalars(
        select(Project).where(Project.company_id == company_id)
    ).all()
    budget = ZERO
    actual = ZERO
    committed = ZERO
    for project in projects:
        totals = project_totals(db, company_id, project.id)
        budget += totals["budget_total"]
        actual += totals["actual_spend"]
        committed += totals["committed"]
    return {
        "contract_value": quantize(
            sum((Decimal(p.contract_value or 0) for p in projects), ZERO)
        ),
        "budget": quantize(budget),
        "actual": quantize(actual),
        "committed": quantize(committed),
        "available": quantize(budget - actual - committed),
    }
