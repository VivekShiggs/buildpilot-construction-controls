import { apiGet, apiPatch, apiPost } from "../api.js";
import { can, state } from "../store.js";
import { esc, fmtDate, roleLabel } from "../format.js";
import { icon } from "../icons.js";
import { formModal, spinner, toast } from "../ui.js";
import { refreshMe, rerender } from "../runtime.js";
import { kpi, pageHead } from "./shared.js";

const CURRENCIES = [
  "USD",
  "EUR",
  "GBP",
  "AED",
  "SAR",
  "CAD",
  "AUD",
  "NZD",
  "ZAR",
  "KES",
  "NGN",
  "GHS",
  "INR",
  "SGD",
  "JPY",
  "CHF",
];

const TIMEZONES = [
  "UTC",
  "Europe/London",
  "Europe/Dublin",
  "Europe/Paris",
  "Europe/Berlin",
  "Europe/Madrid",
  "Europe/Rome",
  "Europe/Amsterdam",
  "Europe/Lisbon",
  "Africa/Nairobi",
  "Africa/Lagos",
  "Africa/Accra",
  "Africa/Johannesburg",
  "Asia/Dubai",
  "Asia/Riyadh",
  "Asia/Karachi",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Toronto",
];

function changePasswordModal() {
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
      await apiPost("/auth/change-password", {
        current_password: values.current_password,
        new_password: values.new_password,
      });
      toast("Password updated. Other sessions have been signed out.");
      await refreshMe();
      rerender();
    },
  });
}

function permissionCount() {
  return (state.me?.permissions || []).length;
}

