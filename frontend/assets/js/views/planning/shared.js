import { apiDelete, apiGet, apiPatch, apiPost, apiUpload, download } from "../../api.js";
import { can, state } from "../../store.js";
import {
  esc,
  fmtDate,
  fmtDateTime,
  money,
  number,
  pct,
  statusLabel,
  timeAgo,
  truncate,
} from "../../format.js";
import { icon } from "../../icons.js";
import {
  confirmDialog,
  emptyState,
  formModal,
  openModal,
  query,
  spinner,
  toast,
} from "../../ui.js";

/* -------------------------------------------------------------------------- */
/* Tabs & permissions                                                         */
/* -------------------------------------------------------------------------- */
export const PLANNING_TABS = [
  { key: "dashboard", label: "Dashboard", long: "Planning Dashboard", icon: "planning" },
  { key: "wbs", label: "WBS", long: "Work Breakdown Structure", icon: "wbs" },
  { key: "activities", label: "Activities", long: "Activities & Codes", icon: "activity" },
  { key: "gantt", label: "Gantt", long: "Gantt Chart", icon: "gantt" },
  { key: "relationships", label: "Relationships", long: "Relationships & Logic", icon: "link" },
  { key: "critical-path", label: "Critical Path", long: "Critical Path Analysis", icon: "critical" },
  { key: "baselines", label: "Baselines", long: "Baselines & Approvals", icon: "baseline" },
  { key: "progress", label: "Progress", long: "Progress & Lookahead", icon: "progress" },
  { key: "resources", label: "Resources", long: "Resources & Levelling", icon: "resources" },
  { key: "cost-loading", label: "Cost Loading", long: "Cost Loading", icon: "cost" },
  { key: "evm", label: "EVM", long: "Earned Value Management", icon: "evm" },
  { key: "delay-analysis", label: "Delay Analysis", long: "Delay Analysis & EOT", icon: "delay" },
  { key: "scenarios", label: "Scenarios", long: "What-if & Recovery Scenarios", icon: "scenario" },
  { key: "reports", label: "Reports", long: "Reports, Import & Export", icon: "report" },
];

export const planningTabMeta = (key) =>
  PLANNING_TABS.find((item) => item.key === key) || PLANNING_TABS[0];

export const canPlanWrite = () => can("planning.write");
export const canPlanBaseline = () => can("planning.baseline");
export const canPlanApprove = () => can("planning.approve");
export const canPlanProgress = () => can("planning.progress");
export const canPlanResources = () => can("planning.resources");
export const canPlanCost = () => can("planning.cost");

/* -------------------------------------------------------------------------- */
/* Project selection persistence                                              */
/* -------------------------------------------------------------------------- */
const PROJECT_KEY = "bp_planning_project";

export function storedPlanningProject() {
  try {
    return localStorage.getItem(PROJECT_KEY) || "";
  } catch {
    return "";
  }
}

export function rememberPlanningProject(projectId) {
  try {
    if (projectId) localStorage.setItem(PROJECT_KEY, projectId);
    else localStorage.removeItem(PROJECT_KEY);
  } catch {
    /* ignore */
  }
}

/* -------------------------------------------------------------------------- */
/* Labels & badges                                                            */
/* -------------------------------------------------------------------------- */
export const PLAN_LABELS = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
  milestone: "Milestone",
  task: "Task",
  identified: "Identified",
  notified: "Notified",
  assessed: "Assessed",
  agreed: "Agreed",
  rejected: "Rejected",
  closed: "Closed",
  none: "Not requested",
  requested: "Requested",
  granted: "Granted",
  draft: "Draft",
  submitted: "Submitted",
  approved: "Approved",
  what_if: "What-if",
  recovery: "Recovery",
  active: "Active",
  employer: "Employer",
  contractor: "Contractor",
  neutral: "Neutral",
  third_party: "Third party",
  force_majeure: "Force majeure",
  weather: "Weather",
  design: "Design",
  other: "Other",
  labour: "Labour",
  equipment: "Equipment",
  material: "Material",
  subcontract: "Subcontract",
  FS: "Finish-to-Start",
  SS: "Start-to-Start",
  FF: "Finish-to-Finish",
  SF: "Start-to-Finish",
  SNET: "Start no earlier than",
  SNLT: "Start no later than",
  FNET: "Finish no earlier than",
  FNLT: "Finish no later than",
  MSO: "Must start on",
  MFO: "Must finish on",
  ALAP: "As late as possible",
  created: "Created",
  day: "Daily",
  week: "Weekly",
  month: "Monthly",
};

export function plabel(value) {
  if (value === null || value === undefined || value === "") return "—";
  return PLAN_LABELS[value] || statusLabel(value);
}

const BADGE_TONE = {
  not_started: "not_started",
  in_progress: "in_progress",
  completed: "completed",
  identified: "identified",
  notified: "notified",
  assessed: "assessed",
  agreed: "agreed",
  rejected: "rejected",
  closed: "closed",
  none: "none",
  requested: "requested",
  granted: "granted",
  draft: "draft",
  submitted: "submitted",
  approved: "approved",
  active: "active",
  what_if: "what_if",
  recovery: "recovery",
};

export function pbadge(value, label = null) {
  const tone = BADGE_TONE[value] || "planning";
  return `<span class="badge badge-${tone}">${esc(label || plabel(value))}</span>`;
}

export function typeBadge(type) {
  return `<span class="badge badge-${type === "milestone" ? "purple" : "blue"} no-dot">${esc(
    plabel(type)
  )}</span>`;
}

export function deltaText(value, { suffix = "d", invert = false } = {}) {
  if (value === null || value === undefined) return `<span class="muted">—</span>`;
  const num = Number(value);
  if (num === 0) return `<span class="pl-delta zero">0${suffix}</span>`;
  const good = invert ? num < 0 : num > 0;
  return `<span class="pl-delta ${good ? "good" : "bad"}">${num > 0 ? "+" : ""}${num}${suffix}</span>`;
}

