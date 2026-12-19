# Acceptance, security and sign-off checklist

**Current decision: local MVP accepted for staging preparation. Production is
NO-GO until the staging gates in this document are complete and signed.**

Release **v0.2.0** adds the Advanced Planning & Scheduling module. Planning
evidence is recorded in sections 1–4 and the new staging checks STG-17 to
STG-24; the production gates are unchanged.

No AWS resource, domain or paid service has been created. The statuses below
distinguish what has actually been executed from what is prepared but must be
run in staging.

## 1. Release status

| Area | Status | Evidence |
| --- | --- | --- |
| Local automated test suite | **PASS** | 77/77 tests (36 core + 41 planning), 19 Dec 2026 |
| Local browser smoke test | **PASS** | Six demo roles, core CRUD, approvals, uploads, 3D model |
| Planning module browser QA | **PASS** | 14 planning tabs at desktop width, zero console errors; full baseline, progress, cost, EVM, TIA, scenario, report and XER round-trip workflow (19 Dec 2026) |
| JavaScript module syntax | **PASS** | 31 ES modules imported without errors |
| Alembic schema | **PASS** | Core + planning migrations create 44 tables (22 core + 22 `plan_*`); `alembic check` reports no drift |
| Terraform formatting and validation | **PASS** | `terraform fmt -check`, `terraform validate` (Terraform 1.9.8, AWS provider 5.100) |
| Environment guard rails | **PASS** | Staging refuses SQLite/local storage/development secret |
| Backup script syntax | **PASS** | `bash -n` on all scripts |
| Docker image build and run | **NOT RUN** | Docker is not installed on the development machine |
| PostgreSQL/Alembic on RDS | **NOT RUN** | Requires staging deployment |
| S3 private storage and presigned downloads | **NOT RUN** | Local storage path tested; AWS path requires staging |
| AWS staging deployment | **NOT RUN** | Owner approval and AWS account pending |
| Restore drill from PostgreSQL backup | **NOT RUN** | Requires staging database and scratch database |
| Custom domain and TLS | **NOT RUN** | No domain purchased |
| Production deployment | **NO-GO** | Staging and UAT gates not yet complete |

## 2. Evidence executed locally

Run from the repository root:

```bash
.venv/bin/python -m pytest
# 77 passed (36 core + 41 planning)

DATABASE_URL="sqlite:///$(pwd)/var/mig-test.db" .venv/bin/alembic upgrade head
DATABASE_URL="sqlite:///$(pwd)/var/mig-test.db" .venv/bin/alembic check
# No new upgrade operations detected; 44 tables created (22 core + 22 planning)

cd infra/terraform
terraform fmt -check -recursive
terraform validate
# Success! The configuration is valid.

bash -n scripts/*.sh
# all scripts parse
```

The browser smoke test on 1 November 2026 covered:

- sign-in for owner, project manager, finance, procurement, site engineer and viewer;
- role-dependent navigation and hidden write controls;
- project, task, budget/BOQ item, expense, commitment, site report, document
  upload and project-member creation;
- approval decision and workflow list rendering;
- 3D massing tab with editable floor controls for permitted roles.

The demo database was modified by smoke testing (one demo LPO was approved).
This does not affect the automated suite, which creates an isolated database.

### Planning module QA (18–19 December 2026)

- Seeded demo programme for RIV-001 via `python -m backend.app.seed_planning`
  (64 activities, 95 relationships, 22 WBS nodes, 8 resources, 2 baselines,
  3 progress updates, 3 delay events, 2 scenarios, 2 EVM snapshots).
- Visual pass across all 14 planning tabs at simulated desktop width with zero
  console errors; UI polish fixes (activity table padding, baseline
  pluralisation, levelling empty state, EVM unallocated AC clamp).
- End-to-end workflow exercised in the browser and API: baseline create →
  approve → edit/re-approve blocked with `409` → authorised delete + audit;
  progress draft → submit → approve; cost allocation; EVM snapshot; delay
  event + TIA; scenario run and promote; CSV/XLSX/PDF downloads; XER export →
  UI import with replace → post-import overview, progress, EVM, TIA, scenario,
  report, export and baseline comparison (code fallback).
- Demo data reseeded afterwards and left pristine; local server left running on
  <http://127.0.0.1:8000> with health version `0.2.0`.

