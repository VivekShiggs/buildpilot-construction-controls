import {
  canPlanCost,
  canPlanWrite,
  card,
  confirmDialog,
  deltaText,
  esc,
  floatCell,
  fmtDateTime,
  formModal,
  icon,
  isoToday,
  mediumDate,
  money,
  number,
  openModal,
  pbadge,
  pct,
  planApi,
  planEmpty,
  plabel,
  readOnlyBanner,
  shortDate,
  spinner,
  toast,
  toastError,
  warningsBanner,
} from "./shared.js";
import { kpi } from "../shared.js";

const currencyOf = (ctx) => ctx.project?.currency || "USD";

const COST_TYPES = [
  { value: "labour", label: "Labour" },
  { value: "material", label: "Material" },
  { value: "equipment", label: "Equipment" },
  { value: "subcontract", label: "Subcontract" },
  { value: "other", label: "Other" },
];

const EVENT_TYPES = [
  { value: "employer", label: "Employer risk" },
  { value: "contractor", label: "Contractor risk" },
  { value: "neutral", label: "Neutral" },
  { value: "force_majeure", label: "Force majeure" },
  { value: "weather", label: "Weather" },
  { value: "design", label: "Design" },
  { value: "other", label: "Other" },
];

const EVENT_TYPE_LABEL = Object.fromEntries(EVENT_TYPES.map((row) => [row.value, row.label]));

const PARTY_LABELS = {
  employer: "Employer",
  contractor: "Contractor",
  neutral: "Neutral",
  third_party: "Third party",
};

const EOT_LABELS = {
  none: "Not requested",
  requested: "Requested",
  granted: "Granted",
  rejected: "Rejected",
};

const EVM_STATUS = {
  on_track: { label: "On track", tone: "approved" },
  watch: { label: "Watch", tone: "medium" },
  at_risk: { label: "At risk", tone: "rejected" },
  no_data: { label: "No data", tone: "draft" },
};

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

/* ========================================================================== */
/* Chart helpers (dependency-free SVG)                                        */
/* ========================================================================== */
function chartMax(values) {
  const max = Math.max(1, ...values.map((value) => Number(value || 0)));
  const magnitude = Math.pow(10, Math.floor(Math.log10(max)));
  return Math.ceil(max / magnitude) * magnitude;
}

function axisMoney(value, currency) {
  const num = Number(value || 0);
  if (Math.abs(num) >= 1000000) return `${(num / 1000000).toFixed(1)}M`;
  if (Math.abs(num) >= 1000) return `${(num / 1000).toFixed(0)}k`;
  return String(Math.round(num));
}

function lineChart({ points, keys, currency = "USD", height = 270, labelKey = "month" }) {
  const rows = points || [];
  if (!rows.length) return planEmpty("No series yet", "Approve progress and load cost to build the earned-value curve.", "", "evm");
  const width = 860;
  const padL = 58;
  const padR = 16;
  const padT = 16;
  const padB = 34;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const max = chartMax(rows.flatMap((row) => keys.map((key) => row[key.key])));
  const x = (index) => padL + (rows.length === 1 ? innerW / 2 : (index / (rows.length - 1)) * innerW);
  const y = (value) => padT + innerH - (Number(value || 0) / max) * innerH;
  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map((fraction) => {
      const value = max * fraction;
      const gy = padT + innerH - innerH * fraction;
      return `<line x1="${padL}" y1="${gy}" x2="${width - padR}" y2="${gy}" stroke="#e9eff4" stroke-width="1"/>
        <text x="${padL - 8}" y="${gy + 3}" text-anchor="end" class="gantt-axis-label">${esc(axisMoney(value, currency))}</text>`;
    })
    .join("");
  const labelEvery = Math.max(1, Math.ceil(rows.length / 9));
  const xLabels = rows
    .map((row, index) => {
      if (index % labelEvery !== 0 && index !== rows.length - 1) return "";
      return `<text x="${x(index)}" y="${height - 12}" text-anchor="middle" class="gantt-axis-label">${esc(String(row[labelKey] || "").slice(2))}</text>`;
    })
    .join("");
  const lines = keys
    .map((key) => {
      const path = rows
        .map((row, index) => `${index === 0 ? "M" : "L"} ${x(index).toFixed(1)} ${y(row[key.key]).toFixed(1)}`)
        .join(" ");
      return `<path d="${path}" fill="none" stroke="${key.color}" stroke-width="2.2" ${key.dash ? 'stroke-dasharray="5 4"' : ""}/>`;
    })
    .join("");
  return `<svg class="pl-chart" viewBox="0 0 ${width} ${height}" width="100%" height="${height}" role="img" aria-label="Earned value curve">
    ${grid}${xLabels}${lines}
  </svg>
  <div class="gantt-legend mt-1">
    ${keys.map((key) => `<span><i class="swatch" style="background:${key.color}"></i>${esc(key.label)}</span>`).join("")}
  </div>`;
}

function barChart({ points, currency = "USD", height = 250 }) {
  const rows = points || [];
  if (!rows.length) return planEmpty("No cash-flow series", "Load cost against activities to forecast monthly cash flow.", "", "cost");
  const width = 860;
  const padL = 58;
  const padR = 16;
  const padT = 16;
  const padB = 34;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const max = chartMax(rows.flatMap((row) => [row.planned, row.actual]));
  const step = innerW / rows.length;
  const barW = Math.max(3, Math.min(18, step / 2 - 2));
  const bars = rows
    .map((row, index) => {
      const plannedH = (Number(row.planned || 0) / max) * innerH;
      const actualH = (Number(row.actual || 0) / max) * innerH;
      const baseX = padL + index * step + (step - barW * 2 - 2) / 2;
      return `<rect x="${baseX.toFixed(1)}" y="${(padT + innerH - plannedH).toFixed(1)}" width="${barW.toFixed(1)}" height="${plannedH.toFixed(1)}" fill="#2c6bed" rx="1"><title>${esc(row.month)} planned ${esc(money(row.planned, currency))}</title></rect>
        <rect x="${(baseX + barW + 2).toFixed(1)}" y="${(padT + innerH - actualH).toFixed(1)}" width="${barW.toFixed(1)}" height="${actualH.toFixed(1)}" fill="#0e8b84" rx="1"><title>${esc(row.month)} actual ${esc(money(row.actual, currency))}</title></rect>`;
    })
    .join("");
  const labelEvery = Math.max(1, Math.ceil(rows.length / 9));
  const labels = rows
    .map((row, index) =>
      index % labelEvery === 0 || index === rows.length - 1
        ? `<text x="${(padL + index * step + step / 2).toFixed(1)}" y="${height - 12}" text-anchor="middle" class="gantt-axis-label">${esc(String(row.month || "").slice(2))}</text>`
        : ""
    )
    .join("");
  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map((fraction) => {
      const gy = padT + innerH - innerH * fraction;
      return `<line x1="${padL}" y1="${gy}" x2="${width - padR}" y2="${gy}" stroke="#e9eff4"/><text x="${padL - 8}" y="${gy + 3}" text-anchor="end" class="gantt-axis-label">${esc(axisMoney(max * fraction, currency))}</text>`;
    })
    .join("");
  return `<svg class="pl-chart" viewBox="0 0 ${width} ${height}" width="100%" height="${height}" role="img" aria-label="Cash flow chart">
    ${grid}${bars}${labels}
  </svg>
  <div class="gantt-legend mt-1">
    <span><i class="swatch" style="background:#2c6bed"></i>Planned</span>
    <span><i class="swatch" style="background:#0e8b84"></i>Actual</span>
  </div>`;
}

