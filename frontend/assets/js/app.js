import { apiPost, setUnauthorizedHandler } from "./api.js";
import { can, clearSession, state } from "./store.js";
import {
  applyAuth,
  logout,
  navigate,
  refreshApprovalBadge,
  refreshMe,
  rerender,
  setRerender,
  switchCompany,
} from "./runtime.js";
import { badge, esc, fmtDate, roleLabel } from "./format.js";
import { icon } from "./icons.js";
import { formModal, openModal, toast } from "./ui.js";

import * as authView from "./views/auth.js";
import * as dashboardView from "./views/dashboard.js";
import * as projectsView from "./views/projects.js";
import * as projectView from "./views/project.js";
import * as tasksView from "./views/tasks.js";
import * as financeView from "./views/finance.js";
import * as suppliersView from "./views/suppliers.js";
import * as procurementView from "./views/procurement.js";
import * as approvalsView from "./views/approvals.js";
import * as siteReportsView from "./views/siteReports.js";
import * as documentsView from "./views/documents.js";
import * as reportsView from "./views/reports.js";
import * as teamView from "./views/team.js";
import * as settingsView from "./views/settings.js";
import * as planningView from "./views/planning/index.js";

const PLANNING_NAV_COLLAPSED_KEY = "bp_nav_planning_collapsed";

const PLANNING_TABS = [
  { tab: "dashboard", label: "Planning Dashboard", icon: "planning" },
  { tab: "wbs", label: "WBS", icon: "wbs" },
  { tab: "activities", label: "Activities", icon: "activity" },
  { tab: "gantt", label: "Gantt Chart", icon: "gantt" },
  { tab: "relationships", label: "Relationships", icon: "link" },
  { tab: "critical-path", label: "Critical Path", icon: "critical" },
  { tab: "baselines", label: "Baselines", icon: "baseline" },
  { tab: "progress", label: "Progress", icon: "progress" },
  { tab: "resources", label: "Resources", icon: "resources" },
  { tab: "cost-loading", label: "Cost Loading", icon: "cost" },
  { tab: "evm", label: "EVM", icon: "evm" },
  { tab: "delay-analysis", label: "Delay Analysis", icon: "delay" },
  { tab: "scenarios", label: "What-if Scenarios", icon: "scenario" },
  { tab: "reports", label: "Reports", icon: "report" },
];

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { path: "dashboard", label: "Dashboard", icon: "dashboard", permission: "projects.read" },
      { path: "projects", label: "Projects", icon: "projects", permission: "projects.read" },
      { path: "tasks", label: "Tasks", icon: "tasks", permission: "tasks.read" },
      {
        path: "site-reports",
        label: "Site reports",
        icon: "site",
        permission: "site_reports.read",
      },
    ],
  },
  {
    label: "Planning & Scheduling",
    key: "planning",
    collapsible: true,
    items: PLANNING_TABS.map((item) => ({
      ...item,
      path: "planning",
      permission: "planning.read",
    })),
  },
  {
    label: "Commercial",
    items: [
      { path: "finance", label: "Finance", icon: "finance", permission: "finance.read" },
      {
        path: "procurement",
        label: "Procurement",
        icon: "procurement",
        permission: "procurement.read",
      },
      { path: "suppliers", label: "Suppliers", icon: "suppliers", permission: "suppliers.read" },
      {
        path: "approvals",
        label: "Approvals",
        icon: "approvals",
        permission: "approvals.read",
        badge: true,
      },
    ],
  },
  {
    label: "Company",
    items: [
      { path: "documents", label: "Documents", icon: "documents", permission: "documents.read" },
      { path: "reports", label: "Reports & exports", icon: "charts", permission: "reports.read" },
      { path: "team", label: "Team & access", icon: "users", permission: "users.read" },
      { path: "settings", label: "Settings", icon: "settings", permission: "company.read" },
    ],
  },
];

