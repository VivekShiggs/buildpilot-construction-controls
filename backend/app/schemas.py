from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["owner", "admin", "project_manager", "finance", "procurement", "site_engineer", "viewer"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- #
# Auth & companies
# --------------------------------------------------------------------------- #
class RegisterIn(StrictModel):
    company_name: str = Field(min_length=2, max_length=160)
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    country: str = Field(default="", max_length=80)
    company_slug: Optional[str] = Field(default=None, max_length=60)


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordIn(StrictModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class UserOut(ORMModel):
    id: str
    email: str
    full_name: str
    phone: str
    is_active: bool
    created_at: datetime


class CompanyOut(ORMModel):
    id: str
    name: str
    slug: str
    currency: str
    country: str
    timezone: str
    created_at: datetime


class MembershipOut(ORMModel):
    id: str
    company_id: str
    role: str
    status: str
    company_name: str = ""


class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    memberships: List[MembershipOut]
    active_company_id: Optional[str] = None


class MeOut(BaseModel):
    user: UserOut
    memberships: List[MembershipOut]
    active_company: Optional[CompanyOut] = None
    role: Optional[str] = None
    role_label: Optional[str] = None
    permissions: List[str] = []


class CompanyUpdate(StrictModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    country: Optional[str] = Field(default=None, max_length=80)
    timezone: Optional[str] = Field(default=None, max_length=64)


class MemberOut(BaseModel):
    id: str
    user_id: str
    email: str
    full_name: str
    role: str
    role_label: str
    status: str
    created_at: datetime
    is_you: bool = False


class MemberUpdate(StrictModel):
    role: Role


class InviteIn(StrictModel):
    email: EmailStr
    role: Role


class InvitationOut(BaseModel):
    id: str
    email: str
    role: str
    status: str
    expires_at: datetime
    created_at: datetime
    invite_token: Optional[str] = None
    invited_by_name: Optional[str] = None


class InvitationPreview(BaseModel):
    company_name: str
    email: str
    role: str
    valid: bool
    reason: Optional[str] = None


class AcceptInvitationIn(StrictModel):
    token: str = Field(min_length=20)
    full_name: Optional[str] = Field(default=None, max_length=160)
    password: Optional[str] = Field(default=None, min_length=10, max_length=128)


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
ProjectStatus = Literal["planning", "active", "on_hold", "completed", "cancelled"]


class ProjectIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=5000)
    client_name: str = Field(default="", max_length=160)
    location: str = Field(default="", max_length=200)
    status: ProjectStatus = "planning"
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    contract_value: float = Field(default=0, ge=0)
    progress: float = Field(default=0, ge=0, le=100)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)


class ProjectUpdate(StrictModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    code: Optional[str] = Field(default=None, min_length=1, max_length=40)
    description: Optional[str] = Field(default=None, max_length=5000)
    client_name: Optional[str] = Field(default=None, max_length=160)
    location: Optional[str] = Field(default=None, max_length=200)
    status: Optional[ProjectStatus] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    contract_value: Optional[float] = Field(default=None, ge=0)
    progress: Optional[float] = Field(default=None, ge=0, le=100)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)


class ProjectOut(ORMModel):
    id: str
    code: str
    name: str
    description: str
    client_name: str
    location: str
    status: str
    start_date: Optional[date]
    end_date: Optional[date]
    contract_value: float
    progress: float
    currency: str
    created_at: datetime
    updated_at: datetime


class ProjectMemberIn(StrictModel):
    user_id: str
    project_role: str = Field(default="Team member", max_length=64)


class ProjectMemberOut(BaseModel):
    id: str
    user_id: str
    full_name: str
    email: str
    project_role: str


# --------------------------------------------------------------------------- #
# Tasks
# --------------------------------------------------------------------------- #
TaskStatus = Literal["todo", "in_progress", "blocked", "done"]
Priority = Literal["low", "medium", "high", "critical"]


class TaskIn(StrictModel):
    project_id: str
    title: str = Field(min_length=2, max_length=220)
    description: str = Field(default="", max_length=5000)
    assignee_id: Optional[str] = None
    status: TaskStatus = "todo"
    priority: Priority = "medium"
    due_date: Optional[date] = None
    progress: int = Field(default=0, ge=0, le=100)


class TaskUpdate(StrictModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=220)
    description: Optional[str] = Field(default=None, max_length=5000)
    assignee_id: Optional[str] = None
    status: Optional[TaskStatus] = None
    priority: Optional[Priority] = None
    due_date: Optional[date] = None
    progress: Optional[int] = Field(default=None, ge=0, le=100)


class TaskOut(ORMModel):
    id: str
    project_id: str
    title: str
    description: str
    assignee_id: Optional[str]
    status: str
    priority: str
    due_date: Optional[date]
    progress: int
    created_at: datetime
    updated_at: datetime
    project_name: str = ""
    assignee_name: str = ""


# --------------------------------------------------------------------------- #
# Budgets & BOQ
# --------------------------------------------------------------------------- #
class BudgetIn(StrictModel):
    project_id: str
    name: str = Field(min_length=2, max_length=160)
    version: str = Field(default="v1", max_length=24)
    status: Literal["draft", "approved", "revised"] = "draft"
    contingency_pct: float = Field(default=0, ge=0, le=100)
    notes: str = Field(default="", max_length=3000)


class BudgetUpdate(StrictModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    version: Optional[str] = Field(default=None, max_length=24)
    status: Optional[Literal["draft", "approved", "revised"]] = None
    contingency_pct: Optional[float] = Field(default=None, ge=0, le=100)
    notes: Optional[str] = Field(default=None, max_length=3000)


class BudgetItemIn(StrictModel):
    code: str = Field(default="", max_length=40)
    description: str = Field(min_length=2, max_length=400)
    category: str = Field(default="General", max_length=80)
    unit: str = Field(default="item", max_length=24)
    quantity: float = Field(default=1, gt=0)
    rate: float = Field(default=0, ge=0)


class BudgetItemUpdate(StrictModel):
    code: Optional[str] = Field(default=None, max_length=40)
    description: Optional[str] = Field(default=None, min_length=2, max_length=400)
    category: Optional[str] = Field(default=None, max_length=80)
    unit: Optional[str] = Field(default=None, max_length=24)
    quantity: Optional[float] = Field(default=None, gt=0)
    rate: Optional[float] = Field(default=None, ge=0)


class BudgetItemOut(ORMModel):
    id: str
    budget_id: str
    code: str
    description: str
    category: str
    unit: str
    quantity: float
    rate: float
    amount: float
    sort_order: int


class BudgetOut(ORMModel):
    id: str
    project_id: str
    name: str
    version: str
    status: str
    contingency_pct: float
    total_amount: float
    notes: str
    created_at: datetime
    updated_at: datetime
    project_name: str = ""
    item_count: int = 0


class BudgetDetailOut(BudgetOut):
    items: List[BudgetItemOut] = []


# --------------------------------------------------------------------------- #
# Suppliers, expenses, commitments
# --------------------------------------------------------------------------- #
class SupplierIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    contact_name: str = Field(default="", max_length=160)
    email: Optional[EmailStr] = None
    phone: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=1000)
    category: str = Field(default="General", max_length=80)
    tax_id: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=2000)
    rating: int = Field(default=0, ge=0, le=5)
    is_active: bool = True


