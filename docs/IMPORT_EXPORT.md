# Reports, XER and MSPDI Exchange

The Reports tab bundles three output families on one API surface:

1. eight server-generated **reports** in CSV, XLSX and PDF,
2. **Primavera P6 XER** export and import (supported subset),
3. **Microsoft Project XML (MSPDI)** export and import (supported subset).

Everything is implemented with the Python standard library — no reportlab,
openpyxl, lxml or pandas. The code lives in
`backend/app/routers/planning/io.py` (with `services/csvutil.py` for CSV).

All endpoints require a bearer token, the `X-Company-Id` tenant header and
`planning.read` (exports/reports) or `planning.write` (imports). Output is
server-local generated on demand; nothing is stored on disk.

---

## 1. Reports

### Catalog

`GET /api/planning/reports/catalog` returns the eight report definitions
(`key`, `name`, `description`).

`GET /api/planning/projects/{project_id}/reports/{report_key}?format=csv|xlsx|pdf`

- `format` defaults to `csv`; any other value is rejected by query validation
  with `422`.
- Unknown `report_key` → `404 Report not found`; unknown project → `404`.
- Filename: `{PROJECT_CODE}_{report_key}.{ext}` (unsafe characters replaced
  with `_`).
- All eight reports use the primary approved baseline when they need one:
  `master-schedule` adds baseline dates, `baseline-comparison` is built from
  it. If no approved baseline exists, baseline columns are blank and the
  baseline-comparison report is empty with a `No approved baseline` subtitle.
- Each report is preceded by a subtitle in PDF:
  `{code} - {name} | Data date YYYY-MM-DD | Currency XXX` (plus
  report-specific context such as baseline name, lookahead window or project
  finish variance).

### Report definitions

| Key | Name | Rows |
| --- | --- | --- |
| `master-schedule` | Master Project Schedule | Every activity in register order |
| `critical-path` | Critical Path Report | Critical and near-critical activities, sorted by early start then code |
| `baseline-comparison` | Baseline Comparison | Comparison of the primary baseline against the live programme |
| `resources` | Resource & Manpower Plan | Every resource assignment with planned cost |
| `progress` | Progress Report | Every activity with planned vs actual progress |
| `lookahead-2` | Two-Week Lookahead | Activities intersecting the next 2 weeks from the data date |
| `cost-evm` | Cost & Earned Value Report | Activity cost/EVM rows plus summary rows |
| `delay` | Delay, EOT & TIA Register | Delay events ordered by event date |

#### `master-schedule`

Columns: `WBS, Activity ID, Activity Name, Type, Duration (d), Start, Finish,
Late Finish, Total Float, Free Float, Critical (% Yes/No), % Complete,
Status, Baseline Start, Baseline Finish`.

Baseline dates come from the primary baseline, matched by source activity ID.
After an XER/MSPDI **replace** import, activity IDs are new, so baseline date
columns are blank for replaced activities even though baseline comparison
still matches by activity code.

#### `critical-path`

Columns: `Activity ID, Activity Name, WBS, Status, Duration (d), Early Start,
Early Finish, Total Float, Free Float, Criticality (Critical/Near-critical),
Driving Predecessors, % Complete`.

`Driving Predecessors` lists only links flagged `is_driving`, formatted as
`CODE TYPE` with an explicit signed lag when non-zero (for example
`A1010 FS+2`).

#### `baseline-comparison`

Columns: `Activity ID, Activity Name, Status, Baseline Start, Baseline Finish,
Current Start, Current Finish, Start Var (d), Finish Var (d), Duration Var (d),
Float Var (d), Cost Var, Change`.

- `Status` is the live activity status, or `removed` when the baseline row no
  longer exists.
- `Change` is the comparison classification: `changed`, `unchanged`, `new` or
  `removed`.
