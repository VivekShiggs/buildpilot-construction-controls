import { apiGet } from "../api.js";
import { can, state } from "../store.js";
import { money, esc, fmtDate, timeAgo, actionLabel, statusLabel, pct, truncate } from "../format.js";
import { icon } from "../icons.js";
import { emptyState, avatar, spinner } from "../ui.js";
import { cashflowChart } from "../charts.js";
import { approvalCard, bindApprovalActions, kpi, pageHead, priorityBadge } from "./shared.js";
import { navigate } from "../runtime.js";

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function firstName(user) {
  return (user?.full_name || "there").split(/\s+/)[0];
}

function roleSubtitle(role, data) {
  const counts = data.counts;
  switch (role) {
    case "owner":
    case "admin":
      return `Portfolio of ${counts.projects} projects across ${data.company.name}. ${counts.pending_approvals} item${counts.pending_approvals === 1 ? "" : "s"} awaiting approval.`;
    case "finance":
      return `${money(data.financials.budget, data.company.currency, true)} budget under management. ${money(data.financials.actual, data.company.currency, true)} committed or spent.`;
    case "project_manager":
      return `${counts.active_projects} active project${counts.active_projects === 1 ? "" : "s"}, ${counts.tasks_open} open task${counts.tasks_open === 1 ? "" : "s"} and ${counts.tasks_overdue} overdue.`;
    case "procurement":
      return `${counts.purchase_requests_open} open requests · ${counts.lpos_open} live purchase orders · ${counts.suppliers} suppliers.`;
    case "site_engineer":
      return `${counts.tasks_open} open tasks and ${counts.site_reports} site reports. Keep progress up to date.`;
    default:
      return `${counts.projects} projects, ${counts.documents} documents and ${counts.site_reports} site reports to review.`;
  }
}

function buildKpis(data) {
  const cur = data.company.currency;
  const c = data.counts;
  const f = data.financials;
  switch (data.role) {
    case "owner":
    case "admin":
      return [
        kpi({ label: "Portfolio value", value: money(f.contract_value, cur, true), sub: `${c.projects} projects`, iconName: "briefcase", tone: "amber" }),
        kpi({ label: "Approved budget", value: money(f.budget, cur, true), sub: "Across all projects", iconName: "wallet", tone: "blue" }),
        kpi({ label: "Committed & spent", value: money(f.actual + f.committed, cur, true), sub: `${money(f.available, cur, true)} available`, iconName: "trendUp", tone: "teal" }),
        kpi({ label: "Pending approvals", value: String(c.pending_approvals), sub: `${c.tasks_overdue} overdue tasks`, iconName: "approvals", tone: c.pending_approvals ? "red" : "green" }),
      ];
    case "finance":
      return [
        kpi({ label: "Approved budget", value: money(f.budget, cur, true), sub: "All projects", iconName: "wallet", tone: "blue" }),
        kpi({ label: "Actual spend", value: money(f.actual, cur, true), sub: "Approved & paid", iconName: "dollar", tone: "teal" }),
        kpi({ label: "Committed", value: money(f.committed, cur, true), sub: "Open commitments", iconName: "package", tone: "amber" }),
        kpi({ label: "Available", value: money(f.available, cur, true), sub: `${c.pending_approvals} awaiting approval`, iconName: "trendUp", tone: f.available < 0 ? "red" : "green" }),
      ];
    case "project_manager":
      return [
        kpi({ label: "Active projects", value: String(c.active_projects), sub: `${c.projects} total`, iconName: "projects", tone: "blue" }),
        kpi({ label: "Open tasks", value: String(c.tasks_open), sub: `${c.tasks_due_soon} due this week`, iconName: "tasks", tone: "amber" }),
        kpi({ label: "Overdue", value: String(c.tasks_overdue), sub: "Needs attention", iconName: "alert", tone: c.tasks_overdue ? "red" : "green" }),
        kpi({ label: "Pending approvals", value: String(c.pending_approvals), sub: "Across project portfolio", iconName: "approvals", tone: "purple" }),
      ];
    case "procurement":
      return [
        kpi({ label: "Open requests", value: String(c.purchase_requests_open), sub: "Purchase requests", iconName: "package", tone: "blue" }),
        kpi({ label: "Live purchase orders", value: String(c.lpos_open), sub: "Draft to issued", iconName: "procurement", tone: "amber" }),
        kpi({ label: "Suppliers", value: String(c.suppliers), sub: "Approved vendor list", iconName: "suppliers", tone: "teal" }),
        kpi({ label: "Pending approvals", value: String(c.pending_approvals), sub: "Awaiting decision", iconName: "approvals", tone: "purple" }),
      ];
    case "site_engineer":
      return [
        kpi({ label: "Open tasks", value: String(c.tasks_open), sub: `${c.tasks_due_soon} due this week`, iconName: "tasks", tone: "blue" }),
        kpi({ label: "Overdue", value: String(c.tasks_overdue), sub: "Site actions", iconName: "alert", tone: c.tasks_overdue ? "red" : "green" }),
        kpi({ label: "Site reports", value: String(c.site_reports), sub: "Filed to date", iconName: "site", tone: "teal" }),
        kpi({ label: "Active projects", value: String(c.active_projects), sub: "On site", iconName: "projects", tone: "amber" }),
      ];
    default:
      return [
        kpi({ label: "Projects", value: String(c.projects), sub: `${c.active_projects} active`, iconName: "projects", tone: "blue" }),
        kpi({ label: "Open tasks", value: String(c.tasks_open), sub: "Across portfolio", iconName: "tasks", tone: "amber" }),
        kpi({ label: "Documents", value: String(c.documents), sub: "Private files", iconName: "documents", tone: "teal" }),
        kpi({ label: "Site reports", value: String(c.site_reports), sub: "Latest updates", iconName: "site", tone: "purple" }),
      ];
  }
}

