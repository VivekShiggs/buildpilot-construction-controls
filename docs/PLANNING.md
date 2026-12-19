# Planning & Scheduling

BuildPilot's **Planning & Scheduling** module is a Primavera P6-inspired programme
management workspace for construction projects. It adds a full critical path
method (CPM) engine, interactive Gantt chart, baselines, progress, resources,
cost loading, earned value, delay analysis, what-if scenarios and schedule
exchange to the existing commercial controls.

The module is deliberately self-contained:

- **No external scheduler or Gantt library.** The CPM engine is Python, the
  Gantt is vanilla ES modules and SVG.
- **No data migration risk.** All planning data lives in additive `plan_*`
  tables created by one Alembic migration. Existing projects, budgets, BOQ
  lines, suppliers, LPOs, expenses, users and audit records are untouched.
- **Company-scoped and audited.** Every query filters by `company_id`; every
  schedule mutation and every baseline authorisation is written to the audit
  log.
- **Server-authoritative.** The browser may preview a drag, but dates only
  change after the API accepts the edit and the programme is recalculated.

---

## Quick start

```bash
# from the repository root, with the virtualenv active
.venv/bin/python -m backend.app.seed_planning        # skip if RIV-001 already has activities
uvicorn backend.app.main:app --reload --port 8000
```

Open <http://127.0.0.1:8000>, sign in as `owner@buildpilot.dev` /
`DemoPass123!`, then choose **PLANNING & SCHEDULING → Planning Dashboard** in
the sidebar, or go directly to:

```
http://127.0.0.1:8000/#/planning/dashboard
```

The project selector in the planning header is persisted in
`localStorage["bp_planning_project"]`. Select **RIV-001 — Riverside
Residences** to see the seeded programme.

![Planning dashboard](screenshots/17-planning-dashboard.png)

*The planning dashboard for RIV-001: forecast finish, critical activities,
schedule warnings, programme health and earned value.*

![Interactive Gantt](screenshots/18-planning-gantt.png)

*The interactive Gantt with critical, baseline, logic and progress overlays.*

### Demo seed

`backend/app/seed_planning.py` builds a realistic 20-month residential
programme for the existing **Riverside Residences (RIV-001)** demo project:

| Data | Seeded volume |
| --- | --- |
| Calendars | 2 — standard 5-day week with 7 dated holiday exceptions, and a 6-day structural week used by 4 activities |
| WBS nodes | 22 |
| Activities | 64 tasks and milestones across preliminaries, substructure, frame, envelope, MEP, finishes and handover |
| Relationships | 95 FS/SS/FF links with lags |
| Resources | 8 labour, equipment and material resources |
| Resource assignments | 38 |
| Cost allocations | 44, linked to the approved BOQ |
| Baselines | 2 — approved primary **Contract Baseline Rev A** and draft **Interim Reforecast Rev B** |
| Progress updates | 3 — approved, submitted and rejected examples (48 entry lines) |
| Delay events | 3 with linked activities and analysis |
| Scenarios | 2 — what-if acceleration and recovery |
| EVM snapshots | 2 |

At the data date **18 Dec 2026** the demo programme finishes **08 Sept 2027**
with **14 critical activities**, a budget at completion of **$7,790,850**, and
an EVM position of PV **$6,120,430.96**, EV **$5,751,300**, AC **$6,038,865**,
SPI **0.9397** and CPI **0.9524**.

The seed is idempotent: without arguments it exits if RIV-001 already has
activities. `--force` replaces **only** RIV-001 planning data plus the seed's
own `VAL-RIV-*` valuation expenses and rebuilds from scratch:

```bash
.venv/bin/python -m backend.app.seed_planning --force
```

No other project, budget, BOQ line, supplier, LPO, user or non-planning
expense is deleted.

---

## Navigation

The sidebar group **PLANNING & SCHEDULING** contains 14 tabs. The route shape
is `#/planning/<tab>`.