## 3. Automated test inventory

| File | Tests | Main coverage |
| --- | ---: | --- |
| `tests/test_auth.py` | 7 | Registration, duplicate/weak passwords, throttling, token revocation, security headers, default workflows |
| `tests/test_dashboard.py` | 4 | Owner/role dashboards, workflow configuration, last-owner protection |
| `tests/test_documents_reports.py` | 4 | Upload/download/delete, filename sanitising, photo linking, CSV exports, formula injection, audit scoping |
| `tests/test_finance.py` | 6 | BOQ totals, auto-approval threshold, sequential approval, rejection/resubmission, commitments and forecast, owner override |
| `tests/test_isolation.py` | 5 | Company isolation, explicit tenant header, cross-tenant links, document isolation, viewer write denial |
| `tests/test_procurement.py` | 3 | PR to LPO conversion, totals/tax recalculation, validation, commitment creation |
| `tests/test_projects_tasks.py` | 4 | Project CRUD/validation, task assignment and completion, members/summary, 3D model data |
| `tests/test_roles.py` | 3 | Invitation lifecycle, revocation, role write matrix |
| `tests/test_planning_engine.py` | 23 | Calendar arithmetic, FS/SS/FF/SF logic, lags, milestones, all seven constraints incl. `FNET`/`SNLT`/`FNLT` and free-float `ALAP`, float, criticality, driving logic, cycles, retained logic, warnings, per-activity calendars |
| `tests/test_planning_api.py` | 11 | Lazy setup, calendar CRUD, WBS hierarchy, activity codes, activity/relationship lifecycle, recalculation, role permissions, tenant isolation, baseline immutability/compare, progress workflow/lookahead |
| `tests/test_planning_controls.py` | 7 | Resources/histogram/levelling, cost loading/EVM/cash flow/snapshots, delay/TIA, scenarios, all report formats, XER and MSPDI round-trips and error paths |
| **Total** | **77** | |

The suite uses SQLite with `create_all`, which keeps it fast. Schema creation
through Alembic is verified separately; PostgreSQL behaviour must still be
verified in staging.

## 4. Requirements traceability

