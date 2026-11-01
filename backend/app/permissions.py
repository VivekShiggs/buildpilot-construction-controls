from __future__ import annotations

from typing import Dict, Set

ROLE_LABELS: Dict[str, str] = {
    "owner": "Owner",
    "admin": "Administrator",
    "project_manager": "Project manager",
    "finance": "Finance",
    "procurement": "Procurement",
    "site_engineer": "Site engineer",
    "viewer": "Viewer",
}

ALL_PERMISSIONS: Set[str] = {
    "company.read",
    "company.manage",
    "users.read",
    "users.manage",
    "projects.read",
    "projects.write",
    "projects.delete",
    "tasks.read",
    "tasks.write",
    "budgets.read",
    "budgets.write",
    "finance.read",
    "finance.write",
    "suppliers.read",
    "suppliers.write",
    "procurement.read",
    "procurement.write",
    "approvals.read",
    "approvals.act",
    "site_reports.read",
    "site_reports.write",
    "documents.read",
    "documents.write",
    "reports.read",
    "models.read",
    "models.write",
    "audit.read",
}

_READ_ONLY = {
    "company.read",
    "users.read",
    "projects.read",
    "tasks.read",
    "budgets.read",
    "finance.read",
    "suppliers.read",
    "procurement.read",
    "approvals.read",
    "site_reports.read",
    "documents.read",
    "reports.read",
    "models.read",
}

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "owner": set(ALL_PERMISSIONS),
    "admin": set(ALL_PERMISSIONS),
    "project_manager": {
        "company.read",
        "users.read",
        "projects.read",
        "projects.write",
        "tasks.read",
        "tasks.write",
        "budgets.read",
        "budgets.write",
        "finance.read",
        "suppliers.read",
        "procurement.read",
        "procurement.write",
        "approvals.read",
        "approvals.act",
        "site_reports.read",
        "site_reports.write",
        "documents.read",
        "documents.write",
        "reports.read",
        "models.read",
        "models.write",
    },
    "finance": {
        "company.read",
        "users.read",
        "projects.read",
        "tasks.read",
        "budgets.read",
        "budgets.write",
        "finance.read",
        "finance.write",
        "suppliers.read",
        "procurement.read",
        "approvals.read",
        "approvals.act",
        "site_reports.read",
        "documents.read",
        "documents.write",
        "reports.read",
        "models.read",
    },
    "procurement": {
        "company.read",
        "users.read",
        "projects.read",
        "tasks.read",
        "budgets.read",
        "finance.read",
        "suppliers.read",
        "suppliers.write",
        "procurement.read",
        "procurement.write",
        "approvals.read",
        "approvals.act",
        "site_reports.read",
        "documents.read",
        "documents.write",
        "reports.read",
        "models.read",
    },
    "site_engineer": {
        "company.read",
        "users.read",
        "projects.read",
        "tasks.read",
        "tasks.write",
        "budgets.read",
        "finance.read",
        "suppliers.read",
        "procurement.read",
        "procurement.write",
        "approvals.read",
        "site_reports.read",
        "site_reports.write",
        "documents.read",
        "documents.write",
        "reports.read",
        "models.read",
        "models.write",
    },
    "viewer": set(_READ_ONLY),
}

ROLE_ORDER = ["owner", "admin", "project_manager", "finance", "procurement", "site_engineer", "viewer"]


def permissions_for(role: str) -> Set[str]:
    return ROLE_PERMISSIONS.get(role, set())


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


def is_valid_role(role: str) -> bool:
    return role in ROLE_PERMISSIONS