export function floatCell(value) {
  if (value === null || value === undefined) return `<span class="muted">—</span>`;
  const n = Number(value);
  if (n < 0) return `<span class="pl-float negative">${n}d</span>`;
  if (n === 0) return `<span class="pl-float zero">0d</span>`;
  return `<span class="pl-float">${n}d</span>`;
}

export function fmtDur(days) {
  if (days === null || days === undefined) return "—";
  return `${number(days)}d`;
}

export function fmtRate(value, digits = 2) {
  if (value === null || value === undefined) return "—";
  return Number(value).toFixed(digits);
}

export function fmtBool(value) {
  return value ? "Yes" : "No";
}

export function colorFor(text) {
  const palette = ["#2c6bed", "#0e8b84", "#d98b0a", "#6d4ac9", "#c53d3d", "#1c8552", "#0f766e", "#b45309"];
  let hash = 0;
  for (const ch of String(text || "")) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return palette[hash % palette.length];
}

/* -------------------------------------------------------------------------- */
/* Date & calendar helpers (whole-day, ISO strings, UTC-safe)                 */
/* -------------------------------------------------------------------------- */
export function pad2(value) {
  return String(value).padStart(2, "0");
}

export function isoToday() {
  const now = new Date();
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
}

export function parseISO(value) {
  if (!value) return null;
  const [y, m, d] = String(value).slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return null;
  return new Date(Date.UTC(y, m - 1, d));
}

export function toISO(date) {
  if (!date) return null;
  return `${date.getUTCFullYear()}-${pad2(date.getUTCMonth() + 1)}-${pad2(date.getUTCDate())}`;
}

export function addDaysISO(value, days) {
  const date = parseISO(value);
  if (!date) return value;
  date.setUTCDate(date.getUTCDate() + Number(days || 0));
  return toISO(date);
}

export function diffDays(start, finish) {
  const a = parseISO(start);
  const b = parseISO(finish);
  if (!a || !b) return 0;
  return Math.round((b.getTime() - a.getTime()) / 86400000);
}

export function shortDate(value) {
  if (!value) return "—";
  const date = parseISO(value);
  if (!date) return "—";
  return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" });
}

export function mediumDate(value) {
  if (!value) return "—";
  const date = parseISO(value);
  if (!date) return "—";
  return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
}

export function weekdayShort(value) {
  const date = parseISO(value);
  if (!date) return "";
  return date.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
}

export function monthRange(iso) {
  const date = parseISO(iso);
  if (!date) return iso;
  return date.toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
}

/** Monday=0 … Sunday=6 (matches backend calendar workweek). */
function weekdayIndex(iso) {
  const date = parseISO(iso);
  return (date.getUTCDay() + 6) % 7;
}

export function calendarExceptionMap(calendar) {
  const map = new Map();
  for (const row of calendar?.exceptions || []) {
    map.set(String(row.exception_date).slice(0, 10), row);
  }
  return map;
}

export function isWorkingDay(iso, calendar = null) {
  if (!iso) return false;
  const workweek = calendar?.workweek || [0, 1, 2, 3, 4];
  const exception = (calendar?.exceptions || []).find(
    (row) => String(row.exception_date).slice(0, 10) === iso
  );
  if (exception) return Boolean(exception.is_working);
  return workweek.includes(weekdayIndex(iso));
}

export function nextWorkingDay(iso, calendar = null) {
  let cursor = iso;
  for (let i = 0; i < 400; i += 1) {
    if (isWorkingDay(cursor, calendar)) return cursor;
    cursor = addDaysISO(cursor, 1);
  }
  return cursor;
}

export function addWorkingDays(iso, count, calendar = null) {
  if (!count) return nextWorkingDay(iso, calendar);
  const step = count > 0 ? 1 : -1;
  let remaining = Math.abs(count);
  let cursor = iso;
  let guard = 0;
  while (remaining > 0 && guard < 40000) {
    cursor = addDaysISO(cursor, step);
    guard += 1;
    if (isWorkingDay(cursor, calendar)) remaining -= 1;
  }
  return nextWorkingDay(cursor, calendar);
}

/** Inclusive working-day count between start and finish (same date => 1 working day). */
export function workingDaysInclusive(start, finish, calendar = null) {
  if (!start || !finish) return 1;
  let a = start;
  let b = finish;
  if (diffDays(a, b) < 0) [a, b] = [b, a];
  let count = 0;
  let cursor = a;
  let guard = 0;
  while (diffDays(cursor, b) >= 0 && guard < 40000) {
    if (isWorkingDay(cursor, calendar)) count += 1;
    cursor = addDaysISO(cursor, 1);
    guard += 1;
  }
  return Math.max(1, count);
}

export function workweekLabel(workweek = [0, 1, 2, 3, 4]) {
  const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const set = new Set(workweek);
  if (set.size === 5 && [0, 1, 2, 3, 4].every((d) => set.has(d))) return "Mon – Fri";
  if (set.size === 6 && [0, 1, 2, 3, 4, 5].every((d) => set.has(d))) return "Mon – Sat";
  if (set.size === 7) return "Every day";
  return names.filter((_, idx) => set.has(idx)).join(", ") || "None";
}

/* -------------------------------------------------------------------------- */
/* API helpers                                                                */
/* -------------------------------------------------------------------------- */
const base = (projectId) => `/planning/projects/${projectId}`;