- Variances are working days on the project's default calendar (`current −
  baseline`; positive finish variance means later). Cost variance is rounded to
  cents.
- An activity is `changed` when start/finish/duration/float/cost varies or its
  critical flag differs.
- Comparison matches by source activity ID and falls back to activity code
  after a replace import.
- The PDF subtitle adds `Baseline: {name} | Project finish variance: N d`.

#### `resources`

Columns: `Resource, Type, Unit, Activity ID, Activity Name, Start, Finish,
Units/Day, Total Units, Rate, Planned Cost`.

`Total Units = units_per_day × duration_days` (0 for milestones), and
`Planned Cost = round(total_units × standard_rate, 2)`.

#### `progress`

Columns: `Activity ID, Activity Name, WBS, Status, Duration (d), Remaining (d),
Early Start, Early Finish, Planned %, Actual %, Variance %, Actual Start,
Actual Finish, Total Float`.

Planned % is a reporting heuristic from dates relative to the data date:
`100` when the activity finishes on or before the data date, `50` when it is
in progress across the data date and not `not_started`, otherwise `0`.
Variance is `actual % − planned %` rounded to one decimal.

#### `lookahead-2`

Columns: `Activity ID, Activity Name, Status, Start, Finish, Duration (d),
Remaining (d), Total Float, Critical (Yes/No), % Complete, Resources`.

Uses the same window logic as the Progress tab (`controls.lookahead(...,
weeks=2)`): activities whose scheduled range intersects the next two weeks
from the data date and that are not completed. Resources are rendered as
`Name (units/day)` separated by commas. The subtitle appends
`Lookahead {from_date} to {to_date}`.

#### `cost-evm`

Columns: `Code, Activity / Metric, Budget, PV, EV, AC, SPI, CPI, % Complete`.

One row per activity from the EVM calculation, followed by summary rows:

- `TOTAL` — project totals including BAC, PV, EV, AC, SPI, CPI and weighted
  % complete,
- `EAC` — EAC in the Budget column, `ETC` in the PV column, VAC and TCPI
  labels across the remaining columns,
- `FORECAST` — `TCPI {value}` label row.

#### `delay`

Columns: `Ref, Title, Event Date, Type, Responsible, Status, Days Claimed,
TIA Delay (d), Impacted Finish, EOT Requested, EOT Granted, EOT Status,
Cost Impact`.

`TIA Delay (d)` and `Impacted Finish` are read from the stored analysis result
on each delay event (blank until a TIA has been run).

### File formats

#### CSV

- UTF-8 with a BOM (`\ufeff`), CRLF line endings, one header row.
- Dates serialised as ISO `YYYY-MM-DD`, `Decimal` as plain strings.
- **Formula-injection protection:** any text cell whose first character is
  `=`, `+`, `-`, `@`, tab or carriage return is prefixed with `'`.
- `Cache-Control: no-store`; media type `text/csv; charset=utf-8`.

#### XLSX

- Minimal OOXML package (`[Content_Types].xml`, `_rels/.rels`,
  `xl/workbook.xml`, `xl/_rels/workbook.xml.rels`, `xl/styles.xml`,
  `xl/worksheets/sheet1.xml`) written with `zipfile`.
- Single worksheet named after the report title (illegal characters removed,
  truncated to 31 characters).
- Header row styled with bold white text on a dark fill (`#122C44`); column
  widths sized from content (minimum 10, capped at 48).
- Numbers (int, float, `Decimal`, not bool) written as numeric cells; booleans
  as `Yes`/`No`; dates as ISO strings; other values as inline strings with
  formula-injection prefixing (same leading-character rule as CSV).
- No formulas, charts, freeze panes or multi-sheet workbooks.

#### PDF

- Hand-built PDF 1.4, landscape 842 × 595 pt (A4 landscape), Helvetica /
  Helvetica-Bold base fonts — no embedding.
- Navy title band with report title and subtitle, shaded column-header band,
  equal-width columns, automatic font size (7 pt up to 8 columns, 6.2 pt up to
  12, 5.4 pt beyond), text truncated per column width.
