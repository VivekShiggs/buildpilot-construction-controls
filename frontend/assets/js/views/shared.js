import { apiGet, apiPost } from "../api.js";
import { can } from "../store.js";
import { badge, esc, fmtDate, money, roleLabel, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { formModal, toast } from "../ui.js";

/* -------------------------------------------------------------------------- */
/* Cached project list                                                        */
/* -------------------------------------------------------------------------- */
let projectsCache = null;

export async function loadProjects(force = false) {
  if (!projectsCache || force) {
    const data = await apiGet("/projects?page_size=200");
    projectsCache = data.items || [];
  }
  return projectsCache;
}

export function invalidateProjects() {
  projectsCache = null;
}

/* -------------------------------------------------------------------------- */
/* Markup helpers                                                             */
/* -------------------------------------------------------------------------- */
export function pageHead({ eyebrow = "", title, sub = "", actions = [] }) {
  return `<div class="page-head">
    <div class="page-head-copy">
      ${eyebrow ? `<div class="eyebrow">${esc(eyebrow)}</div>` : ""}
      <h1 class="page-title">${esc(title)}</h1>
      ${sub ? `<p class="page-sub">${esc(sub)}</p>` : ""}
    </div>
    ${actions.length ? `<div class="page-actions">${actions.join("")}</div>` : ""}
  </div>`;
}

export function kpi({ label, value, sub = "", iconName = "box", tone = "", small = false }) {
  return `<div class="kpi">
    <div class="kpi-top">
      <span class="kpi-icon ${tone}">${icon(iconName)}</span>
      <span>${esc(label)}</span>
    </div>
    <div class="kpi-value ${small ? "small-value" : ""}">${value}</div>
    ${sub ? `<div class="kpi-foot">${sub}</div>` : ""}
  </div>`;
}

export function optionList(values, selected, { labels = null, blank = null } = {}) {
  const rows = [];
  if (blank) rows.push(`<option value="">${esc(blank)}</option>`);
  (values || []).forEach((value) => {
    const key = typeof value === "object" ? value.value : value;
    const text = typeof value === "object" ? value.label : labels?.[value] || statusLabel(value);
    rows.push(
      `<option value="${esc(key)}" ${String(key) === String(selected ?? "") ? "selected" : ""}>${esc(text)}</option>`
    );
  });
  return rows.join("");
}

export function projectOptions(projects, selected, blank = "All projects") {
  return optionList(
    (projects || []).map((project) => ({
      value: project.id,
      label: `${project.code} — ${project.name}`,
    })),
    selected,
    { blank }
  );
}

export function projectName(projects, id) {
  return (projects || []).find((project) => project.id === id)?.name || "";
}

export function priorityBadge(priority) {
  return `<span class="badge badge-${esc(priority || "medium")}">${esc(statusLabel(priority))}</span>`;
}

export function statusBadge(status) {
  return badge(status);
}

export function avatarStack(names, limit = 4) {
  const rows = (names || []).filter(Boolean).slice(0, limit);
  if (!rows.length) return "";
  const extra = (names || []).length - rows.length;
  return `<div class="avatar-stack">${rows
    .map(
      (name) => `<span class="avatar soft" title="${esc(name)}">${esc(
        name.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase()
      )}</span>`
    )
    .join("")}${extra > 0 ? `<span class="avatar soft">+${extra}</span>` : ""}</div>`;
}

/* -------------------------------------------------------------------------- */
/* Approval cards                                                             */
/* -------------------------------------------------------------------------- */
const ENTITY_LABEL = {
  expense: "Expense",
  purchase_request: "Purchase request",
  lpo: "LPO",
};

const ENTITY_ICON = {
  expense: "wallet",
  purchase_request: "package",
  lpo: "procurement",
};

export function stepTracker(steps, currentStep, status) {
  const rows = Array.isArray(steps) ? steps : [];
  if (!rows.length) return "";
  const nodes = rows.map((step, index) => {
    const order = index + 1;
    let state = "";
    if (status === "approved" || order < currentStep) state = "approved";
    else if (status === "rejected" && order === currentStep) state = "rejected";
    else if (status === "pending" && order === currentStep) state = "current";
    const node = `<div class="step ${state}">
      <span class="step-node">${state === "approved" ? icon("check") : order}</span>
      <span>${esc(step.label || roleLabel(step.role))}</span>
    </div>`;
    return index < rows.length - 1
      ? `${node}<span class="step-line"></span>`
      : node;
  });
  return `<div class="steps">${nodes.join("")}</div>`;
}

export function approvalCard(approval, currency = "USD", { actions = false } = {}) {
  const iconName = ENTITY_ICON[approval.entity_type] || "box";
  const tone =
    approval.entity_type === "lpo" ? "lpo" : approval.entity_type === "expense" ? "expense" : "";
  const actionable = actions && approval.status === "pending";
  return `<div class="approval-card">
    <span class="approval-type ${tone}">${icon(iconName)}</span>
    <div class="approval-main">
      <div class="row-between wrap">
        <div class="grow">
          <div class="approval-title">${esc(approval.label || approval.reference || "Approval request")}</div>
          <div class="approval-sub">
            ${esc(ENTITY_LABEL[approval.entity_type] || approval.entity_type)}
            ${approval.reference ? ` · ${esc(approval.reference)}` : ""}
            ${approval.project_name ? ` · ${esc(approval.project_name)}` : ""}
          </div>
        </div>
        <div class="right">
          <div class="approval-amount">${esc(money(approval.amount, currency))}</div>
          <div class="approval-sub">${esc(statusLabel(approval.status))}</div>
        </div>
      </div>
      ${stepTracker(approval.steps_snapshot, approval.current_step, approval.status)}
      ${
        approval.status === "pending"
          ? `<div class="approval-sub" style="margin-top:8px">Waiting on <strong>${esc(approval.current_role_label || roleLabel(approval.current_role))}</strong> · raised by ${esc(approval.requested_by_name || "—")}</div>`
          : ""
      }
      ${
        actionable
          ? `<div class="row" style="margin-top:10px;gap:7px">
              <button class="btn btn-sm btn-success" data-approval-action="approved" data-approval-id="${esc(approval.id)}">${icon("check")} Approve</button>
              <button class="btn btn-sm btn-danger" data-approval-action="rejected" data-approval-id="${esc(approval.id)}">Reject</button>
            </div>`
          : ""
      }
      ${
        approval.actions && approval.actions.length
          ? approval.actions
              .slice(-1)
              .map(
                (action) =>
                  `<div class="approval-comment"><strong>${esc(action.actor_name || "System")}</strong> · ${esc(statusLabel(action.decision))}${action.comment ? ` — ${esc(action.comment)}` : ""}</div>`
              )
              .join("")
          : ""
      }
    </div>
  </div>`;
}

export function bindApprovalActions(container, approvals, { currency = "USD", onDone }) {
  const rows = Array.isArray(approvals) ? approvals : [];
  container.querySelectorAll("[data-approval-action]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const approval = rows.find((row) => row.id === button.dataset.approvalId);
      if (!approval) return;
      const decision = button.dataset.approvalAction;
      formModal({
        title: decision === "approved" ? "Approve request" : "Reject request",
        subtitle: `${approval.label} · ${money(approval.amount, currency)}`,
        fields: [
          {
            name: "comment",
            label: decision === "approved" ? "Comment (optional)" : "Reason for rejection",
            type: "textarea",
            required: decision === "rejected",
            span: 2,
          },
        ],
        submitLabel: decision === "approved" ? "Approve" : "Reject",
        onSubmit: async (values) => {
          await apiPost(`/approvals/${approval.id}/decision`, {
            decision,
            comment: values.comment || "",
          });
          toast(decision === "approved" ? "Request approved" : "Request rejected");
          onDone?.();
        },
      });
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Small utilities                                                            */
/* -------------------------------------------------------------------------- */
export function errorBox(message) {
  return `<div class="modal-error">${esc(message)}</div>`;
}

export function formatDuration(days) {
  if (days === null || days === undefined) return "";
  if (days === 0) return "due today";
  if (days < 0) return `${Math.abs(days)}d overdue`;
  return `in ${days}d`;
}

export function dueLabel(task) {
  if (!task.due_date || task.status === "done") return "";
  const date = new Date(`${task.due_date}T12:00:00`);
  const today = new Date();
  const diff = Math.ceil((date - today) / 86400000);
  const overdue = diff < 0;
  return `<span class="task-due ${overdue ? "overdue" : ""}">${icon("clock")}${esc(fmtDate(task.due_date, "short"))}${
    overdue ? ` · ${Math.abs(diff)}d late` : ""
  }</span>`;
}

export function canWrite(permission) {
  return can(permission);
}

export function noPermission(text = "Your role does not allow this action.") {
  return `<div class="info-banner warn">${icon("lock")}<span>${esc(text)}</div>`;
}

export { money, esc, fmtDate, statusLabel, roleLabel, badge, icon };
