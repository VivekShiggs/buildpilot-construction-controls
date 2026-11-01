import { apiPost, apiRequest } from "../api.js";
import { applyAuth, navigate } from "../runtime.js";
import { esc } from "../format.js";
import { icon } from "../icons.js";
import { toast } from "../ui.js";

const PASSWORD = "DemoPass123!";
const IS_LOCAL = ["localhost", "127.0.0.1", ""].includes(window.location.hostname);

const DEMO_USERS = [
  { email: "owner@buildpilot.dev", label: "Owner" },
  { email: "pm@buildpilot.dev", label: "Project manager" },
  { email: "finance@buildpilot.dev", label: "Finance" },
  { email: "procurement@buildpilot.dev", label: "Procurement" },
  { email: "site@buildpilot.dev", label: "Site engineer" },
  { email: "viewer@buildpilot.dev", label: "Viewer" },
];

function brandMarkup() {
  return `<a class="brand" href="#/login" aria-label="BuildPilot home">
    <span class="brand-mark">${icon("building")}</span>
    <span>
      <span class="brand-name">BuildPilot</span>
      <span class="brand-sub">Construction control</span>
    </span>
  </a>`;
}

function asideMarkup() {
  return `<aside class="auth-aside">
    ${brandMarkup()}
    <div class="auth-copy">
      <span class="auth-eyebrow">Built for delivery teams</span>
      <h1>Every project.<br /><em>Under control.</em></h1>
      <p>Budgets, procurement, site progress and approvals in one secure workspace — from first BOQ line to final handover.</p>
      <div class="auth-features">
        <div class="auth-feature"><strong>Project controls</strong><span>Programme, tasks and site reporting.</span></div>
        <div class="auth-feature"><strong>Commercial</strong><span>BOQ, commitments and forecasts.</span></div>
        <div class="auth-feature"><strong>Governance</strong><span>Role permissions and approvals.</span></div>
      </div>
    </div>
    <div class="auth-aside-foot">
      <span>Private by design</span><span class="dot"></span>
      <span>Multi-company isolation</span><span class="dot"></span>
      <span>English</span>
    </div>
  </aside>`;
}

function authShell(body) {
  return `<div class="auth-shell">
    ${asideMarkup()}
    <main class="auth-main">
      <div class="auth-card">
        <div class="auth-mobile-brand">${brandMarkup()}</div>
        ${body}
      </div>
    </main>
  </div>`;
}

function showError(root, message) {
  const box = root.querySelector("#auth-error");
  if (!box) return;
  box.textContent = message;
  box.classList.remove("hidden");
}

function clearError(root) {
  root.querySelector("#auth-error")?.classList.add("hidden");
}