- Multi-page table with repeated header on every page and footer
  `BuildPilot - Construction Controls | Planning & Scheduling` plus page
  number.
- Text is restricted to printable ASCII; other characters are replaced with
  `?` (currency symbols, smart quotes and accented letters are lost). `×`
  becomes `?` in headers/cells.
- No wrapping inside cells, no images, no bookmarks, no embedded fonts.

---

## 2. Primavera P6 XER exchange

### Export — `GET /api/planning/projects/{project_id}/export/xer`

Returns `text/plain; charset=utf-8` with CRLF line endings and filename
`{PROJECT_CODE}_buildpilot.xer`.

File layout:

```text
ERMHDR 19.12 <export date> BuildPilot ...
%T  PROJECT
%F  proj_id  proj_short_name  proj_name  plan_start_date  plan_end_date  last_recalc_date
%R  1  <code>  <name>  <schedule_start>  <must_finish_date>  <data_date>
%T  CALENDAR
...
%T  PROJWBS
...
%T  TASK
...
%T  TASKPRED
...
%E
```

Tables and columns written:

| Table | Columns | Notes |
| --- | --- | --- |
| `PROJECT` | `proj_id, proj_short_name, proj_name, plan_start_date, plan_end_date, last_recalc_date` | One row, `proj_id = 1`; dates formatted `YYYY-MM-DD 08:00`; `plan_end_date` is the must-finish date when set |
| `CALENDAR` | `clndr_id, clndr_name, default_flag, clndr_data` | `clndr_data` is a plain comma-separated list of working weekdays, **not** P6's native calendar blob; exceptions/holidays are not exported |
| `PROJWBS` | `wbs_id, proj_id, wbs_short_name, wbs_name, parent_wbs_id, seq_num` | Sequential ids in code order; `parent_wbs_id` references the parent's sequential id |
| `TASK` | `task_id, proj_id, wbs_id, task_code, task_name, task_type, duration, target_drtn_hr_cnt, early_start_date, early_end_date, late_start_date, late_end_date, act_start_date, act_end_date, total_float_cnt, status_code, phys_complete_pct, remain_drtn_hr_cnt, cstr_type, cstr_date, clndr_id, critical_flag` | `task_type` is `TT_Task` or `TT_Mile`; `status_code` is `TK_NotStart`, `TK_Active` or `TK_Complete`; durations/remaining are days and days × 8 hours; `cstr_type` maps to `CS_SNET`, `CS_SNLT`, `CS_FNET`, `CS_FNLT`, `CS_MSO`, `CS_MFO`, `CS_ALAP`; `critical_flag` is `Y`/`N` |
| `TASKPRED` | `task_pred_id, task_id, pred_task_id, proj_id, pred_proj_id, pred_type, lag_hr_cnt` | `task_id` is the successor, `pred_task_id` the predecessor; `pred_type` is `PR_FS`/`PR_SS`/`PR_FF`/`PR_SF`; lag is days × 8 hours (may be negative) |

Not exported: resource tables, activity codes, cost/expense tables, progress
history, baselines, calendars' holiday exceptions, UDFs, notebooks.

### Import — `POST /api/planning/projects/{project_id}/import/xer?replace=false`

`multipart/form-data` with field `file`. Maximum size **15 MB** (`400` if
larger). The parser accepts UTF-8 (with optional BOM) and falls back to
latin-1, reading `%T` table, `%F` fields and `%R` rows until `%E`.

Used tables:

- `PROJWBS` — `wbs_id`, `parent_wbs_id`, `wbs_short_name` (code),
  `wbs_name` (name). Nodes are matched by code and reused if they already
  exist; new nodes are created parent-first (up to `n+1` passes for out-of-order
  parents; an unresolved parent imports the node at the top level). Missing
  codes become `W{n}`.
