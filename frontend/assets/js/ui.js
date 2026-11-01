import { esc } from "./format.js";
import { icon } from "./icons.js";

/* -------------------------------------------------------------------------- */
/* Toasts                                                                     */
/* -------------------------------------------------------------------------- */
export function toast(message, type = "success") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  const element = document.createElement("div");
  element.className = `toast ${type}`;
  element.innerHTML = `
    <span class="toast-icon">${icon(type === "error" ? "alert" : "check")}</span>
    <span>${esc(message)}</span>`;
  root.appendChild(element);
  setTimeout(() => {
    element.style.opacity = "0";
    element.style.transform = "translateY(6px)";
    element.style.transition = "opacity 200ms ease, transform 200ms ease";
    setTimeout(() => element.remove(), 220);
  }, 4200);
}

/* -------------------------------------------------------------------------- */
/* Modal primitives                                                           */
/* -------------------------------------------------------------------------- */
let openModals = 0;

function lockScroll() {
  openModals += 1;
  document.body.style.overflow = "hidden";
}

function unlockScroll() {
  openModals = Math.max(0, openModals - 1);
  if (openModals === 0) document.body.style.overflow = "";
}

export function openModal({ title, subtitle = "", body = "", footer = "", size = "", onMount }) {
  const root = document.getElementById("modal-root");
  const wrapper = document.createElement("div");
  wrapper.className = "modal-backdrop";
  const sizeClass = size === "wide" ? "wide" : size === "extra-wide" ? "extra-wide" : "";
  wrapper.innerHTML = `
    <div class="modal ${sizeClass}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal-head">
        <div class="grow">
          <h2>${esc(title)}</h2>
          ${subtitle ? `<p>${esc(subtitle)}</p>` : ""}
        </div>
        <button type="button" class="modal-close" data-modal-close aria-label="Close">${icon("close")}</button>
      </div>
      <div class="modal-body">${body}</div>
      ${footer ? `<div class="modal-foot">${footer}</div>` : ""}
    </div>`;
  root.appendChild(wrapper);
  lockScroll();

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    wrapper.remove();
    unlockScroll();
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
  };
  document.addEventListener("keydown", onKey);
  wrapper.addEventListener("click", (event) => {
    if (event.target === wrapper) close();
    if (event.target.closest("[data-modal-close]")) close();
  });

  const api = {
    close,
    wrapper,
    modal: wrapper.querySelector(".modal"),
    body: wrapper.querySelector(".modal-body"),
    footer: wrapper.querySelector(".modal-foot"),
    error(message) {
      const box = wrapper.querySelector(".modal-error");
      if (box) {
        box.textContent = message;
        box.classList.remove("hidden");
      }
    },
  };
  if (onMount) onMount(api);
  return api;
}

/* -------------------------------------------------------------------------- */
/* Form modal                                                                 */
/* -------------------------------------------------------------------------- */
function optionsMarkup(options, selected) {
  return (options || [])
    .map((option) => {
      const value = typeof option === "object" ? option.value : option;
      const label = typeof option === "object" ? option.label : option;
      return `<option value="${esc(value)}" ${String(value) === String(selected) ? "selected" : ""}>${esc(label)}</option>`;
    })
    .join("");
}

function fieldMarkup(field, value) {
  const id = `field-${field.name}-${Math.random().toString(36).slice(2, 7)}`;
  const span = field.span === 2 ? "span-2" : "";
  const required = field.required ? "required" : "";
  const placeholder = field.placeholder ? `placeholder="${esc(field.placeholder)}"` : "";
  const hint = field.hint ? `<span class="field-hint">${esc(field.hint)}</span>` : "";
  const current = value === undefined || value === null ? field.default ?? "" : value;
  let control = "";

  if (field.type === "textarea") {
    control = `<textarea class="textarea" id="${id}" name="${field.name}" ${required} ${placeholder} rows="${field.rows || 3}">${esc(current)}</textarea>`;
  } else if (field.type === "select") {
    control = `<select class="select" id="${id}" name="${field.name}" ${required}>${optionsMarkup(field.options, current)}</select>`;
  } else if (field.type === "checkbox") {
    return `<div class="field ${span}">
      <label class="check-row" for="${id}">
        <input type="checkbox" id="${id}" name="${field.name}" ${current ? "checked" : ""} />
        <span>${esc(field.label)}</span>
      </label>
      ${hint}
    </div>`;
  } else if (field.type === "file") {
    control = `<input class="input" type="file" id="${id}" name="${field.name}" ${field.accept ? `accept="${esc(field.accept)}"` : ""} />`;
  } else {
    const type = field.type || "text";
    const min = field.min !== undefined ? `min="${field.min}"` : "";
    const max = field.max !== undefined ? `max="${field.max}"` : "";
    const step = field.step !== undefined ? `step="${field.step}"` : "";
    const autocomplete = field.autocomplete ? `autocomplete="${esc(field.autocomplete)}"` : "";
    control = `<input class="input" type="${type}" id="${id}" name="${field.name}" value="${esc(current)}" ${required} ${placeholder} ${min} ${max} ${step} ${autocomplete} />`;
  }

  return `<div class="field ${span}">
    <label for="${id}">${esc(field.label)}${field.required ? '<span class="req">*</span>' : ""}</label>
    ${control}
    ${hint}
  </div>`;
}

