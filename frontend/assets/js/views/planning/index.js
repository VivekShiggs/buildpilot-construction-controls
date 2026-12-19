import { apiGet, spinner, toast, icon, esc, planApi, planningTabMeta, PLANNING_TABS, storedPlanningProject, rememberPlanningProject, openSettingsModal, openCalendarsModal, canPlanWrite, toastError, mediumDate, shortDate } from "./shared.js";
import { rerender } from "../../runtime.js";
import { renderDashboard, renderWbs, renderActivities, renderRelationships, renderCriticalPath } from "./core.js";
import { renderGantt } from "./gantt.js";
import { renderBaselines, renderProgress, renderResources } from "./delivery.js";
import { renderCostLoading, renderEvm, renderDelayAnalysis, renderScenarios, renderReports } from "./commercial.js";

const VIEWS = {
  dashboard: renderDashboard,
  wbs: renderWbs,
  activities: renderActivities,
  gantt: renderGantt,
  relationships: renderRelationships,
  "critical-path": renderCriticalPath,
  baselines: renderBaselines,
  progress: renderProgress,
  resources: renderResources,
  "cost-loading": renderCostLoading,
  evm: renderEvm,
  "delay-analysis": renderDelayAnalysis,
  scenarios: renderScenarios,
  reports: renderReports,
};

function emptyProjects(container) {
  container.innerHTML = `<div class="planning-shell">
    <div class="pl-head">
      <div class="pl-head-copy">
        <div class="eyebrow">Planning &amp; Scheduling</div>
        <h1 class="page-title">Planning workspace</h1>
        <p class="page-sub">Create a project to start building a programme, Gantt chart and earned-value baseline.</p>
      </div>
    </div>
    <div class="card"><div class="card-body">
      <div class="empty">
        <div class="empty-icon">${icon("projects")}</div>
        <h3>No projects yet</h3>
        <p>Planning schedules belong to a project. Create your first project, then return here to define WBS, activities and logic.</p>
        <a class="btn btn-primary" href="#/projects">Go to projects</a>
      </div>
    </div></div>
  </div>`;
}

