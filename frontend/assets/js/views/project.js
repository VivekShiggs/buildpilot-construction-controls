import { apiDelete, apiGet, apiPatch, apiPost, download } from "../api.js";
import { can, state } from "../store.js";
import {
  esc,
  fmtDate,
  money,
  number,
  pct,
  statusLabel,
  daysUntil,
} from "../format.js";
import { icon } from "../icons.js";
import {
  confirmDialog,
  emptyState,
  formModal,
  openModal,
  spinner,
  toast,
} from "../ui.js";
import { navigate } from "../runtime.js";
import { mountViewer } from "../viewer3d.js";
import { openEditProject, deleteProject } from "./projects.js";
import { openTaskModal } from "./tasks.js";
import { openSiteReportModal, siteReportCard, bindSiteReportActions } from "./siteReports.js";
import { openExpenseModal, openCommitmentModal } from "./finance.js";
import { openPRModal, openLPOModal } from "./procurement.js";
import { uploadDocumentModal, downloadDocument, previewDocument } from "./documents.js";
import { pageHead, statusBadge, priorityBadge, dueLabel } from "./shared.js";

const TASK_STATUSES = ["todo", "in_progress", "blocked", "done"];

const TABS = [
  { id: "overview", label: "Overview", icon: "dashboard" },
  { id: "tasks", label: "Tasks", icon: "tasks", permission: "tasks.read" },
  { id: "budget", label: "Budget & BOQ", icon: "wallet", permission: "budgets.read" },
  { id: "finance", label: "Finance", icon: "finance", permission: "finance.read" },
  { id: "procurement", label: "Procurement", icon: "procurement", permission: "procurement.read" },
  { id: "reports", label: "Site reports", icon: "site", permission: "site_reports.read" },
  { id: "documents", label: "Documents", icon: "documents", permission: "documents.read" },
  { id: "team", label: "Team", icon: "users", permission: "users.read" },
  { id: "model", label: "3D model", icon: "layers", permission: "models.read" },
];

const EXPENSE_STATUSES = ["draft", "submitted", "approved", "paid", "rejected"];
const PR_STATUSES = ["draft", "submitted", "approved", "converted", "rejected", "cancelled"];
const LPO_STATUSES = ["draft", "submitted", "approved", "issued", "closed", "rejected", "cancelled"];

/* -------------------------------------------------------------------------- */
/* Shared bits                                                                */
/* -------------------------------------------------------------------------- */
function visibleTabs() {
  return TABS.filter((tab) => !tab.permission || can(tab.permission));
}

function sectionHead(title, sub, actions = []) {
  return `<div class="card-head"><div><h2>${esc(title)}</h2>${sub ? `<div class="sub">${esc(sub)}</div>` : ""}</div>${
    actions.length ? `<div class="actions">${actions.join("")}</div>` : ""
  }</div>`;
}

function heroMetrics(project, financials, currency) {
  const end = project.end_date ? daysUntil(project.end_date) : null;
  return `<div class="hero-metrics">
    <div class="hero-metric"><div class="label">Contract value</div><div class="value">${money(project.contract_value, currency, true)}</div><div class="sub">${esc(project.client_name || "No client recorded")}</div></div>
    <div class="hero-metric"><div class="label">Approved budget</div><div class="value">${money(financials.budget_total, currency, true)}</div><div class="sub">${esc(financials.budget_name || "No approved budget")}</div></div>
    <div class="hero-metric"><div class="label">Actual spend</div><div class="value">${money(financials.actual_spend, currency, true)}</div><div class="sub">Approved &amp; paid</div></div>
    <div class="hero-metric"><div class="label">Available</div><div class="value">${money(financials.available, currency, true)}</div><div class="sub">${money(financials.committed, currency, true)} committed</div></div>
  </div>
  <div class="hero-progress"><span style="width:${Math.max(0, Math.min(100, project.progress))}%"></span></div>
  <div class="row-between" style="position:relative;z-index:1;margin-top:7px">
    <span class="small" style="color:rgba(255,255,255,.55)">${pct(project.progress, 1)} complete</span>
    <span class="small" style="color:rgba(255,255,255,.55)">${
      end === null
        ? "No end date"
        : end < 0
          ? `${Math.abs(end)} days past end date`
          : `${end} days to end date`
    }</span>
  </div>`;
}

function heroMarkup(project, financials, currency) {
  return `<section class="project-hero">
    <div class="project-hero-top">
      <div class="grow">
        <div class="row wrap" style="gap:9px;margin-bottom:9px">
          <span class="project-code">${esc(project.code)}</span>
          ${statusBadge(project.status)}
        </div>
        <h1>${esc(project.name)}</h1>
        <div class="hero-sub">${esc(project.client_name || "No client recorded")}${
          project.location ? ` · ${esc(project.location)}` : ""
        }</div>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" data-project-back>${icon("chevronLeft")} Portfolio</button>
        ${
          can("projects.write")
            ? `<button class="btn btn-secondary" data-project-edit>${icon("edit")} Edit</button>`
            : ""
        }
        ${
          can("tasks.write")
            ? `<button class="btn btn-primary" data-project-task>${icon("plus")} New task</button>`
            : ""
        }
      </div>
    </div>
    ${heroMetrics(project, financials, currency)}
  </section>`;
}

