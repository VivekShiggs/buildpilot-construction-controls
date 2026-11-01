import { apiDelete, apiGet, apiRequest, apiUpload, download } from "../api.js";
import { can } from "../store.js";
import { esc, fileSize, fmtDate, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { confirmDialog, emptyState, openModal, spinner, toast } from "../ui.js";
import { loadProjects, pageHead } from "./shared.js";

const CATEGORIES = [
  "General",
  "Drawings",
  "Contracts",
  "Permits",
  "Site photos",
  "Invoices",
  "Safety",
  "Reports",
  "Correspondence",
];

const ENTITY_LABELS = {
  site_report: "Site report",
  expense: "Expense",
  purchase_request: "Purchase request",
  lpo: "LPO",
  project: "Project",
};

const MAX_BYTES = 25 * 1024 * 1024;

function fileIconName(document) {
  const type = String(document.content_type || "");
  if (type.startsWith("image/")) return "eye";
  if (type.includes("pdf")) return "report";
  if (type.includes("sheet") || type.includes("csv")) return "charts";
  return "documents";
}

function typeLabel(document) {
  const type = String(document.content_type || "");
  if (type.startsWith("image/")) return "Image";
  if (type.includes("pdf")) return "PDF";
  if (type.includes("sheet") || type.includes("csv")) return "Spreadsheet";
  if (type.includes("word") || type.includes("document")) return "Document";
  return type.split("/").pop() || "File";
}

function isImage(document) {
  return String(document.content_type || "").startsWith("image/");
}

/* -------------------------------------------------------------------------- */
/* Preview / download                                                         */
/* -------------------------------------------------------------------------- */
export async function previewDocument(document) {
  if (!isImage(document)) {
    toast("Preview is only available for images. Download the file to open it.", "error");
    return;
  }
  const response = await apiRequest(`/documents/${document.id}/download`, { raw: true });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const modal = openModal({
    title: document.name,
    subtitle: `${document.project_name || "Company"} · ${fileSize(document.size_bytes)}`,
    size: "wide",
    body: `<div style="background:var(--canvas);border-radius:10px;padding:10px;text-align:center">
      <img src="${url}" alt="${esc(document.name)}" style="max-width:100%;max-height:66vh;border-radius:6px;display:inline-block" />
    </div>`,
    footer: `<button type="button" class="btn btn-secondary" data-download>${icon("download")} Download</button>
      <button type="button" class="btn btn-primary" data-close>Close</button>`,
    onMount: (api) => {
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
      api.wrapper.querySelector("[data-download]").addEventListener("click", () =>
        downloadDocument(document)
      );
    },
  });
  modal.wrapper.addEventListener("DOMNodeRemoved", () => URL.revokeObjectURL(url));
}

export function downloadDocument(document) {
  download(`/documents/${document.id}/download`, document.name).catch((error) =>
    toast(error.message, "error")
  );
}

async function removeDocument(document, onDone) {
  const confirmed = await confirmDialog({
    title: "Delete this document?",
    message: `“${document.name}” will be removed from private storage. This cannot be undone.`,
    confirmLabel: "Delete document",
    danger: true,
  });
  if (!confirmed) return;
  await apiDelete(`/documents/${document.id}`);
  toast("Document deleted");
  onDone?.();
}

/* -------------------------------------------------------------------------- */
/* Upload modal                                                               */
/* -------------------------------------------------------------------------- */
export async function uploadDocumentModal({
  projectId = "",
  entityType = "",
  entityId = "",
  onDone = null,
} = {}) {
  const projects = await loadProjects().catch(() => []);
  const modal = openModal({
    title: "Upload document",
    subtitle: "Files are stored privately and only shared with your company.",
    body: `
      <form id="document-upload-form" novalidate>
        <div class="modal-body">
          <div class="modal-error hidden"></div>
          <div class="form-grid">
            <div class="field span-2">
              <label for="doc-file">File<span class="req">*</span></label>
              <input class="input" type="file" id="doc-file" name="file" required />
              <span class="field-hint">PDF, images, spreadsheets or documents · up to 25 MB.</span>
            </div>
            <div class="field">
              <label for="doc-category">Category</label>
              <select class="select" id="doc-category" name="category">${CATEGORIES.map(
                (category) => `<option value="${esc(category)}">${esc(category)}</option>`
              ).join("")}</select>
            </div>
            <div class="field">
              <label for="doc-project">Project</label>
              <select class="select" id="doc-project" name="project_id">
                <option value="">Company level</option>
                ${projects
                  .map(
                    (project) =>
                      `<option value="${esc(project.id)}" ${project.id === projectId ? "selected" : ""}>${esc(project.code)} — ${esc(project.name)}</option>`
                  )
                  .join("")}
              </select>
            </div>
          </div>
          ${
            entityType
              ? `<div class="info-banner" style="margin-top:14px;margin-bottom:0">${icon("info")}<span>Attached to ${esc(
                  ENTITY_LABELS[entityType] || entityType
                )}. It will appear with that record automatically.</span></div>`
              : ""
          }
        </div>
      </form>`,
    footer: `
      <button type="button" class="btn btn-secondary" data-cancel>Cancel</button>
      <button type="submit" form="document-upload-form" class="btn btn-primary" data-submit>${icon("upload")} Upload</button>`,
    onMount: (api) => {
      const form = api.wrapper.querySelector("#document-upload-form");
      const submit = api.wrapper.querySelector("[data-submit]");
      api.wrapper.querySelector("[data-cancel]").addEventListener("click", api.close);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const errorBox = api.wrapper.querySelector(".modal-error");
        errorBox.classList.add("hidden");
        if (!form.reportValidity()) return;
        const file = form.querySelector('[name="file"]').files?.[0];
        if (!file) {
          errorBox.textContent = "Choose a file to upload";
          errorBox.classList.remove("hidden");
          return;
        }
        if (file.size > MAX_BYTES) {
          errorBox.textContent = "File exceeds the 25 MB limit";
          errorBox.classList.remove("hidden");
          return;
        }
        const formData = new FormData();
        formData.append("file", file);
        formData.append("category", form.querySelector('[name="category"]').value || "General");
        const selectedProject = form.querySelector('[name="project_id"]').value;
        if (selectedProject) formData.append("project_id", selectedProject);
        if (entityType) formData.append("entity_type", entityType);
        if (entityType && entityId) formData.append("entity_id", entityId);

        const original = submit.innerHTML;
        submit.disabled = true;
        submit.textContent = "Uploading…";
        try {
          const result = await apiUpload("/documents", formData);
          toast(`${result.name} uploaded`);
          api.close();
          onDone?.(result);
        } catch (error) {
          errorBox.textContent = error.message;
          errorBox.classList.remove("hidden");
        } finally {
          submit.disabled = false;
          submit.innerHTML = original;
        }
      });
    },
  });
  return modal;
}

