import { apiGet, download } from "../api.js";
import { state } from "../store.js";
import { esc, fmtDate, fmtDateTime, money, pct } from "../format.js";
import { icon } from "../icons.js";
import { emptyState, spinner, toast } from "../ui.js";
import { navigate } from "../runtime.js";
import { donutChart, donutLegend } from "../charts.js";
import { loadProjects, pageHead } from "./shared.js";

const EXPORTS = {
  projects: {
    icon: "projects",
    description: "Every project with contract, budget, spend and utilisation.",
    perProject: false,
    filename: "buildpilot-projects.csv",
  },
  financial: {
    icon: "wallet",
    description: "Expense ledger with category, supplier, status and approval date.",
    perProject: true,
    filename: "buildpilot-expenses.csv",
  },
  tasks: {
    icon: "tasks",
    description: "Programme items by project, status, priority and assignee.",
    perProject: true,
    filename: "buildpilot-tasks.csv",
  },
  procurement: {
    icon: "procurement",
    description: "Purchase requests and LPOs with amounts and approval status.",
    perProject: true,
    filename: "buildpilot-procurement.csv",
  },
  approvals: {
    icon: "approvals",
    description: "Approval audit trail: who decided, at which step, and when.",
    perProject: false,
    filename: "buildpilot-approvals.csv",
  },
  "site-reports": {
    icon: "site",
    description: "Daily field records: weather, workforce, progress and issues.",
    perProject: true,
    filename: "buildpilot-site-reports.csv",
  },
};

const COLORS = ["#0e8b84", "#2c6bed", "#d98b0a", "#7c5cd6", "#e05656", "#3d8f4f", "#8a6a4a", "#94a7b8"];

