const TOKEN_KEY = "bp_token";
const COMPANY_KEY = "bp_company";

export const state = {
  token: localStorage.getItem(TOKEN_KEY) || "",
  companyId: localStorage.getItem(COMPANY_KEY) || "",
  me: null,
  pendingApprovals: 0,
  sidebarOpen: false,
};

export function saveSession(token, companyId) {
  state.token = token || "";
  state.companyId = companyId || "";
  if (state.token) localStorage.setItem(TOKEN_KEY, state.token);
  else localStorage.removeItem(TOKEN_KEY);
  if (state.companyId) localStorage.setItem(COMPANY_KEY, state.companyId);
  else localStorage.removeItem(COMPANY_KEY);
}

export function clearSession() {
  state.token = "";
  state.companyId = "";
  state.me = null;
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(COMPANY_KEY);
}

export function setCompany(companyId) {
  state.companyId = companyId;
  if (companyId) localStorage.setItem(COMPANY_KEY, companyId);
  else localStorage.removeItem(COMPANY_KEY);
}

export function can(permission) {
  return Boolean(state.me && state.me.permissions && state.me.permissions.includes(permission));
}

export function activeCompany() {
  return state.me?.active_company || null;
}

export function currency() {
  return activeCompany()?.currency || "USD";
}

export function currentUser() {
  return state.me?.user || null;
}