| Tab | Key | Purpose |
| --- | --- | --- |
| Planning Dashboard | `dashboard` | Portfolio/programme health, forecast, critical work, warnings and recent recalculation runs |
| WBS | `wbs` | Work breakdown structure with activity, progress, budget and date rollups |
| Activities | `activities` | Task and milestone register, filters, activity codes, constraints |
| Gantt Chart | `gantt` | Virtualised interactive timeline with drag, resize and link drawing |
| Relationships | `relationships` | Logic register with FS/SS/FF/SF types, lag and driving flags |
| Critical Path | `critical-path` | Critical and near-critical activities plus driving logic |
| Baselines | `baselines` | Immutable snapshots, approval and baseline-versus-current comparison |
| Progress | `progress` | Progress update workflow and rolling lookahead |
| Resources | `resources` | Resource pool, assignments, demand histogram and levelling |
| Cost Loading | `cost-loading` | Activity cost allocations linked to BOQ lines, actuals and commitments |
| EVM | `evm` | PV/EV/AC, SPI/CPI, EAC/ETC/VAC/TCPI, S-curve and snapshots |
| Delay Analysis | `delay-analysis` | Delay register, EOT tracking and time impact analysis |
| Scenarios | `scenarios` | What-if and recovery modelling, run and promote |
| Reports | `reports` | Eight reports in CSV/XLSX/PDF plus P6 XER and MS Project XML exchange |

The group is collapsible; the collapsed state is stored in
`localStorage["bp_nav_planning_collapsed"]`. Every tab is permission-checked
server-side; the UI hides write controls for read-only roles.

---

## Core concepts

### Calendars and working days

The engine works in **whole working days**, not hours. A calendar defines:

- a workweek (`0` = Monday … `6` = Sunday),
- dated exceptions that mark a public holiday as non-working or a weekend day
  as an extra working day,
- an `hours_per_day` value used for display and export conversions.

A project has one default calendar; activities may override it. Lags use the
relationship's lag calendar, falling back to the predecessor's calendar. A
milestone has zero duration and starts and finishes on the same working day.

The **data date** is the progress cut-off. Work before the data date is
retained logic: in-progress activities start from their actual start, completed
activities keep their actual dates, and remaining durations drive the forward
pass. The **schedule start** is the earliest date a not-started activity may
begin. The optional **must-finish date** raises a warning when the forecast
finishes later.

### Activities, status and constraints

Each activity carries a code, name, WBS node, type (`task` or `milestone`),
duration, calendar, status, percent complete, remaining duration and optional
constraint.

Statuses are `not_started`, `in_progress` and `completed`. Actual start and
finish dates are set by approved progress updates, not by Gantt drags.

Supported constraints:

| Constraint | Meaning |
| --- | --- |
| `SNET` | Start no earlier than the constraint date |
| `SNLT` | Start no later than the constraint date |
| `FNET` | Finish no earlier than the constraint date |
| `FNLT` | Finish no later than the constraint date |
| `MSO` | Must start on the constraint date |
| `MFO` | Must finish on the constraint date |
| `ALAP` | As late as possible |

Constraints can create negative float; the engine reports it as an error-level
warning rather than silently moving logic. `MSO`/`MFO` pin the start/finish on
the constraint date and warn when incoming logic conflicts; `SNLT`/`FNLT` cap
late dates in the backward pass; `FNET` pushes the finish forward; `ALAP` moves
a not-started activity later within its free float without delaying successors.
Drag-moving a Gantt bar writes an `SNET` constraint, and levelling applies
`SNET` constraints too.

The exact forward/backward pass, float, driving-logic and warning rules are
specified in [SCHEDULING_ENGINE.md](SCHEDULING_ENGINE.md). Report layouts and
the XER/MSPDI mapping are in [IMPORT_EXPORT.md](IMPORT_EXPORT.md).

### Logic

Relationships connect a predecessor to a successor with a type and lag in
working days:

- **FS** — finish-to-start (the usual case)
- **SS** — start-to-start
- **FF** — finish-to-finish
- **SF** — start-to-finish

