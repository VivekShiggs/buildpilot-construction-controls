import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, money, pct, statusLabel, todayISO } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, spinner, toast } from "../ui.js";
import { navigate } from "../runtime.js";
import { cashflowChart, donutChart, donutLegend } from "../charts.js";
import { loadProjects, pageHead, statusBadge } from "./shared.js";

const EXPENSE_STATUSES = ["draft", "submitted", "approved", "paid", "rejected"];
const COMMITMENT_STATUSES = ["open", "partially_invoiced", "closed", "cancelled"];
const CATEGORY_COLORS = ["#0e8b84", "#2c6bed", "#d98b0a", "#7c5cd6", "#e05656", "#3d8f4f", "#8a6a4a", "#94a7b8"];

/* -------------------------------------------------------------------------- */
/* Expense / commitment forms                                                 */
/* -------------------------------------------------------------------------- */
export async function openExpenseModal(expense = null, { projectId = "", onDone = null } = {}) {
  const [projects, suppliers, categoryData] = await Promise.all([
    loadProjects(),
    apiGet("/suppliers?page_size=200").catch(() => ({ items: [] })),
    apiGet("/finance/categories").catch(() => ({ categories: ["General"] })),
  ]);
  if (!projects.length) {
    toast("Create a project before logging an expense", "error");
    return;
  }
  const categories = categoryData.categories || ["General"];
  const supplierOptions = [
    { value: "", label: "No supplier" },
    ...(suppliers.items || []).map((supplier) => ({ value: supplier.id, label: supplier.name })),
  ];

  formModal({
    title: expense ? "Edit expense" : "Log expense",
    subtitle: expense ? `${expense.project_name} · ${statusLabel(expense.status)}` : "Capture a cost against the project budget.",
    fields: [
      ...(expense
        ? []
        : [
            {
              name: "project_id",
              label: "Project",
              type: "select",
              required: true,
              options: projects.map((project) => ({
                value: project.id,
                label: `${project.code} — ${project.name}`,
              })),
              span: 2,
            },
          ]),
      { name: "description", label: "Description", required: true, span: 2, placeholder: "e.g. Ready-mix concrete — slab 3" },
      { name: "category", label: "Category", type: "select", options: categories.map((value) => ({ value, label: value })) },
      { name: "amount", label: `Amount (${state.me?.active_company?.currency || "USD"})`, type: "number", min: 0.01, step: "0.01", required: true },
      { name: "expense_date", label: "Expense date", type: "date", required: true, default: todayISO() },
      { name: "supplier_id", label: "Supplier", type: "select", options: supplierOptions },
      { name: "reference", label: "Invoice / reference", placeholder: "INV-1042" },
    ],
    values: expense
      ? {
          description: expense.description,
          category: expense.category,
          amount: expense.amount,
          expense_date: expense.expense_date,
          supplier_id: expense.supplier_id || "",
          reference: expense.reference || "",
        }
      : {
          project_id: projectId || projects[0].id,
          category: categories[0],
          amount: "",
          expense_date: todayISO(),
          supplier_id: "",
          reference: "",
        },
    submitLabel: expense ? "Save expense" : "Log expense",
    onSubmit: async (values) => {
      const payload = {
        description: values.description,
        category: values.category || "General",
        amount: Number(values.amount || 0),
        expense_date: values.expense_date,
        supplier_id: values.supplier_id || null,
        reference: values.reference || "",
      };
      if (expense) {
        await apiPatch(`/finance/expenses/${expense.id}`, payload);
        toast("Expense updated");
      } else {
        await apiPost("/finance/expenses", { ...payload, project_id: values.project_id });
        toast("Expense logged as draft");
      }
      onDone?.();
    },
  });
}

