import { apiGet, apiPost, apiPatch, apiDelete } from "../api.js";
import { can, state } from "../store.js";
import {
  badge,
  esc,
  fmtDate,
  money,
  pct,
  statusLabel,
  daysUntil,
} from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, spinner, toast } from "../ui.js";
import { navigate } from "../runtime.js";
import { invalidateProjects, pageHead } from "./shared.js";

const STATUS_FILTERS = ["", "planning", "active", "on_hold", "completed", "cancelled"];

const projectFields = (values = {}) => [
  { name: "name", label: "Project name", required: true, span: 2, placeholder: "e.g. Riverside Residences" },
  { name: "code", label: "Project code", required: true, placeholder: "RIV-001" },
  {
    name: "status",
    label: "Status",
    type: "select",
    options: [
      { value: "planning", label: "Planning" },
      { value: "active", label: "Active" },
      { value: "on_hold", label: "On hold" },
      { value: "completed", label: "Completed" },
      { value: "cancelled", label: "Cancelled" },
    ],
  },
  { name: "client_name", label: "Client", placeholder: "Client or employer" },
  { name: "location", label: "Location", placeholder: "City, region" },
  { name: "contract_value", label: "Contract value", type: "number", min: 0, step: "0.01", default: 0 },
  { name: "progress", label: "Progress %", type: "number", min: 0, max: 100, step: "1", default: 0 },
  { name: "start_date", label: "Start date", type: "date" },
  { name: "end_date", label: "End date", type: "date" },
  { name: "description", label: "Description", type: "textarea", span: 2, rows: 3 },
];

function projectCard(project, currency) {
  const days = daysUntil(project.end_date);
  return `<article class="project-card" data-project="${esc(project.id)}" tabindex="0" role="button" aria-label="Open ${esc(project.name)}">
    <div class="project-card-top">
      <span class="project-code">${esc(project.code.slice(0, 7))}</span>
      <div class="grow">
        <h3>${esc(project.name)}</h3>
        <div class="client">${esc(project.client_name || "No client recorded")}${project.location ? ` · ${esc(project.location)}` : ""}</div>
      </div>
      ${badge(project.status)}
    </div>
    <div class="project-meta">
      <div class="meta-item"><div class="label">Contract value</div><div class="value">${esc(money(project.contract_value, currency, true))}</div></div>
      <div class="meta-item"><div class="label">Duration</div><div class="value">${project.start_date ? esc(fmtDate(project.start_date, "short")) : "—"} → ${project.end_date ? esc(fmtDate(project.end_date, "short")) : "—"}</div></div>
    </div>
    <div class="progress-block">
      <div class="progress-label"><span>Progress</span><strong>${pct(project.progress)}</strong></div>
      <div class="progress"><span style="width:${Math.max(0, Math.min(100, project.progress))}%"></span></div>
    </div>
    <div class="project-card-foot">
      <span>${project.end_date ? (days < 0 && project.status !== "completed" ? `<span class="trend-down">${Math.abs(days)} days past end date</span>` : `Ends ${esc(fmtDate(project.end_date, "short"))}`) : "No end date"}</span>
      <span class="row" style="gap:4px">Open ${icon("arrowRight")}</span>
    </div>
  </article>`;
}