Lag may be negative. Duplicate links from the same predecessor to the same
successor are rejected, as are self-links and cycles. The engine flags open
starts and open finishes when a programme has logic, and marks the
relationships that actually drive each activity's dates.

### Recalculation and schedule runs

Every schedule-affecting mutation recalculates the programme immediately:

- activity create/update/delete and bulk update,
- relationship create/update/delete,
- calendar create/update/delete,
- project settings update,
- progress approval,
- levelling apply,
- XER/MSPDI import,
- scenario promotion,
- manual **Recalculate**.

Each run increments the project's `schedule_revision`, records duration and
activity counts in `plan_schedule_runs`, and stores warnings. The run history
is visible on the Reports tab and through
`GET /api/planning/projects/{project_id}/schedule/runs`.

### WBS and activity codes

WBS nodes form a tree with auto-generated dotted codes (`1`, `1.1`, `1.1.1`).
Deleting or moving a node is guarded against cycles and non-empty hierarchies.
Activities can carry coloured activity-code values (for example discipline,
package or phase) that are shown as tags in the register and can be used for
filtering.

---

## Tab guide

### Planning Dashboard

The landing tab summarises the selected programme:

- programme finish and variance against the primary baseline,
- activity, critical, near-critical and negative-float counts,
- weighted progress and data date,
- budget, committed and actual cost, SPI and CPI,
- the next critical activities,
- schedule warnings,
- recent recalculation runs and the current revision.

A portfolio endpoint (`GET /api/planning/overview`) also returns a row per
project with planning settings, so other surfaces can build a cross-project
view without loading each programme.

### WBS

The WBS tab shows the hierarchy as an indented register with per-node
activity counts, progress, budget, start, finish and critical flags. Rollups
include child nodes. Nodes can be created, renamed, re-parented and deleted;
codes must be unique within the project.

### Activities

The activity register provides:

- search by code or name, WBS and status filters, critical filter,
- 25/50/100/200 rows per page,
- task and milestone creation and editing,
- duration, calendar, constraint, status, percent complete and remaining
  duration,
- activity-code types and values with colour tags,
- links through to the Gantt and critical path.

### Gantt Chart

The Gantt is a virtualised SVG/HTML timeline:

- day, week and month zoom levels,
- virtual row windowing — only visible rows (plus a small buffer) are rendered,
  so large programmes are designed to stay responsive (design target:
  thousands of activities),
- critical, baseline, logic and progress overlays, plus a critical-only filter,
- WBS and text filters,
- drag a bar to move a not-started activity (writes `SNET` and recalculates),
- drag the right edge to change duration,
- drag the link handle onto another bar to create a finish-to-start link,
- select a bar for a side panel with predecessor/successor shortcuts,
- completed activities are locked and explain that progress updates own their
  dates.

### Relationships

A filterable logic register showing predecessor, successor, type, lag,
driving status and delete/edit actions. Creating or editing a relationship
recalculates the schedule and can surface cycle, duplicate-link or
open-end errors immediately.

### Critical Path

Shows the critical path and near-critical activities with total/free float,
early and late dates, and the driving relationships that determine successor
timing. The warnings banner surfaces negative float, open ends, out-of-sequence
progress and must-finish breaches.

### Baselines

Baselines snapshot dates, durations, float, criticality, WBS, budgeted cost and
the relationship network. A baseline starts as a **draft**; it becomes an
immutable approved record when an authorised user approves it. One approved
baseline can be marked **primary** and is used by the dashboard, reports,
baseline comparison, delay analysis and scenarios.

The comparison view classifies every activity as added, removed, changed or
unchanged and reports date, duration, float and budget variances. If a
programme was replaced by an XER/MSPDI import, activity IDs change; comparison
falls back to activity code matching so the baseline remains usable.

