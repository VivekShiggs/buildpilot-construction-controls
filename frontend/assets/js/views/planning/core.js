import {
  apiGet,
  can,
  card,
  confirmDialog,
  emptyState,
  esc,
  floatCell,
  fmtDate,
  fmtDateTime,
  formModal,
  icon,
  mediumDate,
  money,
  number,
  openActivityModal,
  openModal,
  openRelationshipModal,
  pbadge,
  pct,
  planApi,
  planEmpty,
  plabel,
  readOnlyBanner,
  shortDate,
  spinner,
  state,
  toast,
  toastError,
  typeBadge,
  warningsBanner,
  canPlanWrite,
} from "./shared.js";
import { kpi } from "../shared.js";

const RUN_TRIGGER = {
  manual: "Manual recalculation",
  activity_created: "Activity created",
  activity_updated: "Activity updated",
  activity_deleted: "Activity deleted",
  activities_bulk_updated: "Bulk activity update",
  relationship_created: "Relationship created",
  relationship_updated: "Relationship updated",
  relationship_deleted: "Relationship deleted",
  calendar_created: "Calendar created",
  calendar_updated: "Calendar updated",
  calendar_deleted: "Calendar deleted",
  settings_updated: "Settings updated",
  progress_approved: "Progress approved",
  levelling_applied: "Levelling applied",
  import_xer: "XER import",
  import_mspdi: "MS Project import",
  scenario_promoted: "Scenario promoted",
};

const triggerLabel = (value) => RUN_TRIGGER[value] || plabel(value);

function progressBar(value, tone = "blue") {
  const width = Math.max(0, Math.min(100, Number(value || 0)));
  return `<div class="pl-progress-cell">
    <div class="progress ${tone}"><span style="width:${width}%"></span></div>
    <span class="pl-progress-value">${pct(width, width % 1 ? 1 : 0)}</span>
  </div>`;
}

function severityTone(value) {
  if (value === "critical" || value === "high" || value === "negative") return "red";
  if (value === "warning" || value === "medium") return "amber";
  return "teal";
}

