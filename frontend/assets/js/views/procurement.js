import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, money, statusLabel, todayISO } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, openModal, spinner, toast } from "../ui.js";
import { loadProjects, pageHead, statusBadge } from "./shared.js";
import { bindLineItems, lineItemsMarkup, readLineItems } from "../lineitems.js";

const PR_STATUSES = ["draft", "submitted", "approved", "converted", "rejected", "cancelled"];
const LPO_STATUSES = ["draft", "submitted", "approved", "issued", "closed", "rejected", "cancelled"];

function approvalBadge(status) {
  if (!status) return `<span class="muted">—</span>`;
  return `<span class="badge badge-${esc(status)}">${esc(statusLabel(status))}</span>`;
}

/* -------------------------------------------------------------------------- */
/* Purchase request form                                                      */
/* -------------------------------------------------------------------------- */
export async function openPRModal(pr = null, { onDone = null, projectId = "" } = {}) {
  const projects = await loadProjects();
  if (!projects.length) {
    toast("Create a project before raising a purchase request", "error");
    return;
  }
  const currency = state.me?.active_company?.currency || "USD";
  const items = (pr?.items || []).map((item) => ({
    description: item.description,
    quantity: item.quantity,
    unit: item.unit,
    price: item.estimated_unit_price,
  }));

  formModal({
    title: pr ? "Edit purchase request" : "New purchase request",
    subtitle: pr ? pr.number : "Raise a request for materials, equipment or subcontract work.",
    size: "wide",
    fields: [
      ...(pr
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
      { name: "title", label: "Request title", required: true, span: 2, placeholder: "e.g. Reinforcement steel — level 2" },
      { name: "required_by", label: "Required by", type: "date" },
      { name: "justification", label: "Justification", type: "textarea", rows: 2, span: 2 },
    ],
    values: pr
      ? {
          title: pr.title,
          required_by: pr.required_by || "",
          justification: pr.justification || "",
        }
      : {
          project_id: projectId || projects[0].id,
          required_by: "",
          justification: "",
        },
    extraHtml: `<div class="split-label" style="margin-top:16px">Items</div>${lineItemsMarkup(items, "Est. rate", currency)}`,
    mount: (api, form) => bindLineItems(form, "Est. rate", currency),
    submitLabel: pr ? "Save request" : "Create request",
    onSubmit: async (values, api) => {
      const form = api.wrapper.querySelector("#modal-form");
      const rows = readLineItems(form).map((row) => ({
        description: row.description,
        unit: row.unit,
        quantity: row.quantity,
        estimated_unit_price: row.price,
      }));
      if (!rows.length) throw new Error("Add at least one item with a description and quantity");
      const payload = {
        title: values.title,
        required_by: values.required_by || null,
        justification: values.justification || "",
        items: rows,
      };
      if (pr) {
        await apiPatch(`/procurement/purchase-requests/${pr.id}`, payload);
        toast("Purchase request updated");
      } else {
        await apiPost("/procurement/purchase-requests", { ...payload, project_id: values.project_id });
        toast("Purchase request created as draft");
      }
      onDone?.();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* LPO form                                                                   */
/* -------------------------------------------------------------------------- */
export async function openLPOModal(lpo = null, { onDone = null, projectId = "" } = {}) {
  const [projects, supplierData] = await Promise.all([
    loadProjects(),
    apiGet("/suppliers?page_size=200&active=true").catch(() => ({ items: [] })),
  ]);
  const suppliers = supplierData.items || [];
  if (!projects.length) {
    toast("Create a project before raising an LPO", "error");
    return;
  }
  if (!suppliers.length) {
    toast("Add an active supplier before raising an LPO", "error");
    return;
  }
  const currency = state.me?.active_company?.currency || "USD";
  const items = (lpo?.items || []).map((item) => ({
    description: item.description,
    quantity: item.quantity,
    unit: item.unit,
    price: item.unit_price,
  }));

  formModal({
    title: lpo ? "Edit purchase order" : "New local purchase order",
    subtitle: lpo ? lpo.number : "Issue a priced order to a supplier.",
    size: "wide",
    fields: [
      ...(lpo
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
            },
          ]),
      {
        name: "supplier_id",
        label: "Supplier",
        type: "select",
        required: true,
        options: suppliers.map((supplier) => ({ value: supplier.id, label: supplier.name })),
      },
      { name: "title", label: "Order title", required: true, span: 2, placeholder: "e.g. Blockwork package — phase 1" },
      { name: "delivery_date", label: "Delivery date", type: "date" },
      { name: "tax_rate", label: "Tax / VAT %", type: "number", min: 0, max: 100, step: "0.01", default: lpo?.tax_rate ?? 0 },
      { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
    ],
    values: lpo
      ? {
          supplier_id: lpo.supplier_id,
          title: lpo.title,
          delivery_date: lpo.delivery_date || "",
          tax_rate: lpo.tax_rate,
          notes: lpo.notes || "",
        }
      : {
          project_id: projectId || projects[0].id,
          supplier_id: suppliers[0].id,
          delivery_date: "",
          tax_rate: 0,
          notes: "",
        },
    extraHtml: `<div class="split-label" style="margin-top:16px">Order items</div>${lineItemsMarkup(items, "Unit price", currency)}`,
    mount: (api, form) => bindLineItems(form, "Unit price", currency),
    submitLabel: lpo ? "Save order" : "Create order",
    onSubmit: async (values, api) => {
      const form = api.wrapper.querySelector("#modal-form");
      const rows = readLineItems(form).map((row) => ({
        description: row.description,
        unit: row.unit,
        quantity: row.quantity,
        unit_price: row.price,
      }));
      if (!rows.length) throw new Error("Add at least one item with a description and quantity");
      const payload = {
        supplier_id: values.supplier_id,
        title: values.title,
        delivery_date: values.delivery_date || null,
        tax_rate: Number(values.tax_rate || 0),
        notes: values.notes || "",
        items: rows,
      };
      if (lpo) {
        await apiPatch(`/procurement/lpos/${lpo.id}`, payload);
        toast("Purchase order updated");
      } else {
        await apiPost("/procurement/lpos", { ...payload, project_id: values.project_id });
        toast("Purchase order created as draft");
      }
      onDone?.();
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Detail modals                                                              */
/* -------------------------------------------------------------------------- */
function itemsTable(items, priceKey, currency) {
  return `<div class="table-wrap"><table class="table">
    <thead><tr><th>Description</th><th class="num">Qty</th><th>Unit</th><th class="num">Rate</th><th class="num">Amount</th></tr></thead>
    <tbody>${(items || [])
      .map(
        (item) => `<tr>
          <td class="title-cell">${esc(item.description)}</td>
          <td class="num">${esc(item.quantity)}</td>
          <td>${esc(item.unit)}</td>
          <td class="num">${esc(money(item[priceKey], currency))}</td>
          <td class="num">${esc(money(item.amount, currency))}</td>
        </tr>`
      )
      .join("")}</tbody>
  </table></div>`;
}

function openPRDetail(pr) {
  const currency = state.me?.active_company?.currency || "USD";
  openModal({
    title: `${pr.number} · ${pr.title}`,
    subtitle: `${pr.project_name} · raised ${fmtDate(pr.created_at)}`,
    size: "wide",
    body: `
      <div class="grid grid-2" style="margin-bottom:16px">
        <dl class="detail-list">
          <div class="detail-row"><dt>Status</dt><dd>${statusBadge(pr.status)}</dd></div>
          <div class="detail-row"><dt>Approval</dt><dd>${approvalBadge(pr.approval_status)}</dd></div>
          <div class="detail-row"><dt>Required by</dt><dd>${esc(pr.required_by ? fmtDate(pr.required_by) : "—")}</dd></div>
        </dl>
        <dl class="detail-list">
          <div class="detail-row"><dt>Items</dt><dd>${pr.item_count ?? (pr.items || []).length}</dd></div>
          <div class="detail-row"><dt>Estimated total</dt><dd>${esc(money(pr.total_amount, currency))}</dd></div>
          <div class="detail-row"><dt>Approved</dt><dd>${esc(pr.approved_at ? fmtDate(pr.approved_at) : "—")}</dd></div>
        </dl>
      </div>
      ${pr.justification ? `<div class="split-label">Justification</div><p class="small muted" style="line-height:1.65;margin-bottom:16px">${esc(pr.justification)}</p>` : ""}
      <div class="split-label">Requested items</div>
      ${itemsTable(pr.items, "estimated_unit_price", currency)}`,
    footer: `<button type="button" class="btn btn-secondary" data-close>Close</button>`,
    onMount: (api) => {
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
    },
  });
}

function openLPODetail(lpo) {
  const currency = state.me?.active_company?.currency || "USD";
  openModal({
    title: `${lpo.number} · ${lpo.title}`,
    subtitle: `${lpo.supplier_name} · ${lpo.project_name}`,
    size: "wide",
    body: `
      <div class="grid grid-2" style="margin-bottom:16px">
        <dl class="detail-list">
          <div class="detail-row"><dt>Status</dt><dd>${statusBadge(lpo.status)}</dd></div>
          <div class="detail-row"><dt>Approval</dt><dd>${approvalBadge(lpo.approval_status)}</dd></div>
          <div class="detail-row"><dt>Delivery</dt><dd>${esc(lpo.delivery_date ? fmtDate(lpo.delivery_date) : "—")}</dd></div>
        </dl>
        <dl class="detail-list">
          <div class="detail-row"><dt>Subtotal</dt><dd>${esc(money(lpo.subtotal, currency))}</dd></div>
          <div class="detail-row"><dt>Tax (${lpo.tax_rate}%)</dt><dd>${esc(money(lpo.tax_amount, currency))}</dd></div>
          <div class="detail-row"><dt>Total</dt><dd>${esc(money(lpo.total_amount, currency))}</dd></div>
        </dl>
      </div>
      ${lpo.notes ? `<div class="split-label">Notes</div><p class="small muted" style="line-height:1.65;margin-bottom:16px">${esc(lpo.notes)}</p>` : ""}
      <div class="split-label">Order items</div>
      ${itemsTable(lpo.items, "unit_price", currency)}`,
    footer: `<button type="button" class="btn btn-secondary" data-close>Close</button>`,
    onMount: (api) => {
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Actions                                                                    */
/* -------------------------------------------------------------------------- */
function openConvertModal(pr, onDone) {
  const suppliersPromise = apiGet("/suppliers?page_size=200&active=true").catch(() => ({ items: [] }));
  suppliersPromise.then((data) => {
    const suppliers = data.items || [];
    if (!suppliers.length) {
      toast("Add an active supplier before converting this request", "error");
      return;
    }
    formModal({
      title: "Convert to purchase order",
      subtitle: `${pr.number} · ${pr.title}`,
      fields: [
        {
          name: "supplier_id",
          label: "Supplier",
          type: "select",
          required: true,
          options: suppliers.map((supplier) => ({ value: supplier.id, label: supplier.name })),
          span: 2,
        },
        { name: "tax_rate", label: "Tax / VAT %", type: "number", min: 0, max: 100, step: "0.01", default: 0, span: 2 },
      ],
      values: { supplier_id: suppliers[0].id, tax_rate: 0 },
      submitLabel: "Create LPO",
      onSubmit: async (values) => {
        const params = new URLSearchParams({
          supplier_id: values.supplier_id,
          tax_rate: String(values.tax_rate || 0),
        });
        await apiPost(`/procurement/purchase-requests/${pr.id}/convert?${params.toString()}`);
        toast("Purchase request converted to an LPO");
        onDone?.();
      },
    });
  });
}

async function submitPR(pr, onDone) {
  try {
    const result = await apiPost(`/procurement/purchase-requests/${pr.id}/submit`);
    toast(result.status === "approved" ? "Request approved automatically" : "Request submitted for approval");
    onDone?.();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function submitLPO(lpo, onDone) {
  try {
    const result = await apiPost(`/procurement/lpos/${lpo.id}/submit`);
    toast(result.status === "approved" ? "Order approved automatically" : "Order submitted for approval");
    onDone?.();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function issueLPO(lpo, onDone) {
  try {
    await apiPost(`/procurement/lpos/${lpo.id}/issue`);
    toast("Purchase order issued · commitment recorded");
    onDone?.();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function cancelRecord(path, label, onDone) {
  const confirmed = await confirmDialog({
    title: `Cancel this ${label}?`,
    message: "The record will be marked cancelled. It stays in the audit history.",
    confirmLabel: `Cancel ${label}`,
    danger: true,
  });
  if (!confirmed) return;
  try {
    await apiPost(path);
    toast(`${label} cancelled`);
    onDone?.();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function deleteRecord(path, label, onDone) {
  const confirmed = await confirmDialog({
    title: `Delete this ${label}?`,
    message: "Only draft or rejected records can be deleted. This cannot be undone.",
    confirmLabel: `Delete ${label}`,
    danger: true,
  });
  if (!confirmed) return;
  try {
    await apiDelete(path);
    toast(`${label} deleted`);
    onDone?.();
  } catch (error) {
    toast(error.message, "error");
  }
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const store = {
    tab: "requests",
    requests: [],
    lpos: [],
    suppliers: [],
    projects: [],
  };
  const filters = {
    search: "",
    project_id: "",
    requestStatus: "",
    lpoStatus: "",
  };

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Commercial",
      title: "Procurement",
      sub: "Purchase requests, approvals and local purchase orders in one flow.",
      actions: [
        can("procurement.write")
          ? `<button class="btn btn-secondary" data-new-pr>${icon("plus")} Purchase request</button>
             <button class="btn btn-primary" data-new-lpo>${icon("plus")} New LPO</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="kpi-grid" id="procurement-kpis"></div>
    <div class="tabs" id="procurement-tabs">
      <button class="tab active" data-procurement-tab="requests">Purchase requests<span class="count" data-request-count>0</span></button>
      <button class="tab" data-procurement-tab="lpos">Purchase orders<span class="count" data-lpo-count>0</span></button>
    </div>
    <div id="procurement-body">${spinner("Loading procurement…")}</div>`;

  const kpis = container.querySelector("#procurement-kpis");
  const body = container.querySelector("#procurement-body");

  function paintKpis() {
    const openPRs = store.requests.filter((row) =>
      ["draft", "submitted", "approved"].includes(row.status)
    ).length;
    const liveLPOs = store.lpos.filter((row) =>
      ["draft", "submitted", "approved", "issued"].includes(row.status)
    ).length;
    const issuedValue = store.lpos
      .filter((row) => ["issued", "closed"].includes(row.status))
      .reduce((sum, row) => sum + Number(row.total_amount || 0), 0);
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon blue">${icon("package")}</span><span>Open requests</span></div><div class="kpi-value">${openPRs}</div><div class="kpi-foot">Draft to approved</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("procurement")}</span><span>Live orders</span></div><div class="kpi-value">${liveLPOs}</div><div class="kpi-foot">Drifting through to issued</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon teal">${icon("dollar")}</span><span>Issued value</span></div><div class="kpi-value">${money(issuedValue, currency, true)}</div><div class="kpi-foot">Committed to suppliers</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon purple">${icon("suppliers")}</span><span>Suppliers</span></div><div class="kpi-value">${store.suppliers.length}</div><div class="kpi-foot">Approved vendor list</div></div>`;
    container.querySelector("[data-request-count]").textContent = String(store.requests.length);
    container.querySelector("[data-lpo-count]").textContent = String(store.lpos.length);
  }

  function projectFilterMarkup(selected) {
    return `<select class="select" data-proc-project><option value="">All projects</option>${store.projects
      .map(
        (project) =>
          `<option value="${esc(project.id)}" ${selected === project.id ? "selected" : ""}>${esc(project.code)} — ${esc(project.name)}</option>`
      )
      .join("")}</select>`;
  }

  function requestRows() {
    return store.requests.filter((row) => {
      if (filters.project_id && row.project_id !== filters.project_id) return false;
      if (filters.requestStatus && row.status !== filters.requestStatus) return false;
      if (filters.search) {
        const haystack = `${row.number} ${row.title} ${row.project_name}`.toLowerCase();
        if (!haystack.includes(filters.search.toLowerCase())) return false;
      }
      return true;
    });
  }

  function requestTable() {
    const rows = requestRows();
    if (!rows.length) {
      return emptyState(
        "package",
        store.requests.length ? "No matching requests" : "No purchase requests yet",
        store.requests.length
          ? "Try clearing the filters."
          : "Raise a request when the site needs materials, equipment or subcontract work.",
        can("procurement.write")
          ? `<button class="btn btn-primary" data-new-pr>${icon("plus")} New request</button>`
          : ""
      );
    }
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Request</th><th>Project</th><th>Required by</th><th class="num">Items</th><th class="num">Estimated</th><th>Status</th><th>Approval</th><th class="actions">Actions</th></tr></thead>
      <tbody>${rows
        .map(
          (pr) => `<tr>
            <td><div class="title-cell">${esc(pr.number)} · ${esc(pr.title)}</div><div class="sub-cell">${esc(fmtDate(pr.created_at, "short"))}</div></td>
            <td>${esc(pr.project_name || "—")}</td>
            <td>${esc(pr.required_by ? fmtDate(pr.required_by, "short") : "—")}</td>
            <td class="num">${pr.item_count ?? (pr.items || []).length}</td>
            <td class="num">${esc(money(pr.total_amount, currency))}</td>
            <td>${statusBadge(pr.status)}</td>
            <td>${approvalBadge(pr.approval_status)}</td>
            <td class="actions">
              <button class="btn btn-sm btn-ghost" data-pr-view="${esc(pr.id)}" title="View">${icon("eye")}</button>
              ${
                can("procurement.write") && ["draft", "rejected"].includes(pr.status)
                  ? `<button class="btn btn-sm btn-ghost" data-pr-edit="${esc(pr.id)}" title="Edit">${icon("edit")}</button>
                     <button class="btn btn-sm btn-ghost" data-pr-submit="${esc(pr.id)}" title="Submit for approval">${icon("check")}</button>
                     <button class="btn btn-sm btn-ghost" data-pr-delete="${esc(pr.id)}" title="Delete">${icon("trash")}</button>`
                  : ""
              }
              ${
                can("procurement.write") && pr.status === "approved"
                  ? `<button class="btn btn-sm btn-success" data-pr-convert="${esc(pr.id)}">Convert</button>`
                  : ""
              }
              ${
                can("procurement.write") && !["converted", "cancelled"].includes(pr.status)
                  ? `<button class="btn btn-sm btn-ghost" data-pr-cancel="${esc(pr.id)}" title="Cancel">${icon("close")}</button>`
                  : ""
              }
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;
  }

  function lpoRows() {
    return store.lpos.filter((row) => {
      if (filters.project_id && row.project_id !== filters.project_id) return false;
      if (filters.lpoStatus && row.status !== filters.lpoStatus) return false;
      if (filters.search) {
        const haystack = `${row.number} ${row.title} ${row.supplier_name} ${row.project_name}`.toLowerCase();
        if (!haystack.includes(filters.search.toLowerCase())) return false;
      }
      return true;
    });
  }

  function lpoTable() {
    const rows = lpoRows();
    if (!rows.length) {
      return emptyState(
        "procurement",
        store.lpos.length ? "No matching purchase orders" : "No purchase orders yet",
        store.lpos.length
          ? "Try clearing the filters."
          : "Create an LPO directly or convert an approved purchase request.",
        can("procurement.write")
          ? `<button class="btn btn-primary" data-new-lpo>${icon("plus")} New LPO</button>`
          : ""
      );
    }
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Order</th><th>Supplier</th><th>Project</th><th>Delivery</th><th class="num">Total</th><th>Status</th><th>Approval</th><th class="actions">Actions</th></tr></thead>
      <tbody>${rows
        .map(
          (lpo) => `<tr>
            <td><div class="title-cell">${esc(lpo.number)} · ${esc(lpo.title)}</div><div class="sub-cell">${esc(fmtDate(lpo.created_at, "short"))}</div></td>
            <td>${esc(lpo.supplier_name || "—")}</td>
            <td>${esc(lpo.project_name || "—")}</td>
            <td>${esc(lpo.delivery_date ? fmtDate(lpo.delivery_date, "short") : "—")}</td>
            <td class="num">${esc(money(lpo.total_amount, currency))}</td>
            <td>${statusBadge(lpo.status)}</td>
            <td>${approvalBadge(lpo.approval_status)}</td>
            <td class="actions">
              <button class="btn btn-sm btn-ghost" data-lpo-view="${esc(lpo.id)}" title="View">${icon("eye")}</button>
              ${
                can("procurement.write") && ["draft", "rejected"].includes(lpo.status)
                  ? `<button class="btn btn-sm btn-ghost" data-lpo-edit="${esc(lpo.id)}" title="Edit">${icon("edit")}</button>
                     <button class="btn btn-sm btn-ghost" data-lpo-submit="${esc(lpo.id)}" title="Submit for approval">${icon("check")}</button>`
                  : ""
              }
              ${
                can("procurement.write") && lpo.status === "approved"
                  ? `<button class="btn btn-sm btn-success" data-lpo-issue="${esc(lpo.id)}">Issue</button>`
                  : ""
              }
              ${
                can("procurement.write") && !["issued", "closed", "cancelled"].includes(lpo.status)
                  ? `<button class="btn btn-sm btn-ghost" data-lpo-cancel="${esc(lpo.id)}" title="Cancel">${icon("close")}</button>`
                  : ""
              }
              ${
                can("procurement.write") && !["approved", "issued", "closed"].includes(lpo.status)
                  ? `<button class="btn btn-sm btn-ghost" data-lpo-delete="${esc(lpo.id)}" title="Delete">${icon("trash")}</button>`
                  : ""
              }
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;
  }

  function bindPR() {
    body.querySelectorAll("[data-pr-view]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prView);
        if (pr) openPRDetail(pr);
      });
    });
    body.querySelectorAll("[data-pr-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prEdit);
        if (pr) openPRModal(pr, { onDone: load });
      });
    });
    body.querySelectorAll("[data-pr-submit]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prSubmit);
        if (pr) submitPR(pr, load);
      });
    });
    body.querySelectorAll("[data-pr-delete]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prDelete);
        if (pr) deleteRecord(`/procurement/purchase-requests/${pr.id}`, "purchase request", load);
      });
    });
    body.querySelectorAll("[data-pr-convert]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prConvert);
        if (pr) openConvertModal(pr, load);
      });
    });
    body.querySelectorAll("[data-pr-cancel]").forEach((button) => {
      button.addEventListener("click", () => {
        const pr = store.requests.find((row) => row.id === button.dataset.prCancel);
        if (pr) cancelRecord(`/procurement/purchase-requests/${pr.id}/cancel`, "purchase request", load);
      });
    });
  }

  function bindLPO() {
    body.querySelectorAll("[data-lpo-view]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoView);
        if (lpo) openLPODetail(lpo);
      });
    });
    body.querySelectorAll("[data-lpo-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoEdit);
        if (lpo) openLPOModal(lpo, { onDone: load });
      });
    });
    body.querySelectorAll("[data-lpo-submit]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoSubmit);
        if (lpo) submitLPO(lpo, load);
      });
    });
    body.querySelectorAll("[data-lpo-issue]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoIssue);
        if (lpo) issueLPO(lpo, load);
      });
    });
    body.querySelectorAll("[data-lpo-cancel]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoCancel);
        if (lpo) cancelRecord(`/procurement/lpos/${lpo.id}/cancel`, "purchase order", load);
      });
    });
    body.querySelectorAll("[data-lpo-delete]").forEach((button) => {
      button.addEventListener("click", () => {
        const lpo = store.lpos.find((row) => row.id === button.dataset.lpoDelete);
        if (lpo) deleteRecord(`/procurement/lpos/${lpo.id}`, "purchase order", load);
      });
    });
  }

  function bindNewButtons(scope) {
    scope.querySelectorAll("[data-new-pr]").forEach((button) =>
      button.addEventListener("click", () => openPRModal(null, { onDone: load }))
    );
    scope.querySelectorAll("[data-new-lpo]").forEach((button) =>
      button.addEventListener("click", () => openLPOModal(null, { onDone: load }))
    );
  }

  function paintRequests() {
    body.innerHTML = `
      <div class="card" style="margin-bottom:16px">
        <div class="card-body tight">
          <div class="filters">
            <div class="search-box">${icon("search")}<input class="input" data-proc-search placeholder="Search number or title…" aria-label="Search purchase requests" /></div>
            ${projectFilterMarkup(filters.project_id)}
            <select class="select" data-proc-status><option value="">All statuses</option>${PR_STATUSES.map(
              (value) => `<option value="${value}" ${filters.requestStatus === value ? "selected" : ""}>${esc(statusLabel(value))}</option>`
            ).join("")}</select>
          </div>
        </div>
      </div>
      <div class="card"><div data-proc-table>${requestTable()}</div></div>`;
    const table = body.querySelector("[data-proc-table]");
    const search = body.querySelector("[data-proc-search]");
    search.value = filters.search;
    let timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        filters.search = search.value.trim();
        table.innerHTML = requestTable();
        bindPR();
        bindNewButtons(table);
      }, 220);
    });
    body.querySelector("[data-proc-project]").addEventListener("change", (event) => {
      filters.project_id = event.target.value;
      table.innerHTML = requestTable();
      bindPR();
      bindNewButtons(table);
    });
    body.querySelector("[data-proc-status]").addEventListener("change", (event) => {
      filters.requestStatus = event.target.value;
      table.innerHTML = requestTable();
      bindPR();
      bindNewButtons(table);
    });
    bindPR();
    bindNewButtons(body);
  }

  function paintLPOs() {
    body.innerHTML = `
      <div class="card" style="margin-bottom:16px">
        <div class="card-body tight">
          <div class="filters">
            <div class="search-box">${icon("search")}<input class="input" data-proc-search placeholder="Search number, supplier or title…" aria-label="Search purchase orders" /></div>
            ${projectFilterMarkup(filters.project_id)}
            <select class="select" data-proc-status><option value="">All statuses</option>${LPO_STATUSES.map(
              (value) => `<option value="${value}" ${filters.lpoStatus === value ? "selected" : ""}>${esc(statusLabel(value))}</option>`
            ).join("")}</select>
          </div>
        </div>
      </div>
      <div class="card"><div data-proc-table>${lpoTable()}</div></div>`;
    const table = body.querySelector("[data-proc-table]");
    const search = body.querySelector("[data-proc-search]");
    search.value = filters.search;
    let timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        filters.search = search.value.trim();
        table.innerHTML = lpoTable();
        bindLPO();
        bindNewButtons(table);
      }, 220);
    });
    body.querySelector("[data-proc-project]").addEventListener("change", (event) => {
      filters.project_id = event.target.value;
      table.innerHTML = lpoTable();
      bindLPO();
      bindNewButtons(table);
    });
    body.querySelector("[data-proc-status]").addEventListener("change", (event) => {
      filters.lpoStatus = event.target.value;
      table.innerHTML = lpoTable();
      bindLPO();
      bindNewButtons(table);
    });
    bindLPO();
    bindNewButtons(body);
  }

  function paintBody() {
    container.querySelectorAll("[data-procurement-tab]").forEach((tab) =>
      tab.classList.toggle("active", tab.dataset.procurementTab === store.tab)
    );
    if (store.tab === "requests") paintRequests();
    else paintLPOs();
  }

  async function load() {
    const [requests, lpos, suppliers, projects] = await Promise.all([
      apiGet("/procurement/purchase-requests?page_size=200"),
      apiGet("/procurement/lpos?page_size=200"),
      apiGet("/suppliers?page_size=200").catch(() => ({ items: [] })),
      loadProjects(),
    ]);
    store.requests = requests.items || [];
    store.lpos = lpos.items || [];
    store.suppliers = suppliers.items || [];
    store.projects = projects;
    paintKpis();
    paintBody();
  }

  container.querySelectorAll("[data-procurement-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      store.tab = tab.dataset.procurementTab;
      paintBody();
    });
  });
  bindNewButtons(container);

  await load();
  return null;
}