export const planApi = {
  portfolio: () => apiGet("/planning/overview"),
  overview: (pid) => apiGet(`${base(pid)}/overview`),
  gantt: (pid) => apiGet(`${base(pid)}/gantt`),
  settings: (pid) => apiGet(`${base(pid)}/settings`),
  updateSettings: (pid, body) => apiPatch(`${base(pid)}/settings`, body),
  recalc: (pid) => apiPost(`${base(pid)}/schedule`, {}),
  runs: (pid, limit = 20) => apiGet(`${base(pid)}/schedule/runs?limit=${limit}`),

  calendars: (pid) => apiGet(`${base(pid)}/calendars`),
  createCalendar: (pid, body) => apiPost(`${base(pid)}/calendars`, body),
  updateCalendar: (id, body) => apiPatch(`/planning/calendars/${id}`, body),
  deleteCalendar: (id) => apiDelete(`/planning/calendars/${id}`),

  wbs: (pid) => apiGet(`${base(pid)}/wbs`),
  createWbs: (pid, body) => apiPost(`${base(pid)}/wbs`, body),
  updateWbs: (id, body) => apiPatch(`/planning/wbs/${id}`, body),
  deleteWbs: (id) => apiDelete(`/planning/wbs/${id}`),

  codeTypes: (pid) => apiGet(`${base(pid)}/activity-codes`),
  createCodeType: (pid, body) => apiPost(`${base(pid)}/activity-codes/types`, body),
  updateCodeType: (id, body) => apiPatch(`/planning/activity-codes/types/${id}`, body),
  deleteCodeType: (id) => apiDelete(`/planning/activity-codes/types/${id}`),
  createCodeValue: (typeId, body) => apiPost(`/planning/activity-codes/types/${typeId}/values`, body),
  updateCodeValue: (id, body) => apiPatch(`/planning/activity-codes/values/${id}`, body),
  deleteCodeValue: (id) => apiDelete(`/planning/activity-codes/values/${id}`),

  activities: (pid, params = {}) => apiGet(`${base(pid)}/activities${query(params)}`),
  activity: (id) => apiGet(`/planning/activities/${id}`),
  createActivity: (pid, body) => apiPost(`${base(pid)}/activities`, body),
  updateActivity: (id, body) => apiPatch(`/planning/activities/${id}`, body),
  deleteActivity: (id) => apiDelete(`/planning/activities/${id}`),
  bulkActivities: (pid, body) => apiPost(`${base(pid)}/activities/bulk`, body),

  relationships: (pid) => apiGet(`${base(pid)}/relationships`),
  createRelationship: (pid, body) => apiPost(`${base(pid)}/relationships`, body),
  updateRelationship: (id, body) => apiPatch(`/planning/relationships/${id}`, body),
  deleteRelationship: (id) => apiDelete(`/planning/relationships/${id}`),

  criticalPath: (pid) => apiGet(`${base(pid)}/critical-path`),

  baselines: (pid) => apiGet(`${base(pid)}/baselines`),
  baseline: (id) => apiGet(`/planning/baselines/${id}`),
  createBaseline: (pid, body) => apiPost(`${base(pid)}/baselines`, body),
  updateBaseline: (id, body) => apiPatch(`/planning/baselines/${id}`, body),
  deleteBaseline: (id, authorize = false) =>
    apiDelete(`/planning/baselines/${id}${authorize ? "?authorize=true" : ""}`),
  approveBaseline: (id, comment = "") =>
    apiPost(`/planning/baselines/${id}/approve`, { comment }),
  rejectBaseline: (id, comment) => apiPost(`/planning/baselines/${id}/reject`, { comment }),
  setPrimaryBaseline: (id) => apiPost(`/planning/baselines/${id}/set-primary`, {}),
  compareBaseline: (id) => apiGet(`/planning/baselines/${id}/compare`),

  progressUpdates: (pid, params = {}) =>
    apiGet(`${base(pid)}/progress-updates${query(params)}`),
  progressUpdate: (id) => apiGet(`/planning/progress-updates/${id}`),
  createProgressUpdate: (pid, body) => apiPost(`${base(pid)}/progress-updates`, body),
  updateProgressUpdate: (id, body) => apiPatch(`/planning/progress-updates/${id}`, body),
  deleteProgressUpdate: (id) => apiDelete(`/planning/progress-updates/${id}`),
  submitProgressUpdate: (id) => apiPost(`/planning/progress-updates/${id}/submit`, {}),
  approveProgressUpdate: (id, comment = "") =>
    apiPost(`/planning/progress-updates/${id}/approve`, { comment }),
  rejectProgressUpdate: (id, comment) => apiPost(`/planning/progress-updates/${id}/reject`, { comment }),
  lookahead: (pid, weeks = 2) => apiGet(`${base(pid)}/lookahead?weeks=${weeks}`),

  resources: (pid) => apiGet(`${base(pid)}/resources`),
  createResource: (pid, body) => apiPost(`${base(pid)}/resources`, body),
  updateResource: (id, body) => apiPatch(`/planning/resources/${id}`, body),
  deleteResource: (id) => apiDelete(`/planning/resources/${id}`),
  assignments: (pid) => apiGet(`${base(pid)}/assignments`),
  createAssignment: (pid, body) => apiPost(`${base(pid)}/assignments`, body),
  updateAssignment: (id, body) => apiPatch(`/planning/assignments/${id}`, body),
  deleteAssignment: (id) => apiDelete(`/planning/assignments/${id}`),
  histogram: (pid, params = {}) => apiGet(`${base(pid)}/resources/histogram${query(params)}`),
  levellingPreview: (pid) => apiPost(`${base(pid)}/levelling/preview`, {}),
  levellingApply: (pid) => apiPost(`${base(pid)}/levelling/apply`, {}),

  costLoading: (pid) => apiGet(`${base(pid)}/cost-loading`),
  createCostAllocation: (pid, body) => apiPost(`${base(pid)}/cost-allocations`, body),
  updateCostAllocation: (id, body) => apiPatch(`/planning/cost-allocations/${id}`, body),
  deleteCostAllocation: (id) => apiDelete(`/planning/cost-allocations/${id}`),
  evm: (pid, params = {}) => apiGet(`${base(pid)}/evm${query(params)}`),
  evmSnapshots: (pid) => apiGet(`${base(pid)}/evm/snapshots`),
  createEvmSnapshot: (pid, body) => apiPost(`${base(pid)}/evm/snapshots`, body),
  cashFlow: (pid, params = {}) => apiGet(`${base(pid)}/cash-flow${query(params)}`),

  delayEvents: (pid) => apiGet(`${base(pid)}/delay-events`),
  createDelayEvent: (pid, body) => apiPost(`${base(pid)}/delay-events`, body),
  updateDelayEvent: (id, body) => apiPatch(`/planning/delay-events/${id}`, body),
  deleteDelayEvent: (id) => apiDelete(`/planning/delay-events/${id}`),
  runTia: (id) => apiPost(`/planning/delay-events/${id}/tia`, {}),
  delayAnalysis: (pid) => apiGet(`${base(pid)}/delay-analysis`),

  scenarios: (pid) => apiGet(`${base(pid)}/scenarios`),
  createScenario: (pid, body) => apiPost(`${base(pid)}/scenarios`, body),
  updateScenario: (id, body) => apiPatch(`/planning/scenarios/${id}`, body),
  deleteScenario: (id) => apiDelete(`/planning/scenarios/${id}`),
  runScenario: (id) => apiPost(`/planning/scenarios/${id}/run`, {}),
  promoteScenario: (id) => apiPost(`/planning/scenarios/${id}/promote`, {}),

  reportCatalog: () => apiGet("/planning/reports/catalog"),
  downloadReport: (pid, key, format) =>
    download(`${base(pid)}/reports/${key}?format=${format}`, `planning-${key}.${format}`),
  exportFile: (pid, kind) => {
    if (kind === "xer") return download(`${base(pid)}/export/xer`, `project-${pid}.xer`);
    return download(`${base(pid)}/export/mspdi`, `project-${pid}.xml`);
  },
  importFile: (pid, kind, file, replace = false) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload(`${base(pid)}/import/${kind}?replace=${replace ? "true" : "false"}`, form);
  },
};

