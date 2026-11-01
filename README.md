# BuildPilot

Construction project controls in one workspace: programme, budget and BOQ,
expenses and commitments, procurement and approvals, site reporting, private
documents, role-based dashboards and CSV exports.

This repository contains a complete, working MVP that runs locally. AWS
deployment assets are prepared but **nothing has been deployed and no paid
resources have been created**. See [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md)
and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) before approving any spend.

---

## What is included

| Area | Capability |
| --- | --- |
| Companies & access | Company registration, invitations, owner/admin/project manager/finance/procurement/site engineer/viewer roles, multi-company isolation |
| Projects | Portfolio, project detail, members, progress, status, contract values |
| Programme | Tasks with assignee, priority, due dates, progress and status board |
| Commercial | Budget versions, bill of quantities, contingency, expenses, commitments, forecast, CSV exports |
| Procurement | Purchase requests, local purchase orders, supplier directory, approval routing |
| Approvals | Configurable workflows by entity type and amount, sequential steps, owner override, append-only audit trail |
| Site | Daily site reports, workforce, weather, progress, materials, issues, photo attachments |
| Documents | Private uploads, category, project linking, preview and download, 25 MB limit and extension allowlist |
| Reporting | Role-aware dashboard, company/project reports, CSV data packs |
| 3D | Lightweight interactive massing viewer with editable floors (no external libraries) |

Out of scope for this MVP: advanced BIM coordination, AI automation, native
mobile apps and enterprise integrations.

## Stack

- **Backend:** FastAPI, SQLAlchemy 2, Pydantic v2, Alembic
- **Database:** SQLite for local development, PostgreSQL 16 elsewhere
- **Frontend:** no-build ES-module single-page app served by FastAPI
- **Auth:** Argon2id password hashing, JWT bearer tokens, `X-Company-Id` tenant header
- **Storage:** local filesystem in development, private S3 (SSE, presigned URLs) on AWS
- **Infrastructure:** Terraform (VPC, ECS Fargate, RDS, S3, CloudFront, ALB, IAM, alarms, budgets)

## Run locally

Requirements: Python 3.9+ (3.12 recommended). Node, Docker and PostgreSQL are
not required for local development.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.development.example .env.development   # optional; defaults work
python -m backend.app.seed                     # demo company + sample data
uvicorn backend.app.main:app --reload --port 8000
```

Open <http://127.0.0.1:8000>. The seed command is idempotent and creates the
demo workspace `Northline Construction`.

### Demo accounts

Password for every demo account: `DemoPass123!`

| Email | Role |
| --- | --- |
| owner@buildpilot.dev | Owner |
| pm@buildpilot.dev | Project manager |
| finance@buildpilot.dev | Finance |
| procurement@buildpilot.dev | Procurement |
| site@buildpilot.dev | Site engineer |
| viewer@buildpilot.dev | Viewer |

Demo data lives in `var/` (database, uploads, logs) and is ignored by git.
Delete `var/` and reseed if you change the schema during development.

## Tests

```bash
pytest
```

The suite covers authentication, invitations, role permissions, cross-company
isolation, projects, tasks, budgets and BOQ, expense approvals, procurement,
documents, CSV exports, audit scoping and the 3D model payload. See
[docs/ACCEPTANCE_TESTS.md](docs/ACCEPTANCE_TESTS.md) for the full matrix.

## Database migrations

Development uses `create_all` for speed. Deployments use Alembic:

```bash
alembic upgrade head
```

Generate a new migration after model changes:

```bash
alembic revision --autogenerate -m "describe change"
```

The container entrypoint runs `alembic upgrade head` when `RUN_MIGRATIONS=1`.

## Docker (optional, reproducible stack)

```bash
docker compose -f docker-compose.dev.yml up --build
```

This starts PostgreSQL 16 plus the app, runs migrations and seeds demo data.
The app is available on <http://localhost:8000>. A staging-oriented compose file
(`docker-compose.staging.yml`) expects a real `.env.staging` and an external
PostgreSQL/S3 configuration.

## Configuration

All deployment concerns live in `backend/app/config.py`; business code never
reads environment variables directly. Copy one of the examples:

- `.env.development.example` — SQLite, local storage, reload-friendly
- `.env.staging.example` — PostgreSQL, private S3, no demo data
- `.env.production.example` — strict production profile

Staging and production refuse to start when `SECRET_KEY` is the development
default, `DATABASE_URL` is SQLite, storage is not S3, or `DEBUG` is true.
See [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) for every variable.

## Project layout

```
backend/app/
  config.py        environment-driven settings
  database.py      engine/session, dev create_all
  models.py        SQLAlchemy models (23 tables)
  schemas.py       Pydantic request/response models
  permissions.py   role → permission matrix
  security.py      Argon2id, JWT, throttling
  routers/         auth, projects, tasks, budgets, finance, suppliers,
                   procurement, approvals, site reports, documents,
                   dashboard, reports, team, invitations
  services/        approvals, audit, finance, storage, numbering, CSV
  serializers.py   response shaping
  seed.py          idempotent demo dataset
frontend/
  index.html       SPA shell
  assets/css/      design system
  assets/js/       router, API client, stores, charts, 3D viewer, views/
migrations/        Alembic environment and initial schema
infra/terraform/   AWS infrastructure as code
scripts/           database/document backup, restore and verification
tests/             pytest suite
docs/              deployment, environment, cost and acceptance documents
```

## Security posture

- Argon2id password hashes; login throttling; JWT expiry with token versioning.
- Every query is scoped by `company_id`; cross-tenant IDs return 404.
- Role checks on the server for every write; the UI hides controls as defence in depth.
- Approval decisions and key actions are written to an audit log.
- Private S3 objects, AES-256 encryption, presigned short-lived downloads.
- CSP `script-src 'self'`, no inline handlers, no third-party frontend assets.
- Upload size limit, extension allowlist, CSV formula-injection escaping.
- HSTS in staging/production, conservative security headers, CloudFront TLS.

## Before going live

1. Review [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md) and approve a budget.
2. Work through [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for staging.
3. Complete [docs/ACCEPTANCE_TESTS.md](docs/ACCEPTANCE_TESTS.md) and sign off.
4. Only then create production resources.

No domain has been purchased. The stack works on the CloudFront hostname until
you add a Route 53 zone and set `domain_name` / `hosted_zone_name`. Without a
custom domain the CloudFront-to-ALB leg uses HTTP (restricted to CloudFront's
origin prefix list); a custom domain enables the HTTPS origin listener and is
required for production.

## Ownership

Proprietary. All rights reserved by the project owner.
