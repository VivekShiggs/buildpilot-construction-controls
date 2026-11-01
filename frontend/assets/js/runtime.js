import { apiRequest } from "./api.js";
import { activeCompany, can, clearSession, saveSession, setCompany, state } from "./store.js";

let rerenderFn = null;

export function setRerender(fn) {
  rerenderFn = fn;
}

export function rerender() {
  if (rerenderFn) rerenderFn();
}

export function navigate(path, force = false) {
  const clean = String(path || "dashboard").replace(/^#?\/?/, "");
  const target = `#/${clean}`;
  if (window.location.hash === target) {
    if (force) rerender();
    else rerender();
    return;
  }
  window.location.hash = target;
}

export async function refreshMe() {
  try {
    state.me = await apiRequest("/auth/me");
  } catch (error) {
    if (error.status === 403 && state.companyId) {
      setCompany("");
      state.me = await apiRequest("/auth/me");
    } else {
      throw error;
    }
  }
  const memberships = state.me?.memberships || [];
  const stored = memberships.find((m) => m.company_id === state.companyId);
  if (!stored) {
    const fallback =
      state.me?.active_company?.id || memberships[0]?.company_id || "";
    setCompany(fallback);
  }
  return state.me;
}

export async function applyAuth(data) {
  saveSession(data.access_token, data.active_company_id || "");
  await refreshMe();
}

export async function switchCompany(companyId) {
  setCompany(companyId);
  await refreshMe();
  state.pendingApprovals = 0;
  rerender();
  refreshApprovalBadge();
}

export function logout() {
  clearSession();
  window.location.hash = "#/login";
}

export async function refreshApprovalBadge() {
  if (!state.token || !can("approvals.read")) return;
  try {
    const summary = await apiRequest("/approvals/summary");
    state.pendingApprovals = summary.actionable_for_me || 0;
  } catch {
    state.pendingApprovals = 0;
  }
  document.querySelectorAll("[data-approval-badge]").forEach((element) => {
    if (state.pendingApprovals > 0) {
      element.textContent = String(state.pendingApprovals);
      element.classList.remove("hidden");
    } else {
      element.classList.add("hidden");
    }
  });
}

export function currency() {
  return activeCompany()?.currency || "USD";
}

export function companyName() {
  return activeCompany()?.name || "Company";
}

export function userRole() {
  return state.me?.role || "";
}

export function userRoleLabel() {
  return state.me?.role_label || "";
}

export function themeColorForRole(role) {
  return {
    owner: "purple",
    admin: "purple",
    project_manager: "blue",
    finance: "teal",
    procurement: "amber",
    site_engineer: "green",
    viewer: "slate",
  }[role] || "slate";
}
