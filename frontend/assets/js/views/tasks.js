import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { avatar, confirmDialog, emptyState, formModal, spinner, toast } from "../ui.js";
import { loadProjects, pageHead, priorityBadge, projectOptions, dueLabel } from "./shared.js";

const STATUSES = ["todo", "in_progress", "blocked", "done"];
const PRIORITIES = ["low", "medium", "high", "critical"];
const STATUS_DOT = { todo: "todo", in_progress: "in_progress", blocked: "blocked", done: "done" };

function statusBadge(status) {
  return `<span class="badge badge-${esc(status)}">${esc(statusLabel(status))}</span>`;
}

/* -------------------------------------------------------------------------- */
/* Create / edit                                                              */
/* -------------------------------------------------------------------------- */
export async function openTaskModal(task = null, { onDone = null, projectId = "" } = {}) {
  const [projects, team] = await Promise.all([
    loadProjects(),
    apiGet("/team").catch(() => []),
  ]);
  if (!projects.length) {
    toast("Create a project before adding tasks", "error");
    return;
  }
  const assigneeOptions = [
    { value: "", label: "Unassigned" },
    ...(team || []).map((member) => ({
      value: member.user_id,
      label: `${member.full_name} · ${member.role_label}`,
    })),
  ];

  formModal({
    title: task ? "Edit task" : "New task",
    subtitle: task ? task.project_name || "Task" : "Capture the next site or commercial action.",
    fields: [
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
      { name: "title", label: "Task title", required: true, span: 2, placeholder: "e.g. Pour slab on level 2" },
      { name: "status", label: "Status", type: "select", options: STATUSES.map((value) => ({ value, label: statusLabel(value) })) },
      { name: "priority", label: "Priority", type: "select", options: PRIORITIES.map((value) => ({ value, label: statusLabel(value) })) },
      { name: "assignee_id", label: "Assignee", type: "select", options: assigneeOptions },
      { name: "due_date", label: "Due date", type: "date" },
      {
        name: "progress",
        label: "Progress %",
        type: "number",
        min: 0,
        max: 100,
        step: "1",
        default: task?.progress ?? 0,
      },
      { name: "description", label: "Description", type: "textarea", span: 2, rows: 3 },
    ],
    values: task
      ? {
          project_id: task.project_id,
          title: task.title,
          status: task.status,
          priority: task.priority,
          assignee_id: task.assignee_id || "",
          due_date: task.due_date || "",
          progress: task.progress,
          description: task.description || "",
        }
      : {
          project_id: projectId || projects[0].id,
          status: "todo",
          priority: "medium",
          due_date: "",
          progress: 0,
          description: "",
        },
    submitLabel: task ? "Save task" : "Create task",
    onSubmit: async (values) => {
      const payload = {
        title: values.title,
        description: values.description || "",
        status: values.status,
        priority: values.priority,
        assignee_id: values.assignee_id || null,
        due_date: values.due_date || null,
        progress: Number(values.progress || 0),
      };
      if (task) {
        await apiPatch(`/tasks/${task.id}`, payload);
        toast("Task updated");
      } else {
        await apiPost("/tasks", { ...payload, project_id: values.project_id });
        toast("Task created");
      }
      onDone?.();
    },
  });
}

async function deleteTask(task, onDone) {
  const confirmed = await confirmDialog({
    title: "Delete this task?",
    message: `“${task.title}” will be permanently removed.`,
    confirmLabel: "Delete task",
    danger: true,
  });
  if (!confirmed) return;
  await apiDelete(`/tasks/${task.id}`);
  toast("Task deleted");
  onDone?.();
}

/* -------------------------------------------------------------------------- */
/* Markup                                                                     */
/* -------------------------------------------------------------------------- */
function taskCard(task) {
  return `<article class="task-card ${task.status === "done" ? "completed" : ""}" data-task="${esc(task.id)}">
    <div class="task-title">${esc(task.title)}</div>
    <div class="task-project">${esc(task.project_name || "Project")}</div>
    <div class="task-card-foot">
      ${priorityBadge(task.priority)}
      ${dueLabel(task)}
      ${task.assignee_name ? avatar(task.assignee_name) : `<span class="avatar soft" title="Unassigned">?</span>`}
    </div>
  </article>`;
}