const ROUTES = {
  login: { title: "Sign in", public: true, render: authView.renderLogin },
  register: { title: "Create workspace", public: true, render: authView.renderRegister },
  "accept-invite": { title: "Accept invitation", public: true, render: authView.renderAcceptInvite },
  dashboard: { title: "Dashboard", render: dashboardView.render, permission: "projects.read" },
  projects: { title: "Projects", render: projectsView.render, permission: "projects.read" },
  tasks: { title: "Tasks", render: tasksView.render, permission: "tasks.read" },
  finance: { title: "Finance", render: financeView.render, permission: "finance.read" },
  suppliers: { title: "Suppliers", render: suppliersView.render, permission: "suppliers.read" },
  procurement: {
    title: "Procurement",
    render: procurementView.render,
    permission: "procurement.read",
  },
  approvals: { title: "Approvals", render: approvalsView.render, permission: "approvals.read" },
  planning: {
    title: "Planning & Scheduling",
    render: planningView.render,
    permission: "planning.read",
  },
  "site-reports": {
    title: "Site reports",
    render: siteReportsView.render,
    permission: "site_reports.read",
  },
  documents: { title: "Documents", render: documentsView.render, permission: "documents.read" },
  reports: { title: "Reports & exports", render: reportsView.render, permission: "reports.read" },
  team: { title: "Team & access", render: teamView.render, permission: "users.read" },
  settings: { title: "Settings", render: settingsView.render, permission: "company.read" },
};

let cleanup = null;
let shellAbort = null;
let renderToken = 0;