| # | Requirement | Implementation | Automated evidence | Local status |
| --- | --- | --- | --- | --- |
| 1 | Company registration and authentication | `routers/auth.py`, Argon2id, JWT | `test_auth.py` | PASS |
| 2 | Multi-company isolation | `company_id` scoping, tenant header | `test_isolation.py` | PASS |
| 3 | Invitations and roles | `routers/invitations.py`, `team.py`, permission matrix | `test_roles.py`, `test_dashboard.py` | PASS |
| 4 | Projects and project team | `routers/projects.py` | `test_projects_tasks.py` | PASS |
| 5 | Tasks and programme | `routers/tasks.py` | `test_projects_tasks.py` | PASS |
| 6 | Budgets and BOQ | `routers/budgets.py`, finance service | `test_finance.py` | PASS |
| 7 | Expenses, commitments, forecast | `routers/finance.py` | `test_finance.py` | PASS |
| 8 | Suppliers and procurement | `routers/suppliers.py`, `procurement.py` | `test_procurement.py`, `test_roles.py` | PASS |
| 9 | Purchase requests and LPOs | PR → LPO conversion, numbering | `test_procurement.py` | PASS |
| 10 | Configurable approvals | Workflows, step snapshots, owner override, audit | `test_dashboard.py`, `test_finance.py` | PASS |
| 11 | Site reports and progress | `routers/site_reports.py` | `test_documents_reports.py` | PASS |
| 12 | Private documents and photos | Storage abstraction, presigned S3 path | `test_documents_reports.py`, `test_isolation.py` | PASS locally; AWS pending |
| 13 | Role dashboards | `routers/dashboard.py` | `test_dashboard.py` | PASS |
| 14 | Reports and CSV exports | `routers/reports.py`, CSV hardening | `test_documents_reports.py`, `test_procurement.py` | PASS |
| 15 | Interactive 3D viewer | `viewer3d.js`, project model endpoint | `test_projects_tasks.py` | PASS |
| 16 | AWS config separate from business logic | `backend/app/config.py`, `.env.*` | Environment guard check | PASS |
| 17 | Reproducible Docker backend | `Dockerfile`, entrypoint, compose files | Entrypoint migration smoke test | Partial; image not built |
| 18 | PostgreSQL in AWS | RDS PostgreSQL 16, Alembic | Schema verified on SQLite | Pending staging |
| 19 | Private S3 document storage | Private bucket, AES-256, presigned downloads | Local storage tests | Pending staging |
| 20 | CloudFront and HTTPS frontend | CloudFront, ACM, optional HTTPS origin | Terraform validate | Pending deployment |
| 21 | IAM roles and environment variables | ECS task/execution roles, Secrets Manager | Terraform validate | Pending deployment |
| 22 | Backups and recovery testing | RDS backups, snapshot and logical dump scripts | Script syntax | Pending restore drill |
| 23 | Billing alerts and budget | AWS Budgets, SNS alarms | Terraform validate | Pending deployment |
| 24 | Separate dev/staging/prod configuration | `.env.*.example`, strict staging/production validation | Invalid/valid config check | PASS |
| 25 | No public deploy before acceptance | This document and deployment guide | Process gate | Enforced |
| 26 | Planning WBS, activities, logic and calendars | `routers/planning/core.py`, `models.py` planning models | `test_planning_api.py`, `test_planning_engine.py` | PASS |
| 27 | CPM scheduling with constraints and warnings | `services/scheduling/cpm.py`, `calendars.py` | `test_planning_engine.py` | PASS |
| 28 | Interactive Gantt and critical path views | `views/planning/gantt.js`, `core.js` | Browser QA across 14 tabs | PASS locally |
| 29 | Immutable baselines and comparison | `services/planning/controls.py`, `routers/planning/controls.py` | `test_planning_api.py`, `test_planning_controls.py` | PASS |
| 30 | Progress workflow and lookahead | `routers/planning/controls.py` | `test_planning_api.py` | PASS |
| 31 | Resources, histogram and levelling | `services/planning/controls.py` | `test_planning_controls.py` | PASS |
| 32 | Cost loading, EVM, snapshots and cash flow | `services/planning/controls.py` | `test_planning_controls.py` | PASS |
| 33 | Delay register, EOT and TIA | `services/planning/analysis.py` | `test_planning_controls.py` | PASS |
| 34 | What-if/recovery scenarios and promotion | `services/planning/analysis.py` | `test_planning_controls.py` | PASS |
| 35 | Eight reports in CSV/XLSX/PDF | `routers/planning/io.py`, `services/csvutil.py` | `test_planning_controls.py` | PASS |
| 36 | P6 XER and MSPDI exchange (supported subset) | `routers/planning/io.py` | `test_planning_controls.py`, browser round-trip | PASS locally; caveats documented |
| 37 | Planning permissions and tenant isolation | `permissions.py`, `routers/planning/_helpers.py` | `test_planning_api.py` | PASS |

## 5. Staging functional acceptance