/* -------------------------------------------------------------------------- */
/* Overview                                                                   */
/* -------------------------------------------------------------------------- */
function overviewMarkup(project, summary, currency) {
  const financials = summary.financials || {};
  const counts = summary.counts || {};
  const tasks = summary.tasks || {};
  const utilisation = Number(financials.utilisation_pct || 0);
  const openTasks = Number(tasks.open || 0);
  const doneTasks = Number(tasks.done || 0);
  const totalTasks = Number(tasks.total || 0);
  const recent = summary.recent_reports || [];

  return `
    <div class="summary-strip">
      <div class="summary-tile"><div class="label">Programme</div><div class="value">${openTasks} open</div><div class="sub">${doneTasks} of ${totalTasks} tasks done</div></div>
      <div class="summary-tile"><div class="label">Blocked tasks</div><div class="value">${Number(tasks.blocked || 0)}</div><div class="sub">Needs a decision</div></div>
      <div class="summary-tile"><div class="label">Site reports</div><div class="value">${Number(counts.site_reports || 0)}</div><div class="sub">Daily field records</div></div>
      <div class="summary-tile"><div class="label">Documents</div><div class="value">${Number(counts.documents || 0)}</div><div class="sub">${Number(counts.members || 0)} project members</div></div>
    </div>

    <div class="grid grid-sidebar" style="margin-bottom:18px">
      <section class="card">
        <div class="card-head">
          <div><h2>Commercial position</h2><div class="sub">Approved budget against actual and committed cost</div></div>
          <div class="actions"><a class="btn btn-sm btn-secondary" href="#/projects/${esc(project.id)}/finance">Open finance ${icon("arrowRight")}</a></div>
        </div>
        <div class="card-body">
          <div class="progress-block">
            <div class="progress-label"><span>Budget utilisation</span><strong>${pct(utilisation, 1)}</strong></div>
            <div class="progress"><span style="width:${Math.max(0, Math.min(100, utilisation))}%;background:${
              utilisation > 100 ? "var(--red)" : budgetTone(utilisation)
            }"></span></div>
            <div class="small muted" style="margin-top:6px">${money(Number(financials.actual_spend || 0) + Number(financials.committed || 0), currency)} used of ${money(financials.budget_total, currency)}</div>
          </div>
          <div class="summary-strip" style="grid-template-columns:repeat(2,minmax(0,1fr));margin:16px 0 0">
            <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Actual spend</div><div class="value" style="font-size:16px">${money(financials.actual_spend, currency, true)}</div></div>
            <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Committed</div><div class="value" style="font-size:16px">${money(financials.committed, currency, true)}</div></div>
            <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Pending expenses</div><div class="value" style="font-size:16px">${money(financials.pending_expenses, currency, true)}</div></div>
            <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Available</div><div class="value" style="font-size:16px;color:${Number(financials.available || 0) < 0 ? "var(--red)" : "var(--green)"}">${money(financials.available, currency, true)}</div></div>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <div><h2>Programme</h2><div class="sub">Task status across the project</div></div>
          <div class="actions"><a class="btn btn-sm btn-secondary" href="#/projects/${esc(project.id)}/tasks">Tasks ${icon("arrowRight")}</a></div>
        </div>
        <div class="card-body">
          ${
            totalTasks
              ? TASK_STATUSES.map((status) => {
                  const count = Number((tasks.by_status || {})[status] || 0);
                  const share = totalTasks ? (count / totalTasks) * 100 : 0;
                  return `<div class="progress-block" style="margin-bottom:11px">
                    <div class="progress-label"><span>${esc(statusLabel(status))}</span><strong>${count}</strong></div>
                    <div class="progress"><span style="width:${share}%;background:${taskTone(status)}"></span></div>
                  </div>`;
                }).join("")
              : `<div class="empty small" style="padding:16px 0">No tasks yet. Add the first programme item.</div>`
          }
        </div>
      </section>
    </div>

    <div class="grid grid-sidebar" style="margin-bottom:18px">
      <section class="card">
        <div class="card-head">
          <div><h2>Latest site reports</h2><div class="sub">The most recent field records</div></div>
          <div class="actions"><a class="btn btn-sm btn-secondary" href="#/projects/${esc(project.id)}/reports">All reports ${icon("arrowRight")}</a></div>
        </div>
        <div class="card-body">
          ${
            recent.length
              ? recent
                  .map(
                    (report) => `<div class="row-between" style="padding:11px 0;border-bottom:1px solid #eef2f6">
                      <div class="grow" style="min-width:0">
                        <div class="strong">${esc(fmtDate(report.report_date))}</div>
                        <div class="small muted truncate">${esc(report.work_completed || "No work notes recorded")}</div>
                      </div>
                      <span class="badge badge-planning">${pct(report.progress_percent, 1)}</span>
                    </div>`
                  )
                  .join("")
              : `<div class="empty small" style="padding:16px 0">No site reports filed yet.</div>`
          }
        </div>
      </section>

      <section class="card">
        <div class="card-head"><div><h2>Project details</h2><div class="sub">Contract and programme basics</div></div></div>
        <div class="card-body">
          <dl class="detail-list">
            <div class="detail-row"><dt>Status</dt><dd>${statusBadge(project.status)}</dd></div>
            <div class="detail-row"><dt>Client</dt><dd>${esc(project.client_name || "—")}</dd></div>
            <div class="detail-row"><dt>Location</dt><dd>${esc(project.location || "—")}</dd></div>
            <div class="detail-row"><dt>Start</dt><dd>${esc(fmtDate(project.start_date))}</dd></div>
            <div class="detail-row"><dt>End</dt><dd>${esc(fmtDate(project.end_date))}</dd></div>
            <div class="detail-row"><dt>Procurement</dt><dd>${Number(counts.purchase_requests || 0)} PRs · ${Number(counts.lpos || 0)} LPOs</dd></div>
          </dl>
          ${
            project.description
              ? `<p class="small muted" style="line-height:1.65;margin-top:12px">${esc(project.description)}</p>`
              : ""
          }
        </div>
      </section>
    </div>

    <section class="card">
      <div class="card-head">
        <div><h2>Quick actions</h2><div class="sub">Jump into the project controls you use most</div></div>
      </div>
      <div class="card-body">
        <div class="grid grid-4">
          ${quickAction("tasks", "Add a task", "Plan the next piece of work", `projects/${project.id}/tasks`, "tasks.write")}
          ${quickAction("wallet", "Log an expense", "Capture a cost against budget", `projects/${project.id}/finance`, "finance.write")}
          ${quickAction("site", "File a site report", "Record progress from the field", `projects/${project.id}/reports`, "site_reports.write")}
          ${quickAction("upload", "Upload a document", "Attach drawings or photos", `projects/${project.id}/documents`, "documents.write")}
        </div>
      </div>
    </section>`;
}

function budgetTone(value) {
  if (value >= 90) return "var(--amber)";
  if (value >= 75) return "var(--blue)";
  return "var(--green)";
}

function taskTone(status) {
  return {
    todo: "#94a7b8",
    in_progress: "var(--blue)",
    blocked: "var(--red)",
    done: "var(--green)",
  }[status] || "var(--blue)";
}

function quickAction(iconName, title, text, path, permission) {
  const enabled = can(permission);
  return `<button type="button" class="card" style="text-align:left;border:1px solid var(--line);background:#fff;padding:15px;border-radius:var(--radius);${enabled ? "" : "opacity:.55"}" ${
    enabled ? `data-quick-action="${esc(path)}"` : "disabled"
  }>
    <span class="kpi-icon blue" style="width:32px;height:32px">${icon(iconName)}</span>
    <div class="strong" style="margin-top:9px">${esc(title)}</div>
    <div class="small muted" style="margin-top:2px">${esc(text)}</div>
  </button>`;
}

