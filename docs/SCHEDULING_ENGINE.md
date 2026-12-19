# Scheduling Engine (CPM)

BuildPilot's planning module ships its own critical path method (CPM) engine
in `backend/app/services/scheduling/`. It has no third-party scheduler
dependency and is deterministic: the same inputs always produce the same
dates, float, criticality and warnings.

| File | Responsibility |
| --- | --- |
| `calendars.py` | Working-day calendar arithmetic (`CalendarSpec`, `SchedulingError`, `calendar_from_model`) |
| `cpm.py` | `run_cpm`, input/result dataclasses, topological sort, forward/backward pass, ALAP, float, driving logic, warnings |
| `__init__.py` | Public exports |
| `../planning/core.py` | Loads database rows into engine inputs, persists results, writes `plan_schedule_runs` |

The engine is used directly by:

- `schedule_project()` after every schedule mutation,
- baseline creation (to snapshot fresh dates),
- progress approval,
- levelling preview/apply,
- delay time impact analysis (TIA),
- what-if scenario runs,
- XER and MSPDI imports.

---

## 1. Model and units

The engine works in **whole working days** on inclusive dates.

- A task of duration `D ≥ 1` working days starting on day `S` finishes on
  `S + (D − 1)` working days on its calendar.
- A **milestone** has duration `0` and starts and finishes on the same working
  day. The engine forces `duration_days = 0` whenever `activity_type ==
  "milestone"`.
- A **lag** is a signed number of working days and may be negative.
- `hours_per_day` is carried on the calendar for display/export; it does not
  change CPM arithmetic.

### Inputs

`ActivityInput`

| Field | Meaning |
| --- | --- |
| `id` | Unique activity identifier |
| `duration_days` | Whole working days (0 for milestones) |
| `calendar_id` | Optional calendar override; falls back to the project default |
| `activity_type`, `status` | `task`/`milestone`; `not_started`/`in_progress`/`completed` |
| `constraint_type`, `constraint_date` | Optional scheduling constraint (see §6) |
| `percent_complete`, `actual_start`, `actual_finish`, `remaining_duration` | Progress data |
| `code`, `name` | Labels used in warnings |

`RelationshipInput`

| Field | Meaning |
| --- | --- |
| `id`, `predecessor_id`, `successor_id` | Link identity and endpoints |
| `rel_type` | `FS`, `SS`, `FF` or `SF` (default `FS`) |
| `lag_days` | Signed working-day lag (default `0`) |
| `lag_calendar_id` | Calendar used to count the lag; falls back to the predecessor's calendar |

`ScheduleOptions`