/* -------------------------------------------------------------------------- */
/* Common small components                                                    */
/* -------------------------------------------------------------------------- */
export function card(title, body, { actions = "", sub = "", className = "", iconName = "" } = {}) {
  return `<section class="card ${className}">
    ${
      title
        ? `<div class="card-head">
            <div class="grow">
              <h2>${iconName ? `${icon(iconName)} ` : ""}${esc(title)}</h2>
              ${sub ? `<div class="sub">${esc(sub)}</div>` : ""}
            </div>
            ${actions ? `<div class="actions">${actions}</div>` : ""}
          </div>`
        : ""
    }
    <div class="card-body">${body}</div>
  </section>`;
}

export function planEmpty(title, text, actionHtml = "", iconName = "planning") {
  return emptyState(iconName, title, text, actionHtml);
}

export function readOnlyBanner(text = "Your role has read-only access to this planning view.") {
  if (canPlanWrite()) return "";
  return `<div class="info-banner pl-readonly">${icon("lock")}<span>${esc(text)}</span></div>`;
}

export function warningsBanner(warnings = [], title = "Schedule warnings") {
  const rows = Array.isArray(warnings) ? warnings : [];
  if (!rows.length) return "";
  const open = rows.length <= 3 ? " open" : "";
  return `<details class="pl-warnings"${open}>
    <summary class="pl-warnings-head">${icon("alert")}<strong>${esc(title)}</strong><span class="pl-warn-count">${rows.length}</span><span class="pl-warn-more"></span></summary>
    <div class="pl-warnings-body"><ul>${rows
      .slice(0, 30)
      .map((warning) => {
        const raw = typeof warning === "string" ? warning : warning.message || JSON.stringify(warning);
        const severity = warning?.severity && warning.severity !== "warning"
          ? `<span class="pl-warning-sev ${esc(warning.severity)}">${esc(warning.severity)}</span>`
          : "";
        const code = warning?.activity_code ? String(warning.activity_code) : "";
        if (code && raw.startsWith(`${code} `)) {
          return `<li>${severity}<span class="mono">${esc(code)}</span> ${esc(raw.slice(code.length + 1))}</li>`;
        }
        return `<li>${severity}${code ? `<span class="mono">${esc(code)}</span> ` : ""}${esc(raw)}</li>`;
      })
      .join("")}</ul>
      ${rows.length > 30 ? `<div class="small muted">…and ${rows.length - 30} more warnings</div>` : ""}
    </div>
  </details>`;
}