See [Baseline immutability](#baseline-immutability) for the exact rules.

### Progress

Progress updates follow **draft → submitted → approved / rejected**:

- a draft can be edited or deleted,
- submitting locks it for review,
- approval applies the entries to the live programme and recalculates,
- rejection keeps the update for correction and never changes the live
  programme.

Entries capture percent complete, actual start/finish, remaining duration and
a note per activity. Approval also advances the data date when the update
period is later than the current data date, and recomputes the project-level
weighted progress.

The lookahead panel shows activities intersecting the next 1–16 weeks
(default 2) from the data date, with status, float and assigned resources.

### Resources

The resource pool supports labour, equipment and material resources with code,
unit, standard rate, maximum units per day, calendar and active flag.
Assignments attach units per day to activities.

The **Histogram & levelling** view aggregates demand into daily, weekly or
monthly buckets, stacks it by resource type, draws capacity breaches and lists
overallocated periods. Levelling is a deterministic heuristic:

1. run the current CPM schedule,
2. prioritise activities by total float (most float yields first),
3. move the lowest-priority not-started contributor one working day at a time
   using an `SNET` constraint,
4. recalculate and repeat until no overload is found or the iteration limit is
   reached.

**Preview is read-only.** Applying the preview writes the `SNET` constraints
for not-started activities, recalculates and records a
`levelling_applied` run. The heuristic is not an optimiser; it is a transparent
way to remove local peaks within float.

### Cost Loading

Cost allocations attach a planned amount to an activity, optionally linked to
a BOQ / budget item, with a cost type (labour, material, equipment,
subcontract, other) and description. The activity's budgeted cost is the sum of
its allocations.

The view reconciles three sources:

- **Planned** — cost allocations, spread over the activity's planned working
  days for cash flow and PV,
- **Actual** — approved or paid expenses linked to the same BOQ item,
- **Committed** — open/partially invoiced commitments and approved/issued LPO
  totals.

Unmapped BOQ lines and unallocated expenses are shown separately so rounding
and mapping gaps are visible rather than hidden.

### Earned Value Management

EVM uses the cost-loaded programme and approved progress:

| Measure | Calculation |
| --- | --- |
| BAC | Sum of activity planned cost |
| PV | Planned cost spread over planned working days up to the data date |
| EV | Activity planned cost × percent complete (completed = 100%) |
| AC | Approved/paid expenses mapped to the activity's BOQ line |
| SV / CV | EV − PV / EV − AC |
| SPI / CPI | EV ÷ PV / EV ÷ AC |
| EAC | BAC ÷ CPI (falls back to AC + remaining budget when CPI is zero) |
| ETC | EAC − AC |
| VAC | BAC − EAC |
| TCPI | (BAC − EV) ÷ (BAC − AC) |

The tab shows KPI cards, an S-curve of cumulative PV/EV/AC/forecast, an
activity-level table and saved snapshots. Snapshots freeze the position as of a
date with notes and can be compared over time. Historical EV is reconstructed
from approved progress updates.

### Delay Analysis

The delay register records:

- reference (`D-001` …), title, description and event date,
- event type (employer, contractor, neutral, force majeure, weather, design,
  other) and responsible party,
- status (notified, assessed, agreed, rejected, closed),
- days claimed, EOT requested/granted and EOT status,
- cost impact,
- linked activities and inserted delay days per activity.

**Time impact analysis (TIA)** is an analytical CPM calculation, not a
contractual determination. For each linked activity it inserts the delay days
(extends duration for not-started work, remaining duration for in-progress
work, or an `SNET` shift for milestones), recalculates, and compares the base
and impacted finish dates, critical counts and every changed activity. The
result is stored on the event and shown in a modal.

The delay analysis summary compares the current programme with the primary
baseline, lists the current critical path and totals EOT and cost impact.

### What-if & Recovery Scenarios

A scenario starts from the current programme or an approved baseline and holds
a list of adjustments:

- **Activity** — duration delta (including negative compression) and/or start
  shift in working days,
- **Relationship** — lag delta in working days.

Running a scenario copies the base programme, applies the adjustments, runs
CPM and stores the forecast finish, slip, critical changes, warnings and a
row per activity. Nothing in the live programme changes.

**Promote** writes the adjustments to the live programme (duration, `SNET`
start constraints and relationship lag), recalculates with the
`scenario_promoted` trigger and marks the scenario active. Promotion is
confirmed in the UI because it changes the working programme.

### Reports

Eight reports are generated server-side in **CSV, XLSX and PDF**:

1. Master Project Schedule
2. Critical Path Report
3. Baseline Comparison
4. Resource & Manpower Plan
5. Progress Report
6. Two-Week Lookahead
7. Cost & Earned Value Report
8. Delay, EOT & TIA Register

Exports are standard-library only (no reportlab/openpyxl dependency): CSV is
UTF-8 with a BOM and formula-injection escaping, XLSX is a minimal OOXML
workbook, and PDF is a generated table document. See
[IMPORT_EXPORT.md](IMPORT_EXPORT.md) for the exchange formats and their
supported subset.

---

## Baseline immutability

Approved baselines are contractual snapshots and must not drift. The rules are
enforced in the API, not only in the UI:

| Action | Draft | Approved |
| --- | --- | --- |
| Edit name/description | ✅ | ❌ `409` |
| Delete | ✅ | ❌ unless `?authorize=true` **and** owner/admin |
| Approve | ✅ | ❌ `409` (“already approved”) |
| Reject | ✅ | ❌ `409` |
| Set as primary | ❌ (must be approved) | ✅ |
| Compare | ✅ | ✅ |

When an approved baseline is deleted with authorisation, the action is written
to the audit log as `planning.baseline_authorized_deleted` with the baseline
name, status and `authorized: true`. The UI shows a confirmation dialog that
spells out the owner/admin requirement.

Approval also makes the first approved baseline primary automatically if no
primary exists. Creating a baseline recalculates first, then snapshots the
current dates and budget so the baseline is internally consistent.

**Never overwrite an approved baseline.** To capture a revised programme,
create a new baseline; the previous approved record stays intact for audit and
comparison.

---

## Progress workflow

```
draft ──submit──▶ submitted ──approve──▶ approved
  ▲                   │
  └──────reject───────┘
```

- Only users with `planning.progress` can create/edit/delete/submit.
- Only users with `planning.approve` can approve/reject.
- A submitted or approved update cannot be edited.
- Approval applies each entry:
  - 100% → completed, actual finish set, remaining duration 0,
  - 1–99% → in progress, actual start set, remaining duration from the entry or
    derived from duration × (1 − percent),
  - 0% → not started, actual dates cleared.
- The data date moves forward when the update period is later.
- The project's weighted progress is recomputed using budgeted cost (or
  duration when no cost is loaded).