function taskTable(tasks, onChanged) {
  return `<div class="table-wrap"><table class="table">
    <thead><tr><th>Task</th><th>Project</th><th>Assignee</th><th>Priority</th><th>Due</th><th>Status</th><th class="actions">Actions</th></tr></thead>
    <tbody>${tasks
      .map(
        (task) => `<tr>
          <td>
            <div class="title-cell">${esc(task.title)}</div>
            ${task.description ? `<div class="sub-cell truncate">${esc(task.description)}</div>` : ""}
          </td>
          <td>${esc(task.project_name || "—")}</td>
          <td>${task.assignee_name ? esc(task.assignee_name) : `<span class="muted">Unassigned</span>`}</td>
          <td>${priorityBadge(task.priority)}</td>
          <td>${task.due_date ? esc(fmtDate(task.due_date, "short")) : "—"}</td>
          <td>
            ${
              can("tasks.write")
                ? `<select class="status-select" data-task-status="${esc(task.id)}">${STATUSES.map(
                    (value) => `<option value="${value}" ${value === task.status ? "selected" : ""}>${esc(statusLabel(value))}</option>`
                  ).join("")}</select>`
                : statusBadge(task.status)
            }
          </td>
          <td class="actions">
            ${
              can("tasks.write")
                ? `<button class="btn btn-sm btn-ghost" data-task-edit="${esc(task.id)}" aria-label="Edit task">${icon("edit")}</button>
                   <button class="btn btn-sm btn-ghost" data-task-delete="${esc(task.id)}" aria-label="Delete task">${icon("trash")}</button>`
                : `<button class="btn btn-sm btn-ghost" data-task-edit="${esc(task.id)}" aria-label="View task">${icon("eye")}</button>`
            }
          </td>
        </tr>`
      )
      .join("")}</tbody>
  </table></div>`;
}

function taskBoard(tasks) {
  return `<div class="kanban">${STATUSES.map((status) => {
    const rows = tasks.filter((task) => task.status === status);
    return `<div class="kanban-col">
      <div class="kanban-head"><span class="kanban-dot ${STATUS_DOT[status]}"></span>${esc(statusLabel(status))}<span class="count">${rows.length}</span></div>
      ${
        rows.length
          ? rows.map(taskCard).join("")
          : `<div class="empty small" style="padding:20px 8px">No tasks</div>`
      }
    </div>`;
  }).join("")}</div>`;
}