/* ========================================================================== */
/* Planning dashboard                                                         */
/* ========================================================================== */
export async function renderDashboard(container, ctx) {
  const overview = ctx.overview || {};
  const metrics = overview.metrics || {};
  const settings = ctx.settings || overview.settings || {};
  const evm = overview.evm || {};
  const currency = ctx.project?.currency || overview.project?.currency || "USD";
  const warnings = overview.latest_run?.warnings || ctx.gantt?.warnings || [];
  const lookahead = overview.lookahead || { rows: [], from_date: null, to_date: null, weeks: 2 };
  const baseline = overview.primary_baseline;

  if (!metrics.activity_count) {
    container.innerHTML = `${readOnlyBanner()}
      <div class="grid grid-sidebar">
        <section class="card pl-onboard">
          <div class="card-body">
            <div class="empty">
              <div class="empty-icon">${icon("planning")}</div>
              <h3>Build your first programme</h3>
              <p>Start with the work breakdown structure, add activities and durations, then connect them with logic. BuildPilot recalculates the critical path automatically after every change.</p>
              <div class="row wrap" style="justify-content:center">
                ${canPlanWrite() ? `<button type="button" class="btn btn-primary" data-new-wbs>${icon("wbs")} Create WBS</button>` : ""}
                ${canPlanWrite() ? `<button type="button" class="btn btn-secondary" data-new-activity>${icon("plus")} Add activity</button>` : ""}
                <button type="button" class="btn btn-secondary" data-go-tab="gantt">${icon("gantt")} Open Gantt</button>
              </div>
            </div>
            <div class="pl-onboard-steps">
              <div class="pl-onboard-step"><span>1</span><div><strong>Structure</strong><p>Create WBS nodes and activity codes.</p></div></div>
              <div class="pl-onboard-step"><span>2</span><div><strong>Schedule</strong><p>Add activities, durations, calendars and constraints.</p></div></div>
              <div class="pl-onboard-step"><span>3</span><div><strong>Logic</strong><p>Link predecessors and successors, then review the critical path.</p></div></div>
              <div class="pl-onboard-step"><span>4</span><div><strong>Control</strong><p>Approve a baseline, record progress, load cost and analyse delay.</p></div></div>
            </div>
          </div>
        </section>
        ${card(
          "Schedule settings",
          `<dl class="detail-list">
            <div class="detail-row"><dt>Data date</dt><dd>${esc(mediumDate(settings.data_date))}</dd></div>
            <div class="detail-row"><dt>Schedule start</dt><dd>${esc(mediumDate(settings.schedule_start))}</dd></div>
            <div class="detail-row"><dt>Contract deadline</dt><dd>${esc(mediumDate(settings.must_finish_date))}</dd></div>
            <div class="detail-row"><dt>Default calendar</dt><dd>${esc(settings.default_calendar_name || "Project default")}</dd></div>
            <div class="detail-row"><dt>Critical float threshold</dt><dd>${esc(settings.critical_float_threshold ?? 0)} days</dd></div>
            <div class="detail-row"><dt>Near-critical window</dt><dd>${esc(settings.near_critical_days ?? 5)} days</dd></div>
          </dl>`,
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="wbs">Open WBS</button>` }
        )}
      </div>`;

    container.querySelectorAll("[data-go-tab]").forEach((button) =>
      button.addEventListener("click", () => ctx.switchTab(button.dataset.goTab))
    );
    container.querySelector("[data-new-activity]")?.addEventListener("click", () => openActivityModal(ctx));
    container.querySelector("[data-new-wbs]")?.addEventListener("click", () => {
      ctx.switchTab("wbs");
    });
    return;
  }

  const kpis = [
    kpi({
      label: "Activities",
      value: number(metrics.activity_count),
      sub: `${number(metrics.task_count)} tasks · ${number(metrics.milestone_count)} milestones`,
      iconName: "activity",
      tone: "blue",
    }),
    kpi({
      label: "Critical activities",
      value: number(metrics.critical_count),
      sub: `${number(metrics.near_critical_count)} near-critical · ${number(metrics.negative_float_count)} negative float`,
      iconName: "critical",
      tone: metrics.critical_count ? "red" : "green",
    }),
    kpi({
      label: "Forecast finish",
      value: esc(mediumDate(metrics.project_finish)),
      sub: settings.must_finish_date
        ? `Contract deadline ${esc(shortDate(settings.must_finish_date))}`
        : "No contractual deadline set",
      iconName: "progress",
      tone: "teal",
      small: true,
    }),
    kpi({
      label: "Physical progress",
      value: pct(metrics.physical_progress, 1),
      sub: `${number(metrics.completed_count)} completed · ${number(metrics.in_progress_count)} in progress`,
      iconName: "trendUp",
      tone: "amber",
    }),
    kpi({
      label: "Schedule performance (SPI)",
      value: Number(evm.spi || 0).toFixed(2),
      sub: `Planned value ${esc(money(evm.pv, currency, true))}`,
      iconName: "evm",
      tone: Number(evm.spi || 0) >= 1 ? "green" : "red",
    }),
    kpi({
      label: "Cost performance (CPI)",
      value: Number(evm.cpi || 0).toFixed(2),
      sub: `Actual cost ${esc(money(evm.ac, currency, true))}`,
      iconName: "cost",
      tone: Number(evm.cpi || 0) >= 1 ? "green" : "red",
    }),
  ];

  const criticalRows = (overview.critical_next || [])
    .map(
      (act) => `<tr>
        <td><span class="mono">${esc(act.code)}</span></td>
        <td><div class="title-cell">${esc(act.name)}</div><div class="sub-cell">${esc(act.wbs_code || "Unassigned WBS")}</div></td>
        <td class="num">${esc(shortDate(act.early_start))}</td>
        <td class="num">${esc(shortDate(act.early_finish))}</td>
        <td class="num">${floatCell(act.total_float)}</td>
      </tr>`
    )
    .join("");

  const milestoneRows = (overview.upcoming_milestones || [])
    .map(
      (m) => `<div class="pl-list-row">
        <div class="pl-date-chip">${esc(shortDate(m.early_start))}</div>
        <div class="grow">
          <div class="title-cell">${esc(m.name)}</div>
          <div class="sub-cell"><span class="mono">${esc(m.code)}</span> · ${esc(plabel(m.status))}</div>
        </div>
        ${pbadge(m.status)}
      </div>`
    )
    .join("");

  const lookaheadRows = (lookahead.rows || [])
    .slice(0, 10)
    .map(
      (row) => `<tr>
        <td><span class="mono">${esc(row.code)}</span></td>
        <td><div class="title-cell">${esc(row.name)}</div>${
          row.resources?.length
            ? `<div class="sub-cell">${row.resources
                .slice(0, 3)
                .map((r) => `${esc(r.resource_name)} ${esc(r.units_per_day)}${r.unit ? ` ${esc(r.unit)}` : ""}/day`)
                .join(" · ")}</div>`
            : ""
        }</td>
        <td class="num">${esc(shortDate(row.early_start))}</td>
        <td class="num">${esc(shortDate(row.early_finish))}</td>
        <td class="num">${row.is_critical ? `<span class="badge badge-critical">Critical</span>` : floatCell(row.total_float)}</td>
      </tr>`
    )
    .join("");

  const runRows = (overview.recent_runs || [])
    .map(
      (run) => `<div class="pl-list-row">
        <div class="pl-run-icon">${icon("refresh")}</div>
        <div class="grow">
          <div class="title-cell">${esc(triggerLabel(run.trigger))}</div>
          <div class="sub-cell">${esc(fmtDateTime(run.created_at))} · rev ${esc(run.schedule_revision)}</div>
        </div>
        <div class="right small muted">${esc(run.activity_count)} acts<br />${esc(run.duration_ms ?? 0)} ms</div>
      </div>`
    )
    .join("");

  container.innerHTML = `${readOnlyBanner()}
    <div class="kpi-grid">${kpis.join("")}</div>
    ${warningsBanner(warnings)}
    <div class="grid grid-sidebar mt-2">
      <div class="stack">
        ${card(
          "Schedule health",
          `<dl class="detail-list pl-detail-grid">
            <div class="detail-row"><dt>Data date</dt><dd>${esc(mediumDate(settings.data_date))}</dd></div>
            <div class="detail-row"><dt>Project start</dt><dd>${esc(mediumDate(metrics.project_start))}</dd></div>
            <div class="detail-row"><dt>Forecast finish</dt><dd>${esc(mediumDate(metrics.project_finish))}</dd></div>
            <div class="detail-row"><dt>Contract deadline</dt><dd>${esc(mediumDate(settings.must_finish_date))}</dd></div>
            <div class="detail-row"><dt>Default calendar</dt><dd>${esc(settings.default_calendar_name || "Project default")}</dd></div>
            <div class="detail-row"><dt>Relationships</dt><dd>${esc(number(metrics.relationship_count))}</dd></div>
            <div class="detail-row"><dt>Schedule revision</dt><dd>${esc(number(metrics.schedule_revision))}</dd></div>
            <div class="detail-row"><dt>Last recalculated</dt><dd>${esc(fmtDateTime(metrics.last_scheduled_at))}</dd></div>
            <div class="detail-row"><dt>Primary baseline</dt><dd>${
              baseline
                ? `${esc(baseline.name)} <span class="badge badge-approved">Approved</span>`
                : `<span class="muted">Not approved</span>`
            }</dd></div>
            <div class="detail-row"><dt>Baselines</dt><dd>${esc(number(metrics.baseline_count))}</dd></div>
          </dl>`,
          {
            actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="baselines">Baselines</button>
              <button type="button" class="btn btn-sm btn-secondary" data-go-tab="progress">Progress</button>`,
          }
        )}
        ${card(
          "Critical activities — next to start",
          criticalRows
            ? `<div class="table-wrap"><table class="table">
                <thead><tr><th>Activity ID</th><th>Activity</th><th class="num">Start</th><th class="num">Finish</th><th class="num">Float</th></tr></thead>
                <tbody>${criticalRows}</tbody>
              </table></div>`
            : planEmpty("No critical activities", "Add logic links so BuildPilot can determine the driving path.", "", "critical"),
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="critical-path">Critical path</button>` }
        )}
        ${card(
          `${lookahead.weeks || 2}-week lookahead`,
          lookaheadRows
            ? `<div class="pl-scroll-x"><table class="table">
                <thead><tr><th>Activity ID</th><th>Activity</th><th class="num">Start</th><th class="num">Finish</th><th class="num">Float</th></tr></thead>
                <tbody>${lookaheadRows}</tbody>
              </table></div>
                <div class="small muted mt-1">Window ${esc(mediumDate(lookahead.from_date))} – ${esc(mediumDate(lookahead.to_date))} · ${esc(lookahead.rows.length)} activities</div>`
            : planEmpty("Nothing scheduled", "No remaining activities fall inside the lookahead window.", "", "progress"),
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="progress">Progress</button>` }
        )}
      </div>
      <div class="stack">
        ${card(
          "Earned value",
          `<div class="pl-evm-mini">
            <div><span>BAC</span><strong>${esc(money(evm.bac, currency, true))}</strong></div>
            <div><span>PV</span><strong>${esc(money(evm.pv, currency, true))}</strong></div>
            <div><span>EV</span><strong>${esc(money(evm.ev, currency, true))}</strong></div>
            <div><span>AC</span><strong>${esc(money(evm.ac, currency, true))}</strong></div>
          </div>
          <div class="row-between mt-1">
            <div class="pl-metric-inline"><span>SPI</span><strong class="${Number(evm.spi || 0) >= 1 ? "good" : "bad"}">${Number(evm.spi || 0).toFixed(2)}</strong></div>
            <div class="pl-metric-inline"><span>CPI</span><strong class="${Number(evm.cpi || 0) >= 1 ? "good" : "bad"}">${Number(evm.cpi || 0).toFixed(2)}</strong></div>
            <div class="pl-metric-inline"><span>EAC</span><strong>${esc(money(evm.eac, currency, true))}</strong></div>
          </div>`,
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="evm">Open EVM</button>` }
        )}
        ${card(
          "Upcoming milestones",
          milestoneRows || planEmpty("No milestones", "Add zero-duration milestones to track contractual dates.", "", "calendar"),
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="activities">Activities</button>` }
        )}
        ${card(
          "Recent schedule runs",
          runRows || planEmpty("No runs yet", "The programme recalculates automatically after every change.", "", "refresh"),
          { actions: `<button type="button" class="btn btn-sm btn-secondary" data-go-tab="reports">Reports</button>` }
        )}
        ${card(
          "Control centre",
          `<div class="pl-quick-actions">
            <button type="button" class="pl-quick" data-go-tab="resources">${icon("resources")}<span>Resources &amp; levelling</span></button>
            <button type="button" class="pl-quick" data-go-tab="cost-loading">${icon("cost")}<span>Cost loading</span></button>
            <button type="button" class="pl-quick" data-go-tab="delay-analysis">${icon("delay")}<span>Delay analysis</span></button>
            <button type="button" class="pl-quick" data-go-tab="scenarios">${icon("scenario")}<span>What-if scenarios</span></button>
          </div>`
        )}
      </div>
    </div>`;

  container.querySelectorAll("[data-go-tab]").forEach((button) =>
    button.addEventListener("click", () => ctx.switchTab(button.dataset.goTab))
  );
}

/* ========================================================================== */
/* WBS                                                                        */
/* ========================================================================== */
function flattenWbs(nodes, depth = 0, out = []) {
  for (const node of nodes || []) {
    out.push({ node, depth });
    if (node.children?.length) flattenWbs(node.children, depth + 1, out);
  }
  return out;
}

function visibleWbs(tree, collapsed, depth = 0, out = []) {
  for (const node of tree || []) {
    out.push({ node, depth });
    if (node.children?.length && !collapsed.has(node.id)) {
      visibleWbs(node.children, collapsed, depth + 1, out);
    }
  }
  return out;
}

function openWbsModal(ctx, node = null, { parentId = "", onDone = null } = {}) {
  const editing = Boolean(node?.id);
  const items = ctx.wbsItems || [];
  const excluded = new Set();
  if (editing) {
    excluded.add(node.id);
    let changed = true;
    while (changed) {
      changed = false;
      for (const item of items) {
        if (item.parent_id && excluded.has(item.parent_id) && !excluded.has(item.id)) {
          excluded.add(item.id);
          changed = true;
        }
      }
    }
  }
  formModal({
    title: editing ? `Edit WBS ${node.code}` : "New WBS node",
    subtitle: editing ? node.name : "Structure the programme into work packages.",
    fields: [
      {
        name: "parent_id",
        label: "Parent node",
        type: "select",
        options: [
          { value: "", label: "Top level" },
          ...items
            .filter((item) => !excluded.has(item.id))
            .map((item) => ({ value: item.id, label: `${item.code} — ${item.name}` })),
        ],
        span: 2,
      },
      {
        name: "code",
        label: "WBS code",
        placeholder: "Auto-generated if blank",
        hint: "Unique within the project, e.g. 1.2.",
      },
      { name: "name", label: "Name", required: true, max: 220 },
      { name: "sort_order", label: "Sort order", type: "number", min: 0, step: "1" },
      { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
    ],
    values: {
      parent_id: node?.parent_id || parentId || "",
      code: node?.code || "",
      name: node?.name || "",
      sort_order: node?.sort_order ?? "",
      description: node?.description || "",
    },
    submitLabel: editing ? "Save WBS node" : "Create WBS node",
    onSubmit: async (raw) => {
      const payload = {
        parent_id: raw.parent_id || null,
        name: (raw.name || "").trim(),
        description: raw.description || "",
      };
      if ((raw.code || "").trim()) payload.code = raw.code.trim();
      if (raw.sort_order !== "" && raw.sort_order !== null) payload.sort_order = Number(raw.sort_order);
      if (!payload.name) throw new Error("WBS name is required");
      if (editing) await planApi.updateWbs(node.id, payload);
      else await planApi.createWbs(ctx.pid, payload);
      toast(editing ? "WBS node updated" : "WBS node created");
      await ctx.reload();
      if (onDone) await onDone();
      else ctx.renderTab();
      return true;
    },
  });
}

export async function renderWbs(container, ctx) {
  let data = { items: [], tree: [] };
  const collapsed = new Set();

  async function load() {
    data = await planApi.wbs(ctx.pid);
  }

  await load();

  function rowsMarkup() {
    const rows = visibleWbs(data.tree || [], collapsed);
    if (!rows.length) {
      return `<tr><td colspan="8">${planEmpty(
        "No WBS nodes",
        "Create work packages to group activities and roll up dates, progress and cost.",
        canPlanWrite() ? `<button type="button" class="btn btn-primary" data-new-wbs>${icon("plus")} New WBS node</button>` : "",
        "wbs"
      )}</td></tr>`;
    }
    return rows
      .map(({ node, depth }) => {
        const hasChildren = Boolean(node.children?.length);
        const isCollapsed = collapsed.has(node.id);
        return `<tr data-wbs-row data-id="${esc(node.id)}">
          <td>
            <div class="pl-tree-cell" style="padding-left:${depth * 18}px">
              ${
                hasChildren
                  ? `<button type="button" class="pl-tree-toggle ${isCollapsed ? "collapsed" : ""}" data-wbs-toggle="${esc(node.id)}" aria-label="Toggle children">${icon("chevronDown")}</button>`
                  : `<span class="pl-tree-spacer"></span>`
              }
              <span class="mono">${esc(node.code || "—")}</span>
              <span class="pl-tree-name">${esc(node.name)}</span>
            </div>
            ${node.description ? `<div class="sub-cell pl-tree-desc">${esc(node.description)}</div>` : ""}
          </td>
          <td class="num">${esc(number(node.activity_count))}${
            node.total_activity_count !== node.activity_count
              ? `<div class="sub-cell">${esc(number(node.total_activity_count))} incl. children</div>`
              : ""
          }</td>
          <td>${progressBar(node.percent_complete, "teal")}</td>
          <td class="num">${esc(money(node.budgeted_cost, ctx.project?.currency || "USD", true))}${
            node.total_budgeted_cost !== node.budgeted_cost
              ? `<div class="sub-cell">${esc(money(node.total_budgeted_cost, ctx.project?.currency || "USD", true))} total</div>`
              : ""
          }</td>
          <td class="num">${esc(shortDate(node.total_early_start || node.early_start))}</td>
          <td class="num">${esc(shortDate(node.total_early_finish || node.early_finish))}</td>
          <td class="num">${node.critical_count ? `<span class="badge badge-critical">${esc(node.critical_count)}</span>` : `<span class="muted">—</span>`}</td>
          <td class="actions">
            ${
              canPlanWrite()
                ? `<button type="button" class="icon-btn" data-wbs-add="${esc(node.id)}" title="Add child node">${icon("plus")}</button>
                   <button type="button" class="icon-btn" data-wbs-edit="${esc(node.id)}" title="Edit node">${icon("edit")}</button>
                   <button type="button" class="icon-btn" data-wbs-delete="${esc(node.id)}" title="Delete node">${icon("trash")}</button>`
                : ""
            }
          </td>
        </tr>`;
      })
      .join("");
  }

  function draw() {
    const totalBudget = (data.items || []).reduce((sum, item) => sum + Number(item.budgeted_cost || 0), 0);
    const totalActivities = (data.items || []).reduce((sum, item) => sum + Number(item.activity_count || 0), 0);
    container.innerHTML = `${readOnlyBanner()}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("wbs")} Work breakdown structure</h2>
          <p class="pl-view-sub">${esc((data.items || []).length)} nodes · ${esc(number(totalActivities))} assigned activities · ${esc(money(totalBudget, ctx.project?.currency || "USD", true))} budgeted</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-wbs-refresh>${icon("refresh")} Refresh</button>
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-new-wbs>${icon("plus")} New WBS node</button>` : ""}
        </div>
      </div>
      <section class="card">
        <div class="table-wrap">
          <table class="table pl-wbs-table">
            <thead><tr><th>WBS / Work package</th><th class="num">Activities</th><th>Progress</th><th class="num">Budget</th><th class="num">Start</th><th class="num">Finish</th><th class="num">Critical</th><th class="actions"></th></tr></thead>
            <tbody>${rowsMarkup()}</tbody>
          </table>
        </div>
      </section>`;

    container.querySelector("[data-wbs-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-new-wbs]")?.addEventListener("click", () =>
      openWbsModal(ctx, null, {
        onDone: async () => {
          await load();
          draw();
        },
      })
    );
    container.querySelectorAll("[data-wbs-toggle]").forEach((button) =>
      button.addEventListener("click", () => {
        const id = button.dataset.wbsToggle;
        if (collapsed.has(id)) collapsed.delete(id);
        else collapsed.add(id);
        draw();
      })
    );
    container.querySelectorAll("[data-wbs-add]").forEach((button) =>
      button.addEventListener("click", () => {
        const node = (data.items || []).find((item) => item.id === button.dataset.wbsAdd);
        openWbsModal(ctx, null, {
          parentId: button.dataset.wbsAdd,
          onDone: async () => {
            await load();
            draw();
          },
        });
        if (!node) return;
      })
    );
    container.querySelectorAll("[data-wbs-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const node = (data.items || []).find((item) => item.id === button.dataset.wbsEdit);
        if (!node) return;
        openWbsModal(ctx, node, {
          onDone: async () => {
            await load();
            draw();
          },
        });
      })
    );
    container.querySelectorAll("[data-wbs-delete]").forEach((button) =>
      button.addEventListener("click", async () => {
        const node = (data.items || []).find((item) => item.id === button.dataset.wbsDelete);
        if (!node) return;
        const ok = await confirmDialog({
          title: "Delete WBS node?",
          message: `“${node.code} — ${node.name}” will be removed. Nodes with children or assigned activities cannot be deleted.`,
          confirmLabel: "Delete node",
          danger: true,
        });
        if (!ok) return;
        try {
          await planApi.deleteWbs(node.id);
          toast("WBS node deleted");
          await ctx.reload();
          await load();
          draw();
        } catch (error) {
          toastError(error);
        }
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* Activity codes manager                                                     */
/* ========================================================================== */
function openCodesManager(ctx, { onChange } = {}) {
  const modal = openModal({
    title: "Activity codes",
    subtitle: "Classify activities by phase, discipline, responsibility or any other dimension.",
    size: "extra-wide",
    body: `<div data-codes-body>${spinner("Loading activity codes…")}</div>`,
    footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>${
      canPlanWrite() ? `<button type="button" class="btn btn-primary" data-new-code-type>${icon("plus")} New code type</button>` : ""
    }`,
    onMount: (api) => {
      const body = api.wrapper.querySelector("[data-codes-body]");

      const typeForm = (type = null) => {
        const editing = Boolean(type?.id);
        formModal({
          title: editing ? "Edit code type" : "New activity code type",
          fields: [
            { name: "name", label: "Name", required: true, max: 120, placeholder: "e.g. Phase, Discipline, Responsible" },
            { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
          ],
          values: { name: type?.name || "", description: type?.description || "" },
          submitLabel: editing ? "Save code type" : "Create code type",
          onSubmit: async (raw) => {
            const payload = { name: (raw.name || "").trim(), description: raw.description || "" };
            if (editing) await planApi.updateCodeType(type.id, payload);
            else await planApi.createCodeType(ctx.pid, payload);
            toast(editing ? "Code type updated" : "Code type created");
            await renderCodes();
            return true;
          },
        });
      };

      const valueForm = (type, value = null) => {
        const editing = Boolean(value?.id);
        formModal({
          title: editing ? "Edit code value" : `Add value to ${type.name}`,
          fields: [
            { name: "value", label: "Value", required: true, max: 120 },
            { name: "color", label: "Colour", type: "color", default: "#2c6bed" },
            { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
          ],
          values: {
            value: value?.value || "",
            color: value?.color || "#2c6bed",
            description: value?.description || "",
          },
          submitLabel: editing ? "Save value" : "Add value",
          onSubmit: async (raw) => {
            const payload = {
              value: (raw.value || "").trim(),
              color: raw.color || "",
              description: raw.description || "",
              sort_order: value?.sort_order ?? 0,
            };
            if (editing) await planApi.updateCodeValue(value.id, payload);
            else await planApi.createCodeValue(type.id, payload);
            toast(editing ? "Code value updated" : "Code value added");
            await renderCodes();
            return true;
          },
        });
      };

      async function renderCodes() {
        body.innerHTML = spinner("Loading activity codes…");
        try {
          const data = await planApi.codeTypes(ctx.pid);
          const types = data.items || [];
          if (!types.length) {
            body.innerHTML = `<div class="empty">
              <div class="empty-icon">${icon("filter")}</div>
              <h3>No activity codes yet</h3>
              <p>Create a code type such as “Phase” and add values like “Enabling works”, “Substructure” or “Fit-out”. Codes are available on every activity.</p>
            </div>`;
            return;
          }
          body.innerHTML = `<div class="pl-code-types">${types
            .map(
              (type) => `<section class="pl-code-type">
                <div class="row-between wrap">
                  <div class="grow">
                    <div class="row" style="gap:8px"><strong>${esc(type.name)}</strong><span class="badge badge-planning no-dot">${esc((type.values || []).length)} values</span></div>
                    <div class="small muted">${esc(type.description || "No description")}</div>
                  </div>
                  ${
                    canPlanWrite()
                      ? `<div class="row" style="gap:6px">
                          <button type="button" class="btn btn-sm btn-secondary" data-add-value="${esc(type.id)}">${icon("plus")} Value</button>
                          <button type="button" class="btn btn-sm btn-secondary" data-edit-type="${esc(type.id)}">${icon("edit")}</button>
                          <button type="button" class="btn btn-sm btn-danger" data-delete-type="${esc(type.id)}">${icon("trash")}</button>
                        </div>`
                      : ""
                  }
                </div>
                <div class="pl-code-values">
                  ${
                    (type.values || []).length
                      ? type.values
                          .map(
                            (value) => `<span class="pl-code-pill">
                              <span class="pl-code-dot" style="background:${esc(value.color || "#2c6bed")}"></span>
                              <span>${esc(value.value)}</span>
                              ${
                                canPlanWrite()
                                  ? `<button type="button" class="pl-code-edit" data-edit-value="${esc(value.id)}" title="Edit">${icon("edit")}</button>
                                     <button type="button" class="pl-code-remove" data-delete-value="${esc(value.id)}" title="Delete">${icon("close")}</button>`
                                  : ""
                              }
                            </span>`
                          )
                          .join("")
                      : `<span class="small muted">No values yet.</span>`
                  }
                </div>
              </section>`
            )
            .join("")}</div>`;

          body.querySelectorAll("[data-add-value]").forEach((button) =>
            button.addEventListener("click", () => {
              const type = types.find((row) => row.id === button.dataset.addValue);
              if (type) valueForm(type);
            })
          );
          body.querySelectorAll("[data-edit-type]").forEach((button) =>
            button.addEventListener("click", () => {
              const type = types.find((row) => row.id === button.dataset.editType);
              if (type) typeForm(type);
            })
          );
          body.querySelectorAll("[data-delete-type]").forEach((button) =>
            button.addEventListener("click", async () => {
              const type = types.find((row) => row.id === button.dataset.deleteType);
              if (!type) return;
              const ok = await confirmDialog({
                title: "Delete code type?",
                message: `“${type.name}” and all its values will be removed from every activity.`,
                confirmLabel: "Delete code type",
                danger: true,
              });
              if (!ok) return;
              try {
                await planApi.deleteCodeType(type.id);
                toast("Code type deleted");
                await renderCodes();
                onChange?.();
              } catch (error) {
                toastError(error);
              }
            })
          );
          body.querySelectorAll("[data-edit-value]").forEach((button) =>
            button.addEventListener("click", () => {
              for (const type of types) {
                const value = (type.values || []).find((row) => row.id === button.dataset.editValue);
                if (value) {
                  valueForm(type, value);
                  return;
                }
              }
            })
          );
          body.querySelectorAll("[data-delete-value]").forEach((button) =>
            button.addEventListener("click", async () => {
              const ok = await confirmDialog({
                title: "Delete code value?",
                message: "This value will be removed from every activity that uses it.",
                confirmLabel: "Delete value",
                danger: true,
              });
              if (!ok) return;
              try {
                await planApi.deleteCodeValue(button.dataset.deleteValue);
                toast("Code value deleted");
                await renderCodes();
                onChange?.();
              } catch (error) {
                toastError(error);
              }
            })
          );
        } catch (error) {
          body.innerHTML = `<div class="modal-error">${esc(error.message || "Could not load activity codes")}</div>`;
        }
      }

      api.wrapper.querySelector("[data-new-code-type]")?.addEventListener("click", () => typeForm(null));
      renderCodes();
    },
  });
  return modal;
}

/* ========================================================================== */
/* Activities                                                                 */
/* ========================================================================== */
export async function renderActivities(container, ctx) {
  const filters = { search: "", wbs_id: "", status: "", critical: "", page: 1, page_size: 50 };
  const codeTypes = await planApi.codeTypes(ctx.pid).catch(() => ({ items: [] }));
  const codes = codeTypes.items || [];
  let searchTimer = null;

  container.innerHTML = `${readOnlyBanner()}
    <div class="pl-view-head">
      <div>
        <h2 class="pl-view-title">${icon("activity")} Activities</h2>
        <p class="pl-view-sub">Tasks and milestones with durations, calendars, constraints, float and progress.</p>
      </div>
      <div class="row wrap">
        <button type="button" class="btn btn-sm btn-secondary" data-codes>${icon("filter")} Activity codes</button>
        <button type="button" class="btn btn-sm btn-secondary" data-act-refresh>${icon("refresh")} Refresh</button>
        ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-new-activity>${icon("plus")} New activity</button>` : ""}
      </div>
    </div>
    <div class="filters pl-filters">
      <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search ID or activity name…" data-act-search /></div>
      <select class="select" data-act-wbs>
        <option value="">All WBS nodes</option>
        ${(ctx.wbsItems || []).map((node) => `<option value="${esc(node.id)}">${esc(node.code)} — ${esc(node.name)}</option>`).join("")}
      </select>
      <select class="select" data-act-status>
        <option value="">All statuses</option>
        <option value="not_started">Not started</option>
        <option value="in_progress">In progress</option>
        <option value="completed">Completed</option>
      </select>
      <select class="select" data-act-critical>
        <option value="">All activities</option>
        <option value="1">Critical only</option>
        <option value="0">Non-critical</option>
      </select>
      <select class="select" data-act-size>
        ${[25, 50, 100, 200].map((size) => `<option value="${size}" ${size === filters.page_size ? "selected" : ""}>${size} / page</option>`).join("")}
      </select>
    </div>
    <div data-act-summary class="pl-summary-strip"></div>
    <section class="card"><div data-act-list>${spinner("Loading activities…")}</div></section>
    <div data-act-pagination class="pl-pagination"></div>`;

  const listEl = container.querySelector("[data-act-list]");
  const summaryEl = container.querySelector("[data-act-summary]");
  const pagerEl = container.querySelector("[data-act-pagination]");

  function rowMarkup(act) {
    const currency = ctx.project?.currency || "USD";
    return `<tr data-act-row="${esc(act.id)}">
      <td>
        <div class="row" style="gap:7px">
          <span class="mono">${esc(act.code)}</span>
          ${act.is_critical ? `<span class="badge badge-critical">Critical</span>` : act.is_near_critical ? `<span class="badge badge-medium">Near</span>` : ""}
        </div>
        ${act.activity_type === "milestone" ? `<div class="sub-cell">Milestone</div>` : ""}
      </td>
      <td>
        <div class="title-cell">${esc(act.name)}</div>
        <div class="sub-cell">${esc(act.wbs_code || "Unassigned WBS")}${act.calendar_name ? ` · ${esc(act.calendar_name)}` : ""}</div>
        ${(act.code_values || []).length ? `<div class="pl-code-tags">${act.code_values.map((cv) => `<span class="pl-code-tag" style="--tag:${esc(cv.color || "#2c6bed")}">${esc(cv.value)}</span>`).join("")}</div>` : ""}
      </td>
      <td class="num">${esc(number(act.duration_days))}d</td>
      <td class="num">${esc(shortDate(act.early_start))}</td>
      <td class="num">${esc(shortDate(act.early_finish))}</td>
      <td class="num">${floatCell(act.total_float)}</td>
      <td>${progressBar(act.percent_complete, act.status === "completed" ? "teal" : "amber")}</td>
      <td>${pbadge(act.status)}</td>
      <td class="num"><span class="small muted">${esc(act.predecessor_count || 0)} pred · ${esc(act.successor_count || 0)} succ</span></td>
      <td class="num">${act.budgeted_cost ? esc(money(act.budgeted_cost, currency, true)) : `<span class="muted">—</span>`}</td>
      <td class="actions">
        ${
          canPlanWrite()
            ? `<button type="button" class="icon-btn" data-act-edit="${esc(act.id)}" title="Edit activity">${icon("edit")}</button>
               <button type="button" class="icon-btn" data-act-delete="${esc(act.id)}" title="Delete activity">${icon("trash")}</button>`
            : ""
        }
      </td>
    </tr>`;
  }

  function drawList(data) {
    const items = data.items || [];
    const total = data.total || 0;
    const from = total ? (data.page - 1) * data.page_size + 1 : 0;
    const to = Math.min(total, from + items.length - 1);
    summaryEl.innerHTML = `<span class="pl-chip">${esc(number(total))} activities</span>
      <span class="pl-chip">Showing ${esc(number(from))}–${esc(number(to))}</span>
      <span class="pl-chip">${esc(number(items.filter((a) => a.is_critical).length))} critical on this page</span>`;
    listEl.innerHTML = items.length
      ? `<div class="table-wrap"><table class="table pl-act-table">
          <thead><tr><th>Activity ID</th><th>Activity</th><th class="num">Duration</th><th class="num">Start</th><th class="num">Finish</th><th class="num">Float</th><th>Progress</th><th>Status</th><th class="num">Logic</th><th class="num">Budget</th><th class="actions"></th></tr></thead>
          <tbody>${items.map(rowMarkup).join("")}</tbody>
        </table></div>`
      : planEmpty("No activities match", "Change the filters or add a new activity to the programme.", canPlanWrite() ? `<button type="button" class="btn btn-primary" data-new-activity>${icon("plus")} New activity</button>` : "", "activity");
    bindRows(items);
    drawPager(data);
  }

  function drawPager(data) {
    const total = data.total || 0;
    const pages = Math.max(1, Math.ceil(total / data.page_size));
    const page = Math.min(Math.max(1, data.page), pages);
    pagerEl.innerHTML = total
      ? `<button type="button" class="btn btn-sm btn-secondary" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>Previous</button>
         <span class="small muted">Page ${esc(page)} of ${esc(pages)}</span>
         <button type="button" class="btn btn-sm btn-secondary" data-page="${page + 1}" ${page >= pages ? "disabled" : ""}>Next</button>`
      : "";
    pagerEl.querySelectorAll("[data-page]").forEach((button) =>
      button.addEventListener("click", () => {
        filters.page = Number(button.dataset.page);
        load();
      })
    );
  }

  function bindRows(items) {
    listEl.querySelectorAll("[data-act-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const act = items.find((row) => row.id === button.dataset.actEdit);
        if (act) openActivityModal(ctx, act, { onDone: () => load() });
      })
    );
    listEl.querySelectorAll("[data-act-delete]").forEach((button) =>
      button.addEventListener("click", async () => {
        const act = items.find((row) => row.id === button.dataset.actDelete);
        if (!act) return;
        const ok = await confirmDialog({
          title: "Delete activity?",
          message: `“${act.code} — ${act.name}” will be removed together with its logic, resource assignments, cost allocations and progress entries.`,
          confirmLabel: "Delete activity",
          danger: true,
        });
        if (!ok) return;
        try {
          await planApi.deleteActivity(act.id);
          toast("Activity deleted and schedule recalculated");
          await ctx.reload();
          await load();
        } catch (error) {
          toastError(error);
        }
      })
    );
    listEl.querySelectorAll("[data-new-activity]").forEach((button) =>
      button.addEventListener("click", () => openActivityModal(ctx, null, { onDone: () => load() }))
    );
  }

  async function load() {
    listEl.innerHTML = spinner("Loading activities…");
    try {
      const params = {
        page: filters.page,
        page_size: filters.page_size,
      };
      if (filters.search) params.search = filters.search;
      if (filters.wbs_id) params.wbs_id = filters.wbs_id;
      if (filters.status) params.status = filters.status;
      if (filters.critical === "1") params.critical = true;
      if (filters.critical === "0") params.critical = false;
      const data = await planApi.activities(ctx.pid, params);
      drawList(data);
    } catch (error) {
      listEl.innerHTML = `<div class="card-body"><div class="modal-error">${esc(error.message || "Could not load activities")}</div></div>`;
    }
  }

  container.querySelector("[data-codes]")?.addEventListener("click", () =>
    openCodesManager(ctx, { onChange: () => load() })
  );
  container.querySelector("[data-act-refresh]")?.addEventListener("click", async () => {
    await ctx.reload();
    await load();
  });
  container.querySelector("[data-new-activity]")?.addEventListener("click", () =>
    openActivityModal(ctx, null, { onDone: () => load() })
  );
  container.querySelector("[data-act-search]")?.addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      filters.search = event.target.value.trim();
      filters.page = 1;
      load();
    }, 260);
  });
  container.querySelector("[data-act-wbs]")?.addEventListener("change", (event) => {
    filters.wbs_id = event.target.value;
    filters.page = 1;
    load();
  });
  container.querySelector("[data-act-status]")?.addEventListener("change", (event) => {
    filters.status = event.target.value;
    filters.page = 1;
    load();
  });
  container.querySelector("[data-act-critical]")?.addEventListener("change", (event) => {
    filters.critical = event.target.value;
    filters.page = 1;
    load();
  });
  container.querySelector("[data-act-size]")?.addEventListener("change", (event) => {
    filters.page_size = Number(event.target.value);
    filters.page = 1;
    load();
  });

  await load();
  return () => clearTimeout(searchTimer);
}

/* ========================================================================== */
/* Relationships                                                              */
/* ========================================================================== */
export async function renderRelationships(container, ctx) {
  let data = { items: [], total: 0 };
  const filters = { search: "", type: "" };

  async function load() {
    data = await planApi.relationships(ctx.pid);
  }

  await load();

  function filtered() {
    const term = filters.search.toLowerCase();
    return (data.items || []).filter((rel) => {
      if (filters.type && rel.rel_type !== filters.type) return false;
      if (!term) return true;
      return [rel.predecessor_code, rel.predecessor_name, rel.successor_code, rel.successor_name]
        .join(" ")
        .toLowerCase()
        .includes(term);
    });
  }

  function draw() {
    const rows = filtered();
    const total = data.items || [];
    const counts = { FS: 0, SS: 0, FF: 0, SF: 0 };
    total.forEach((rel) => {
      counts[rel.rel_type] = (counts[rel.rel_type] || 0) + 1;
    });
    const driving = total.filter((rel) => rel.is_driving).length;
    container.innerHTML = `${readOnlyBanner()}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("link")} Relationships &amp; logic</h2>
          <p class="pl-view-sub">Finish-to-start, start-to-start, finish-to-finish and start-to-finish links with lag.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-rel-refresh>${icon("refresh")} Refresh</button>
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-new-rel>${icon("plus")} New relationship</button>` : ""}
        </div>
      </div>
      <div class="pl-summary-strip">
        <span class="pl-chip">${icon("link")} ${esc(total.length)} links</span>
        <span class="pl-chip">${esc(driving)} driving</span>
        ${Object.entries(counts)
          .map(([type, count]) => `<span class="pl-chip">${esc(type)}: ${esc(count)}</span>`)
          .join("")}
        <span class="pl-chip">${esc(total.filter((rel) => Number(rel.lag_days || 0) !== 0).length)} with lag</span>
      </div>
      <div class="filters pl-filters">
        <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search predecessor or successor…" data-rel-search value="${esc(filters.search)}" /></div>
        <select class="select" data-rel-type>
          <option value="">All relationship types</option>
          ${["FS", "SS", "FF", "SF"].map((type) => `<option value="${type}" ${filters.type === type ? "selected" : ""}>${type} — ${esc(plabel(type))}</option>`).join("")}
        </select>
      </div>
      <section class="card"><div class="table-wrap">
        ${
          rows.length
            ? `<table class="table">
                <thead><tr><th>Predecessor</th><th>Type</th><th class="num">Lag</th><th>Successor</th><th>Driving</th><th class="actions"></th></tr></thead>
                <tbody>${rows
                  .map(
                    (rel) => `<tr>
                      <td><span class="mono">${esc(rel.predecessor_code)}</span><div class="sub-cell">${esc(rel.predecessor_name)}</div></td>
                      <td><span class="badge badge-planning no-dot">${esc(rel.rel_type)}</span></td>
                      <td class="num">${Number(rel.lag_days || 0) === 0 ? `<span class="muted">0</span>` : `${Number(rel.lag_days) > 0 ? "+" : ""}${esc(rel.lag_days)}d`}</td>
                      <td><span class="mono">${esc(rel.successor_code)}</span><div class="sub-cell">${esc(rel.successor_name)}</div></td>
                      <td>${rel.is_driving ? `<span class="badge badge-critical">Driving</span>` : `<span class="muted small">—</span>`}</td>
                      <td class="actions">${
                        canPlanWrite()
                          ? `<button type="button" class="icon-btn" data-rel-edit="${esc(rel.id)}" title="Edit relationship">${icon("edit")}</button>
                             <button type="button" class="icon-btn" data-rel-delete="${esc(rel.id)}" title="Delete relationship">${icon("trash")}</button>`
                          : ""
                      }</td>
                    </tr>`
                  )
                  .join("")}</tbody>
              </table>`
            : planEmpty(
                total.length ? "No relationships match" : "No relationships yet",
                total.length
                  ? "Change the search or type filter."
                  : "Connect activities so BuildPilot can calculate the critical path and float.",
                canPlanWrite() && !total.length ? `<button type="button" class="btn btn-primary" data-new-rel>${icon("plus")} New relationship</button>` : "",
                "link"
              )
        }
      </div></section>`;

    container.querySelector("[data-new-rel]")?.addEventListener("click", () =>
      openRelationshipModal(ctx, null, {
        onDone: async () => {
          await load();
          draw();
        },
      })
    );
    container.querySelector("[data-rel-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-rel-search]")?.addEventListener("input", (event) => {
      filters.search = event.target.value.trim();
      const active = document.activeElement === event.target;
      draw();
      if (active) {
        const input = container.querySelector("[data-rel-search]");
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    });
    container.querySelector("[data-rel-type]")?.addEventListener("change", (event) => {
      filters.type = event.target.value;
      draw();
    });
    container.querySelectorAll("[data-rel-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const rel = (data.items || []).find((row) => row.id === button.dataset.relEdit);
        if (!rel) return;
        openRelationshipModal(ctx, rel, {
          onDone: async () => {
            await load();
            draw();
          },
        });
      })
    );
    container.querySelectorAll("[data-rel-delete]").forEach((button) =>
      button.addEventListener("click", async () => {
        const rel = (data.items || []).find((row) => row.id === button.dataset.relDelete);
        if (!rel) return;
        const ok = await confirmDialog({
          title: "Delete relationship?",
          message: `${rel.predecessor_code} → ${rel.successor_code} (${rel.rel_type}) will be removed and the schedule recalculated.`,
          confirmLabel: "Delete relationship",
          danger: true,
        });
        if (!ok) return;
        try {
          await planApi.deleteRelationship(rel.id);
          toast("Relationship deleted and schedule recalculated");
          await ctx.reload();
          await load();
          draw();
        } catch (error) {
          toastError(error);
        }
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* Critical path                                                              */
/* ========================================================================== */
function criticalRows(items, { near = false } = {}) {
  if (!items.length) {
    return `<tr><td colspan="9">${planEmpty(
      near ? "No near-critical activities" : "No critical activities",
      near
        ? "Widen the near-critical window in schedule settings to see more activities."
        : "Add logic and ensure the schedule has been calculated.",
      "",
      near ? "progress" : "critical"
    )}</td></tr>`;
  }
  return items
    .map(
      (act) => `<tr>
        <td><span class="mono">${esc(act.code)}</span></td>
        <td><div class="title-cell">${esc(act.name)}</div><div class="sub-cell">${esc(act.wbs_code || "Unassigned WBS")}</div></td>
        <td class="num">${esc(number(act.duration_days))}d</td>
        <td class="num">${esc(shortDate(act.early_start))}</td>
        <td class="num">${esc(shortDate(act.early_finish))}</td>
        <td class="num">${esc(shortDate(act.late_start))}</td>
        <td class="num">${esc(shortDate(act.late_finish))}</td>
        <td class="num">${floatCell(act.total_float)}</td>
        <td>${progressBar(act.percent_complete, act.is_critical ? "red" : "blue")}</td>
      </tr>`
    )
    .join("");
}

export async function renderCriticalPath(container, ctx) {
  let data = null;
  let showNear = false;

  async function load() {
    data = await planApi.criticalPath(ctx.pid);
  }

  await load();

  function draw() {
    const summary = data.summary || {};
    const critical = data.items || [];
    const near = data.near_critical || [];
    const driving = data.driving_relationships || [];
    const rows = showNear ? near : critical;
    container.innerHTML = `
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("critical")} Critical path analysis</h2>
          <p class="pl-view-sub">The longest continuous path through the network drives the project finish date.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-cp-refresh>${icon("refresh")} Refresh</button>
          <button type="button" class="btn btn-sm btn-secondary" data-cp-gantt>${icon("gantt")} Open Gantt</button>
        </div>
      </div>
      ${warningsBanner(summary.warnings || [], "Critical path warnings")}
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Critical activities", value: number(summary.critical_count), sub: `Threshold ${esc(summary.critical_float_threshold ?? 0)} days float`, iconName: "critical", tone: "red" })}
        ${kpi({ label: "Near-critical", value: number(summary.near_critical_count), sub: `Within ${esc(summary.near_critical_days ?? 5)} days of critical`, iconName: "progress", tone: "amber" })}
        ${kpi({ label: "Negative float", value: number(summary.negative_float_count), sub: "Activities behind the target finish", iconName: "alert", tone: summary.negative_float_count ? "red" : "green" })}
        ${kpi({ label: "Project finish", value: esc(mediumDate(summary.project_finish)), sub: `Data date ${esc(mediumDate(summary.data_date))}`, iconName: "calendar", tone: "teal", small: true })}
      </div>
      <div class="info-banner mt-2">${icon("info")}<span>Critical activities have total float at or below ${esc(summary.critical_float_threshold ?? 0)} working days. Driving relationships are the links that determine successor dates. This is a CPM calculation, not a contractual entitlement determination.</span></div>
      <div class="pl-segmented mt-2">
        <button type="button" class="${!showNear ? "active" : ""}" data-cp-mode="critical">Critical path (${esc(critical.length)})</button>
        <button type="button" class="${showNear ? "active" : ""}" data-cp-mode="near">Near-critical (${esc(near.length)})</button>
      </div>
      <section class="card mt-2">
        <div class="card-head"><div><h2>${showNear ? "Near-critical activities" : "Critical activities"}</h2><div class="sub">${showNear ? "Activities close to the critical threshold" : "Driving the forecast completion date"}</div></div></div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>Activity ID</th><th>Activity</th><th class="num">Duration</th><th class="num">Early start</th><th class="num">Early finish</th><th class="num">Late start</th><th class="num">Late finish</th><th class="num">Total float</th><th>Progress</th></tr></thead>
          <tbody>${criticalRows(rows, { near: showNear })}</tbody>
        </table></div>
      </section>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Driving logic</h2><div class="sub">${esc(driving.length)} relationships determine successor timing</div></div></div>
        <div class="table-wrap">
          ${
            driving.length
              ? `<table class="table">
                  <thead><tr><th>Predecessor</th><th>Type</th><th class="num">Lag</th><th>Successor</th></tr></thead>
                  <tbody>${driving
                    .map(
                      (rel) => `<tr>
                        <td><span class="mono">${esc(rel.predecessor_code)}</span><div class="sub-cell">${esc(rel.predecessor_name)}</div></td>
                        <td><span class="badge badge-critical no-dot">${esc(rel.rel_type)}</span></td>
                        <td class="num">${esc(rel.lag_days || 0)}d</td>
                        <td><span class="mono">${esc(rel.successor_code)}</span><div class="sub-cell">${esc(rel.successor_name)}</div></td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table>`
              : planEmpty("No driving relationships", "Driving logic appears once the network has linked activities with dates.", "", "link")
          }
        </div>
      </section>`;

    container.querySelector("[data-cp-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-cp-gantt]")?.addEventListener("click", () => ctx.switchTab("gantt"));
    container.querySelectorAll("[data-cp-mode]").forEach((button) =>
      button.addEventListener("click", () => {
        showNear = button.dataset.cpMode === "near";
        draw();
      })
    );
  }

  draw();
}
