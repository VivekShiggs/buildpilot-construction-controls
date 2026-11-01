from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List

from sqlalchemy import select

from .database import SessionLocal, init_db
from .models import (
    ApprovalRequest,
    Budget,
    BudgetItem,
    Commitment,
    Company,
    Document,
    Expense,
    LPO,
    LPOItem,
    Membership,
    Project,
    PurchaseRequest,
    PurchaseRequestItem,
    SiteReport,
    Supplier,
    Task,
    User,
)
from .security import hash_password
from .services import approvals, audit, finance, storage
from .services.defaults import create_default_workflows
from .services.numbering import next_number

DEMO_SLUG = "northline-construction"
DEMO_PASSWORD = "DemoPass123!"

DEMO_USERS = [
    ("owner@buildpilot.dev", "Amara Okafor", "owner"),
    ("pm@buildpilot.dev", "Daniel Mensah", "project_manager"),
    ("finance@buildpilot.dev", "Priya Raman", "finance"),
    ("procurement@buildpilot.dev", "Lucas Silva", "procurement"),
    ("site@buildpilot.dev", "Mia Chen", "site_engineer"),
    ("viewer@buildpilot.dev", "Noah Williams", "viewer"),
]


def _month_shift(anchor: date, months: int) -> date:
    year = anchor.year + (anchor.month - 1 + months) // 12
    month = (anchor.month - 1 + months) % 12 + 1
    return date(year, month, min(anchor.day, 28))