/* -------------------------------------------------------------------------- */
/* Reusable upload zone                                                       */
/* -------------------------------------------------------------------------- */
function bindDropzone(zone, onFiles) {
  if (!zone) return;
  const input = zone.querySelector('input[type="file"]');
  const open = () => input?.click();
  zone.addEventListener("click", open);
  zone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      open();
    }
  });
  ["dragenter", "dragover"].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add("dragover");
    })
  );
  ["dragleave", "drop"].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.remove("dragover");
    })
  );
  zone.addEventListener("drop", (event) => {
    const files = [...(event.dataTransfer?.files || [])];
    if (files.length) onFiles(files);
  });
  input?.addEventListener("change", () => {
    const files = [...(input.files || [])];
    input.value = "";
    if (files.length) onFiles(files);
  });
}

async function uploadFiles(files, { projectId = "", category = "General", entityType = "", entityId = "" } = {}) {
  for (const file of files) {
    if (file.size > MAX_BYTES) {
      toast(`${file.name} exceeds the 25 MB limit`, "error");
      continue;
    }
    const formData = new FormData();
    formData.append("file", file);
    formData.append("category", category || "General");
    if (projectId) formData.append("project_id", projectId);
    if (entityType) formData.append("entity_type", entityType);
    if (entityType && entityId) formData.append("entity_id", entityId);
    try {
      await apiUpload("/documents", formData);
      toast(`${file.name} uploaded`);
    } catch (error) {
      toast(`${file.name}: ${error.message}`, "error");
    }
  }
}