function parseRoute() {
  const raw = window.location.hash.replace(/^#\/?/, "") || "dashboard";
  const [pathPart, queryString = ""] = raw.split("?");
  const parts = pathPart.split("/").filter(Boolean);
  const query = new URLSearchParams(queryString);
  if (!parts.length) return { name: "dashboard", parts, query, params: {} };
  if (parts[0] === "projects" && parts[1]) {
    return {
      name: "project-detail",
      parts,
      query,
      params: { id: parts[1], tab: parts[2] || "overview" },
      title: "Project",
      permission: "projects.read",
    };
  }
  if (parts[0] === "planning") {
    const requestedTab = parts[1] || "dashboard";
    const tab = PLANNING_TABS.some((item) => item.tab === requestedTab) ? requestedTab : "dashboard";
    return {
      ...ROUTES.planning,
      name: "planning",
      parts,
      query,
      params: { tab },
    };
  }
  const name = parts[0];
  const route = ROUTES[name] || { title: "Not found", missing: true };
  return { name, parts, query, params: {}, ...route };
}

function isPublicRoute() {
  const route = parseRoute();
  return Boolean(route.public);
}

/* -------------------------------------------------------------------------- */
/* Shell                                                                      */
/* -------------------------------------------------------------------------- */
function navMarkup(route) {
  const groupMarkup = NAV_GROUPS.map((group) => {
    const items = group.items.filter((item) => can(item.permission));
    if (!items.length) return "";
    const activeTab = route.params?.tab || "dashboard";
    const planningActive = route.name === "planning";
    let collapsed = false;
    if (group.collapsible) {
      try {
        collapsed = !planningActive && localStorage.getItem(PLANNING_NAV_COLLAPSED_KEY) === "1";
      } catch {
        collapsed = false;
      }
    }
    const links = items
      .map((item) => {
        const active =
          route.name === item.path && !group.collapsible
            ? true
            : group.collapsible && planningActive
              ? activeTab === item.tab
              : route.name === item.path ||
                (item.path === "projects" && route.name === "project-detail");
        const href = group.collapsible ? `#/planning/${item.tab}` : `#/${item.path}`;
        return `<a class="nav-link ${active ? "active" : ""}" href="${href}">
            ${icon(item.icon)}
            <span>${esc(item.label)}</span>
            ${
              item.badge
                ? `<span class="nav-badge ${state.pendingApprovals ? "" : "hidden"}" data-approval-badge>${state.pendingApprovals}</span>`
                : ""
            }
          </a>`;
      })
      .join("");
    if (group.collapsible) {
      return `<div class="nav-group nav-group-collapsible ${collapsed ? "collapsed" : ""}" data-nav-group="${esc(group.key || group.label)}">
        <button type="button" class="nav-label nav-label-toggle" data-nav-toggle="${esc(group.key || group.label)}" aria-expanded="${collapsed ? "false" : "true"}">
          <span>${esc(group.label)}</span>${icon("chevronDown")}
        </button>
        <div class="nav-group-items">${links}</div>
      </div>`;
    }
    return `<div class="nav-group">
      <div class="nav-label">${esc(group.label)}</div>
      ${links}
    </div>`;
  }).join("");
  return groupMarkup || `<div class="empty small">No modules enabled for your role.</div>`;
}

function shellMarkup(route) {
  const me = state.me;
  const company = me.active_company;
  const user = me.user;
  const initials = user.full_name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
  const contextLabel = route.name === "project-detail" ? "Projects" : route.title;

  return `<div class="app-shell">
    <div class="sidebar-backdrop" id="sidebar-backdrop"></div>
    <aside class="sidebar" id="sidebar">
      <div class="sidebar-head">
        <a class="brand" href="#/dashboard">
          <span class="brand-mark">${icon("building")}</span>
          <span><span class="brand-name">BuildPilot</span><span class="brand-sub">Construction control</span></span>
        </a>
        <button class="sidebar-close" id="sidebar-close" aria-label="Close navigation">${icon("close")}</button>
      </div>
      <div class="company-switch-wrap">
        <button class="company-switch" id="company-switch" aria-haspopup="true" aria-expanded="false">
          <span class="company-avatar">${esc((company?.name || "C").slice(0, 1).toUpperCase())}</span>
          <span class="company-name">${esc(company?.name || "Company")}</span>
          ${icon("chevronDown")}
        </button>
        <div class="company-menu hidden" id="company-menu">
          ${(me.memberships || [])
            .map(
              (membership) => `<button type="button" data-company-id="${esc(membership.company_id)}" class="${membership.company_id === company?.id ? "active" : ""}">
                <span class="company-avatar">${esc(membership.company_name.slice(0, 1).toUpperCase())}</span>
                <span class="grow">${esc(membership.company_name)}<br /><span class="small muted">${esc(roleLabel(membership.role))}</span></span>
                ${membership.company_id === company?.id ? icon("check") : ""}
              </button>`
            )
            .join("")}
        </div>
      </div>
      <nav class="nav" aria-label="Main navigation">${navMarkup(route)}</nav>
      <div class="sidebar-foot">
        <button class="user-chip" id="account-button">
          <span class="avatar amber">${esc(initials)}</span>
          <span class="meta">
            <span class="name">${esc(user.full_name)}</span>
            <span class="role">${esc(roleLabel(me.role))}</span>
          </span>
          ${icon("chevronRight")}
        </button>
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <button class="menu-toggle" id="menu-toggle" aria-label="Open navigation">${icon("menu")}</button>
        <div class="topbar-context">
          <strong>${esc(company?.name || "")}</strong>
          <span class="sep">/</span>
          <span>${esc(contextLabel)}</span>
        </div>
        <div class="topbar-right">
          <span class="status-pill">Secure session</span>
          <span class="small muted" style="display:none" id="topbar-date">${fmtDate(new Date().toISOString())}</span>
          <button class="icon-btn" id="topbar-account" aria-label="Account">${icon("users")}</button>
        </div>
      </header>
      <main class="content" id="content"></main>
    </div>
  </div>`;
}

function bindShell() {
  shellAbort?.abort();
  shellAbort = new AbortController();
  const { signal } = shellAbort;
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggle = () => {
    sidebar?.classList.toggle("open");
    backdrop?.classList.toggle("open");
  };
  document.getElementById("menu-toggle")?.addEventListener("click", toggle, { signal });
  document.getElementById("sidebar-close")?.addEventListener("click", toggle, { signal });
  backdrop?.addEventListener("click", toggle, { signal });
  document.querySelectorAll(".nav-link").forEach((link) =>
    link.addEventListener("click", () => {
      sidebar?.classList.remove("open");
      backdrop?.classList.remove("open");
    }, { signal })
  );
  document.querySelectorAll("[data-nav-toggle]").forEach((button) =>
    button.addEventListener("click", () => {
      const group = button.closest(".nav-group");
      if (!group) return;
      const collapsed = group.classList.toggle("collapsed");
      button.setAttribute("aria-expanded", collapsed ? "false" : "true");
      try {
        localStorage.setItem(PLANNING_NAV_COLLAPSED_KEY, collapsed ? "1" : "0");
      } catch {
        /* ignore */
      }
    }, { signal })
  );

  const switchButton = document.getElementById("company-switch");
  const menu = document.getElementById("company-menu");
  switchButton?.addEventListener("click", (event) => {
    event.stopPropagation();
    menu?.classList.toggle("hidden");
    switchButton.setAttribute("aria-expanded", menu && !menu.classList.contains("hidden") ? "true" : "false");
  }, { signal });
  document.addEventListener(
    "click",
    (event) => {
      if (menu && !menu.classList.contains("hidden") && !event.target.closest(".company-switch-wrap")) {
        menu.classList.add("hidden");
      }
    },
    { signal }
  );
  menu?.querySelectorAll("[data-company-id]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (button.dataset.companyId === state.companyId) return;
      try {
        await switchCompany(button.dataset.companyId);
      } catch (error) {
        toast(error.message, "error");
      }
    }, { signal });
  });

  document.getElementById("account-button")?.addEventListener("click", showAccount, { signal });
  document.getElementById("topbar-account")?.addEventListener("click", showAccount, { signal });
}