- `TASK` — `task_id` (external key), `task_code`, `task_name`, `task_type`,
  `duration` or `target_drtn_hr_cnt` (hours ÷ 8) or `duration_hours`, `wbs_id`,
  `status_code`, `phys_complete_pct`, `act_start_date`, `act_end_date`,
  `cstr_type`, `cstr_date`, `remain_drtn_hr_cnt` (hours ÷ 8), and
  `early_start_date` as a schedule-start hint.
- `TASKPRED` — `task_id` (successor), `pred_task_id`, `pred_type`,
  `lag_hr_cnt` (hours ÷ 8).

Mapping rules:

| XER | BuildPilot |
| --- | --- |
| `task_type` starting `TT_MILE` | Milestone (duration forced to 0) |
| Duplicate `task_code` (collision with an existing activity or within the file) | Suffixed `-2`, `-3`, …; the original colliding code is collected in `skipped_codes` |
| Missing `task_code` | Generated `A{count+1:04d}` |
| `TK_Complete` or `phys_complete_pct ≥ 100` | `completed` (percent forced 100, remaining 0) |
| `TK_Active` or percent > 0 | `in_progress` |
| Otherwise | `not_started` |
| `cstr_type` unknown or dated constraint without `cstr_date` | Constraint dropped |
| `clndr_id` | Ignored — imported activities use the project's default calendar |
| `pred_type` unknown | Falls back to `FS` |
| Missing predecessor/successor or duplicate pair | Link skipped |

Calendar assignments are **not** imported: every imported activity is placed
on the project's default calendar, so working-day dates can shift if the XER
source used non-standard or exception calendars.

### Schedule start after import

If the imported tasks carry an early/start date (earliest of `start`,
`early_start`, `target_start_date`), the earliest one becomes
`settings.schedule_start` when replacing the programme or when the project had
no other activities. The data date is set to that start only if it is unset,
or (when appending) if the current data date is earlier than the imported
start. Replacing keeps the existing data date.

Every import then recalculates CPM with trigger `import_xer` (a
`plan_schedule_runs` row is written). If the imported logic contains a cycle or
another scheduling error, the whole transaction is rolled back and the API
returns `400 Import failed: …`.

### Response and errors

```json
{
  "activities": 64,
  "relationships": 95,
  "wbs_nodes": 22,
  "skipped_codes": [],
  "project_finish": "2027-09-08",
  "warnings": [ …first 20 warnings… ]
}
```

| Status | Condition |
| --- | --- |
| `400` | File > 15 MB, no `TASK` table, or `Import failed: …` (scheduling error) |
| `403` | Missing `planning.write` |
| `404` | Project not in the caller's company |
| `422` | Missing `file` field |

Import is audit-logged as `planning.import_xer` with the summary counts and
project finish.

### Round-trip caveats (XER)

- **Calendar exceptions and holiday shifts are lost.** A non-working holiday
  in BuildPilot's default calendar is not represented in the XER calendar
  row, so re-importing the exported file schedules activities on that date
  and the forecast finish can move earlier. This is the known cause of project
  finish drift on an XER round-trip.
- **Holidays in imported XERs are ignored** — the imported file schedules on
  the project's existing default calendar, not on the XER calendar.
- **Resources and cost data are not exchanged.** Resource assignments and
  cost allocations have no XER representation here.
- **Activity codes are not exchanged** (assignment rows are not exported).
- **Progress history** is reduced to current status, percent complete and
  actual dates.
- A **replace** import generates new activity and relationship IDs; see §4.

---

## 3. Microsoft Project XML (MSPDI) exchange

### Export — `GET /api/planning/projects/{project_id}/export/mspdi`

Returns `application/xml; charset=utf-8`, filename
`{PROJECT_CODE}_buildpilot.xml`. Root element
`<Project xmlns="http://schemas.microsoft.com/project">` with
`SaveVersion 14`, project `Name`/`Title`/`CurrencyCode`, `StartDate` and
`FinishDate` (earliest early start / latest early finish, `T08:00:00`),
`CalendarUID 1`, `MinutesPerDay 480`, `MinutesPerWeek 2400`,
`DaysPerMonth 20`.