Complete every item in a staging deployment before production approval. Record
the operator, date, and a screenshot or command output for each failure or
exceptional result.

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| STG-01 | `GET /api/health` through CloudFront | 200, `status=ok`, `database=ok`, `storage=s3` | ☐ |
| STG-02 | Register the first company account | Owner created; default workflows exist | ☐ |
| STG-03 | Invite and accept owner, admin, project manager, finance, procurement, site engineer, viewer | Each role receives correct navigation and permissions | ☐ |
| STG-04 | Create project, task, budget, BOQ item and site report | Data persists; totals and progress calculate correctly | ☐ |
| STG-05 | Expense below the workflow minimum | Auto-approved; not placed in approval queue | ☐ |
| STG-06 | Expense above minimum | PM step then finance step; rejection and resubmission work | ☐ |
| STG-07 | Owner override at a non-current step | Decision accepted and marked as an override in the audit trail | ☐ |
| STG-08 | Supplier → purchase request → approval → LPO → issue | LPO totals correct; approved LPO creates one commitment | ☐ |
| STG-09 | Upload a PDF/image and download it | Presigned URL downloads the exact bytes; link expires at configured time | ☐ |
| STG-10 | Upload a disallowed extension and an oversized file | Extension rejected (400); size rejected (413) | ☐ |
| STG-11 | Attach a photo to a site report | Photo linked to report and project; count updates | ☐ |
| STG-12 | Download all six CSV reports | Correct content type and rows; formulas escaped | ☐ |
| STG-13 | Edit and save the 3D massing model | Floors persist; viewer-only role cannot save | ☐ |
| STG-14 | Sign in as each role | Dashboard cards and navigation match the role matrix | ☐ |
| STG-15 | Create a second company and cross-check IDs | No data from company A is visible in company B | ☐ |
| STG-16 | Redeploy the application with the same image tag | Data survives; migrations are idempotent | ☐ |
| STG-17 | Run `alembic upgrade head` against staging PostgreSQL | 22 `plan_*` tables created; core tables unchanged; `alembic check` clean | ☐ |
| STG-18 | Create a WBS, activities, relationships and recalculate | Forecast dates, float, critical count and warnings match a hand check | ☐ |
| STG-19 | Create → approve a baseline, then attempt edit/re-approve/reject/delete | Approved baseline returns `409`; authorised owner/admin delete works and is audited | ☐ |
| STG-20 | Progress draft → submit → approve | Only approval moves actuals/data date; schedule recalculates and a run is recorded | ☐ |
| STG-21 | Load cost allocations and open EVM | PV/EV/AC, SPI/CPI, EAC/ETC/VAC/TCPI reconcile with the staging budget and expenses | ☐ |
| STG-22 | Run a delay TIA and a scenario, then promote | Results match the CPM base/impacted comparison; promotion changes only the intended rows | ☐ |
| STG-23 | Download all eight reports in CSV/XLSX/PDF | Files open, columns match, values reconcile and formulas are escaped | ☐ |
| STG-24 | Export XER/MSPDI, re-import with replace, review the programme | Import succeeds, CPM recalculates, baselines remain comparable and the UI warns about the supported subset | ☐ |

## 6. Security acceptance

| ID | Check | Expected result | Status |
| --- | --- | --- | --- |
| SEC-01 | Unauthenticated and invalid-token API requests | 401; no data returned | ☐ |
| SEC-02 | Cross-tenant read/write attempts using valid IDs | 404 or 403; no object existence leak | ☐ |
| SEC-03 | Forged `X-Company-Id` for another company | 403 | ☐ |
| SEC-04 | Host header validation | Disallowed host returns 400; `/api/health` remains reachable for ALB checks | ☐ |
| SEC-05 | Security headers at the CloudFront URL | CSP, HSTS, `nosniff`, `DENY`, no-store on API responses | ☐ |
| SEC-06 | API documentation in staging/production | `/api/docs` and `/api/openapi.json` return 404 | ☐ |
| SEC-07 | Repeated failed logins | Throttled with 429 and `Retry-After` | ☐ |
| SEC-08 | Password change | Existing token rejected; user must sign in again | ☐ |
| SEC-09 | Viewer write attempts through API and UI | 403 from API; write controls hidden in UI | ☐ |
| SEC-10 | S3 bucket public access | All four public-access blocks enabled; anonymous object GET fails | ☐ |
| SEC-11 | S3 object encryption and versioning | AES-256 by default; versioning enabled | ☐ |
| SEC-12 | Presigned download URL | Works without AWS credentials; expires; private object otherwise inaccessible | ☐ |
| SEC-13 | RDS public accessibility | Disabled; database only reachable from application security group | ☐ |
| SEC-14 | ALB network exposure | Ports 80/443 reachable only from CloudFront origin-facing prefix list | ☐ |
| SEC-15 | CloudFront-to-origin transport | Custom domain configured; ALB HTTPS listener active; origin protocol `https-only` | ☐ |
| SEC-16 | ECS task credentials | No static AWS keys in task definition or environment; task role only | ☐ |
| SEC-17 | Secrets | Database URL and signing key read from Secrets Manager, not plaintext | ☐ |
| SEC-18 | IAM permissions | Task role limited to the documents prefix; execution role limited to the app secret | ☐ |
| SEC-19 | ECR image scan | No unresolved critical/high vulnerabilities in the deployed image | ☐ |
| SEC-20 | Demo data | No demo company or demo accounts in staging/production | ☐ |
| SEC-21 | Upload filename handling | Path traversal stripped; stored names are generated; private keys are not user-controlled | ☐ |
| SEC-22 | CSV formula injection | Leading `=`, `+`, `-`, `@` values escaped in every export | ☐ |
| SEC-23 | Account-level logging | CloudTrail enabled; GuardDuty enabled or risk formally accepted | ☐ |
| SEC-24 | WAF/rate limiting | AWS WAF attached or the residual risk accepted for the pilot | ☐ |

