import { apiDelete, apiGet, apiPatch, apiPost } from "../api.js";
import { can, currentUser, state } from "../store.js";
import { esc, fmtDate, roleLabel, statusLabel } from "../format.js";
import { icon } from "../icons.js";
import { avatar, confirmDialog, emptyState, formModal, openModal, spinner, toast } from "../ui.js";
import { pageHead } from "./shared.js";

const ROLE_INFO = {
  owner: {
    tone: "purple",
    text: "Full control of the company, users, settings and every commercial record.",
  },
  admin: {
    tone: "purple",
    text: "Manages people, projects, finance, procurement and approvals.",
  },
  project_manager: {
    tone: "blue",
    text: "Runs projects, tasks, budgets, procurement and site reports. First approval step by default.",
  },
  finance: {
    tone: "teal",
    text: "Owns budgets, the expense ledger, commitments and financial approvals.",
  },
  procurement: {
    tone: "amber",
    text: "Runs suppliers, purchase requests and LPOs, and can approve procurement steps.",
  },
  site_engineer: {
    tone: "green",
    text: "Updates tasks and files site reports, photos and documents. Read-only commercial access.",
  },
  viewer: {
    tone: "slate",
    text: "Read-only access to projects, programmes, commercial data and documents.",
  },
};

const INVITE_ROLES = ["owner", "admin", "project_manager", "finance", "procurement", "site_engineer", "viewer"];

function inviteLink(invitation) {
  const base = `${window.location.origin}${window.location.pathname}`;
  return `${base}#/accept-invite?token=${invitation.invite_token}`;
}

async function copyText(value) {
  try {
    await navigator.clipboard.writeText(value);
    toast("Invitation link copied");
    return true;
  } catch {
    return false;
  }
}

function showInviteLink(invitation) {
  const link = inviteLink(invitation);
  openModal({
    title: "Invitation ready",
    subtitle: `${invitation.email} · ${roleLabel(invitation.role)}`,
    body: `
      <div class="info-banner">${icon("mail")}<span>Email delivery is not configured in the MVP. Share this secure link directly with the invitee.</span></div>
      <div class="field">
        <label for="invite-link">Invitation link</label>
        <div class="copy-field">
          <input class="input" id="invite-link" readonly value="${esc(link)}" />
          <button type="button" class="btn btn-secondary" data-copy>${icon("copy")} Copy</button>
        </div>
        <span class="field-hint">The link expires ${esc(fmtDate(invitation.expires_at))}. Only the invited email can accept it.</span>
      </div>`,
    footer: `<button type="button" class="btn btn-primary" data-close>Done</button>`,
    onMount: (api) => {
      const input = api.wrapper.querySelector("#invite-link");
      api.wrapper.querySelector("[data-close]").addEventListener("click", api.close);
      api.wrapper.querySelector("[data-copy]").addEventListener("click", async () => {
        const copied = await copyText(link);
        if (!copied) {
          input.focus();
          input.select();
          try {
            document.execCommand("copy");
            toast("Invitation link copied");
          } catch {
            toast("Select and copy the link manually", "error");
          }
        }
      });
    },
  });
}

function openInviteModal(onDone) {
  const roles = state.me?.role === "owner" ? INVITE_ROLES : INVITE_ROLES.filter((role) => role !== "owner");
  formModal({
    title: "Invite a team member",
    subtitle: "They will join this company with the role you choose.",
    fields: [
      { name: "email", label: "Email address", type: "email", required: true, span: 2, placeholder: "name@company.com" },
      {
        name: "role",
        label: "Role",
        type: "select",
        options: roles.map((role) => ({ value: role, label: roleLabel(role) })),
        default: "project_manager",
        span: 2,
      },
    ],
    values: { role: "project_manager" },
    submitLabel: "Create invitation",
    onSubmit: async (values) => {
      const invitation = await apiPost("/invitations", {
        email: values.email,
        role: values.role,
      });
      showInviteLink(invitation);
      onDone?.(invitation);
    },
  });
}