- The schedule is recalculated and a `progress_approved` run is recorded.

Rejected updates stay in the register with the reviewer and comment, but never
touch live actuals.

---

## Permissions

Seven planning permissions are added to the existing role matrix:

| Permission | Owner/Admin | Project manager | Finance | Procurement | Site engineer | Viewer |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `planning.read` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `planning.write` | ✅ | ✅ | — | — | — | — |
| `planning.baseline` | ✅ | ✅ | — | — | — | — |
| `planning.approve` | ✅ | ✅ | ✅ | — | — | — |
| `planning.progress` | ✅ | ✅ | — | — | ✅ | — |
| `planning.resources` | ✅ | ✅ | — | ✅ | — | — |
| `planning.cost` | ✅ | ✅ | ✅ | — | — | — |

`planning.write` covers calendars, settings, WBS, activity codes, activities,
relationships, manual recalculation, delay events, scenarios and imports.
`planning.baseline` covers baseline create/edit/delete/set-primary.
`planning.approve` covers baseline approve/reject and progress approve/reject.
`planning.resources` covers the resource pool, assignments and levelling.
`planning.cost` covers cost allocations and EVM snapshots.

The UI mirrors the same checks with `canPlanWrite()`, `canPlanBaseline()`,
`canPlanApprove()`, `canPlanProgress()`, `canPlanResources()` and
`canPlanCost()`, but the server is authoritative.

---

## Data model

The migration `03748ad9c892_planning_module.py` adds 22 additive tables:

| Group | Tables |
| --- | --- |
| Project setup | `plan_project_settings`, `plan_calendars`, `plan_calendar_exceptions` |
| Structure | `plan_wbs_nodes`, `plan_activity_code_types`, `plan_activity_code_values` |
| Programme | `plan_activities`, `plan_activity_code_assignments`, `plan_relationships`, `plan_schedule_runs` |
| Baselines | `plan_baselines`, `plan_baseline_activities`, `plan_baseline_relationships` |
| Progress | `plan_progress_updates`, `plan_progress_entries` |
| Resources | `plan_resources`, `plan_resource_assignments` |
| Cost/EVM | `plan_cost_allocations`, `plan_evm_snapshots` |
| Delay | `plan_delay_events`, `plan_delay_event_activities` |
| Scenarios | `plan_scenarios` |

All tables carry `company_id`; project-scoped tables also carry `project_id`.
Foreign keys cascade where child rows have no meaning without the parent, and
baseline/activity rows keep the source activity ID so comparisons survive
renames.

---

## API surface

All routes are under `/api/planning` and require a bearer token plus the
`X-Company-Id` tenant header. There are 90 route declarations across four
router modules:

| Module | Responsibilities |
| --- | --- |
| `routers/planning/core.py` | Calendars, settings, WBS, activity codes, activities, relationships, CPM run, Gantt payload, critical path, overview |
| `routers/planning/controls.py` | Baselines, progress updates, lookahead, resources, assignments, histogram, levelling, cost loading, EVM, cash flow |
| `routers/planning/analysis.py` | Delay events, TIA, delay analysis, scenarios, run/promote |
| `routers/planning/io.py` | Report catalog, CSV/XLSX/PDF reports, XER and MSPDI import/export |

Representative endpoints:

```text
GET    /api/planning/projects/{id}/gantt
POST   /api/planning/projects/{id}/schedule
GET    /api/planning/projects/{id}/critical-path
POST   /api/planning/projects/{id}/baselines
POST   /api/planning/baselines/{id}/approve
GET    /api/planning/baselines/{id}/compare
POST   /api/planning/progress-updates/{id}/approve
GET    /api/planning/projects/{id}/resources/histogram
POST   /api/planning/projects/{id}/levelling/preview
POST   /api/planning/projects/{id}/levelling/apply
GET    /api/planning/projects/{id}/cost-loading
GET    /api/planning/projects/{id}/evm
POST   /api/planning/delay-events/{id}/tia
POST   /api/planning/scenarios/{id}/run
POST   /api/planning/scenarios/{id}/promote
GET    /api/planning/projects/{id}/reports/{report_key}?format=csv|xlsx|pdf
GET    /api/planning/projects/{id}/export/xer
POST   /api/planning/projects/{id}/import/xer
GET    /api/planning/projects/{id}/export/mspdi
POST   /api/planning/projects/{id}/import/mspdi
```

The OpenAPI schema is available at `/api/docs` when API docs are enabled.

---

## Frontend architecture

The planning SPA is split into focused ES modules:

| File | Role |
| --- | --- |
| `views/planning/index.js` | Tab shell, project switcher, route handling, lazy render dispatch |
| `views/planning/shared.js` | Planning API client, formatters, permissions helpers, calendars, shared modals, warnings banner |
| `views/planning/core.js` | Dashboard, WBS, Activities, Relationships, Critical Path |
| `views/planning/gantt.js` | Virtualised Gantt, zoom, drag/resize/link interactions |
| `views/planning/delivery.js` | Baselines, Progress, Resources/histogram/levelling |
| `views/planning/commercial.js` | Cost loading, EVM, Delay/TIA, Scenarios, Reports/import/export |
| `assets/css/planning.css` | Planning layout, Gantt, KPI, table and warning styles |

There is no build step. `frontend/index.html` loads the modules directly, and
`/assets/` is served with `Cache-Control: no-cache` so unhashed assets always
revalidate. The app route is registered in `frontend/assets/js/app.js`; the nav
group is collapsible and uses the existing icon set.

