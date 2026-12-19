import {
  addDaysISO,
  canPlanApprove,
  canPlanBaseline,
  canPlanProgress,
  canPlanResources,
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

const CURRENCY_FALLBACK = "USD";
const currencyOf = (ctx) => ctx.project?.currency || CURRENCY_FALLBACK;

function scrollTable(headers, rows, className = "") {
  return `<div class="table-wrap"><table class="table ${className}">
    <thead><tr>${headers.join("")}</tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function metaChip(iconName, text, cls = "") {
  return `<span class="pl-chip ${cls}">${icon(iconName)} ${esc(text)}</span>`;
}

function reviewBadge(status) {
  return pbadge(status);
}

/* ========================================================================== */
/* Baselines                                                                  */
/* ========================================================================== */
export async function renderBaselines(container, ctx) {
  let data = { items: [], total: 0, primary_baseline_id: null };
  let compare = null;
  let compareFilter = "changed";
  let compareSearch = "";

  async function load() {
    data = await planApi.baselines(ctx.pid);
  }
  await load();

  const findRow = (id) => (data.items || []).find((row) => row.id === id) || null;

  function openCreate() {
    formModal({
      title: "Create baseline",
      subtitle: "Snapshots the current dates, durations, logic, float and cost into an immutable record once approved.",
      fields: [
        { name: "name", label: "Baseline name", required: true, max: 160, placeholder: "e.g. Contract baseline Rev A" },
        { name: "description", label: "Description", type: "textarea", rows: 3, span: 2 },
      ],
      values: { name: "", description: "" },
      submitLabel: "Create draft baseline",
      onSubmit: async (raw) => {
        const name = (raw.name || "").trim();
        if (!name) throw new Error("Baseline name is required");
        await planApi.createBaseline(ctx.pid, { name, description: raw.description || "" });
        toast("Baseline created as a draft. Approve it to lock the snapshot.");
        await load();
        draw();
        return true;
      },
    });
  }

  function openEdit(row) {
    formModal({
      title: `Edit ${row.name}`,
      subtitle: "Only draft baselines can be edited.",
      fields: [
        { name: "name", label: "Baseline name", required: true, max: 160 },
        { name: "description", label: "Description", type: "textarea", rows: 3, span: 2 },
      ],
      values: { name: row.name, description: row.description || "" },
      submitLabel: "Save baseline",
      onSubmit: async (raw) => {
        await planApi.updateBaseline(row.id, {
          name: (raw.name || "").trim(),
          description: raw.description || "",
        });
        toast("Baseline updated");
        await load();
        draw();
        return true;
      },
    });
  }

  async function approve(row) {
    const ok = await confirmDialog({
      title: "Approve this baseline?",
      message: `“${row.name}” will be frozen as an approved baseline. Approved snapshots cannot be edited, re-approved or deleted without owner/admin authorisation.`,
      confirmLabel: "Approve baseline",
    });
    if (!ok) return;
    try {
      await planApi.approveBaseline(row.id);
      toast("Baseline approved and locked");
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function reject(row) {
    formModal({
      title: "Reject baseline",
      subtitle: `“${row.name}” returns to a draft you can revise.`,
      fields: [{ name: "comment", label: "Reason for rejection", type: "textarea", rows: 3, span: 2, required: true }],
      values: { comment: "" },
      submitLabel: "Reject baseline",
      onSubmit: async (raw) => {
        const comment = (raw.comment || "").trim();
        if (!comment) throw new Error("A rejection reason is required");
        await planApi.rejectBaseline(row.id, comment);
        toast("Baseline rejected");
        await load();
        draw();
        return true;
      },
    });
  }

  async function remove(row) {
    const approved = row.status === "approved";
    const ok = await confirmDialog({
      title: approved ? "Authorise deletion of an approved baseline?" : "Delete draft baseline?",
      message: approved
        ? `“${row.name}” is an approved, contractual snapshot. Deletion requires owner or administrator authorisation and will be recorded in the audit log.`
        : `“${row.name}” and its captured activity dates will be removed.`,
      confirmLabel: approved ? "Authorise deletion" : "Delete baseline",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteBaseline(row.id, approved);
      toast(approved ? "Approved baseline deleted (audited)" : "Baseline deleted");
      if (compare?.baselineId === row.id) compare = null;
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  async function setPrimary(row) {
    try {
      await planApi.setPrimaryBaseline(row.id);
      toast(`“${row.name}” is now the primary baseline`);
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  async function toggleCompare(row) {
    if (compare?.baselineId === row.id) {
      compare = null;
      draw();
      return;
    }
    compare = { baselineId: row.id, name: row.name, loading: true, data: null, error: null };
    draw();
    try {
      compare.data = await planApi.compareBaseline(row.id);
    } catch (error) {
      compare.error = error.message || "Could not compare baseline";
    }
    compare.loading = false;
    draw();
  }

  function baselineRows() {
    return (data.items || [])
      .map((row) => {
        const approved = row.status === "approved";
        return `<tr>
          <td>
            <div class="row" style="gap:7px">
              <strong>${esc(row.name)}</strong>
              ${row.is_primary ? `<span class="badge badge-approved no-dot">${icon("shield")} Primary</span>` : ""}
            </div>
            <div class="sub-cell">${esc(row.description || "No description")}</div>
            ${row.rejection_reason ? `<div class="sub-cell pl-reject-reason">Rejected: ${esc(row.rejection_reason)}</div>` : ""}
          </td>
          <td>${reviewBadge(row.status)}</td>
          <td class="num">${esc(shortDate(row.data_date))}</td>
          <td class="num">${esc(shortDate(row.project_start))}<div class="sub-cell">${esc(shortDate(row.project_finish))}</div></td>
          <td class="num">${esc(number(row.activity_count))}</td>
          <td class="num">${esc(money(row.total_budget, currencyOf(ctx), true))}</td>
          <td class="num small">${esc(fmtDateTime(row.created_at))}${
            row.approved_at ? `<div class="sub-cell">Approved ${esc(fmtDateTime(row.approved_at))}</div>` : ""
          }</td>
          <td class="actions">
            <button type="button" class="icon-btn" data-baseline-compare="${esc(row.id)}" title="Compare with current">${icon("layers")}</button>
            ${
              !approved && canPlanBaseline()
                ? `<button type="button" class="icon-btn" data-baseline-edit="${esc(row.id)}" title="Edit draft">${icon("edit")}</button>`
                : ""
            }
            ${
              !approved && canPlanApprove()
                ? `<button type="button" class="icon-btn" data-baseline-approve="${esc(row.id)}" title="Approve baseline">${icon("check")}</button>
                   <button type="button" class="icon-btn" data-baseline-reject="${esc(row.id)}" title="Reject baseline">${icon("close")}</button>`
                : ""
            }
            ${
              approved && !row.is_primary && canPlanBaseline()
                ? `<button type="button" class="icon-btn" data-baseline-primary="${esc(row.id)}" title="Set as primary baseline">${icon("shield")}</button>`
                : ""
            }
            ${
              canPlanBaseline()
                ? `<button type="button" class="icon-btn" data-baseline-delete="${esc(row.id)}" title="${approved ? "Authorised delete" : "Delete draft"}">${icon("trash")}</button>`
                : ""
            }
          </td>
        </tr>`;
      })
      .join("");
  }

  function comparePanel() {
    if (!compare) return "";
    if (compare.loading) {
      return `<section class="card mt-2"><div class="card-body">${spinner("Comparing baseline with the current programme…")}</div></section>`;
    }
    if (compare.error) {
      return `<section class="card mt-2"><div class="card-body"><div class="modal-error">${esc(compare.error)}</div></div></section>`;
    }
    const summary = compare.data?.summary || {};
    const rows = (compare.data?.rows || []).filter((row) => {
      if (compareFilter === "changed" && row.status === "unchanged") return false;
      if (compareFilter === "critical" && !(row.baseline_critical || row.current_critical)) return false;
      if (compareSearch) {
        const term = compareSearch.toLowerCase();
        if (!`${row.code} ${row.name} ${row.wbs_code || ""}`.toLowerCase().includes(term)) return false;
      }
      return true;
    });
    const limited = rows.slice(0, 500);
    const body = limited.length
      ? scrollTable(
          [
            "<th>Activity ID</th>",
            "<th>Activity</th>",
            "<th>Status</th>",
            '<th class="num">Baseline</th>',
            '<th class="num">Current</th>',
            '<th class="num">Start Δ</th>',
            '<th class="num">Finish Δ</th>',
            '<th class="num">Duration Δ</th>',
            '<th class="num">Cost Δ</th>',
            "<th>Critical</th>",
          ],
          limited
            .map(
              (row) => `<tr>
                <td><span class="mono">${esc(row.code)}</span></td>
                <td><div class="title-cell">${esc(row.name)}</div><div class="sub-cell">${esc(row.wbs_code || "Unassigned WBS")}</div></td>
                <td><span class="badge badge-${row.status === "changed" ? "medium" : row.status === "new" ? "submitted" : row.status === "removed" ? "rejected" : "planning"} no-dot">${esc(plabel(row.status))}</span></td>
                <td class="num">${esc(shortDate(row.baseline_start))}<div class="sub-cell">${esc(shortDate(row.baseline_finish))}</div></td>
                <td class="num">${esc(shortDate(row.current_start))}<div class="sub-cell">${esc(shortDate(row.current_finish))}</div></td>
                <td class="num">${deltaText(row.start_variance_days, { invert: true })}</td>
                <td class="num">${deltaText(row.finish_variance_days, { invert: true })}</td>
                <td class="num">${deltaText(row.duration_variance_days, { invert: true })}</td>
                <td class="num">${deltaText(row.cost_variance, { suffix: "", invert: true })}</td>
                <td class="small">${row.baseline_critical ? `<span class="badge badge-critical no-dot">Base</span>` : ""}${row.current_critical ? ` <span class="badge badge-critical no-dot">Now</span>` : ""}${
                  !row.baseline_critical && !row.current_critical ? `<span class="muted">—</span>` : ""
                }</td>
              </tr>`
            )
            .join(""),
          "pl-compare-table"
        )
      : planEmpty("No matching rows", "Change the comparison filter or search term.", "", "layers");

    return `<section class="card mt-2 pl-compare-card">
      <div class="card-head">
        <div class="grow">
          <h2>${icon("layers")} Baseline comparison — ${esc(compare.name)}</h2>
          <div class="sub">Baseline snapshot versus the current calculated programme.</div>
        </div>
        <div class="actions">
          <button type="button" class="btn btn-sm btn-secondary" data-compare-close>${icon("close")} Close</button>
        </div>
      </div>
      <div class="card-body">
        <div class="kpi-grid pl-kpi-grid">
          ${kpi({ label: "Finish variance", value: deltaText(summary.project_finish_variance_days, { invert: true }), sub: `Baseline ${esc(shortDate(summary.baseline_project_finish))} → current ${esc(shortDate(summary.current_project_finish))}`, iconName: "calendar", tone: "amber", small: true })}
          ${kpi({ label: "Start variance", value: deltaText(summary.project_start_variance_days, { invert: true }), sub: "Working days versus baseline", iconName: "progress", tone: "blue", small: true })}
          ${kpi({ label: "Changed activities", value: number(summary.changed_count), sub: `${number(summary.added_count)} added · ${number(summary.removed_count)} removed`, iconName: "activity", tone: "purple" })}
          ${kpi({ label: "Budget variance", value: esc(money(summary.total_budget_variance, currencyOf(ctx), true)), sub: "Current cost loading versus baseline", iconName: "cost", tone: Number(summary.total_budget_variance || 0) > 0 ? "red" : "green", small: true })}
        </div>
        <div class="filters pl-filters mt-2">
          <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search activity…" data-compare-search value="${esc(compareSearch)}" /></div>
          <div class="pl-segmented">
            <button type="button" class="${compareFilter === "changed" ? "active" : ""}" data-compare-filter="changed">Changed only</button>
            <button type="button" class="${compareFilter === "all" ? "active" : ""}" data-compare-filter="all">All rows</button>
            <button type="button" class="${compareFilter === "critical" ? "active" : ""}" data-compare-filter="critical">Critical</button>
          </div>
          <span class="pl-chip">${esc(number(rows.length))} rows${rows.length > 500 ? " · showing first 500" : ""}</span>
        </div>
        ${body}
      </div>
    </section>`;
  }

  function draw() {
    const items = data.items || [];
    const approved = items.filter((row) => row.status === "approved");
    const primary = items.find((row) => row.id === data.primary_baseline_id) || null;
    container.innerHTML = `${readOnlyBanner("Your role can view baselines but cannot create, approve or delete them.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("baseline")} Baselines &amp; snapshots</h2>
          <p class="pl-view-sub">Freeze the programme, compare current dates against the contract, and protect approved snapshots.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-baseline-refresh>${icon("refresh")} Refresh</button>
          ${canPlanBaseline() ? `<button type="button" class="btn btn-sm btn-primary" data-baseline-new>${icon("plus")} New baseline</button>` : ""}
        </div>
      </div>
      <div class="info-banner pl-lock-banner">${icon("shield")}<span><strong>Approved baselines are immutable.</strong> Once approved, the snapshot cannot be edited, re-approved or deleted without owner/admin authorisation. Deleting an approved baseline is audited. Create a new baseline to capture a revised programme.</span></div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Baselines", value: number(items.length), sub: `${number(approved.length)} approved · ${items.filter((row) => row.status === "draft").length === 1 ? "1 draft" : `${number(items.filter((row) => row.status === "draft").length)} drafts`}`, iconName: "baseline", tone: "blue" })}
        ${kpi({ label: "Primary baseline", value: primary ? esc(primary.name) : "Not set", sub: primary ? `${esc(number(primary.activity_count))} activities · ${esc(shortDate(primary.project_finish))}` : "Approve and promote a baseline to drive EVM", iconName: "shield", tone: primary ? "green" : "amber", small: true })}
        ${kpi({ label: "Primary budget", value: primary ? esc(money(primary.total_budget, currencyOf(ctx), true)) : "—", sub: "Captured baseline cost", iconName: "cost", tone: "teal", small: true })}
        ${kpi({ label: "Data date", value: esc(shortDate(ctx.settings?.data_date)), sub: `Programme revision ${esc(ctx.settings?.schedule_revision ?? 0)}`, iconName: "calendar", tone: "purple", small: true })}
      </div>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Baseline register</h2><div class="sub">Draft → approved → primary. Rejected baselines can be revised and resubmitted.</div></div></div>
        ${
          items.length
            ? scrollTable(
                [
                  "<th>Baseline</th>",
                  "<th>Status</th>",
                  '<th class="num">Data date</th>',
                  '<th class="num">Start / finish</th>',
                  '<th class="num">Activities</th>',
                  '<th class="num">Budget</th>',
                  '<th class="num">Created</th>',
                  '<th class="actions"></th>',
                ],
                baselineRows(),
                "pl-baseline-table"
              )
            : `<div class="card-body">${planEmpty(
                "No baselines yet",
                "Approve the current programme as a baseline to measure progress, cost and delay against a frozen plan.",
                canPlanBaseline() ? `<button type="button" class="btn btn-primary" data-baseline-new>${icon("plus")} Create baseline</button>` : "",
                "baseline"
              )}</div>`
        }
      </section>
      ${comparePanel()}`;

    container.querySelector("[data-baseline-new]")?.addEventListener("click", openCreate);
    container.querySelector("[data-baseline-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelectorAll("[data-baseline-compare]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselineCompare);
        if (row) toggleCompare(row);
      })
    );
    container.querySelectorAll("[data-baseline-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselineEdit);
        if (row) openEdit(row);
      })
    );
    container.querySelectorAll("[data-baseline-approve]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselineApprove);
        if (row) approve(row);
      })
    );
    container.querySelectorAll("[data-baseline-reject]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselineReject);
        if (row) reject(row);
      })
    );
    container.querySelectorAll("[data-baseline-primary]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselinePrimary);
        if (row) setPrimary(row);
      })
    );
    container.querySelectorAll("[data-baseline-delete]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = findRow(button.dataset.baselineDelete);
        if (row) remove(row);
      })
    );
    container.querySelector("[data-compare-close]")?.addEventListener("click", () => {
      compare = null;
      draw();
    });
    container.querySelectorAll("[data-compare-filter]").forEach((button) =>
      button.addEventListener("click", () => {
        compareFilter = button.dataset.compareFilter;
        draw();
      })
    );
    container.querySelector("[data-compare-search]")?.addEventListener("input", (event) => {
      compareSearch = event.target.value.trim();
      draw();
      const input = container.querySelector("[data-compare-search]");
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    });
  }

  draw();
}

/* ========================================================================== */
/* Progress updates                                                           */
/* ========================================================================== */
function activityOptionMarkup(activities, selectedId) {
  return activities
    .map(
      (act) =>
        `<option value="${esc(act.id)}" ${act.id === selectedId ? "selected" : ""}>${esc(act.code)} — ${esc(act.name)}</option>`
    )
    .join("");
}

export async function renderProgress(container, ctx) {
  let updates = { items: [], total: 0 };
  let lookahead = { weeks: 2, from_date: null, to_date: null, rows: [] };
  let lookaheadWeeks = 2;
  let search = "";
  let statusFilter = "";
  let rowSeq = 0;

  async function load() {
    const [list, la] = await Promise.all([
      planApi.progressUpdates(ctx.pid),
      planApi.lookahead(ctx.pid, lookaheadWeeks),
    ]);
    updates = list;
    lookahead = la;
  }
  await load();

  const activities = () =>
    (ctx.activities || [])
      .filter((act) => act.status !== "completed")
      .slice()
      .sort((a, b) => String(a.code).localeCompare(String(b.code)));

  function entryRow(entry = {}) {
    rowSeq += 1;
    return `<tr data-entry-row data-row-seq="${rowSeq}">
      <td><select class="select" data-entry-activity>
        <option value="">Select activity…</option>
        ${activityOptionMarkup(activities(), entry.activity_id || "")}
      </select></td>
      <td><input class="input" type="number" min="0" max="100" step="1" value="${esc(entry.percent_complete ?? "")}" data-entry-pct /></td>
      <td><input class="input" type="date" value="${esc(entry.actual_start || "")}" data-entry-start /></td>
      <td><input class="input" type="date" value="${esc(entry.actual_finish || "")}" data-entry-finish /></td>
      <td><input class="input" type="number" min="0" step="1" value="${esc(entry.remaining_duration ?? "")}" data-entry-remaining /></td>
      <td><input class="input" type="text" maxlength="1000" value="${esc(entry.notes || "")}" data-entry-notes placeholder="Optional note" /></td>
      <td><button type="button" class="icon-btn" data-entry-remove title="Remove line">${icon("trash")}</button></td>
    </tr>`;
  }

  function collectEntries(scope) {
    const rows = [...scope.querySelectorAll("[data-entry-row]")];
    const entries = [];
    const seen = new Set();
    for (const row of rows) {
      const activityId = row.querySelector("[data-entry-activity]").value;
      if (!activityId) continue;
      if (seen.has(activityId)) throw new Error("Each activity can appear only once in a progress update");
      seen.add(activityId);
      const pctValue = row.querySelector("[data-entry-pct]").value;
      const percent = pctValue === "" ? 0 : Number(pctValue);
      if (Number.isNaN(percent) || percent < 0 || percent > 100) throw new Error("Percent complete must be between 0 and 100");
      const remainingValue = row.querySelector("[data-entry-remaining]").value;
      const actualStart = row.querySelector("[data-entry-start]").value;
      const actualFinish = row.querySelector("[data-entry-finish]").value;
      if (actualStart && actualFinish && actualFinish < actualStart) {
        throw new Error("Actual finish cannot be earlier than actual start");
      }
      entries.push({
        activity_id: activityId,
        percent_complete: percent,
        actual_start: actualStart || null,
        actual_finish: actualFinish || null,
        remaining_duration: remainingValue === "" ? null : Number(remainingValue),
        notes: row.querySelector("[data-entry-notes]").value.trim(),
      });
    }
    if (!entries.length) throw new Error("Add at least one activity progress entry");
    return entries;
  }

  async function openBuilder(existing = null) {
    let detail = null;
    if (existing) {
      try {
        detail = await planApi.progressUpdate(existing.id);
      } catch (error) {
        toastError(error);
        return;
      }
    }
    const periodType = detail?.period_type || "weekly";
    const periodDate = detail?.period_date || ctx.settings?.data_date || isoToday();
    const entries = detail?.entries?.length ? detail.entries : [{}];

    const modal = openModal({
      title: existing ? `Edit progress update — ${detail.period_date}` : "New progress update",
      subtitle:
        "Record physical progress for the period. Approved updates apply actuals to the live programme and recalculate the schedule.",
      size: "extra-wide",
      body: `<div class="pl-progress-builder">
        <div class="form-grid">
          <div class="field">
            <label>Period type</label>
            <select class="select" data-builder-type>
              ${["daily", "weekly", "monthly"].map((value) => `<option value="${value}" ${periodType === value ? "selected" : ""}>${esc(plabel(value))}</option>`).join("")}
            </select>
          </div>
          <div class="field">
            <label>Period date</label>
            <input class="input" type="date" value="${esc(periodDate)}" data-builder-date />
          </div>
          <div class="field span-2">
            <label>Title</label>
            <input class="input" type="text" maxlength="200" value="${esc(detail?.title || "")}" data-builder-title placeholder="e.g. Week 12 progress" />
          </div>
          <div class="field span-2">
            <label>Notes</label>
            <textarea class="textarea" rows="2" data-builder-notes placeholder="Site conditions, blockers, narrative…">${esc(detail?.notes || "")}</textarea>
          </div>
        </div>
        <div class="pl-entry-head">
          <div>
            <strong>Activity progress entries</strong>
            <div class="small muted">Percent complete, actual dates and remaining duration per activity.</div>
          </div>
          <button type="button" class="btn btn-sm btn-secondary" data-add-entry>${icon("plus")} Add line</button>
        </div>
        <div class="table-wrap"><table class="table pl-entry-table">
          <thead><tr><th style="min-width:240px">Activity</th><th class="num">% complete</th><th>Actual start</th><th>Actual finish</th><th class="num">Remaining (d)</th><th>Notes</th><th></th></tr></thead>
          <tbody data-entries-body>${entries.map((entry) => entryRow(entry)).join("")}</tbody>
        </table></div>
        <div class="modal-error hidden" data-builder-error></div>
      </div>`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Cancel</button>
        <button type="button" class="btn btn-primary" data-save-progress>${existing ? "Save changes" : "Create draft"}</button>`,
      onMount: (api) => {
        const body = api.wrapper.querySelector("[data-entries-body]");
        const errorBox = api.wrapper.querySelector("[data-builder-error]");
        api.wrapper.querySelector("[data-add-entry]").addEventListener("click", () => {
          body.insertAdjacentHTML("beforeend", entryRow({}));
        });
        body.addEventListener("click", (event) => {
          const remove = event.target.closest("[data-entry-remove]");
          if (!remove) return;
          if (body.querySelectorAll("[data-entry-row]").length <= 1) {
            toast("Keep at least one activity line", "error");
            return;
          }
          remove.closest("[data-entry-row]").remove();
        });
        const save = api.wrapper.querySelector("[data-save-progress]");
        save.addEventListener("click", async () => {
          errorBox.classList.add("hidden");
          const periodDateValue = api.wrapper.querySelector("[data-builder-date]").value;
          if (!periodDateValue) {
            errorBox.textContent = "Choose the period date";
            errorBox.classList.remove("hidden");
            return;
          }
          let payload;
          try {
            payload = {
              period_type: api.wrapper.querySelector("[data-builder-type]").value,
              period_date: periodDateValue,
              title: api.wrapper.querySelector("[data-builder-title]").value.trim(),
              notes: api.wrapper.querySelector("[data-builder-notes]").value.trim(),
              entries: collectEntries(body),
            };
          } catch (error) {
            errorBox.textContent = error.message;
            errorBox.classList.remove("hidden");
            return;
          }
          save.disabled = true;
          const original = save.textContent;
          save.textContent = "Saving…";
          try {
            if (existing) await planApi.updateProgressUpdate(existing.id, payload);
            else await planApi.createProgressUpdate(ctx.pid, payload);
            toast(existing ? "Progress update saved" : "Progress update created as a draft");
            api.close();
            await load();
            draw();
          } catch (error) {
            errorBox.textContent = error.message || "Could not save progress update";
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

  async function openDetail(row) {
    let detail;
    try {
      detail = await planApi.progressUpdate(row.id);
    } catch (error) {
      toastError(error);
      return;
    }
    const entries = detail.entries || [];
    openModal({
      title: `Progress update — ${detail.period_date}`,
      subtitle: `${plabel(detail.period_type)} · ${detail.title || "Untitled update"}`,
      size: "wide",
      body: `<div class="row wrap" style="gap:6px">${pbadge(detail.status)}<span class="pl-chip">${icon("activity")} ${esc(number(entries.length))} entries</span>${
        detail.submitted_at ? `<span class="pl-chip">${icon("upload")} Submitted ${esc(fmtDateTime(detail.submitted_at))}</span>` : ""
      }${detail.reviewed_at ? `<span class="pl-chip">${icon("check")} Reviewed ${esc(fmtDateTime(detail.reviewed_at))}</span>` : ""}</div>
      ${detail.notes ? `<p class="pl-detail-note">${esc(detail.notes)}</p>` : ""}
      ${detail.review_comment ? `<div class="info-banner">${icon("info")}<span><strong>Review comment:</strong> ${esc(detail.review_comment)}</span></div>` : ""}
      ${
        entries.length
          ? `<div class="table-wrap mt-2"><table class="table">
              <thead><tr><th>Activity</th><th class="num">Proposed %</th><th class="num">Current %</th><th class="num">Actual start</th><th class="num">Actual finish</th><th class="num">Remaining</th><th>Notes</th></tr></thead>
              <tbody>${entries
                .map(
                  (entry) => `<tr>
                    <td><span class="mono">${esc(entry.activity_code || "")}</span><div class="sub-cell">${esc(entry.activity_name || "")}</div></td>
                    <td class="num"><strong>${esc(pct(entry.percent_complete, 0))}</strong></td>
                    <td class="num">${esc(pct(entry.current_percent_complete || 0, 0))}</td>
                    <td class="num">${esc(shortDate(entry.actual_start))}</td>
                    <td class="num">${esc(shortDate(entry.actual_finish))}</td>
                    <td class="num">${entry.remaining_duration === null || entry.remaining_duration === undefined ? "—" : `${esc(number(entry.remaining_duration))}d`}</td>
                    <td class="small muted">${esc(entry.notes || "—")}</td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
          : planEmpty("No entries", "This update has no activity progress entries yet.", "", "progress")
      }`,
      footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>`,
    });
  }

  async function submitUpdate(row) {
    const ok = await confirmDialog({
      title: "Submit progress update?",
      message: `The ${plabel(row.period_type)} update dated ${row.period_date} will be locked for review. Approved progress updates recalculate the live programme.`,
      confirmLabel: "Submit for review",
    });
    if (!ok) return;
    try {
      await planApi.submitProgressUpdate(row.id);
      toast("Progress update submitted for approval");
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  async function approveUpdate(row) {
    const ok = await confirmDialog({
      title: "Approve progress update?",
      message: "Approving applies these actuals to the live programme and recalculates the schedule. This cannot be undone.",
      confirmLabel: "Approve and apply",
    });
    if (!ok) return;
    try {
      const result = await planApi.approveProgressUpdate(row.id);
      const schedule = result?.schedule || {};
      toast(
        `Progress approved · finish ${mediumDate(schedule.project_finish)} · ${number(schedule.critical_count)} critical`
      );
      await ctx.reload();
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function rejectUpdate(row) {
    formModal({
      title: "Reject progress update",
      subtitle: "The update returns to draft so it can be corrected and resubmitted.",
      fields: [{ name: "comment", label: "Reason for rejection", type: "textarea", rows: 3, span: 2, required: true }],
      values: { comment: "" },
      submitLabel: "Reject update",
      onSubmit: async (raw) => {
        const comment = (raw.comment || "").trim();
        if (!comment) throw new Error("A rejection reason is required");
        await planApi.rejectProgressUpdate(row.id, comment);
        toast("Progress update rejected and returned to draft");
        await load();
        draw();
        return true;
      },
    });
  }

  async function deleteUpdate(row) {
    const ok = await confirmDialog({
      title: "Delete progress update?",
      message: `The ${plabel(row.period_type)} update dated ${row.period_date} will be removed.`,
      confirmLabel: "Delete update",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteProgressUpdate(row.id);
      toast("Progress update deleted");
      await load();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function filteredUpdates() {
    return (updates.items || []).filter((row) => {
      if (statusFilter && row.status !== statusFilter) return false;
      if (search) {
        const term = search.toLowerCase();
        if (!`${row.title || ""} ${row.notes || ""} ${row.period_date}`.toLowerCase().includes(term)) return false;
      }
      return true;
    });
  }

  function draw() {
    const rows = filteredUpdates();
    const items = updates.items || [];
    const pending = items.filter((row) => row.status === "submitted").length;
    const approved = items.filter((row) => row.status === "approved").length;
    const latest = items[0] || null;
    const laRows = (lookahead.rows || []).slice(0, 60);

    container.innerHTML = `${readOnlyBanner("Your role can view progress but cannot record or approve updates.")}
      <div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("progress")} Progress monitoring</h2>
          <p class="pl-view-sub">Daily, weekly or monthly progress updates with review, approval and a rolling lookahead.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-progress-refresh>${icon("refresh")} Refresh</button>
          ${canPlanProgress() ? `<button type="button" class="btn btn-sm btn-primary" data-progress-new>${icon("plus")} New progress update</button>` : ""}
        </div>
      </div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Updates", value: number(items.length), sub: `${number(approved)} approved · ${number(pending)} awaiting review`, iconName: "progress", tone: "blue" })}
        ${kpi({ label: "Latest update", value: latest ? esc(shortDate(latest.period_date)) : "—", sub: latest ? `${esc(plabel(latest.period_type))} · ${esc(plabel(latest.status))}` : "No updates recorded", iconName: "calendar", tone: "teal", small: true })}
        ${kpi({ label: "Lookahead", value: `${esc(lookaheadWeeks)} weeks`, sub: `${esc(number((lookahead.rows || []).length))} activities in window`, iconName: "clock", tone: "amber" })}
        ${kpi({ label: "Data date", value: esc(shortDate(ctx.settings?.data_date)), sub: `Finish ${esc(shortDate(ctx.overview?.metrics?.project_finish))}`, iconName: "activity", tone: "purple", small: true })}
      </div>
      <div class="grid grid-sidebar mt-2">
        <section class="card">
          <div class="card-head"><div><h2>Progress updates</h2><div class="sub">Draft → submitted → approved / rejected.</div></div></div>
          <div class="card-body">
            <div class="filters pl-filters">
              <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search updates…" data-progress-search value="${esc(search)}" /></div>
              <select class="select" data-progress-status>
                <option value="">All statuses</option>
                ${["draft", "submitted", "approved", "rejected"].map((value) => `<option value="${value}" ${statusFilter === value ? "selected" : ""}>${esc(plabel(value))}</option>`).join("")}
              </select>
            </div>
            ${
              rows.length
                ? scrollTable(
                    ["<th>Period</th>", "<th>Update</th>", "<th>Status</th>", '<th class="num">Entries</th>', "<th>Review</th>", '<th class="actions"></th>'],
                    rows
                      .map(
                        (row) => `<tr>
                          <td><span class="mono">${esc(shortDate(row.period_date))}</span><div class="sub-cell">${esc(plabel(row.period_type))}</div></td>
                          <td><div class="title-cell">${esc(row.title || "Untitled update")}</div><div class="sub-cell">${esc(row.notes ? row.notes.slice(0, 90) : "No notes")}</div></td>
                          <td>${pbadge(row.status)}</td>
                          <td class="num">${esc(number(row.entry_count))}</td>
                          <td class="small muted">${row.reviewed_at ? esc(fmtDateTime(row.reviewed_at)) : row.submitted_at ? `Submitted ${esc(fmtDateTime(row.submitted_at))}` : "—"}${
                            row.review_comment ? `<div class="sub-cell pl-reject-reason">${esc(row.review_comment)}</div>` : ""
                          }</td>
                          <td class="actions">
                            <button type="button" class="icon-btn" data-progress-view="${esc(row.id)}" title="View details">${icon("eye")}</button>
                            ${
                              ["draft", "rejected"].includes(row.status) && canPlanProgress()
                                ? `<button type="button" class="icon-btn" data-progress-edit="${esc(row.id)}" title="Edit update">${icon("edit")}</button>
                                   <button type="button" class="icon-btn" data-progress-submit="${esc(row.id)}" title="Submit for review">${icon("upload")}</button>
                                   <button type="button" class="icon-btn" data-progress-delete="${esc(row.id)}" title="Delete update">${icon("trash")}</button>`
                                : ""
                            }
                            ${
                              row.status === "submitted" && canPlanApprove()
                                ? `<button type="button" class="icon-btn" data-progress-approve="${esc(row.id)}" title="Approve and apply">${icon("check")}</button>
                                   <button type="button" class="icon-btn" data-progress-reject="${esc(row.id)}" title="Reject update">${icon("close")}</button>`
                                : ""
                            }
                          </td>
                        </tr>`
                      )
                      .join("")
                  )
                : `<div class="mt-2">${planEmpty(
                    "No progress updates",
                    "Create a weekly progress update to record actual starts, finishes and percent complete.",
                    canPlanProgress() ? `<button type="button" class="btn btn-primary" data-progress-new>${icon("plus")} New progress update</button>` : "",
                    "progress"
                  )}</div>`
            }
          </div>
        </section>
        <div class="stack">
          <section class="card">
            <div class="card-head">
              <div><h2>${esc(lookaheadWeeks)}-week lookahead</h2><div class="sub">${esc(mediumDate(lookahead.from_date))} – ${esc(mediumDate(lookahead.to_date))}</div></div>
              <div class="actions pl-segmented">
                <button type="button" class="${lookaheadWeeks === 2 ? "active" : ""}" data-lookahead="2">2 wk</button>
                <button type="button" class="${lookaheadWeeks === 4 ? "active" : ""}" data-lookahead="4">4 wk</button>
              </div>
            </div>
            <div class="card-body">
              ${
                laRows.length
                  ? `<div class="pl-lookahead-list">${laRows
                      .map(
                        (row) => `<div class="pl-lookahead-row">
                          <div class="pl-date-chip">${esc(shortDate(row.early_start))}</div>
                          <div class="grow">
                            <div class="title-cell"><span class="mono">${esc(row.code)}</span> ${esc(row.name)}</div>
                            <div class="sub-cell">${esc(shortDate(row.early_start))} → ${esc(shortDate(row.early_finish))} · ${esc(number(row.duration_days))}d · ${esc(pct(row.percent_complete, 0))}${
                              (row.resources || []).length
                                ? ` · ${row.resources
                                    .slice(0, 2)
                                    .map((res) => `${esc(res.resource_name)} ${esc(res.units_per_day)}${esc(res.unit || "")}/d`)
                                    .join(" · ")}`
                                : ""
                            }</div>
                          </div>
                          ${row.is_critical ? `<span class="badge badge-critical no-dot">Critical</span>` : floatCell(row.total_float)}
                        </div>`
                      )
                      .join("")}</div>
                      ${(lookahead.rows || []).length > laRows.length ? `<div class="small muted mt-1">Showing first ${laRows.length} of ${number(lookahead.rows.length)} activities.</div>` : ""}`
                  : planEmpty("Nothing scheduled", "No remaining activities fall inside the lookahead window.", "", "clock")
              }
            </div>
          </section>
          ${card(
            "How progress is applied",
            `<ul class="pl-bullets">
              <li>Only <strong>approved</strong> updates change actual dates, percent complete and remaining duration on the live programme.</li>
              <li>Submitting locks an update for review; rejecting returns it to draft with a comment.</li>
              <li>Approving a progress update recalculates the schedule and increments the schedule revision.</li>
            </ul>`,
            { iconName: "info" }
          )}
        </div>
      </div>`;

    container.querySelector("[data-progress-new]")?.addEventListener("click", () => openBuilder(null));
    container.querySelector("[data-progress-refresh]")?.addEventListener("click", async () => {
      await ctx.reload();
      await load();
      draw();
    });
    container.querySelector("[data-progress-search]")?.addEventListener("input", (event) => {
      search = event.target.value.trim();
      draw();
      const input = container.querySelector("[data-progress-search]");
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    });
    container.querySelector("[data-progress-status]")?.addEventListener("change", (event) => {
      statusFilter = event.target.value;
      draw();
    });
    container.querySelectorAll("[data-lookahead]").forEach((button) =>
      button.addEventListener("click", async () => {
        lookaheadWeeks = Number(button.dataset.lookahead);
        lookahead = await planApi.lookahead(ctx.pid, lookaheadWeeks);
        draw();
      })
    );
    const find = (id) => items.find((row) => row.id === id);
    container.querySelectorAll("[data-progress-view]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressView);
        if (row) openDetail(row);
      })
    );
    container.querySelectorAll("[data-progress-edit]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressEdit);
        if (row) openBuilder(row);
      })
    );
    container.querySelectorAll("[data-progress-submit]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressSubmit);
        if (row) submitUpdate(row);
      })
    );
    container.querySelectorAll("[data-progress-delete]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressDelete);
        if (row) deleteUpdate(row);
      })
    );
    container.querySelectorAll("[data-progress-approve]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressApprove);
        if (row) approveUpdate(row);
      })
    );
    container.querySelectorAll("[data-progress-reject]").forEach((button) =>
      button.addEventListener("click", () => {
        const row = find(button.dataset.progressReject);
        if (row) rejectUpdate(row);
      })
    );
  }

  draw();
}

/* ========================================================================== */
/* Resources, histogram and levelling                                         */
/* ========================================================================== */
const RESOURCE_TYPES = [
  { value: "labour", label: "Labour" },
  { value: "equipment", label: "Equipment" },
  { value: "material", label: "Material" },
];

const TYPE_COLORS = {
  labour: "#2c6bed",
  equipment: "#d98b0a",
  material: "#0e8b84",
};

export async function renderResources(container, ctx) {
  let section = "resources";
  let resources = { items: [], total: 0 };
  let assignments = { items: [], total: 0 };
  let histogram = null;
  let granularity = "week";
  let assignmentSearch = "";
  let busy = false;

  async function loadLists() {
    const [res, asg] = await Promise.all([planApi.resources(ctx.pid), planApi.assignments(ctx.pid)]);
    resources = res;
    assignments = asg;
  }
  async function loadHistogram() {
    histogram = await planApi.histogram(ctx.pid, { granularity });
  }
  await loadLists();
  await loadHistogram();

  const resourceName = (id) => (resources.items || []).find((row) => row.id === id)?.name || "—";
  const calendarName = (id) => (ctx.calendars || []).find((cal) => cal.id === id)?.name || "Project default";

  function openResourceForm(row = null) {
    const editing = Boolean(row?.id);
    formModal({
      title: editing ? `Edit resource ${row.code}` : "New resource",
      subtitle: "Labour, equipment or material resource used by assignments and cost loading.",
      fields: [
        { name: "code", label: "Code", required: true, max: 40 },
        { name: "name", label: "Name", required: true, max: 200 },
        { name: "resource_type", label: "Type", type: "select", options: RESOURCE_TYPES },
        { name: "unit", label: "Unit", max: 24, default: "hours", placeholder: "hours, days, m³, tonnes…" },
        { name: "standard_rate", label: "Standard rate", type: "number", min: 0, step: "0.01" },
        { name: "max_units_per_day", label: "Max units per day", type: "number", min: 0.01, step: "0.01" },
        {
          name: "calendar_id",
          label: "Calendar",
          type: "select",
          options: [{ value: "", label: "Project default" }, ...(ctx.calendars || []).map((cal) => ({ value: cal.id, label: cal.name }))],
        },
        { name: "is_active", label: "Active resource", type: "checkbox", default: true },
        { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
      ],
      values: {
        code: row?.code || "",
        name: row?.name || "",
        resource_type: row?.resource_type || "labour",
        unit: row?.unit || "hours",
        standard_rate: row?.standard_rate ?? 0,
        max_units_per_day: row?.max_units_per_day ?? 8,
        calendar_id: row?.calendar_id || "",
        is_active: row ? Boolean(row.is_active) : true,
        notes: row?.notes || "",
      },
      submitLabel: editing ? "Save resource" : "Create resource",
      onSubmit: async (raw) => {
        const payload = {
          code: (raw.code || "").trim(),
          name: (raw.name || "").trim(),
          resource_type: raw.resource_type,
          unit: (raw.unit || "hours").trim(),
          standard_rate: raw.standard_rate === null ? 0 : Number(raw.standard_rate),
          max_units_per_day: raw.max_units_per_day === null ? 8 : Number(raw.max_units_per_day),
          calendar_id: raw.calendar_id || null,
          notes: raw.notes || "",
          is_active: Boolean(raw.is_active),
        };
        if (!payload.code || !payload.name) throw new Error("Code and name are required");
        if (!(payload.max_units_per_day > 0)) throw new Error("Max units per day must be greater than zero");
        if (editing) await planApi.updateResource(row.id, payload);
        else await planApi.createResource(ctx.pid, payload);
        toast(editing ? "Resource updated" : "Resource created");
        await loadLists();
        await loadHistogram();
        draw();
        return true;
      },
    });
  }

  async function removeResource(row) {
    const ok = await confirmDialog({
      title: "Delete resource?",
      message: `“${row.code} — ${row.name}” and its ${row.assignment_count || 0} assignments will be removed. Activity cost loading is recalculated.`,
      confirmLabel: "Delete resource",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteResource(row.id);
      toast("Resource deleted");
      await ctx.reload();
      await loadLists();
      await loadHistogram();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function openAssignmentForm(row = null) {
    const editing = Boolean(row?.id);
    if (!(resources.items || []).length) {
      toast("Create a resource first", "error");
      return;
    }
    const activityOptions = (ctx.activities || [])
      .slice()
      .sort((a, b) => String(a.code).localeCompare(String(b.code)))
      .map((act) => ({ value: act.id, label: `${act.code} — ${act.name}` }));
    formModal({
      title: editing ? "Edit resource assignment" : "New resource assignment",
      subtitle: editing ? `${row.activity_code} — ${row.activity_name}` : "Assign a resource to an activity.",
      fields: editing
        ? [
            { name: "units_per_day", label: "Units per day", type: "number", min: 0.01, step: "0.01", required: true },
            { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
          ]
        : [
            { name: "activity_id", label: "Activity", type: "select", options: activityOptions, required: true, span: 2 },
            { name: "resource_id", label: "Resource", type: "select", options: (resources.items || []).map((res) => ({ value: res.id, label: `${res.code} — ${res.name} (${plabel(res.resource_type)})` })), required: true },
            { name: "units_per_day", label: "Units per day", type: "number", min: 0.01, step: "0.01", required: true },
            { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
          ],
      values: {
        activity_id: row?.activity_id || "",
        resource_id: row?.resource_id || "",
        units_per_day: row?.units_per_day ?? 1,
        notes: row?.notes || "",
      },
      submitLabel: editing ? "Save assignment" : "Create assignment",
      onSubmit: async (raw) => {
        const units = Number(raw.units_per_day);
        if (!(units > 0)) throw new Error("Units per day must be greater than zero");
        if (editing) {
          await planApi.updateAssignment(row.id, { units_per_day: units, notes: raw.notes || "" });
        } else {
          if (!raw.activity_id || !raw.resource_id) throw new Error("Choose an activity and resource");
          await planApi.createAssignment(ctx.pid, {
            activity_id: raw.activity_id,
            resource_id: raw.resource_id,
            units_per_day: units,
            notes: raw.notes || "",
          });
        }
        toast(editing ? "Assignment updated" : "Assignment created");
        await ctx.reload();
        await loadLists();
        await loadHistogram();
        draw();
        return true;
      },
    });
  }

  async function removeAssignment(row) {
    const ok = await confirmDialog({
      title: "Delete assignment?",
      message: `${row.activity_code} — ${row.resource_name} (${row.units_per_day}/day) will be removed.`,
      confirmLabel: "Delete assignment",
      danger: true,
    });
    if (!ok) return;
    try {
      await planApi.deleteAssignment(row.id);
      toast("Assignment deleted");
      await ctx.reload();
      await loadLists();
      await loadHistogram();
      draw();
    } catch (error) {
      toastError(error);
    }
  }

  function histogramSvg() {
    const periods = histogram?.periods || [];
    if (!periods.length) return planEmpty("No demand to chart", "Assign resources to scheduled activities to build a histogram.", "", "resources");
    const visible = periods.slice(0, 400);
    const chartW = Math.max(680, visible.length * 16);
    const chartH = 230;
    const padL = 46;
    const padB = 34;
    const padT = 12;
    const innerW = chartW - padL - 8;
    const innerH = chartH - padT - padB;
    const maxTotal = Math.max(
      1,
      ...visible.map((period) => RESOURCE_TYPES.reduce((sum, type) => sum + Number(period.totals?.[type.value] || 0), 0))
    );
    const step = innerW / Math.max(1, visible.length);
    const barW = Math.max(2, Math.min(12, step - 2));
    const bars = [];
    const labels = [];
    const labelEvery = Math.ceil(visible.length / 10);
    visible.forEach((period, index) => {
      let y = padT + innerH;
      for (const type of RESOURCE_TYPES) {
        const value = Number(period.totals?.[type.value] || 0);
        if (!value) continue;
        const height = (value / maxTotal) * innerH;
        y -= height;
        bars.push(
          `<rect x="${(padL + index * step + (step - barW) / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(0, height).toFixed(1)}" fill="${TYPE_COLORS[type.value]}" rx="1"><title>${esc(period.label)} · ${esc(type.label)}: ${esc(number(value, 2))}</title></rect>`
        );
      }
      if (index % labelEvery === 0) {
        const label = String(period.label || "").slice(5, 10);
        labels.push(`<text x="${(padL + index * step + step / 2).toFixed(1)}" y="${chartH - 12}" text-anchor="middle" class="gantt-axis-label">${esc(label)}</text>`);
      }
      if (period.overallocated?.length) {
        bars.push(`<circle cx="${(padL + index * step + step / 2).toFixed(1)}" cy="${padT + 4}" r="2.5" fill="#c53d3d"><title>Overallocation on ${esc(period.label)}</title></circle>`);
      }
    });
    const gridLines = [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
      const y = padT + innerH - innerH * fraction;
      return `<line x1="${padL}" y1="${y}" x2="${chartW - 8}" y2="${y}" stroke="#e9eff4"/><text x="${padL - 6}" y="${y + 3}" text-anchor="end" class="gantt-axis-label">${esc(number(maxTotal * fraction, 0))}</text>`;
    });
    return `<div class="pl-scroll-x"><svg class="pl-histogram" width="${chartW}" height="${chartH}" viewBox="0 0 ${chartW} ${chartH}" role="img" aria-label="Resource histogram">
      ${gridLines.join("")}${bars.join("")}${labels.join("")}
    </svg></div>
    <div class="gantt-legend mt-1">
      ${RESOURCE_TYPES.map((type) => `<span><i class="swatch" style="background:${TYPE_COLORS[type.value]}"></i>${esc(type.label)}</span>`).join("")}
      <span><i class="swatch" style="background:#c53d3d;border-radius:50%"></i>Overallocation</span>
    </div>
    ${periods.length > 400 ? `<div class="small muted mt-1">Showing the first 400 of ${number(periods.length)} periods. Switch to weekly or monthly granularity for a compact view.</div>` : ""}`;
  }

  async function previewLevelling() {
    if (busy) return;
    busy = true;
    try {
      const preview = await planApi.levellingPreview(ctx.pid);
      const adjustments = preview.adjustments || [];
      const before = preview.before || {};
      const after = preview.after || {};
      const modal = openModal({
        title: "Resource levelling preview",
        subtitle: "Delays lower-priority activities within their float to resolve overallocations. Nothing is applied until you confirm.",
        size: "wide",
        body: `<div class="info-banner">${icon("info")}<span>${esc(preview.message || "Preview only — the live programme is unchanged.")}</span></div>
          <div class="pl-levelling-compare mt-2">
            <div class="pl-levelling-col">
              <div class="pl-levelling-head">Before</div>
              <dl class="detail-list">
                <div class="detail-row"><dt>Project finish</dt><dd>${esc(shortDate(before.project_finish))}</dd></div>
                <div class="detail-row"><dt>Critical activities</dt><dd>${esc(number(before.critical_count))}</dd></div>
                <div class="detail-row"><dt>Negative float</dt><dd>${esc(number(before.negative_float_count))}</dd></div>
                <div class="detail-row"><dt>Overallocations</dt><dd>${esc(number(before.overallocation_count))}</dd></div>
              </dl>
            </div>
            <div class="pl-levelling-col">
              <div class="pl-levelling-head">After levelling</div>
              <dl class="detail-list">
                <div class="detail-row"><dt>Project finish</dt><dd>${esc(shortDate(after.project_finish))}</dd></div>
                <div class="detail-row"><dt>Critical activities</dt><dd>${esc(number(after.critical_count))}</dd></div>
                <div class="detail-row"><dt>Negative float</dt><dd>${esc(number(after.negative_float_count))}</dd></div>
                <div class="detail-row"><dt>Overallocations</dt><dd>${esc(number(after.overallocation_count))}</dd></div>
              </dl>
            </div>
          </div>
          ${
            adjustments.length
              ? `<div class="table-wrap mt-2"><table class="table">
                  <thead><tr><th>Activity</th><th>Resource</th><th class="num">Original start</th><th class="num">New start</th><th class="num">Delay</th><th class="num">New finish</th></tr></thead>
                  <tbody>${adjustments
                    .slice(0, 200)
                    .map(
                      (adj) => `<tr>
                        <td><span class="mono">${esc(adj.code)}</span><div class="sub-cell">${esc(adj.name)}</div></td>
                        <td>${esc(adj.resource_name || "—")}</td>
                        <td class="num">${esc(shortDate(adj.original_start || adj.from_start))}</td>
                        <td class="num">${esc(shortDate(adj.to_start))}</td>
                        <td class="num">${deltaText(adj.delay_days, { invert: true })}</td>
                        <td class="num">${esc(shortDate(adj.new_finish))}</td>
                      </tr>`
                    )
                    .join("")}</tbody>
                </table></div>
                ${adjustments.length > 200 ? `<div class="small muted mt-1">Showing first 200 of ${number(adjustments.length)} adjustments.</div>` : ""}`
              : `<div class="mt-2">${
                  (before.overallocation_count || 0) === 0
                    ? planEmpty("No overallocations found", "Resource demand is already within capacity for every period. Preview again after adding assignments or reducing capacity.", "", "check")
                    : planEmpty("No feasible levelling moves", `The heuristic could not resolve ${number(before.overallocation_count)} overallocated period(s) within activity float. Consider adding capacity, extending the deadline, or adjusting logic.`, "", "check")
                }</div>`
          }`,
        footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close preview</button>
          ${
            adjustments.length && canPlanResources()
              ? `<button type="button" class="btn btn-primary" data-apply-levelling>${icon("resources")} Apply levelling</button>`
              : ""
          }`,
        onMount: (api) => {
          api.wrapper.querySelector("[data-apply-levelling]")?.addEventListener("click", async () => {
            const ok = await confirmDialog({
              title: "Apply resource levelling?",
              message: `${number(adjustments.length)} start-no-earlier-than constraints will be written to the programme and the schedule recalculated.`,
              confirmLabel: "Apply levelling",
            });
            if (!ok) return;
            try {
              const result = await planApi.levellingApply(ctx.pid);
              api.close();
              toast(`Levelling applied · ${number(result.applied_count)} constraints · finish ${mediumDate(result.project_finish)}`);
              await ctx.reload();
              await loadLists();
              await loadHistogram();
              draw();
            } catch (error) {
              toastError(error);
            }
          });
        },
      });
      return modal;
    } catch (error) {
      toastError(error);
    } finally {
      busy = false;
    }
  }

  function drawResourcesSection() {
    const items = resources.items || [];
    return `<div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("resources")} Resources</h2>
          <p class="pl-view-sub">Labour, equipment and material resources with capacities and standard rates.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-resource-refresh>${icon("refresh")} Refresh</button>
          ${canPlanResources() ? `<button type="button" class="btn btn-sm btn-primary" data-resource-new>${icon("plus")} New resource</button>` : ""}
        </div>
      </div>
      ${
        items.length
          ? `<section class="card">${scrollTable(
              [
                "<th>Resource</th>",
                "<th>Type</th>",
                '<th class="num">Unit</th>',
                '<th class="num">Rate</th>',
                '<th class="num">Max / day</th>',
                "<th>Calendar</th>",
                '<th class="num">Assignments</th>',
                "<th>Active</th>",
                '<th class="actions"></th>',
              ],
              items
                .map(
                  (row) => `<tr>
                    <td><span class="mono">${esc(row.code)}</span><div class="title-cell">${esc(row.name)}</div>${row.notes ? `<div class="sub-cell">${esc(row.notes)}</div>` : ""}</td>
                    <td><span class="badge no-dot" style="background:${TYPE_COLORS[row.resource_type]}1a;color:${TYPE_COLORS[row.resource_type]}">${esc(plabel(row.resource_type))}</span></td>
                    <td class="num">${esc(row.unit)}</td>
                    <td class="num">${esc(money(row.standard_rate, currencyOf(ctx)))}</td>
                    <td class="num">${esc(number(row.max_units_per_day, 2))}</td>
                    <td>${esc(calendarName(row.calendar_id))}</td>
                    <td class="num">${esc(number(row.assignment_count))}</td>
                    <td>${row.is_active ? `<span class="badge badge-approved no-dot">Active</span>` : `<span class="badge badge-draft no-dot">Inactive</span>`}</td>
                    <td class="actions">${
                      canPlanResources()
                        ? `<button type="button" class="icon-btn" data-resource-edit="${esc(row.id)}" title="Edit resource">${icon("edit")}</button>
                           <button type="button" class="icon-btn" data-resource-delete="${esc(row.id)}" title="Delete resource">${icon("trash")}</button>`
                        : ""
                    }</td>
                  </tr>`
                )
                .join("")
            )}</section>`
          : `<section class="card"><div class="card-body">${planEmpty(
              "No resources yet",
              "Create labour, equipment or material resources, then assign them to activities to build histograms and cost loading.",
              canPlanResources() ? `<button type="button" class="btn btn-primary" data-resource-new>${icon("plus")} New resource</button>` : "",
              "resources"
            )}</div></section>`
      }`;
  }

  function drawAssignmentsSection() {
    const items = (assignments.items || []).filter((row) => {
      if (!assignmentSearch) return true;
      const term = assignmentSearch.toLowerCase();
      return `${row.activity_code} ${row.activity_name} ${row.resource_code} ${row.resource_name}`.toLowerCase().includes(term);
    });
    return `<div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("link")} Resource assignments</h2>
          <p class="pl-view-sub">Units per day, total units and planned cost by activity.</p>
        </div>
        <div class="row wrap">
          <button type="button" class="btn btn-sm btn-secondary" data-assignment-refresh>${icon("refresh")} Refresh</button>
          ${canPlanResources() ? `<button type="button" class="btn btn-sm btn-primary" data-assignment-new>${icon("plus")} New assignment</button>` : ""}
        </div>
      </div>
      <div class="filters pl-filters">
        <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Search activity or resource…" data-assignment-search value="${esc(assignmentSearch)}" /></div>
        <span class="pl-chip">${esc(number((assignments.items || []).length))} assignments</span>
      </div>
      ${
        items.length
          ? `<section class="card">${scrollTable(
              [
                "<th>Activity</th>",
                "<th>Resource</th>",
                '<th class="num">Units / day</th>',
                '<th class="num">Total units</th>',
                '<th class="num">Planned cost</th>',
                '<th class="num">Scheduled</th>',
                "<th>Notes</th>",
                '<th class="actions"></th>',
              ],
              items
                .map(
                  (row) => `<tr>
                    <td><span class="mono">${esc(row.activity_code)}</span><div class="sub-cell">${esc(row.activity_name)}</div></td>
                    <td><span class="mono">${esc(row.resource_code)}</span><div class="sub-cell">${esc(row.resource_name)} · ${esc(plabel(row.resource_type))}</div></td>
                    <td class="num">${esc(number(row.units_per_day, 2))} ${esc(row.unit)}</td>
                    <td class="num">${esc(number(row.total_units, 2))}</td>
                    <td class="num">${esc(money(row.planned_cost, currencyOf(ctx), true))}</td>
                    <td class="num">${esc(shortDate(row.activity_start))}<div class="sub-cell">${esc(shortDate(row.activity_finish))}</div></td>
                    <td class="small muted">${esc(row.notes || "—")}</td>
                    <td class="actions">${
                      canPlanResources()
                        ? `<button type="button" class="icon-btn" data-assignment-edit="${esc(row.id)}" title="Edit assignment">${icon("edit")}</button>
                           <button type="button" class="icon-btn" data-assignment-delete="${esc(row.id)}" title="Delete assignment">${icon("trash")}</button>`
                        : ""
                    }</td>
                  </tr>`
                )
                .join("")
            )}</section>`
          : `<section class="card"><div class="card-body">${planEmpty(
              "No assignments",
              "Assign resources to activities so BuildPilot can build demand histograms, detect overallocations and level the programme.",
              canPlanResources() ? `<button type="button" class="btn btn-primary" data-assignment-new>${icon("plus")} New assignment</button>` : "",
              "resources"
            )}</div></section>`
      }`;
  }

  function drawHistogramSection() {
    const summary = histogram?.summary || {};
    const overallocations = histogram?.overallocations || [];
    return `<div class="pl-view-head">
        <div>
          <h2 class="pl-view-title">${icon("resources")} Histogram &amp; levelling</h2>
          <p class="pl-view-sub">Resource demand over time, capacity breaches and heuristic levelling.</p>
        </div>
        <div class="row wrap">
          <div class="pl-segmented">
            ${["day", "week", "month"].map((value) => `<button type="button" class="${granularity === value ? "active" : ""}" data-granularity="${value}">${esc(plabel(value))}</button>`).join("")}
          </div>
          <button type="button" class="btn btn-sm btn-secondary" data-histogram-refresh>${icon("refresh")} Refresh</button>
          ${canPlanResources() ? `<button type="button" class="btn btn-sm btn-primary" data-levelling-preview>${icon("resources")} Preview levelling</button>` : ""}
        </div>
      </div>
      <div class="kpi-grid pl-kpi-grid">
        ${kpi({ label: "Resources", value: number(summary.resource_count), sub: `${number(summary.assignment_count)} assignments`, iconName: "resources", tone: "blue" })}
        ${kpi({ label: "Overallocations", value: number(summary.overallocation_count), sub: `${number((summary.overallocated_resources || []).length)} resources affected`, iconName: "alert", tone: summary.overallocation_count ? "red" : "green" })}
        ${kpi({ label: "Periods", value: number(summary.period_count), sub: `${esc(plabel(granularity))} buckets · ${esc(shortDate(summary.from_date))} → ${esc(shortDate(summary.to_date))}`, iconName: "calendar", tone: "teal", small: true })}
        ${kpi({ label: "Programme finish", value: esc(shortDate(ctx.overview?.metrics?.project_finish)), sub: "After current constraints", iconName: "progress", tone: "amber", small: true })}
      </div>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Demand histogram</h2><div class="sub">Stacked demand by resource type; red markers flag capacity breaches.</div></div></div>
        <div class="card-body">${histogramSvg()}</div>
      </section>
      <section class="card mt-2">
        <div class="card-head"><div><h2>Overallocations</h2><div class="sub">Demand above the resource's maximum units per day.</div></div></div>
        ${
          overallocations.length
            ? scrollTable(
                ["<th>Resource</th>", "<th>Type</th>", "<th>Period</th>", '<th class="num">Demand</th>', '<th class="num">Available</th>', '<th class="num">Over by</th>'],
                overallocations
                  .slice(0, 100)
                  .map(
                    (row) => `<tr>
                      <td><span class="mono">${esc(row.resource_code)}</span><div class="sub-cell">${esc(row.resource_name)}</div></td>
                      <td>${esc(plabel(row.resource_type))}</td>
                      <td class="num">${esc(row.period)}</td>
                      <td class="num">${esc(number(row.demand, 2))}</td>
                      <td class="num">${esc(number(row.available, 2))}</td>
                      <td class="num"><span class="pl-float negative">${esc(number(row.over_by, 2))}</span></td>
                    </tr>`
                  )
                  .join("")
              ) + (overallocations.length > 100 ? `<div class="card-body small muted">Showing first 100 of ${number(overallocations.length)} overallocations.</div>` : "")
            : `<div class="card-body">${planEmpty("No overallocations", "Demand is within capacity for every resource in the selected granularity.", "", "check")}</div>`
        }
      </section>`;
  }

  function draw() {
    container.innerHTML = `${readOnlyBanner("Your role can view resources but cannot create or level them.")}
      <div class="pl-subtabs" role="tablist">
        ${[
          ["resources", "Resources", "resources"],
          ["assignments", "Assignments", "link"],
          ["histogram", "Histogram & levelling", "gantt"],
        ]
          .map(
            ([key, label, iconName]) =>
              `<button type="button" class="pl-subtab ${section === key ? "active" : ""}" data-resource-section="${key}">${icon(iconName)} ${esc(label)}</button>`
          )
          .join("")}
      </div>
      <div class="pl-resource-body">${
        section === "resources" ? drawResourcesSection() : section === "assignments" ? drawAssignmentsSection() : drawHistogramSection()
      }</div>`;

    container.querySelectorAll("[data-resource-section]").forEach((button) =>
      button.addEventListener("click", () => {
        section = button.dataset.resourceSection;
        draw();
      })
    );

    if (section === "resources") {
      const items = resources.items || [];
      const find = (id) => items.find((row) => row.id === id);
      container.querySelector("[data-resource-new]")?.addEventListener("click", () => openResourceForm(null));
      container.querySelector("[data-resource-refresh]")?.addEventListener("click", async () => {
        await ctx.reload();
        await loadLists();
        await loadHistogram();
        draw();
      });
      container.querySelectorAll("[data-resource-edit]").forEach((button) =>
        button.addEventListener("click", () => {
          const row = find(button.dataset.resourceEdit);
          if (row) openResourceForm(row);
        })
      );
      container.querySelectorAll("[data-resource-delete]").forEach((button) =>
        button.addEventListener("click", () => {
          const row = find(button.dataset.resourceDelete);
          if (row) removeResource(row);
        })
      );
    }

    if (section === "assignments") {
      const items = assignments.items || [];
      const find = (id) => items.find((row) => row.id === id);
      container.querySelector("[data-assignment-new]")?.addEventListener("click", () => openAssignmentForm(null));
      container.querySelector("[data-assignment-refresh]")?.addEventListener("click", async () => {
        await ctx.reload();
        await loadLists();
        await loadHistogram();
        draw();
      });
      container.querySelector("[data-assignment-search]")?.addEventListener("input", (event) => {
        assignmentSearch = event.target.value.trim();
        draw();
        const input = container.querySelector("[data-assignment-search]");
        if (input) {
          input.focus();
          input.setSelectionRange(input.value.length, input.value.length);
        }
      });
      container.querySelectorAll("[data-assignment-edit]").forEach((button) =>
        button.addEventListener("click", () => {
          const row = find(button.dataset.assignmentEdit);
          if (row) openAssignmentForm(row);
        })
      );
      container.querySelectorAll("[data-assignment-delete]").forEach((button) =>
        button.addEventListener("click", () => {
          const row = find(button.dataset.assignmentDelete);
          if (row) removeAssignment(row);
        })
      );
    }

    if (section === "histogram") {
      container.querySelectorAll("[data-granularity]").forEach((button) =>
        button.addEventListener("click", async () => {
          granularity = button.dataset.granularity;
          histogram = await planApi.histogram(ctx.pid, { granularity });
          draw();
        })
      );
      container.querySelector("[data-histogram-refresh]")?.addEventListener("click", async () => {
        await ctx.reload();
        await loadLists();
        await loadHistogram();
        draw();
      });
      container.querySelector("[data-levelling-preview]")?.addEventListener("click", previewLevelling);
    }
  }

  draw();
}