class SupplierUpdate(StrictModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=160)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=40)
    address: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[str] = Field(default=None, max_length=80)
    tax_id: Optional[str] = Field(default=None, max_length=60)
    notes: Optional[str] = Field(default=None, max_length=2000)
    rating: Optional[int] = Field(default=None, ge=0, le=5)
    is_active: Optional[bool] = None


class SupplierOut(ORMModel):
    id: str
    name: str
    contact_name: str
    email: str
    phone: str
    address: str
    category: str
    tax_id: str
    notes: str
    rating: int
    is_active: bool
    created_at: datetime
    open_commitments: float = 0


class ExpenseIn(StrictModel):
    project_id: str
    budget_item_id: Optional[str] = None
    supplier_id: Optional[str] = None
    description: str = Field(min_length=2, max_length=400)
    category: str = Field(default="General", max_length=80)
    amount: float = Field(gt=0)
    expense_date: date
    reference: str = Field(default="", max_length=80)


class ExpenseUpdate(StrictModel):
    budget_item_id: Optional[str] = None
    supplier_id: Optional[str] = None
    description: Optional[str] = Field(default=None, min_length=2, max_length=400)
    category: Optional[str] = Field(default=None, max_length=80)
    amount: Optional[float] = Field(default=None, gt=0)
    expense_date: Optional[date] = None
    reference: Optional[str] = Field(default=None, max_length=80)