The Gantt only renders the rows in the scroll window plus eight rows of
buffer, re-rendering on scroll with `requestAnimationFrame`. Pointer maths is
done in unzoomed CSS pixels so browser zoom does not distort drag distances.

---

## Integration points

Planning reads from the existing commercial modules; it never duplicates their
data:

- **Projects** — code, name, currency, start/end dates, status and progress.
- **Budgets and BOQ** — cost allocations reference budget items; budget
  totals and BOQ descriptions appear in cost loading and reports.
- **Expenses** — approved or paid expenses linked to a BOQ item become mapped
  actual cost. Unmapped expenses are reported separately.
- **Commitments and LPOs** — open commitments and approved/issued LPO totals
  appear as committed cost.
- **Auth, tenancy and audit** — planning reuses the existing `CompanyContext`,
  permission dependency and `audit_record` service.

**Not directly linked in this release:** site reports and the document
register do not yet attach to planning activities, and the company dashboard
does not yet show planning KPIs. The planning dashboard and
`GET /api/planning/overview` provide the programme view instead. These are
natural follow-ups rather than hidden behaviour.

---

## Known limitations

- **Working-day granularity.** Durations, lags and float are whole days; hours
  are used only for display/export conversion. There is no shift calendar,
  resource-dependent scheduling or cost-account weighting beyond budgeted cost.
- **Levelling is a heuristic.** It moves not-started activities within float
  and may leave residual overallocations or increase the project finish when
  float is insufficient. The preview states which case occurred.
- **EVM is activity-based.** PV is spread evenly across each activity's planned
  working days. There is no separate cost account, WBS-level earned value or
  revenue/retention model.
- **Delay analysis is analytical.** TIA is not a contractual entitlement
  determination; the UI and API responses say so explicitly.
- **Exchange is a supported subset.** XER loses calendar exceptions and
  resource assignments; MSPDI regenerates codes and WBS names. See
  [IMPORT_EXPORT.md](IMPORT_EXPORT.md).
- **Single programme per project.** There is no multi-project portfolio
  levelling or inter-project logic in this release.

---

## Tests and QA

The planning suite adds **41 tests** to the existing 36, for **77 passing
tests** overall:

| File | Tests | Coverage |
| --- | ---: | --- |
| `tests/test_planning_engine.py` | 23 | Calendar arithmetic, FS/SS/FF/SF logic, lag, milestones, constraints (`SNET`/`SNLT`/`FNET`/`FNLT`/`MSO`/`MFO`/`ALAP`), free-float ALAP placement, float, critical/near-critical, driving logic, cycles, retained logic, out-of-sequence warnings, per-activity calendars |
| `tests/test_planning_api.py` | 11 | Lazy setup, calendar CRUD, WBS hierarchy, activity codes, activity/relationship lifecycle, recalculation, role permissions, tenant isolation, baseline immutability/compare, progress workflow/lookahead |
| `tests/test_planning_controls.py` | 7 | Resources/histogram/levelling, cost loading/EVM/cash flow/snapshots, delay/TIA, scenarios, reports in all formats, XER and MSPDI round-trips and error paths |

The browser QA pass covered all 14 tabs at a simulated 1440 desktop width with
zero console errors, and exercised real mutations end to end: baseline create
→ approve → immutability guards → authorised delete, progress draft → submit →
approve, cost allocation, EVM snapshot, delay event + TIA, scenario run and
promotion, report downloads and an XER export/import round-trip. The demo data
was reseeded afterwards.

Run the suite with:

```bash
.venv/bin/python -m pytest -q
```

---

## Next steps

Sensible extensions, in rough order of value:

1. Link site reports, documents and RFIs to activities and delay events.
2. Surface planning health on the company dashboard and project overview.
3. Add a seeded overallocation so the levelling preview demonstrates a real
   move out of the box.
4. Add cost-account/WBS-level EVM and a cash-flow forecast by month.
5. Support activity steps, weighted progress and multiple progress calendars.
6. Add resource-dependent scheduling and a proper levelling optimiser.
7. Add document attachments to baselines and delay events.