export async function openCommitmentModal(commitment = null, { projectId = "", onDone = null } = {}) {
  const [projects, suppliers] = await Promise.all([
    loadProjects(),
    apiGet("/suppliers?page_size=200").catch(() => ({ items: [] })),
  ]);
  if (!projects.length) {
    toast("Create a project before recording a commitment", "error");
    return;
  }
  const supplierOptions = [
    { value: "", label: "No supplier" },
    ...(suppliers.items || []).map((supplier) => ({ value: supplier.id, label: supplier.name })),
  ];

  formModal({
    title: commitment ? "Edit commitment" : "New commitment",
    subtitle: "Commitments reserve budget before an expense is invoiced.",
    fields: [
      ...(commitment
        ? []
        : [
            {
              name: "project_id",
              label: "Project",
              type: "select",
              required: true,
              options: projects.map((project) => ({
                value: project.id,
                label: `${project.code} — ${project.name}`,
              })),
              span: 2,
            },
          ]),
      { name: "description", label: "Description", required: true, span: 2 },
      { name: "amount", label: `Amount (${state.me?.active_company?.currency || "USD"})`, type: "number", min: 0.01, step: "0.01", required: true },
      { name: "committed_date", label: "Committed date", type: "date", required: true, default: todayISO() },
      { name: "supplier_id", label: "Supplier", type: "select", options: supplierOptions },
      {
        name: "status",
        label: "Status",
        type: "select",
        options: COMMITMENT_STATUSES.map((value) => ({ value, label: statusLabel(value) })),
      },
    ],
    values: commitment
      ? {
          description: commitment.description,
          amount: commitment.amount,
          committed_date: commitment.committed_date,
          supplier_id: commitment.supplier_id || "",
          status: commitment.status,
        }
      : {
          project_id: projectId || projects[0].id,
          amount: "",
          committed_date: todayISO(),
          supplier_id: "",
          status: "open",
        },
    submitLabel: commitment ? "Save commitment" : "Create commitment",
    onSubmit: async (values) => {
      const payload = {
        description: values.description,
        amount: Number(values.amount || 0),
        committed_date: values.committed_date,
        supplier_id: values.supplier_id || null,
        status: values.status,
      };
      if (commitment) {
        await apiPatch(`/finance/commitments/${commitment.id}`, payload);
        toast("Commitment updated");
      } else {
        await apiPost("/finance/commitments", { ...payload, project_id: values.project_id });
        toast("Commitment created");
      }
      onDone?.();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const stateData = {
    tab: "expenses",
    summary: null,
    projects: [],
    expenses: [],
    commitments: [],
    forecast: null,
    forecastProjectId: "",
  };
  const expenseFilters = { search: "", project_id: "", status: "" };
  const commitmentFilters = { project_id: "", status: "" };

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Commercial",
      title: "Finance",
      sub: "Budget, actual spend, commitments and the forward forecast.",
      actions: [
        can("finance.write")
          ? `<button class="btn btn-secondary" data-new-commitment>${icon("plus")} Commitment</button>
             <button class="btn btn-primary" data-new-expense>${icon("plus")} Log expense</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="kpi-grid" id="finance-kpis">${spinner("Loading financials…")}</div>
    <div class="tabs" id="finance-tabs">
      <button class="tab active" data-finance-tab="expenses">Expenses</button>
      <button class="tab" data-finance-tab="commitments">Commitments</button>
      <button class="tab" data-finance-tab="forecast">Forecast</button>
      <button class="tab" data-finance-tab="projects">By project</button>
    </div>
    <div id="finance-body">${spinner("Loading…")}</div>`;

  const kpis = container.querySelector("#finance-kpis");
  const body = container.querySelector("#finance-body");

  function paintKpis() {
    const summary = stateData.summary || {};
    const budget = Number(summary.budget || 0);
    const actual = Number(summary.actual || 0);
    const committed = Number(summary.committed || 0);
    const available = Number(summary.available || 0);
    const utilisation = budget ? ((actual + committed) / budget) * 100 : 0;
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon blue">${icon("wallet")}</span><span>Approved budget</span></div><div class="kpi-value">${money(budget, currency, true)}</div><div class="kpi-foot">${money(summary.contract_value, currency, true)} contract value</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon teal">${icon("dollar")}</span><span>Actual spend</span></div><div class="kpi-value">${money(actual, currency, true)}</div><div class="kpi-foot">Approved &amp; paid expenses</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("package")}</span><span>Committed</span></div><div class="kpi-value">${money(committed, currency, true)}</div><div class="kpi-foot">Open commitments &amp; LPOs</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon ${available < 0 ? "red" : "green"}">${icon("trendUp")}</span><span>Available</span></div><div class="kpi-value">${money(available, currency, true)}</div><div class="kpi-foot">${pct(utilisation, 1)} of budget used</div></div>`;
  }

  function expenseTable() {
    const rows = stateData.expenses.filter((expense) => {
      if (expenseFilters.project_id && expense.project_id !== expenseFilters.project_id) return false;
      if (expenseFilters.status && expense.status !== expenseFilters.status) return false;
      if (expenseFilters.search) {
        const haystack = `${expense.description} ${expense.reference} ${expense.supplier_name}`.toLowerCase();
        if (!haystack.includes(expenseFilters.search.toLowerCase())) return false;
      }
      return true;
    });
    if (!rows.length) {
      return emptyState(
        "wallet",
        stateData.expenses.length ? "No matching expenses" : "No expenses yet",
        stateData.expenses.length
          ? "Clear the filters to see the full ledger."
          : "Log the first cost against the project budget."
      );
    }
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Date</th><th>Description</th><th>Project</th><th>Category</th><th>Supplier</th><th class="num">Amount</th><th>Status</th><th class="actions">Actions</th></tr></thead>
      <tbody>${rows
        .map(
          (expense) => `<tr>
            <td>${esc(fmtDate(expense.expense_date, "short"))}</td>
            <td><div class="title-cell">${esc(expense.description)}</div>${expense.reference ? `<div class="sub-cell">${esc(expense.reference)}</div>` : ""}</td>
            <td>${esc(expense.project_name || "—")}</td>
            <td>${esc(expense.category)}</td>
            <td>${esc(expense.supplier_name || "—")}</td>
            <td class="num">${esc(money(expense.amount, currency))}</td>
            <td>${statusBadge(expense.status)}</td>
            <td class="actions">
              ${
                can("finance.write") && ["draft", "rejected"].includes(expense.status)
                  ? `<button class="btn btn-sm btn-ghost" data-expense-edit="${esc(expense.id)}" title="Edit">${icon("edit")}</button>
                     <button class="btn btn-sm btn-ghost" data-expense-submit="${esc(expense.id)}" title="Submit for approval">${icon("check")}</button>
                     <button class="btn btn-sm btn-ghost" data-expense-delete="${esc(expense.id)}" title="Delete">${icon("trash")}</button>`
                  : ""
              }
              ${
                can("finance.write") && expense.status === "approved"
                  ? `<button class="btn btn-sm btn-success" data-expense-pay="${esc(expense.id)}">Mark paid</button>`
                  : ""
              }
              ${
                expense.status === "submitted"
                  ? `<a class="btn btn-sm btn-ghost" href="#/approvals" title="Open approvals">${icon("approvals")}</a>`
                  : ""
              }
              ${expense.status === "paid" ? `<span class="small muted">Paid</span>` : ""}
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;
  }

  async function paintExpenses() {
    body.innerHTML = `
      <div class="card" style="margin-bottom:16px">
        <div class="card-body tight">
          <div class="filters">
            <div class="search-box">${icon("search")}<input class="input" id="expense-search" placeholder="Search expenses…" aria-label="Search expenses" /></div>
            <select class="select" id="expense-project"><option value="">All projects</option>${stateData.projects
              .map((project) => `<option value="${esc(project.id)}" ${expenseFilters.project_id === project.id ? "selected" : ""}>${esc(project.code)} — ${esc(project.name)}</option>`)
              .join("")}</select>
            <select class="select" id="expense-status"><option value="">All statuses</option>${EXPENSE_STATUSES.map(
              (status) => `<option value="${status}" ${expenseFilters.status === status ? "selected" : ""}>${esc(statusLabel(status))}</option>`
            ).join("")}</select>
            <span class="small muted" id="expense-count"></span>
          </div>
        </div>
      </div>
      <div class="card"><div id="expense-table">${expenseTable()}</div></div>`;
    const table = body.querySelector("#expense-table");
    const count = body.querySelector("#expense-count");
    count.textContent = `${stateData.expenses.length} expense${stateData.expenses.length === 1 ? "" : "s"}`;
    const search = body.querySelector("#expense-search");
    search.value = expenseFilters.search;
    let timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      const value = search.value.trim();
      timer = setTimeout(() => {
        expenseFilters.search = value;
        table.innerHTML = expenseTable();
        bindExpenseActions();
      }, 220);
    });
    body.querySelector("#expense-project").addEventListener("change", (event) => {
      expenseFilters.project_id = event.target.value;
      table.innerHTML = expenseTable();
      bindExpenseActions();
    });
    body.querySelector("#expense-status").addEventListener("change", (event) => {
      expenseFilters.status = event.target.value;
      table.innerHTML = expenseTable();
      bindExpenseActions();
    });
    bindExpenseActions();
  }

  function bindExpenseActions() {
    body.querySelectorAll("[data-expense-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const expense = stateData.expenses.find((row) => row.id === button.dataset.expenseEdit);
        if (expense) openExpenseModal(expense, { onDone: load });
      });
    });
    body.querySelectorAll("[data-expense-submit]").forEach((button) => {
      button.addEventListener("click", async () => {
        try {
          const result = await apiPost(`/finance/expenses/${button.dataset.expenseSubmit}/submit`);
          toast(
            result.status === "approved"
              ? "Expense approved automatically"
              : "Expense submitted for approval"
          );
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
    body.querySelectorAll("[data-expense-pay]").forEach((button) => {
      button.addEventListener("click", async () => {
        try {
          await apiPost(`/finance/expenses/${button.dataset.expensePay}/pay`);
          toast("Expense marked paid");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
    body.querySelectorAll("[data-expense-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const expense = stateData.expenses.find((row) => row.id === button.dataset.expenseDelete);
        if (!expense) return;
        const confirmed = await confirmDialog({
          title: "Delete this expense?",
          message: `${expense.description} · ${money(expense.amount, expense.currency || currency)}`,
          confirmLabel: "Delete expense",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/finance/expenses/${expense.id}`);
          toast("Expense deleted");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  function commitmentTable() {
    const rows = stateData.commitments.filter((commitment) => {
      if (commitmentFilters.project_id && commitment.project_id !== commitmentFilters.project_id) return false;
      if (commitmentFilters.status && commitment.status !== commitmentFilters.status) return false;
      return true;
    });
    if (!rows.length) {
      return emptyState(
        "package",
        stateData.commitments.length ? "No matching commitments" : "No commitments yet",
        stateData.commitments.length
          ? "Clear the filters to see all commitments."
          : "Commitments reserve budget for orders before invoices arrive."
      );
    }
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Date</th><th>Description</th><th>Project</th><th>Supplier</th><th class="num">Amount</th><th>Status</th><th>Source</th><th class="actions">Actions</th></tr></thead>
      <tbody>${rows
        .map(
          (commitment) => `<tr>
            <td>${esc(fmtDate(commitment.committed_date, "short"))}</td>
            <td class="title-cell">${esc(commitment.description)}</td>
            <td>${esc(commitment.project_name || "—")}</td>
            <td>${esc(commitment.supplier_name || "—")}</td>
            <td class="num">${esc(money(commitment.amount, currency))}</td>
            <td>${statusBadge(commitment.status)}</td>
            <td>${commitment.lpo_id ? `<span class="badge badge-issued">LPO</span>` : `<span class="muted">Manual</span>`}</td>
            <td class="actions">
              ${
                can("finance.write") && !commitment.lpo_id
                  ? `<button class="btn btn-sm btn-ghost" data-commitment-edit="${esc(commitment.id)}" title="Edit">${icon("edit")}</button>
                     <button class="btn btn-sm btn-ghost" data-commitment-delete="${esc(commitment.id)}" title="Delete">${icon("trash")}</button>`
                  : ""
              }
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;
  }

  function paintCommitments() {
    body.innerHTML = `
      <div class="card" style="margin-bottom:16px">
        <div class="card-body tight">
          <div class="filters">
            <select class="select" id="commitment-project"><option value="">All projects</option>${stateData.projects
              .map((project) => `<option value="${esc(project.id)}" ${commitmentFilters.project_id === project.id ? "selected" : ""}>${esc(project.code)} — ${esc(project.name)}</option>`)
              .join("")}</select>
            <select class="select" id="commitment-status"><option value="">All statuses</option>${COMMITMENT_STATUSES.map(
              (status) => `<option value="${status}" ${commitmentFilters.status === status ? "selected" : ""}>${esc(statusLabel(status))}</option>`
            ).join("")}</select>
            <span class="small muted">${stateData.commitments.length} commitment${stateData.commitments.length === 1 ? "" : "s"}</span>
          </div>
        </div>
      </div>
      <div class="card"><div id="commitment-table">${commitmentTable()}</div></div>`;
    const table = body.querySelector("#commitment-table");
    body.querySelector("#commitment-project").addEventListener("change", (event) => {
      commitmentFilters.project_id = event.target.value;
      table.innerHTML = commitmentTable();
      bindCommitmentActions();
    });
    body.querySelector("#commitment-status").addEventListener("change", (event) => {
      commitmentFilters.status = event.target.value;
      table.innerHTML = commitmentTable();
      bindCommitmentActions();
    });
    bindCommitmentActions();
  }

  function bindCommitmentActions() {
    body.querySelectorAll("[data-commitment-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const commitment = stateData.commitments.find((row) => row.id === button.dataset.commitmentEdit);
        if (commitment) openCommitmentModal(commitment, { onDone: load });
      });
    });
    body.querySelectorAll("[data-commitment-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const commitment = stateData.commitments.find((row) => row.id === button.dataset.commitmentDelete);
        if (!commitment) return;
        const confirmed = await confirmDialog({
          title: "Delete this commitment?",
          message: `“${commitment.description}” reserves ${money(commitment.amount, currency)} of budget.`,
          confirmLabel: "Delete commitment",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/finance/commitments/${commitment.id}`);
          toast("Commitment deleted");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  async function paintForecast() {
    if (!stateData.projects.length) {
      body.innerHTML = emptyState("charts", "No projects to forecast", "Create a project to see a cash-flow forecast.");
      return;
    }
    if (!stateData.forecastProjectId) stateData.forecastProjectId = stateData.projects[0].id;
    body.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="card-body tight"><div class="filters">
      <select class="select" id="forecast-project" style="min-width:280px">${stateData.projects
        .map((project) => `<option value="${esc(project.id)}" ${project.id === stateData.forecastProjectId ? "selected" : ""}>${esc(project.code)} — ${esc(project.name)}</option>`)
        .join("")}</select>
      <a class="btn btn-sm btn-secondary" href="#/projects/${esc(stateData.forecastProjectId)}">${icon("external")} Open project</a>
      <span class="small muted">Six months forward, based on budget and open commitments.</span>
    </div></div></div><div id="forecast-content">${spinner("Building forecast…")}</div>`;
    body.querySelector("#forecast-project").addEventListener("change", async (event) => {
      stateData.forecastProjectId = event.target.value;
      await loadForecast();
      paintForecastResult();
    });
    await loadForecast();
    paintForecastResult();
  }

  async function loadForecast() {
    stateData.forecast = await apiGet(`/finance/forecast?project_id=${stateData.forecastProjectId}`);
  }

  function paintForecastResult() {
    const target = body.querySelector("#forecast-content");
    if (!target) return;
    const forecast = stateData.forecast;
    if (!forecast) {
      target.innerHTML = `<div class="modal-error">Forecast unavailable.</div>`;
      return;
    }
    const totals = forecast.totals || {};
    const categoryRows = (forecast.by_category || []).map((row, index) => ({
      label: row.category,
      value: row.amount,
      color: CATEGORY_COLORS[index % CATEGORY_COLORS.length],
    }));
    const totalCategory = categoryRows.reduce((sum, row) => sum + row.value, 0);
    target.innerHTML = `
      <div class="summary-strip" style="grid-template-columns:repeat(4,minmax(0,1fr))">
        <div class="summary-tile"><div class="label">Budget</div><div class="value">${money(totals.budget_total, currency, true)}</div><div class="sub">Approved budget</div></div>
        <div class="summary-tile"><div class="label">Actual</div><div class="value">${money(totals.actual_spend, currency, true)}</div><div class="sub">Paid &amp; approved</div></div>
        <div class="summary-tile"><div class="label">Committed</div><div class="value">${money(totals.committed, currency, true)}</div><div class="sub">Open commitments</div></div>
        <div class="summary-tile"><div class="label">Forecast final cost</div><div class="value">${money(totals.forecast_final_cost, currency, true)}</div><div class="sub">Variance ${money(totals.variance, currency, true)}</div></div>
      </div>
      <div class="grid grid-sidebar">
        <section class="card">
          <div class="card-head">
            <div><h2>Cash flow &amp; forecast</h2><div class="sub">Actual, committed and forecast by month</div></div>
            <div class="actions"><span class="chart-legend"><span><i class="legend-dot" style="background:#0e8b84"></i>Actual</span><span><i class="legend-dot" style="background:#2c6bed"></i>Committed</span><span><i class="legend-dot" style="background:#d98b0a"></i>Forecast</span></span></div>
          </div>
          <div class="card-body">${cashflowChart(forecast.series, currency)}</div>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Spend by category</h2><div class="sub">Approved &amp; paid expenses</div></div></div>
          <div class="card-body">
            ${
              categoryRows.length
                ? `<div style="display:flex;justify-content:center;margin-bottom:14px">${donutChart(categoryRows)}</div>${donutLegend(
                    categoryRows,
                    (value) => money(value, currency, true)
                  )}`
                : `<div class="empty small">No approved expenses yet.</div>`
            }
            ${
              categoryRows.length
                ? `<div class="small muted" style="margin-top:12px;text-align:center">Total categorised: ${money(totalCategory, currency)}</div>`
                : ""
            }
          </div>
        </section>
      </div>`;
  }

  function paintProjects() {
    if (!stateData.projects.length) {
      body.innerHTML = emptyState("projects", "No projects", "Create a project to see its financial position.");
      return;
    }
    body.innerHTML = `<div class="card">
      <div class="card-head"><div><h2>Project financial position</h2><div class="sub">Approved budgets, actual spend and open commitments</div></div></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>Project</th><th class="num">Budget</th><th class="num">Actual</th><th class="num">Committed</th><th class="num">Available</th><th>Utilisation</th></tr></thead>
        <tbody>${stateData.projects
          .map(
            (project) => `<tr data-finance-project="${esc(project.id)}" style="cursor:pointer">
              <td><div class="title-cell">${esc(project.name)}</div><div class="sub-cell">${esc(project.code)}</div></td>
              <td class="num">${esc(money(project.budget_total, currency))}</td>
              <td class="num">${esc(money(project.actual_spend, currency))}</td>
              <td class="num">${esc(money(project.committed, currency))}</td>
              <td class="num">${esc(money(project.available, currency))}</td>
              <td style="min-width:140px">
                <div class="progress"><span style="width:${Math.max(0, Math.min(100, project.utilisation_pct || 0))}%"></span></div>
                <div class="sub-cell">${pct(project.utilisation_pct || 0, 1)}</div>
              </td>
            </tr>`
          )
          .join("")}</tbody>
      </table></div>
    </div>`;
    body.querySelectorAll("[data-finance-project]").forEach((row) =>
      row.addEventListener("click", () => navigate(`projects/${row.dataset.financeProject}`))
    );
  }

  function paintBody() {
    container.querySelectorAll("[data-finance-tab]").forEach((tab) =>
      tab.classList.toggle("active", tab.dataset.financeTab === stateData.tab)
    );
    if (stateData.tab === "expenses") paintExpenses();
    else if (stateData.tab === "commitments") paintCommitments();
    else if (stateData.tab === "forecast") {
      paintForecast().catch((error) => {
        body.innerHTML = `<div class="modal-error">${esc(error.message)}</div>`;
      });
    } else paintProjects();
  }

  async function load() {
    const [summary, projects, expenses, commitments] = await Promise.all([
      apiGet("/finance/summary"),
      loadProjects(),
      apiGet("/finance/expenses?page_size=200"),
      apiGet("/finance/commitments?page_size=200"),
    ]);
    stateData.summary = summary;
    stateData.projects = summary.projects?.length ? summary.projects : projects;
    stateData.expenses = expenses.items || [];
    stateData.commitments = commitments.items || [];
    paintKpis();
    paintBody();
  }

  container.querySelectorAll("[data-finance-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      stateData.tab = tab.dataset.financeTab;
      paintBody();
    });
  });
  container.querySelector("[data-new-expense]")?.addEventListener("click", () =>
    openExpenseModal(null, { onDone: load })
  );
  container.querySelector("[data-new-commitment]")?.addEventListener("click", () =>
    openCommitmentModal(null, { onDone: load })
  );

  await load();
  return null;
}