def seed_demo(force: bool = False) -> dict:
    init_db()
    db = SessionLocal()
    try:
        existing = db.scalars(select(Company).where(Company.slug == DEMO_SLUG)).first()
        if existing and not force:
            return {"created": False, "message": "Demo company already exists"}
        if existing and force:
            db.delete(existing)
            db.commit()

        today = date.today()
        owner = User(
            email=DEMO_USERS[0][0],
            full_name=DEMO_USERS[0][1],
            password_hash=hash_password(DEMO_PASSWORD),
        )
        company = Company(
            name="Northline Construction",
            slug=DEMO_SLUG,
            currency="USD",
            country="United States",
            timezone="UTC",
            settings={"working_week": "mon-fri"},
        )
        db.add_all([company, owner])
        db.flush()
        users: List[User] = [owner]
        db.add(Membership(company_id=company.id, user_id=owner.id, role="owner"))
        for email, name, role in DEMO_USERS[1:]:
            user = User(
                email=email,
                full_name=name,
                password_hash=hash_password(DEMO_PASSWORD),
            )
            db.add(user)
            db.flush()
            db.add(Membership(company_id=company.id, user_id=user.id, role=role))
            users.append(user)
        create_default_workflows(db, company.id)
        db.flush()
        owner, pm, finance_user, procurement_user, site_user, viewer = users

        projects = [
            Project(
                company_id=company.id,
                code="RIV-001",
                name="Riverside Residences",
                description="Two residential blocks with 96 apartments, podium parking and landscaped courtyard.",
                client_name="Riverside Living LLC",
                location="Portland, OR",
                status="active",
                start_date=_month_shift(today, -10),
                end_date=_month_shift(today, 14),
                contract_value=Decimal("14800000"),
                progress=42.0,
                currency="USD",
                created_by=owner.id,
            ),
            Project(
                company_id=company.id,
                code="HBR-002",
                name="Harbour Point Offices",
                description="Grade A office fit-out and extension with a new glazed atrium.",
                client_name="Harbour Point Partners",
                location="Seattle, WA",
                status="active",
                start_date=_month_shift(today, -7),
                end_date=_month_shift(today, 9),
                contract_value=Decimal("9200000"),
                progress=68.0,
                currency="USD",
                created_by=owner.id,
            ),
            Project(
                company_id=company.id,
                code="CIV-003",
                name="Civic Library Upgrade",
                description="Seismic strengthening, reading rooms and public realm improvements.",
                client_name="City of Beaverton",
                location="Beaverton, OR",
                status="planning",
                start_date=_month_shift(today, 2),
                end_date=_month_shift(today, 20),
                contract_value=Decimal("3150000"),
                progress=8.0,
                currency="USD",
                created_by=pm.id,
            ),
        ]
        db.add_all(projects)
        db.flush()

        suppliers = [
            Supplier(
                company_id=company.id,
                name="Cascade Concrete Co.",
                contact_name="Elena Park",
                email="orders@cascadeconcrete.example",
                phone="+1 503 555 0142",
                address="1200 NW Industrial St, Portland, OR",
                category="Concrete",
                tax_id="US-CC-4412",
                rating=5,
            ),
            Supplier(
                company_id=company.id,
                name="Northwest Steel Supply",
                contact_name="Marcus Hill",
                email="sales@nwsteel.example",
                phone="+1 206 555 0188",
                address="88 Terminal Way, Seattle, WA",
                category="Steel",
                tax_id="US-NS-2290",
                rating=4,
            ),
            Supplier(
                company_id=company.id,
                name="Evergreen MEP Services",
                contact_name="Sofia Alvarez",
                email="projects@evergreenmep.example",
                phone="+1 503 555 0110",
                address="45 River Rd, Portland, OR",
                category="MEP",
                rating=4,
            ),
            Supplier(
                company_id=company.id,
                name="Summit Plant Hire",
                contact_name="Tom Becker",
                email="hire@summitplant.example",
                phone="+1 425 555 0166",
                address="9 Depot Lane, Bellevue, WA",
                category="Equipment hire",
                rating=3,
            ),
            Supplier(
                company_id=company.id,
                name="Harbor Logistics Group",
                contact_name="Grace Kim",
                email="dispatch@harborlogistics.example",
                phone="+1 206 555 0123",
                address="300 Port Ave, Seattle, WA",
                category="Logistics",
                rating=4,
            ),
            Supplier(
                company_id=company.id,
                name="Willamette Interiors",
                contact_name="Ben Carter",
                email="hello@willametteinteriors.example",
                phone="+1 503 555 0175",
                address="77 Craft St, Portland, OR",
                category="Subcontractors",
                rating=5,
            ),
        ]
        db.add_all(suppliers)
        db.flush()

        # Budgets & BOQ for the two active projects
        boq_specs = [
            ("01.10", "Site establishment and hoarding", "Preliminaries", "sum", 1, 185000),
            ("02.10", "Bulk excavation and disposal", "Groundworks", "m3", 4800, 42),
            ("03.10", "Reinforced concrete foundations", "Concrete", "m3", 1250, 285),
            ("03.20", "Concrete frame and slabs", "Concrete", "m3", 2100, 340),
            ("04.10", "Structural steelwork", "Steel", "t", 320, 2850),
            ("05.10", "Facade and glazing package", "Envelope", "m2", 4200, 410),
            ("06.10", "Mechanical services", "MEP", "sum", 1, 1450000),
            ("06.20", "Electrical services", "MEP", "sum", 1, 980000),
            ("07.10", "Plasterboard and finishes", "Finishes", "m2", 12500, 68),
            ("08.10", "Landscaping and externals", "Externals", "sum", 1, 420000),
        ]
        for project, factor in ((projects[0], Decimal("1")), (projects[1], Decimal("0.62"))):
            budget = Budget(
                company_id=company.id,
                project_id=project.id,
                name=f"{project.name} — Main construction budget",
                version="v1",
                status="approved",
                contingency_pct=5.0,
                created_by=finance_user.id,
            )
            db.add(budget)
            db.flush()
            for index, (code, description, category, unit, quantity, rate) in enumerate(boq_specs, 1):
                qty = Decimal(str(quantity))
                unit_rate = finance.quantize(Decimal(str(rate)) * factor)
                db.add(
                    BudgetItem(
                        company_id=company.id,
                        budget_id=budget.id,
                        code=code,
                        description=description,
                        category=category,
                        unit=unit,
                        quantity=qty,
                        rate=unit_rate,
                        amount=finance.quantize(qty * unit_rate),
                        sort_order=index,
                    )
                )
            db.flush()
            db.refresh(budget)
            finance.recalc_budget(budget)

        expenses = [
            ("Groundworks subcontractor valuation 3", "Subcontractors", 186400, -1, "approved", suppliers[0]),
            ("Concrete supply — Level 2 slab", "Materials", 92400, -1, "paid", suppliers[0]),
            ("Structural steel delivery", "Materials", 148750, -2, "approved", suppliers[1]),
            ("Tower crane hire — month 4", "Equipment", 38500, -2, "paid", suppliers[3]),
            ("Mechanical first fix progress claim", "Subcontractors", 212000, -3, "approved", suppliers[2]),
            ("Site power and utilities", "General", 12800, -3, "paid", suppliers[2]),
            ("Glazing package deposit", "Materials", 96500, -4, "approved", suppliers[5]),
            ("Waste removal and skips", "General", 8400, -4, "paid", suppliers[4]),
            ("Site security services", "General", 15600, -5, "approved", suppliers[4]),
            ("Excavation plant hire", "Equipment", 27400, -5, "paid", suppliers[3]),
            ("Design coordination fees", "Professional fees", 42000, -2, "submitted", None),
            ("Temporary works review", "Professional fees", 6800, -1, "draft", None),
        ]
        for description, category, amount, month_offset, status, supplier in expenses:
            expense = Expense(
                company_id=company.id,
                project_id=projects[0].id,
                supplier_id=supplier.id if supplier else None,
                description=description,
                category=category,
                amount=Decimal(str(amount)),
                expense_date=_month_shift(today, month_offset),
                status=status,
                reference=f"INV-{abs(month_offset)}-{abs(hash(description)) % 9000 + 1000}",
                created_by=finance_user.id,
                approved_at=datetime.now(timezone.utc) if status in ("approved", "paid") else None,
            )
            db.add(expense)
        db.flush()

        # One submitted expense goes through the demo approval workflow.
        submitted_expense = db.scalars(
            select(Expense).where(
                Expense.company_id == company.id,
                Expense.status == "submitted",
                Expense.project_id == projects[0].id,
            )
        ).first()
        if submitted_expense:
            approvals.submit_for_approval(
                db,
                company_id=company.id,
                user_id=finance_user.id,
                entity_type="expense",
                entity_id=submitted_expense.id,
                project_id=submitted_expense.project_id,
                amount=submitted_expense.amount,
            )

        db.add_all(
            [
                Commitment(
                    company_id=company.id,
                    project_id=projects[0].id,
                    supplier_id=suppliers[2].id,
                    description="Mechanical and electrical package — balance to complete",
                    amount=Decimal("848000"),
                    committed_date=_month_shift(today, 2),
                    status="open",
                ),
                Commitment(
                    company_id=company.id,
                    project_id=projects[1].id,
                    supplier_id=suppliers[1].id,
                    description="Atrium steel and connections",
                    amount=Decimal("386000"),
                    committed_date=_month_shift(today, 1),
                    status="partially_invoiced",
                ),
            ]
        )

        task_specs = [
            ("Riverside Residences", "Complete Level 3 slab pour", pm.id, "in_progress", "high", 60, -2),
            ("Riverside Residences", "Inspect facade mock-up", site_user.id, "todo", "medium", 40, 3),
            ("Riverside Residences", "Update procurement schedule", procurement_user.id, "in_progress", "medium", 45, 5),
            ("Riverside Residences", "Reconcile concrete deliveries", finance_user.id, "blocked", "high", 20, -1),
            ("Riverside Residences", "Issue revised drainage drawing", site_user.id, "done", "medium", 100, -4),
            ("Harbour Point Offices", "Snag atrium glazing", site_user.id, "in_progress", "critical", 70, 2),
            ("Harbour Point Offices", "Close out mechanical commissioning", pm.id, "todo", "high", 10, 8),
            ("Harbour Point Offices", "Finalise O&M manuals", viewer.id, "todo", "low", 0, 12),
            ("Harbour Point Offices", "Review variation VO-014", finance_user.id, "in_progress", "high", 35, 1),
            ("Civic Library Upgrade", "Submit building permit package", pm.id, "todo", "critical", 25, 6),
            ("Civic Library Upgrade", "Appoint structural engineer", procurement_user.id, "todo", "high", 0, 9),
            ("Civic Library Upgrade", "Community consultation #2", owner.id, "done", "medium", 100, -6),
            ("Riverside Residences", "Monthly cost report", finance_user.id, "todo", "medium", 0, 4),
            ("Harbour Point Offices", "Update site safety plan", site_user.id, "done", "high", 100, -3),
        ]
        for project_name, title, assignee, status, priority, progress, due_offset in task_specs:
            project = next(p for p in projects if p.name == project_name)
            db.add(
                Task(
                    company_id=company.id,
                    project_id=project.id,
                    title=title,
                    description="",
                    assignee_id=assignee,
                    status=status,
                    priority=priority,
                    progress=progress,
                    due_date=today + timedelta(days=due_offset),
                    created_by=pm.id,
                    completed_at=datetime.now(timezone.utc) if status == "done" else None,
                )
            )

        # Purchase requests: one pending approval, one approved
        pr = PurchaseRequest(
            company_id=company.id,
            project_id=projects[0].id,
            number=next_number(db, PurchaseRequest, company.id, "PR"),
            title="Level 4 reinforcement and formwork",
            justification="Required to maintain the structural programme for block A.",
            required_by=today + timedelta(days=14),
            status="submitted",
            requested_by=site_user.id,
        )
        db.add(pr)
        db.flush()
        db.add_all(
            [
                PurchaseRequestItem(
                    company_id=company.id,
                    purchase_request_id=pr.id,
                    description="Reinforcement steel B500B, cut and bent",
                    unit="t",
                    quantity=Decimal("84"),
                    estimated_unit_price=Decimal("1180"),
                    amount=Decimal("99120"),
                    sort_order=1,
                ),
                PurchaseRequestItem(
                    company_id=company.id,
                    purchase_request_id=pr.id,
                    description="Formwork panels and props hire",
                    unit="week",
                    quantity=Decimal("6"),
                    estimated_unit_price=Decimal("4200"),
                    amount=Decimal("25200"),
                    sort_order=2,
                ),
            ]
        )
        db.flush()
        db.refresh(pr)
        approvals.submit_for_approval(
            db,
            company_id=company.id,
            user_id=site_user.id,
            entity_type="purchase_request",
            entity_id=pr.id,
            project_id=pr.project_id,
            amount=sum(Decimal(i.amount) for i in pr.items),
        )

        approved_pr = PurchaseRequest(
            company_id=company.id,
            project_id=projects[1].id,
            number=next_number(db, PurchaseRequest, company.id, "PR"),
            title="Atrium glazing sealant package",
            justification="Specialist sealant required for the glazed atrium.",
            required_by=today + timedelta(days=7),
            status="approved",
            requested_by=procurement_user.id,
            approved_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
        db.add(approved_pr)
        db.flush()
        db.add(
            PurchaseRequestItem(
                company_id=company.id,
                purchase_request_id=approved_pr.id,
                description="Structural silicone and weather sealant",
                unit="lot",
                quantity=Decimal("1"),
                estimated_unit_price=Decimal("18200"),
                amount=Decimal("18200"),
                sort_order=1,
            )
        )

        # Issued LPO with a linked commitment
        lpo = LPO(
            company_id=company.id,
            project_id=projects[1].id,
            supplier_id=suppliers[5].id,
            number=next_number(db, LPO, company.id, "LPO"),
            title="Atrium interior finishes package",
            notes="Supply and install lobby and atrium finishes per specification.",
            delivery_date=today + timedelta(days=21),
            status="issued",
            tax_rate=8.0,
            created_by=procurement_user.id,
            approved_at=datetime.now(timezone.utc) - timedelta(days=5),
            issued_at=datetime.now(timezone.utc) - timedelta(days=4),
        )
        db.add(lpo)
        db.flush()
        lpo_items = [
            LPOItem(
                company_id=company.id,
                lpo_id=lpo.id,
                description="Lobby stone flooring",
                unit="m2",
                quantity=Decimal("420"),
                unit_price=Decimal("145"),
                amount=Decimal("60900"),
                sort_order=1,
            ),
            LPOItem(
                company_id=company.id,
                lpo_id=lpo.id,
                description="Atrium feature ceiling",
                unit="m2",
                quantity=Decimal("260"),
                unit_price=Decimal("210"),
                amount=Decimal("54600"),
                sort_order=2,
            ),
            LPOItem(
                company_id=company.id,
                lpo_id=lpo.id,
                description="Joinery and reception desk",
                unit="sum",
                quantity=Decimal("1"),
                unit_price=Decimal("38400"),
                amount=Decimal("38400"),
                sort_order=3,
            ),
        ]
        db.add_all(lpo_items)
        db.flush()
        db.refresh(lpo)
        subtotal = sum((Decimal(item.amount) for item in lpo.items), Decimal("0"))
        lpo.subtotal = finance.quantize(subtotal)
        lpo.tax_amount = finance.quantize(subtotal * Decimal("0.08"))
        lpo.total_amount = finance.quantize(lpo.subtotal + lpo.tax_amount)
        db.add(
            Commitment(
                company_id=company.id,
                project_id=projects[1].id,
                supplier_id=suppliers[5].id,
                lpo_id=lpo.id,
                description=f"{lpo.number} — {lpo.title}"[:400],
                amount=lpo.total_amount,
                committed_date=lpo.delivery_date or today,
                status="open",
            )
        )

        # A second LPO awaiting approval
        pending_lpo = LPO(
            company_id=company.id,
            project_id=projects[0].id,
            supplier_id=suppliers[3].id,
            number=next_number(db, LPO, company.id, "LPO"),
            title="Telehandler and scissor lift hire — 8 weeks",
            notes="Includes operator training and monthly servicing.",
            delivery_date=today + timedelta(days=10),
            status="submitted",
            tax_rate=0.0,
            created_by=procurement_user.id,
        )
        db.add(pending_lpo)
        db.flush()
        db.add(
            LPOItem(
                company_id=company.id,
                lpo_id=pending_lpo.id,
                description="Telehandler 4t with operator",
                unit="week",
                quantity=Decimal("8"),
                unit_price=Decimal("1850"),
                amount=Decimal("14800"),
                sort_order=1,
            )
        )
        db.flush()
        db.refresh(pending_lpo)
        pending_lpo.subtotal = Decimal("14800")
        pending_lpo.total_amount = Decimal("14800")
        approvals.submit_for_approval(
            db,
            company_id=company.id,
            user_id=procurement_user.id,
            entity_type="lpo",
            entity_id=pending_lpo.id,
            project_id=pending_lpo.project_id,
            amount=pending_lpo.total_amount,
        )

        report_specs = [
            ("Riverside Residences", -1, "Clear, 18°C", 64, 44.0, "Level 3 slab reinforcement 80% complete. Concrete pump booked for Thursday.", "Minor delay on rebar delivery; mitigation agreed with supplier."),
            ("Riverside Residences", -2, "Light rain", 48, 42.0, "Formwork struck on Level 2. Facade mock-up installed for review.", "Rain stopped external works for 3 hours."),
            ("Harbour Point Offices", -1, "Overcast", 31, 68.0, "Atrium glazing complete. Snagging walk with client scheduled Friday.", "Two damaged glazing units to be replaced."),
            ("Harbour Point Offices", -4, "Clear, 21°C", 36, 65.0, "Mechanical commissioning started on levels 2–4.", ""),
            ("Civic Library Upgrade", -3, "Clear, 16°C", 8, 8.0, "Topographic survey completed. Permit package in progress.", "Heritage review may extend the permit timeline."),
        ]
        for project_name, day_offset, weather, workforce, progress, completed, issues in report_specs:
            project = next(p for p in projects if p.name == project_name)
            db.add(
                SiteReport(
                    company_id=company.id,
                    project_id=project.id,
                    report_date=today + timedelta(days=day_offset),
                    weather=weather,
                    workforce_count=workforce,
                    work_completed=completed,
                    issues=issues,
                    materials="Concrete, reinforcement, glazing units",
                    progress_percent=progress,
                    created_by=site_user.id,
                )
            )

        # Building massing for the 3D viewer
        projects[0].building_model = {
            "name": "Riverside Residences — Block A",
            "notes": "Concept massing. Ground floor podium with five residential levels.",
            "floors": [
                {"name": f"Level {i}", "elevation": round(i * 3.2, 1), "width": 32 - i * 1.2, "depth": 20 - i * 0.8, "height": 3.2, "color": "#c9b79b" if i % 2 == 0 else "#b9a68a"}
                for i in range(6)
            ],
        }

        db.flush()

        # Private demo documents
        demo_docs = [
            ("Riverside — site safety plan.txt", "Safety", "Site safety plan\nRevision 4\nEmergency assembly point: north gate.\n", "text/plain"),
            ("Harbour Point — inspection report.txt", "Inspection", "Inspection report\nAtrium glazing: accepted with two snags.\n", "text/plain"),
            ("Riverside — monthly cost report.txt", "Financial", "Monthly cost report\nBudget utilisation tracked against approved BOQ.\n", "text/plain"),
        ]
        for name, category, body, content_type in demo_docs:
            key, safe_name, size, checksum = storage.save_upload(company.id, name, body.encode("utf-8"))
            db.add(
                Document(
                    company_id=company.id,
                    project_id=projects[0].id,
                    name=safe_name,
                    category=category,
                    content_type=content_type,
                    size_bytes=size,
                    storage_key=key,
                    checksum=checksum,
                    uploaded_by=pm.id,
                )
            )

        audit.record(
            db,
            company.id,
            owner.id,
            "demo.seeded",
            "company",
            company.id,
            {"projects": len(projects)},
        )

        db.commit()
        return {
            "created": True,
            "company": company.name,
            "slug": company.slug,
            "password": DEMO_PASSWORD,
            "users": [{"email": email, "role": role} for email, _, role in DEMO_USERS],
            "projects": [p.name for p in projects],
        }
    finally:
        db.close()


if __name__ == "__main__":
    import json

    print(json.dumps(seed_demo(), indent=2))