function showAccount() {
  const me = state.me;
  const user = me.user;
  const modal = openModal({
    title: "Your account",
    subtitle: "Profile and workspace access",
    body: `
      <div class="row" style="gap:14px;margin-bottom:20px">
        <span class="avatar amber" style="width:48px;height:48px;font-size:16px">${esc(user.full_name.slice(0, 2).toUpperCase())}</span>
        <div class="grow">
          <div class="strong" style="font-size:15px">${esc(user.full_name)}</div>
          <div class="muted small">${esc(user.email)}</div>
        </div>
        ${badge(me.role, roleLabel(me.role))}
      </div>
      <dl class="detail-list">
        <div class="detail-row"><dt>Company</dt><dd>${esc(me.active_company?.name || "—")}</dd></div>
        <div class="detail-row"><dt>Role</dt><dd>${esc(roleLabel(me.role))}</dd></div>
        <div class="detail-row"><dt>Member since</dt><dd>${fmtDate(user.created_at)}</dd></div>
        <div class="detail-row"><dt>Session</dt><dd>JWT · expires in 12 hours</dd></div>
      </dl>`,
    footer: `
      <button type="button" class="btn btn-secondary" data-password>Change password</button>
      <button type="button" class="btn btn-danger" data-signout>Sign out</button>`,
    onMount: (api) => {
      api.wrapper.querySelector("[data-signout]").addEventListener("click", () => {
        api.close();
        logout();
      });
      api.wrapper.querySelector("[data-password]").addEventListener("click", () => {
        api.close();
        changePassword();
      });
    },
  });
  return modal;
}

