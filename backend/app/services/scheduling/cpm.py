from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from .calendars import CalendarSpec, SchedulingError, calendar_from_model, standard_calendar

REL_TYPES = ("FS", "SS", "FF", "SF")
CONSTRAINT_TYPES = ("SNET", "SNLT", "FNET", "FNLT", "MSO", "MFO", "ALAP")


@dataclass
class ActivityInput:
    id: str
    duration_days: int = 1
    calendar_id: Optional[str] = None
    activity_type: str = "task"
    status: str = "not_started"
    constraint_type: Optional[str] = None
    constraint_date: Optional[date] = None
    percent_complete: float = 0.0
    actual_start: Optional[date] = None
    actual_finish: Optional[date] = None
    remaining_duration: Optional[int] = None
    code: str = ""
    name: str = ""


@dataclass
class RelationshipInput:
    id: str
    predecessor_id: str
    successor_id: str
    rel_type: str = "FS"
    lag_days: int = 0
    lag_calendar_id: Optional[str] = None


@dataclass
class ScheduleOptions:
    schedule_start: date
    data_date: Optional[date] = None
    must_finish_date: Optional[date] = None
    critical_float_threshold: int = 0
    near_critical_days: int = 5


@dataclass
class ScheduleResult:
    activities: Dict[str, dict] = field(default_factory=dict)
    relationships: Dict[str, dict] = field(default_factory=dict)
    project_start: Optional[date] = None
    project_finish: Optional[date] = None
    warnings: List[dict] = field(default_factory=list)
    topo_order: List[str] = field(default_factory=list)
    critical_count: int = 0
    near_critical_count: int = 0
    negative_float_count: int = 0


def _max_date(a: Optional[date], b: Optional[date]) -> Optional[date]:
    if a is None:
        return b
    if b is None:
        return a
    return a if a >= b else b


def _min_date(a: Optional[date], b: Optional[date]) -> Optional[date]:
    if a is None:
        return b
    if b is None:
        return a
    return a if a <= b else b


def _add_warning(
    warnings: List[dict], kind: str, message: str, activity: Optional[ActivityInput] = None, **extra
) -> None:
    item = {"type": kind, "message": message, "severity": extra.pop("severity", "warning")}
    if activity is not None:
        item["activity_id"] = activity.id
        item["activity_code"] = activity.code
        item["activity_name"] = activity.name
    item.update(extra)
    warnings.append(item)