export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const filterState = { search: "", status: "", page: 1 };

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Projects",
      title: "Project portfolio",
      sub: "Every build, its programme and commercial position.",
      actions: [
        `<button class="btn btn-secondary" data-export>${icon("download")} Export register</button>`,
        can("projects.write")
          ? `<button class="btn btn-primary" data-create>${icon("plus")} New project</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="card" style="margin-bottom:18px">
      <div class="card-body tight">
        <div class="filters">
          <div class="search-box">
            ${icon("search")}
            <input class="input" id="project-search" placeholder="Search name, code or client…" aria-label="Search projects" />
          </div>
          <select class="select" id="project-status" aria-label="Filter by status">
            ${STATUS_FILTERS.map(
              (value) => `<option value="${value}">${value ? statusLabel(value) : "All statuses"}</option>`
            ).join("")}
          </select>
          <span class="small muted" id="project-count"></span>
        </div>
      </div>
    </div>
    <div id="project-results">${spinner("Loading projects…")}</div>`;

  const results = container.querySelector("#project-results");
  const searchInput = container.querySelector("#project-search");
  const statusSelect = container.querySelector("#project-status");
  const countLabel = container.querySelector("#project-count");

  async function load() {
    results.innerHTML = spinner("Loading projects…");
    const params = new URLSearchParams({ page: String(filterState.page), page_size: "40" });
    if (filterState.search) params.set("search", filterState.search);
    if (filterState.status) params.set("status", filterState.status);
    const data = await apiGet(`/projects?${params.toString()}`);
    invalidateProjects();
    countLabel.textContent = `${data.total} project${data.total === 1 ? "" : "s"}`;
    if (!data.items.length) {
      results.innerHTML = emptyState(
        "projects",
        filterState.search || filterState.status ? "No matching projects" : "No projects yet",
        filterState.search || filterState.status
          ? "Try a different search term or clear the filters."
          : "Create your first project to start tracking programme, cost and delivery.",
        can("projects.write")
          ? `<button class="btn btn-primary" data-create>${icon("plus")} New project</button>`
          : ""
      );
      bindCreate(results);
      return;
    }
    results.innerHTML = `<div class="project-grid">${data.items
      .map((project) => projectCard(project, currency))
      .join("")}</div>`;
    results.querySelectorAll("[data-project]").forEach((card) => {
      const open = () => navigate(`projects/${card.dataset.project}`);
      card.addEventListener("click", open);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      });
    });
  }

  let searchTimer;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      filterState.search = searchInput.value.trim();
      filterState.page = 1;
      load().catch((error) => toast(error.message, "error"));
    }, 260);
  });
  statusSelect.addEventListener("change", () => {
    filterState.status = statusSelect.value;
    filterState.page = 1;
    load().catch((error) => toast(error.message, "error"));
  });

  function bindCreate(root) {
    root.querySelectorAll("[data-create]").forEach((button) => {
      button.addEventListener("click", openCreate);
    });
  }

  async function openCreate() {
    if (!can("projects.write")) {
      toast("Your role cannot create projects", "error");
      return;
    }
    formModal({
      title: "New project",
      subtitle: "Set up the project shell. You can refine details later.",
      fields: projectFields(),
      submitLabel: "Create project",
      onSubmit: async (values) => {
        const payload = {
          ...values,
          code: String(values.code || "").trim().toUpperCase(),
          contract_value: Number(values.contract_value || 0),
          progress: Number(values.progress || 0),
          start_date: values.start_date || null,
          end_date: values.end_date || null,
        };
        const project = await apiPost("/projects", payload);
        invalidateProjects();
        toast(`${project.name} created`);
        await load();
        navigate(`projects/${project.id}`);
      },
    });
  }

  container.querySelector("[data-create]")?.addEventListener("click", openCreate);
  container.querySelector("[data-export]")?.addEventListener("click", () => navigate("reports"));

  await load();

  if (window.location.hash.includes("new=1") && can("projects.write")) {
    history.replaceState(null, "", "#/projects");
    openCreate();
  }
  return null;
}

/* -------------------------------------------------------------------------- */
/* Shared project edit helpers (used by project detail)                       */
/* -------------------------------------------------------------------------- */
export function openEditProject(project, onSaved) {
  formModal({
    title: "Edit project",
    subtitle: project.code,
    fields: projectFields(project),
    values: {
      name: project.name,
      code: project.code,
      status: project.status,
      client_name: project.client_name,
      location: project.location,
      contract_value: project.contract_value,
      progress: project.progress,
      start_date: project.start_date,
      end_date: project.end_date,
      description: project.description,
    },
    submitLabel: "Save changes",
    onSubmit: async (values) => {
      const payload = {
        ...values,
        code: String(values.code || "").trim().toUpperCase(),
        contract_value: Number(values.contract_value || 0),
        progress: Number(values.progress || 0),
        start_date: values.start_date || null,
        end_date: values.end_date || null,
      };
      const updated = await apiPatch(`/projects/${project.id}`, payload);
      invalidateProjects();
      toast("Project updated");
      onSaved?.(updated);
    },
  });
}

export async function deleteProject(project, onDeleted) {
  const confirmed = await confirmDialog({
    title: `Delete ${project.name}?`,
    message:
      "This permanently removes the project together with its tasks, budgets, expenses, documents and site reports. This cannot be undone.",
    confirmLabel: "Delete project",
    danger: true,
  });
  if (!confirmed) return;
  await apiDelete(`/projects/${project.id}`);
  invalidateProjects();
  toast("Project deleted");
  onDeleted?.();
}
