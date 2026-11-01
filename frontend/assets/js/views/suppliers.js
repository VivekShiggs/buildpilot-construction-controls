import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, money, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, formModal, openModal, spinner, toast } from "../ui.js";
import { pageHead } from "./shared.js";

function stars(rating) {
  const value = Math.max(0, Math.min(5, Number(rating || 0)));
  return `<span class="rating" title="${value} of 5">${[1, 2, 3, 4, 5]
    .map((index) => `<span class="${index <= value ? "" : "off"}">★</span>`)
    .join("")}</span>`;
}

/* -------------------------------------------------------------------------- */
/* Create / edit                                                              */
/* -------------------------------------------------------------------------- */
async function openSupplierModal(supplier = null, { onDone = null } = {}) {
  const meta = await apiGet("/suppliers/meta/categories").catch(() => ({ categories: ["General"] }));
  const categories = meta.categories || ["General"];

  formModal({
    title: supplier ? "Edit supplier" : "New supplier",
    subtitle: supplier ? supplier.name : "Add a vendor to your approved supplier list.",
    fields: [
      { name: "name", label: "Supplier name", required: true, span: 2 },
      { name: "contact_name", label: "Contact person" },
      { name: "email", label: "Email", type: "email" },
      { name: "phone", label: "Phone" },
      { name: "category", label: "Category", type: "select", options: categories.map((value) => ({ value, label: value })) },
      { name: "tax_id", label: "Tax / registration ID" },
      {
        name: "rating",
        label: "Rating",
        type: "select",
        options: [0, 1, 2, 3, 4, 5].map((value) => ({ value, label: `${value} of 5` })),
        default: supplier?.rating ?? 0,
      },
      { name: "address", label: "Address", type: "textarea", rows: 2, span: 2 },
      { name: "notes", label: "Notes", type: "textarea", rows: 2, span: 2 },
      { name: "is_active", label: "Active supplier", type: "checkbox", default: supplier?.is_active ?? true, span: 2 },
    ],
    values: supplier
      ? {
          name: supplier.name,
          contact_name: supplier.contact_name || "",
          email: supplier.email || "",
          phone: supplier.phone || "",
          category: supplier.category,
          tax_id: supplier.tax_id || "",
          rating: supplier.rating,
          address: supplier.address || "",
          notes: supplier.notes || "",
          is_active: supplier.is_active,
        }
      : { category: categories[0], rating: 0, is_active: true },
    submitLabel: supplier ? "Save supplier" : "Add supplier",
    onSubmit: async (values) => {
      const base = {
        name: values.name,
        contact_name: values.contact_name || "",
        phone: values.phone || "",
        category: values.category || "General",
        tax_id: values.tax_id || "",
        address: values.address || "",
        notes: values.notes || "",
        rating: Number(values.rating || 0),
        is_active: Boolean(values.is_active),
      };
      if (supplier) {
        const payload = { ...base };
        if (values.email) payload.email = values.email;
        await apiPatch(`/suppliers/${supplier.id}`, payload);
        toast("Supplier updated");
      } else {
        await apiPost("/suppliers", { ...base, email: values.email || null });
        toast("Supplier added");
      }
      onDone?.();
    },
  });
}