## 7. Operations and recovery acceptance

| ID | Check | Expected result | Status |
| --- | --- | --- | --- |
| OPS-01 | Application logs | ECS logs appear in CloudWatch with request IDs | ☐ |
| OPS-02 | Alarm delivery | Test alarm reaches the agreed SNS email recipient | ☐ |
| OPS-03 | Budget alerts | 50/80/100% actual and 100% forecast alerts configured | ☐ |
| OPS-04 | RDS automated backup | Retention window matches the approved policy; snapshot visible | ☐ |
| OPS-05 | Logical backup | `backup_postgres.sh` writes a readable custom-format dump | ☐ |
| OPS-06 | Restore drill | Dump restores to a scratch database; row counts match; app health passes | ☐ |
| OPS-07 | Document backup | S3 versioning verified; optional backup bucket sync succeeds | ☐ |
| OPS-08 | Rollback | Previous image tag redeploys successfully; ECS circuit breaker works | ☐ |
| OPS-09 | Autoscaling | CPU target policy scales between approved minimum and maximum | ☐ |
| OPS-10 | Certificate renewal | ACM certificates are DNS-validated and renewable | ☐ |
| OPS-11 | Teardown rehearsal (staging) | `terraform destroy` completes after snapshot; no production impact | ☐ |
| OPS-12 | Incident contact | Named owner, escalation path and rollback authority recorded | ☐ |

## 8. User acceptance

| ID | Test | Expected result | Status |
| --- | --- | --- | --- |
| UAT-01 | Owner walkthrough of the pilot dataset | Project controls, commercial, procurement, site and approvals meet the agreed workflow | ☐ |
| UAT-02 | Role walkthrough with real pilot users | Each role can complete its daily tasks without workarounds | ☐ |
| UAT-03 | Data accuracy spot-check | Budget, commitments, actuals and forecast reconcile to the source figures | ☐ |
| UAT-04 | Export review | CSV columns and values are usable in the owner's spreadsheet process | ☐ |
| UAT-05 | Owner sign-off | Written acceptance of scope, limitations and production budget | ☐ |
| UAT-06 | Planning walkthrough with the planner | WBS, logic, dates, float, baselines, progress, EVM and delay outputs match the agreed programme | ☐ |

## 9. Known limitations and accepted risks

These are expected for the MVP. Each must be accepted by the owner before a
production pilot, or scheduled as a follow-up.

