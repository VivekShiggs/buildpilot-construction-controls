import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, money, roleLabel, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, spinner, toast } from "../ui.js";
import { approvalCard, bindApprovalActions, pageHead } from "./shared.js";

const APPROVER_ROLES = [
  "owner",
  "admin",
  "project_manager",
  "finance",
  "procurement",
  "site_engineer",
];

const ENTITY_TYPES = [
  { value: "expense", label: "Expense" },
  { value: "purchase_request", label: "Purchase request" },
  { value: "lpo", label: "Local purchase order" },
];

function typeLabel(value) {
  return ENTITY_TYPES.find((row) => row.value === value)?.label || statusLabel(value);
}

/* -------------------------------------------------------------------------- */
/* Workflow editor                                                            */
/* -------------------------------------------------------------------------- */
function stepRow(step = {}) {
  return `<div class="line-item" data-wf-step style="grid-template-columns:minmax(0,1fr) minmax(0,1fr) 28px">
    <select class="select" data-wf-role>${APPROVER_ROLES.map(
      (role) => `<option value="${role}" ${step.role === role ? "selected" : ""}>${esc(roleLabel(role))}</option>`
    ).join("")}</select>
    <input class="input" data-wf-label placeholder="Step label (optional)" value="${esc(step.label || "")}" />
    <button type="button" class="remove-line" data-wf-remove aria-label="Remove step">${icon("trash")}</button>
  </div>`;
}

function stepsEditor(steps) {
  return `<div class="split-label" style="margin-top:16px">Approval steps</div>
    <div class="line-items" data-wf-steps>
      ${(steps && steps.length ? steps : [{ role: "project_manager" }]).map(stepRow).join("")}
    </div>
    <div class="row" style="margin-top:8px">
      <button type="button" class="btn btn-sm btn-secondary" data-wf-add>${icon("plus")} Add step</button>
      <span class="field-hint">Steps run in order. Owners and administrators can override any step.</span>
    </div>`;
}

