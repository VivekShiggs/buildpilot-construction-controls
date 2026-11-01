import { state } from "./store.js";

export class ApiError extends Error {
  constructor(message, status = 0, payload = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

function detailMessage(payload, fallback) {
  if (!payload) return fallback;
  if (typeof payload.detail === "string") return payload.detail;
  if (Array.isArray(payload.detail)) {
    return payload.detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc.filter((p) => p !== "body").join(".") : "";
        return `${loc ? `${loc}: ` : ""}${item.msg || "Invalid value"}`;
      })
      .join(" · ");
  }
  if (typeof payload === "string") return payload;
  return fallback;
}

export async function apiRequest(path, options = {}) {
  const { method = "GET", body, formData, headers = {}, raw = false } = options;
  const requestHeaders = { Accept: "application/json", ...headers };
  if (state.token) requestHeaders.Authorization = `Bearer ${state.token}`;
  if (state.companyId) requestHeaders["X-Company-Id"] = state.companyId;

  let requestBody;
  if (formData) {
    requestBody = formData;
  } else if (body !== undefined) {
    requestHeaders["Content-Type"] = "application/json";
    requestBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: requestHeaders,
      body: requestBody,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError("Network unavailable. Check that the BuildPilot server is running.", 0);
  }

  if (response.status === 401 && unauthorizedHandler) {
    unauthorizedHandler();
  }

  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      try {
        payload = await response.text();
      } catch {
        payload = null;
      }
    }
    throw new ApiError(
      detailMessage(payload, `Request failed (${response.status})`),
      response.status,
      payload
    );
  }

  if (raw) return response;
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) return response.json();
  return response.text();
}

export function apiGet(path) {
  return apiRequest(path);
}

export function apiPost(path, body) {
  return apiRequest(path, { method: "POST", body });
}

export function apiPatch(path, body) {
  return apiRequest(path, { method: "PATCH", body });
}

export function apiPut(path, body) {
  return apiRequest(path, { method: "PUT", body });
}

export function apiDelete(path) {
  return apiRequest(path, { method: "DELETE" });
}

export function apiUpload(path, formData) {
  return apiRequest(path, { method: "POST", formData });
}

export async function download(path, fallbackName = "download") {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (state.companyId) headers["X-Company-Id"] = state.companyId;
  const response = await fetch(`/api${path}`, { headers, credentials: "same-origin" });
  if (!response.ok) {
    let message = `Download failed (${response.status})`;
    try {
      const payload = await response.json();
      message = detailMessage(payload, message);
    } catch {
      /* ignore */
    }
    throw new ApiError(message, response.status);
  }
  const disposition = response.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match ? match[1] : fallbackName;
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