/* -------------------------------------------------------------------------- */
/* Main view                                                                  */
/* -------------------------------------------------------------------------- */
export async function render(container) {
  const store = { members: [], invitations: [], tab: "members" };
  const user = currentUser();
  const manage = can("users.manage");

  container.innerHTML = `
    ${pageHead({
      eyebrow: "Company",
      title: "Team & access",
      sub: "People, roles and the invitations that are still open.",
      actions: [
        manage
          ? `<button class="btn btn-primary" data-invite>${icon("mail")} Invite member</button>`
          : "",
      ].filter(Boolean),
    })}
    <div class="kpi-grid" id="team-kpis">${spinner("Loading team…")}</div>
    <div class="tabs" id="team-tabs">
      <button class="tab active" data-team-tab="members">Members</button>
      ${manage ? `<button class="tab" data-team-tab="invitations">Invitations</button>` : ""}
      <button class="tab" data-team-tab="roles">Roles &amp; permissions</button>
    </div>
    <div id="team-body">${spinner("Loading team…")}</div>`;

  const kpis = container.querySelector("#team-kpis");
  const body = container.querySelector("#team-body");

  function paintKpis() {
    const active = store.members.filter((member) => member.status === "active").length;
    const leaders = store.members.filter((member) => ["owner", "admin"].includes(member.role)).length;
    const pending = store.invitations.filter((invitation) => invitation.status === "pending").length;
    kpis.innerHTML = `
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon blue">${icon("users")}</span><span>Team members</span></div><div class="kpi-value">${store.members.length}</div><div class="kpi-foot">${active} active</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon purple">${icon("shield")}</span><span>Owners &amp; admins</span></div><div class="kpi-value">${leaders}</div><div class="kpi-foot">Elevated access</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon amber">${icon("mail")}</span><span>Open invitations</span></div><div class="kpi-value">${pending}</div><div class="kpi-foot">${manage ? "Awaiting acceptance" : "Visible to admins"}</div></div>
      <div class="kpi"><div class="kpi-top"><span class="kpi-icon teal">${icon("lock")}</span><span>Permissions</span></div><div class="kpi-value">7</div><div class="kpi-foot">Roles with scoped access</div></div>`;
  }

  function memberRows() {
    return store.members
      .map((member) => {
        const isSelf = member.is_you || member.user_id === user?.id;
        const canEdit = manage && !isSelf;
        return `<tr>
          <td>
            <div class="cell-with-icon">
              ${avatar(member.full_name, member.role === "owner" ? "amber" : "")}
              <div>
                <div class="title-cell">${esc(member.full_name)}${isSelf ? ` <span class="badge badge-planning">You</span>` : ""}</div>
                <div class="sub-cell">${esc(member.email)}</div>
              </div>
            </div>
          </td>
          <td>
            ${
              canEdit
                ? `<select class="select" style="min-width:150px;min-height:32px;padding:6px 28px 6px 9px;font-size:12px" data-member-role="${esc(member.id)}">${INVITE_ROLES.map(
                    (role) => `<option value="${role}" ${member.role === role ? "selected" : ""}>${esc(roleLabel(role))}</option>`
                  ).join("")}</select>`
                : `<span class="badge badge-${ROLE_INFO[member.role]?.tone || "planning"}">${esc(member.role_label || roleLabel(member.role))}</span>`
            }
          </td>
          <td><span class="badge badge-${member.status === "active" ? "active" : "planning"}">${esc(statusLabel(member.status))}</span></td>
          <td>${esc(fmtDate(member.created_at))}</td>
          <td class="actions">
            ${
              canEdit
                ? `<button class="btn btn-sm btn-ghost" data-member-remove="${esc(member.id)}" data-member-name="${esc(member.full_name)}" title="Remove from company">${icon("trash")}</button>`
                : ""
            }
          </td>
        </tr>`;
      })
      .join("");
  }

  function paintMembers() {
    if (!store.members.length) {
      body.innerHTML = emptyState("users", "No team members", "Invite colleagues to collaborate on projects.");
      return;
    }
    body.innerHTML = `<div class="card"><div class="table-wrap"><table class="table">
      <thead><tr><th>Member</th><th>Role</th><th>Status</th><th>Joined</th><th class="actions"></th></tr></thead>
      <tbody>${memberRows()}</tbody>
    </table></div></div>`;

    body.querySelectorAll("[data-member-role]").forEach((select) => {
      select.addEventListener("change", async () => {
        try {
          await apiPatch(`/team/${select.dataset.memberRole}`, { role: select.value });
          toast("Role updated");
          await load();
        } catch (error) {
          toast(error.message, "error");
          await load();
        }
      });
    });
    body.querySelectorAll("[data-member-remove]").forEach((button) => {
      button.addEventListener("click", async () => {
        const confirmed = await confirmDialog({
          title: `Remove ${button.dataset.memberName}?`,
          message:
            "They will lose access to this company. Their historical actions remain in the audit log.",
          confirmLabel: "Remove member",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/team/${button.dataset.memberRemove}`);
          toast("Team member removed");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
  }

  function paintInvitations() {
    if (!manage) {
      body.innerHTML = `<div class="info-banner warn">${icon("lock")}<span>Only owners and administrators can manage invitations.</span></div>`;
      return;
    }
    const pending = store.invitations.filter((invitation) => invitation.status === "pending");
    if (!store.invitations.length) {
      body.innerHTML = emptyState(
        "mail",
        "No invitations",
        "Invite a colleague to join this company.",
        `<button class="btn btn-primary" data-invite>${icon("mail")} Invite member</button>`
      );
      body.querySelector("[data-invite]")?.addEventListener("click", () => openInviteModal(load));
      return;
    }
    body.innerHTML = `
      <div class="notice" style="margin-bottom:16px">${icon("mail")}<div><strong>${pending.length} invitation${pending.length === 1 ? "" : "s"} awaiting acceptance</strong><p>Share links directly with invitees. Tokens are single-use and expire automatically.</p></div></div>
      <div class="card"><div class="table-wrap"><table class="table">
        <thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Invited</th><th>Expires</th><th class="actions">Actions</th></tr></thead>
        <tbody>${store.invitations
          .map(
            (invitation) => `<tr>
              <td class="title-cell">${esc(invitation.email)}</td>
              <td>${esc(roleLabel(invitation.role))}</td>
              <td><span class="badge badge-${invitation.status === "accepted" ? "accepted" : invitation.status === "pending" ? "pending" : "rejected"}">${esc(statusLabel(invitation.status))}</span></td>
              <td>${esc(fmtDate(invitation.created_at, "short"))}</td>
              <td>${esc(fmtDate(invitation.expires_at, "short"))}</td>
              <td class="actions">
                ${
                  invitation.status === "pending"
                    ? `<button class="btn btn-sm btn-ghost" data-invitation-revoke="${esc(invitation.id)}" title="Revoke">${icon("close")} Revoke</button>`
                    : ""
                }
              </td>
            </tr>`
          )
          .join("")}</tbody>
      </table></div></div>`;
    body.querySelectorAll("[data-invitation-revoke]").forEach((button) => {
      button.addEventListener("click", async () => {
        const confirmed = await confirmDialog({
          title: "Revoke this invitation?",
          message: "The invitation link will stop working immediately.",
          confirmLabel: "Revoke invitation",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await apiPost(`/invitations/${button.dataset.invitationRevoke}/revoke`);
          toast("Invitation revoked");
          await load();
        } catch (error) {
          toast(error.message, "error");
        }
      });
    });
    body.querySelectorAll("[data-invite]").forEach((button) =>
      button.addEventListener("click", () => openInviteModal(load))
    );
  }

  function paintRoles() {
    body.innerHTML = `<div class="grid grid-3">${INVITE_ROLES.map((role) => {
      const info = ROLE_INFO[role] || {};
      const count = store.members.filter((member) => member.role === role).length;
      return `<div class="card"><div class="card-body">
        <div class="row-between" style="margin-bottom:10px">
          <span class="badge badge-${info.tone || "planning"}">${esc(roleLabel(role))}</span>
          <span class="count-badge">${count}</span>
        </div>
        <p class="small muted" style="line-height:1.6">${esc(info.text || "")}</p>
      </div></div>`;
    }).join("")}</div>
    <div class="notice" style="margin-top:16px">${icon("shield")}<div><strong>Least privilege by default</strong><p>Company owners and administrators can override approval steps. Everyone else only sees the modules their role allows, and multi-company data stays isolated.</p></div></div>`;
  }

  function paintBody() {
    container.querySelectorAll("[data-team-tab]").forEach((tab) =>
      tab.classList.toggle("active", tab.dataset.teamTab === store.tab)
    );
    if (store.tab === "members") paintMembers();
    else if (store.tab === "invitations") paintInvitations();
    else paintRoles();
  }

  async function load() {
    body.innerHTML = spinner("Loading team…");
    const tasks = [apiGet("/team")];
    tasks.push(manage ? apiGet("/invitations").catch(() => []) : Promise.resolve([]));
    const [members, invitations] = await Promise.all(tasks);
    store.members = members || [];
    store.invitations = invitations || [];
    paintKpis();
    paintBody();
  }

  container.querySelectorAll("[data-team-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      store.tab = tab.dataset.teamTab;
      paintBody();
    });
  });
  container.querySelector("[data-invite]")?.addEventListener("click", () => openInviteModal(load));

  await load();
  return null;
}