function openSupplierDetail(supplier, onChanged) {
  const modal = openModal({
    title: supplier.name,
    subtitle: `${supplier.category || "General"} supplier`,
    size: "wide",
    body: `<div>${spinner("Loading supplier…")}</div>`,
    footer: `
      <button type="button" class="btn btn-secondary" data-close>Close</button>
      ${
        can("suppliers.write")
          ? `<button type="button" class="btn btn-primary" data-edit>${icon("edit")} Edit supplier</button>`
          : ""
      }`,
    onMount: async (api) => {
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
      api.wrapper.querySelector("[data-edit]")?.addEventListener("click", () => {
        api.close();
        openSupplierModal(supplier, { onDone: onChanged });
      });
      try {
        const data = await apiGet(`/suppliers/${supplier.id}`);
        const row = data.supplier;
        const lpos = data.recent_lpos || [];
        api.body.innerHTML = `
          <div class="grid grid-2">
            <dl class="detail-list">
              <div class="detail-row"><dt>Contact</dt><dd>${esc(row.contact_name || "—")}</dd></div>
              <div class="detail-row"><dt>Email</dt><dd>${esc(row.email || "—")}</dd></div>
              <div class="detail-row"><dt>Phone</dt><dd>${esc(row.phone || "—")}</dd></div>
              <div class="detail-row"><dt>Tax ID</dt><dd>${esc(row.tax_id || "—")}</dd></div>
            </dl>
            <dl class="detail-list">
              <div class="detail-row"><dt>Rating</dt><dd>${stars(row.rating)}</dd></div>
              <div class="detail-row"><dt>Status</dt><dd><span class="badge badge-${row.is_active ? "active" : "planning"}">${row.is_active ? "Active" : "Inactive"}</span></dd></div>
              <div class="detail-row"><dt>Open commitments</dt><dd>${esc(money(row.open_commitments, state.me?.active_company?.currency || "USD"))}</dd></div>
              <div class="detail-row"><dt>Added</dt><dd>${esc(fmtDate(row.created_at))}</dd></div>
            </dl>
          </div>
          ${
            row.address
              ? `<div class="split-label" style="margin-top:18px">Address</div><p class="small muted" style="line-height:1.6">${esc(row.address)}</p>`
              : ""
          }
          ${
            row.notes
              ? `<div class="split-label" style="margin-top:18px">Notes</div><p class="small muted" style="line-height:1.6">${esc(row.notes)}</p>`
              : ""
          }
          <div class="split-label" style="margin-top:18px">Recent purchase orders</div>
          ${
            lpos.length
              ? `<div class="table-wrap"><table class="table"><thead><tr><th>Number</th><th>Title</th><th>Status</th><th class="num">Total</th></tr></thead><tbody>${lpos
                  .map(
                    (lpo) => `<tr><td class="title-cell">${esc(lpo.number)}</td><td>${esc(lpo.title)}</td><td><span class="badge badge-${esc(lpo.status)}">${esc(statusLabel(lpo.status))}</span></td><td class="num">${esc(money(lpo.total_amount, state.me?.active_company?.currency || "USD"))}</td></tr>`
                  )
                  .join("")}</tbody></table></div>`
              : `<div class="empty small">No purchase orders for this supplier yet.</div>`
          }`;
      } catch (error) {
        api.body.innerHTML = `<div class="modal-error">${esc(error.message)}</div>`;
      }
    },
  });
  return modal;
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const currency = state.me?.active_company?.currency || "USD";
  const filters = { search: "", category: "", active: "" };
  let suppliers = [];
  let categories = ["General"];
  let searchTimer = null;

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Commercial",
      title: "Suppliers",
      sub: "The approved vendor list behind procurement and commitments.",
      actions: [
        can("suppliers.write")
          ? `<button class="btn btn-primary" data-supplier-new>${icon("plus")} New supplier</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="kpi-grid" id="supplier-kpis"></div>
    <div class="card" style="margin-bottom:18px">
      <div class="card-body tight">
        <div class="filters">
          <div class="search-box">${icon("search")}<input class="input" id="supplier-search" placeholder="Search name, contact or email…" aria-label="Search suppliers" /></div>
          <select class="select" id="supplier-category"><option value="">All categories</option></select>
          <select class="select" id="supplier-active"><option value="">All suppliers</option><option value="true">Active only</option><option value="false">Inactive only</option></select>
          <span class="small muted" id="supplier-count"></span>
        </div>
      </div>
    </div>
    <div class="card"><div id="supplier-results">${spinner("Loading suppliers…")}</div></div>`;

  const results = container.querySelector("#supplier-results");
  const kpis = container.querySelector("#supplier-kpis");
  const categorySelect = container.querySelector("#supplier-category");
  const countLabel = container.querySelector("#supplier-count");

  function paintKpis() {
    const active = suppliers.filter((supplier) => supplier.is_active).length;
    const open = suppliers.reduce((sum, supplier) => sum + Number(supplier.open_commitments || 0), 0);
    const rated = suppliers.filter((supplier) => Number(supplier.rating || 0) >= 4).length;
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon blue">${icon("suppliers")}</span><span>Suppliers</span></div><div class="kpi-value">${suppliers.length}</div><div class="kpi-foot">${active} active</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("package")}</span><span>Open commitments</span></div><div class="kpi-value">${money(open, currency, true)}</div><div class="kpi-foot">Across all suppliers</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon teal">${icon("check")}</span><span>Preferred</span></div><div class="kpi-value">${rated}</div><div class="kpi-foot">Rated 4 or 5</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon purple">${icon("filter")}</span><span>Categories</span></div><div class="kpi-value">${new Set(suppliers.map((supplier) => supplier.category).filter(Boolean)).size}</div><div class="kpi-foot">Trade coverage</div></div>`;
  }

  function paint() {
    paintKpis();
    countLabel.textContent = `${suppliers.length} supplier${suppliers.length === 1 ? "" : "s"}`;
    if (!suppliers.length) {
      results.innerHTML = emptyState(
        "suppliers",
        filters.search || filters.category || filters.active ? "No matching suppliers" : "No suppliers yet",
        filters.search || filters.category || filters.active
          ? "Try a different search or clear the filters."
          : "Add the vendors you buy from to streamline procurement.",
        can("suppliers.write")
          ? `<button class="btn btn-primary" data-supplier-new>${icon("plus")} New supplier</button>`
          : ""
      );
      results.querySelectorAll("[data-supplier-new]").forEach((button) =>
        button.addEventListener("click", () => openSupplierModal(null, { onDone: load }))
      );
      return;
    }
    results.innerHTML = `<div class="table-wrap"><table class="table">
      <thead><tr><th>Supplier</th><th>Contact</th><th>Category</th><th>Rating</th><th class="num">Open commitments</th><th>Status</th><th class="actions">Actions</th></tr></thead>
      <tbody>${suppliers
        .map(
          (supplier) => `<tr>
            <td>
              <div class="title-cell">${esc(supplier.name)}</div>
              ${supplier.tax_id ? `<div class="sub-cell">${esc(supplier.tax_id)}</div>` : ""}
            </td>
            <td>
              <div>${esc(supplier.contact_name || "—")}</div>
              <div class="sub-cell">${esc(supplier.email || supplier.phone || "")}</div>
            </td>
            <td>${esc(supplier.category || "General")}</td>
            <td>${stars(supplier.rating)}</td>
            <td class="num">${esc(money(supplier.open_commitments, currency))}</td>
            <td><span class="badge badge-${supplier.is_active ? "active" : "planning"}">${supplier.is_active ? "Active" : "Inactive"}</span></td>
            <td class="actions">
              <button class="btn btn-sm btn-ghost" data-supplier-view="${esc(supplier.id)}" title="View supplier">${icon("eye")}</button>
              ${
                can("suppliers.write")
                  ? `<button class="btn btn-sm btn-ghost" data-supplier-edit="${esc(supplier.id)}" title="Edit">${icon("edit")}</button>
                     <button class="btn btn-sm btn-ghost" data-supplier-archive="${esc(supplier.id)}" title="${supplier.is_active ? "Archive" : "Reactivate"}">${icon(supplier.is_active ? "pause" : "play")}</button>
                     <button class="btn btn-sm btn-ghost" data-supplier-delete="${esc(supplier.id)}" title="Delete">${icon("trash")}</button>`
                  : ""
              }
            </td>
          </tr>`
        )
        .join("")}</tbody>
    </table></div>`;

    results.querySelectorAll("[data-supplier-view]").forEach((button) => {
      button.addEventListener("click", () => {
        const supplier = suppliers.find((row) => row.id === button.dataset.supplierView);
        if (supplier) openSupplierDetail(supplier, load);
      });
    });
    results.querySelectorAll("[data-supplier-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const supplier = suppliers.find((row) => row.id === button.dataset.supplierEdit);
        if (supplier) openSupplierModal(supplier, { onDone: load });
      });
    });
    results.querySelectorAll("[data-supplier-archive]").forEach((button) => {
      button.addEventListener("click", async () => {
        const supplier = suppliers.find((row) => row.id === button.dataset.supplierArchive);
        if (!supplier) return;
        try {
          await apiPatch(`/suppliers/${supplier.id}`, { is_active: !supplier.is_active });
          toast(supplier.is_active ? "Supplier archived" : "Supplier reactivated");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
    results.querySelectorAll("[data-supplier-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const supplier = suppliers.find((row) => row.id === button.dataset.supplierDelete);
        if (!supplier) return;
        const confirmed = await confirmDialog({
          title: `Delete ${supplier.name}?`,
          message:
            "Suppliers with open commitments or purchase orders cannot be deleted. Archive them instead to keep the history.",
          confirmLabel: "Delete supplier",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/suppliers/${supplier.id}`);
          toast("Supplier deleted");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  async function load() {
    results.innerHTML = spinner("Loading suppliers…");
    const params = new URLSearchParams({ page_size: "200" });
    if (filters.search) params.set("search", filters.search);
    if (filters.category) params.set("category", filters.category);
    if (filters.active) params.set("active", filters.active);
    const data = await apiGet(`/suppliers?${params.toString()}`);
    suppliers = data.items || [];
    paint();
  }

  const meta = await apiGet("/suppliers/meta/categories").catch(() => ({ categories: ["General"] }));
  categories = meta.categories || ["General"];
  categorySelect.innerHTML = `<option value="">All categories</option>${categories
    .map((category) => `<option value="${esc(category)}">${esc(category)}</option>`)
    .join("")}`;

  container.querySelector("#supplier-search").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    const value = event.target.value.trim();
    searchTimer = setTimeout(() => {
      filters.search = value;
      load().catch((error) => toast(error.message, "error"));
    }, 260);
  });
  categorySelect.addEventListener("change", () => {
    filters.category = categorySelect.value;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelector("#supplier-active").addEventListener("change", (event) => {
    filters.active = event.target.value;
    load().catch((error) => toast(error.message, "error"));
  });
  container.querySelector("[data-supplier-new]")?.addEventListener("click", () =>
    openSupplierModal(null, { onDone: load })
  );

  await load();
  return null;
}