/* ========================================================================== */
/* Cost loading                                                               */
/* ========================================================================== */
export async function renderCostLoading(container, ctx) {
  let data = null;
  let search = "";

  async function load() {
    data = await planApi.costLoading(ctx.pid);
  }
  await load();

  function openAllocationForm(row = null) {
    const editing = Boolean(row?.id);
    const activities = (data?.all_activities || [])
      .slice()
      .sort((a, b) => String(a.code).localeCompare(String(b.code)))
      .map((act) => ({ value: act.id, label: `${act.code} — ${act.name}` }));
    const budgetItems = data?.budget_items || [];
    formModal({
      title: editing ? "Edit cost allocation" : "New cost allocation",
      subtitle: editing ? `${row.activity_code} — ${row.activity_name}` : "Load budgeted cost against an activity, optionally linked to a BOQ / budget line.",
      size: "wide",
      fields: editing
        ? [
            { name: "budget_item_id", label: "BOQ / budget item", type: "select", options: [{ value: "", label: "Unlinked cost" }, ...budgetItems.map((item) => ({ value: item.id, label: `${item.code} — ${item.description} (${money(item.amount, currencyOf(ctx), true)})` }))], span: 2 },
            { name: "cost_type", label: "Cost type", type: "select", options: COST_TYPES },
            { name: "amount", label: `Amount (${currencyOf(ctx)})`, type: "number", min: 0, step: "0.01", required: true },
            { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
          ]
        : [
            { name: "activity_id", label: "Activity", type: "select", options: activities, required: true, span: 2 },
            { name: "budget_item_id", label: "BOQ / budget item", type: "select", options: [{ value: "", label: "Unlinked cost" }, ...budgetItems.map((item) => ({ value: item.id, label: `${item.code} — ${item.description} (${money(item.amount, currencyOf(ctx), true)})` }))], span: 2 },
            { name: "cost_type", label: "Cost type", type: "select", options: COST_TYPES },
            { name: "amount", label: `Amount (${currencyOf(ctx)})`, type: "number", min: 0, step: "0.01", required: true },
            { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
          ],
      values: {
        activity_id: row?.activity_id || "",
        budget_item_id: row?.budget_item_id || "",
        cost_type: row?.cost_type || "other",
        amount: row?.amount ?? "",
        description: row?.description || "",
      },
      submitLabel: editing ? "Save allocation" : "Create allocation",
      onSubmit: async (raw) => {
        const payload = {
          budget_item_id: raw.budget_item_id || null,
          cost_type: raw.cost_type,
          amount: Number(raw.amount),
          description: raw.description || "",
        };
        if (!(payload.amount >= 0)) throw new Error("Amount must be zero or greater");
        if (editing) {
          await planApi.updateCostAllocation(row.id, payload);
        } else {
          if (!raw.activity_id) throw new Error("Choose an activity");
          await planApi.createCostAllocation(ctx.pid, { ...payload, activity_id: raw.activity_id });
        }
        toast(editing ? "Cost allocation updated" : "Cost allocation created");
        await ctx.reload();
        await load();
        draw();
        return true;
      },
    });
  }

  async function removeAllocation(row) {
    const ok = await confirmDialog({
      title: "Delete cost allocation?",
      message: `${row.activity_code} — ${money(row.amount, currencyOf(ctx))} (${row.cost_type}) will be removed and activity cost recalculated.`,
      confirmLabel: "Delete allocation",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteCostAllocation(row.id);
      toast("Cost allocation deleted");
      await ctx.reload();
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function draw() {
    const totals = data?.totals || {};
    const allocations = (data?.allocations || []).filter((row) => {
      if (!search) return true;
      const term = search.toLowerCase();
      return `${row.activity_code} ${row.activity_name} ${row.budget_item_code} ${row.budget_item_description} ${row.description}`.toLowerCase().includes(term);
    });
    const activityRows = (data?.activities || []).filter((row) => Number(row.planned_cost || 0) > 0);
    container.innerHTML = `${readOnlyBanner("Your role can view cost loading but cannot edit allocations.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("cost")} Cost loading</h2>
          <p class="pl-view-sub">Allocate budget to activities, link BOQ lines, and reconcile planned cost with commitments and actuals.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-cost-refresh>${icon("refresh")} Refresh</button>
          ${canPlanCost() ? `<button type="button" class="btn btn-sm btn-primary" data-cost-new>${icon("plus")} New allocation</button>` : ""}
        </div>
      </div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Planned cost", value: esc(money(totals.planned_cost, currencyOf(ctx), true)), sub: `${number(totals.allocation_count)} allocations · ${number(totals.activity_count)} activities`, iconName: "cost", tone: "blue" })}
        ${kpi({ label: "Actual cost", value: esc(money(totals.actual_cost, currencyOf(ctx), true)), sub: `${esc(money(totals.mapped_actual_cost, currencyOf(ctx), true))} mapped · ${esc(money(totals.unallocated_actual_cost, currencyOf(ctx), true))} unallocated`, iconName: "wallet", tone: "teal" })}
        ${kpi({ label: "Committed", value: esc(money(totals.committed_cost, currencyOf(ctx), true)), sub: `LPO total ${esc(money(totals.lpo_total, currencyOf(ctx), true))}`, iconName: "package", tone: "amber" })}
        ${kpi({ label: "Forecast / variance", value: esc(money(totals.forecast_cost, currencyOf(ctx), true)), sub: `Variance ${esc(money(totals.variance, currencyOf(ctx), true))}`, iconName: "evm", tone: Number(totals.variance || 0) < 0 ? "red" : "green", small: true })}
      </div>
      <div class="info-banner mt-2">${icon("info")}<span>${esc(data?.note || "Actual cost is derived from approved or paid expenses linked to BOQ items and spread pro-rata across allocations.")}</span></div>
      <section class="card mt-2">
        <div class="card-head">
          <div><h2>Activity cost loading</h2><div class="sub">Budgeted cost by activity, rolled up from allocations.</div></div>
        </div>
        ${
          activityRows.length
            ? `<div class="table-wrap"><table class="table">
                <thead><tr><th>Activity</th><th>Status</th><th class="num">Planned</th><th class="num">Actual</th><th class="num">Progress</th><th class="num">Allocations</th></tr></thead>
                <tbody>${activityRows
                  .slice(0, 300)
                  .map(
                    (row) => `<tr>
                      <td><span class="mono">${esc(row.code)}</span><div class="sub-cell">${esc(row.name)}</div></td>
                      <td>${pbadge(row.status)}</td>
                      <td class="num">${esc(money(row.planned_cost, currencyOf(ctx), true))}</td>
                      <td class="num">${esc(money(row.actual_cost, currencyOf(ctx), true))}</td>
                      <td class="num">${esc(pct(row.percent_complete, 0))}</td>
                      <td class="num">${esc(number(row.allocation_count))}</td>
                    </tr>`
                  )
                  .join("")}</tbody>
              </table></div>
              ${activityRows.length > 300 ? `<div class="card-body small muted">Showing first 300 of ${number(activityRows.length)} cost-loaded activities.</div>` : ""}`
            : `<div class="card-body">${planEmpty("No cost loaded yet", "Create a cost allocation linked to a BOQ line to build planned cost, cash flow and EVM.", canPlanCost() ? `<button type="button" class="btn btn-primary" data-cost-new>${icon("plus")} New allocation</button>` : "", "cost")}</div>`
        }
      </section>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Cost allocation register</h2><div class="sub">Every activity-to-BOQ allocation with derived actual cost.</div></div></div>
        <div class="card-body">
          <div class="filters pl-filters">
            <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search activity, BOQ or description…" data-cost-search value="${esc(search)}" /></div>
            <span class="pl-chip">${esc(number(allocations.length))} allocations</span>
          </div>
          ${
            allocations.length
              ? `<div class="table-wrap"><table class="table">
                  <thead><tr><th>Activity</th><th>BOQ / budget line</th><th>Cost type</th><th class="num">Amount</th><th class="num">Actual</th><th>Description</th><th class="actions"></th></tr></thead>
                  <tbody>${allocations
                    .map(
                      (row) => `<tr>
                        <td><span class="mono">${esc(row.activity_code)}</span><div class="sub-cell">${esc(row.activity_name)}</div></td>
                        <td>${row.budget_item_code ? `<span class="mono">${esc(row.budget_item_code)}</span><div class="sub-cell">${esc(row.budget_item_description)}</div>` : `<span class="muted">Unlinked</span>`}</td>
                        <td>${esc(plabel(row.cost_type))}</td>
                        <td class="num">${esc(money(row.amount, currencyOf(ctx), true))}</td>
                        <td class="num">${esc(money(row.actual_cost, currencyOf(ctx), true))}</td>
                        <td class="small muted">${esc(row.description || "—")}</td>
                        <td class="actions">${
                          canPlanCost()
                            ? `<button type="button" class="icon-btn" data-cost-edit="${esc(row.id)}" title="Edit allocation">${icon("edit")}</button>
                               <button type="button" class="icon-btn" data-cost-delete="${esc(row.id)}" title="Delete allocation">${icon("trash")}</button>`
                            : ""
                        }</td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table></div>`
              : `<div class="mt-2">${planEmpty("No allocations match", "Create an allocation or change the search term.", "", "cost")}</div>`
          }
        </div>
      </section>`;

    container.querySelector("[data-cost-new]")?.addEventListener("click", () => openAllocationForm(null));
    container.querySelector("[data-cost-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-cost-search]")?.addEventListener("input", (event) => {
      search = event.target.value.trim();
      draw();
      const input = container.querySelector("[data-cost-search]");
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    });
    container.querySelectorAll("[data-cost-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = (data?.allocations || []).find((item) => item.id === button.dataset.costEdit);
        if (row) openAllocationForm(row);
      })
    );
    container.querySelectorAll("[data-cost-delete]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = (data?.allocations || []).find((item) => item.id === button.dataset.costDelete);
        if (row) removeAllocation(row);
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* Earned value management                                                    */
/* ========================================================================== */
export async function renderEvm(container, ctx) {
  let data = null;
  let activitySearch = "";
  let showAllActivities = false;

  async function load() {
    data = await planApi.evm(ctx.pid, { series: true });
  }
  await load();

  function snapshotForm() {
    formModal({
      title: "Create EVM snapshot",
      subtitle: "Stores the current earned-value position for trend tracking.",
      fields: [
        { name: "as_of", label: "As of date", type: "date", hint: "Defaults to the project data date." },
        { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
      ],
      values: { as_of: ctx.settings?.data_date || isoToday(), notes: "" },
      submitLabel: "Create snapshot",
      onSubmit: async (raw) => {
        await planApi.createEvmSnapshot(ctx.pid, { as_of: raw.as_of || null, notes: raw.notes || "" });
        toast("EVM snapshot created");
        await load();
        draw();
        return true;
      },
    });
  }

  function draw() {
    const evm = data || {};
    const currency = evm.currency || currencyOf(ctx);
    const status = EVM_STATUS[evm.status] || EVM_STATUS.no_data;
    const series = evm.series || [];
    const cashFlow = evm.cash_flow || [];
    const snapshots = evm.snapshots || [];
    const integration = evm.integration || {};
    const activities = (evm.activities || [])
      .filter((row) => showAllActivities || Number(row.budget || 0) > 0)
      .filter((row) => {
        if (!activitySearch) return true;
        const term = activitySearch.toLowerCase();
        return `${row.code} ${row.name}`.toLowerCase().includes(term);
      })
      .sort((a, b) => Number(b.budget || 0) - Number(a.budget || 0));
    const kpis = [
      { label: "Budget (BAC)", value: money(evm.bac, currency, true), sub: `${pct(evm.percent_complete, 1)} earned · ${pct(evm.percent_spent, 1)} spent`, iconName: "cost", tone: "blue" },
      { label: "Planned value (PV)", value: money(evm.pv, currency, true), sub: "Baseline spread through the data date", iconName: "baseline", tone: "purple" },
      { label: "Earned value (EV)", value: money(evm.ev, currency, true), sub: `Schedule variance ${money(evm.sv, currency, true)}`, iconName: "evm", tone: "teal" },
      { label: "Actual cost (AC)", value: money(evm.ac, currency, true), sub: `Cost variance ${money(evm.cv, currency, true)}`, iconName: "wallet", tone: "amber" },
      { label: "SPI", value: Number(evm.spi || 0).toFixed(2), sub: evm.spi >= 1 ? "Ahead of plan" : "Behind plan", iconName: "trendUp", tone: evm.spi >= 1 ? "green" : "red" },
      { label: "CPI", value: Number(evm.cpi || 0).toFixed(2), sub: evm.cpi >= 1 ? "Under budget" : "Over budget", iconName: "trendUp", tone: evm.cpi >= 1 ? "green" : "red" },
      { label: "EAC", value: money(evm.eac, currency, true), sub: `ETC ${money(evm.etc, currency, true)}`, iconName: "scenario", tone: "purple", small: true },
      { label: "VAC", value: money(evm.vac, currency, true), sub: `TCPI ${Number(evm.tcpi || 0).toFixed(2)}`, iconName: "shield", tone: Number(evm.vac || 0) >= 0 ? "green" : "red", small: true },
    ];

    container.innerHTML = `${readOnlyBanner("Your role can view earned value but cannot create snapshots.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("evm")} Earned value management</h2>
          <p class="pl-view-sub">Planned value, earned value, actual cost and forecast completion from cost-loaded activities.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-evm-refresh>${icon("refresh")} Refresh</button>
          ${canPlanCost() ? `<button type="button" class="btn btn-sm btn-primary" data-evm-snapshot>${icon("plus")} Snapshot</button>` : ""}
        </div>
      </div>
      <div class="row wrap mt-1" style="gap:6px">
        <span class="badge badge-${status.tone}">${esc(status.label)}</span>
        <span class="pl-chip">${icon("calendar")} As of ${esc(mediumDate(evm.data_date))}</span>
        <span class="pl-chip">${icon("cost")} Committed ${esc(money(evm.committed_cost, currency, true))}</span>
        <span class="pl-chip">${icon("wallet")} Mapped AC ${esc(money(evm.mapped_actual_cost, currency, true))}</span>
        <span class="pl-chip">${icon("alert")} Unallocated AC ${esc(money(evm.unallocated_actual_cost, currency, true))}</span>
      </div>
      <div class="kpi-grid pl-kpi-grid mt-2">${kpis
        .map((row) => kpi({ ...row }))
        .join("")}</div>
      <div class="grid grid-sidebar mt-2">
        <section class="card">
          <div class="card-head"><div><h2>Earned-value S-curve</h2><div class="sub">Cumulative PV, EV, AC and forecast by month.</div></div></div>
          <div class="card-body">${lineChart({
            points: series,
            keys: [
              { key: "pv_cumulative", label: "Planned value", color: "#2c6bed" },
              { key: "ev_cumulative", label: "Earned value", color: "#0e8b84" },
              { key: "ac_cumulative", label: "Actual cost", color: "#c53d3d" },
              { key: "forecast_cumulative", label: "Forecast", color: "#d98b0a", dash: true },
            ],
            currency,
          })}</div>
        </section>
        <div class="stack">
          ${card(
            "Integration",
            `<dl class="detail-list">
              <div class="detail-row"><dt>Budget loaded</dt><dd>${esc(money(integration.total_budget_loaded, currency, true))}</dd></div>
              <div class="detail-row"><dt>Project expenses</dt><dd>${esc(money(integration.project_actual_expenses, currency, true))}</dd></div>
              <div class="detail-row"><dt>Commitments</dt><dd>${esc(money(integration.committed, currency, true))}</dd></div>
              <div class="detail-row"><dt>LPO total</dt><dd>${esc(money(integration.lpo_total, currency, true))}</dd></div>
            </dl>
            <div class="small muted mt-1">Actual cost comes from approved/paid expenses. Unallocated expenses are included in AC but not mapped to earned value.</div>`,
            { iconName: "package" }
          )}
          ${card(
            "Snapshots",
            snapshots.length
              ? `<div class="pl-snapshot-list">${snapshots
                  .slice(0, 8)
                  .map(
                    (row) => `<div class="pl-list-row">
                      <div class="pl-date-chip">${esc(shortDate(row.snapshot_date))}</div>
                      <div class="grow">
                        <div class="title-cell">SPI ${Number(row.spi || 0).toFixed(2)} · CPI ${Number(row.cpi || 0).toFixed(2)}</div>
                        <div class="sub-cell">EAC ${esc(money(row.eac, currency, true))} · data date ${esc(shortDate(row.data_date))}</div>
                      </div>
                      <div class="right small muted">PV ${esc(money(row.pv, currency, true))}</div>
                    </div>`
                  )
                  .join("")}</div>`
              : planEmpty("No snapshots", "Create a snapshot to track SPI/CPI trends over time.", "", "evm"),
            { iconName: "evm" }
          )}
        </div>
      </div>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Cash-flow forecast</h2><div class="sub">Monthly planned versus actual outflow.</div></div></div>
        <div class="card-body">${barChart({ points: cashFlow, currency })}</div>
      </section>
      <section class="card mt-2">
        <div class="card-head">
          <div><h2>Activity earned value</h2><div class="sub">Budget, PV, EV, AC and performance by cost-loaded activity.</div></div>
          <div class="actions">
            <label class="gantt-toggle"><input type="checkbox" data-evm-show-all ${showAllActivities ? "checked" : ""}/> Show all activities</label>
          </div>
        </div>
        <div class="card-body">
          <div class="filters pl-filters">
            <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search activity…" data-evm-search value="${esc(activitySearch)}" /></div>
            <span class="pl-chip">${esc(number(activities.length))} rows</span>
          </div>
          ${
            activities.length
              ? `<div class="table-wrap"><table class="table">
                  <thead><tr><th>Activity</th><th class="num">Budget</th><th class="num">PV</th><th class="num">EV</th><th class="num">AC</th><th class="num">SPI</th><th class="num">CPI</th><th class="num">Progress</th><th>Status</th></tr></thead>
                  <tbody>${activities
                    .slice(0, 300)
                    .map(
                      (row) => `<tr>
                        <td><span class="mono">${esc(row.code)}</span><div class="sub-cell">${esc(row.name)}</div></td>
                        <td class="num">${esc(money(row.budget, currency, true))}</td>
                        <td class="num">${esc(money(row.planned_value, currency, true))}</td>
                        <td class="num">${esc(money(row.earned_value, currency, true))}</td>
                        <td class="num">${esc(money(row.actual_cost, currency, true))}</td>
                        <td class="num">${row.spi === null || row.spi === undefined ? "—" : Number(row.spi).toFixed(2)}</td>
                        <td class="num">${row.cpi === null || row.cpi === undefined ? "—" : Number(row.cpi).toFixed(2)}</td>
                        <td class="num">${esc(pct(row.percent_complete, 0))}</td>
                        <td>${pbadge(row.status)}</td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table></div>
                ${activities.length > 300 ? `<div class="small muted mt-1">Showing first 300 of ${number(activities.length)} activities.</div>` : ""}`
              : `<div class="mt-1">${planEmpty("No cost-loaded activities", "Create cost allocations so earned value can be calculated.", "", "cost")}</div>`
          }
        </div>
      </section>`;

    container.querySelector("[data-evm-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-evm-snapshot]")?.addEventListener("click", snapshotForm);
    container.querySelector("[data-evm-search]")?.addEventListener("input", (event) => {
      activitySearch = event.target.value.trim();
      draw();
      const input = container.querySelector("[data-evm-search]");
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    });
    container.querySelector("[data-evm-show-all]")?.addEventListener("change", (event) => {
      showAllActivities = event.target.checked;
      draw();
    });
  }

  draw();
}

/* ========================================================================== */
/* Delay analysis & TIA                                                       */
/* ========================================================================== */
export async function renderDelayAnalysis(container, ctx) {
  let analysis = null;
  let register = { items: [], total: 0, totals: {} };
  let rowSeq = 0;

  async function load() {
    const [a, r] = await Promise.all([planApi.delayAnalysis(ctx.pid), planApi.delayEvents(ctx.pid)]);
    analysis = a;
    register = r;
  }
  await load();

  const activityOptions = (selected) =>
    (ctx.activities || [])
      .slice()
      .sort((a, b) => String(a.code).localeCompare(String(b.code)))
      .map((act) => `<option value="${esc(act.id)}" ${act.id === selected ? "selected" : ""}>${esc(act.code)} — ${esc(act.name)}</option>`)
      .join("");

  function linkRow(link = {}) {
    rowSeq += 1;
    return `<tr data-link-row data-row-seq="${rowSeq}">
      <td><select class="select" data-link-activity>
        <option value="">Select activity…</option>
        ${activityOptions(link.activity_id || "")}
      </select></td>
      <td><input class="input" type="number" min="0" step="1" value="${esc(link.delay_days ?? "")}" data-link-days /></td>
      <td><input class="input" type="text" maxlength="300" value="${esc(link.notes || "")}" data-link-notes placeholder="Optional note" /></td>
      <td><button type="button" class="icon-btn" data-link-remove title="Remove line">${icon("trash")}</button></td>
    </tr>`;
  }

  function openEventForm(event = null) {
    const editing = Boolean(event?.id);
    const links = event?.activities?.length ? event.activities : [{}];
    const modal = openModal({
      title: editing ? `Edit delay event ${event.ref_number}` : "New delay event",
      subtitle: "Record a delay event, its responsibility, EOT position and the activities it affects.",
      size: "extra-wide",
      body: `<div class="pl-form-grid form-grid">
        <div class="field"><label>Reference</label><input class="input" type="text" maxlength="40" value="${esc(event?.ref_number || "")}" data-event-ref placeholder="Auto-generated if blank" /></div>
        <div class="field"><label>Event date</label><input class="input" type="date" value="${esc(event?.event_date || ctx.settings?.data_date || isoToday())}" data-event-date /></div>
        <div class="field span-2"><label>Title</label><input class="input" type="text" maxlength="240" value="${esc(event?.title || "")}" data-event-title /></div>
        <div class="field"><label>Start date</label><input class="input" type="date" value="${esc(event?.start_date || "")}" data-event-start /></div>
        <div class="field"><label>End date</label><input class="input" type="date" value="${esc(event?.end_date || "")}" data-event-end /></div>
        <div class="field"><label>Event type</label><select class="select" data-event-type>${EVENT_TYPES.map((row) => `<option value="${row.value}" ${((event?.event_type || "other") === row.value) ? "selected" : ""}>${esc(row.label)}</option>`).join("")}</select></div>
        <div class="field"><label>Responsible party</label><select class="select" data-event-party>${Object.entries(PARTY_LABELS).map(([value, label]) => `<option value="${value}" ${((event?.responsible_party || "neutral") === value) ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></div>
        <div class="field"><label>Status</label><select class="select" data-event-status>${["identified", "notified", "assessed", "agreed", "rejected", "closed"].map((value) => `<option value="${value}" ${((event?.status || "identified") === value) ? "selected" : ""}>${esc(plabel(value))}</option>`).join("")}</select></div>
        <div class="field"><label>Days claimed</label><input class="input" type="number" min="0" step="1" value="${esc(event?.days_claimed ?? 0)}" data-event-days /></div>
        <div class="field"><label>EOT requested</label><input class="input" type="number" min="0" step="1" value="${esc(event?.eot_requested ?? 0)}" data-event-eot-req /></div>
        <div class="field"><label>EOT granted</label><input class="input" type="number" min="0" step="1" value="${esc(event?.eot_granted ?? 0)}" data-event-eot-granted /></div>
        <div class="field"><label>EOT status</label><select class="select" data-event-eot-status>${Object.entries(EOT_LABELS).map(([value, label]) => `<option value="${value}" ${((event?.eot_status || "none") === value) ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></div>
        <div class="field"><label>Cost impact (${esc(currencyOf(ctx))})</label><input class="input" type="number" min="0" step="0.01" value="${esc(event?.cost_impact ?? 0)}" data-event-cost /></div>
        <div class="field span-2"><label>Description</label><textarea class="textarea" rows="2" data-event-desc>${esc(event?.description || "")}</textarea></div>
      </div>
      <div class="pl-entry-head">
        <div><strong>Affected activities</strong><div class="small muted">Activities and inserted delay days used by time impact analysis.</div></div>
        <button type="button" class="btn btn-sm btn-secondary" data-add-link>${icon("plus")} Add activity</button>
      </div>
      <div class="table-wrap"><table class="table pl-entry-table">
        <thead><tr><th style="min-width:240px">Activity</th><th class="num">Delay (days)</th><th>Notes</th><th></th></tr></thead>
        <tbody data-links-body>${links.map((link) => linkRow(link)).join("")}</tbody>
      </table></div>
      <div class="modal-error hidden" data-event-error></div>`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Cancel</button>
        <button type="button" class="btn btn-primary" data-save-event>${editing ? "Save event" : "Create event"}</button>`,
      onMount: (api) => {
        const body = api.wrapper.querySelector("[data-links-body]");
        const errorBox = api.wrapper.querySelector("[data-event-error]");
        api.wrapper.querySelector("[data-add-link]").addEventListener("click", () => {
          body.insertAdjacentHTML("beforeend", linkRow({}));
        });
        body.addEventListener("click", (event_) => {
          const remove = event_.target.closest("[data-link-remove]");
          if (remove) remove.closest("[data-link-row]").remove();
        });
        api.wrapper.querySelector("[data-save-event]").addEventListener("click", async () => {
          errorBox.classList.add("hidden");
          const title = api.wrapper.querySelector("[data-event-title]").value.trim();
          const eventDate = api.wrapper.querySelector("[data-event-date]").value;
          if (!title) {
            errorBox.textContent = "A title is required";
            errorBox.classList.remove("hidden");
            return;
          }
          if (!eventDate) {
            errorBox.textContent = "Choose the event date";
            errorBox.classList.remove("hidden");
            return;
          }
          const linkRows = [...body.querySelectorAll("[data-link-row]")];
          const linksPayload = [];
          const seen = new Set();
          for (const row of linkRows) {
            const activityId = row.querySelector("[data-link-activity]").value;
            if (!activityId) continue;
            if (seen.has(activityId)) {
              errorBox.textContent = "Each activity can appear only once";
              errorBox.classList.remove("hidden");
              return;
            }
            seen.add(activityId);
            linksPayload.push({
              activity_id: activityId,
              delay_days: Number(row.querySelector("[data-link-days]").value || 0),
              notes: row.querySelector("[data-link-notes]").value.trim(),
            });
          }
          const payload = {
            ref_number: api.wrapper.querySelector("[data-event-ref]").value.trim(),
            title,
            description: api.wrapper.querySelector("[data-event-desc]").value.trim(),
            event_date: eventDate,
            start_date: api.wrapper.querySelector("[data-event-start]").value || null,
            end_date: api.wrapper.querySelector("[data-event-end]").value || null,
            event_type: api.wrapper.querySelector("[data-event-type]").value,
            responsible_party: api.wrapper.querySelector("[data-event-party]").value,
            status: api.wrapper.querySelector("[data-event-status]").value,
            days_claimed: Number(api.wrapper.querySelector("[data-event-days]").value || 0),
            eot_requested: Number(api.wrapper.querySelector("[data-event-eot-req]").value || 0),
            eot_granted: Number(api.wrapper.querySelector("[data-event-eot-granted]").value || 0),
            eot_status: api.wrapper.querySelector("[data-event-eot-status]").value,
            cost_impact: Number(api.wrapper.querySelector("[data-event-cost]").value || 0),
            links: linksPayload,
          };
          const save = api.wrapper.querySelector("[data-save-event]");
          save.disabled = true;
          const original = save.textContent;
          save.textContent = "Saving…";
          try {
            if (editing) await planApi.updateDelayEvent(event.id, payload);
            else await planApi.createDelayEvent(ctx.pid, payload);
            toast(editing ? "Delay event updated" : "Delay event created");
            api.close();
            await load();
            draw();
          } catch (error) {
            errorBox.textContent = error.message || "Could not save delay event";
            errorBox.classList.remove("hidden");
          } finally {
            save.disabled = false;
            save.textContent = original;
          }
        });
      },
    });
    return modal;
  }

  function openTiaResult(result) {
    const changed = result.changed_activities || [];
    openModal({
      title: `Time impact analysis — ${result.ref_number || "delay event"}`,
      subtitle: "Analytical CPM impact of inserting the event's delay days into the current programme.",
      size: "extra-wide",
      body: `<div class="kpi-grid pl-kpi-grid">
          ${kpi({ label: "Project delay", value: `${number(result.delay_days)}d`, sub: `${esc(shortDate(result.base_project_finish))} → ${esc(shortDate(result.impacted_project_finish))}`, iconName: "delay", tone: Number(result.delay_days) > 0 ? "red" : "green" })}
          ${kpi({ label: "Critical activities", value: `${number(result.base_critical_count)} → ${number(result.impacted_critical_count)}`, sub: `${number(result.total_delay_inserted)} inserted delay days`, iconName: "critical", tone: "amber" })}
          ${kpi({ label: "Impacted finish", value: esc(mediumDate(result.impacted_project_finish)), sub: `Base ${esc(mediumDate(result.base_project_finish))}`, iconName: "calendar", tone: "purple", small: true })}
        </div>
        ${warningsBanner(result.warnings || [], "TIA warnings")}
        ${
          (result.critical_added || []).length || (result.critical_removed || []).length
            ? `<div class="row wrap mt-2" style="gap:6px">
                ${(result.critical_added || []).map((code) => `<span class="badge badge-critical no-dot">New critical ${esc(code)}</span>`).join("")}
                ${(result.critical_removed || []).map((code) => `<span class="badge badge-approved no-dot">Left critical ${esc(code)}</span>`).join("")}
              </div>`
            : ""
        }
        ${
          changed.length
            ? `<div class="table-wrap mt-2"><table class="table">
                <thead><tr><th>Activity</th><th class="num">Base start</th><th class="num">Impacted start</th><th class="num">Start shift</th><th class="num">Base finish</th><th class="num">Impacted finish</th><th class="num">Finish shift</th><th>Critical</th></tr></thead>
                <tbody>${changed
                  .slice(0, 200)
                  .map(
                    (row) => `<tr>
                      <td><span class="mono">${esc(row.code)}</span><div class="sub-cell">${esc(row.name)}</div></td>
                      <td class="num">${esc(shortDate(row.base_start))}</td>
                      <td class="num">${esc(shortDate(row.impacted_start))}</td>
                      <td class="num">${deltaText(row.start_shift_days, { invert: true })}</td>
                      <td class="num">${esc(shortDate(row.base_finish))}</td>
                      <td class="num">${esc(shortDate(row.impacted_finish))}</td>
                      <td class="num">${deltaText(row.finish_shift_days, { invert: true })}</td>
                      <td>${row.impacted_critical ? `<span class="badge badge-critical no-dot">Critical</span>` : `<span class="muted">—</span>`}</td>
                    </tr>`
                  )
                  .join("")}</tbody>
              </table></div>`
            : planEmpty("No date changes", "The inserted delay was absorbed by float.", "", "check")
        }
        <div class="info-banner mt-2">${icon("info")}<span>${esc(result.note || "Time impact analysis is analytical and not a contractual entitlement determination.")}</span></div>`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>`,
    });
  }

  async function runTia(event) {
    try {
      toast("Running time impact analysis…");
      const result = await planApi.runTia(event.id);
      await load();
      draw();
      openTiaResult(result);
    } catch (error) {
      toastError(error);
    }
  }

  async function removeEvent(event) {
    const ok = await confirmDialog({
      title: "Delete delay event?",
      message: `${event.ref_number} — ${event.title} and its activity links will be removed.`,
      confirmLabel: "Delete event",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteDelayEvent(event.id);
      toast("Delay event deleted");
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function draw() {
    const summary = analysis?.summary || {};
    const events = register.items || [];
    const totals = register.totals || {};
    const changedRows = (analysis?.rows || []).filter((row) => row.status !== "unchanged").slice(0, 60);
    const critical = (analysis?.current_critical_path || []).slice(0, 30);
    container.innerHTML = `${readOnlyBanner("Your role can view delay analysis but cannot record events or run TIA.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("delay")} Delay analysis &amp; EOT</h2>
          <p class="pl-view-sub">Delay register, critical-path comparison and time impact analysis against the current programme.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-delay-refresh>${icon("refresh")} Refresh</button>
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-delay-new>${icon("plus")} New delay event</button>` : ""}
        </div>
      </div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Delay events", value: number(totals.count ?? events.length), sub: `${number(totals.open_count)} open · ${number(totals.assessed_count)} assessed`, iconName: "delay", tone: "blue" })}
        ${kpi({ label: "Finish variance", value: deltaText(summary.project_finish_variance_days, { invert: true }), sub: `Baseline ${esc(shortDate(summary.baseline_project_finish))} → current ${esc(shortDate(summary.current_project_finish))}`, iconName: "calendar", tone: Number(summary.project_finish_variance_days || 0) > 0 ? "red" : "green", small: true })}
        ${kpi({ label: "EOT requested / granted", value: `${number(totals.eot_requested_total)} / ${number(totals.eot_granted_total)}`, sub: "Days across the register", iconName: "shield", tone: "amber" })}
        ${kpi({ label: "Cost impact", value: esc(money(totals.cost_impact_total, currencyOf(ctx), true)), sub: "Claimed cost impact", iconName: "cost", tone: "purple", small: true })}
      </div>
      ${warningsBanner(analysis?.baseline ? [] : [], "Delay warnings")}
      <section class="card mt-2">
        <div class="card-head"><div><h2>Delay &amp; EOT register</h2><div class="sub">${esc(number(events.length))} events · EOT requested ${esc(number(analysis?.eot_summary?.requested || 0))}d · granted ${esc(number(analysis?.eot_summary?.granted || 0))}d</div></div></div>
        ${
          events.length
            ? `<div class="table-wrap"><table class="table">
                <thead><tr><th>Reference</th><th>Event</th><th>Type / party</th><th>Status</th><th class="num">Claimed</th><th class="num">EOT</th><th class="num">Cost impact</th><th class="num">TIA</th><th class="actions"></th></tr></thead>
                <tbody>${events
                  .map((event) => {
                    const tia = event.analysis_result || {};
                    return `<tr>
                      <td><span class="mono">${esc(event.ref_number)}</span><div class="sub-cell">${esc(shortDate(event.event_date))}</div></td>
                      <td><div class="title-cell">${esc(event.title)}</div><div class="sub-cell">${esc(event.description ? event.description.slice(0, 90) : "No description")}</div></td>
                      <td><div>${esc(EVENT_TYPE_LABEL[event.event_type] || plabel(event.event_type))}</div><div class="sub-cell">${esc(PARTY_LABELS[event.responsible_party] || event.responsible_party)}</div></td>
                      <td>${pbadge(event.status)}</td>
                      <td class="num">${esc(number(event.days_claimed))}d</td>
                      <td class="num">${esc(number(event.eot_requested))} / ${esc(number(event.eot_granted))}d<div class="sub-cell">${esc(EOT_LABELS[event.eot_status] || event.eot_status)}</div></td>
                      <td class="num">${esc(money(event.cost_impact, currencyOf(ctx), true))}</td>
                      <td class="num">${tia.delay_days === undefined || tia.delay_days === null ? `<span class="muted">Not run</span>` : `<span class="pl-delta ${tia.delay_days > 0 ? "bad" : "good"}">${esc(number(tia.delay_days))}d</span>`}</td>
                      <td class="actions">
                        ${
                          canPlanWrite()
                            ? `<button type="button" class="icon-btn" data-delay-tia="${esc(event.id)}" title="Run time impact analysis">${icon("play")}</button>
                               <button type="button" class="icon-btn" data-delay-edit="${esc(event.id)}" title="Edit event">${icon("edit")}</button>
                               <button type="button" class="icon-btn" data-delay-delete="${esc(event.id)}" title="Delete event">${icon("trash")}</button>`
                            : `<button type="button" class="icon-btn" data-delay-view="${esc(event.id)}" title="View event">${icon("eye")}</button>`
                        }
                      </td>
                    </tr>`;
                  })
                  .join("")}</tbody>
              </table></div>`
            : `<div class="card-body">${planEmpty(
                "No delay events recorded",
                "Record employer, contractor, weather or neutral delay events to track EOT and run time impact analysis.",
                canPlanWrite() ? `<button type="button" class="btn btn-primary" data-delay-new>${icon("plus")} New delay event</button>` : "",
                "delay"
              )}</div>`
        }
      </section>
      <div class="grid grid-sidebar mt-2">
        <section class="card">
          <div class="card-head"><div><h2>Schedule variance vs baseline</h2><div class="sub">${esc(analysis?.baseline?.name || "No approved primary baseline")}</div></div></div>
          ${
            changedRows.length
              ? `<div class="table-wrap"><table class="table">
                  <thead><tr><th>Activity</th><th>Status</th><th class="num">Baseline finish</th><th class="num">Current finish</th><th class="num">Finish Δ</th><th>Critical</th></tr></thead>
                  <tbody>${changedRows
                    .map(
                      (row) => `<tr>
                        <td><span class="mono">${esc(row.code)}</span><div class="sub-cell">${esc(row.name)}</div></td>
                        <td><span class="badge badge-${row.status === "new" ? "submitted" : row.status === "removed" ? "rejected" : "medium"} no-dot">${esc(plabel(row.status))}</span></td>
                        <td class="num">${esc(shortDate(row.baseline_finish))}</td>
                        <td class="num">${esc(shortDate(row.current_finish))}</td>
                        <td class="num">${deltaText(row.finish_variance_days, { invert: true })}</td>
                        <td class="small">${row.current_critical ? `<span class="badge badge-critical no-dot">Critical</span>` : `<span class="muted">—</span>`}</td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table></div>`
              : `<div class="card-body">${planEmpty("No variance rows", "Approve a baseline and recalculate the programme to compare dates.", "", "baseline")}</div>`
          }
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Current critical path</h2><div class="sub">Top ${critical.length} critical activities driving completion.</div></div></div>
          ${
            critical.length
              ? `<div class="card-body pl-critical-list">${critical
                  .map(
                    (row) => `<div class="pl-list-row">
                      <div class="grow">
                        <div class="title-cell"><span class="mono">${esc(row.code)}</span> ${esc(row.name)}</div>
                        <div class="sub-cell">${esc(shortDate(row.early_start))} → ${esc(shortDate(row.early_finish))} · ${esc(pct(row.percent_complete, 0))}</div>
                      </div>
                      ${floatCell(row.total_float)}
                    </div>`
                  )
                  .join("")}</div>`
              : `<div class="card-body">${planEmpty("No critical activities", "Add logic links and recalculate the schedule.", "", "critical")}</div>`
          }
        </section>
      </div>`;

    container.querySelector("[data-delay-new]")?.addEventListener("click", () => openEventForm(null));
    container.querySelector("[data-delay-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    const find = (id) => events.find((row) => row.id === id);
    container.querySelectorAll("[data-delay-tia]").forEach((button) =>
      button.addEventListener("click", () => {
        const event = find(button.dataset.delayTia);
        if (event) runTia(event);
      })
    );
    container.querySelectorAll("[data-delay-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const event = find(button.dataset.delayEdit);
        if (event) openEventForm(event);
      })
    );
    container.querySelectorAll("[data-delay-view]").forEach((button) =>
      button.addEventListener("click", () => {
        const event = find(button.dataset.delayView);
        if (event) openEventForm(event);
      })
    );
    container.querySelectorAll("[data-delay-delete]").forEach((button) =>
      button.addEventListener("click", () => {
        const event = find(button.dataset.delayDelete);
        if (event) removeEvent(event);
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* What-if and recovery scenarios                                             */
/* ========================================================================== */
export async function renderScenarios(container, ctx) {
  let scenarios = { items: [], total: 0 };
  let baselines = { items: [] };
  let rowSeq = 0;

  async function load() {
    const [list, base] = await Promise.all([planApi.scenarios(ctx.pid), planApi.baselines(ctx.pid)]);
    scenarios = list;
    baselines = base;
  }
  await load();

  const approvedBaselines = () => (baselines.items || []).filter((row) => row.status === "approved");

  function relationshipOptions(selected) {
    return (ctx.relationships || [])
      .map(
        (rel) =>
          `<option value="${esc(rel.id)}" ${rel.id === selected ? "selected" : ""}>${esc(rel.predecessor_code)} → ${esc(rel.successor_code)} (${esc(rel.rel_type)}${Number(rel.lag_days) ? ` ${Number(rel.lag_days) > 0 ? "+" : ""}${esc(rel.lag_days)}d` : ""})</option>`
      )
      .join("");
  }

  function activityOptions(selected) {
    return (ctx.activities || [])
      .slice()
      .sort((a, b) => String(a.code).localeCompare(String(b.code)))
      .map((act) => `<option value="${esc(act.id)}" ${act.id === selected ? "selected" : ""}>${esc(act.code)} — ${esc(act.name)}</option>`)
      .join("");
  }

  function adjustmentRow(adj = {}) {
    rowSeq += 1;
    const kind = adj.kind || "activity";
    return `<tr data-adj-row data-row-seq="${rowSeq}">
      <td><select class="select" data-adj-kind>
        <option value="activity" ${kind === "activity" ? "selected" : ""}>Activity</option>
        <option value="relationship" ${kind === "relationship" ? "selected" : ""}>Relationship</option>
      </select></td>
      <td class="pl-adj-target">
        <select class="select" data-adj-activity style="${kind === "activity" ? "" : "display:none"}">
          <option value="">Select activity…</option>
          ${activityOptions(adj.activity_id || "")}
        </select>
        <select class="select" data-adj-relationship style="${kind === "relationship" ? "" : "display:none"}">
          <option value="">Select relationship…</option>
          ${relationshipOptions(adj.relationship_id || "")}
        </select>
      </td>
      <td><input class="input" type="number" step="1" value="${esc(adj.duration_delta ?? "")}" data-adj-duration ${kind === "activity" ? "" : "disabled"} /></td>
      <td><input class="input" type="number" step="1" value="${esc(adj.start_shift_days ?? "")}" data-adj-shift ${kind === "activity" ? "" : "disabled"} /></td>
      <td><input class="input" type="number" step="1" value="${esc(adj.lag_delta ?? "")}" data-adj-lag ${kind === "relationship" ? "" : "disabled"} /></td>
      <td><button type="button" class="icon-btn" data-adj-remove title="Remove adjustment">${icon("trash")}</button></td>
    </tr>`;
  }

  function openScenarioForm(scenario = null) {
    const editing = Boolean(scenario?.id);
    const adjustments = scenario?.adjustments?.length ? scenario.adjustments : [{}];
    const modal = openModal({
      title: editing ? `Edit scenario — ${scenario.name}` : "New what-if scenario",
      subtitle: "Adjust durations, starts or relationship lag on a copy of the programme. The live schedule is untouched until you promote it.",
      size: "extra-wide",
      body: `<div class="form-grid">
        <div class="field span-2"><label>Scenario name</label><input class="input" type="text" maxlength="160" value="${esc(scenario?.name || "")}" data-scenario-name /></div>
        <div class="field"><label>Type</label><select class="select" data-scenario-type>
          <option value="what_if" ${((scenario?.scenario_type || "what_if") === "what_if") ? "selected" : ""}>What-if</option>
          <option value="recovery" ${(scenario?.scenario_type === "recovery") ? "selected" : ""}>Recovery</option>
        </select></div>
        <div class="field"><label>Base programme</label><select class="select" data-scenario-base>
          <option value="current" ${((scenario?.base_type || "current") === "current") ? "selected" : ""}>Current live programme</option>
          <option value="baseline" ${(scenario?.base_type === "baseline") ? "selected" : ""}>Approved baseline</option>
        </select></div>
        <div class="field span-2" data-baseline-field style="${scenario?.base_type === "baseline" ? "" : "display:none"}">
          <label>Baseline</label>
          <select class="select" data-scenario-baseline>
            <option value="">Select an approved baseline…</option>
            ${approvedBaselines().map((row) => `<option value="${esc(row.id)}" ${scenario?.base_baseline_id === row.id ? "selected" : ""}>${esc(row.name)} — ${esc(shortDate(row.project_finish))}</option>`).join("")}
          </select>
        </div>
        <div class="field span-2"><label>Description</label><textarea class="textarea" rows="2" data-scenario-desc>${esc(scenario?.description || "")}</textarea></div>
      </div>
      <div class="pl-entry-head">
        <div><strong>Adjustments</strong><div class="small muted">Duration delta (working days), start shift (working days) or relationship lag delta.</div></div>
        <button type="button" class="btn btn-sm btn-secondary" data-add-adj>${icon("plus")} Add adjustment</button>
      </div>
      <div class="table-wrap"><table class="table pl-entry-table">
        <thead><tr><th>Target</th><th>Activity / relationship</th><th class="num">Duration Δ</th><th class="num">Start shift</th><th class="num">Lag Δ</th><th></th></tr></thead>
        <tbody data-adj-body>${adjustments.map((adj) => adjustmentRow(adj)).join("")}</tbody>
      </table></div>
      <div class="modal-error hidden" data-scenario-error></div>`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Cancel</button>
        <button type="button" class="btn btn-primary" data-save-scenario>${editing ? "Save scenario" : "Create scenario"}</button>`,
      onMount: (api) => {
        const body = api.wrapper.querySelector("[data-adj-body]");
        const errorBox = api.wrapper.querySelector("[data-scenario-error]");
        const baseSelect = api.wrapper.querySelector("[data-scenario-base]");
        const baselineField = api.wrapper.querySelector("[data-baseline-field]");
        baseSelect.addEventListener("change", () => {
          baselineField.style.display = baseSelect.value === "baseline" ? "" : "none";
        });
        api.wrapper.querySelector("[data-add-adj]").addEventListener("click", () => {
          body.insertAdjacentHTML("beforeend", adjustmentRow({}));
        });
        body.addEventListener("change", (event_) => {
          const kindSelect = event_.target.closest("[data-adj-kind]");
          if (!kindSelect) return;
          const row = kindSelect.closest("[data-adj-row]");
          const isActivity = kindSelect.value === "activity";
          row.querySelector("[data-adj-activity]").style.display = isActivity ? "" : "none";
          row.querySelector("[data-adj-relationship]").style.display = isActivity ? "none" : "";
          row.querySelector("[data-adj-duration]").disabled = !isActivity;
          row.querySelector("[data-adj-shift]").disabled = !isActivity;
          row.querySelector("[data-adj-lag]").disabled = isActivity;
        });
        body.addEventListener("click", (event_) => {
          const remove = event_.target.closest("[data-adj-remove]");
          if (remove) remove.closest("[data-adj-row]").remove();
        });
        api.wrapper.querySelector("[data-save-scenario]").addEventListener("click", async () => {
          errorBox.classList.add("hidden");
          const name = api.wrapper.querySelector("[data-scenario-name]").value.trim();
          if (!name) {
            errorBox.textContent = "A scenario name is required";
            errorBox.classList.remove("hidden");
            return;
          }
          const baseType = baseSelect.value;
          const baseBaselineId = baseType === "baseline" ? api.wrapper.querySelector("[data-scenario-baseline]").value : null;
          if (baseType === "baseline" && !baseBaselineId) {
            errorBox.textContent = "Choose an approved baseline";
            errorBox.classList.remove("hidden");
            return;
          }
          const payloadAdjustments = [];
          for (const row of body.querySelectorAll("[data-adj-row]")) {
            const kind = row.querySelector("[data-adj-kind]").value;
            if (kind === "activity") {
              const activityId = row.querySelector("[data-adj-activity]").value;
              if (!activityId) continue;
              const duration = row.querySelector("[data-adj-duration]").value;
              const shift = row.querySelector("[data-adj-shift]").value;
              const adj = { kind: "activity", activity_id: activityId };
              if (duration !== "" && Number(duration) !== 0) adj.duration_delta = Number(duration);
              if (shift !== "" && Number(shift) !== 0) adj.start_shift_days = Number(shift);
              if (adj.duration_delta === undefined && adj.start_shift_days === undefined) continue;
              payloadAdjustments.push(adj);
            } else {
              const relationshipId = row.querySelector("[data-adj-relationship]").value;
              if (!relationshipId) continue;
              const lag = row.querySelector("[data-adj-lag]").value;
              if (lag === "" || Number(lag) === 0) continue;
              payloadAdjustments.push({ kind: "relationship", relationship_id: relationshipId, lag_delta: Number(lag) });
            }
          }
          const payload = {
            name,
            description: api.wrapper.querySelector("[data-scenario-desc]").value.trim(),
            scenario_type: api.wrapper.querySelector("[data-scenario-type]").value,
            base_type: baseType,
            base_baseline_id: baseBaselineId,
            adjustments: payloadAdjustments,
          };
          const save = api.wrapper.querySelector("[data-save-scenario]");
          save.disabled = true;
          const original = save.textContent;
          save.textContent = "Saving…";
          try {
            if (editing) await planApi.updateScenario(scenario.id, payload);
            else await planApi.createScenario(ctx.pid, payload);
            toast(editing ? "Scenario updated" : "Scenario created");
            api.close();
            await load();
            draw();
          } catch (error) {
            errorBox.textContent = error.message || "Could not save scenario";
            errorBox.classList.remove("hidden");
          } finally {
            save.disabled = false;
            save.textContent = original;
          }
        });
      },
    });
    return modal;
  }

  function showResult(scenario) {
    const result = scenario.result || {};
    const rows = (result.activities || []).filter(
      (row) => Number(row.start_variance_days || 0) !== 0 || Number(row.finish_variance_days || 0) !== 0 || row.base_critical !== row.scenario_critical
    );
    openModal({
      title: `Scenario result — ${scenario.name}`,
      subtitle: `${scenario.scenario_type === "recovery" ? "Recovery" : "What-if"} · base ${scenario.base_type === "baseline" ? "approved baseline" : "current programme"}`,
      size: "extra-wide",
      body: `<div class="kpi-grid pl-kpi-grid">
          ${kpi({ label: "Forecast finish", value: esc(mediumDate(result.forecast_finish || scenario.forecast_finish)), sub: `Base ${esc(mediumDate(result.base_project_finish))}`, iconName: "calendar", tone: "teal", small: true })}
          ${kpi({ label: "Finish slip", value: `${number(result.delay_days)}d`, sub: "Working days versus base", iconName: "delay", tone: Number(result.delay_days) > 0 ? "red" : "green" })}
          ${kpi({ label: "Critical activities", value: `${number(result.base_critical_count)} → ${number(result.critical_count)}`, sub: `${number(result.negative_float_count)} negative float`, iconName: "critical", tone: "amber" })}
          ${kpi({ label: "Adjustments applied", value: number((result.adjustments || []).length), sub: `Run ${esc(fmtDateTime(result.run_at))}`, iconName: "scenario", tone: "purple" })}
        </div>
        ${
          (result.critical_added || []).length || (result.critical_removed || []).length
            ? `<div class="row wrap mt-2" style="gap:6px">
                ${(result.critical_added || []).map((code) => `<span class="badge badge-critical no-dot">New critical ${esc(code)}</span>`).join("")}
                ${(result.critical_removed || []).map((code) => `<span class="badge badge-approved no-dot">Left critical ${esc(code)}</span>`).join("")}
              </div>`
            : ""
        }
        ${warningsBanner(result.warnings || [], "Scenario warnings")}
        ${
          rows.length
            ? `<div class="table-wrap mt-2"><table class="table">
                <thead><tr><th>Activity</th><th class="num">Base start</th><th class="num">Scenario start</th><th class="num">Start Δ</th><th class="num">Base finish</th><th class="num">Scenario finish</th><th class="num">Finish Δ</th><th>Critical</th></tr></thead>
                <tbody>${rows
                  .slice(0, 200)
                  .map(
                    (row) => `<tr>
                      <td><span class="mono">${esc(row.code)}</span><div class="sub-cell">${esc(row.name)}</div></td>
                      <td class="num">${esc(shortDate(row.base_start))}</td>
                      <td class="num">${esc(shortDate(row.scenario_start))}</td>
                      <td class="num">${deltaText(row.start_variance_days, { invert: true })}</td>
                      <td class="num">${esc(shortDate(row.base_finish))}</td>
                      <td class="num">${esc(shortDate(row.scenario_finish))}</td>
                      <td class="num">${deltaText(row.finish_variance_days, { invert: true })}</td>
                      <td class="small">${row.scenario_critical ? `<span class="badge badge-critical no-dot">Critical</span>` : `<span class="muted">—</span>`}</td>
                    </tr>`
                  )
                  .join("")}</tbody>
              </table></div>
              ${rows.length > 200 ? `<div class="small muted mt-1">Showing first 200 of ${number(rows.length)} changed activities.</div>` : ""}`
            : planEmpty("No date changes", "The scenario adjustments did not change any activity dates.", "", "check")
        }`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>`,
    });
  }

  async function runScenario(scenario) {
    try {
      toast("Running scenario…");
      const response = await planApi.runScenario(scenario.id);
      const result = response?.result || response || {};
      await load();
      draw();
      showResult({ ...scenario, result, forecast_finish: result.forecast_finish || response?.forecast_finish });
    } catch (error) {
      toastError(error);
    }
  }

  async function promoteScenario(scenario) {
    const ok = await confirmDialog({
      title: "Promote scenario to live programme?",
      message: `“${scenario.name}” adjustments will be written to the live programme (duration changes, start constraints and lag adjustments) and the schedule recalculated. This changes the working programme.`,
      confirmLabel: "Promote scenario",
      danger: true,
    });
    if (!ok) return;
    try {
      const result = await planApi.promoteScenario(scenario.id);
      toast(`Scenario promoted · ${number(result.applied_adjustments)} adjustments · finish ${mediumDate(result.project_finish)}`);
      await ctx.reload();
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  async function removeScenario(scenario) {
    const ok = await confirmDialog({
      title: "Delete scenario?",
      message: `“${scenario.name}” and its saved result will be removed. The live programme is unaffected.`,
      confirmLabel: "Delete scenario",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteScenario(scenario.id);
      toast("Scenario deleted");
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function draw() {
    const items = scenarios.items || [];
    const whatIf = items.filter((row) => row.scenario_type === "what_if").length;
    const recovery = items.filter((row) => row.scenario_type === "recovery").length;
    const latestForecast = items
      .map((row) => row.forecast_finish)
      .filter(Boolean)
      .sort()
      .pop();
    container.innerHTML = `${readOnlyBanner("Your role can view scenarios but cannot create, run or promote them.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("scenario")} What-if &amp; recovery scenarios</h2>
          <p class="pl-view-sub">Test duration, start and logic changes on a copy of the programme, then promote the preferred option.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-scenario-refresh>${icon("refresh")} Refresh</button>
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-scenario-new>${icon("plus")} New scenario</button>` : ""}
        </div>
      </div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Scenarios", value: number(items.length), sub: `${number(whatIf)} what-if · ${number(recovery)} recovery`, iconName: "scenario", tone: "blue" })}
        ${kpi({ label: "Latest forecast", value: esc(mediumDate(latestForecast)), sub: "Earliest scenario forecast finish", iconName: "calendar", tone: "teal", small: true })}
        ${kpi({ label: "Approved baselines", value: number(approvedBaselines().length), sub: "Available as a scenario base", iconName: "baseline", tone: "purple" })}
        ${kpi({ label: "Live finish", value: esc(shortDate(ctx.overview?.metrics?.project_finish)), sub: "Current programme", iconName: "progress", tone: "amber", small: true })}
      </div>
      ${
        items.length
          ? `<div class="pl-scenario-grid mt-2">${items
              .map((row) => {
                const result = row.result || {};
                return `<section class="card pl-scenario-card">
                  <div class="card-head">
                    <div class="grow">
                      <h2>${esc(row.name)}</h2>
                      <div class="sub">${esc(plabel(row.scenario_type))} · base ${esc(row.base_type === "baseline" ? "approved baseline" : "current programme")}</div>
                    </div>
                    <span class="badge badge-${row.scenario_type === "recovery" ? "medium" : "planning"} no-dot">${esc(plabel(row.scenario_type))}</span>
                  </div>
                  <div class="card-body">
                    <p class="small muted">${esc(row.description || "No description")}</p>
                    <dl class="detail-list">
                      <div class="detail-row"><dt>Forecast finish</dt><dd>${esc(mediumDate(row.forecast_finish || result.forecast_finish))}</dd></div>
                      <div class="detail-row"><dt>Slip vs base</dt><dd>${result.delay_days === undefined ? `<span class="muted">Not run</span>` : `${number(result.delay_days)}d`}</dd></div>
                      <div class="detail-row"><dt>Adjustments</dt><dd>${esc(number((row.adjustments || []).length))}</dd></div>
                      <div class="detail-row"><dt>Critical</dt><dd>${result.critical_count === undefined ? "—" : `${number(result.base_critical_count)} → ${number(result.critical_count)}`}</dd></div>
                    </dl>
                    <div class="row wrap mt-1">
                      <button type="button" class="btn btn-sm btn-primary" data-scenario-run="${esc(row.id)}">${icon("play")} Run</button>
                      ${
                        row.result && Object.keys(row.result).length
                          ? `<button type="button" class="btn btn-sm btn-secondary" data-scenario-result="${esc(row.id)}">${icon("eye")} Result</button>`
                          : ""
                      }
                      ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-secondary" data-scenario-edit="${esc(row.id)}">${icon("edit")} Edit</button>` : ""}
                      ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-secondary" data-scenario-promote="${esc(row.id)}">${icon("upload")} Promote</button>` : ""}
                      ${canPlanWrite() ? `<button type="button" class="icon-btn" data-scenario-delete="${esc(row.id)}" title="Delete scenario">${icon("trash")}</button>` : ""}
                    </div>
                  </div>
                </section>`;
              })
              .join("")}</div>`
          : `<div class="mt-2">${planEmpty(
              "No scenarios yet",
              "Create a what-if or recovery scenario to test a revised sequence, longer durations or logic changes without touching the live programme.",
              canPlanWrite() ? `<button type="button" class="btn btn-primary" data-scenario-new>${icon("plus")} New scenario</button>` : "",
              "scenario"
            )}</div>`
      }`;

    const find = (id) => items.find((row) => row.id === id);
    container.querySelector("[data-scenario-new]")?.addEventListener("click", () => openScenarioForm(null));
    container.querySelector("[data-scenario-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelectorAll("[data-scenario-run]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.scenarioRun);
        if (row) runScenario(row);
      })
    );
    container.querySelectorAll("[data-scenario-result]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.scenarioResult);
        if (row) showResult(row);
      })
    );
    container.querySelectorAll("[data-scenario-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.scenarioEdit);
        if (row) openScenarioForm(row);
      })
    );
    container.querySelectorAll("[data-scenario-promote]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.scenarioPromote);
        if (row) promoteScenario(row);
      })
    );
    container.querySelectorAll("[data-scenario-delete]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.scenarioDelete);
        if (row) removeScenario(row);
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* Reports, import and export                                                 */
/* ========================================================================== */
export async function renderReports(container, ctx) {
  let catalog = { items: [] };
  let runs = { items: [] };
  let importKind = "xer";
  let busy = false;

  async function load() {
    const [cat, runList] = await Promise.all([
      planApi.reportCatalog(),
      planApi.runs(ctx.pid, 15).catch(() => ({ items: [] })),
    ]);
    catalog = cat;
    runs = runList;
  }
  await load();

  async function downloadReport(key, format, button) {
    if (busy) return;
    busy = true;
    const original = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `${icon("download")} Preparing…`;
    try {
      await planApi.downloadReport(ctx.pid, key, format);
      toast(`${format.toUpperCase()} report downloaded`);
    } catch (error) {
      toastError(error);
    } finally {
      busy = false;
      button.disabled = false;
      button.innerHTML = original;
    }
  }

  async function exportFile(kind, button) {
    if (busy) return;
    busy = true;
    const original = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `${icon("download")} Preparing…`;
    try {
      await planApi.exportFile(ctx.pid, kind);
      toast(`${kind === "xer" ? "Primavera XER" : "MS Project XML"} exported`);
    } catch (error) {
      toastError(error);
    } finally {
      busy = false;
      button.disabled = false;
      button.innerHTML = original;
    }
  }

  function showImportResult(result) {
    openModal({
      title: "Import complete",
      subtitle: "The programme was imported and the schedule recalculated.",
      size: "wide",
      body: `<div class="kpi-grid pl-kpi-grid">
          ${kpi({ label: "Activities", value: number(result.activities), sub: "Imported into the live programme", iconName: "activity", tone: "blue" })}
          ${kpi({ label: "Relationships", value: number(result.relationships), sub: "Logic links", iconName: "link", tone: "teal" })}
          ${kpi({ label: "WBS nodes", value: number(result.wbs_nodes), sub: "Structure created", iconName: "wbs", tone: "purple" })}
          ${kpi({ label: "Project finish", value: esc(mediumDate(result.project_finish)), sub: "After recalculation", iconName: "calendar", tone: "amber", small: true })}
        </div>
        ${(result.skipped_codes || []).length ? `<div class="info-banner mt-2">${icon("info")}<span>Skipped ${esc(number(result.skipped_codes.length))} unsupported code values: ${esc(result.skipped_codes.slice(0, 12).join(", "))}${result.skipped_codes.length > 12 ? "…" : ""}</span></div>` : ""}
        ${warningsBanner(result.warnings || [], "Import warnings")}`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>`,
    });
  }

  async function doImport(fileInput, replaceCheckbox, button) {
    const file = fileInput.files?.[0];
    if (!file) {
      toast("Choose a file to import", "error");
      return;
    }
    if (busy) return;
    busy = true;
    const original = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `${icon("upload")} Importing…`;
    try {
      const result = await planApi.importFile(ctx.pid, importKind, file, Boolean(replaceCheckbox.checked));
      toast("Programme imported and recalculated");
      fileInput.value = "";
      await ctx.reload();
      await load();
      draw();
      showImportResult(result);
    } catch (error) {
      toastError(error);
    } finally {
      busy = false;
      button.disabled = false;
      button.innerHTML = original;
    }
  }

  function draw() {
    const items = catalog.items || [];
    const runItems = runs.items || [];
    container.innerHTML = `${readOnlyBanner("Your role can download reports but cannot import programmes.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("report")} Planning reports</h2>
          <p class="pl-view-sub">Master schedule, critical path, baseline comparison, resources, progress, lookahead, cost/EVM and delay registers.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-reports-refresh>${icon("refresh")} Refresh</button>
        </div>
      </div>
      <div class="pl-report-grid">
        ${items
          .map(
            (report) => `<section class="card pl-report-card">
              <div class="card-body">
                <div class="pl-report-icon">${icon(
                  report.key === "master-schedule"
                    ? "gantt"
                    : report.key === "critical-path"
                      ? "critical"
                      : report.key === "baseline-comparison"
                        ? "baseline"
                        : report.key === "resources"
                          ? "resources"
                          : report.key === "progress"
                            ? "progress"
                            : report.key === "lookahead-2"
                              ? "clock"
                              : report.key === "cost-evm"
                                ? "evm"
                                : "delay"
                )}</div>
                <div class="grow">
                  <h3>${esc(report.name)}</h3>
                  <p>${esc(report.description)}</p>
                  <div class="row wrap" style="gap:6px">
                    ${["csv", "xlsx", "pdf"]
                      .map(
                        (format) =>
                          `<button type="button" class="btn btn-sm btn-secondary" data-report="${esc(report.key)}" data-format="${format}">${icon("download")} ${format.toUpperCase()}</button>`
                      )
                      .join("")}
                  </div>
                </div>
              </div>
            </section>`
          )
          .join("")}
      </div>
      <div class="grid grid-sidebar mt-2">
        <section class="card">
          <div class="card-head"><div><h2>Primavera P6 &amp; MS Project exchange</h2><div class="sub">Import or export the programme as P6 XER or MS Project XML (MSPDI).</div></div></div>
          <div class="card-body">
            <div class="pl-exchange">
              <div>
                <h3>Export</h3>
                <p class="small muted">Download the current live programme. Calendars, activities, WBS and logic are included where the format supports them.</p>
                <div class="row wrap" style="gap:6px">
                  <button type="button" class="btn btn-sm btn-secondary" data-export="xer">${icon("download")} Primavera XER</button>
                  <button type="button" class="btn btn-sm btn-secondary" data-export="mspdi">${icon("download")} MS Project XML</button>
                </div>
              </div>
              <div>
                <h3>Import</h3>
                <p class="small muted">Upload a .xer or .xml file. Imported activities, WBS and relationships replace the live programme when “Replace” is checked.</p>
                <div class="filters pl-filters">
                  <select class="select" data-import-kind>
                    <option value="xer" ${importKind === "xer" ? "selected" : ""}>Primavera XER</option>
                    <option value="mspdi" ${importKind === "mspdi" ? "selected" : ""}>MS Project XML</option>
                  </select>
                  <input class="input" type="file" accept=".xer,.xml" data-import-file />
                  <label class="check-row"><input type="checkbox" data-import-replace /> Replace live programme</label>
                  ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-import-run>${icon("upload")} Import</button>` : ""}
                </div>
              </div>
            </div>
            <div class="info-banner mt-2">${icon("info")}<span>Supported subset only: XER does not carry calendar exceptions or resource assignments; MSPDI import regenerates activity codes as A0001… and WBS names as “WBS &lt;code&gt;”. Always review the schedule after import.</span></div>
          </div>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Schedule run history</h2><div class="sub">Last ${esc(number(runItems.length))} recalculation runs.</div></div></div>
          ${
            runItems.length
              ? `<div class="card-body pl-run-list">${runItems
                  .map(
                    (run) => `<div class="pl-list-row">
                      <div class="pl-run-icon">${icon("refresh")}</div>
                      <div class="grow">
                        <div class="title-cell">${esc(RUN_TRIGGER[run.trigger] || plabel(run.trigger))}</div>
                        <div class="sub-cell">${esc(fmtDateTime(run.created_at))} · rev ${esc(run.schedule_revision)} · ${esc(number(run.activity_count))} activities</div>
                      </div>
                      <div class="right small muted">${esc(number(run.duration_ms || 0))} ms<br />${esc(shortDate(run.project_finish))}</div>
                    </div>`
                  )
                  .join("")}</div>`
              : `<div class="card-body">${planEmpty("No schedule runs", "Recalculate the programme to record a run.", "", "refresh")}</div>`
          }
        </section>
      </div>`;

    container.querySelector("[data-reports-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelectorAll("[data-report]").forEach((button) =>
      button.addEventListener("click", () =>
        downloadReport(button.dataset.report, button.dataset.format, button)
      )
    );
    container.querySelectorAll("[data-export]").forEach((button) =>
      button.addEventListener("click", () => exportFile(button.dataset.export, button))
    );
    container.querySelector("[data-import-kind]")?.addEventListener("change", (event) => {
      importKind = event.target.value;
    });
    const importButton = container.querySelector("[data-import-run]");
    if (importButton) {
      importButton.addEventListener("click", () =>
        doImport(
          container.querySelector("[data-import-file]"),
          container.querySelector("[data-import-replace]"),
          importButton
        )
      );
    }
  }

  draw();
}