class ExpenseOut(ORMModel):
    id: str
    project_id: str
    budget_item_id: Optional[str]
    supplier_id: Optional[str]
    description: str
    category: str
    amount: float
    expense_date: date
    status: str
    reference: str
    approved_at: Optional[datetime]
    created_at: datetime
    project_name: str = ""
    supplier_name: str = ""


class ExpenseSubmit(StrictModel):
    pass


class CommitmentIn(StrictModel):
    project_id: str
    supplier_id: Optional[str] = None
    description: str = Field(min_length=2, max_length=400)
    amount: float = Field(gt=0)
    committed_date: date
    status: Literal["open", "partially_invoiced", "closed", "cancelled"] = "open"


class CommitmentUpdate(StrictModel):
    supplier_id: Optional[str] = None
    description: Optional[str] = Field(default=None, min_length=2, max_length=400)
    amount: Optional[float] = Field(default=None, gt=0)
    committed_date: Optional[date] = None
    status: Optional[Literal["open", "partially_invoiced", "closed", "cancelled"]] = None


class CommitmentOut(ORMModel):
    id: str
    project_id: str
    supplier_id: Optional[str]
    lpo_id: Optional[str]
    description: str
    amount: float
    committed_date: date
    status: str
    created_at: datetime
    project_name: str = ""
    supplier_name: str = ""


# --------------------------------------------------------------------------- #
# Procurement
# --------------------------------------------------------------------------- #
class PRItemIn(StrictModel):
    description: str = Field(min_length=2, max_length=400)
    unit: str = Field(default="item", max_length=24)
    quantity: float = Field(default=1, gt=0)
    estimated_unit_price: float = Field(default=0, ge=0)


class PRItemOut(ORMModel):
    id: str
    description: str
    unit: str
    quantity: float
    estimated_unit_price: float
    amount: float


class PurchaseRequestIn(StrictModel):
    project_id: str
    title: str = Field(min_length=2, max_length=220)
    justification: str = Field(default="", max_length=3000)
    required_by: Optional[date] = None
    items: List[PRItemIn] = Field(min_length=1)


class PurchaseRequestUpdate(StrictModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=220)
    justification: Optional[str] = Field(default=None, max_length=3000)
    required_by: Optional[date] = None
    items: Optional[List[PRItemIn]] = Field(default=None, min_length=1)


class PurchaseRequestOut(ORMModel):
    id: str
    project_id: str
    number: str
    title: str
    justification: str
    required_by: Optional[date]
    status: str
    approved_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    total_amount: float = 0
    project_name: str = ""
    item_count: int = 0
    items: List[PRItemOut] = []
    approval_status: Optional[str] = None


class LPOItemIn(StrictModel):
    description: str = Field(min_length=2, max_length=400)
    unit: str = Field(default="item", max_length=24)
    quantity: float = Field(default=1, gt=0)
    unit_price: float = Field(default=0, ge=0)


class LPOItemOut(ORMModel):
    id: str
    description: str
    unit: str
    quantity: float
    unit_price: float
    amount: float


class LPOIn(StrictModel):
    project_id: str
    supplier_id: str
    purchase_request_id: Optional[str] = None
    title: str = Field(min_length=2, max_length=220)
    notes: str = Field(default="", max_length=3000)
    delivery_date: Optional[date] = None
    tax_rate: float = Field(default=0, ge=0, le=100)
    items: List[LPOItemIn] = Field(min_length=1)


class LPOUpdate(StrictModel):
    supplier_id: Optional[str] = None
    title: Optional[str] = Field(default=None, min_length=2, max_length=220)
    notes: Optional[str] = Field(default=None, max_length=3000)
    delivery_date: Optional[date] = None
    tax_rate: Optional[float] = Field(default=None, ge=0, le=100)
    items: Optional[List[LPOItemIn]] = Field(default=None, min_length=1)