| Limitation | Impact | Pilot mitigation / decision |
| --- | --- | --- |
| No outbound email; invitations are copy-link only | Owner/admin must distribute links manually | Accept for pilot; add transactional email before broad rollout |
| No self-service password reset | A locked-out user needs database/operator help | Define an operator recovery procedure before pilot |
| Login throttling is in-process | Limits are per worker and reset on restart | Accept at pilot scale; move to WAF/Redis if exposed to the public internet at scale |
| No antivirus/content scanning on uploads | Malicious files could be stored and shared | Private storage, extension allowlist and trusted pilot users; add scanning before open sign-up |
| No WAF | No managed protection against common web attacks | CloudFront, CSP, validation and throttling; add WAF before public launch |
| Single AWS region, no cross-region DR | Regional outage can exceed pilot RTO/RPO | Define RTO/RPO; use RDS snapshots and restore procedure; revisit for production |
| CloudFront origin uses HTTP without a custom domain | Origin leg is not encrypted, though restricted to CloudFront | Require the custom domain and HTTPS origin for production |
| One NAT gateway by default | NAT is a single point of failure | Set `nat_gateway_count = 2` for production |
| Tests run on SQLite | PostgreSQL-specific behaviour is not covered locally | Run the Alembic and full smoke suite against RDS in staging |
| Docker image not built locally | Container packaging is unverified | Build/push and run the staging container before acceptance |
| No automated browser or load tests | UI regressions and capacity limits are not continuously caught | Manual smoke per release; add Playwright and load testing before scale |
| 3D viewer is massing-only | Not a BIM coordination tool | Explicitly in scope as a lightweight viewer |
| No approval email notifications | Users must check the in-app queue | Accepted for pilot; add notifications later |
| Audit records are append-only but have no retention/export policy | Long-term compliance evidence is not automated | Define retention before regulated projects |
| Terraform state is local by default | Risk of state loss or conflicting applies | Configure the S3 backend with locking before the first shared deployment |
| No CI/CD pipeline | Deployment is manual and operator-dependent | Follow `docs/DEPLOYMENT.md`; add CI after the pilot |
| Planning works in whole working days only | No shifts, overtime or hourly calendars; float and lags are integer days | Accept for programme-level control; add shift calendars only if required |
| Resource levelling is a heuristic | May leave residual overallocations or extend the finish when float is insufficient | Review the preview before applying; it is not an optimiser |
| EVM is activity-based | PV is spread evenly across planned working days; no WBS cost accounts or revenue model | Accept for project-level earned value; add cost accounts later |
| TIA is analytical, not a contractual determination | Results support negotiation but do not establish entitlement | Treat as evidence for the delay register, not legal advice |
| XER/MSPDI exchange is a supported subset | XER loses calendar exceptions, resources and activity codes; MSPDI regenerates codes and flattens WBS names | Review the schedule after import; documented in `docs/IMPORT_EXPORT.md` |
| Replace import clears direct planning attachments | Cost allocations, resource assignments, progress entry lines and delay activity links are deleted | Keep the checkbox off unless replacement is intended; baselines and delay/scenario records survive |
| Site reports and documents are not yet linked to activities | Progress evidence stays in the site/document modules | Natural follow-up; planning dashboard already exposes programme health |
| Planning demo seed is for local demonstration | `seed_planning.py` writes RIV-001 demo data and valuation expenses | Never run the demo seed in staging/production |

## 10. Go/no-go rules

### Staging go

All must be true:

- [ ] Owner has approved the staging budget in `docs/COST_ESTIMATE.md`.
- [ ] AWS Budget and alert email exist before `terraform apply`.
- [ ] Docker image builds, starts, and passes the health check.
- [ ] Staging deployment completes and `/api/health` reports `storage=s3`.
- [ ] Alembic migrations run successfully against RDS PostgreSQL 16.
- [ ] All STG, SEC and OPS checks pass, or residual risks are formally accepted.
- [ ] A PostgreSQL backup restores into a scratch database and row counts match.
- [ ] No open critical or high security findings.
- [ ] Staging acceptance is signed below.

### Production go

All must be true:

- [ ] Staging has run for at least five business days without a severity-1 incident.
- [ ] UAT-01 to UAT-05 are signed by the owner.
- [ ] Public domain, ACM certificate, HTTPS origin and DNS are verified.
- [ ] RDS Multi-AZ, deletion protection and at least 14-day backups are enabled.
- [ ] Two NAT gateways are enabled, or the single-NAT risk is accepted in writing.
- [ ] CloudTrail and GuardDuty are enabled at the account level.
- [ ] Production budget is approved and alerts are confirmed.
- [ ] Incident contact, rollback owner and maintenance window are agreed.
- [ ] No open critical or high findings.
- [ ] Production sign-off is recorded below.

### Automatic no-go

Do not proceed if any of the following occurs:

- cross-company data is visible to another tenant;
- authentication or role enforcement can be bypassed;
- an S3 object is publicly readable;
- a secret appears in logs, images, task definitions or source control;
- the restore drill fails;
- a critical/high vulnerability is unresolved;
- billing alerts or a monthly ceiling are missing.

## 11. Sign-off

| Role | Name | Decision | Date | Signature / reference |
| --- | --- | --- | --- | --- |
| Product owner | | ☐ Approved ☐ Rejected | | |
| Technical lead | | ☐ Approved ☐ Rejected | | |
| Security reviewer | | ☐ Approved ☐ Rejected | | |
| Operations lead | | ☐ Approved ☐ Rejected | | |

**Staging approval:** ☐ Approved ☐ Rejected — conditions:

**Production approval:** ☐ Approved ☐ Rejected — conditions:
