const STATUS_LABELS = {
  active: "Active",
  planning: "Planning",
  on_hold: "On hold",
  completed: "Completed",
  cancelled: "Cancelled",
  draft: "Draft",
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Rejected",
  paid: "Paid",
  issued: "Issued",
  closed: "Closed",
  converted: "Converted",
  pending: "Pending",
  accepted: "Accepted",
  revoked: "Revoked",
  expired: "Expired",
  todo: "To do",
  in_progress: "In progress",
  blocked: "Blocked",
  done: "Done",
  open: "Open",
  partially_invoiced: "Partially invoiced",
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
  owner: "Owner",
  admin: "Administrator",
  project_manager: "Project manager",
  finance: "Finance",
  procurement: "Procurement",
  site_engineer: "Site engineer",
  viewer: "Viewer",
};

const ROLE_LABELS = STATUS_LABELS;

const BADGE_CLASS = {
  active: "active",
  planning: "planning",
  on_hold: "on_hold",
  completed: "completed",
  cancelled: "cancelled",
  draft: "draft",
  submitted: "submitted",
  approved: "approved",
  rejected: "rejected",
  paid: "paid",
  issued: "issued",
  closed: "closed",
  converted: "converted",
  pending: "pending",
  accepted: "accepted",
  revoked: "rejected",
  expired: "rejected",
  todo: "todo",
  in_progress: "in_progress",
  blocked: "blocked",
  done: "done",
  open: "open",
  partially_invoiced: "partially_invoiced",
  low: "low",
  medium: "medium",
  high: "high",
  critical: "critical",
};

export function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function money(value, currency = "USD", compact = false) {
  const amount = Number(value || 0);
  try {
    if (compact && Math.abs(amount) >= 1000000) {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
        maximumFractionDigits: 1,
        notation: "compact",
      }).format(amount);
    }
    if (compact && Math.abs(amount) >= 10000) {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
        maximumFractionDigits: 1,
        notation: "compact",
      }).format(amount);
    }
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toLocaleString("en-US")}`;
  }
}

export function number(value, digits = 0) {
  return Number(value || 0).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function pct(value, digits = 0) {
  return `${Number(value || 0).toFixed(digits)}%`;
}

export function fmtDate(value, style = "medium") {
  if (!value) return "—";
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  if (Number.isNaN(date.getTime())) return "—";
  if (style === "short") {
    return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
  }
  return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export function fmtDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(value) {
  if (!value) return "";
  const date = new Date(value);
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (Number.isNaN(seconds)) return "";
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return fmtDate(value, "short");
}

export function daysUntil(value) {
  if (!value) return null;
  const target = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  const today = new Date();
  const diff = Math.ceil((target - today) / 86400000);
  return diff;
}

export function initials(name = "") {
  return String(name || "?")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] || "")
    .join("")
    .toUpperCase();
}

export function statusLabel(status) {
  if (!status) return "—";
  return STATUS_LABELS[status] || String(status).replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function roleLabel(role) {
  return ROLE_LABELS[role] || statusLabel(role);
}

export function badge(status, labelOverride) {
  const key = BADGE_CLASS[status] || "planning";
  return `<span class="badge badge-${key}">${esc(labelOverride || statusLabel(status))}</span>`;
}

export function priorityBadge(priority) {
  return `<span class="badge badge-${esc(priority)}">${esc(statusLabel(priority))}</span>`;
}

export function truncate(text, length = 80) {
  const value = String(text || "");
  return value.length > length ? `${value.slice(0, length - 1)}…` : value;
}

export function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

export function dateOffset(days) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

export function monthLabel(key) {
  const [year, month] = String(key).split("-");
  if (!year || !month) return key;
  return new Date(Number(year), Number(month) - 1, 1).toLocaleDateString("en-GB", {
    month: "short",
    year: "2-digit",
  });
}

export function actionLabel(action) {
  const map = {
    "company.registered": "registered the company",
    "company.updated": "updated company settings",
    "project.created": "created a project",
    "project.updated": "updated a project",
    "project.deleted": "deleted a project",
    "project.member_added": "added a project member",
    "project.model_updated": "updated the 3D model",
    "task.created": "created a task",
    "task.updated": "updated a task",
    "task.deleted": "deleted a task",
    "budget.created": "created a budget",
    "budget.updated": "updated a budget",
    "budget.approved": "approved a budget",
    "budget.item_added": "added a BOQ item",
    "budget.item_updated": "updated a BOQ item",
    "budget.item_deleted": "removed a BOQ item",
    "expense.created": "logged an expense",
    "expense.updated": "updated an expense",
    "expense.submitted": "submitted an expense",
    "expense.auto_approved": "auto-approved an expense",
    "expense.paid": "marked an expense paid",
    "commitment.created": "created a commitment",
    "supplier.created": "added a supplier",
    "supplier.updated": "updated a supplier",
    "purchase_request.created": "raised a purchase request",
    "purchase_request.updated": "updated a purchase request",
    "purchase_request.submitted": "submitted a purchase request",
    "purchase_request.converted": "converted a request to an LPO",
    "lpo.created": "created an LPO",
    "lpo.updated": "updated an LPO",
    "lpo.submitted": "submitted an LPO",
    "lpo.issued": "issued an LPO",
    "approval.approved": "approved an item",
    "approval.rejected": "rejected an item",
    "site_report.created": "filed a site report",
    "site_report.updated": "updated a site report",
    "document.uploaded": "uploaded a document",
    "document.deleted": "deleted a document",
    "invitation.created": "invited a team member",
    "invitation.accepted": "joined the company",
    "team.role_changed": "changed a team role",
    "workflow.created": "created an approval workflow",
    "auth.password_changed": "changed their password",
    "demo.seeded": "loaded demo data",
  };
  return map[action] || action.replace(/[._]/g, " ");
}

export function fileSize(bytes) {
  const size = Number(bytes || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}