export async function render(container, params = {}) {
  const initialTab = planningTabMeta(params.tab).key;
  container.innerHTML = `<div class="planning-shell"><div class="pl-loading">${spinner("Loading planning workspace…")}</div></div>`;

  const projectsRes = await apiGet("/projects?page_size=200");
  const projects = projectsRes.items || [];
  if (!projects.length) {
    emptyProjects(container);
    return () => {};
  }

  let pid = storedPlanningProject();
  if (!projects.some((p) => p.id === pid)) pid = projects[0].id;
  rememberPlanningProject(pid);

  const [overview, gantt] = await Promise.all([planApi.overview(pid), planApi.gantt(pid)]);
  if (!container.isConnected) return () => {};

  let tabToken = 0;
  let tabCleanup = null;
  let closed = false;
  const controller = new AbortController();
  const { signal } = controller;

  const ctx = {
    pid,
    tab: initialTab,
    projects,
    project: overview.project || gantt.project || projects.find((p) => p.id === pid),
    overview,
    gantt,
    settings: gantt.settings || overview.settings || {},
    calendars: gantt.calendars || [],
    wbsItems: Array.isArray(overview.wbs) ? overview.wbs : overview.wbs?.items || [],
    activities: gantt.activities || [],
    relationships: gantt.relationships || [],
    reload,
    renderTab: () => renderCurrentTab(),
    switchTab,
    refreshHeader: renderMeta,
  };

  async function reload() {
    const [ov, gt] = await Promise.all([planApi.overview(ctx.pid), planApi.gantt(ctx.pid)]);
    ctx.overview = ov;
    ctx.gantt = gt;
    ctx.project = ov.project || gt.project || ctx.project;
    ctx.settings = gt.settings || ov.settings || {};
    ctx.calendars = gt.calendars || [];
    ctx.wbsItems = Array.isArray(ov.wbs) ? ov.wbs : ov.wbs?.items || [];
    ctx.activities = gt.activities || [];
    ctx.relationships = gt.relationships || [];
    if (!closed) renderMeta();
  }

  function buildMetaChips() {
    const settings = ctx.settings || {};
    const metrics = ctx.overview?.metrics || {};
    const warnings = ctx.overview?.latest_run?.warnings || ctx.gantt?.warnings || [];
    const baseline = ctx.overview?.primary_baseline;
    return `
      <span class="pl-chip">${icon("refresh")} Rev ${esc(metrics.schedule_revision ?? settings.schedule_revision ?? 0)}</span>
      <span class="pl-chip">${icon("calendar")} Data date ${esc(shortDate(settings.data_date))}</span>
      <span class="pl-chip">${icon("activity")} ${esc(metrics.activity_count ?? ctx.activities.length)} activities</span>
      <span class="pl-chip ${(metrics.critical_count || 0) > 0 ? "danger" : ""}">${icon("critical")} ${esc(metrics.critical_count ?? 0)} critical</span>
      <span class="pl-chip">${icon("progress")} Finish ${esc(mediumDate(metrics.project_finish || ctx.gantt?.latest_run?.project_finish))}</span>
      ${
        settings.must_finish_date
          ? `<span class="pl-chip">${icon("shield")} Must finish ${esc(shortDate(settings.must_finish_date))}</span>`
          : ""
      }
      ${
        baseline
          ? `<span class="pl-chip">${icon("baseline")} Baseline: ${esc(baseline.name)}</span>`
          : `<span class="pl-chip muted-chip">No approved baseline</span>`
      }
      ${
        warnings.length
          ? `<span class="pl-chip warn-chip" title="${esc(warnings.length)} warnings">${icon("alert")} ${esc(warnings.length)} warning${warnings.length === 1 ? "" : "s"}</span>`
          : ""
      }`;
  }

  function renderMeta() {
    const el = container.querySelector("[data-pl-meta]");
    if (el) el.innerHTML = buildMetaChips();
  }

  function shellMarkup() {
    const meta = planningTabMeta(ctx.tab);
    const projectOptions = projects
      .map(
        (p) =>
          `<option value="${esc(p.id)}" ${p.id === ctx.pid ? "selected" : ""}>${esc(p.code)} — ${esc(p.name)}</option>`
      )
      .join("");
    return `<div class="planning-shell">
      <div class="pl-head">
        <div class="pl-head-copy">
          <div class="eyebrow">Planning &amp; Scheduling</div>
          <h1 class="page-title pl-head-title">${esc(meta.long)}</h1>
          <p class="page-sub">${esc(ctx.project?.name || "")}${ctx.project?.code ? ` · ${esc(ctx.project.code)}` : ""} · Primavera-style CPM scheduling, progress, resources, cost and delay analysis.</p>
        </div>
        <div class="pl-head-actions">
          <div class="pl-project-picker">
            <span class="pl-control-label">Project</span>
            <select class="select" data-project-select aria-label="Planning project">${projectOptions}</select>
          </div>
          <div class="pl-date-picker">
            <span class="pl-control-label">Data date</span>
            <input class="input" type="date" data-data-date value="${esc((ctx.settings || {}).data_date || "")}" aria-label="Data date" />
          </div>
          <div class="pl-head-buttons">
            <button type="button" class="btn btn-secondary btn-sm" data-open-calendars>${icon("calendar")} Calendars</button>
            <button type="button" class="btn btn-secondary btn-sm" data-open-settings>${icon("settings")} Settings</button>
            ${
              canPlanWrite()
                ? `<button type="button" class="btn btn-primary btn-sm" data-recalc>${icon("refresh")} Recalculate</button>`
                : ""
            }
          </div>
        </div>
      </div>
      <div class="pl-meta" data-pl-meta>${buildMetaChips()}</div>
      <div class="pl-tabs" role="tablist" aria-label="Planning views">
        ${PLANNING_TABS.map(
          (item) => `<button type="button" role="tab" class="pl-tab ${item.key === ctx.tab ? "active" : ""}" data-tab="${esc(item.key)}" aria-selected="${item.key === ctx.tab ? "true" : "false"}">
            ${icon(item.icon)}<span>${esc(item.label)}</span>
          </button>`
        ).join("")}
      </div>
      <div id="pl-tab-content" class="pl-tab-content"></div>
    </div>`;
  }

  function syncChrome() {
    const meta = planningTabMeta(ctx.tab);
    const titleEl = container.querySelector(".pl-head-title");
    if (titleEl) titleEl.textContent = meta.long;
    container.querySelectorAll(".pl-tab").forEach((button) => {
      const active = button.dataset.tab === ctx.tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
      if (active) button.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    document.querySelectorAll(".nav-group-collapsible .nav-link").forEach((link) => {
      link.classList.toggle("active", (link.getAttribute("href") || "") === `#/planning/${ctx.tab}`);
    });
    document.title = `${meta.long} · Planning · BuildPilot`;
  }

  async function renderCurrentTab() {
    if (closed) return;
    const token = ++tabToken;
    const host = container.querySelector("#pl-tab-content");
    if (!host) return;
    if (tabCleanup) {
      try {
        tabCleanup();
      } catch {
        /* ignore */
      }
      tabCleanup = null;
    }
    host.innerHTML = `<div class="pl-loading">${spinner("Loading ${esc(planningTabMeta(ctx.tab).long)}…")}</div>`;
    try {
      const result = await VIEWS[ctx.tab](host, ctx);
      if (token !== tabToken || closed) {
        if (typeof result === "function") {
          try {
            result();
          } catch {
            /* ignore */
          }
        }
        return;
      }
      tabCleanup = typeof result === "function" ? result : null;
    } catch (error) {
      if (error.status === 401) return;
      if (token !== tabToken) return;
      host.innerHTML = `<div class="card"><div class="card-body">
        <div class="empty">
          <div class="empty-icon" style="background:var(--red-soft);color:var(--red)">${icon("alert")}</div>
          <h3>Could not load this view</h3>
          <p>${esc(error.message || "Unexpected error")}</p>
          <button type="button" class="btn btn-primary" data-pl-retry>Try again</button>
        </div>
      </div></div>`;
      host.querySelector("[data-pl-retry]")?.addEventListener("click", () => renderCurrentTab());
    }
  }

  function switchTab(key) {
    const meta = planningTabMeta(key);
    if (!VIEWS[meta.key]) return;
    const changed = meta.key !== ctx.tab;
    ctx.tab = meta.key;
    syncChrome();
    if (changed) {
      try {
        history.replaceState(null, "", `#/planning/${meta.key}`);
      } catch {
        /* ignore */
      }
      renderCurrentTab();
      const host = container.querySelector("#pl-tab-content");
      if (host) host.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  container.innerHTML = shellMarkup();
  document.title = `${planningTabMeta(ctx.tab).long} · Planning · BuildPilot`;

  /* ---------------------------------------------------------------------- */
  /* Header actions                                                         */
  /* ---------------------------------------------------------------------- */
  container.querySelector("[data-project-select]")?.addEventListener(
    "change",
    (event) => {
      const next = event.target.value;
      if (!next || next === ctx.pid) return;
      rememberPlanningProject(next);
      rerender();
    },
    { signal }
  );

  const dateInput = container.querySelector("[data-data-date]");
  dateInput?.addEventListener(
    "change",
    async () => {
      const value = dateInput.value;
      if (!value) {
        dateInput.value = ctx.settings?.data_date || "";
        return;
      }
      if (value === ctx.settings?.data_date) return;
      dateInput.disabled = true;
      try {
        await planApi.updateSettings(ctx.pid, { data_date: value });
        toast(`Data date set to ${shortDate(value)} and programme recalculated`);
        await reload();
        renderCurrentTab();
      } catch (error) {
        toastError(error);
        dateInput.value = ctx.settings?.data_date || "";
      } finally {
        dateInput.disabled = false;
      }
    },
    { signal }
  );

  container.querySelector("[data-open-calendars]")?.addEventListener(
    "click",
    () => openCalendarsModal(ctx),
    { signal }
  );
  container.querySelector("[data-open-settings]")?.addEventListener(
    "click",
    () => openSettingsModal(ctx),
    { signal }
  );

  const recalcButton = container.querySelector("[data-recalc]");
  recalcButton?.addEventListener(
    "click",
    async () => {
      if (recalcButton.disabled) return;
      const original = recalcButton.innerHTML;
      recalcButton.disabled = true;
      recalcButton.innerHTML = `${icon("refresh")} Recalculating…`;
      try {
        const result = await planApi.recalc(ctx.pid);
        toast(
          `Schedule recalculated · finish ${mediumDate(result.project_finish)} · ${result.critical_count} critical · rev ${result.settings?.schedule_revision ?? ""}`
        );
        await reload();
        renderCurrentTab();
      } catch (error) {
        toastError(error);
      } finally {
        recalcButton.disabled = false;
        recalcButton.innerHTML = original;
      }
    },
    { signal }
  );

  container.querySelectorAll(".pl-tab").forEach((button) =>
    button.addEventListener("click", () => switchTab(button.dataset.tab), { signal })
  );

  await renderCurrentTab();
  syncChrome();

  return () => {
    closed = true;
    tabToken += 1;
    controller.abort();
    if (tabCleanup) {
      try {
        tabCleanup();
      } catch {
        /* ignore */
      }
      tabCleanup = null;
    }
  };
}