- **Calendar:** a single base calendar `Standard` (UID 1) with Monday–Friday
  `08:00–12:00` and `13:00–17:00`. BuildPilot's calendars, exceptions, 6-day
  weeks and per-activity calendar overrides are not exported.
- **Tasks:** UID 0 project summary row, then UID 1..N in activity register
  order. Each task carries `Name`, `WBS`/`OutlineNumber` = WBS code,
  `OutlineLevel`, `Start`/`Finish` (early dates), `Duration` as
  `PT{days×8}H0M0S`, `DurationFormat 7`, `Milestone 0/1`, `PercentComplete`,
  `Critical 0/1`, `TotalSlack`/`FreeSlack` in tenths of a minute
  (days × 4800), actual dates when set, and `ConstraintType` using the MS
  Project enumeration (`ALAP=1, MSO=2, MFO=3, SNET=4, SNLT=5, FNET=6, FNLT=7`;
  `0` = As Soon As Possible when unconstrained) with `ConstraintDate` when set.
- **Predecessor links:** nested `<PredecessorLink>` per incoming relation with
  `PredecessorUID`, `Type` (`FS=1, FF=0, SF=2, SS=3`), `CrossProject 0`,
  `LinkLag = lag_days × 4800`, `LagFormat 7`.
- Activity codes, resources, assignments, costs, notes and progress history
  are **not exported**; only current percent/actual dates are.

### Import — `POST /api/planning/projects/{project_id}/import/mspdi?replace=false`

`multipart/form-data` field `file`; maximum 15 MB; XML namespaces are
stripped before reading. Skips UID 0, tasks with empty names and tasks with
`IsNull = 1`.

| MSPDI | BuildPilot |
| --- | --- |
| `WBS` (or `OutlineNumber`) | A WBS node with that code, created flat (no parent hierarchy) and named `WBS <code>` |
| Task `Name` | Activity name |
| `UID` | External key for predecessor links |
| `Duration` (`PTxHyMzS`) | Days = round(hours ÷ 8); missing/unparsable defaults to 1 day |
| `Milestone = 1` | Milestone (duration 0) |
| `PercentComplete`, `ActualStart`, `ActualFinish` | Status: completed if 100% or actual finish; in progress if > 0% or actual start; else not started |
| `ConstraintType` / `ConstraintDate` | Mapped back via the inverse table; dated constraints without a date are dropped |
| `Start` | Schedule-start hint |
| `PredecessorLink` | `PredecessorUID` → predecessor, `Type` inverse map, `LinkLag ÷ 4800` rounded to days |
| Task code | **Not read** — codes are regenerated `A0001`, `A0002`, … (collision suffixes `-2` apply when appending to an existing programme) |

Imported WBS is flat and renamed `WBS <code>` rather than preserving original
WBS names or hierarchy. The same `_import_rows` routine as XER applies the
duplicate-code handling, relation de-duplication, schedule-start rules,
recalculation trigger `import_mspdi`, audit action `planning.import_mspdi` and
response shape.

Errors: `400 Invalid MS Project XML: …` for malformed XML, `400 No Tasks
element found…`, `400 No tasks found in the MS Project XML file` when no task
rows are produced, `400` over 15 MB, `400 Import failed: …` if the imported
logic cannot be scheduled, `422` for a missing file.

### Round-trip caveats (MSPDI)

- Activity **codes change** to the generated `A0001…` sequence, so links to
  BuildPilot activity codes and code-based filters do not survive.
- WBS **names and hierarchy are replaced** by a flat list named `WBS <code>`.
- Calendars collapse to the Mon–Fri Standard calendar; per-activity calendars,
  6-day weeks and holidays are lost, which shifts dates.
- Resources, assignments, costs, activity codes, notes, baselines and progress
  history are not part of the exchange.