async function withButton(button, run) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Please wait…";
  try {
    await run();
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

/* -------------------------------------------------------------------------- */
/* Login                                                                      */
/* -------------------------------------------------------------------------- */
export function renderLogin(root) {
  root.innerHTML = authShell(`
    <h1 class="auth-title">Welcome back</h1>
    <p class="auth-subtitle">Sign in to your company workspace.</p>
    <div id="auth-error" class="modal-error hidden"></div>
    <form class="auth-form" id="login-form" novalidate>
      <div class="field">
        <label for="login-email">Work email</label>
        <input class="input" id="login-email" name="email" type="email" autocomplete="username" value="${IS_LOCAL ? "owner@buildpilot.dev" : ""}" required />
      </div>
      <div class="field">
        <label for="login-password">Password</label>
        <input class="input" id="login-password" name="password" type="password" autocomplete="current-password" value="${IS_LOCAL ? PASSWORD : ""}" required />
      </div>
      <button type="submit" class="btn btn-primary btn-lg">Sign in</button>
    </form>
    <p class="auth-alt">New to BuildPilot? <a href="#/register">Create a company account</a></p>
    ${
      IS_LOCAL
        ? `<div class="demo-box">
            <h4>Local demo accounts · password ${esc(PASSWORD)}</h4>
            <div class="demo-chips">
              ${DEMO_USERS.map(
                (user) =>
                  `<button type="button" class="demo-chip" data-demo-email="${esc(user.email)}">${esc(user.label)}</button>`
              ).join("")}
            </div>
          </div>`
        : ""
    }
  `);

  root.querySelectorAll("[data-demo-email]").forEach((chip) => {
    chip.addEventListener("click", () => {
      root.querySelector("#login-email").value = chip.dataset.demoEmail;
      root.querySelector("#login-password").value = PASSWORD;
      root.querySelector("#login-email").focus();
    });
  });

  const form = root.querySelector("#login-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError(root);
    const button = form.querySelector("button[type=submit]");
    const email = form.email.value.trim();
    const password = form.password.value;
    if (!email || !password) {
      showError(root, "Enter your email and password.");
      return;
    }
    await withButton(button, async () => {
      try {
        const data = await apiPost("/auth/login", { email, password });
        await applyAuth(data);
        toast(`Welcome back, ${data.user.full_name.split(" ")[0]}`);
        navigate("dashboard", true);
      } catch (error) {
        showError(root, error.message || "Unable to sign in.");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Register                                                                   */
/* -------------------------------------------------------------------------- */
export function renderRegister(root) {
  root.innerHTML = authShell(`
    <h1 class="auth-title">Create your workspace</h1>
    <p class="auth-subtitle">Set up your company and owner account. You can invite your team next.</p>
    <div id="auth-error" class="modal-error hidden"></div>
    <form class="auth-form" id="register-form" novalidate>
      <div class="field">
        <label for="reg-company">Company name</label>
        <input class="input" id="reg-company" name="company" autocomplete="organization" placeholder="e.g. Northline Construction" required />
      </div>
      <div class="field-row">
        <div class="field">
          <label for="reg-name">Your full name</label>
          <input class="input" id="reg-name" name="name" autocomplete="name" required />
        </div>
        <div class="field">
          <label for="reg-currency">Currency</label>
          <select class="select" id="reg-currency" name="currency">
            ${["USD", "EUR", "GBP", "CAD", "AUD", "AED", "KES", "ZAR", "INR", "SGD"]
              .map((c) => `<option value="${c}">${c}</option>`)
              .join("")}
          </select>
        </div>
      </div>
      <div class="field">
        <label for="reg-email">Work email</label>
        <input class="input" id="reg-email" name="email" type="email" autocomplete="username" required />
      </div>
      <div class="field">
        <label for="reg-password">Password</label>
        <input class="input" id="reg-password" name="password" type="password" autocomplete="new-password" minlength="10" required />
        <span class="field-hint">At least 10 characters. Use a unique password.</span>
      </div>
      <div class="field">
        <label for="reg-country">Country <span class="muted">(optional)</span></label>
        <input class="input" id="reg-country" name="country" autocomplete="country-name" />
      </div>
      <button type="submit" class="btn btn-primary btn-lg">Create workspace</button>
    </form>
    <p class="auth-alt">Already have an account? <a href="#/login">Sign in</a></p>
    <p class="auth-alt small">By creating a workspace you agree to keep project data secure and access controlled.</p>
  `);

  const form = root.querySelector("#register-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError(root);
    const button = form.querySelector("button[type=submit]");
    const values = {
      company_name: form.company.value.trim(),
      full_name: form.name.value.trim(),
      email: form.email.value.trim(),
      password: form.password.value,
      currency: form.currency.value,
      country: form.country.value.trim(),
    };
    if (values.password.length < 10) {
      showError(root, "Password must be at least 10 characters.");
      return;
    }
    await withButton(button, async () => {
      try {
        const data = await apiPost("/auth/register", values);
        await applyAuth(data);
        toast("Workspace created. Add your first project.");
        navigate("dashboard", true);
      } catch (error) {
        showError(root, error.message || "Unable to create your workspace.");
      }
    });
  });
}

/* -------------------------------------------------------------------------- */
/* Accept invitation                                                          */
/* -------------------------------------------------------------------------- */
export async function renderAcceptInvite(root, params) {
  const token = params.get("token") || "";
  if (!token) {
    root.innerHTML = authShell(`
      <h1 class="auth-title">Invitation link required</h1>
      <p class="auth-subtitle">Open the full invitation link provided by your company administrator.</p>
      <a class="btn btn-primary btn-lg" href="#/login" style="width:100%;justify-content:center">Back to sign in</a>
    `);
    return;
  }

  root.innerHTML = authShell(`<div class="empty">${icon("clock")}<p>Checking your invitation…</p></div>`);
  let preview;
  try {
    preview = await apiRequest(`/invitations/preview?token=${encodeURIComponent(token)}`);
  } catch (error) {
    root.innerHTML = authShell(`
      <h1 class="auth-title">Invitation unavailable</h1>
      <p class="auth-subtitle">${esc(error.message)}</p>
      <a class="btn btn-primary btn-lg" href="#/login" style="width:100%;justify-content:center">Back to sign in</a>
    `);
    return;
  }

  if (!preview.valid) {
    root.innerHTML = authShell(`
      <h1 class="auth-title">Invitation ${esc(preview.reason || "unavailable")}</h1>
      <p class="auth-subtitle">Ask your administrator for a new invitation link.</p>
      <a class="btn btn-primary btn-lg" href="#/login" style="width:100%;justify-content:center">Back to sign in</a>
    `);
    return;
  }

  root.innerHTML = authShell(`
    <h1 class="auth-title">Join ${esc(preview.company_name)}</h1>
    <p class="auth-subtitle">You have been invited as <strong>${esc(preview.role.replace(/_/g, " "))}</strong>.</p>
    <div class="invite-preview">
      <span class="avatar">${esc(preview.email.slice(0, 1).toUpperCase())}</span>
      <div><strong>${esc(preview.email)}</strong><br /><span class="muted small">This invitation is tied to your email address.</span></div>
    </div>
    <div id="auth-error" class="modal-error hidden"></div>
    <form class="auth-form" id="invite-form" novalidate>
      <div class="field">
        <label for="invite-name">Full name</label>
        <input class="input" id="invite-name" name="name" autocomplete="name" required />
      </div>
      <div class="field">
        <label for="invite-password">Password</label>
        <input class="input" id="invite-password" name="password" type="password" autocomplete="new-password" minlength="10" required />
        <span class="field-hint">Already have an account? Enter your existing password instead.</span>
      </div>
      <button type="submit" class="btn btn-primary btn-lg">Accept invitation</button>
    </form>
  `);

  const form = root.querySelector("#invite-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError(root);
    const button = form.querySelector("button[type=submit]");
    await withButton(button, async () => {
      try {
        const data = await apiPost("/invitations/accept", {
          token,
          full_name: form.name.value.trim(),
          password: form.password.value,
        });
        await applyAuth(data);
        toast(`You have joined ${preview.company_name}`);
        navigate("dashboard", true);
      } catch (error) {
        showError(root, error.message || "Unable to accept the invitation.");
      }
    });
  });
}