def run_cpm(
    activities: List[ActivityInput],
    relationships: List[RelationshipInput],
    calendars: Dict[str, CalendarSpec],
    options: ScheduleOptions,
    default_calendar_id: Optional[str] = None,
) -> ScheduleResult:
    """Run a P6-style critical path calculation on a whole-working-day model.

    Dates are inclusive working-day dates. A milestone (duration 0) starts and
    finishes on the same working day. Lags are in working days on the
    relationship's lag calendar (falling back to the predecessor's calendar).
    """
    default_cal = (
        calendars.get(default_calendar_id or "") or next(iter(calendars.values()), None) or standard_calendar()
    )
    if not calendars:
        calendars = {default_cal.id: default_cal}

    def cal_for(activity_calendar_id: Optional[str]) -> CalendarSpec:
        return calendars.get(activity_calendar_id or "") or default_cal

    activity_map: Dict[str, ActivityInput] = {}
    for act in activities:
        if act.id in activity_map:
            raise SchedulingError(f"Duplicate activity id {act.id}")
        if act.activity_type == "milestone":
            act.duration_days = 0
        if act.duration_days < 0:
            raise SchedulingError(
                f"Activity {act.code or act.id} has a negative duration ({act.duration_days} days)"
            )
        if act.constraint_type and act.constraint_type not in CONSTRAINT_TYPES:
            raise SchedulingError(f"Unsupported constraint type '{act.constraint_type}'")
        if act.constraint_type and act.constraint_type != "ALAP" and act.constraint_date is None:
            raise SchedulingError(
                f"Activity {act.code or act.id} has constraint {act.constraint_type} without a date"
            )
        activity_map[act.id] = act

    preds: Dict[str, List[RelationshipInput]] = {aid: [] for aid in activity_map}
    succs: Dict[str, List[RelationshipInput]] = {aid: [] for aid in activity_map}
    rel_map: Dict[str, RelationshipInput] = {}
    seen_pairs: Set[Tuple[str, str]] = set()
    for rel in relationships:
        if rel.predecessor_id not in activity_map or rel.successor_id not in activity_map:
            raise SchedulingError("Relationship references an activity that does not exist")
        if rel.predecessor_id == rel.successor_id:
            act = activity_map[rel.predecessor_id]
            raise SchedulingError(
                f"Activity {act.code or act.id} cannot be its own predecessor"
            )
        if rel.rel_type not in REL_TYPES:
            raise SchedulingError(f"Unsupported relationship type '{rel.rel_type}'")
        pair = (rel.predecessor_id, rel.successor_id)
        if pair in seen_pairs:
            act = activity_map[rel.successor_id]
            raise SchedulingError(
                f"Duplicate relationship into {act.code or act.id} from the same predecessor"
            )
        seen_pairs.add(pair)
        rel_map[rel.id] = rel
        preds[rel.successor_id].append(rel)
        succs[rel.predecessor_id].append(rel)

    # Kahn topological sort with deterministic ordering (insertion order fallback).
    order_index = {act.id: idx for idx, act in enumerate(activities)}
    indegree = {aid: len(preds[aid]) for aid in activity_map}
    ready = sorted([aid for aid, deg in indegree.items() if deg == 0], key=lambda a: order_index[a])
    topo: List[str] = []
    while ready:
        current = ready.pop(0)
        topo.append(current)
        new_ready = []
        for rel in succs[current]:
            indegree[rel.successor_id] -= 1
            if indegree[rel.successor_id] == 0:
                new_ready.append(rel.successor_id)
        if new_ready:
            ready.extend(new_ready)
            ready.sort(key=lambda a: order_index[a])
    if len(topo) != len(activity_map):
        cycle_ids = [aid for aid, deg in indegree.items() if deg > 0]
        labels = ", ".join(
            (activity_map[aid].code or activity_map[aid].name or aid)[:24] for aid in cycle_ids[:6]
        )
        raise SchedulingError(
            f"Circular logic detected — the schedule cannot be calculated. Involved activities: {labels}"
        )

    warnings: List[dict] = []
    boundary = default_cal.on_or_after(options.schedule_start)
    data_date = default_cal.on_or_after(options.data_date) if options.data_date else None
    if data_date and data_date > boundary:
        boundary = data_date

    results: Dict[str, dict] = {}
    driving_candidates: Dict[str, List[Tuple[str, date]]] = {aid: [] for aid in activity_map}
    logic_requirement: Dict[str, Optional[date]] = {}

    def relationship_requirement(
        rel: RelationshipInput, pred: dict, succ: ActivityInput
    ) -> date:
        lag_cal = calendars.get(rel.lag_calendar_id or "") or cal_for(pred["calendar_id"])
        succ_cal = cal_for(succ.calendar_id)
        dur = succ.duration_days
        if rel.rel_type == "FS":
            base = lag_cal.next_working(pred["early_finish"])
            req = lag_cal.add_workdays(base, rel.lag_days)
            return succ_cal.on_or_after(req)
        if rel.rel_type == "SS":
            base = lag_cal.on_or_after(pred["early_start"])
            req = lag_cal.add_workdays(base, rel.lag_days)
            return succ_cal.on_or_after(req)
        if rel.rel_type == "FF":
            base = lag_cal.on_or_after(pred["early_finish"])
            target_finish = lag_cal.add_workdays(base, rel.lag_days)
            target = succ_cal.on_or_after(target_finish)
            return succ_cal.start_for_finish(target, dur)
        # SF
        base = lag_cal.on_or_after(pred["early_start"])
        target_finish = lag_cal.add_workdays(base, rel.lag_days)
        target = succ_cal.on_or_after(target_finish)
        return succ_cal.start_for_finish(target, dur)

    # ------------------------------------------------------------------ #
    # Forward pass
    # ------------------------------------------------------------------ #
    for aid in topo:
        act = activity_map[aid]
        cal = cal_for(act.calendar_id)
        candidates: List[Tuple[str, date]] = []
        for rel in preds[aid]:
            pred = results[rel.predecessor_id]
            req = relationship_requirement(rel, pred, act)
            candidates.append((rel.id, req))
        driving_candidates[aid] = candidates
        max_req: Optional[date] = None
        for _rel_id, req in candidates:
            max_req = _max_date(max_req, req)
        natural_start = _max_date(cal.on_or_after(options.schedule_start), max_req) or cal.on_or_after(
            options.schedule_start
        )
        logic_requirement[aid] = max_req
        status = act.status or "not_started"

        if status == "completed":
            es = act.actual_start or natural_start
            ef = act.actual_finish or es
            if act.actual_start is None or act.actual_finish is None:
                _add_warning(
                    warnings,
                    "missing_actuals",
                    f"{act.code or act.name} is marked completed but is missing actual start or finish dates",
                    act,
                )
            if arguments_out_of_sequence(max_req, act):
                _add_warning(
                    warnings,
                    "out_of_sequence",
                    f"{act.code or act.name} started before its predecessor logic allowed",
                    act,
                )
            remaining = 0
            scheduled_start = es
            scheduled_finish = ef
        elif status == "in_progress":
            es = act.actual_start or natural_start
            if act.actual_start is None:
                _add_warning(
                    warnings,
                    "missing_actuals",
                    f"{act.code or act.name} is in progress but has no actual start date",
                    act,
                )
            if arguments_out_of_sequence(max_req, act):
                _add_warning(
                    warnings,
                    "out_of_sequence",
                    f"{act.code or act.name} started before its predecessor logic allowed",
                    act,
                )
            if act.remaining_duration is not None:
                remaining = max(0, int(act.remaining_duration))
            else:
                remaining = max(
                    0,
                    int(round(act.duration_days * (1.0 - float(act.percent_complete or 0) / 100.0))),
                )
            remaining_boundary = max(cal.on_or_after(es), natural_start)
            if data_date:
                remaining_boundary = _max_date(remaining_boundary, data_date) or remaining_boundary
            if remaining <= 0:
                ef = act.actual_finish or cal.on_or_after(remaining_boundary)
            else:
                ef = cal.finish_for_start(remaining_boundary, remaining)
            # Period start for remaining work when data date is beyond logic.
            scheduled_start = remaining_boundary if remaining > 0 else es
            scheduled_finish = ef
        else:
            status = "not_started"
            remaining = act.duration_days
            constraint = act.constraint_type
            cdate = act.constraint_date
            es = natural_start
            if constraint == "SNET" and cdate:
                earliest = cal.on_or_after(cdate)
                es = _max_date(es, earliest) or es
            elif constraint == "MSO" and cdate:
                fixed = cal.on_or_after(cdate)
                if natural_start > fixed:
                    _add_warning(
                        warnings,
                        "constraint_conflict",
                        f"{act.code or act.name} has a Must Start On date earlier than its predecessor logic allows",
                        act,
                    )
                es = fixed
            elif constraint == "MFO" and cdate:
                fixed_finish = cal.on_or_before(cdate)
                fixed_start = cal.start_for_finish(fixed_finish, act.duration_days)
                if natural_start > fixed_start:
                    _add_warning(
                        warnings,
                        "constraint_conflict",
                        f"{act.code or act.name} has a Must Finish On date that conflicts with its predecessor logic",
                        act,
                    )
                es = fixed_start
            elif constraint == "FNET" and cdate:
                # Finish No Earlier Than pushes the activity later so its
                # finish lands on or after the constraint date.
                earliest_finish = cal.on_or_after(cdate)
                natural_finish = cal.finish_for_start(es, act.duration_days)
                if natural_finish < earliest_finish:
                    es = cal.start_for_finish(earliest_finish, act.duration_days)
            ef = cal.finish_for_start(es, act.duration_days)
            scheduled_start = es
            scheduled_finish = ef

        results[aid] = {
            "early_start": es,
            "early_finish": ef,
            "scheduled_start": scheduled_start,
            "scheduled_finish": scheduled_finish,
            "remaining_duration": remaining,
            "calendar_id": cal.id or default_cal.id,
            "status": status,
            "natural_start": natural_start,
            "duration_days": act.duration_days,
        }

    # ------------------------------------------------------------------ #
    # Backward pass
    # ------------------------------------------------------------------ #
    early_project_finish: Optional[date] = None
    early_project_start: Optional[date] = None
    for aid in topo:
        res = results[aid]
        early_project_start = _min_date(early_project_start, res["early_start"])
        early_project_finish = _max_date(early_project_finish, res["early_finish"])

    if options.must_finish_date:
        deadline = default_cal.on_or_before(options.must_finish_date)
        # A must-finish date only constrains the programme when it is earlier than
        # the calculated early finish. A later contractual deadline does not
        # inflate float across the whole programme or erase the critical path.
        if early_project_finish is None or deadline < early_project_finish:
            project_finish = deadline
        else:
            project_finish = early_project_finish
    else:
        project_finish = early_project_finish

    def backward_pred_bound(rel: RelationshipInput, succ: dict, pred_cal: CalendarSpec, pred_dur: int) -> date:
        lag_cal = calendars.get(rel.lag_calendar_id or "") or cal_for(succ.get("calendar_id"))
        succ_cal = calendars.get(succ.get("calendar_id") or "") or default_cal
        lag = rel.lag_days
        if rel.rel_type == "FS":
            bound = lag_cal.add_workdays(succ_cal.on_or_before(succ["late_start"]), -(lag + 1))
            return pred_cal.on_or_before(bound)
        if rel.rel_type == "SS":
            bound_start = lag_cal.add_workdays(succ_cal.on_or_before(succ["late_start"]), -lag)
            bound_start = pred_cal.on_or_before(bound_start)
            return pred_cal.finish_for_start(bound_start, pred_dur)
        if rel.rel_type == "FF":
            bound = lag_cal.add_workdays(succ_cal.on_or_before(succ["late_finish"]), -lag)
            return pred_cal.on_or_before(bound)
        # SF
        bound_start = lag_cal.add_workdays(succ_cal.on_or_before(succ["late_finish"]), -lag)
        bound_start = pred_cal.on_or_before(bound_start)
        return pred_cal.finish_for_start(bound_start, pred_dur)

    for aid in reversed(topo):
        act = activity_map[aid]
        cal = cal_for(act.calendar_id)
        res = results[aid]
        if res["status"] == "completed":
            res["late_start"] = res["early_start"]
            res["late_finish"] = res["early_finish"]
            continue
        if project_finish is None:
            res["late_finish"] = res["early_finish"]
            res["late_start"] = res["early_start"]
            continue
        if succs[aid]:
            lf: Optional[date] = None
            for rel in succs[aid]:
                succ_res = results[rel.successor_id]
                bound = backward_pred_bound(rel, succ_res, cal, res["duration_days"])
                lf = _min_date(lf, bound)
            if lf is None:
                lf = cal.on_or_before(project_finish)
        else:
            lf = cal.on_or_before(project_finish)
        ls = cal.start_for_finish(lf, res["duration_days"])
        constraint = act.constraint_type
        cdate = act.constraint_date
        if res["status"] == "not_started" and cdate:
            if constraint == "FNLT":
                fixed = cal.on_or_before(cdate)
                if fixed < lf:
                    lf = fixed
                    ls = cal.start_for_finish(lf, res["duration_days"])
            elif constraint == "SNLT":
                fixed = cal.on_or_before(cdate)
                if fixed < ls:
                    ls = fixed
                    lf = cal.finish_for_start(ls, res["duration_days"])
            elif constraint == "MSO":
                fixed = cal.on_or_after(cdate)
                if fixed < ls:
                    ls = fixed
                    lf = cal.finish_for_start(ls, res["duration_days"])
            elif constraint == "MFO":
                fixed = cal.on_or_before(cdate)
                if fixed < lf:
                    lf = fixed
                    ls = cal.start_for_finish(lf, res["duration_days"])
        res["late_start"] = ls
        res["late_finish"] = lf

    # ------------------------------------------------------------------ #
    # As Late As Possible (ALAP)
    # ------------------------------------------------------------------ #
    # Move not-started ALAP activities later within their free float. Using
    # successor early dates (rather than late dates) keeps downstream dates
    # stable: the activity consumes its own free float and never delays the
    # work that follows it. Reversed topological order means an ALAP successor
    # has already moved before its ALAP predecessor is evaluated.
    for aid in reversed(topo):
        act = activity_map[aid]
        res = results[aid]
        if res["status"] != "not_started" or act.constraint_type != "ALAP":
            continue
        cal = cal_for(act.calendar_id)
        duration = res["duration_days"]
        bound_finish: Optional[date] = None
        if succs[aid]:
            for rel in succs[aid]:
                succ_act = activity_map[rel.successor_id]
                succ_res = results[rel.successor_id]
                succ_cal = cal_for(succ_act.calendar_id)
                lag_cal = calendars.get(rel.lag_calendar_id or "") or cal
                lag = rel.lag_days
                if rel.rel_type == "FS":
                    bound = lag_cal.add_workdays(
                        succ_cal.on_or_after(succ_res["early_start"]), -(lag + 1)
                    )
                    candidate = cal.on_or_before(bound)
                elif rel.rel_type == "SS":
                    bound_start = lag_cal.add_workdays(
                        succ_cal.on_or_after(succ_res["early_start"]), -lag
                    )
                    bound_start = cal.on_or_before(bound_start)
                    candidate = cal.finish_for_start(bound_start, duration)
                elif rel.rel_type == "FF":
                    bound = lag_cal.add_workdays(
                        succ_cal.on_or_after(succ_res["early_finish"]), -lag
                    )
                    candidate = cal.on_or_before(bound)
                else:  # SF
                    bound_start = lag_cal.add_workdays(
                        succ_cal.on_or_after(succ_res["early_finish"]), -lag
                    )
                    bound_start = cal.on_or_before(bound_start)
                    candidate = cal.finish_for_start(bound_start, duration)
                bound_finish = _min_date(bound_finish, candidate)
        else:
            bound_finish = cal.on_or_before(project_finish) if project_finish else None
        if bound_finish is None:
            continue
        latest = _min_date(bound_finish, res["late_finish"])
        if latest is None or latest <= res["early_finish"]:
            continue
        new_start = cal.start_for_finish(latest, duration)
        if new_start < res["early_start"]:
            continue
        res["early_start"] = new_start
        res["early_finish"] = latest
        res["scheduled_start"] = new_start
        res["scheduled_finish"] = latest

    # ------------------------------------------------------------------ #
    # Float, criticality, driving logic
    # ------------------------------------------------------------------ #
    threshold = int(options.critical_float_threshold or 0)
    near_days = int(options.near_critical_days or 0)
    critical_count = 0
    near_count = 0
    negative_count = 0
    relationship_result: Dict[str, dict] = {
        rid: {"id": rid, "is_driving": False} for rid in rel_map
    }

    for aid in topo:
        act = activity_map[aid]
        cal = cal_for(act.calendar_id)
        res = results[aid]
        if res["status"] == "completed":
            tf = 0
            ff = 0
            is_critical = False
            is_near = False
        else:
            tf = cal.diff_workdays(res["early_finish"], res["late_finish"])
            # Normalise positive float direction in case of rounding differences.
            if res["late_finish"] < res["early_finish"] and tf > 0:
                tf = -tf
            is_critical = tf <= threshold
            is_near = (not is_critical) and tf <= threshold + near_days
            if not succs[aid]:
                ff = tf
            else:
                slack_values: List[int] = []
                for rel in succs[aid]:
                    succ_act = activity_map[rel.successor_id]
                    succ_cal = cal_for(succ_act.calendar_id)
                    succ_res = results[rel.successor_id]
                    lag_cal = calendars.get(rel.lag_calendar_id or "") or cal
                    lag = rel.lag_days
                    dur = res["duration_days"]
                    if rel.rel_type == "FS":
                        bound = lag_cal.add_workdays(succ_cal.on_or_after(succ_res["early_start"]), -(lag + 1))
                        limit_finish = cal.on_or_before(bound)
                    elif rel.rel_type == "SS":
                        bound_start = lag_cal.add_workdays(succ_cal.on_or_after(succ_res["early_start"]), -lag)
                        bound_start = cal.on_or_before(bound_start)
                        limit_finish = cal.finish_for_start(bound_start, dur)
                    elif rel.rel_type == "FF":
                        bound = lag_cal.add_workdays(succ_cal.on_or_after(succ_res["early_finish"]), -lag)
                        limit_finish = cal.on_or_before(bound)
                    else:  # SF
                        bound_start = lag_cal.add_workdays(succ_cal.on_or_after(succ_res["early_finish"]), -lag)
                        bound_start = cal.on_or_before(bound_start)
                        limit_finish = cal.finish_for_start(bound_start, dur)
                    slack_values.append(cal.diff_workdays(res["early_finish"], limit_finish))
                ff = min(slack_values) if slack_values else tf
                if ff > tf:
                    ff = tf
            if tf < 0:
                negative_count += 1
                _add_warning(
                    warnings,
                    "negative_float",
                    f"{act.code or act.name} has {abs(tf)} working day(s) of negative float",
                    act,
                    severity="error",
                    float_days=tf,
                )
        if is_critical:
            critical_count += 1
        if is_near:
            near_count += 1
        res.update(
            {
                "total_float": int(tf),
                "free_float": int(ff),
                "is_critical": bool(is_critical),
                "is_near_critical": bool(is_near),
            }
        )
        # Determine driving logic for this activity's incoming relationships.
        if res["status"] != "completed":
            candidates = driving_candidates[aid]
            natural = res["natural_start"]
            allow_driving = True
            if res["status"] == "not_started":
                if act.constraint_type in ("MSO", "MFO"):
                    allow_driving = False
                elif act.constraint_type == "SNET" and act.constraint_date:
                    if cal.on_or_after(act.constraint_date) > natural:
                        allow_driving = False
                elif act.constraint_type == "FNET" and act.constraint_date:
                    natural_finish = cal.finish_for_start(natural, res["duration_days"])
                    if cal.on_or_after(act.constraint_date) > natural_finish:
                        allow_driving = False
                elif act.constraint_type == "ALAP" and res["early_start"] > natural:
                    allow_driving = False
            if allow_driving and candidates:
                for rel_id, req in candidates:
                    if req == natural:
                        relationship_result[rel_id]["is_driving"] = True

    # ------------------------------------------------------------------ #
    # Open end checks
    # ------------------------------------------------------------------ #
    has_any_logic = bool(rel_map)
    if has_any_logic:
        for aid in topo:
            act = activity_map[aid]
            res = results[aid]
            if res["status"] == "completed":
                continue
            if not preds[aid]:
                _add_warning(
                    warnings,
                    "open_start",
                    f"{act.code or act.name} has no predecessor (open start)",
                    act,
                )
            if not succs[aid]:
                _add_warning(
                    warnings,
                    "open_finish",
                    f"{act.code or act.name} has no successor (open finish)",
                    act,
                )

    if options.must_finish_date and early_project_finish and early_project_finish > options.must_finish_date:
        _add_warning(
            warnings,
            "must_finish_exceeded",
            f"Forecast finish {early_project_finish.isoformat()} exceeds the project must-finish date {options.must_finish_date.isoformat()}",
            severity="error",
        )

    return ScheduleResult(
        activities=results,
        relationships=relationship_result,
        project_start=early_project_start,
        project_finish=project_finish,
        warnings=warnings,
        topo_order=topo,
        critical_count=critical_count,
        near_critical_count=near_count,
        negative_float_count=negative_count,
    )


def arguments_out_of_sequence(max_req: Optional[date], act: ActivityInput) -> bool:
    if max_req is None or act.actual_start is None:
        return False
    return act.actual_start < max_req