export async function render(container) {
  container.innerHTML = spinner("Loading your dashboard…");
  const data = await apiGet("/dashboard");
  const cur = data.company.currency;
  const actions = [];
  if (can("projects.write")) {
    actions.push(`<button class="btn btn-secondary" data-nav="reports">${icon("charts")} Reports</button>`);
    actions.push(`<button class="btn btn-primary" data-new-project>${icon("plus")} New project</button>`);
  }

  const approvals = data.actionable_approvals || [];
  const projects = data.projects || [];
  const myTasks = data.my_tasks || [];
  const activity = data.recent_activity || [];
  const reports = data.recent_site_reports || [];

  container.innerHTML = `
    ${pageHead({
      eyebrow: `${data.role_label} dashboard`,
      title: `${greeting()}, ${firstName(data.user)}`,
      sub: roleSubtitle(data.role, data),
      actions,
    })}

    <div class="kpi-grid">${buildKpis(data).join("")}</div>

    <div class="grid grid-sidebar" style="margin-bottom:18px">
      <section class="card">
        <div class="card-head">
          <div>
            <h2>Cash flow &amp; forecast</h2>
            <div class="sub">Actual, committed and forecast across the portfolio</div>
          </div>
          <div class="actions">
            <span class="chart-legend">
              <span><i class="legend-dot" style="background:#0e8b84"></i>Actual</span>
              <span><i class="legend-dot" style="background:#2c6bed"></i>Committed</span>
              <span><i class="legend-dot" style="background:#d98b0a"></i>Forecast</span>
            </span>
          </div>
        </div>
        <div class="card-body">${cashflowChart(data.cash_flow, cur)}</div>
      </section>

      <section class="card">
        <div class="card-head">
          <div>
            <h2>Needs your decision</h2>
            <div class="sub">${approvals.length ? `${approvals.length} item${approvals.length === 1 ? "" : "s"} in your queue` : "Nothing waiting on you"}</div>
          </div>
          <div class="actions"><a class="btn btn-sm btn-secondary" href="#/approvals">Open inbox</a></div>
        </div>
        <div class="card-body" style="padding:14px" id="dashboard-approvals">
          ${
            approvals.length
              ? approvals.map((approval) => approvalCard(approval, cur, { actions: can("approvals.act") })).join("")
              : emptyState("check", "All clear", "No approvals are waiting for your role right now.")
          }
        </div>
      </section>
    </div>

    <section class="card" style="margin-bottom:18px">
      <div class="card-head">
        <div>
          <h2>Project portfolio</h2>
          <div class="sub">Progress and commercial position by project</div>
        </div>
        <div class="actions"><a class="btn btn-sm btn-secondary" href="#/projects">View all projects ${icon("arrowRight")}</a></div>
      </div>
      ${
        projects.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>Project</th><th>Status</th><th>Progress</th><th class="num">Contract</th><th class="num">Budget</th><th class="num">Spent</th><th class="num">Committed</th><th class="num">Used</th></tr></thead>
              <tbody>${projects
                .map(
                  (project) => `<tr data-project="${esc(project.id)}" style="cursor:pointer">
                    <td><div class="title-cell">${esc(project.name)}</div><div class="sub-cell">${esc(project.code)}</div></td>
                    <td>${statusBadge(project.status)}</td>
                    <td style="min-width:130px">
                      <div class="progress"><span style="width:${Math.max(0, Math.min(100, project.progress))}%"></span></div>
                      <div class="sub-cell">${pct(project.progress)}</div>
                    </td>
                    <td class="num">${esc(money(project.contract_value, cur, true))}</td>
                    <td class="num">${esc(money(project.budget, cur, true))}</td>
                    <td class="num">${esc(money(project.actual, cur, true))}</td>
                    <td class="num">${esc(money(project.committed, cur, true))}</td>
                    <td class="num"><span class="${project.utilisation_pct > 100 ? "trend-down" : ""}">${pct(project.utilisation_pct, 1)}</span></td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : emptyState("projects", "No projects yet", "Create your first project to start tracking programme and cost.", `<button class="btn btn-primary" data-new-project>${icon("plus")} New project</button>`)
      }
    </section>

    <div class="grid grid-3">
      <section class="card">
        <div class="card-head">
          <div><h2>My tasks</h2><div class="sub">Open items assigned to you</div></div>
          <div class="actions"><a class="btn btn-sm btn-ghost" href="#/tasks">All tasks</a></div>
        </div>
        <div class="card-body" style="padding:8px 18px">
          ${
            myTasks.length
              ? `<div class="activity">${myTasks
                  .map(
                    (task) => `<div class="list-row" data-task-project="${esc(task.project_id)}" style="cursor:pointer">
                      <div class="grow">
                        <div class="title">${esc(task.title)}</div>
                        <div class="sub">${esc(statusLabel(task.status))}${task.due_date ? ` · due ${esc(fmtDate(task.due_date, "short"))}` : ""}</div>
                      </div>
                      ${priorityBadge(task.priority)}
                    </div>`
                  )
                  .join("")}</div>`
              : emptyState("check", "No open tasks", "You are all caught up.")
          }
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <div><h2>Recent site reports</h2><div class="sub">Latest progress from the field</div></div>
          <div class="actions"><a class="btn btn-sm btn-ghost" href="#/site-reports">All reports</a></div>
        </div>
        <div class="card-body" style="padding:8px 18px">
          ${
            reports.length
              ? `<div class="activity">${reports
                  .map(
                    (report) => `<div class="list-row" data-task-project="${esc(report.project_id)}" style="cursor:pointer">
                      <div class="grow">
                        <div class="title">${esc(truncate(report.work_completed, 70) || "Site update")}</div>
                        <div class="sub">${esc(fmtDate(report.report_date))} · ${pct(report.progress_percent)} complete</div>
                      </div>
                      <span class="count-badge">${Math.round(report.progress_percent)}%</span>
                    </div>`
                  )
                  .join("")}</div>`
              : emptyState("site", "No site reports", "Site reports will appear here as the team files them.")
          }
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <div><h2>Activity</h2><div class="sub">Recent team actions</div></div>
        </div>
        <div class="card-body" style="padding:8px 18px">
          ${
            activity.length
              ? `<div class="activity">${activity
                  .slice(0, 7)
                  .map(
                    (item) => `<div class="activity-item">
                      ${avatar(item.user_name)}
                      <div class="activity-body">
                        <div class="activity-text"><strong>${esc(item.user_name)}</strong> ${esc(actionLabel(item.action))}</div>
                        <div class="activity-time">${esc(timeAgo(item.created_at))}</div>
                      </div>
                    </div>`
                  )
                  .join("")}</div>`
              : emptyState("clock", "No activity yet", "Team actions will be listed here.")
          }
        </div>
      </section>
    </div>`;

  bindApprovalActions(container.querySelector("#dashboard-approvals"), approvals, {
    currency: cur,
    onDone: () => render(container),
  });

  container.querySelectorAll("[data-project]").forEach((row) => {
    row.addEventListener("click", () => navigate(`projects/${row.dataset.project}`));
  });
  container.querySelectorAll("[data-task-project]").forEach((row) => {
    row.addEventListener("click", () => navigate(`projects/${row.dataset.taskProject}`));
  });
  container.querySelectorAll("[data-new-project]").forEach((button) => {
    button.addEventListener("click", () => navigate("projects?new=1"));
  });
  return null;
}

function statusBadge(status) {
  return `<span class="badge badge-${esc(status)}">${esc(statusLabel(status))}</span>`;
}