function changePassword() {
  formModal({
    title: "Change password",
    subtitle: "Changing your password signs out all other sessions.",
    fields: [
      {
        name: "current_password",
        label: "Current password",
        type: "password",
        required: true,
        autocomplete: "current-password",
        span: 2,
      },
      {
        name: "new_password",
        label: "New password",
        type: "password",
        required: true,
        min: 10,
        autocomplete: "new-password",
        hint: "At least 10 characters.",
        span: 2,
      },
      {
        name: "confirm_password",
        label: "Confirm new password",
        type: "password",
        required: true,
        autocomplete: "new-password",
        span: 2,
      },
    ],
    submitLabel: "Update password",
    onSubmit: async (values) => {
      if (values.new_password !== values.confirm_password) {
        throw new Error("New password and confirmation do not match");
      }
      const data = await apiPost("/auth/change-password", {
        current_password: values.current_password,
        new_password: values.new_password,
      });
      await applyAuth(data);
      toast("Password updated. Other sessions have been signed out.");
      rerender();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Rendering                                                                  */
/* -------------------------------------------------------------------------- */
function noAccess(route) {
  return `<div class="no-access">
    <div class="empty-icon">${icon("lock")}</div>
    <h1 class="page-title">Access restricted</h1>
    <p class="page-sub" style="margin:8px auto 18px">Your role does not include access to ${esc(route.title)}. Ask a company owner or administrator if you need this permission.</p>
    <a class="btn btn-primary" href="#/dashboard">Back to dashboard</a>
  </div>`;
}

function errorPanel(error) {
  return `<div class="no-access">
    <div class="empty-icon" style="background:var(--red-soft);color:var(--red)">${icon("alert")}</div>
    <h1 class="page-title">Something went wrong</h1>
    <p class="page-sub" style="margin:8px auto 18px">${esc(error.message || "Unexpected error")}</p>
    <button class="btn btn-primary" data-retry>Try again</button>
  </div>`;
}

async function render() {
  const token = ++renderToken;
  const route = parseRoute();
  const root = document.getElementById("app");

  if (cleanup) {
    try {
      cleanup();
    } catch {
      /* ignore */
    }
    cleanup = null;
  }

  if (route.public) {
    shellAbort?.abort();
    if (state.me && (route.name === "login" || route.name === "register")) {
      navigate("dashboard");
      return;
    }
    root.innerHTML = "";
    document.title = `${route.title} · BuildPilot`;
    try {
      await route.render(root, route.query);
    } catch (error) {
      root.innerHTML = errorPanel(error);
    }
    return;
  }

  if (!state.token || !state.me) {
    navigate("login");
    return;
  }

  if (route.missing) {
    root.innerHTML = `<div class="no-access"><div class="empty-icon">${icon("search")}</div><h1 class="page-title">Page not found</h1><p class="page-sub" style="margin:8px auto 18px">The page you requested does not exist.</p><a class="btn btn-primary" href="#/dashboard">Back to dashboard</a></div>`;
    return;
  }

  const target = route.name === "project-detail" ? { title: "Project", permission: "projects.read" } : ROUTES[route.name];
  if (target?.permission && !can(target.permission)) {
    root.innerHTML = shellMarkup(route).replace(
      '<main class="content" id="content"></main>',
      `<main class="content" id="content">${noAccess(target)}</main>`
    );
    bindShell();
    return;
  }

  root.innerHTML = shellMarkup(route);
  bindShell();
  const content = document.getElementById("content");
  document.title = `${route.name === "project-detail" ? "Project" : target?.title || "BuildPilot"} · BuildPilot`;

  try {
    if (route.name === "project-detail") {
      cleanup = await projectView.render(content, route.params);
    } else {
      cleanup = await target.render(content, route.params);
    }
    if (token !== renderToken) return;
  } catch (error) {
    if (error.status === 401) return;
    content.innerHTML = errorPanel(error);
    content.querySelector("[data-retry]")?.addEventListener("click", rerender);
  }
  refreshApprovalBadge();

  content.querySelectorAll("[data-nav]").forEach((element) => {
    element.addEventListener("click", () => navigate(element.dataset.nav));
  });
}

async function boot() {
  setRerender(render);
  setUnauthorizedHandler(() => {
    if (!state.token) return;
    clearSession();
    if (!isPublicRoute()) window.location.hash = "#/login";
  });
  if (state.token) {
    try {
      await refreshMe();
    } catch (error) {
      // Only discard the session when the token is actually rejected. A
      // transient network or server error must not sign the user out.
      if (error.status === 401 || error.status === 403) {
        clearSession();
      } else {
        document.getElementById("app").innerHTML = `<div class="no-access">
          <div class="empty-icon" style="background:var(--red-soft);color:var(--red)">${icon("alert")}</div>
          <h1 class="page-title">Cannot reach BuildPilot</h1>
          <p class="page-sub" style="margin:8px auto 18px">${esc(error.message || "The server did not respond.")}</p>
          <button class="btn btn-primary" id="boot-retry">Try again</button>
        </div>`;
        document.getElementById("boot-retry")?.addEventListener("click", () => window.location.reload());
        return;
      }
    }
  }
  window.addEventListener("hashchange", render);
  window.addEventListener("popstate", render);
  await render();
}

boot();