function collect(form) {
  const values = {};
  form.querySelectorAll("[name]").forEach((input) => {
    const name = input.name;
    if (input.type === "checkbox") {
      values[name] = input.checked;
      return;
    }
    let value = input.value;
    if ((input.type === "number" || input.type === "date" || input.type === "email") && value === "") {
      value = null;
    }
    values[name] = value;
  });
  return values;
}

export function formModal({
  title,
  subtitle = "",
  fields = [],
  values = {},
  submitLabel = "Save",
  cancelLabel = "Cancel",
  onSubmit,
  size = "",
  extraHtml = "",
  mount,
}) {
  const fieldsHtml = fields.map((field) => fieldMarkup(field, values[field.name])).join("");
  const body = `
    <form id="modal-form" novalidate>
      <div class="modal-body">
        <div class="modal-error hidden"></div>
        <div class="form-grid">${fieldsHtml}</div>
        ${extraHtml}
      </div>
    </form>`;

  const modal = openModal({
    title,
    subtitle,
    body,
    size,
    footer: `
      <button type="button" class="btn btn-secondary" data-cancel>${esc(cancelLabel)}</button>
      <button type="submit" form="modal-form" class="btn btn-primary" data-submit>${esc(submitLabel)}</button>`,
    onMount: (api) => {
      const form = api.wrapper.querySelector("#modal-form");
      const submitButton = api.wrapper.querySelector("[data-submit]");
      api.wrapper.querySelector("[data-cancel]")?.addEventListener("click", api.close);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const errorBox = api.wrapper.querySelector(".modal-error");
        errorBox.classList.add("hidden");
        if (!form.reportValidity()) return;
        const data = collect(form);
        const original = submitButton.textContent;
        submitButton.disabled = true;
        submitButton.textContent = "Working…";
        try {
          const result = await onSubmit(data, api);
          if (result !== false) api.close();
        } catch (error) {
          errorBox.textContent = error.message || "Something went wrong";
          errorBox.classList.remove("hidden");
        } finally {
          submitButton.disabled = false;
          submitButton.textContent = original;
        }
      });
      if (mount) mount(api, form);
    },
  });
  return modal;
}

/* -------------------------------------------------------------------------- */
/* Confirm dialog                                                             */
/* -------------------------------------------------------------------------- */
export function confirmDialog({
  title = "Are you sure?",
  message = "",
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
}) {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    const modal = openModal({
      title,
      body: `<p class="muted" style="font-size:13px;line-height:1.6">${esc(message)}</p>`,
      footer: `
        <button type="button" class="btn btn-secondary" data-cancel>${esc(cancelLabel)}</button>
        <button type="button" class="btn ${danger ? "btn-danger" : "btn-primary"}" data-confirm>${esc(confirmLabel)}</button>`,
      onMount: (api) => {
        api.wrapper.querySelector("[data-cancel]").addEventListener("click", () => {
          finish(false);
          api.close();
        });
        api.wrapper.querySelector("[data-confirm]").addEventListener("click", () => {
          finish(true);
          api.close();
        });
        api.wrapper.addEventListener("click", (event) => {
          if (event.target === api.wrapper) finish(false);
        });
        document.addEventListener(
          "keydown",
          (event) => {
            if (event.key === "Escape") finish(false);
          },
          { once: true }
        );
      },
    });
    modal.wrapper.addEventListener("DOMNodeRemoved", () => finish(false));
  });
}

/* -------------------------------------------------------------------------- */
/* Helpers                                                                    */
/* -------------------------------------------------------------------------- */
export function emptyState(iconName, title, text, actionHtml = "") {
  return `<div class="empty">
    <div class="empty-icon">${icon(iconName)}</div>
    <h3>${esc(title)}</h3>
    <p>${esc(text)}</p>
    ${actionHtml}
  </div>`;
}

export function avatar(name, variant = "") {
  const letters = String(name || "?")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] || "")
    .join("")
    .toUpperCase();
  return `<span class="avatar ${variant}" title="${esc(name)}">${esc(letters)}</span>`;
}

export function debounce(fn, wait = 280) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

export function query(params) {
  const search = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") search.set(key, value);
  });
  const result = search.toString();
  return result ? `?${result}` : "";
}

export function pageActions(buttons) {
  return `<div class="page-actions">${buttons.join("")}</div>`;
}

export function spinner(label = "Loading…") {
  return `<div class="empty"><div class="skeleton" style="width:120px;height:10px;margin:0 auto 10px"></div><p>${esc(label)}</p></div>`;
}

export function bindSearch(input, callback) {
  if (!input) return;
  input.addEventListener(
    "input",
    debounce(() => callback(input.value.trim()), 260)
  );
}
