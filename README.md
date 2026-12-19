<div align="center">

<img src="docs/diagrams/banner.svg" alt="BuildPilot — construction project controls in one workspace" width="100%" />

<br />

**Budgets, BOQ, procurement, approvals, site reporting, documents and Primavera-style planning &amp; scheduling for construction delivery teams — in one secure, role-aware workspace.**

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.128-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Tests](https://img.shields.io/badge/tests-77%20passing-brightgreen)](#tests)
[![Release](https://img.shields.io/badge/release-v2.0.0-0B7285)](#features)
[![AWS](https://img.shields.io/badge/AWS-Terraform%20ready-FF9900?logo=amazonwebservices&logoColor=white)](docs/DEPLOYMENT.md)
[![License](https://img.shields.io/badge/license-Proprietary-red)](#license)

[Features](#features) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Quick start](#quick-start) · [Roles](#roles-and-permissions) · [Docs](#documentation)

</div>

---

## Why BuildPilot

Construction teams usually run projects across spreadsheets, WhatsApp threads and a dozen disconnected documents. BuildPilot puts the commercial, procurement and site side of a project into a single application with a shared source of truth:

- **One workspace per company** — projects, people, budgets and approvals stay isolated between tenants.
- **Money is traceable** — approved budget → commitments → expenses → forecast, with every approval recorded in an append-only audit trail.
- **Procurement is controlled** — purchase requests convert to local purchase orders only after the configured approval steps are complete.
- **The field is connected** — daily site reports capture progress, workforce, weather, materials and issues against the same project.
- **Roles actually restrict access** — permissions are enforced on the server for every write, not just hidden in the UI.
- **Programmes are controlled** — a built-in CPM engine, virtualised interactive Gantt, immutable baselines, progress workflow, resource levelling, cost loading, earned value, delay/TIA analysis, what-if scenarios and XER/MSPDI exchange.
- **No frontend build step** — the SPA is plain ES modules served by FastAPI, so the whole product runs with one process and zero Node tooling.

> **Status:** working product, **v2.0.0** (MVP plus the Advanced Planning & Scheduling module), run locally today. AWS infrastructure is written and validated in Terraform, but **nothing has been deployed and no paid cloud resources have been created**.

---

## Screenshots

<table>
  <tr>
    <td width="100%">
      <img src="docs/screenshots/17-planning-dashboard.png" alt="Planning dashboard with CPM KPIs, schedule health, critical activities, warnings and earned value" width="100%" />
      <br /><sub><b>Planning dashboard</b> — forecast finish, 14 critical activities, schedule warnings and EVM at a glance for Riverside Residences (64 activities, data date 18 Dec 2026).</sub>
    </td>
  </tr>
  <tr>
    <td width="100%">
      <img src="docs/screenshots/18-planning-gantt.png" alt="Interactive Gantt chart with critical path, baseline, logic and progress overlays" width="100%" />
      <br /><sub><b>Interactive Gantt</b> — virtualised timeline with day/week/month zoom, drag, resize, link drawing and critical/baseline/logic/progress overlays.</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="100%">
      <img src="docs/screenshots/02-dashboard.png" alt="Owner dashboard with portfolio KPIs, cash flow forecast and the approval queue" width="100%" />
      <br /><sub><b>Owner dashboard</b> — portfolio value, budget vs. committed and spent, cash-flow forecast and items awaiting a decision.</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/14-budget-boq.png" alt="Budget and bill of quantities with contingency and line items" width="100%" />
      <br /><sub><b>Budget &amp; BOQ</b> — versioned budgets, bill of quantities, contingency and CSV export.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/08-approvals.png" alt="Approval queue showing sequential workflow steps" width="100%" />
      <br /><sub><b>Approvals</b> — sequential steps by entity and amount, owner override, full history.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/07-procurement.png" alt="Purchase requests and local purchase orders" width="100%" />
      <br /><sub><b>Procurement</b> — requests, LPOs, suppliers and approval status in one flow.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/15-site-reports.png" alt="Daily site reports with progress, workforce and issues" width="100%" />
      <br /><sub><b>Site reports</b> — daily progress, workforce, weather, materials and flagged issues.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/16-model-3d.png" alt="Interactive 3D massing viewer with editable floors" width="100%" />
      <br /><sub><b>3D massing</b> — editable concept floors, area and height, rendered without external libraries.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/11-team-access.png" alt="Team and access management with roles" width="100%" />
      <br /><sub><b>Team &amp; access</b> — invitations, seven roles and scoped permissions.</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33.3%">
      <img src="docs/screenshots/03-projects.png" alt="Project portfolio" width="100%" />
      <br /><sub><b>Project portfolio</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/05-finance.png" alt="Finance ledger with expenses and commitments" width="100%" />
      <br /><sub><b>Finance</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/09-documents.png" alt="Private document register" width="100%" />
      <br /><sub><b>Documents</b></sub>
    </td>
  </tr>
  <tr>
    <td width="33.3%">
      <img src="docs/screenshots/04-tasks.png" alt="Task board" width="100%" />
      <br /><sub><b>Programme board</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/06-suppliers.png" alt="Supplier directory" width="100%" />
      <br /><sub><b>Suppliers</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/10-reports-exports.png" alt="CSV data packs and exports" width="100%" />
      <br /><sub><b>Reports &amp; exports</b></sub>
    </td>
  </tr>
  <tr>
    <td width="33.3%">
      <img src="docs/screenshots/01-sign-in.png" alt="Sign-in screen" width="100%" />
      <br /><sub><b>Sign in</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/13-project-overview.png" alt="Project overview with commercial position" width="100%" />
      <br /><sub><b>Project overview</b></sub>
    </td>
    <td width="33.3%">
      <img src="docs/screenshots/12-settings.png" alt="Company settings and security posture" width="100%" />
      <br /><sub><b>Settings &amp; security</b></sub>
    </td>
  </tr>
</table>

<p align="center"><sub>All screenshots use the seeded demo workspace <b>Northline Construction</b>. No customer data is included.</sub></p>

---

## Features

### Planning & scheduling (v2.0.0)

A Primavera P6-inspired **PLANNING & SCHEDULING** workspace with 14 tabs, built on its own CPM engine and additive `plan_*` tables (existing data is untouched).

| Capability | Detail |
| --- | --- |
| CPM engine | Whole-working-day forward/backward pass, FS/SS/FF/SF logic with lag, calendars and exceptions, `SNET`/`SNLT`/`FNET`/`FNLT`/`MSO`/`MFO`/`ALAP` constraints, total/free float, critical and near-critical flags, driving logic, retained logic and actionable warnings |
| WBS & activities | Hierarchical WBS with rollups, activity codes, tasks and milestones, per-activity calendars, bulk updates and filters |
| Interactive Gantt | Virtualised SVG/HTML timeline with row windowing (design target: 2,000+ activities), day/week/month zoom, drag to move, resize duration, draw links, baseline/critical/logic/progress overlays |
| Relationships & critical path | Filterable logic register, critical and near-critical views with driving predecessors and warning banners |
| Baselines | Draft → approved immutable snapshots; approved baselines reject edits, re-approval and rejection with `409`; deletion needs explicit authorisation and owner/admin, and is audited; activity-by-activity variance comparison |
| Progress | Draft → submitted → approved/rejected workflow; only approval moves live dates and actuals; rolling lookahead |
| Resources | Labour, equipment and material pool, assignments, daily/weekly/monthly histogram, capacity breaches and deterministic levelling (read-only preview; apply writes `SNET` constraints) |
| Cost loading & EVM | Cost allocations linked to BOQ items, reconciliation of planned, committed and actual cost, PV/EV/AC, SV/CV, SPI/CPI, EAC/ETC/VAC/TCPI, S-curve, cash flow and saved snapshots |
| Delay analysis | Delay register, EOT tracking and time impact analysis (TIA) over CPM |
| What-if scenarios | Activity duration/start and relationship lag adjustments, run without touching live data, promote to the live programme |
| Reports | Eight reports in CSV, XLSX and PDF (master schedule, critical path, baseline comparison, resources, progress, two-week lookahead, cost/EVM, delay/EOT/TIA) |
| Exchange | Primavera P6 XER and MS Project XML (MSPDI) export/import as a documented supported subset, with append or replace semantics |

See [docs/PLANNING.md](docs/PLANNING.md) for the module guide, [docs/SCHEDULING_ENGINE.md](docs/SCHEDULING_ENGINE.md) for the CPM specification and [docs/IMPORT_EXPORT.md](docs/IMPORT_EXPORT.md) for reports and exchange formats.

### Commercial control

| Capability | Detail |
| --- | --- |
| Budget versions | Draft and approved versions per project, contingency percentage, automatic totals |
| Bill of quantities | Coded line items with category, quantity, unit, rate and amount; inline editing |
| Expenses | Draft → submitted → approved → paid / rejected, supplier and category tracking |
| Commitments | Open commitments from issued LPOs, reflected in available budget |
| Forecast | Actual + committed + pending against approved budget, portfolio and per project |
| Exports | Budget, expense and project registers as CSV |

### Procurement & suppliers

| Capability | Detail |
| --- | --- |
| Purchase requests | Multi-line requests with required-by date, estimated value and approval state |
| Local purchase orders | Created from approved requests, issued to a supplier, tracked to close |
| Supplier directory | Contacts, trade category, rating, active/paused status and open commitments |
| Approval routing | Requests, LPOs and expenses follow configurable workflows by amount |

### Approvals & audit

- Sequential approval steps with role-based assignees and a visible step tracker.
- Amount thresholds select the workflow automatically (for example, LPOs above a limit need finance sign-off).
- Owners and administrators can override a stalled step; every decision is written to an append-only audit log with actor, timestamp and comment.
- Rejections return the document to draft with the reason preserved.

### Projects, programme & site

- Project portfolio with code, client, location, contract value, status, progress and dates.
- Programme board (to do / in progress / blocked / done) with assignee, priority, due date and overdue flags.
- Daily site reports: progress narrative, workforce count, weather, materials used, issues and photo attachments.
- Project-level team, documents and 3D massing tabs.

### Documents

- Private uploads scoped to company and project, with category and optional linking.
- Extension allowlist and 25 MB size limit; downloads are permission-checked on every request.
- Local filesystem in development, private S3 with presigned URLs on AWS.

### Reporting

- Role-aware dashboards: owners see portfolio health, finance sees spend and commitments, procurement sees live orders, site engineers see their tasks and reports.
- Company-scoped CSV packs: project register, expense ledger, task register, procurement register, approval audit and site reports.
- CSV formula-injection escaping on export.

### 3D massing

A lightweight, dependency-free viewer renders editable floor plates as an interactive axonometric model, with live floor count, footprint, height and gross area. It is a concept massing tool, not a BIM viewer.

---

## Roles and permissions

Seven roles ship with the MVP. Permissions are defined once in [`backend/app/permissions.py`](backend/app/permissions.py) and enforced by the API; the UI hides unavailable actions as defence in depth.

| Capability | Owner / Admin | Project manager | Finance | Procurement | Site engineer | Viewer |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| Company settings & users | ✅ | — | — | — | — | — |
| Create / edit projects | ✅ | ✅ | — | — | — | — |
| Delete projects | ✅ | — | — | — | — | — |
| Programme (tasks) | ✅ | ✅ | — | — | ✅ | — |
| Budgets & BOQ | ✅ | ✅ | ✅ | — | — | — |
| Expenses & commitments | ✅ | — | ✅ | — | — | — |
| Suppliers | ✅ | — | — | ✅ | — | — |
| Purchase requests & LPOs | ✅ | ✅ | — | ✅ | ✅ | — |
| Approve / reject | ✅ | ✅ | ✅ | ✅ | — | — |
| Site reports | ✅ | ✅ | — | — | ✅ | — |
| Documents | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| 3D massing edit | ✅ | ✅ | — | — | ✅ | — |
| Planning — view & reports | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Planning — edit programme (WBS, activities, logic, calendars, scenarios, delay, imports) | ✅ | ✅ | — | — | — | — |
| Planning — baselines (create / edit / delete) | ✅ | ✅ | — | — | — | — |
| Planning — approve / reject (progress updates and baselines) | ✅ | ✅ | ✅ | — | — | — |
| Planning — submit progress updates | ✅ | ✅ | — | — | ✅ | — |
| Planning — resources & levelling | ✅ | ✅ | — | ✅ | — | — |
| Planning — cost allocations & EVM snapshots | ✅ | ✅ | ✅ | — | — | — |
| Reports & exports | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Audit log | ✅ | — | — | — | — | — |

Owners and administrators can also switch company context, manage invitations and change member roles. Every query is scoped by `company_id`, so cross-tenant identifiers return `404`.

---

## Architecture

<div align="center">
  <img src="docs/diagrams/architecture.svg" alt="Architecture: browser SPA to CloudFront, ALB, FastAPI on ECS, RDS PostgreSQL, private S3, Secrets Manager and CloudWatch" width="100%" />
</div>

**Request path:** browser → CloudFront (TLS, security headers) → Application Load Balancer → FastAPI on ECS Fargate → RDS PostgreSQL / private S3.

### Stack

| Layer | Choice | Notes |
| --- | --- | --- |
| API | FastAPI 0.128 | Async-friendly routing, OpenAPI docs, typed settings |
| Data | SQLAlchemy 2 + Alembic | 44 tables (22 core + 22 planning), explicit migrations, PostgreSQL 16 |
| Scheduling | In-house Python CPM engine | Deterministic forward/backward pass, working-day calendars, constraints, float, driving logic, warnings |
| Exchange | Stdlib-only reports and P6 XER / MSPDI | CSV, minimal OOXML XLSX and generated PDF; XER and MS Project XML subset |
| Validation | Pydantic v2 | Request/response schemas and environment validation |
| Auth | Argon2id + JWT | Bearer tokens, login throttling, `X-Company-Id` tenant header |
| Frontend | Vanilla ES modules | No build step, no third-party runtime assets, CSP `script-src 'self'` |
| Storage | Local / private S3 | Extension allowlist, size limit, presigned downloads |
| Infrastructure | Terraform | VPC, ECS Fargate, ALB, RDS, S3, CloudFront, IAM, alarms, AWS Budget |
| CI | GitHub Actions | `pytest` plus `terraform fmt -check` and `validate` |

---

## Quick start

Requirements: **Python 3.9+** (3.12 recommended). Node, Docker and PostgreSQL are not needed for local development.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.development.example .env.development   # optional; defaults work
python -m backend.app.seed                     # idempotent core demo workspace
python -m backend.app.seed_planning            # RIV-001 planning demo (64 activities, 95 links)
uvicorn backend.app.main:app --reload --port 8000
```

Open <http://127.0.0.1:8000>, sign in as `owner@buildpilot.dev` / `DemoPass123!`, then open **PLANNING & SCHEDULING → Planning Dashboard** in the sidebar (or go straight to `#/planning/dashboard`) and select **RIV-001 — Riverside Residences**. `python -m backend.app.seed_planning --force` rebuilds only the RIV-001 planning programme and its seed-owned valuation expenses.

To share on your LAN, bind to all interfaces:

```bash
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
# then open http://<your-lan-ip>:8000
```

### Demo accounts

Password for every seeded account: `DemoPass123!`

| Email | Role |
| --- | --- |
| `owner@buildpilot.dev` | Owner |
| `pm@buildpilot.dev` | Project manager |
| `finance@buildpilot.dev` | Finance |
| `procurement@buildpilot.dev` | Procurement |
| `site@buildpilot.dev` | Site engineer |
| `viewer@buildpilot.dev` | Viewer |

Demo data lives in `var/` (database, uploads, logs) and is ignored by git. Delete `var/` and reseed after schema changes.

---

## Tests

```bash
pytest
```

```
77 passed
```

The suite covers authentication, invitations, role permissions, cross-company isolation, projects, tasks, budgets and BOQ, expense approvals, procurement, documents, CSV exports, audit scoping and the 3D model payload, plus **41 planning tests**: CPM engine semantics (logic types, lags, calendars, constraints, float, criticality, driving logic, retained logic, warnings), planning API workflows and permissions, baselines and immutability, progress approval, resources and levelling, cost loading and EVM, delay/TIA, scenarios, all report formats, XER/MSPDI round-trips and import error paths. The full matrix and manual acceptance evidence live in [docs/ACCEPTANCE_TESTS.md](docs/ACCEPTANCE_TESTS.md) and [docs/PLANNING.md](docs/PLANNING.md).

---

## Database migrations

Development uses `create_all` for speed; deployments use Alembic:

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe change"
```

The container entrypoint runs `alembic upgrade head` when `RUN_MIGRATIONS=1`.

---

## Docker

```bash
docker compose -f docker-compose.dev.yml up --build
```

Starts PostgreSQL 16 plus the app, runs migrations and seeds demo data on <http://localhost:8000>. `docker-compose.staging.yml` targets a real PostgreSQL and S3 configuration.

---

## AWS deployment

The repository includes a complete Terraform stack in [`infra/terraform/`](infra/terraform/):

- VPC with public/private subnets across two AZs, NAT gateway and S3 gateway endpoint
- ECR with image scanning and lifecycle policy
- ECS Fargate service with autoscaling, health checks and CloudWatch logs
- ALB restricted to CloudFront's origin prefix list
- RDS PostgreSQL 16, encrypted, private subnets, automated backups
- Private S3 bucket for documents (versioning, SSE, public access blocked)
- Secrets Manager for `DATABASE_URL` and `SECRET_KEY`
- CloudFront with HTTPS, security headers and cache rules
- CloudWatch alarms, SNS alerts and a monthly AWS Budget

**Nothing has been deployed.** No domain has been purchased and no AWS resources exist. Before creating anything, read:

1. [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md) — monthly cost envelope and approval checklist.
2. [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — staging and production procedure.
3. [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) — every environment variable and secret.

Staging and production refuse to start when `SECRET_KEY` is the development default, the database is SQLite, storage is not S3, or `DEBUG` is true.

---

## Security

- Argon2id password hashes, login throttling and JWT expiry with token versioning.
- Every query is scoped by `company_id`; cross-tenant IDs return `404`.
- Server-side permission checks on every write; the UI hides controls as defence in depth.
- Append-only audit log for approvals and sensitive actions.
- Private S3 objects, AES-256 encryption and short-lived presigned downloads.
- CSP `script-src 'self'`, no inline handlers, no third-party frontend assets.
- Upload size limit, extension allowlist and CSV formula-injection escaping.
- HSTS and conservative security headers in staging/production.

Found a vulnerability? Please follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

---

## Project structure

```
backend/app/
  config.py        environment-driven settings and guard rails
  database.py      engine/session, development create_all
  models.py        SQLAlchemy models (44 tables)
  schemas.py       Pydantic request/response models
  permissions.py   role → permission matrix incl. seven planning permissions
  security.py      Argon2id, JWT, throttling
  routers/         auth, projects, tasks, budgets, finance, suppliers,
                   procurement, approvals, site reports, documents,
                   dashboard, reports, team, invitations
  routers/planning/ core, controls, analysis, io (90 planning routes)
  services/        approvals, audit, finance, storage, numbering, CSV
  services/scheduling/  calendars.py, cpm.py (in-house CPM engine)
  services/planning/    core, controls, analysis
  seed_planning.py realistic RIV-001 planning programme seed
  seed.py          idempotent demo dataset
frontend/
  index.html       SPA shell
  assets/css/      design system + planning.css
  assets/js/       router, API client, stores, charts, 3D viewer, views/
  assets/js/views/planning/  index, shared, gantt, core, delivery, commercial
migrations/        Alembic environment, core schema and planning migration
infra/terraform/   AWS infrastructure as code
scripts/           database/document backup, restore and verification
tests/             pytest suite (77 tests)
docs/              planning, engine, exchange, deployment, environment,
                   cost, acceptance and screenshots
```

---

## Scope and roadmap

**Released (v2.0.0):** multi-tenant projects, programme, budgets and BOQ, expenses and commitments, suppliers, purchase requests and LPOs, configurable approvals with audit, site reports, private documents, CSV exports, role-aware dashboards, 3D massing, and the full **Planning & Scheduling** module (CPM engine, 14-tab workspace, interactive Gantt, baselines, progress, resources/levelling, cost loading, EVM, delay/TIA, scenarios, eight PDF/XLSX/CSV reports, P6 XER and MS Project XML exchange).

**Deliberately out of scope:** advanced BIM coordination, AI automation, native mobile apps, enterprise ERP integrations, scheduled email/PDF delivery, payment processing, and certified Primavera/Microsoft Project interoperability (XER/MSPDI exchange is a documented supported subset).

**Known planning limits:** whole-working-day granularity, heuristic (not optimal) levelling, activity-based EVM, analytical (non-contractual) TIA, XER losing calendar exceptions and resource assignments, MSPDI regenerating activity codes and flattening WBS names, and no direct site-report/document attachment to activities yet. Details are in [docs/PLANNING.md](docs/PLANNING.md), [docs/SCHEDULING_ENGINE.md](docs/SCHEDULING_ENGINE.md) and [docs/IMPORT_EXPORT.md](docs/IMPORT_EXPORT.md).

**Natural next steps:** link site reports, documents and RFIs to activities and delay events; surface planning health on the company dashboard; add WBS-level EVM and monthly cash-flow forecast; resource-dependent scheduling; activity steps and weighted progress; variation orders, subcontractor accounts, invoice matching, document versioning, mobile site capture, SSO, and a hosted demo environment once a budget is approved.

---

## Documentation

| Document | Contents |
| --- | --- |
| [docs/PLANNING.md](docs/PLANNING.md) | Planning & Scheduling module guide: demo seed, 14 tabs, permissions, data model, API, frontend architecture |
| [docs/SCHEDULING_ENGINE.md](docs/SCHEDULING_ENGINE.md) | CPM engine specification: calendars, constraints, forward/backward pass, float, driving logic, warnings, recalculation |
| [docs/IMPORT_EXPORT.md](docs/IMPORT_EXPORT.md) | Reports in CSV/XLSX/PDF, P6 XER and MS Project XML mapping, replace-import semantics and round-trip caveats |
| [docs/ACCEPTANCE_TESTS.md](docs/ACCEPTANCE_TESTS.md) | Test evidence, limitations and release status |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | AWS staging/production runbook, DNS, TLS, backups |
| [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | Configuration and secret reference |
| [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md) | Monthly cost envelope and approval gates |
| [CHANGELOG.md](CHANGELOG.md) | Release history (`v0.1.0`, `v2.0.0`) |

---

## License

**Proprietary — all rights reserved.** See [LICENSE](LICENSE). The source is published for review and portfolio purposes only; no right to copy, modify, distribute or use it commercially is granted without written permission.