/* -------------------------------------------------------------------------- */
/* Linked documents modal                                                     */
/* -------------------------------------------------------------------------- */
export function openLinkedDocuments({
  entityType,
  entityId,
  projectId = "",
  title = "Linked documents",
  onChanged = null,
}) {
  const modal = openModal({
    title,
    subtitle: "Private company files attached to this record.",
    size: "wide",
    body: `<div data-linked-body>${spinner("Loading documents…")}</div>`,
    footer: `
      <button type="button" class="btn btn-secondary" data-close>Close</button>
      ${
        can("documents.write")
          ? `<button type="button" class="btn btn-primary" data-linked-upload>${icon("upload")} Upload file</button>`
          : ""
      }`,
    onMount: (api) => {
      const body = api.wrapper.querySelector("[data-linked-body]");
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
      api.wrapper.querySelector("[data-linked-upload]")?.addEventListener("click", () => {
        uploadDocumentModal({
          projectId,
          entityType,
          entityId,
          onDone: () => refresh(),
        });
      });

      async function refresh() {
        body.innerHTML = spinner("Loading documents…");
        try {
          const params = new URLSearchParams({ entity_type: entityType, entity_id: entityId, page_size: "100" });
          const data = await apiGet(`/documents?${params.toString()}`);
          const items = data.items || [];
          body.innerHTML = items.length
            ? `<div class="table-wrap"><table class="table"><thead><tr><th>File</th><th>Category</th><th>Size</th><th>Uploaded</th><th class="actions">Actions</th></tr></thead><tbody>${items
                .map(
                  (document) => `<tr>
                    <td><div class="cell-with-icon">${icon(fileIconName(document))}<div><div class="title-cell">${esc(document.name)}</div><div class="sub-cell">${esc(typeLabel(document))}</div></div></div></td>
                    <td>${esc(document.category)}</td>
                    <td>${esc(fileSize(document.size_bytes))}</td>
                    <td>${esc(fmtDate(document.created_at))}</td>
                    <td class="actions">
                      ${
                        isImage(document)
                          ? `<button class="btn btn-sm btn-ghost" data-linked-preview="${esc(document.id)}" aria-label="Preview">${icon("eye")}</button>`
                          : ""
                      }
                      <button class="btn btn-sm btn-ghost" data-linked-download="${esc(document.id)}" aria-label="Download">${icon("download")}</button>
                      ${
                        can("documents.write")
                          ? `<button class="btn btn-sm btn-ghost" data-linked-delete="${esc(document.id)}" aria-label="Delete">${icon("trash")}</button>`
                          : ""
                      }
                    </td>
                  </tr>`
                )
                .join("")}</tbody></table></div>`
            : emptyState("documents", "No files attached", "Upload drawings, photos or certificates for this record.");

          body.querySelectorAll("[data-linked-preview]").forEach((button) => {
            button.addEventListener("click", () => {
              const document = items.find((row) => row.id === button.dataset.linkedPreview);
              if (document) previewDocument(document).catch((error) => toast(error.message, "error"));
            });
          });
          body.querySelectorAll("[data-linked-download]").forEach((button) => {
            button.addEventListener("click", () => {
              const document = items.find((row) => row.id === button.dataset.linkedDownload);
              if (document) downloadDocument(document);
            });
          });
          body.querySelectorAll("[data-linked-delete]").forEach((button) => {
            button.addEventListener("click", () => {
              const document = items.find((row) => row.id === button.dataset.linkedDelete);
              if (!document) return;
              removeDocument(document, () => {
                refresh();
                onChanged?.();
              }).catch((error) => toast(error.message, "error"));
            });
          });
        } catch (error) {
          body.innerHTML = `<div class="modal-error">${esc(error.message)}</div>`;
        }
      }

      refresh();
    },
  });
  return modal;
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
function documentRows(items, onChanged) {
  return `<div class="table-wrap"><table class="table">
    <thead><tr><th>Document</th><th>Category</th><th>Project</th><th>Linked to</th><th>Size</th><th>Uploaded</th><th class="actions">Actions</th></tr></thead>
    <tbody>${items
      .map(
        (document) => `<tr>
          <td>
            <div class="cell-with-icon">
              <span class="kpi-icon teal" style="width:30px;height:30px">${icon(fileIconName(document))}</span>
              <div style="min-width:0">
                <div class="title-cell truncate" title="${esc(document.name)}">${esc(document.name)}</div>
                <div class="sub-cell">${esc(typeLabel(document))}</div>
              </div>
            </div>
          </td>
          <td>${esc(document.category)}</td>
          <td>${esc(document.project_name || "Company")}</td>
          <td>${document.entity_type ? `<span class="badge badge-planning">${esc(ENTITY_LABELS[document.entity_type] || document.entity_type)}</span>` : `<span class="muted">—</span>`}</td>
          <td>${esc(fileSize(document.size_bytes))}</td>
          <td>
            <div>${esc(document.uploaded_by_name || "System")}</div>
            <div class="sub-cell">${esc(fmtDate(document.created_at, "short"))}</div>
          </td>
          <td class="actions">
            ${
              isImage(document)
                ? `<button class="btn btn-sm btn-ghost" data-document-preview="${esc(document.id)}" aria-label="Preview">${icon("eye")}</button>`
                : ""
            }
            <button class="btn btn-sm btn-ghost" data-document-download="${esc(document.id)}" aria-label="Download">${icon("download")}</button>
            ${
              can("documents.write")
                ? `<button class="btn btn-sm btn-ghost" data-document-delete="${esc(document.id)}" aria-label="Delete">${icon("trash")}</button>`
                : ""
            }
          </td>
        </tr>`
      )
      .join("")}</tbody>
  </table></div>`;
}

export async function render(container) {
  const filters = { search: "", project_id: "", category: "" };
  const upload = { category: "General" };
  let documents = [];
  let projects = [];
  let searchTimer = null;

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Company",
      title: "Documents",
      sub: "Private drawings, contracts, photographs and certificates for every project.",
      actions: [
        can("documents.write")
          ? `<button class="btn btn-primary" data-document-upload>${icon("upload")} Upload file</button>`
          : "",
      ].filter(Boolean),
    })}
    ${
      can("documents.write")
        ? `<div class="grid grid-2" style="margin-bottom:18px">
            <div class="card">
              <div class="card-body">
                <div class="dropzone" data-document-dropzone tabindex="0" role="button" aria-label="Upload documents">
                  ${icon("upload")}
                  <p>Drop files here or click to upload</p>
                  <span>Private storage · PDF, images, spreadsheets · up to 25 MB each</span>
                  <input type="file" multiple />
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-head"><div><h2>Upload destination</h2><div class="sub">Applied to files dropped on the left</div></div></div>
              <div class="card-body">
                <div class="form-grid">
                  <div class="field">
                    <label for="upload-category">Category</label>
                    <select class="select" id="upload-category">${CATEGORIES.map(
                      (category) => `<option value="${esc(category)}">${esc(category)}</option>`
                    ).join("")}</select>
                  </div>
                  <div class="field">
                    <label for="upload-project">Project</label>
                    <select class="select" id="upload-project"><option value="">Company level</option></select>
                  </div>
                </div>
                <div class="info-banner" style="margin-top:14px;margin-bottom:0">${icon("lock")}<span>Files are scoped to your company. Access is checked on every download.</span></div>
              </div>
            </div>
          </div>`
        : ""
    }
    <div class="card" style="margin-bottom:18px">
      <div class="card-body tight">
        <div class="filters">
          <div class="search-box">${icon("search")}<input class="input" id="document-search" placeholder="Search documents…" aria-label="Search documents" /></div>
          <select class="select" id="document-project" aria-label="Filter by project"><option value="">All projects</option></select>
          <select class="select" id="document-category" aria-label="Filter by category"><option value="">All categories</option>${CATEGORIES.map(
            (category) => `<option value="${esc(category)}">${esc(category)}</option>`
          ).join("")}</select>
          <span class="small muted" id="document-count"></span>
        </div>
      </div>
    </div>
    <div class="card"><div id="document-results">${spinner("Loading documents…")}</div></div>`;

  const results = container.querySelector("#document-results");
  const projectFilter = container.querySelector("#document-project");
  const categoryFilter = container.querySelector("#document-category");
  const uploadProject = container.querySelector("#upload-project");
  const uploadCategory = container.querySelector("#upload-category");
  const countLabel = container.querySelector("#document-count");

  projects = await loadProjects();
  projectFilter.innerHTML = `<option value="">All projects</option>${projects
    .map((project) => `<option value="${esc(project.id)}">${esc(project.code)} — ${esc(project.name)}</option>`)
    .join("")}`;
  if (uploadProject) {
    uploadProject.innerHTML = `<option value="">Company level</option>${projects
      .map((project) => `<option value="${esc(project.id)}">${esc(project.code)} — ${esc(project.name)}</option>`)
      .join("")}`;
    // Keep upload destination aligned with the selected filter by default.
    uploadProject.addEventListener("change", () => {
      // no-op: the value is read at upload time
    });
    uploadCategory?.addEventListener("change", () => {
      upload.category = uploadCategory.value;
    });
  }

  function bindResults() {
    results.querySelectorAll("[data-document-preview]").forEach((button) => {
      button.addEventListener("click", () => {
        const document = documents.find((row) => row.id === button.dataset.documentPreview);
        if (document) previewDocument(document).catch((error) => toast(error.message, "error"));
      });
    });
    results.querySelectorAll("[data-document-download]").forEach((button) => {
      button.addEventListener("click", () => {
        const document = documents.find((row) => row.id === button.dataset.documentDownload);
        if (document) downloadDocument(document);
      });
    });
    results.querySelectorAll("[data-document-delete]").forEach((button) => {
      button.addEventListener("click", () => {
        const document = documents.find((row) => row.id === button.dataset.documentDelete);
        if (document) removeDocument(document, load).catch((error) => toast(error.message, "error"));
      });
    });
  }

  async function load() {
    results.innerHTML = spinner("Loading documents…");
    const params = new URLSearchParams({ page_size: "200" });
    if (filters.search) params.set("search", filters.search);
    if (filters.project_id) params.set("project_id", filters.project_id);
    if (filters.category) params.set("category", filters.category);
    const data = await apiGet(`/documents?${params.toString()}`);
    documents = data.items || [];
    countLabel.textContent = `${data.total} document${data.total === 1 ? "" : "s"}`;
    if (!documents.length) {
      results.innerHTML = emptyState(
        "documents",
        filters.search || filters.project_id || filters.category ? "No matching documents" : "No documents yet",
        filters.search || filters.project_id || filters.category
          ? "Try a different search or clear the filters."
          : "Upload drawings, contracts or site photos to keep everything in one place.",
        can("documents.write")
          ? `<button class="btn btn-primary" data-document-upload>${icon("upload")} Upload file</button>`
          : ""
      );
      results.querySelectorAll("[data-document-upload]").forEach((button) =>
        button.addEventListener("click", () => uploadDocumentModal({ onDone: load }))
      );
      return;
    }
    results.innerHTML = documentRows(documents);
    bindResults();
  }

  container.querySelector("#document-search").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    const value = event.target.value.trim();
    searchTimer = setTimeout(() => {
      filters.search = value;
      load().catch((error) => toast(error.message, "error"));
    }, 260);
  });
  projectFilter.addEventListener("change", () => {
    filters.project_id = projectFilter.value;
    load().catch((error) => toast(error.message, "error"));
  });
  categoryFilter.addEventListener("change", () => {
    filters.category = categoryFilter.value;
    load().catch((error) => toast(error.message, "error"));
  });

  const dropzone = container.querySelector("[data-document-dropzone]");
  if (dropzone) {
    bindDropzone(dropzone, async (files) => {
      await uploadFiles(files, {
        projectId: uploadProject?.value || "",
        category: uploadCategory?.value || "General",
      });
      await load();
    });
  }
  container.querySelector("[data-document-upload]")?.addEventListener("click", () =>
    uploadDocumentModal({ projectId: uploadProject?.value || "", onDone: load })
  );

  await load();
  return null;
}
