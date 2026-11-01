import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, pct, todayISO, truncate } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, spinner, toast } from "../ui.js";
import { loadProjects, pageHead, projectOptions } from "./shared.js";
import { openLinkedDocuments } from "./documents.js";
import { progressRing } from "../charts.js";

const WEATHER = ["Sunny", "Partly cloudy", "Overcast", "Rain", "Storm", "Windy", "Hot", "Cold"];

/* -------------------------------------------------------------------------- */
/* Create / edit                                                              */
/* -------------------------------------------------------------------------- */
export async function openSiteReportModal(report = null, { onDone = null, projectId = "" } = {}) {
  const projects = await loadProjects();
  if (!projects.length) {
    toast("Create a project before filing a site report", "error");
    return;
  }

  formModal({
    title: report ? "Edit site report" : "New site report",
    subtitle: report ? `${report.project_name} · ${fmtDate(report.report_date)}` : "Record today's progress from the field.",
    fields: [
      ...(report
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
      { name: "report_date", label: "Report date", type: "date", required: true, default: todayISO() },
      { name: "weather", label: "Weather", type: "select", options: WEATHER.map((value) => ({ value, label: value })) },
      { name: "workforce_count", label: "Workforce on site", type: "number", min: 0, step: "1", default: 0 },
      {
        name: "progress_percent",
        label: "Overall progress %",
        type: "number",
        min: 0,
        max: 100,
        step: "0.5",
        default: report?.progress_percent ?? 0,
        hint: "The latest report updates the project progress automatically.",
      },
      { name: "work_completed", label: "Work completed", type: "textarea", rows: 3, span: 2 },
      { name: "materials", label: "Materials delivered / used", type: "textarea", rows: 2, span: 2 },
      { name: "issues", label: "Issues, delays or safety notes", type: "textarea", rows: 2, span: 2 },
    ],
    values: report
      ? {
          report_date: report.report_date,
          weather: report.weather || WEATHER[0],
          workforce_count: report.workforce_count,
          progress_percent: report.progress_percent,
          work_completed: report.work_completed || "",
          materials: report.materials || "",
          issues: report.issues || "",
        }
      : {
          project_id: projectId || projects[0].id,
          report_date: todayISO(),
          weather: WEATHER[0],
          workforce_count: 0,
          progress_percent: 0,
          work_completed: "",
          materials: "",
          issues: "",
        },
    submitLabel: report ? "Save report" : "File report",
    onSubmit: async (values) => {
      const payload = {
        report_date: values.report_date,
        weather: values.weather || "",
        workforce_count: Number(values.workforce_count || 0),
        progress_percent: Number(values.progress_percent || 0),
        work_completed: values.work_completed || "",
        materials: values.materials || "",
        issues: values.issues || "",
      };
      if (report) {
        await apiPatch(`/site-reports/${report.id}`, payload);
        toast("Site report updated");
      } else {
        await apiPost("/site-reports", { ...payload, project_id: values.project_id });
        toast("Site report filed");
      }
      onDone?.();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Card                                                                       */
/* -------------------------------------------------------------------------- */
export function siteReportCard(report, { showActions = true, compact = false } = {}) {
  const author = report.author_name || "Site team";
  return `<article class="card" style="margin-bottom:12px">
    <div class="card-body" style="padding:16px 18px">
      <div class="row-between wrap" style="align-items:flex-start;gap:12px">
        <div class="row" style="align-items:flex-start;gap:11px;min-width:0">
          <span class="kpi-icon teal" style="width:34px;height:34px">${icon("site")}</span>
          <div style="min-width:0">
            <div class="strong">${esc(fmtDate(report.report_date))} · ${esc(report.project_name || "Project")}</div>
            <div class="small muted" style="margin-top:2px">
              ${esc(author)}${report.weather ? ` · ${esc(report.weather)}` : ""}${
                !compact && report.workforce_count ? ` · ${report.workforce_count} on site` : ""
              }
            </div>
          </div>
        </div>
        <div class="row" style="gap:10px">
          ${progressRing(report.progress_percent)}
          ${
            showActions
              ? `<div class="row" style="gap:2px">
                  <button class="btn btn-sm btn-ghost" data-report-photos="${esc(report.id)}" title="Photos">${icon("eye")}${
                    report.photo_count ? `<span class="count-badge">${report.photo_count}</span>` : ""
                  }</button>
                  ${
                    can("site_reports.write")
                      ? `<button class="btn btn-sm btn-ghost" data-report-edit="${esc(report.id)}" title="Edit report">${icon("edit")}</button>
                         <button class="btn btn-sm btn-ghost" data-report-delete="${esc(report.id)}" title="Delete report">${icon("trash")}</button>`
                      : ""
                  }
                </div>`
              : ""
          }
        </div>
      </div>
      ${
        report.work_completed
          ? `<p style="font-size:12.5px;line-height:1.65;color:var(--ink-soft);margin:12px 0 0">${esc(
              compact ? truncate(report.work_completed, 260) : report.work_completed
            )}</p>`
          : ""
      }
      ${
        report.materials
          ? `<div class="small muted" style="margin-top:9px"><strong style="color:var(--ink-soft)">Materials:</strong> ${esc(
              compact ? truncate(report.materials, 180) : report.materials
            )}</div>`
          : ""
      }
      ${
        report.issues
          ? `<div class="info-banner warn" style="margin-top:10px;margin-bottom:0">${icon("alert")}<span>${esc(
              compact ? truncate(report.issues, 200) : report.issues
            )}</span></div>`
          : ""
      }
    </div>
  </article>`;
}

export function bindSiteReportActions(scope, reports, onChanged) {
  scope.querySelectorAll("[data-report-edit]").forEach((button) => {
    button.addEventListener("click", () => {
      const report = reports.find((row) => row.id === button.dataset.reportEdit);
      if (report) openSiteReportModal(report, { onDone: onChanged });
    });
  });
  scope.querySelectorAll("[data-report-delete]").forEach((button) => {
    button.addEventListener("click", async () => {
      const report = reports.find((row) => row.id === button.dataset.reportDelete);
      if (!report) return;
      const confirmed = await confirmDialog({
        title: "Delete this site report?",
        message: "The daily record will be permanently removed. Linked photos remain in Documents.",
        confirmLabel: "Delete report",
        danger: true,
      });
      if (!confirmed) return;
      try {
        await apiDelete(`/site-reports/${report.id}`);
        toast("Site report deleted");
        onChanged?.();
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  scope.querySelectorAll("[data-report-photos]").forEach((button) => {
    button.addEventListener("click", () => {
      const report = reports.find((row) => row.id === button.dataset.reportPhotos);
      if (!report) return;
      openLinkedDocuments({
        entityType: "site_report",
        entityId: report.id,
        projectId: report.project_id,
        title: `Site report photos · ${fmtDate(report.report_date)}`,
        onChanged,
      });
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const filters = { search: "", project_id: "" };
  let reports = [];
  let projects = [];
  let searchTimer = null;

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Delivery",
      title: "Site reports",
      sub: "Daily field records: progress, workforce, materials and issues.",
      actions: [
        can("site_reports.write")
          ? `<button class="btn btn-primary" data-report-new>${icon("plus")} New report</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="card" style="margin-bottom:18px">
      <div class="card-body tight">
        <div class="filters">
          <div class="search-box">${icon("search")}<input class="input" id="report-search" placeholder="Search work completed or issues…" aria-label="Search site reports" /></div>
          <select class="select" id="report-project" aria-label="Filter by project"><option value="">All projects</option></select>
          <span class="small muted" id="report-count"></span>
        </div>
      </div>
    </div>
    <div class="grid grid-sidebar">
      <div id="report-results">${spinner("Loading site reports…")}</div>
      <aside class="stack" id="report-side"></aside>
    </div>`;

  const results = container.querySelector("#report-results");
  const side = container.querySelector("#report-side");
  const projectFilter = container.querySelector("#report-project");
  const countLabel = container.querySelector("#report-count");

  projects = await loadProjects();
  projectFilter.innerHTML = projectOptions(projects, filters.project_id, "All projects");

  function paintSide() {
    const cutoff = new Date();
    cutoff.setDate(cutoff.getDate() - 7);
    const recent = reports.filter((report) => new Date(`${report.report_date}T12:00:00`) >= cutoff);
    const latest = reports[0];
    const avg = reports.length
      ? reports.reduce((sum, report) => sum + Number(report.progress_percent || 0), 0) / reports.length
      : 0;
    const totalWorkforce = recent.reduce((sum, report) => sum + Number(report.workforce_count || 0), 0);
    side.innerHTML = `
      <section class="card">
        <div class="card-head"><div><h2>Last 7 days</h2><div class="sub">Across the reports in view</div></div></div>
        <div class="card-body">
          <div class="viewer-stat-grid">
            <div class="viewer-stat"><div class="label">Reports</div><div class="value">${recent.length}</div></div>
            <div class="viewer-stat"><div class="label">Workforce</div><div class="value">${totalWorkforce}</div></div>
          </div>
          <div class="progress-block" style="margin-top:14px">
            <div class="progress-label"><span>Average reported progress</span><strong>${pct(avg, 1)}</strong></div>
            <div class="progress"><span style="width:${Math.max(0, Math.min(100, avg))}%"></span></div>
          </div>
          ${
            latest
              ? `<div class="small muted" style="margin-top:12px">Latest: ${esc(fmtDate(latest.report_date))} on ${esc(
                  latest.project_name || "project"
                )}.</div>`
              : ""
          }
        </div>
      </section>
      <section class="card">
        <div class="card-head"><div><h2>Filing a good report</h2></div></div>
        <div class="card-body">
          <div class="stack-sm small muted">
            <div class="row" style="align-items:flex-start;gap:8px">${icon("check")}<span>Record progress against the programme, not just activity.</span></div>
            <div class="row" style="align-items:flex-start;gap:8px">${icon("check")}<span>Note deliveries and materials so procurement can reconcile.</span></div>
            <div class="row" style="align-items:flex-start;gap:8px">${icon("check")}<span>Raise issues early and attach photos to the report.</span></div>
          </div>
          ${
            can("site_reports.write")
              ? `<button class="btn btn-secondary" style="margin-top:14px;width:100%" data-report-new>${icon("plus")} File today's report</button>`
              : ""
          }
        </div>
      </section>`;
    side.querySelectorAll("[data-report-new]").forEach((button) =>
      button.addEventListener("click", () => openSiteReportModal(null, { onDone: load }))
    );
  }

  function paint() {
    paintSide();
    if (!reports.length) {
      results.innerHTML = emptyState(
        "site",
        filters.search || filters.project_id ? "No matching reports" : "No site reports yet",
        filters.search || filters.project_id
          ? "Try a different search or clear the filters."
          : "Daily reports keep the project progress and field record up to date.",
        can("site_reports.write")
          ? `<button class="btn btn-primary" data-report-new>${icon("plus")} New report</button>`
          : ""
      );
      results.querySelectorAll("[data-report-new]").forEach((button) =>
        button.addEventListener("click", () => openSiteReportModal(null, { onDone: load }))
      );
      return;
    }
    results.innerHTML = reports.map((report) => siteReportCard(report)).join("");
    bindSiteReportActions(results, reports, load);
  }

  async function load() {
    results.innerHTML = spinner("Loading site reports…");
    const params = new URLSearchParams({ page_size: "200" });
    if (filters.search) params.set("search", filters.search);
    if (filters.project_id) params.set("project_id", filters.project_id);
    const data = await apiGet(`/site-reports?${params.toString()}`);
    reports = data.items || [];
    countLabel.textContent = `${data.total} report${data.total === 1 ? "" : "s"}`;
    paint();
  }

  container.querySelector("#report-search").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    const value = event.target.value.trim();
    searchTimer = setTimeout(() => {
      filters.search = value;
      load().catch((error) => toast(error.message, "error"));
    }, 260);
  });
  projectFilter.addEventListener("change", () => {
    filters.project_id = projectFilter.value;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelector("[data-report-new]")?.addEventListener("click", () =>
    openSiteReportModal(null, { onDone: load })
  );

  await load();
  return null;
}