class LPOOut(ORMModel):
    id: str
    project_id: str
    supplier_id: str
    purchase_request_id: Optional[str]
    number: str
    title: str
    notes: str
    delivery_date: Optional[date]
    status: str
    subtotal: float
    tax_rate: float
    tax_amount: float
    total_amount: float
    approved_at: Optional[datetime]
    issued_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    project_name: str = ""
    supplier_name: str = ""
    items: List[LPOItemOut] = []
    approval_status: Optional[str] = None


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
class WorkflowStepIn(StrictModel):
    role: Role
    label: str = Field(default="", max_length=80)


class WorkflowIn(StrictModel):
    name: str = Field(min_length=2, max_length=160)
    entity_type: Literal["expense", "purchase_request", "lpo"]
    min_amount: float = Field(default=0, ge=0)
    steps: List[WorkflowStepIn] = Field(min_length=1, max_length=6)


class WorkflowUpdate(StrictModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    entity_type: Optional[Literal["expense", "purchase_request", "lpo"]] = None
    min_amount: Optional[float] = Field(default=None, ge=0)
    steps: Optional[List[WorkflowStepIn]] = Field(default=None, min_length=1, max_length=6)
    is_active: Optional[bool] = None


class WorkflowOut(ORMModel):
    id: str
    name: str
    entity_type: str
    min_amount: float
    steps: List[dict]
    is_active: bool
    created_at: datetime


class ApprovalActionOut(ORMModel):
    id: str
    step: int
    actor_id: Optional[str]
    decision: str
    comment: str
    created_at: datetime
    actor_name: str = ""


class ApprovalOut(ORMModel):
    id: str
    workflow_id: Optional[str]
    entity_type: str
    entity_id: str
    project_id: Optional[str]
    amount: float
    status: str
    current_step: int
    steps_snapshot: List[dict]
    requested_by: Optional[str]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]
    label: str = ""
    reference: str = ""
    current_role: Optional[str] = None
    current_role_label: Optional[str] = None
    project_name: str = ""
    requested_by_name: str = ""
    actions: List[ApprovalActionOut] = []


class ApprovalDecisionIn(StrictModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=2000)


# --------------------------------------------------------------------------- #
# Site reports & documents
# --------------------------------------------------------------------------- #
class SiteReportIn(StrictModel):
    project_id: str
    report_date: date
    weather: str = Field(default="", max_length=80)
    workforce_count: int = Field(default=0, ge=0, le=100000)
    work_completed: str = Field(default="", max_length=5000)
    issues: str = Field(default="", max_length=3000)
    materials: str = Field(default="", max_length=3000)
    progress_percent: float = Field(default=0, ge=0, le=100)


class SiteReportUpdate(StrictModel):
    report_date: Optional[date] = None
    weather: Optional[str] = Field(default=None, max_length=80)
    workforce_count: Optional[int] = Field(default=None, ge=0, le=100000)
    work_completed: Optional[str] = Field(default=None, max_length=5000)
    issues: Optional[str] = Field(default=None, max_length=3000)
    materials: Optional[str] = Field(default=None, max_length=3000)
    progress_percent: Optional[float] = Field(default=None, ge=0, le=100)


class SiteReportOut(ORMModel):
    id: str
    project_id: str
    report_date: date
    weather: str
    workforce_count: int
    work_completed: str
    issues: str
    materials: str
    progress_percent: float
    created_at: datetime
    project_name: str = ""
    author_name: str = ""
    photo_count: int = 0


class DocumentOut(ORMModel):
    id: str
    project_id: Optional[str]
    entity_type: str
    entity_id: Optional[str]
    name: str
    category: str
    content_type: str
    size_bytes: int
    checksum: str
    uploaded_by: Optional[str]
    created_at: datetime
    project_name: str = ""
    uploaded_by_name: str = ""
    download_url: Optional[str] = None


# --------------------------------------------------------------------------- #
# Misc
# --------------------------------------------------------------------------- #
class BuildingFloor(StrictModel):
    name: str = Field(default="Floor", max_length=40)
    elevation: float = Field(default=0, ge=-100, le=500)
    width: float = Field(default=20, gt=0, le=500)
    depth: float = Field(default=14, gt=0, le=500)
    height: float = Field(default=3.2, gt=0, le=20)
    color: str = Field(default="#c8b89a", max_length=7)


class BuildingModelIn(StrictModel):
    name: str = Field(default="Building", max_length=80)
    floors: List[BuildingFloor] = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=1000)


class PageOut(BaseModel):
    items: List[Any]
    total: int
    page: int
    page_size: int