/* -------------------------------------------------------------------------- */
/* View                                                                       */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const filters = { search: "", project_id: "", status: "", assignee_id: "", overdue: false };
  const view = { mode: "board" };
  let tasks = [];
  let projects = [];
  let team = [];

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Delivery",
      title: "Tasks",
      sub: "Plan the programme, assign the work and keep the site moving.",
      actions: [
        can("tasks.write")
          ? `<button class="btn btn-primary" data-task-new>${icon("plus")} New task</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="card" style="margin-bottom:18px">
      <div class="card-body tight">
        <div class="filters">
          <div class="search-box">${icon("search")}<input class="input" id="task-search" placeholder="Search tasks…" aria-label="Search tasks" /></div>
          <select class="select" id="task-project" aria-label="Filter by project"><option value="">All projects</option></select>
          <select class="select" id="task-status" aria-label="Filter by status"><option value="">All statuses</option>${STATUSES.map(
            (value) => `<option value="${value}">${esc(statusLabel(value))}</option>`
          ).join("")}</select>
          <select class="select" id="task-assignee" aria-label="Filter by assignee"><option value="">Anyone</option></select>
          <label class="check-row" style="white-space:nowrap"><input type="checkbox" id="task-overdue" /><span>Overdue only</span></label>
          <div class="pill-tabs" style="margin-left:auto">
            <button class="pill-tab active" data-task-view="board">Board</button>
            <button class="pill-tab" data-task-view="list">List</button>
          </div>
        </div>
      </div>
    </div>
    <div id="task-results">${spinner("Loading tasks…")}</div>`;

  const results = container.querySelector("#task-results");
  const projectSelect = container.querySelector("#task-project");
  const assigneeSelect = container.querySelector("#task-assignee");
  let searchTimer = null;

  async function loadReference() {
    [projects, team] = await Promise.all([loadProjects(), apiGet("/team").catch(() => [])]);
    projectSelect.innerHTML = projectOptions(projects, filters.project_id, "All projects");
    assigneeSelect.innerHTML = `<option value="">Anyone</option>${(team || [])
      .map((member) => `<option value="${esc(member.user_id)}">${esc(member.full_name)}</option>`)
      .join("")}`;
  }

  function paint() {
    if (!tasks.length) {
      results.innerHTML = emptyState(
        "tasks",
        filters.search || filters.project_id || filters.status || filters.assignee_id || filters.overdue
          ? "No matching tasks"
          : "No tasks yet",
        filters.search || filters.project_id || filters.status || filters.assignee_id || filters.overdue
          ? "Try clearing the filters or searching for something else."
          : "Create the first task to start tracking delivery.",
        can("tasks.write") ? `<button class="btn btn-primary" data-task-new>${icon("plus")} New task</button>` : ""
      );
      bindResults();
      return;
    }
    results.innerHTML = view.mode === "board" ? taskBoard(tasks) : taskTable(tasks);
    bindResults();
  }

  function bindResults() {
    results.querySelectorAll("[data-task-new]").forEach((button) =>
      button.addEventListener("click", () => openTaskModal(null, { onDone: load }))
    );
    results.querySelectorAll("[data-task]").forEach((card) => {
      card.addEventListener("click", () => {
        const task = tasks.find((row) => row.id === card.dataset.task);
        if (task) openTaskModal(task, { onDone: load });
      });
    });
    results.querySelectorAll("[data-task-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const task = tasks.find((row) => row.id === button.dataset.taskEdit);
        if (task) openTaskModal(task, { onDone: load });
      });
    });
    results.querySelectorAll("[data-task-delete]").forEach((button) => {
      button.addEventListener("click", () => {
        const task = tasks.find((row) => row.id === button.dataset.taskDelete);
        if (task) deleteTask(task, load).catch((error) => toast(error.message, "error"));
      });
    });
    results.querySelectorAll("[data-task-status]").forEach((select) => {
      select.addEventListener("change", async () => {
        try {
          await apiPatch(`/tasks/${select.dataset.taskStatus}`, { status: select.value });
          toast("Task status updated");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  async function load() {
    results.innerHTML = spinner("Loading tasks…");
    const params = new URLSearchParams({ page_size: "200" });
    if (filters.search) params.set("search", filters.search);
    if (filters.project_id) params.set("project_id", filters.project_id);
    if (filters.status) params.set("status", filters.status);
    if (filters.assignee_id) params.set("assignee_id", filters.assignee_id);
    if (filters.overdue) params.set("overdue", "true");
    const data = await apiGet(`/tasks?${params.toString()}`);
    tasks = data.items || [];
    paint();
  }

  container.querySelector("#task-search").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    const value = event.target.value.trim();
    searchTimer = setTimeout(() => {
      filters.search = value;
      load().catch((error) => toast(error.message, "error"));
    }, 260);
  });
  projectSelect.addEventListener("change", () => {
    filters.project_id = projectSelect.value;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelector("#task-status").addEventListener("change", (event) => {
    filters.status = event.target.value;
    load().catch((error) => toast(error.message, "error"));
  });
  assigneeSelect.addEventListener("change", () => {
    filters.assignee_id = assigneeSelect.value;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelector("#task-overdue").addEventListener("change", (event) => {
    filters.overdue = event.target.checked;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelectorAll("[data-task-view]").forEach((button) => {
    button.addEventListener("click", () => {
      view.mode = button.dataset.taskView;
      container.querySelectorAll("[data-task-view]").forEach((other) =>
        other.classList.toggle("active", other === button)
      );
      paint();
    });
  });
  container.querySelector("[data-task-new]")?.addEventListener("click", () =>
    openTaskModal(null, { onDone: load })
  );

  await loadReference();
  await load();
  return null;
}