- `LagFormat`/`LinkLag` are treated as days in tenths of a minute; lags in
  other MS Project formats are not interpreted.

---

## 4. Replace semantics and what survives an import

Both imports accept `?replace=false` (default) or `?replace=true`.

### Append (`replace=false`)

- Existing activities, relationships and WBS remain.
- Imported WBS nodes are matched by code; unmatched codes are created.
- Imported activities with colliding codes receive `-2`, `-3`, … suffixes
  and the original colliding codes are returned in `skipped_codes`.
- Imported relationships that would duplicate an existing predecessor →
  successor pair are skipped.
- The project keeps its schedule start unless it had no activities at all.

### Replace (`replace=true`)

Before inserting imported rows, `_clear_planning_programme` deletes:

- activity-code assignments for all existing activities,
- **cost allocations** for all existing activities,
- **progress entries** on progress updates for all existing activities,
- delay-event activity links for all existing activities,
- **resource assignments** for all existing activities,
- all relationships,
- all WBS nodes (parent links cleared first to avoid self-reference
  ordering issues),
- all activities.

The following planning records are **kept**:

| Record | State after replace |
| --- | --- |
| Calendars and settings | Unchanged (settings schedule start/data date follow the rules in §2) |
| Resources | Kept in the pool, now unassigned |
| Activity code types and values | Definitions kept; assignments deleted |
| Baselines (approved and draft) | Kept, immutable; comparison falls back to activity-code matching because activity IDs changed |
| Progress update headers | Kept as history; their entry lines were deleted, so they no longer describe the new activities |
| Delay events | Kept with EOT/cost data and stored TIA result; activity links were deleted |
| EVM snapshots | Kept as frozen historical snapshots |
| Scenarios | Kept, including adjustments that reference old activity/relationship IDs; those adjustments report `skipped: "Activity not found in base programme"` (or relationship) when the scenario is next run |

Imports are destructive only to the live programme and its direct attachments.
They are recorded in the audit log with the summary counts. The UI places a
“Replace live programme” checkbox next to the import controls and shows the
supported-subset notice; leaving it unchecked appends.

---

## 5. Verification and tests

`tests/test_planning_controls.py` covers:

- report catalog contents and all eight reports returning non-empty CSV with
  expected headers,
- XLSX responses being valid ZIP packages with the expected content type,
- PDF responses starting with `%PDF-1.4` and containing the header text,
- CSV formula-injection neutralisation (`=`, `+`, `-`, `@` cells prefixed),
- unknown report key `404` and invalid format rejection,
- XER export containing `ERMHDR`, `TASK`, `TASKPRED`, and an XER round-trip
  through the import endpoint with `replace=true`,
- MSPDI export containing `<Project` and `<Tasks>`, and a successful
  re-import,
- import error paths (missing/empty content, malformed XML).

The manual browser QA pass additionally exercised every report download,
XER export → UI import with replace checked → post-import overview, progress,
EVM, TIA, scenario run, report, export and baseline comparison (code
fallback), then reseeded the demo data.

---

## 6. Limits and next steps

- **No true P6 or MS Project compatibility guarantee.** These are supported
  subsets aimed at exchanging activities, logic, durations, constraints and
  current progress status. Do not treat them as certified P6/MSP interchange.
- **No holiday or shift calendars** in either exchange.
- **No resource, cost or activity-code exchange.**
- **Reports are single-sheet and fixed-column.** There are no pivot tables,
  custom report builder, WBS rollup report, or scheduling log report yet.
- **PDF is ASCII-only** and fixed landscape; non-Latin text and wide tables
  rely on truncation.
- **Possible follow-ups:** include calendar exceptions in XER `clndr_data`,
  export activity codes as P6 `ACTVCODE`/`TASKACTV`, add resource and cost
  tables, preserve MSPDI custom fields, and add an explicit pre-import diff
  preview showing what a replace operation will delete.