export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const store = { projectId: "" };

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Company",
      title: "Reports & exports",
      sub: "Company-scoped data packs for commercial reviews and audits.",
      actions: [`<button class="btn btn-secondary" data-refresh>${icon("refresh")} Refresh</button>`],
    })}
    <div class="kpi-grid" id="report-kpis">${spinner("Loading snapshot…")}</div>
    <div id="report-body">${spinner("Loading reports…")}</div>`;

  const kpis = container.querySelector("#report-kpis");
  const body = container.querySelector("#report-body");

  async function load() {
    body.innerHTML = spinner("Loading reports…");
    kpis.innerHTML = spinner("Loading snapshot…");
    const [overview, summary, projects] = await Promise.all([
      apiGet("/reports/overview"),
      apiGet("/finance/summary"),
      loadProjects(),
    ]);
    const financials = summary || {};
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon blue">${icon("briefcase")}</span><span>Contract value</span></div><div class="kpi-value">${money(financials.contract_value, currency, true)}</div><div class="kpi-foot">${projects.length} projects</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("wallet")}</span><span>Approved budget</span></div><div class="kpi-value">${money(financials.budget, currency, true)}</div><div class="kpi-foot">Across the portfolio</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon teal">${icon("dollar")}</span><span>Actual spend</span></div><div class="kpi-value">${money(financials.actual, currency, true)}</div><div class="kpi-foot">Approved &amp; paid</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon ${Number(financials.available || 0) < 0 ? "red" : "green"}">${icon("trendUp")}</span><span>Available</span></div><div class="kpi-value">${money(financials.available, currency, true)}</div><div class="kpi-foot">${money(financials.committed, currency, true)} committed</div></div>`;

    const projectRows = summary.projects || [];
    const budgetSegments = projectRows
      .filter((project) => Number(project.budget_total || 0) > 0)
      .map((project, index) => ({
        label: project.name,
        value: Number(project.budget_total || 0),
        color: COLORS[index % COLORS.length],
      }));

    body.innerHTML = `
      <section class="card" style="margin-bottom:18px">
        <div class="card-head">
          <div>
            <h2>Available exports</h2>
            <div class="sub">Generated from live data · ${esc(overview.company || "")} · ${esc(fmtDateTime(overview.generated_at))}</div>
          </div>
          <div class="actions">
            <select class="select" id="report-project" style="min-width:240px">
              <option value="">All projects (where supported)</option>
              ${projects
                .map(
                  (project) =>
                    `<option value="${esc(project.id)}">${esc(project.code)} — ${esc(project.name)}</option>`
                )
                .join("")}
            </select>
          </div>
        </div>
        <div class="card-body">
          <div class="grid grid-3">
            ${(overview.available_exports || [])
              .map((item) => {
                const meta = EXPORTS[item.key] || {};
                return `<div class="card" style="box-shadow:none;border-color:#eef2f6">
                  <div class="card-body" style="display:flex;flex-direction:column;gap:10px;height:100%">
                    <div class="row" style="gap:9px">
                      <span class="kpi-icon blue" style="width:34px;height:34px">${icon(meta.icon || "download")}</span>
                      <div class="strong">${esc(item.label)}</div>
                    </div>
                    <p class="small muted" style="line-height:1.55;flex:1">${esc(meta.description || "CSV export")}</p>
                    <button class="btn btn-sm btn-secondary" data-export="${esc(item.key)}">${icon("download")} Download CSV</button>
                  </div>
                </div>`;
              })
              .join("")}
          </div>
        </div>
      </section>

      <div class="grid grid-sidebar" style="margin-bottom:18px">
        <section class="card">
          <div class="card-head">
            <div><h2>Portfolio position</h2><div class="sub">The same numbers behind the project register export</div></div>
            <div class="actions"><a class="btn btn-sm btn-secondary" href="#/finance">Open finance ${icon("arrowRight")}</a></div>
          </div>
          ${
            projectRows.length
              ? `<div class="table-wrap"><table class="table">
                  <thead><tr><th>Project</th><th class="num">Budget</th><th class="num">Actual</th><th class="num">Committed</th><th class="num">Available</th><th>Used</th></tr></thead>
                  <tbody>${projectRows
                    .map(
                      (project) => `<tr data-report-project="${esc(project.id)}" style="cursor:pointer">
                        <td><div class="title-cell">${esc(project.name)}</div><div class="sub-cell">${esc(project.code)}</div></td>
                        <td class="num">${esc(money(project.budget_total, currency))}</td>
                        <td class="num">${esc(money(project.actual_spend, currency))}</td>
                        <td class="num">${esc(money(project.committed, currency))}</td>
                        <td class="num">${esc(money(project.available, currency))}</td>
                        <td>${pct(project.utilisation_pct || 0, 1)}</td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table></div>`
              : emptyState("projects", "No project data", "Create a project to populate the portfolio report.")
          }
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Budget allocation</h2><div class="sub">Approved budget by project</div></div></div>
          <div class="card-body">
            ${
              budgetSegments.length
                ? `<div style="display:flex;justify-content:center;margin-bottom:14px">${donutChart(budgetSegments)}</div>${donutLegend(
                    budgetSegments,
                    (value) => money(value, currency, true)
                  )}`
                : `<div class="empty small">No approved budgets yet. Approve a project budget to see the allocation.</div>`
            }
          </div>
        </section>
      </div>

      <div class="grid grid-2">
        <section class="card">
          <div class="card-head"><div><h2>Data controls</h2><div class="sub">What the exports include</div></div></div>
          <div class="card-body">
            <div class="stack-sm small muted">
              <div class="row" style="align-items:flex-start;gap:8px">${icon("shield")}<span>Exports are scoped to <strong>${esc(state.me?.active_company?.name || "your company")}</strong>. Switching company changes the dataset.</span></div>
              <div class="row" style="align-items:flex-start;gap:8px">${icon("approvals")}<span>Approval history is append-only in the audit log — decisions cannot be overwritten.</span></div>
              <div class="row" style="align-items:flex-start;gap:8px">${icon("lock")}<span>Documents stay in private storage. This page exports registers, not file contents.</span></div>
              <div class="row" style="align-items:flex-start;gap:8px">${icon("info")}<span>Scheduled email delivery and PDF packs are outside the MVP scope.</span></div>
            </div>
          </div>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Report pack checklist</h2><div class="sub">Suggested monthly commercial review</div></div></div>
          <div class="card-body">
            <div class="stack-sm">
              <label class="check-row"><input type="checkbox" checked disabled /><span>Project register — delivery and utilisation</span></label>
              <label class="check-row"><input type="checkbox" checked disabled /><span>Expense ledger — reconcile to bank</span></label>
              <label class="check-row"><input type="checkbox" checked disabled /><span>Procurement register — open commitments</span></label>
              <label class="check-row"><input type="checkbox" checked disabled /><span>Approval audit — delegated authority</span></label>
              <label class="check-row"><input type="checkbox" checked disabled /><span>Site reports — programme evidence</span></label>
            </div>
          </div>
        </section>
      </div>`;

    body.querySelectorAll("[data-report-project]").forEach((row) =>
      row.addEventListener("click", () => navigate(`projects/${row.dataset.reportProject}`))
    );

    const projectSelect = body.querySelector("#report-project");
    projectSelect.value = store.projectId;
    projectSelect.addEventListener("change", () => {
      store.projectId = projectSelect.value;
    });

    body.querySelectorAll("[data-export]").forEach((button) => {
      button.addEventListener("click", () => {
        const key = button.dataset.export;
        const meta = EXPORTS[key];
        if (!meta) return;
        const params = new URLSearchParams();
        if (meta.perProject && store.projectId) params.set("project_id", store.projectId);
        const path = `/reports/${key}.csv${params.toString() ? `?${params.toString()}` : ""}`;
        download(path, meta.filename).catch((error) => toast(error.message, "error"));
      });
    });
  }

  container.querySelector("[data-refresh]")?.addEventListener("click", () =>
    load().catch((error) => toast(error.message, "error"))
  );

  await load();
  return null;
}