export async function render(container) {
  const me = state.me;
  const company = me.active_company;
  const editable = can("company.manage");

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Company",
      title: "Settings",
      sub: "Workspace identity, security posture and the controls behind the data.",
      actions: [
        `<a class="btn btn-secondary" href="#/team">${icon("users")} Team &amp; access</a>`,
        can("approvals.read")
          ? `<a class="btn btn-secondary" href="#/approvals">${icon("approvals")} Approval workflows</a>`
          : "",
      ].filter(Boolean),
    })}
    <div id="settings-content">${spinner("Loading workspace…")}</div>`;

  const content = container.querySelector("#settings-content");

  let members = [];
  let projectTotal = 0;
  let documentTotal = 0;
  let workflows = [];
  try {
    const [team, projectData, documentData, workflowData] = await Promise.all([
      apiGet("/team").catch(() => []),
      apiGet("/projects?page_size=1").catch(() => ({ total: 0 })),
      apiGet("/documents?page_size=1").catch(() => ({ total: 0 })),
      can("approvals.read")
        ? apiGet("/approvals/workflows").catch(() => [])
        : Promise.resolve([]),
    ]);
    members = team || [];
    projectTotal = Number(projectData.total || 0);
    documentTotal = Number(documentData.total || 0);
    workflows = workflowData || [];
  } catch (error) {
    content.innerHTML = `<div class="info-banner warn">${icon("alert")}<span>${esc(error.message)}</span></div>`;
    return null;
  }

  const activeMembers = members.filter((member) => member.status === "active").length;
  const owners = members.filter((member) => ["owner", "admin"].includes(member.role)).length;
  const activeWorkflows = workflows.filter((workflow) => workflow.is_active).length;

  content.innerHTML = `
    <div class="kpi-grid" style="margin-bottom:18px">
      ${kpi({
        label: "Company",
        value: esc(company.name),
        sub: `${projectTotal} project${projectTotal === 1 ? "" : "s"}`,
        iconName: "briefcase",
        tone: "blue",
        small: true,
      })}
      ${kpi({
        label: "Team members",
        value: String(members.length),
        sub: `${activeMembers} active · ${owners} owners &amp; admins`,
        iconName: "users",
        tone: "purple",
      })}
      ${kpi({
        label: "Documents",
        value: String(documentTotal),
        sub: "Private company files",
        iconName: "documents",
        tone: "teal",
      })}
      ${kpi({
        label: "Approval workflows",
        value: String(workflows.length),
        sub: `${activeWorkflows} active`,
        iconName: "approvals",
        tone: "amber",
      })}
    </div>

    <div class="grid grid-sidebar" style="margin-bottom:18px">
      <section class="card">
        <div class="card-head">
          <div><h2>Company profile</h2><div class="sub">Shown across the workspace and on exports</div></div>
          <div class="actions">${editable ? "" : `<span class="badge badge-planning">Read only</span>`}</div>
        </div>
        <div class="card-body">
          <form id="company-form" novalidate>
            <div class="form-grid">
              <div class="field span-2">
                <label for="company-name">Company name<span class="req">*</span></label>
                <input class="input" id="company-name" name="name" value="${esc(company.name)}" maxlength="160" ${editable ? "" : "disabled"} />
              </div>
              <div class="field">
                <label for="company-currency">Reporting currency</label>
                <select class="select" id="company-currency" name="currency" ${editable ? "" : "disabled"}>
                  ${CURRENCIES.map(
                    (code) => `<option value="${code}" ${code === company.currency ? "selected" : ""}>${code}</option>`
                  ).join("")}
                </select>
                <span class="field-hint">Used for budgets, expenses and reports.</span>
              </div>
              <div class="field">
                <label for="company-country">Country</label>
                <input class="input" id="company-country" name="country" value="${esc(company.country || "")}" maxlength="80" placeholder="Optional" ${editable ? "" : "disabled"} />
              </div>
              <div class="field span-2">
                <label for="company-timezone">Timezone</label>
                <select class="select" id="company-timezone" name="timezone" ${editable ? "" : "disabled"}>
                  ${TIMEZONES.map(
                    (zone) => `<option value="${zone}" ${zone === company.timezone ? "selected" : ""}>${esc(zone)}</option>`
                  ).join("")}
                </select>
                <span class="field-hint">Dates and timestamps are displayed in the viewer's locale; this is the workspace default.</span>
              </div>
            </div>
            ${
              editable
                ? `<div class="form-actions" style="margin-top:16px"><button type="submit" class="btn btn-primary" data-save-company>${icon("check")} Save changes</button></div>`
                : `<div class="info-banner" style="margin-top:16px">${icon("lock")}<span>Only owners and administrators can change the company profile.</span></div>`
            }
          </form>
        </div>
      </section>

      <div class="stack">
        <section class="card">
          <div class="card-head"><div><h2>Workspace</h2><div class="sub">Identity and ownership</div></div></div>
          <div class="card-body">
            <dl class="detail-list">
              <div class="detail-row"><dt>Workspace ID</dt><dd class="mono small">${esc(company.id)}</dd></div>
              <div class="detail-row"><dt>Slug</dt><dd>${esc(company.slug)}</dd></div>
              <div class="detail-row"><dt>Created</dt><dd>${esc(fmtDate(company.created_at))}</dd></div>
              <div class="detail-row"><dt>Your role</dt><dd><span class="badge badge-owner">${esc(roleLabel(me.role))}</span></dd></div>
              <div class="detail-row"><dt>Permissions</dt><dd>${permissionCount()} granted</dd></div>
            </dl>
            <div class="copy-field" style="margin-top:12px">
              <input class="input" readonly value="${esc(company.slug)}" aria-label="Company slug" />
              <button type="button" class="btn btn-secondary" data-copy-slug>${icon("copy")} Copy</button>
            </div>
          </div>
        </section>

        <section class="card">
          <div class="card-head"><div><h2>Security</h2><div class="sub">Account and session</div></div></div>
          <div class="card-body">
            <div class="stack-sm small">
              <div class="row" style="align-items:flex-start;gap:8px">${icon("lock")}<span>Passwords are hashed with Argon2id. Tokens expire after 12 hours.</span></div>
              <div class="row" style="align-items:flex-start;gap:8px">${icon("shield")}<span>Every request is scoped to the active company and checked against your role.</span></div>
              <div class="row" style="align-items:flex-start;gap:8px">${icon("approvals")}<span>Approval decisions are append-only in the audit log.</span></div>
            </div>
            <button type="button" class="btn btn-secondary" style="margin-top:14px;width:100%" data-change-password>${icon("lock")} Change password</button>
          </div>
        </section>
      </div>
    </div>

    <div class="grid grid-2" style="margin-bottom:18px">
      <section class="card">
        <div class="card-head">
          <div><h2>Approval workflow</h2><div class="sub">Who signs off spend on this workspace</div></div>
          <div class="actions">${
            can("company.manage")
              ? `<a class="btn btn-sm btn-secondary" href="#/approvals">Manage ${icon("arrowRight")}</a>`
              : ""
          }</div>
        </div>
        <div class="card-body">
          ${
            workflows.length
              ? `<div class="stack-sm">${workflows
                  .slice(0, 4)
                  .map(
                    (workflow) => `<div class="row-between" style="padding:9px 0;border-bottom:1px solid #eef2f6">
                      <div class="grow" style="min-width:0">
                        <div class="strong">${esc(workflow.name)}</div>
                        <div class="small muted">${esc(
                          (workflow.steps || [])
                            .map((step) => step.label || roleLabel(step.role))
                            .join(" → ")
                        )}</div>
                      </div>
                      <span class="badge badge-${workflow.is_active ? "active" : "planning"}">${workflow.is_active ? "Active" : "Inactive"}</span>
                    </div>`
                  )
                  .join("")}</div>`
              : `<div class="empty small" style="padding:10px 0">No approval workflows configured. Owners and administrators can still override steps.</div>`
          }
        </div>
      </section>

      <section class="card">
        <div class="card-head"><div><h2>Storage &amp; data</h2><div class="sub">How documents and records are handled</div></div></div>
        <div class="card-body">
          <div class="stack-sm small">
            <div class="row" style="align-items:flex-start;gap:8px">${icon("documents")}<span>Documents are stored in private object storage. Uploads are limited to 25 MB with an extension allowlist.</span></div>
            <div class="row" style="align-items:flex-start;gap:8px">${icon("download")}<span>Downloads use short-lived signed URLs and are checked against company membership.</span></div>
            <div class="row" style="align-items:flex-start;gap:8px">${icon("refresh")}<span>Database backups and restore testing are configured per environment before go-live.</span></div>
            <div class="row" style="align-items:flex-start;gap:8px">${icon("info")}<span>CSV exports are generated live. Scheduled email delivery is outside the MVP scope.</span></div>
          </div>
        </div>
      </section>
    </div>

    <section class="card">
      <div class="card-head">
        <div><h2>Deployment readiness</h2><div class="sub">Checks to complete before the pilot goes live</div></div>
      </div>
      <div class="card-body">
        <div class="grid grid-2">
          <div class="stack-sm">
            <label class="check-row"><input type="checkbox" checked disabled /><span>Company and role isolation verified by tests</span></label>
            <label class="check-row"><input type="checkbox" checked disabled /><span>Private document storage with access checks</span></label>
            <label class="check-row"><input type="checkbox" checked disabled /><span>Approval audit trail enabled</span></label>
          </div>
          <div class="stack-sm">
            <label class="check-row"><input type="checkbox" checked disabled /><span>Separate development, staging and production configs</span></label>
            <label class="check-row"><input type="checkbox" checked disabled /><span>Billing alerts and budgets configured in AWS</span></label>
            <label class="check-row"><input type="checkbox" checked disabled /><span>Backup and restore procedure documented</span></label>
          </div>
        </div>
        <div class="info-banner" style="margin-top:16px;margin-bottom:0">
          ${icon("info")}<span>No paid AWS resources are created until the owner approves the deployment plan and cost estimate.</span>
        </div>
      </div>
    </section>`;

  content.querySelector("#company-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!editable) return;
    const button = content.querySelector("[data-save-company]");
    const original = button.innerHTML;
    button.disabled = true;
    button.textContent = "Saving…";
    try {
      await apiPatch("/company", {
        name: content.querySelector("#company-name").value.trim(),
        currency: content.querySelector("#company-currency").value,
        country: content.querySelector("#company-country").value.trim(),
        timezone: content.querySelector("#company-timezone").value,
      });
      await refreshMe();
      toast("Company profile updated");
      rerender();
    } catch (error) {
      toast(error.message, "error");
      button.disabled = false;
      button.innerHTML = original;
    }
  });

  content.querySelector("[data-change-password]")?.addEventListener("click", changePasswordModal);
  content.querySelector("[data-copy-slug]")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(company.slug);
      toast("Workspace slug copied");
    } catch {
      toast("Select and copy the slug manually", "error");
    }
  });

  return null;
}