function openWorkflowModal(workflow = null, onDone = () => {}) {
  const isEdit = Boolean(workflow);
  formModal({
    title: isEdit ? "Edit approval workflow" : "New approval workflow",
    subtitle: "Decide who signs off expenses, requests and purchase orders.",
    size: "wide",
    fields: [
      { name: "name", label: "Workflow name", required: true, span: 2 },
      {
        name: "entity_type",
        label: "Applies to",
        type: "select",
        options: ENTITY_TYPES,
      },
      {
        name: "min_amount",
        label: "Minimum amount",
        type: "number",
        min: 0,
        step: "0.01",
        default: workflow?.min_amount ?? 0,
        hint: "The workflow applies at or above this amount.",
      },
      ...(isEdit
        ? [{ name: "is_active", label: "Active workflow", type: "checkbox", default: workflow.is_active, span: 2 }]
        : []),
    ],
    values: workflow
      ? {
          name: workflow.name,
          entity_type: workflow.entity_type,
          min_amount: workflow.min_amount,
          is_active: workflow.is_active,
        }
      : {
          name: "",
          entity_type: "expense",
          min_amount: 0,
        },
    extraHtml: stepsEditor(workflow?.steps),
    mount: (api) => {
      const steps = api.wrapper.querySelector("[data-wf-steps]");
      api.wrapper.querySelector("[data-wf-add]").addEventListener("click", () => {
        steps.insertAdjacentHTML("beforeend", stepRow({ role: "finance" }));
      });
      steps.addEventListener("click", (event) => {
        const button = event.target.closest("[data-wf-remove]");
        if (!button) return;
        if (steps.querySelectorAll("[data-wf-step]").length <= 1) {
          toast("A workflow needs at least one step", "error");
          return;
        }
        button.closest("[data-wf-step]").remove();
      });
    },
    submitLabel: isEdit ? "Save workflow" : "Create workflow",
    onSubmit: async (values, api) => {
      const rows = [...api.wrapper.querySelectorAll("[data-wf-step]")].map((row) => ({
        role: row.querySelector("[data-wf-role]").value,
        label: row.querySelector("[data-wf-label]").value.trim(),
      }));
      if (!rows.length) throw new Error("Add at least one approval step");
      const payload = {
        name: values.name,
        entity_type: values.entity_type,
        min_amount: Number(values.min_amount || 0),
        steps: rows,
      };
      if (isEdit) {
        payload.is_active = Boolean(values.is_active);
        await apiPatch(`/approvals/workflows/${workflow.id}`, payload);
        toast("Workflow updated");
      } else {
        await apiPost("/approvals/workflows", payload);
        toast("Workflow created");
      }
      onDone();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const store = {
    tab: "queue",
    summary: { counts: {}, pending: 0, actionable_for_me: 0 },
    items: [],
    workflows: [],
  };

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Governance",
      title: "Approvals",
      sub: "Your decision queue, the audit trail and the rules behind it.",
      actions: [
        `<button class="btn btn-secondary" data-approval-refresh>${icon("refresh")} Refresh</button>`,
        can("company.manage")
          ? `<button class="btn btn-primary" data-workflow-new>${icon("plus")} New workflow</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="kpi-grid" id="approval-kpis"></div>
    <div class="tabs" id="approval-tabs">
      <button class="tab active" data-approval-tab="queue">My queue<span class="count" id="queue-count">0</span></button>
      <button class="tab" data-approval-tab="pending">All pending</button>
      <button class="tab" data-approval-tab="all">History</button>
      ${
        can("company.manage")
          ? `<button class="tab" data-approval-tab="workflows">Workflows</button>`
          : ""
      }
    </div>
    <div id="approval-body">${spinner("Loading approvals…")}</div>`;

  const kpis = container.querySelector("#approval-kpis");
  const body = container.querySelector("#approval-body");
  const queueCount = container.querySelector("#queue-count");

  function paintKpis() {
    const counts = store.summary.counts || {};
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon purple">${icon("approvals")}</span><span>Pending</span></div><div class="kpi-value">${store.summary.pending || 0}</div><div class="kpi-foot">Across all workflows</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("clock")}</span><span>Needs your decision</span></div><div class="kpi-value">${store.summary.actionable_for_me || 0}</div><div class="kpi-foot">Waiting on your role</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon green">${icon("check")}</span><span>Approved</span></div><div class="kpi-value">${counts.approved || 0}</div><div class="kpi-foot">Completed approvals</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon red">${icon("close")}</span><span>Rejected</span></div><div class="kpi-value">${counts.rejected || 0}</div><div class="kpi-foot">Review the audit trail</div></div>`;
    queueCount.textContent = String(store.summary.actionable_for_me || 0);
  }

  function paintApprovals() {
    if (!store.items.length) {
      const copy = {
        queue: ["You're all clear", "No approvals are waiting on your role right now."],
        pending: ["Nothing pending", "Every approval request has been decided."],
        all: ["No approval history", "Requests will appear here as soon as they are raised."],
      }[store.tab] || ["No approvals", "Nothing to show."];
      body.innerHTML = emptyState("approvals", copy[0], copy[1]);
      return;
    }
    body.innerHTML = `<div class="stack-sm" data-approval-list>${store.items
      .map((approval) => approvalCard(approval, currency, { actions: can("approvals.act") }))
      .join("")}</div>`;
    bindApprovalActions(body.querySelector("[data-approval-list]"), store.items, {
      currency,
      onDone: load,
    });
  }

  function paintWorkflows() {
    if (!can("company.manage")) {
      body.innerHTML = `<div class="info-banner warn">${icon("lock")}<span>Only owners and administrators can edit approval workflows.</span></div>`;
      return;
    }
    if (!store.workflows.length) {
      body.innerHTML = emptyState(
        "approvals",
        "No workflows",
        "Create a workflow to define who approves spend.",
        `<button class="btn btn-primary" data-workflow-new>${icon("plus")} New workflow</button>`
      );
      body.querySelector("[data-workflow-new]").addEventListener("click", () =>
        openWorkflowModal(null, load)
      );
      return;
    }
    body.innerHTML = `<div class="card"><div class="table-wrap"><table class="table">
      <thead><tr><th>Workflow</th><th>Applies to</th><th class="num">Minimum</th><th>Steps</th><th>Status</th><th class="actions">Actions</th></tr></thead>
      <tbody>${store.workflows
        .map(
          (workflow) => `<tr>
            <td><div class="title-cell">${esc(workflow.name)}</div><div class="sub-cell">Created ${esc(fmtDate(workflow.created_at, "short"))}</div></td>
            <td>${esc(typeLabel(workflow.entity_type))}</td>
            <td class="num">${esc(money(workflow.min_amount, currency))}</td>
            <td>
              <div class="row wrap" style="gap:4px">${(workflow.steps || [])
                .map(
                  (step) =>
                    `<span class="badge badge-planning">${esc(step.label || roleLabel(step.role))}</span>`
                )
                .join("")}</div>
            </td>
            <td><span class="badge badge-${workflow.is_active ? "active" : "planning"}">${workflow.is_active ? "Active" : "Inactive"}</span></td>
            <td class="actions">
              <button class="btn btn-sm btn-ghost" data-workflow-edit="${esc(workflow.id)}" title="Edit">${icon("edit")}</button>
              <button class="btn btn-sm btn-ghost" data-workflow-delete="${esc(workflow.id)}" title="Delete">${icon("trash")}</button>
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div></div>`;

    body.querySelectorAll("[data-workflow-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const workflow = store.workflows.find((row) => row.id === button.dataset.workflowEdit);
        if (workflow) openWorkflowModal(workflow, load);
      });
    });
    body.querySelectorAll("[data-workflow-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const workflow = store.workflows.find((row) => row.id === button.dataset.workflowDelete);
        if (!workflow) return;
        const confirmed = await confirmDialog({
          title: `Delete ${workflow.name}?`,
          message:
            "Workflows with approval history cannot be deleted. Deactivate them instead to keep the audit trail.",
          confirmLabel: "Delete workflow",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/approvals/workflows/${workflow.id}`);
          toast("Workflow deleted");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  function paintBody() {
    container.querySelectorAll("[data-approval-tab]").forEach((tab) =>
      tab.classList.toggle("active", tab.dataset.approvalTab === store.tab)
    );
    if (store.tab === "workflows") paintWorkflows();
    else paintApprovals();
  }

  async function load() {
    body.innerHTML = spinner("Loading approvals…");
    const params = new URLSearchParams({ page_size: "100" });
    if (store.tab === "queue") params.set("mine", "true");
    if (store.tab === "pending") params.set("status", "pending");
    const tasks = [
      apiGet("/approvals/summary"),
      store.tab === "workflows"
        ? Promise.resolve({ items: [] })
        : apiGet(`/approvals?${params.toString()}`),
      can("company.manage")
        ? apiGet("/approvals/workflows").catch(() => [])
        : Promise.resolve([]),
    ];
    const [summary, items, workflows] = await Promise.all(tasks);
    store.summary = summary || store.summary;
    store.items = items.items || [];
    store.workflows = workflows || [];
    paintKpis();
    paintBody();
  }

  container.querySelectorAll("[data-approval-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      store.tab = tab.dataset.approvalTab;
      load().catch((error) => {
        body.innerHTML = `<div class="modal-error">${esc(error.message)}</div>`;
      });
    });
  });
  container.querySelector("[data-approval-refresh]")?.addEventListener("click", () =>
    load().catch((error) => toast(error.message, "error"))
  );
  container.querySelector("[data-workflow-new]")?.addEventListener("click", () =>
    openWorkflowModal(null, load)
  );

  await load();
  return null;
}