/* -------------------------------------------------------------------------- */
/* Tasks                                                                      */
/* -------------------------------------------------------------------------- */
async function paintTasks(host, project, cleanupBag) {
  host.innerHTML = spinner("Loading tasks…");
  const data = await apiGet(`/tasks?project_id=${encodeURIComponent(project.id)}&page_size=200`);
  const tasks = data.items || [];

  host.innerHTML = `<section class="card">
    ${sectionHead(
      "Project tasks",
      `${tasks.length} task${tasks.length === 1 ? "" : "s"} on this project`,
      can("tasks.write")
        ? [`<button class="btn btn-sm btn-primary" data-new-task>${icon("plus")} New task</button>`]
        : []
    )}
    ${
      tasks.length
        ? `<div class="table-wrap"><table class="table">
            <thead><tr><th>Task</th><th>Assignee</th><th>Priority</th><th>Due</th><th>Progress</th><th>Status</th><th class="actions">Actions</th></tr></thead>
            <tbody>${tasks
              .map(
                (task) => `<tr>
                  <td><div class="title-cell">${esc(task.title)}</div>${
                    task.description ? `<div class="sub-cell truncate">${esc(task.description)}</div>` : ""
                  }</td>
                  <td>${task.assignee_name ? esc(task.assignee_name) : `<span class="muted">Unassigned</span>`}</td>
                  <td>${priorityBadge(task.priority)}</td>
                  <td>${task.due_date ? esc(fmtDate(task.due_date, "short")) : "—"}${dueLabel(task)}</td>
                  <td style="min-width:110px"><div class="progress"><span style="width:${Math.max(0, Math.min(100, task.progress))}%"></span></div><div class="sub-cell">${pct(task.progress)}</div></td>
                  <td>${
                    can("tasks.write")
                      ? `<select class="status-select" data-task-status="${esc(task.id)}">${TASK_STATUSES.map(
                          (value) => `<option value="${value}" ${value === task.status ? "selected" : ""}>${esc(statusLabel(value))}</option>`
                        ).join("")}</select>`
                      : statusBadge(task.status)
                  }</td>
                  <td class="actions">
                    <button class="btn btn-sm btn-ghost" data-task-edit="${esc(task.id)}" title="Edit task">${icon("edit")}</button>
                    ${
                      can("tasks.write")
                        ? `<button class="btn btn-sm btn-ghost" data-task-delete="${esc(task.id)}" title="Delete task">${icon("trash")}</button>`
                        : ""
                    }
                  </td>
                </tr>`
              )
              .join("")}</tbody>
          </table></div>`
        : emptyState(
            "tasks",
            "No tasks yet",
            "Break the programme into tasks and assign them to the team.",
            can("tasks.write") ? `<button class="btn btn-primary" data-new-task>${icon("plus")} New task</button>` : ""
          )
    }
  </section>`;

  const reload = () => paintTasks(host, project, cleanupBag);
  const bind = (scope) => {
    scope.querySelectorAll("[data-new-task]").forEach((button) =>
      button.addEventListener("click", () =>
        openTaskModal(null, { projectId: project.id, onDone: reload })
      )
    );
    scope.querySelectorAll("[data-task-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const task = tasks.find((row) => row.id === button.dataset.taskEdit);
        if (task) openTaskModal(task, { projectId: project.id, onDone: reload });
      });
    });
    scope.querySelectorAll("[data-task-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const task = tasks.find((row) => row.id === button.dataset.taskDelete);
        if (!task) return;
        const confirmed = await confirmDialog({
          title: "Delete this task?",
          message: `“${task.title}” will be permanently removed.`,
          confirmLabel: "Delete task",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/tasks/${task.id}`);
          toast("Task deleted");
          reload();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
    scope.querySelectorAll("[data-task-status]").forEach((select) => {
      select.addEventListener("change", async () => {
        try {
          await apiPatch(`/tasks/${select.dataset.taskStatus}`, { status: select.value });
          toast("Task status updated");
          reload();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  };
  bind(host);
}

/* -------------------------------------------------------------------------- */
/* Budgets                                                                    */
/* -------------------------------------------------------------------------- */
function openBudgetModal(budget, project, onDone) {
  const isEdit = Boolean(budget);
  formModal({
    title: isEdit ? "Edit budget" : "New budget",
    subtitle: isEdit ? budget.version : "Set up a cost plan for this project.",
    fields: [
      { name: "name", label: "Budget name", required: true, span: 2, placeholder: "Main construction budget" },
      { name: "version", label: "Version", required: true, default: "v1", placeholder: "v1" },
      {
        name: "status",
        label: "Status",
        type: "select",
        options: [
          { value: "draft", label: "Draft" },
          { value: "approved", label: "Approved" },
          { value: "revised", label: "Revised" },
        ],
      },
      { name: "contingency_pct", label: "Contingency %", type: "number", min: 0, max: 100, step: "0.1", default: 0 },
      { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
    ],
    values: isEdit
      ? {
          name: budget.name,
          version: budget.version,
          status: budget.status,
          contingency_pct: budget.contingency_pct,
          notes: budget.notes || "",
        }
      : { name: "", version: "v1", status: "draft", contingency_pct: 0, notes: "" },
    submitLabel: isEdit ? "Save budget" : "Create budget",
    onSubmit: async (values) => {
      const payload = {
        name: values.name,
        version: values.version || "v1",
        status: values.status,
        contingency_pct: Number(values.contingency_pct || 0),
        notes: values.notes || "",
      };
      if (isEdit) {
        await apiPatch(`/budgets/${budget.id}`, payload);
        toast("Budget updated");
      } else {
        await apiPost("/budgets", { ...payload, project_id: project.id });
        toast("Budget created");
      }
      onDone?.();
    },
  });
}

function openBudgetItemModal(budget, item, onDone) {
  const isEdit = Boolean(item);
  formModal({
    title: isEdit ? "Edit BOQ item" : "Add BOQ item",
    subtitle: `${budget.name} · ${budget.version}`,
    fields: [
      { name: "code", label: "Code", placeholder: "01-100" },
      { name: "category", label: "Category", default: "General", placeholder: "Concrete" },
      { name: "description", label: "Description", required: true, span: 2 },
      { name: "unit", label: "Unit", default: "item", placeholder: "m²" },
      { name: "quantity", label: "Quantity", type: "number", min: 0.001, step: "0.001", required: true, default: 1 },
      { name: "rate", label: `Rate (${state.me?.active_company?.currency || "USD"})`, type: "number", min: 0, step: "0.01", required: true, default: 0 },
    ],
    values: isEdit
      ? {
          code: item.code,
          category: item.category,
          description: item.description,
          unit: item.unit,
          quantity: item.quantity,
          rate: item.rate,
        }
      : { code: "", category: "General", unit: "item", quantity: 1, rate: 0 },
    submitLabel: isEdit ? "Save item" : "Add item",
    onSubmit: async (values) => {
      const payload = {
        code: values.code || "",
        category: values.category || "General",
        description: values.description,
        unit: values.unit || "item",
        quantity: Number(values.quantity || 0),
        rate: Number(values.rate || 0),
      };
      if (isEdit) {
        await apiPatch(`/budgets/${budget.id}/items/${item.id}`, payload);
        toast("BOQ item updated");
      } else {
        await apiPost(`/budgets/${budget.id}/items`, payload);
        toast("BOQ item added");
      }
      onDone?.();
    },
  });
}

async function paintBudget(host, project, bag, selectedBudgetId) {
  host.innerHTML = spinner("Loading budgets…");
  const data = await apiGet(`/budgets?project_id=${encodeURIComponent(project.id)}&page_size=100`);
  const budgets = data.items || [];
  const currency = state.me?.active_company?.currency || "USD";

  if (!budgets.length) {
    host.innerHTML = `<section class="card">${sectionHead(
      "Budget & BOQ",
      "No cost plan yet",
      can("budgets.write")
        ? [`<button class="btn btn-sm btn-primary" data-new-budget>${icon("plus")} New budget</button>`]
        : []
    )}<div class="card-body">${emptyState(
      "wallet",
      "No budget yet",
      "Create a budget and bill of quantities to track cost against the project.",
      can("budgets.write") ? `<button class="btn btn-primary" data-new-budget>${icon("plus")} New budget</button>` : ""
    )}</div></section>`;
    host.querySelectorAll("[data-new-budget]").forEach((button) =>
      button.addEventListener("click", () =>
        openBudgetModal(null, project, () => paintBudget(host, project, bag, null))
      )
    );
    return;
  }

  const activeId = budgets.some((row) => row.id === selectedBudgetId)
    ? selectedBudgetId
    : budgets[0].id;
  bag.selectedBudgetId = activeId;
  const detail = await apiGet(`/budgets/${activeId}`);
  const items = detail.items || [];
  const subtotal = items.reduce((sum, item) => sum + Number(item.amount || 0), 0);
  const contingency = subtotal * Number(detail.contingency_pct || 0) / 100;

  const listRows = budgets
    .map(
      (budget) => `<button type="button" class="floor-row" data-budget-select="${esc(budget.id)}" style="width:100%;text-align:left;background:${
        budget.id === activeId ? "var(--amber-soft)" : "transparent"
      };border:0;border-bottom:1px solid #eef2f6;border-radius:0;padding:11px 10px;cursor:pointer">
        <span class="grow" style="min-width:0">
          <span class="strong">${esc(budget.name)}</span>
          <span class="small muted"> · ${esc(budget.version)}</span>
          <span class="sub-cell">${budget.item_count} items · ${esc(money(budget.total_amount, currency, true))}</span>
        </span>
        ${statusBadge(budget.status)}
      </button>`
    )
    .join("");

  host.innerHTML = `<div class="grid grid-sidebar-left">
    <section class="card" style="align-self:start">
      ${sectionHead(
        "Budgets",
        `${budgets.length} version${budgets.length === 1 ? "" : "s"}`,
        can("budgets.write")
          ? [`<button class="btn btn-sm btn-secondary" data-new-budget>${icon("plus")} New</button>`]
          : []
      )}
      <div style="padding:6px 8px 10px">${listRows}</div>
    </section>

    <section class="card">
      ${sectionHead(
        detail.name,
        `${detail.version} · ${statusLabel(detail.status)} · ${items.length} BOQ items`,
        [
          ...(can("budgets.write")
            ? [
                `<button class="btn btn-sm btn-secondary" data-budget-edit>${icon("edit")} Edit</button>`,
                `<button class="btn btn-sm btn-secondary" data-budget-item-new>${icon("plus")} Item</button>`,
                ...(detail.status !== "approved"
                  ? [`<button class="btn btn-sm btn-success" data-budget-approve>${icon("check")} Approve</button>`]
                  : []),
                `<button class="btn btn-sm btn-ghost" data-budget-delete title="Delete budget">${icon("trash")}</button>`,
              ]
            : []),
          `<button class="btn btn-sm btn-secondary" data-budget-export>${icon("download")} CSV</button>`,
        ]
      )}
      <div class="card-body" style="padding-bottom:0">
        <div class="summary-strip" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-bottom:0">
          <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">BOQ subtotal</div><div class="value" style="font-size:16px">${money(subtotal, currency)}</div></div>
          <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Contingency</div><div class="value" style="font-size:16px">${money(contingency, currency)}</div><div class="sub">${number(detail.contingency_pct, 1)}%</div></div>
          <div class="summary-tile" style="border:0;background:var(--canvas)"><div class="label">Budget total</div><div class="value" style="font-size:16px">${money(detail.total_amount, currency)}</div></div>
        </div>
      </div>
      ${
        items.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Code</th><th>Description</th><th>Category</th><th class="num">Qty</th><th>Unit</th><th class="num">Rate</th><th class="num">Amount</th><th class="actions"></th></tr></thead>
              <tbody>${items
                .map(
                  (item) => `<tr>
                    <td class="sub-cell">${esc(item.code || "—")}</td>
                    <td class="title-cell">${esc(item.description)}</td>
                    <td>${esc(item.category || "General")}</td>
                    <td class="num">${number(item.quantity, 2)}</td>
                    <td>${esc(item.unit)}</td>
                    <td class="num">${money(item.rate, currency)}</td>
                    <td class="num">${money(item.amount, currency)}</td>
                    <td class="actions">${
                      can("budgets.write")
                        ? `<button class="btn btn-sm btn-ghost" data-budget-item-edit="${esc(item.id)}" title="Edit item">${icon("edit")}</button>
                           <button class="btn btn-sm btn-ghost" data-budget-item-delete="${esc(item.id)}" title="Delete item">${icon("trash")}</button>`
                        : ""
                    }</td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : `<div class="card-body">${emptyState(
              "wallet",
              "No BOQ items",
              "Add bill of quantities lines to build the budget total.",
              can("budgets.write")
                ? `<button class="btn btn-primary" data-budget-item-new>${icon("plus")} Add item</button>`
                : ""
            )}</div>`
      }
      ${
        detail.notes
          ? `<div class="card-body" style="border-top:1px solid var(--line)"><div class="small muted" style="line-height:1.6">${esc(detail.notes)}</div></div>`
          : ""
      }
    </section>
  </div>`;

  const reload = (nextId = activeId) => paintBudget(host, project, bag, nextId);
  host.querySelectorAll("[data-budget-select]").forEach((button) =>
    button.addEventListener("click", () => {
      bag.selectedBudgetId = button.dataset.budgetSelect;
      paintBudget(host, project, bag, button.dataset.budgetSelect);
    })
  );
  host.querySelectorAll("[data-new-budget]").forEach((button) =>
    button.addEventListener("click", () => openBudgetModal(null, project, () => reload(null)))
  );
  host.querySelector("[data-budget-edit]")?.addEventListener("click", () =>
    openBudgetModal(detail, project, () => reload())
  );
  host.querySelector("[data-budget-approve]")?.addEventListener("click", async () => {
    try {
      await apiPost(`/budgets/${detail.id}/approve`);
      toast("Budget approved");
      reload();
    } catch (error) {
      toast(error.message, "error");
    }
  });
  host.querySelector("[data-budget-delete]")?.addEventListener("click", async () => {
    const confirmed = await confirmDialog({
      title: "Delete this budget?",
      message: `“${detail.name}” and its ${items.length} BOQ items will be removed.`,
      confirmLabel: "Delete budget",
      danger: true,
    });
    if (!confirmed) return;
    try {
      await apiDelete(`/budgets/${detail.id}`);
      toast("Budget deleted");
      reload(null);
    } catch (error) {
      toast(error.message, "error");
    }
  });
  host.querySelector("[data-budget-export]")?.addEventListener("click", () =>
    download(`/budgets/${detail.id}/export.csv`, `BOQ-${project.code}-${detail.version}.csv`).catch((error) =>
      toast(error.message, "error")
    )
  );
  host.querySelectorAll("[data-budget-item-new]").forEach((button) =>
    button.addEventListener("click", () => openBudgetItemModal(detail, null, () => reload()))
  );
  host.querySelectorAll("[data-budget-item-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const item = items.find((row) => row.id === button.dataset.budgetItemEdit);
      if (item) openBudgetItemModal(detail, item, () => reload());
    });
  });
  host.querySelectorAll("[data-budget-item-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const item = items.find((row) => row.id === button.dataset.budgetItemDelete);
      if (!item) return;
      const confirmed = await confirmDialog({
        title: "Remove this BOQ item?",
        message: `“${item.description}” will be removed from the budget.`,
        confirmLabel: "Remove item",
        danger: true,
      });
      if (!confirmed) return;
      try {
        await apiDelete(`/budgets/${detail.id}/items/${item.id}`);
        toast("BOQ item removed");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Finance                                                                    */
/* -------------------------------------------------------------------------- */
async function paintFinance(host, project) {
  const currency = state.me?.active_company?.currency || "USD";
  host.innerHTML = spinner("Loading financials…");
  const [summary, expensesData, commitmentsData] = await Promise.all([
    apiGet(`/projects/${project.id}/summary`),
    apiGet(`/finance/expenses?project_id=${encodeURIComponent(project.id)}&page_size=200`),
    apiGet(`/finance/commitments?project_id=${encodeURIComponent(project.id)}&page_size=200`),
  ]);
  const financials = summary.financials || {};
  const expenses = expensesData.items || [];
  const commitments = commitmentsData.items || [];
  const utilisation = Number(financials.utilisation_pct || 0);

  host.innerHTML = `
    <div class="summary-strip">
      <div class="summary-tile"><div class="label">Approved budget</div><div class="value">${money(financials.budget_total, currency, true)}</div><div class="sub">${esc(financials.budget_name || "No approved budget")}</div></div>
      <div class="summary-tile"><div class="label">Actual spend</div><div class="value">${money(financials.actual_spend, currency, true)}</div><div class="sub">Approved &amp; paid</div></div>
      <div class="summary-tile"><div class="label">Committed</div><div class="value">${money(financials.committed, currency, true)}</div><div class="sub">Open commitments</div></div>
      <div class="summary-tile"><div class="label">Available</div><div class="value" style="color:${Number(financials.available || 0) < 0 ? "var(--red)" : "var(--green)"}">${money(financials.available, currency, true)}</div><div class="sub">${pct(utilisation, 1)} used</div></div>
    </div>

    <section class="card" style="margin-bottom:18px">
      ${sectionHead(
        "Expenses",
        "Costs charged against this project",
        can("finance.write")
          ? [`<button class="btn btn-sm btn-primary" data-new-expense>${icon("plus")} Log expense</button>`]
          : []
      )}
      ${
        expenses.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Date</th><th>Description</th><th>Category</th><th>Supplier</th><th class="num">Amount</th><th>Status</th><th class="actions">Actions</th></tr></thead>
              <tbody>${expenses
                .map(
                  (expense) => `<tr>
                    <td>${esc(fmtDate(expense.expense_date, "short"))}</td>
                    <td><div class="title-cell">${esc(expense.description)}</div>${expense.reference ? `<div class="sub-cell">${esc(expense.reference)}</div>` : ""}</td>
                    <td>${esc(expense.category)}</td>
                    <td>${esc(expense.supplier_name || "—")}</td>
                    <td class="num">${money(expense.amount, currency)}</td>
                    <td>${statusBadge(expense.status)}</td>
                    <td class="actions">
                      ${
                        can("finance.write") && ["draft", "rejected"].includes(expense.status)
                          ? `<button class="btn btn-sm btn-ghost" data-expense-edit="${esc(expense.id)}" title="Edit">${icon("edit")}</button>
                             <button class="btn btn-sm btn-ghost" data-expense-submit="${esc(expense.id)}" title="Submit for approval">${icon("check")}</button>`
                          : ""
                      }
                      ${
                        can("finance.write") && expense.status === "approved"
                          ? `<button class="btn btn-sm btn-success" data-expense-pay="${esc(expense.id)}">Mark paid</button>`
                          : ""
                      }
                    </td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : `<div class="card-body">${emptyState(
              "wallet",
              "No expenses yet",
              "Log a cost to start tracking actual spend against budget.",
              can("finance.write")
                ? `<button class="btn btn-primary" data-new-expense>${icon("plus")} Log expense</button>`
                : ""
            )}</div>`
      }
    </section>

    <section class="card">
      ${sectionHead(
        "Commitments",
        "Reserved budget and supplier orders",
        can("finance.write")
          ? [`<button class="btn btn-sm btn-primary" data-new-commitment>${icon("plus")} New commitment</button>`]
          : []
      )}
      ${
        commitments.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Date</th><th>Description</th><th>Supplier</th><th class="num">Amount</th><th>Status</th><th>Source</th><th class="actions">Actions</th></tr></thead>
              <tbody>${commitments
                .map(
                  (commitment) => `<tr>
                    <td>${esc(fmtDate(commitment.committed_date, "short"))}</td>
                    <td class="title-cell">${esc(commitment.description)}</td>
                    <td>${esc(commitment.supplier_name || "—")}</td>
                    <td class="num">${money(commitment.amount, currency)}</td>
                    <td>${statusBadge(commitment.status)}</td>
                    <td>${commitment.lpo_id ? `<span class="badge badge-issued">LPO</span>` : `<span class="muted small">Manual</span>`}</td>
                    <td class="actions">${
                      can("finance.write") && !commitment.lpo_id
                        ? `<button class="btn btn-sm btn-ghost" data-commitment-edit="${esc(commitment.id)}" title="Edit">${icon("edit")}</button>`
                        : ""
                    }</td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : `<div class="card-body">${emptyState(
              "package",
              "No commitments",
              "Commitments reserve budget for orders before invoices arrive."
            )}</div>`
      }
    </section>`;

  const reload = () => paintFinance(host, project);
  host.querySelectorAll("[data-new-expense]").forEach((button) =>
    button.addEventListener("click", () => openExpenseModal(null, { projectId: project.id, onDone: reload }))
  );
  host.querySelectorAll("[data-new-commitment]").forEach((button) =>
    button.addEventListener("click", () =>
      openCommitmentModal(null, { projectId: project.id, onDone: reload })
    )
  );
  host.querySelectorAll("[data-expense-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const expense = expenses.find((row) => row.id === button.dataset.expenseEdit);
      if (expense) openExpenseModal(expense, { projectId: project.id, onDone: reload });
    });
  });
  host.querySelectorAll("[data-expense-submit]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const result = await apiPost(`/finance/expenses/${button.dataset.expenseSubmit}/submit`);
        toast(result.status === "approved" ? "Expense approved automatically" : "Expense submitted for approval");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-expense-pay]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await apiPost(`/finance/expenses/${button.dataset.expensePay}/pay`);
        toast("Expense marked paid");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-commitment-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const commitment = commitments.find((row) => row.id === button.dataset.commitmentEdit);
      if (commitment) openCommitmentModal(commitment, { projectId: project.id, onDone: reload });
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Procurement                                                                */
/* -------------------------------------------------------------------------- */
function procurementDetailModal({ title, subtitle, rows, itemsTable, footer = "" }) {
  openModal({
    title,
    subtitle,
    size: "wide",
    body: `<dl class="detail-list">${rows
      .map(([label, value]) => `<div class="detail-row"><dt>${esc(label)}</dt><dd>${value}</dd></div>`)
      .join("")}</dl>${itemsTable || ""}${footer}`,
    footer: `<button type="button" class="btn btn-secondary" data-close>Close</button>`,
    onMount: (api) => {
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
    },
  });
}

function procurementItemsTable(items, priceKey, currency) {
  return `<div class="split-label" style="margin-top:18px">Items</div>
    <div class="table-wrap"><table class="table">
      <thead><tr><th>Description</th><th class="num">Qty</th><th>Unit</th><th class="num">Rate</th><th class="num">Amount</th></tr></thead>
      <tbody>${(items || [])
        .map(
          (item) => `<tr>
            <td class="title-cell">${esc(item.description)}</td>
            <td class="num">${number(item.quantity, 2)}</td>
            <td>${esc(item.unit)}</td>
            <td class="num">${money(item[priceKey], currency)}</td>
            <td class="num">${money(item.amount, currency)}</td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;
}

async function paintProcurement(host, project) {
  const currency = state.me?.active_company?.currency || "USD";
  host.innerHTML = spinner("Loading procurement…");
  const [prData, lpoData] = await Promise.all([
    apiGet(`/procurement/purchase-requests?project_id=${encodeURIComponent(project.id)}&page_size=200`),
    apiGet(`/procurement/lpos?project_id=${encodeURIComponent(project.id)}&page_size=200`),
  ]);
  const requests = prData.items || [];
  const lpos = lpoData.items || [];

  host.innerHTML = `
    <section class="card" style="margin-bottom:18px">
      ${sectionHead(
        "Purchase requests",
        "Requests for materials, equipment or subcontract work",
        can("procurement.write")
          ? [`<button class="btn btn-sm btn-primary" data-new-pr>${icon("plus")} Purchase request</button>`]
          : []
      )}
      ${
        requests.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Request</th><th>Required by</th><th class="num">Estimated</th><th>Status</th><th>Approval</th><th class="actions">Actions</th></tr></thead>
              <tbody>${requests
                .map(
                  (pr) => `<tr>
                    <td><div class="title-cell">${esc(pr.number)} · ${esc(pr.title)}</div><div class="sub-cell">Raised ${esc(fmtDate(pr.created_at, "short"))}</div></td>
                    <td>${esc(pr.required_by ? fmtDate(pr.required_by, "short") : "—")}</td>
                    <td class="num">${money(pr.total_amount, currency)}</td>
                    <td>${statusBadge(pr.status)}</td>
                    <td>${pr.approval_status ? statusBadge(pr.approval_status) : `<span class="muted">—</span>`}</td>
                    <td class="actions">
                      <button class="btn btn-sm btn-ghost" data-pr-view="${esc(pr.id)}" title="View">${icon("eye")}</button>
                      ${
                        can("procurement.write") && ["draft", "rejected"].includes(pr.status)
                          ? `<button class="btn btn-sm btn-ghost" data-pr-edit="${esc(pr.id)}" title="Edit">${icon("edit")}</button>
                             <button class="btn btn-sm btn-ghost" data-pr-submit="${esc(pr.id)}" title="Submit">${icon("check")}</button>`
                          : ""
                      }
                    </td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : `<div class="card-body">${emptyState(
              "package",
              "No purchase requests",
              "Raise a request when the site needs materials, equipment or subcontract work.",
              can("procurement.write")
                ? `<button class="btn btn-primary" data-new-pr>${icon("plus")} New request</button>`
                : ""
            )}</div>`
      }
    </section>

    <section class="card">
      ${sectionHead(
        "Purchase orders",
        "Priced orders issued to suppliers",
        can("procurement.write")
          ? [`<button class="btn btn-sm btn-primary" data-new-lpo>${icon("plus")} New LPO</button>`]
          : []
      )}
      ${
        lpos.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Order</th><th>Supplier</th><th>Delivery</th><th class="num">Total</th><th>Status</th><th>Approval</th><th class="actions">Actions</th></tr></thead>
              <tbody>${lpos
                .map(
                  (lpo) => `<tr>
                    <td><div class="title-cell">${esc(lpo.number)} · ${esc(lpo.title)}</div><div class="sub-cell">Raised ${esc(fmtDate(lpo.created_at, "short"))}</div></td>
                    <td>${esc(lpo.supplier_name || "—")}</td>
                    <td>${esc(lpo.delivery_date ? fmtDate(lpo.delivery_date, "short") : "—")}</td>
                    <td class="num">${money(lpo.total_amount, currency)}</td>
                    <td>${statusBadge(lpo.status)}</td>
                    <td>${lpo.approval_status ? statusBadge(lpo.approval_status) : `<span class="muted">—</span>`}</td>
                    <td class="actions">
                      <button class="btn btn-sm btn-ghost" data-lpo-view="${esc(lpo.id)}" title="View">${icon("eye")}</button>
                      ${
                        can("procurement.write") && ["draft", "rejected"].includes(lpo.status)
                          ? `<button class="btn btn-sm btn-ghost" data-lpo-edit="${esc(lpo.id)}" title="Edit">${icon("edit")}</button>
                             <button class="btn btn-sm btn-ghost" data-lpo-submit="${esc(lpo.id)}" title="Submit">${icon("check")}</button>`
                          : ""
                      }
                      ${
                        can("procurement.write") && lpo.status === "approved"
                          ? `<button class="btn btn-sm btn-success" data-lpo-issue="${esc(lpo.id)}">Issue</button>`
                          : ""
                      }
                    </td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : `<div class="card-body">${emptyState(
              "procurement",
              "No purchase orders",
              "Create an LPO directly or convert an approved purchase request.",
              can("procurement.write")
                ? `<button class="btn btn-primary" data-new-lpo>${icon("plus")} New LPO</button>`
                : ""
            )}</div>`
      }
      <div class="card-body" style="border-top:1px solid var(--line)">
        <a class="btn btn-sm btn-secondary" href="#/procurement">Open procurement workspace ${icon("arrowRight")}</a>
      </div>
    </section>`;

  const reload = () => paintProcurement(host, project);
  host.querySelectorAll("[data-new-pr]").forEach((button) =>
    button.addEventListener("click", () => openPRModal(null, { projectId: project.id, onDone: reload }))
  );
  host.querySelectorAll("[data-new-lpo]").forEach((button) =>
    button.addEventListener("click", () => openLPOModal(null, { projectId: project.id, onDone: reload }))
  );
  host.querySelectorAll("[data-pr-view]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const pr = await apiGet(`/procurement/purchase-requests/${button.dataset.prView}`);
        procurementDetailModal({
          title: `${pr.number} · ${pr.title}`,
          subtitle: `${project.name} · raised ${fmtDate(pr.created_at)}`,
          rows: [
            ["Status", statusBadge(pr.status)],
            ["Approval", pr.approval_status ? statusBadge(pr.approval_status) : "—"],
            ["Required by", esc(pr.required_by ? fmtDate(pr.required_by) : "—")],
            ["Estimated total", money(pr.total_amount, currency)],
            ["Justification", esc(pr.justification || "—")],
          ],
          itemsTable: procurementItemsTable(pr.items, "estimated_unit_price", currency),
        });
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-pr-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const pr = requests.find((row) => row.id === button.dataset.prEdit);
      if (pr) openPRModal(pr, { projectId: project.id, onDone: reload });
    });
  });
  host.querySelectorAll("[data-pr-submit]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const result = await apiPost(`/procurement/purchase-requests/${button.dataset.prSubmit}/submit`);
        toast(result.status === "approved" ? "Request approved automatically" : "Request submitted for approval");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-lpo-view]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const lpo = await apiGet(`/procurement/lpos/${button.dataset.lpoView}`);
        procurementDetailModal({
          title: `${lpo.number} · ${lpo.title}`,
          subtitle: `${lpo.supplier_name} · ${project.name}`,
          rows: [
            ["Status", statusBadge(lpo.status)],
            ["Approval", lpo.approval_status ? statusBadge(lpo.approval_status) : "—"],
            ["Delivery", esc(lpo.delivery_date ? fmtDate(lpo.delivery_date) : "—")],
            ["Subtotal", money(lpo.subtotal, currency)],
            ["Tax", `${number(lpo.tax_rate, 1)}% · ${money(lpo.tax_amount, currency)}`],
            ["Total", money(lpo.total_amount, currency)],
            ["Notes", esc(lpo.notes || "—")],
          ],
          itemsTable: procurementItemsTable(lpo.items, "unit_price", currency),
        });
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-lpo-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const lpo = lpos.find((row) => row.id === button.dataset.lpoEdit);
      if (lpo) openLPOModal(lpo, { projectId: project.id, onDone: reload });
    });
  });
  host.querySelectorAll("[data-lpo-submit]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const result = await apiPost(`/procurement/lpos/${button.dataset.lpoSubmit}/submit`);
        toast(result.status === "approved" ? "Order approved automatically" : "Order submitted for approval");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  host.querySelectorAll("[data-lpo-issue]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await apiPost(`/procurement/lpos/${button.dataset.lpoIssue}/issue`);
        toast("Purchase order issued · commitment recorded");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Site reports                                                               */
/* -------------------------------------------------------------------------- */
async function paintReports(host, project) {
  host.innerHTML = spinner("Loading site reports…");
  const data = await apiGet(`/site-reports?project_id=${encodeURIComponent(project.id)}&page_size=200`);
  const reports = data.items || [];

  host.innerHTML = `<section class="card">
    ${sectionHead(
      "Site reports",
      `${reports.length} field record${reports.length === 1 ? "" : "s"}`,
      can("site_reports.write")
        ? [`<button class="btn btn-sm btn-primary" data-new-report>${icon("plus")} New report</button>`]
        : []
    )}
    <div class="card-body">
      ${
        reports.length
          ? reports.map((report) => siteReportCard(report)).join("")
          : emptyState(
              "site",
              "No site reports yet",
              "File a daily report to record progress, workforce and issues.",
              can("site_reports.write")
                ? `<button class="btn btn-primary" data-new-report>${icon("plus")} New report</button>`
                : ""
            )
      }
    </div>
  </section>`;

  const reload = () => paintReports(host, project);
  host.querySelectorAll("[data-new-report]").forEach((button) =>
    button.addEventListener("click", () =>
      openSiteReportModal(null, { projectId: project.id, onDone: reload })
    )
  );
  bindSiteReportActions(host, reports, reload);
}

/* -------------------------------------------------------------------------- */
/* Documents                                                                  */
/* -------------------------------------------------------------------------- */
function documentIcon(document) {
  const type = String(document.content_type || "");
  if (type.startsWith("image/")) return "eye";
  if (type.includes("pdf")) return "report";
  if (type.includes("sheet") || type.includes("csv")) return "charts";
  return "documents";
}

async function paintDocuments(host, project) {
  host.innerHTML = spinner("Loading documents…");
  const data = await apiGet(`/documents?project_id=${encodeURIComponent(project.id)}&page_size=200`);
  const documents = data.items || [];

  host.innerHTML = `<section class="card">
    ${sectionHead(
      "Project documents",
      `${documents.length} private file${documents.length === 1 ? "" : "s"}`,
      can("documents.write")
        ? [`<button class="btn btn-sm btn-primary" data-upload-document>${icon("upload")} Upload file</button>`]
        : []
    )}
    ${
      documents.length
        ? `<div class="table-wrap"><table class="table">
            <thead><tr><th>File</th><th>Category</th><th>Size</th><th>Uploaded</th><th class="actions">Actions</th></tr></thead>
            <tbody>${documents
              .map(
                (document) => `<tr>
                  <td>
                    <div class="cell-with-icon">
                      <span class="kpi-icon teal" style="width:30px;height:30px">${icon(documentIcon(document))}</span>
                      <div style="min-width:0">
                        <div class="title-cell truncate" title="${esc(document.name)}">${esc(document.name)}</div>
                        <div class="sub-cell">${esc(document.entity_type ? "Linked record" : "Project file")}</div>
                      </div>
                    </div>
                  </td>
                  <td>${esc(document.category)}</td>
                  <td>${esc(`${Math.max(1, Math.round(Number(document.size_bytes || 0) / 1024))} KB`)}</td>
                  <td><div>${esc(document.uploaded_by_name || "System")}</div><div class="sub-cell">${esc(fmtDate(document.created_at, "short"))}</div></td>
                  <td class="actions">
                    ${
                      String(document.content_type || "").startsWith("image/")
                        ? `<button class="btn btn-sm btn-ghost" data-document-preview="${esc(document.id)}" title="Preview">${icon("eye")}</button>`
                        : ""
                    }
                    <button class="btn btn-sm btn-ghost" data-document-download="${esc(document.id)}" title="Download">${icon("download")}</button>
                    ${
                      can("documents.write")
                        ? `<button class="btn btn-sm btn-ghost" data-document-delete="${esc(document.id)}" title="Delete">${icon("trash")}</button>`
                        : ""
                    }
                  </td>
                </tr>`
              )
              .join("")}</tbody>
          </table></div>`
        : `<div class="card-body">${emptyState(
            "documents",
            "No documents yet",
            "Upload drawings, contracts, photographs or certificates for this project.",
            can("documents.write")
              ? `<button class="btn btn-primary" data-upload-document>${icon("upload")} Upload file</button>`
              : ""
          )}</div>`
    }
  </section>`;

  const reload = () => paintDocuments(host, project);
  host.querySelectorAll("[data-upload-document]").forEach((button) =>
    button.addEventListener("click", () => uploadDocumentModal({ projectId: project.id, onDone: reload }))
  );
  host.querySelectorAll("[data-document-preview]").forEach((button) => {
    button.addEventListener("click", () => {
      const document = documents.find((row) => row.id === button.dataset.documentPreview);
      if (document) previewDocument(document).catch((error) => toast(error.message, "error"));
    });
  });
  host.querySelectorAll("[data-document-download]").forEach((button) => {
    button.addEventListener("click", () => {
      const document = documents.find((row) => row.id === button.dataset.documentDownload);
      if (document) downloadDocument(document);
    });
  });
  host.querySelectorAll("[data-document-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const document = documents.find((row) => row.id === button.dataset.documentDelete);
      if (!document) return;
      const confirmed = await confirmDialog({
        title: "Delete this document?",
        message: `“${document.name}” will be removed from private storage.`,
        confirmLabel: "Delete document",
        danger: true,
      });
      if (!confirmed) return;
      try {
        await apiDelete(`/documents/${document.id}`);
        toast("Document deleted");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Team                                                                       */
/* -------------------------------------------------------------------------- */
function openAddMemberModal(project, members, onDone) {
  apiGet("/team")
    .then((team) => {
      const assigned = new Set((members || []).map((member) => member.user_id));
      const available = (team || []).filter((member) => !assigned.has(member.user_id));
      if (!available.length) {
        toast("Everyone in the company is already on this project", "error");
        return;
      }
      formModal({
        title: "Add project member",
        subtitle: "Assign a colleague to this project.",
        fields: [
          {
            name: "user_id",
            label: "Team member",
            type: "select",
            required: true,
            options: available.map((member) => ({
              value: member.user_id,
              label: `${member.full_name} · ${member.role_label}`,
            })),
            span: 2,
          },
          { name: "project_role", label: "Project role", default: "Team member", span: 2, placeholder: "Site engineer" },
        ],
        values: { user_id: available[0].user_id, project_role: "Team member" },
        submitLabel: "Add member",
        onSubmit: async (values) => {
          await apiPost(`/projects/${project.id}/members`, {
            user_id: values.user_id,
            project_role: values.project_role || "Team member",
          });
          toast("Project member added");
          onDone?.();
        },
      });
    })
    .catch((error) => toast(error.message, "error"));
}

async function paintTeam(host, project) {
  host.innerHTML = spinner("Loading project team…");
  const members = await apiGet(`/projects/${encodeURIComponent(project.id)}/members`);

  host.innerHTML = `<section class="card">
    ${sectionHead(
      "Project team",
      `${members.length} member${members.length === 1 ? "" : "s"} assigned`,
      can("projects.write")
        ? [`<button class="btn btn-sm btn-primary" data-add-member>${icon("plus")} Add member</button>`]
        : []
    )}
    ${
      members.length
        ? `<div class="table-wrap"><table class="table">
            <thead><tr><th>Member</th><th>Project role</th><th class="actions">Actions</th></tr></thead>
            <tbody>${members
              .map(
                (member) => `<tr>
                  <td>
                    <div class="cell-with-icon">
                      <span class="avatar soft">${esc(
                        String(member.full_name || "?")
                          .trim()
                          .split(/\s+/)
                          .slice(0, 2)
                          .map((part) => part[0] || "")
                          .join("")
                          .toUpperCase()
                      )}</span>
                      <div><div class="title-cell">${esc(member.full_name)}</div><div class="sub-cell">${esc(member.email)}</div></div>
                    </div>
                  </td>
                  <td>${esc(member.project_role || "Team member")}</td>
                  <td class="actions">${
                    can("projects.write")
                      ? `<button class="btn btn-sm btn-ghost" data-remove-member="${esc(member.id)}" data-member-name="${esc(member.full_name)}" title="Remove from project">${icon("trash")}</button>`
                      : ""
                  }</td>
                </tr>`
              )
              .join("")}</tbody>
          </table></div>`
        : `<div class="card-body">${emptyState(
            "users",
            "No project members",
            "Add team members so they can be assigned work on this project.",
            can("projects.write")
              ? `<button class="btn btn-primary" data-add-member>${icon("plus")} Add member</button>`
              : ""
          )}</div>`
    }
  </section>`;

  const reload = () => paintTeam(host, project);
  host.querySelectorAll("[data-add-member]").forEach((button) =>
    button.addEventListener("click", () => openAddMemberModal(project, members, reload))
  );
  host.querySelectorAll("[data-remove-member]").forEach((button) => {
    button.addEventListener("click", async () => {
      const confirmed = await confirmDialog({
        title: `Remove ${button.dataset.memberName}?`,
        message: "They will be removed from this project. Company access is not changed.",
        confirmLabel: "Remove member",
        danger: true,
      });
      if (!confirmed) return;
      try {
        await apiDelete(`/projects/${project.id}/members/${button.dataset.removeMember}`);
        toast("Project member removed");
        reload();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* 3D model                                                                   */
/* -------------------------------------------------------------------------- */
async function paintModel(host, project, bag) {
  host.innerHTML = `<section class="card"><div class="card-body">${spinner("Loading 3D model…")}</div></section>`;
  const holder = document.createElement("div");
  host.innerHTML = "";
  host.appendChild(holder);
  bag.viewer?.destroy?.();
  bag.viewer = null;
  try {
    bag.viewer = await mountViewer(holder, project.id, {
      editable: can("models.write"),
      onSaved: () => toast("Model saved"),
    });
  } catch (error) {
    host.innerHTML = `<div class="info-banner warn">${icon("alert")}<span>${esc(error.message)}</span></div>`;
  }
}

/* -------------------------------------------------------------------------- */
/* Page                                                                       */
/* -------------------------------------------------------------------------- */
export async function render(container, params = {}) {
  const projectId = params.id;
  const requestedTab = params.tab || "overview";
  const tabs = visibleTabs();
  const activeTab = tabs.some((tab) => tab.id === requestedTab) ? requestedTab : "overview";
  const currency = state.me?.active_company?.currency || "USD";
  const bag = { viewer: null, selectedBudgetId: null };

  const summary = await apiGet(`/projects/${encodeURIComponent(projectId)}/summary`);
  const project = summary.project;
  const financials = summary.financials || {};

  container.innerHTML = `
    ${heroMarkup(project, financials, currency)}
    <div class="tabs">
      ${tabs
        .map(
          (tab) => `<a class="tab ${tab.id === activeTab ? "active" : ""}" href="#/projects/${esc(project.id)}/${tab.id}">
            ${icon(tab.icon)}<span style="margin-left:6px">${esc(tab.label)}</span>
          </a>`
        )
        .join("")}
    </div>
    <div id="project-tab-body"></div>`;

  const body = container.querySelector("#project-tab-body");

  container.querySelector("[data-project-back]")?.addEventListener("click", () => navigate("projects"));
  container.querySelector("[data-project-edit]")?.addEventListener("click", () =>
    openEditProject(project, () => navigate(`projects/${project.id}/${activeTab}`, true))
  );
  container.querySelectorAll("[data-project-task]").forEach((button) =>
    button.addEventListener("click", () =>
      openTaskModal(null, {
        projectId: project.id,
        onDone: () => navigate(`projects/${project.id}/tasks`, true),
      })
    )
  );
  container.querySelectorAll("[data-quick-action]").forEach((button) =>
    button.addEventListener("click", () => navigate(button.dataset.quickAction))
  );

  try {
    if (activeTab === "overview") {
      body.innerHTML = overviewMarkup(project, summary, currency);
    } else if (activeTab === "tasks") {
      await paintTasks(body, project, bag);
    } else if (activeTab === "budget") {
      await paintBudget(body, project, bag, bag.selectedBudgetId);
    } else if (activeTab === "finance") {
      await paintFinance(body, project);
    } else if (activeTab === "procurement") {
      await paintProcurement(body, project);
    } else if (activeTab === "reports") {
      await paintReports(body, project);
    } else if (activeTab === "documents") {
      await paintDocuments(body, project);
    } else if (activeTab === "team") {
      await paintTeam(body, project);
    } else if (activeTab === "model") {
      await paintModel(body, project, bag);
    }
  } catch (error) {
    body.innerHTML = `<div class="info-banner warn">${icon("alert")}<span>${esc(error.message)}</span></div>`;
    if (error.status === 401) throw error;
  }

  return () => {
    bag.viewer?.destroy?.();
    bag.viewer = null;
  };
}