| Field | Default | Meaning |
| --- | --- | --- |
| `schedule_start` | required | Earliest date not-started activities may begin (normalised to a working day on each activity's calendar) |
| `data_date` | `None` | Progress cut-off for in-progress work |
| `must_finish_date` | `None` | Contractual deadline used in the backward pass |
| `critical_float_threshold` | `0` | Activities with total float ≤ threshold are critical |
| `near_critical_days` | `5` | Near-critical band above the threshold |

`calendars` is a dict of `CalendarSpec` keyed by id; `default_calendar_id`
selects the fallback. If no calendars are supplied, a standard Mon–Fri
calendar is used.

### Calendar arithmetic (`CalendarSpec`)

A calendar is:

- a `workweek` set of weekday numbers (`0` = Monday … `6` = Sunday, default
  Mon–Fri),
- `exceptions`: a date → bool map, where `False` marks a holiday (non-working)
  and `True` marks an extra working day (for example a Saturday shift),
- `hours_per_day` (default `8.0`).

Exceptions win over the workweek. Provided operations:

| Method | Semantics |
| --- | --- |
| `is_working(day)` | Exception if present, else weekday membership |
| `on_or_after(day)` / `on_or_before(day)` | Nearest working day at or after/before `day`; raises `SchedulingError` if the calendar has no working day within ~10 years |
| `next_working(day)` / `prev_working(day)` | Strictly after/before `day` |
| `add_workdays(day, n)` | Move `n` working days; `add_workdays(Mon, 0) == Mon`, `add_workdays(Mon, 1) == Tue`; negative `n` moves backwards; start is normalised first |
| `diff_workdays(start, end)` | Signed working-day distance using `add_workdays` semantics |
| `finish_for_start(start, duration)` | Inclusive finish; `duration ≤ 0` returns `start` |
| `start_for_finish(finish, duration)` | Inverse of `finish_for_start` |
| `working_days_between_dates(start, end)` | Inclusive list of working days (used by cost/PV spreading) |

Mixed-calendar links are handled by mapping: a requirement computed on the lag
calendar is normalised with `success_calendar.on_or_after(requirement)`.

---

## 2. Validation and error handling

`run_cpm` raises `SchedulingError` (a `ValueError` subclass) for structural
problems. The API turns this into HTTP `400` with the message, and any open
transaction is rolled back.

| Condition | Message shape |
| --- | --- |
| Duplicate activity id | `Duplicate activity id …` |
| Negative duration | `Activity … has a negative duration (N days)` |
| Unknown constraint type | `Unsupported constraint type '…'` |
| Non-ALAP constraint without a date | `Activity … has constraint X without a date` |
| Relationship endpoint missing from activities | `Relationship references an activity that does not exist` |
| Self-link | `Activity … cannot be its own predecessor` |
| Unknown relationship type | `Unsupported relationship type '…'` |
| Two links between the same predecessor and successor (any type) | `Duplicate relationship into … from the same predecessor` |
| Cycle in logic | `Circular logic detected — the schedule cannot be calculated. Involved activities: …` (up to six codes) |
| Calendar with no working days | `Calendar '…' has no working days` |

The router layer keeps database constraints aligned: activity and relationship
writes validate before calling the engine, so a rejected edit never leaves
partial data behind.

---

## 3. Topological order

Kahn's algorithm over the activity graph:

1. Start with all activities that have no predecessors, ordered by their input
   order (the database query orders by `sort_order`, then `code`).
2. Pop the earliest ready activity, append it to `topo`, and decrement the
   in-degree of its successors.
3. Append newly ready successors and re-sort the ready list by input order.

This makes `topo_order` stable for a given input. If fewer activities are
emitted than exist, the remaining nodes with in-degree > 0 form the cycle and
`SchedulingError` is raised with their codes.

Result field `topo_order` exposes the ordering for debugging and tests.

---

## 4. Forward pass (early dates)

For each activity in `topo_order`:

1. **Relationship requirements.** Every incoming link produces a candidate start
   date on the successor's calendar. `lag_cal` is the link's lag calendar or
   the predecessor's calendar; `succ_cal` is the successor's calendar;
   `dur` is the successor's duration.

   | Type | Requirement |
   | --- | --- |
   | `FS` | `base = lag_cal.next_working(pred.early_finish)`; `req = succ_cal.on_or_after(lag_cal.add_workdays(base, lag))` |
   | `SS` | `base = lag_cal.on_or_after(pred.early_start)`; `req = succ_cal.on_or_after(lag_cal.add_workdays(base, lag))` |
   | `FF` | `base = lag_cal.on_or_after(pred.early_finish)`; `fin = lag_cal.add_workdays(base, lag)`; start such that finish is `succ_cal.on_or_after(fin)` |
   | `SF` | `base = lag_cal.on_or_after(pred.early_start)`; `fin = lag_cal.add_workdays(base, lag)`; start such that finish is `succ_cal.on_or_after(fin)` |

2. **Natural start.** `max_req` is the latest of all requirements (none for an
   activity with no predecessors). `natural_start = max(cal.on_or_after(schedule_start), max_req)`.
   `natural_start` is retained on the result for driving-logic checks.

3. **Date calculation by status.**

   - **`completed`**
     - `early_start = actual_start or natural_start`,
       `early_finish = actual_finish or early_start`.
     - `remaining_duration = 0`; scheduled dates equal early dates.
     - Warns `missing_actuals` if actual start or finish is missing, and
       `out_of_sequence` if `actual_start < max_req`.
     - Completed work is not moved by logic or constraints; it anchors the
       forward pass for its successors.
   - **`in_progress`**
     - `early_start = actual_start or natural_start`; warns
       `missing_actuals` when actual start is missing and `out_of_sequence`
       when `actual_start < max_req`.
     - `remaining = remaining_duration` if supplied, else
       `round(duration × (1 − percent/100))`, clamped at 0.
     - `remaining_boundary = max(cal.on_or_after(early_start), natural_start, data_date)`.
     - If `remaining <= 0`: `early_finish = actual_finish or cal.on_or_after(remaining_boundary)`.
       Otherwise `early_finish = cal.finish_for_start(remaining_boundary, remaining)`.
     - `scheduled_start = remaining_boundary` when work remains, else
       `early_start`; `scheduled_finish = early_finish`.
     - This is **retained logic**: unfinished predecessor work pushes the
       remaining work, but an activity that has already started is not pulled
       back before the data date. Its finished portion is never rescheduled.
   - **`not_started`**
     - Starts at `natural_start`, then the forward constraint is applied (§6):
       - `SNET`: `max(natural_start, on_or_after(cdate))`
       - `MSO`: fixed `on_or_after(cdate)`; warns `constraint_conflict` when
         incoming logic requires a later start
       - `MFO`: fixed finish `on_or_before(cdate)` converted to a start
         (respecting the activity duration); warns `constraint_conflict` when
         incoming logic requires a later start
       - `FNET`: if `finish_for_start(natural_start, dur) < on_or_after(cdate)`
         the activity is moved later so it finishes on the constraint date
       - `SNLT`, `FNLT`: no forward effect (applied in the backward pass)
       - `ALAP`: starts as soon as possible in the forward pass, then is moved
         later by the ALAP pass (§5, §6)
     - `early_finish = cal.finish_for_start(early_start, dur)`
       (both equal to `early_start` for a zero-duration milestone).

4. Results store `early_start`, `early_finish`, `scheduled_start`,
   `scheduled_finish`, `remaining_duration`, `calendar_id`, `status`,
   `natural_start` and `duration_days`.

Early project dates are the minimum `early_start` and maximum `early_finish`
over all activities.

---

## 5. Backward pass and project finish

### Project finish

- With no `must_finish_date`, `project_finish = early_project_finish`.
- With a `must_finish_date` normalised to a working day on the default
  calendar, the deadline is used only when it is **earlier** than the early
  finish. A later contractual deadline never inflates total float across the
  programme.

`result.project_finish` is therefore the governing finish: the early finish
normally, or the contractual deadline when the forecast misses it. A missed
deadline produces negative float rather than moving the early dates.

### Late dates

Process activities in reverse topological order.

- **Completed** activities: `late_start = early_start`,
  `late_finish = early_finish` (float is later reported as 0 and they are not
  critical).
- **Other activities**:
  - `late_finish` is the earliest of the predecessor-side bounds of all
    outgoing links; an activity with no successors gets
    `cal.on_or_before(project_finish)`.
  - `late_start = cal.start_for_finish(late_finish, duration)`.

Predecessor-side bounds for a link to successor `S` (with `lag` counted on
`lag_cal`, and `pred_cal` the predecessor's calendar):

| Type | Bound |
| --- | --- |
| `FS` | `pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_before(S.late_start), -(lag + 1)))` |
| `SS` | `bound_start = pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_before(S.late_start), -lag))`; late finish = `pred_cal.finish_for_start(bound_start, pred_dur)` |
| `FF` | `pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_before(S.late_finish), -lag))` |
| `SF` | `bound_start = pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_before(S.late_finish), -lag))`; late finish = `pred_cal.finish_for_start(bound_start, pred_dur)` |

For not-started activities with a dated constraint, late dates are tightened
after the logic bound:

| Constraint | Backward effect |
| --- | --- |
| `FNLT` | If `on_or_before(cdate) < late_finish`, set `late_finish` to the constraint date and recompute `late_start` |
| `SNLT` | If `on_or_before(cdate) < late_start`, set `late_start` to the constraint date and recompute `late_finish` |
| `MSO` | If `on_or_after(cdate) < late_start`, pull `late_start` back to the constraint date (and `late_finish` accordingly) |
| `MFO` | If `on_or_before(cdate) < late_finish`, pull `late_finish` back to the constraint date and recompute `late_start` |

`SNET` and `FNET` already pushed the early dates forward, so they need no
backward adjustment; the reduced gap between early and late dates shows up as
reduced float (and negative float if the push exceeds the deadline).

---

## 6. Constraint semantics (summary)

| Type | Forward pass | Backward pass | Notes |
| --- | --- | --- | --- |
| `SNET` | Start ≥ constraint date | — | Used by Gantt drag-move and levelling |
| `SNLT` | — | Late start ≤ constraint date | Reduces float; never moves early dates |
| `FNET` | Finish ≥ constraint date (moves start if needed) | — | Suppresses driving logic when it moves the activity |
| `FNLT` | — | Late finish ≤ constraint date | Reduces float; creates negative float on breach |
| `MSO` | Start fixed on constraint date | Late start ≤ constraint date | `constraint_conflict` warning if incoming logic is later |
| `MFO` | Finish fixed on constraint date (start derived) | Late finish ≤ constraint date | `constraint_conflict` warning if incoming logic needs a later start |
| `ALAP` | ASAP, then moved later within free float/late finish | Standard | See below |

### ALAP — as late as possible

After the backward pass, a dedicated pass walks activities in **reverse
topological order** (so ALAP successors are positioned before their ALAP
predecessors) and processes not-started activities whose constraint is `ALAP`:

1. Compute a finish bound from the **current early dates** of each successor
   (not late dates), using the same inverse-lag formulas as free float:
   - `FS`: latest finish = `pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_after(S.early_start), -(lag + 1)))`
   - `SS`: `bound_start = pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_after(S.early_start), -lag))`, finish bound = `finish_for_start(bound_start, dur)`
   - `FF`: `pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_after(S.early_finish), -lag))`
   - `SF`: `bound_start = pred_cal.on_or_before(lag_cal.add_workdays(succ_cal.on_or_after(S.early_finish), -lag))`, finish bound = `finish_for_start(bound_start, dur)`
   - No successors: `pred_cal.on_or_before(project_finish)`.
2. `latest = min(successor bound, late_finish)`. If `latest` is later than the
   current `early_finish`, move early/scheduled dates to finish on `latest`.
3. The move is only kept when the resulting start is not earlier than the
   current early start.

Because successor **early** dates are used, an ALAP activity consumes only its
own free float and never delays downstream work. An unconstrained ALAP
activity with no successors lands on the project finish. An ALAP activity with
logic in effect stops at the point where it would start driving its successor.

---

## 7. Float, criticality and driving logic

Computed in topological order after the backward and ALAP passes.

### Total float

- Completed: `total_float = 0`, not critical, not near-critical.
- Otherwise `total_float = cal.diff_workdays(early_finish, late_finish)` on the
  activity's own calendar. Negative when late dates fall before early dates.

### Free float

- Completed: `0`.
- No successors: `total_float`.
- With successors: for each outgoing link, compute the latest finish that
  would not delay the **successor's early dates** (same inverse formulas as
  ALAP), then `slack = cal.diff_workdays(early_finish, limit_finish)`.
  `free_float = min(slacks)`, capped at `total_float` when it would exceed it.

### Criticality

- `is_critical = total_float <= critical_float_threshold` (default `0`), so
  zero-float and negative-float activities are both critical.
- `is_near_critical = not critical and total_float <= threshold + near_critical_days`
  (default band of 5 working days).
- `critical_count` and `near_critical_count` exclude completed activities.
- Every activity with `total_float < 0` increments `negative_float_count` and
  emits a `negative_float` warning with `severity: "error"` and `float_days`.

### Driving relationships

A link is driving when it actually determines its successor's start:

- Relationships are candidates only if the successor is not completed.
- For not-started successors, constraints that override logic suppress driving
  for that activity:
  - `MSO` or `MFO` always,
  - `SNET` when the normalised constraint date is later than `natural_start`,
  - `FNET` when the normalised constraint date is later than the natural
    finish,
  - `ALAP` when the activity was moved later than `natural_start`.
- When driving is allowed, every incoming link whose requirement equals
  `natural_start` is marked driving. If several links tie for the latest
  requirement, all of them are driving — matching the forward pass, where any
  one of them slipping would move the successor.
- In-progress successors use the same comparison against `natural_start`
  (the logic requirement from predecessor early dates); their actual start
  does not disable driving flags.

`result.relationships[id]["is_driving"]` is persisted to
`plan_relationships.is_driving` on every recalculation.

---

## 8. Warnings

`result.warnings` is a list of dicts:

```json
{
  "type": "negative_float",
  "message": "A1040 has 2 working day(s) of negative float",
  "severity": "error",
  "activity_id": "…",
  "activity_code": "A1040",
  "activity_name": "Roof waterproofing",
  "float_days": -2
}
```

Activity-scoped warnings include `activity_id`, `activity_code` and
`activity_name`; programme-scoped warnings omit them.

| Type | Severity | When |
| --- | --- | --- |
| `missing_actuals` | warning | Completed activity missing actual start or finish; in-progress activity missing actual start |
| `out_of_sequence` | warning | Completed or in-progress activity whose `actual_start` is earlier than the latest predecessor logic requirement |
| `constraint_conflict` | warning | `MSO`/`MFO` fixed earlier than incoming logic allows |
| `negative_float` | error | One per activity with total float < 0 |
| `open_start` | warning | Not-completed activity with no predecessors, emitted only when the programme has at least one relationship |
| `open_finish` | warning | Not-completed activity with no successors, under the same condition |
| `must_finish_exceeded` | error | Forecast early finish is later than `must_finish_date` |

Warnings are stored on each `plan_schedule_runs` row and surfaced in the
Planning Dashboard, Critical Path and Gantt warning banners.

---

## 9. Result shape

`ScheduleResult`:

| Field | Description |
| --- | --- |
| `activities` | Dict keyed by activity id. Each entry: `early_start`, `early_finish`, `late_start`, `late_finish`, `scheduled_start`, `scheduled_finish`, `remaining_duration`, `calendar_id`, `status`, `natural_start`, `duration_days`, `total_float`, `free_float`, `is_critical`, `is_near_critical` |
| `relationships` | Dict keyed by relationship id: `{"id", "is_driving"}` |
| `project_start`, `project_finish` | Early project start and governing finish (see §5) |
| `warnings` | Warning dicts (§8) |
| `topo_order` | Deterministic topological order of activity ids |
| `critical_count`, `near_critical_count`, `negative_float_count` | Programme summaries |

Dates are Python `date` objects in the engine; the API serialises them as ISO
`YYYY-MM-DD`.

---

## 10. Persistence and recalculation

`backend/app/services/planning/core.py::schedule_project(db, company_id, project_id, trigger, user_id, create_run=True)`:

1. Ensures project planning settings exist (`ensure_setup` — lazy creation of
   the default calendar/settings if a project is opened before setup).
2. Loads calendars (with exceptions), activities (ordered by `sort_order`,
   `code`) and relationships into engine inputs.
3. Runs `run_cpm` with the project's schedule start, data date, must-finish
   date, critical threshold and near-critical days.
4. Writes per-activity `early_start`, `early_finish`, `late_start`,
   `late_finish`, `total_float`, `free_float`, `is_critical`,
   `is_near_critical` and `remaining_duration`, and per-relationship
   `is_driving`.
5. Increments `plan_project_settings.schedule_revision`, sets
   `last_scheduled_at`, and — when `create_run` is true — inserts a
   `plan_schedule_runs` row with trigger, revision, counts, project dates,
   warning count and JSON, elapsed `duration_ms` and `created_by`.

`SchedulingError` aborts the caller's transaction; the API returns `400`.

### Triggers

| Trigger | Raised by |
| --- | --- |
| `manual` | `POST /api/planning/projects/{id}/schedule` |
| `calendar_created`, `calendar_updated`, `calendar_deleted` | Calendar CRUD |
| `settings_updated` | Project planning settings update |
| `activity_created`, `activities_bulk_updated`, `activity_updated`, `activity_deleted` | Activity CRUD and bulk edits |
| `relationship_created`, `relationship_updated`, `relationship_deleted` | Relationship CRUD |
| `progress_approved` | Progress update approval |
| `levelling_applied` | Levelling apply (writes `SNET` constraints) |
| `scenario_promoted` | Scenario promotion |
| `import_xer`, `import_mspdi` | Schedule imports |
| `baseline` | Baseline creation — recalculates before snapshotting with `create_run=False`, so the revision increments but no run row is written |

Each audit-logged mutation records the triggering action
(`planning.activity_updated`, `planning.relationship_created`, and so on) in
the same transaction as the recalculation when the router commits.

### Determinism

- Activities are loaded in `(sort_order, code)` order and that order breaks
  ties in Kahn's ready list.
- Calendars and exceptions are plain data; no wall-clock time enters date
  calculations.
- Floating-point work is limited to `percent_complete` fallback for remaining
  duration; all scheduling arithmetic is integer working-day counting.

The same database state therefore always yields the same schedule, warnings,
counts and driving flags.

---

## 11. Related calculations

These build on `run_cpm` rather than duplicating scheduling logic:

- **Levelling preview** (`services/planning/controls.py::levelling_preview`):
  runs the engine on an in-memory overlay, finds daily overallocations per
  resource, and iteratively shifts the lowest-priority not-started contributor
  one working day later via an overlay `SNET` constraint until no overload
  remains or the iteration cap is reached. It never writes to the database.
  Apply writes those `SNET` constraints to the live rows and recalculates.
- **Time impact analysis** (`services/planning/analysis.py`): builds an
  overlay that inserts delay days into linked activities (duration for
  not-started tasks, remaining duration for in-progress tasks, an `SNET` shift
  for milestones), runs the engine against base and impacted states, and
  diffs finish dates, critical counts and activity dates. The result is stored
  on the delay event and is explicitly an analytical calculation.
- **Scenario run**: applies activity duration/start-shift and relationship lag
  deltas to an in-memory copy of the live or baseline programme, calls the
  engine, and stores the forecast, slip, critical changes, warnings and
  per-activity rows on the scenario without touching live data. Promotion
  writes the deltas to live rows and recalculates.
- **EVM / cost loading**: uses calendar working days to spread planned cost
  evenly across an activity's scheduled working days for PV and the S-curve.

---

## 12. Tests

The engine has dedicated tests in `tests/test_planning_engine.py` (23 tests):

- calendar working-day arithmetic and exceptions,
- FS/SS/FF/SF logic, lags (positive and negative), milestones,
- per-activity calendars,
- constraints: `SNET`, must-finish negative float, `MSO`/`MFO`/`ALAP`,
  `FNET` pushing finish and overriding incoming driving logic, `SNLT`/`FNLT`
  reducing float and producing negative-float warnings,
- ALAP consuming free float without moving successors,
- float, critical/near-critical classification, driving links,
- cycle detection and input validation,
- retained logic and out-of-sequence warnings.

Fifty-one additional tests cover the planning API and commercial controls
(calendar CRUD, WBS, activity codes, activity/relationship lifecycle, role
permissions, tenant isolation, baseline immutability and comparison, progress
workflow, lookahead, resources/histogram/levelling, cost loading/EVM/cash
flow/snapshots, delay/TIA, scenarios, reports in CSV/XLSX/PDF, XER and MSPDI
round-trips). See [PLANNING.md](PLANNING.md#tests-and-qa).

Run everything with:

```bash
.venv/bin/python -m pytest -q
```

---

## 13. Limits

- **Day granularity.** No hours, shifts, overtime or multiple shifts per day.
- **No resource-dependent logic.** Resources never drive dates; levelling is a
  post-processing heuristic.
- **Lag calendars are mapped, not day-by-day intersected.** A lag is counted on
  the lag calendar and the resulting date is normalised onto the successor's
  calendar.
- **Retained logic only.** There is no progressed-schedule "actual dates
  override" mode beyond the status handling described in §4.
- **Single project at a time.** Cross-project links and portfolio levelling are
  not supported.
- **Constraint conflict reporting is limited** to `MSO`/`MFO` earlier than
  incoming logic; other constraint interactions surface through negative float
  and the resulting dates.
- **Completed activities report zero float and are never critical**, matching
  the engine's role as a forecast for remaining work.