/* -------------------------------------------------------------------------- */
/* Settings modal                                                             */
/* -------------------------------------------------------------------------- */
export function openSettingsModal(ctx) {
  const settings = ctx.settings || {};
  const calendars = ctx.calendars || [];
  formModal({
    title: "Schedule settings",
    subtitle: "Data date, schedule window, constraints and the default working calendar.",
    size: "wide",
    fields: [
      { name: "schedule_start", label: "Schedule start", type: "date", required: true },
      { name: "data_date", label: "Data date", type: "date", required: true, hint: "Progress is measured from this date." },
      { name: "must_finish_date", label: "Must finish on / contract deadline", type: "date", hint: "Optional. Earlier deadlines constrain float." },
      {
        name: "default_calendar_id",
        label: "Default calendar",
        type: "select",
        options: calendars.map((cal) => ({ value: cal.id, label: `${cal.name}${cal.is_default ? " (default)" : ""}` })),
      },
      { name: "critical_float_threshold", label: "Critical float threshold (days)", type: "number", min: 0, max: 365, step: "1", default: 0 },
      { name: "near_critical_days", label: "Near-critical window (days)", type: "number", min: 0, max: 365, step: "1", default: 5 },
    ],
    values: {
      schedule_start: settings.schedule_start || "",
      data_date: settings.data_date || "",
      must_finish_date: settings.must_finish_date || "",
      default_calendar_id: settings.default_calendar_id || "",
      critical_float_threshold: settings.critical_float_threshold ?? 0,
      near_critical_days: settings.near_critical_days ?? 5,
    },
    submitLabel: "Save & reschedule",
    onSubmit: async (values) => {
      const payload = {
        schedule_start: values.schedule_start || null,
        data_date: values.data_date || null,
        must_finish_date: values.must_finish_date || null,
        default_calendar_id: values.default_calendar_id || null,
        critical_float_threshold: Number(values.critical_float_threshold ?? 0),
        near_critical_days: Number(values.near_critical_days ?? 5),
      };
      await planApi.updateSettings(ctx.pid, payload);
      toast("Schedule settings saved and programme recalculated");
      await ctx.reload();
      ctx.renderTab();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Calendar management                                                        */
/* -------------------------------------------------------------------------- */
const WEEKDAYS = [
  { value: 0, label: "Mon" },
  { value: 1, label: "Tue" },
  { value: 2, label: "Wed" },
  { value: 3, label: "Thu" },
  { value: 4, label: "Fri" },
  { value: 5, label: "Sat" },
  { value: 6, label: "Sun" },
];

function exceptionRowMarkup(row = {}) {
  return `<div class="cal-exc-row" data-exc-row>
    <input class="input" type="date" data-exc="exception_date" value="${esc(row.exception_date || "")}" required />
    <input class="input" type="text" data-exc="name" placeholder="Holiday / shutdown name" value="${esc(row.name || "")}" />
    <label class="cal-exc-check"><input type="checkbox" data-exc="is_working" ${row.is_working ? "checked" : ""}/> Working</label>
    <input class="input" type="number" data-exc="hours" min="0" max="24" step="0.5" placeholder="hrs" value="${row.hours ?? ""}" />
    <button type="button" class="icon-btn cal-exc-remove" data-exc-remove title="Remove exception">${icon("trash")}</button>
  </div>`;
}

export function openCalendarForm(calendar, ctx, { onSaved } = {}) {
  const isEdit = Boolean(calendar?.id);
  const workweek = new Set(calendar?.workweek || [0, 1, 2, 3, 4]);
  const exceptions = calendar?.exceptions || [];
  const modal = openModal({
    title: isEdit ? "Edit calendar" : "New calendar",
    subtitle: "Working week, hours per day and date-specific exceptions.",
    size: "wide",
    body: `
      <form id="cal-form" novalidate>
        <div class="modal-body">
          <div class="modal-error hidden"></div>
          <div class="form-grid">
            <div class="field">
              <label>Name<span class="req">*</span></label>
              <input class="input" name="name" value="${esc(calendar?.name || "")}" required maxlength="160" />
            </div>
            <div class="field">
              <label>Hours per day</label>
              <input class="input" name="hours_per_day" type="number" min="0.5" max="24" step="0.5" value="${esc(calendar?.hours_per_day ?? 8)}" />
            </div>
            <div class="field span-2">
              <label>Description</label>
              <input class="input" name="description" value="${esc(calendar?.description || "")}" maxlength="1000" />
            </div>
            <div class="field span-2">
              <label>Working days</label>
              <div class="cal-days">
                ${WEEKDAYS.map(
                  (day) => `<label class="cal-day ${workweek.has(day.value) ? "active" : ""}">
                    <input type="checkbox" data-cal-day value="${day.value}" ${workweek.has(day.value) ? "checked" : ""}/>
                    <span>${day.label}</span>
                  </label>`
                ).join("")}
              </div>
            </div>
            <div class="field span-2">
              <label class="check-row">
                <input type="checkbox" name="is_default" ${calendar?.is_default ? "checked" : ""} />
                <span>Set as project default calendar (recalculates existing activities)</span>
              </label>
            </div>
            <div class="field span-2">
              <div class="row-between">
                <label>Exceptions &amp; holidays</label>
                <button type="button" class="btn btn-secondary btn-sm" data-exc-add>${icon("plus")} Add exception</button>
              </div>
              <div class="cal-exc-list" data-exc-list>
                ${exceptions.map((row) => exceptionRowMarkup(row)).join("")}
              </div>
              <span class="field-hint">Exceptions override the working week for that date. Uncheck "Working" for holidays; tick it for a working Saturday.</span>
            </div>
          </div>
        </div>
      </form>`,
    footer: `
      <button type="button" class="btn btn-secondary" data-cancel>Cancel</button>
      <button type="button" class="btn btn-primary" data-save>${isEdit ? "Save calendar" : "Create calendar"}</button>`,
    onMount: (api) => {
      const wrapper = api.wrapper;
      const list = wrapper.querySelector("[data-exc-list]");
      const errorBox = wrapper.querySelector(".modal-error");
      wrapper.querySelector("[data-cancel]").addEventListener("click", api.close);
      wrapper.querySelector("[data-exc-add]").addEventListener("click", () => {
        const div = document.createElement("div");
        div.innerHTML = exceptionRowMarkup({});
        list.appendChild(div.firstElementChild);
      });
      list.addEventListener("click", (event) => {
        const remove = event.target.closest("[data-exc-remove]");
        if (remove) remove.closest("[data-exc-row]").remove();
      });
      wrapper.querySelectorAll("[data-cal-day]").forEach((box) => {
        box.addEventListener("change", () => box.closest(".cal-day").classList.toggle("active", box.checked));
      });
      wrapper.querySelector("[data-save]").addEventListener("click", async () => {
        errorBox.classList.add("hidden");
        const name = wrapper.querySelector('[name="name"]').value.trim();
        if (!name) {
          errorBox.textContent = "Calendar name is required";
          errorBox.classList.remove("hidden");
          return;
        }
        const days = Array.from(wrapper.querySelectorAll("[data-cal-day]:checked")).map((el) => Number(el.value));
        if (!days.length) {
          errorBox.textContent = "Select at least one working day";
          errorBox.classList.remove("hidden");
          return;
        }
        const excRows = [];
        for (const row of wrapper.querySelectorAll("[data-exc-row]")) {
          const date = row.querySelector('[data-exc="exception_date"]').value;
          if (!date) continue;
          const hoursRaw = row.querySelector('[data-exc="hours"]').value;
          excRows.push({
            exception_date: date,
            name: row.querySelector('[data-exc="name"]').value.trim(),
            is_working: row.querySelector('[data-exc="is_working"]').checked,
            hours: hoursRaw === "" ? null : Number(hoursRaw),
          });
        }
        const payload = {
          name,
          description: wrapper.querySelector('[name="description"]').value.trim(),
          hours_per_day: Number(wrapper.querySelector('[name="hours_per_day"]').value || 8),
          is_default: wrapper.querySelector('[name="is_default"]').checked,
          workweek: days,
          exceptions: excRows,
        };
        const saveBtn = wrapper.querySelector("[data-save]");
        saveBtn.disabled = true;
        saveBtn.textContent = "Saving…";
        try {
          if (isEdit) await planApi.updateCalendar(calendar.id, payload);
          else await planApi.createCalendar(ctx.pid, payload);
          toast(isEdit ? "Calendar updated" : "Calendar created");
          api.close();
          await ctx.reload();
          onSaved?.();
          ctx.renderTab();
        } catch (error) {
          errorBox.textContent = error.message || "Could not save calendar";
          errorBox.classList.remove("hidden");
          saveBtn.disabled = false;
          saveBtn.textContent = isEdit ? "Save calendar" : "Create calendar";
        }
      });
    },
  });
  return modal;
}

export function openCalendarsModal(ctx) {
  const modal = openModal({
    title: "Calendars",
    subtitle: "Working weeks, holidays and exceptions used by the schedule.",
    size: "wide",
    body: `<div data-cal-list>${spinner("Loading calendars…")}</div>`,
    footer: `<button type="button" class="btn btn-secondary" data-modal-close>Close</button>${
      canPlanWrite()
        ? `<button type="button" class="btn btn-primary" data-new-cal>${icon("plus")} New calendar</button>`
        : ""
    }`,
    onMount: (api) => {
      const list = api.wrapper.querySelector("[data-cal-list]");
      const canWrite = canPlanWrite();
      const renderList = async () => {
        try {
          const data = await planApi.calendars(ctx.pid);
          const items = data.items || [];
          list.innerHTML = items.length
            ? `<div class="cal-list">${items
                .map(
                  (cal) => `<div class="cal-card" data-cal-id="${esc(cal.id)}">
                    <div class="row-between wrap">
                      <div class="grow">
                        <div class="row" style="gap:8px">
                          <strong>${esc(cal.name)}</strong>
                          ${cal.is_default ? `<span class="badge badge-approved no-dot">Default</span>` : ""}
                        </div>
                        <div class="small muted" style="margin-top:3px">${esc(cal.description || "No description")}</div>
                      </div>
                      ${
                        canWrite
                          ? `<div class="row" style="gap:6px">
                              ${cal.is_default ? "" : `<button type="button" class="btn btn-sm btn-secondary" data-cal-default="${esc(cal.id)}">Make default</button>`}
                              <button type="button" class="btn btn-sm btn-secondary" data-cal-edit="${esc(cal.id)}">${icon("edit")} Edit</button>
                              ${cal.is_default ? "" : `<button type="button" class="btn btn-sm btn-danger" data-cal-delete="${esc(cal.id)}">${icon("trash")}</button>`}
                            </div>`
                          : ""
                      }
                    </div>
                    <div class="cal-meta">
                      <span>${icon("calendar")} ${esc(workweekLabel(cal.workweek))}</span>
                      <span>${icon("clock")} ${esc(cal.hours_per_day)} h/day</span>
                      <span>${esc((cal.exceptions || []).length)} exception${(cal.exceptions || []).length === 1 ? "" : "s"}</span>
                      <span>${esc(cal.activity_count ?? 0)} activities</span>
                    </div>
                    ${
                      (cal.exceptions || []).length
                        ? `<div class="cal-exc-summary">${cal.exceptions
                            .slice(0, 5)
                            .map(
                              (ex) =>
                                `<span class="pl-chip">${esc(mediumDate(ex.exception_date))}${ex.name ? ` · ${esc(ex.name)}` : ""}${ex.is_working ? " (working)" : ""}</span>`
                            )
                            .join("")}${
                            cal.exceptions.length > 5
                              ? `<span class="pl-chip">+${cal.exceptions.length - 5} more</span>`
                              : ""
                          }</div>`
                        : ""
                    }
                  </div>`
                )
                .join("")}</div>`
            : planEmpty("No calendars", "Create a working calendar for this project.", "", "calendar");
          list.querySelectorAll("[data-cal-edit]").forEach((btn) =>
            btn.addEventListener("click", () => {
              const cal = items.find((c) => c.id === btn.dataset.calEdit);
              if (cal) openCalendarForm(cal, ctx, { onSaved: renderList });
            })
          );
          list.querySelectorAll("[data-cal-delete]").forEach((btn) =>
            btn.addEventListener("click", async () => {
              const cal = items.find((c) => c.id === btn.dataset.calDelete);
              if (!cal) return;
              const ok = await confirmDialog({
                title: "Delete calendar?",
                message: `“${cal.name}” will be removed. Activities using it will fall back to the project default calendar.`,
                confirmLabel: "Delete calendar",
                danger: true,
              });
              if (!ok) return;
              try {
                await planApi.deleteCalendar(cal.id);
                toast("Calendar deleted");
                await ctx.reload();
                await renderList();
                ctx.renderTab();
              } catch (error) {
                toast(error.message, "error");
              }
            })
          );
          list.querySelectorAll("[data-cal-default]").forEach((btn) =>
            btn.addEventListener("click", async () => {
              try {
                await planApi.updateCalendar(btn.dataset.calDefault, { is_default: true });
                toast("Default calendar updated and programme recalculated");
                await ctx.reload();
                await renderList();
                ctx.renderTab();
              } catch (error) {
                toast(error.message, "error");
              }
            })
          );
        } catch (error) {
          list.innerHTML = `<div class="modal-error">${esc(error.message || "Could not load calendars")}</div>`;
        }
      };
      api.wrapper.querySelector("[data-new-cal]")?.addEventListener("click", () => {
        openCalendarForm(null, ctx, { onSaved: renderList });
      });
      renderList();
    },
  });
  return modal;
}

/* -------------------------------------------------------------------------- */
/* Activity modal                                                             */
/* -------------------------------------------------------------------------- */
function activityToValues(activity) {
  if (!activity) {
    return {
      code: "",
      name: "",
      wbs_id: "",
      calendar_id: "",
      activity_type: "task",
      duration_days: 5,
      constraint_type: "",
      constraint_date: "",
      priority: 10,
      budgeted_cost: 0,
      description: "",
      status: "not_started",
      percent_complete: 0,
      actual_start: "",
      actual_finish: "",
      remaining_duration: "",
    };
  }
  return {
    code: activity.code || "",
    name: activity.name || "",
    wbs_id: activity.wbs_id || "",
    calendar_id: activity.calendar_id || "",
    activity_type: activity.activity_type || "task",
    duration_days: activity.duration_days ?? (activity.activity_type === "milestone" ? 0 : 1),
    constraint_type: activity.constraint_type || "",
    constraint_date: activity.constraint_date || "",
    priority: activity.priority ?? 10,
    budgeted_cost: activity.budgeted_cost ?? 0,
    description: activity.description || "",
    status: activity.status || "not_started",
    percent_complete: activity.percent_complete ?? 0,
    actual_start: activity.actual_start || "",
    actual_finish: activity.actual_finish || "",
    remaining_duration: activity.remaining_duration ?? "",
  };
}

export async function openActivityModal(ctx, activity = null, { onDone = null, defaults = {} } = {}) {
  const editing = Boolean(activity?.id);
  const wbsItems = ctx.wbsItems || [];
  const calendars = ctx.calendars || [];
  let codeTypes = [];
  try {
    const data = await planApi.codeTypes(ctx.pid);
    codeTypes = data.items || [];
  } catch {
    codeTypes = [];
  }
  const selectedValues = new Set((activity?.code_values || []).map((cv) => cv.value_id));
  const values = { ...activityToValues(activity), ...defaults };
  const fields = [
    { name: "code", label: "Activity ID", placeholder: "Auto-generated if blank", hint: "Unique within the project." },
    { name: "name", label: "Activity name", required: true },
    {
      name: "wbs_id",
      label: "WBS node",
      type: "select",
      options: [
        { value: "", label: "Unassigned" },
        ...wbsItems.map((node) => ({ value: node.id, label: `${node.code} — ${node.name}` })),
      ],
    },
    {
      name: "calendar_id",
      label: "Calendar",
      type: "select",
      options: [
        { value: "", label: "Project default" },
        ...calendars.map((cal) => ({ value: cal.id, label: `${cal.name}${cal.is_default ? " (default)" : ""}` })),
      ],
    },
    {
      name: "activity_type",
      label: "Type",
      type: "select",
      options: [
        { value: "task", label: "Task" },
        { value: "milestone", label: "Milestone (zero duration)" },
      ],
    },
    { name: "duration_days", label: "Duration (working days)", type: "number", min: 0, max: 10000, step: "1", hint: "Ignored for milestones." },
    {
      name: "constraint_type",
      label: "Constraint",
      type: "select",
      options: [
        { value: "", label: "As soon as possible" },
        { value: "SNET", label: "Start no earlier than (SNET)" },
        { value: "SNLT", label: "Start no later than (SNLT)" },
        { value: "FNET", label: "Finish no earlier than (FNET)" },
        { value: "FNLT", label: "Finish no later than (FNLT)" },
        { value: "MSO", label: "Must start on (MSO)" },
        { value: "MFO", label: "Must finish on (MFO)" },
        { value: "ALAP", label: "As late as possible (ALAP)" },
      ],
    },
    { name: "constraint_date", label: "Constraint date", type: "date", hint: "Required except for ALAP." },
    { name: "priority", label: "Priority (levelling)", type: "number", min: 0, max: 1000, step: "1" },
    { name: "budgeted_cost", label: "Budgeted cost", type: "number", min: 0, step: "0.01", hint: "Cost allocations override this when present." },
    { name: "description", label: "Description", type: "textarea", rows: 2, span: 2 },
  ];

  if (editing) {
    fields.push(
      {
        name: "status",
        label: "Status",
        type: "select",
        options: [
          { value: "not_started", label: "Not started" },
          { value: "in_progress", label: "In progress" },
          { value: "completed", label: "Completed" },
        ],
      },
      { name: "percent_complete", label: "Percent complete", type: "number", min: 0, max: 100, step: "0.5" },
      { name: "actual_start", label: "Actual start", type: "date" },
      { name: "actual_finish", label: "Actual finish", type: "date" },
      { name: "remaining_duration", label: "Remaining duration (days)", type: "number", min: 0, max: 10000, step: "1" }
    );
  }

  const codesHtml = `<div class="pl-modal-codes">
    <div class="pl-modal-codes-title">Activity codes</div>
    ${
      codeTypes.length
        ? codeTypes
            .map(
              (type) => `<div class="pl-code-group">
                <div class="pl-code-group-name">${esc(type.name)}</div>
                <div class="pl-code-checks">
                  ${
                    (type.values || []).length
                      ? type.values
                          .map(
                            (val) => `<label class="pl-code-check">
                              <input type="checkbox" name="code_${esc(val.id)}" ${selectedValues.has(val.id) ? "checked" : ""}/>
                              <span class="pl-code-dot" style="background:${esc(val.color || colorFor(val.value))}"></span>
                              <span>${esc(val.value)}</span>
                            </label>`
                          )
                          .join("")
                      : `<span class="small muted">No values yet</span>`
                  }
                </div>
              </div>`
            )
            .join("")
        : `<div class="small muted">No activity code types defined. Open “Activity codes” to create types such as Phase, Discipline or Responsible.</div>`
    }
  </div>`;

  formModal({
    title: editing ? `Edit activity ${activity.code}` : "New activity",
    subtitle: editing ? activity.name : "Add a task or milestone to the programme.",
    size: "wide",
    fields,
    values,
    extraHtml: codesHtml,
    submitLabel: editing ? "Save activity" : "Create activity",
    onSubmit: async (raw, api) => {
      const form = api.wrapper.querySelector("#modal-form");
      const codeValues = [];
      form.querySelectorAll('input[name^="code_"]:checked').forEach((box) => {
        codeValues.push(box.name.slice(5));
      });
      const payload = {
        code: (raw.code || "").trim(),
        name: (raw.name || "").trim(),
        wbs_id: raw.wbs_id || null,
        calendar_id: raw.calendar_id || null,
        activity_type: raw.activity_type || "task",
        duration_days: raw.activity_type === "milestone" ? 0 : Math.max(0, Number(raw.duration_days || 0)),
        constraint_type: raw.constraint_type || null,
        constraint_date:
          raw.constraint_type && raw.constraint_type !== "ALAP" ? raw.constraint_date || null : null,
        priority: Number(raw.priority ?? 10),
        budgeted_cost: Math.max(0, Number(raw.budgeted_cost || 0)),
        description: raw.description || "",
        code_value_ids: codeValues,
      };
      if (!payload.code) delete payload.code;
      if (!payload.constraint_type) {
        payload.constraint_date = null;
      }
      let result;
      if (editing) {
        payload.status = raw.status || "not_started";
        payload.percent_complete = Math.max(0, Math.min(100, Number(raw.percent_complete || 0)));
        payload.actual_start = raw.actual_start || null;
        payload.actual_finish = raw.actual_finish || null;
        payload.remaining_duration =
          raw.remaining_duration === "" || raw.remaining_duration === null
            ? null
            : Math.max(0, Number(raw.remaining_duration));
        result = await planApi.updateActivity(activity.id, payload);
        toast("Activity updated and schedule recalculated");
      } else {
        result = await planApi.createActivity(ctx.pid, payload);
        toast("Activity created and schedule recalculated");
      }
      await ctx.reload();
      if (onDone) await onDone(result);
      else ctx.renderTab();
      return true;
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Relationship modal                                                         */
/* -------------------------------------------------------------------------- */
export function openRelationshipModal(
  ctx,
  relationship = null,
  { onDone = null, predecessorId = "", successorId = "" } = {}
) {
  const editing = Boolean(relationship?.id);
  const activities = ctx.activities || [];
  const activityOptions = [...activities]
    .sort((a, b) => String(a.code).localeCompare(String(b.code), undefined, { numeric: true }))
    .map((act) => ({ value: act.id, label: `${act.code} — ${act.name}` }));
  formModal({
    title: editing ? "Edit relationship" : "New relationship",
    subtitle: editing
      ? `${relationship.predecessor_code} → ${relationship.successor_code}`
      : "Link a predecessor to a successor with type and lag.",
    size: "wide",
    fields: [
      {
        name: "predecessor_id",
        label: "Predecessor",
        type: "select",
        options: activityOptions,
        required: true,
        span: 2,
      },
      {
        name: "successor_id",
        label: "Successor",
        type: "select",
        options: activityOptions,
        required: true,
        span: 2,
      },
      {
        name: "rel_type",
        label: "Relationship type",
        type: "select",
        options: [
          { value: "FS", label: "Finish-to-Start (FS)" },
          { value: "SS", label: "Start-to-Start (SS)" },
          { value: "FF", label: "Finish-to-Finish (FF)" },
          { value: "SF", label: "Start-to-Finish (SF)" },
        ],
      },
      { name: "lag_days", label: "Lag (working days, may be negative)", type: "number", min: -3650, max: 3650, step: "1" },
      {
        name: "lag_calendar_id",
        label: "Lag calendar",
        type: "select",
        options: [
          { value: "", label: "Predecessor calendar" },
          ...(ctx.calendars || []).map((cal) => ({ value: cal.id, label: cal.name })),
        ],
        span: 2,
      },
    ],
    values: {
      predecessor_id: relationship?.predecessor_id || predecessorId || activities[0]?.id || "",
      successor_id: relationship?.successor_id || successorId || activities[1]?.id || activities[0]?.id || "",
      rel_type: relationship?.rel_type || "FS",
      lag_days: relationship?.lag_days ?? 0,
      lag_calendar_id: relationship?.lag_calendar_id || "",
    },
    submitLabel: editing ? "Save relationship" : "Add relationship",
    onSubmit: async (raw) => {
      const payload = {
        rel_type: raw.rel_type || "FS",
        lag_days: Number(raw.lag_days || 0),
        lag_calendar_id: raw.lag_calendar_id || null,
      };
      if (!editing) {
        payload.predecessor_id = raw.predecessor_id;
        payload.successor_id = raw.successor_id;
        await planApi.createRelationship(ctx.pid, payload);
        toast("Relationship created and schedule recalculated");
      } else {
        // PATCH accepts lag_calendar_id=null to clear.
        await planApi.updateRelationship(relationship.id, payload);
        toast("Relationship updated and schedule recalculated");
      }
      await ctx.reload();
      if (onDone) await onDone();
      else ctx.renderTab();
      return true;
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Export helpers used by multiple views                                      */
/* -------------------------------------------------------------------------- */
export function downloadButton({ label, iconName = "download", attrs = "", cls = "btn btn-secondary btn-sm" }) {
  return `<button type="button" class="${cls}" ${attrs}>${icon(iconName)} ${esc(label)}</button>`;
}

export function toastError(error) {
  toast(error?.message || "Something went wrong", "error");
}

export {
  apiDelete,
  apiGet,
  apiPatch,
  apiPost,
  download,
  esc,
  fmtDate,
  fmtDateTime,
  money,
  number,
  pct,
  timeAgo,
  truncate,
  confirmDialog,
  emptyState,
  formModal,
  openModal,
  spinner,
  toast,
  icon,
  can,
  state,
};
