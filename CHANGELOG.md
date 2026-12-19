# Changelog

All notable changes to BuildPilot are recorded here. The project follows
[Semantic Versioning](https://semver.org/).

## [0.2.0] — 2026-12-19

Advanced Planning & Scheduling module (Primavera P6-inspired) integrated with
the existing commercial controls.

### Added

- **Planning & Scheduling workspace** with 14 tabs: Planning Dashboard, WBS,
  Activities, Gantt Chart, Relationships, Critical Path, Baselines, Progress,
  Resources, Cost Loading, EVM, Delay Analysis, What-if Scenarios and Reports.
- **In-house CPM engine** (`backend/app/services/scheduling/`) working in whole
  working days: calendars with weekday masks and dated exceptions, FS/SS/FF/SF
  logic with signed lags and lag calendars, `SNET`/`SNLT`/`FNET`/`FNLT`/`MSO`/
  `MFO`/`ALAP` constraints, milestones, retained logic, total/free float,
  critical and near-critical flags, driving logic, deterministic topological
  order and actionable warnings (negative float, open ends, out-of-sequence
  progress, constraint conflicts, missing actuals, must-finish breach).
- **Virtualised interactive Gantt** in vanilla ES modules and SVG: day/week/
  month zoom, drag to move (writes `SNET`), right-edge resize, drag-to-link,
  critical/baseline/logic/progress overlays, filters and row windowing for
  programmes with thousands of activities.
- **22 additive `plan_*` tables** via Alembic migration
  `03748ad9c892_planning_module.py`; existing tables and data are untouched.
- **Seven planning permissions** (`planning.read`, `.write`, `.baseline`,
  `.progress`, `.approve`, `.resources`, `.cost`) mapped across existing roles;
  every query remains company-scoped and mutations are audit-logged.
- **Immutable approved baselines:** draft → approved → primary workflow;
  approved baselines reject edits, re-approval and rejection with `409`;
  deletion requires `authorize=true` plus owner/admin and is audited as
  `planning.baseline_authorized_deleted`; activity-by-activity comparison with
  code fallback after a programme-replacing import.
- **Progress workflow** (draft → submitted → approved/rejected) where only
  approval changes live dates/actuals, advances the data date and recalculates;
  rolling lookahead (1–16 weeks).
- **Resources & levelling:** resource pool, assignments, daily/weekly/monthly
  histogram with capacity breaches, deterministic levelling preview (read-only)
  and apply (writes `SNET` constraints and recalculates).
- **Cost loading & earned value:** BOQ-linked cost allocations, planned /
  committed / actual reconciliation with unmapped and unallocated items shown,
  PV/EV/AC, SV/CV, SPI/CPI, EAC/ETC/VAC/TCPI, S-curve, cash flow and EVM
  snapshots.
- **Delay analysis:** delay register, EOT tracking, linked activities and time
  impact analysis (TIA).
- **What-if & recovery scenarios:** activity duration/start and relationship
  lag adjustments run against an in-memory copy, with promote-to-live.
- **Eight reports** in CSV, XLSX and PDF generated with the standard library
  (formula-injection escaping, minimal OOXML workbook, paginated landscape
  PDF).
- **Primavera P6 XER and MS Project XML (MSPDI) export/import** as documented
  supported subsets, with append or replace semantics and dry summary.
- **Seeded demo programme** for RIV-001 (`python -m backend.app.seed_planning`):
  64 activities, 95 relationships, 22 WBS nodes, 8 resources, 38 assignments,
  44 cost allocations, 2 baselines, 3 progress updates, 3 delay events,
  2 scenarios, 2 EVM snapshots; data date 18 Dec 2026, forecast finish
  08 Sep 2027, 14 critical activities, BAC $7,790,850, SPI 0.94, CPI 0.95.
- **Documentation:** `docs/PLANNING.md`, `docs/SCHEDULING_ENGINE.md`,
  `docs/IMPORT_EXPORT.md`, planning screenshots and updated acceptance
  checklist.
- **Tests:** 41 new planning tests (CPM engine, planning API and controls),
  bringing the suite to **77 passing tests**.

### Changed

- App version is now `0.2.0`.
- `/assets/` is served with `Cache-Control: no-cache` so unhashed ES modules
  revalidate after a release.
- Critical Path report lists only driving predecessors; Baseline Comparison
  separates the live activity status from the comparison classification.
- Baseline comparison matches activities by code when an import has replaced
  the live programme and regenerated activity IDs.

### Fixed

- `FNET` now pushes an activity's finish forward to the constraint date, and
  `ALAP` now moves not-started activities later within their free float without
  moving successors; constraints that override logic no longer leave driving
  flags on the superseded links.
- EVM treats unallocated actual cost as `$0` instead of displaying a negative
  cent artefact.
- Scenario run now unwraps the API result correctly in the UI.
- Planning seed docstring activity count corrected (64, not 66).

## [0.1.0] — 2026-12-15

First public MVP snapshot.

### Added

- Multi-tenant company workspaces with seven roles and server-enforced
  permissions.
- Project portfolio, project detail and programme board with priorities, due
  dates and overdue flags.
- Versioned budgets, bill of quantities with contingency, expenses and
  commitments, forecast and CSV registers.
- Supplier directory, purchase requests, local purchase orders and
  amount-based approval routing.
- Sequential approval workflows with owner override and an append-only audit
  trail.
- Daily site reports with workforce, weather, materials, issues and photo
  attachments.
- Private document register with category, project linking, allowlist and size
  limits.
- Role-aware dashboards and company-scoped CSV data packs.
- Dependency-free interactive 3D massing viewer with editable floors.
- Argon2id authentication, JWT sessions, login throttling and tenant isolation.
- Alembic migration for the 23-table schema, Docker assets and backup/restore
  scripts.
- Terraform stack for AWS (VPC, ECS Fargate, ALB, RDS, S3, CloudFront, Secrets
  Manager, CloudWatch alarms and AWS Budget), validated but not deployed.
- Documentation for deployment, environment variables, cost approval and
  acceptance testing.
- GitHub Actions CI for pytest and Terraform formatting/validation.

### Notes

- No AWS resources, domains or paid services are included or provisioned.
- AWS deployment requires explicit budget approval; see
  [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md).
