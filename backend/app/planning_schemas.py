from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class PlanStrict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- #
# Calendars & settings
# --------------------------------------------------------------------------- #
class CalendarExceptionIn(PlanStrict):
    exception_date: date
    name: str = Field(default="", max_length=160)
    is_working: bool = False
    hours: Optional[float] = Field(default=None, ge=0, le=24)


class CalendarIn(PlanStrict):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    workweek: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    hours_per_day: float = Field(default=8.0, gt=0, le=24)
    is_default: bool = False
    exceptions: List[CalendarExceptionIn] = Field(default_factory=list)


class CalendarUpdate(PlanStrict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    workweek: Optional[List[int]] = None
    hours_per_day: Optional[float] = Field(default=None, gt=0, le=24)
    is_default: Optional[bool] = None
    exceptions: Optional[List[CalendarExceptionIn]] = None


class ProjectSettingsUpdate(PlanStrict):
    schedule_start: Optional[date] = None
    data_date: Optional[date] = None
    must_finish_date: Optional[date] = None
    default_calendar_id: Optional[str] = None
    critical_float_threshold: Optional[int] = Field(default=None, ge=0, le=365)
    near_critical_days: Optional[int] = Field(default=None, ge=0, le=365)


# --------------------------------------------------------------------------- #
# WBS & activity codes
# --------------------------------------------------------------------------- #
class WbsIn(PlanStrict):
    parent_id: Optional[str] = None
    code: str = Field(default="", max_length=40)
    name: str = Field(min_length=1, max_length=220)
    description: str = Field(default="", max_length=2000)
    sort_order: Optional[int] = Field(default=None, ge=0)


class WbsUpdate(PlanStrict):
    parent_id: Optional[str] = None
    code: Optional[str] = Field(default=None, min_length=1, max_length=40)
    name: Optional[str] = Field(default=None, min_length=1, max_length=220)
    description: Optional[str] = Field(default=None, max_length=2000)
    sort_order: Optional[int] = Field(default=None, ge=0)


class CodeTypeIn(PlanStrict):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class CodeTypeUpdate(PlanStrict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=1000)


class CodeValueIn(PlanStrict):
    value: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    color: str = Field(default="", max_length=20)
    sort_order: int = Field(default=0, ge=0)


class CodeValueUpdate(PlanStrict):
    value: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=400)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: Optional[int] = Field(default=None, ge=0)


# --------------------------------------------------------------------------- #
# Activities
# --------------------------------------------------------------------------- #
ConstraintType = Literal["SNET", "SNLT", "FNET", "FNLT", "MSO", "MFO", "ALAP"]


class ActivityIn(PlanStrict):
    wbs_id: Optional[str] = None
    calendar_id: Optional[str] = None
    code: str = Field(default="", max_length=40)
    name: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=5000)
    activity_type: Literal["task", "milestone"] = "task"
    duration_days: int = Field(default=1, ge=0, le=10000)
    constraint_type: Optional[ConstraintType] = None
    constraint_date: Optional[date] = None
    priority: int = Field(default=10, ge=0, le=1000)
    budgeted_cost: float = Field(default=0, ge=0)
    sort_order: Optional[int] = None
    code_value_ids: List[str] = Field(default_factory=list)


class ActivityUpdate(PlanStrict):
    wbs_id: Optional[str] = None
    calendar_id: Optional[str] = None
    code: Optional[str] = Field(default=None, min_length=1, max_length=40)
    name: Optional[str] = Field(default=None, min_length=1, max_length=240)
    description: Optional[str] = Field(default=None, max_length=5000)
    activity_type: Optional[Literal["task", "milestone"]] = None
    duration_days: Optional[int] = Field(default=None, ge=0, le=10000)
    constraint_type: Optional[ConstraintType] = None
    constraint_date: Optional[date] = None
    priority: Optional[int] = Field(default=None, ge=0, le=1000)
    status: Optional[Literal["not_started", "in_progress", "completed"]] = None
    percent_complete: Optional[float] = Field(default=None, ge=0, le=100)
    actual_start: Optional[date] = None
    actual_finish: Optional[date] = None
    remaining_duration: Optional[int] = Field(default=None, ge=0)
    budgeted_cost: Optional[float] = Field(default=None, ge=0)
    sort_order: Optional[int] = None
    code_value_ids: Optional[List[str]] = None


class BulkActivityUpdate(PlanStrict):
    activity_ids: List[str] = Field(min_length=1)
    wbs_id: Optional[str] = None
    calendar_id: Optional[str] = None
    duration_days: Optional[int] = Field(default=None, ge=0, le=10000)
    priority: Optional[int] = Field(default=None, ge=0, le=1000)
    constraint_type: Optional[ConstraintType] = None
    constraint_date: Optional[date] = None


class RelationshipIn(PlanStrict):
    predecessor_id: str
    successor_id: str
    rel_type: Literal["FS", "SS", "FF", "SF"] = "FS"
    lag_days: int = Field(default=0, ge=-3650, le=3650)
    lag_calendar_id: Optional[str] = None


class RelationshipUpdate(PlanStrict):
    rel_type: Optional[Literal["FS", "SS", "FF", "SF"]] = None
    lag_days: Optional[int] = Field(default=None, ge=-3650, le=3650)
    lag_calendar_id: Optional[str] = None


# --------------------------------------------------------------------------- #
# Baselines
# --------------------------------------------------------------------------- #
class BaselineIn(PlanStrict):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)


class BaselineUpdate(PlanStrict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)


# --------------------------------------------------------------------------- #
# Progress
# --------------------------------------------------------------------------- #
class ProgressEntryIn(PlanStrict):
    activity_id: str
    percent_complete: float = Field(default=0, ge=0, le=100)
    actual_start: Optional[date] = None
    actual_finish: Optional[date] = None
    remaining_duration: Optional[int] = Field(default=None, ge=0, le=10000)
    notes: str = Field(default="", max_length=1000)


class ProgressUpdateIn(PlanStrict):
    period_type: Literal["daily", "weekly", "monthly"] = "weekly"
    period_date: date
    title: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=5000)
    entries: List[ProgressEntryIn] = Field(default_factory=list)


class ProgressUpdatePatch(PlanStrict):
    period_type: Optional[Literal["daily", "weekly", "monthly"]] = None
    period_date: Optional[date] = None
    title: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=5000)
    entries: Optional[List[ProgressEntryIn]] = None


class ReviewIn(PlanStrict):
    comment: str = Field(default="", max_length=2000)


# --------------------------------------------------------------------------- #
# Resources
# --------------------------------------------------------------------------- #
class ResourceIn(PlanStrict):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    resource_type: Literal["labour", "equipment", "material"] = "labour"
    unit: str = Field(default="hours", max_length=24)
    standard_rate: float = Field(default=0, ge=0)
    max_units_per_day: float = Field(default=8.0, gt=0, le=100000)
    calendar_id: Optional[str] = None
    notes: str = Field(default="", max_length=2000)
    is_active: bool = True


class ResourceUpdate(PlanStrict):
    code: Optional[str] = Field(default=None, min_length=1, max_length=40)
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    resource_type: Optional[Literal["labour", "equipment", "material"]] = None
    unit: Optional[str] = Field(default=None, max_length=24)
    standard_rate: Optional[float] = Field(default=None, ge=0)
    max_units_per_day: Optional[float] = Field(default=None, gt=0, le=100000)
    calendar_id: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    is_active: Optional[bool] = None


class AssignmentIn(PlanStrict):
    activity_id: str
    resource_id: str
    units_per_day: float = Field(default=1.0, gt=0, le=100000)
    notes: str = Field(default="", max_length=1000)


class AssignmentUpdate(PlanStrict):
    units_per_day: Optional[float] = Field(default=None, gt=0, le=100000)
    notes: Optional[str] = Field(default=None, max_length=1000)


# --------------------------------------------------------------------------- #
# Cost / EVM
# --------------------------------------------------------------------------- #
class CostAllocationIn(PlanStrict):
    activity_id: str
    budget_item_id: Optional[str] = None
    cost_type: Literal["labour", "material", "equipment", "subcontract", "other"] = "other"
    description: str = Field(default="", max_length=300)
    amount: float = Field(ge=0)


class CostAllocationUpdate(PlanStrict):
    budget_item_id: Optional[str] = None
    cost_type: Optional[Literal["labour", "material", "equipment", "subcontract", "other"]] = None
    description: Optional[str] = Field(default=None, max_length=300)
    amount: Optional[float] = Field(default=None, ge=0)


class EvmSnapshotIn(PlanStrict):
    as_of: Optional[date] = None
    notes: str = Field(default="", max_length=2000)


# --------------------------------------------------------------------------- #
# Delay analysis
# --------------------------------------------------------------------------- #
class DelayLinkIn(PlanStrict):
    activity_id: str
    delay_days: int = Field(default=0, ge=0, le=3650)
    notes: str = Field(default="", max_length=300)


class DelayEventIn(PlanStrict):
    ref_number: str = Field(default="", max_length=40)
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=5000)
    event_date: date
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    event_type: Literal[
        "employer", "contractor", "neutral", "force_majeure", "weather", "design", "other"
    ] = "other"
    responsible_party: Literal["employer", "contractor", "neutral", "third_party"] = "neutral"
    status: Literal["identified", "notified", "assessed", "agreed", "rejected", "closed"] = "identified"
    days_claimed: int = Field(default=0, ge=0)
    eot_requested: int = Field(default=0, ge=0)
    eot_granted: int = Field(default=0, ge=0)
    eot_status: Literal["none", "requested", "granted", "rejected"] = "none"
    cost_impact: float = Field(default=0, ge=0)
    links: List[DelayLinkIn] = Field(default_factory=list)


class DelayEventUpdate(PlanStrict):
    ref_number: Optional[str] = Field(default=None, max_length=40)
    title: Optional[str] = Field(default=None, min_length=1, max_length=240)
    description: Optional[str] = Field(default=None, max_length=5000)
    event_date: Optional[date] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    event_type: Optional[
        Literal["employer", "contractor", "neutral", "force_majeure", "weather", "design", "other"]
    ] = None
    responsible_party: Optional[Literal["employer", "contractor", "neutral", "third_party"]] = None
    status: Optional[
        Literal["identified", "notified", "assessed", "agreed", "rejected", "closed"]
    ] = None
    days_claimed: Optional[int] = Field(default=None, ge=0)
    eot_requested: Optional[int] = Field(default=None, ge=0)
    eot_granted: Optional[int] = Field(default=None, ge=0)
    eot_status: Optional[Literal["none", "requested", "granted", "rejected"]] = None
    cost_impact: Optional[float] = Field(default=None, ge=0)
    links: Optional[List[DelayLinkIn]] = None


# --------------------------------------------------------------------------- #
# Scenarios
# --------------------------------------------------------------------------- #
class ScenarioIn(PlanStrict):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=3000)
    scenario_type: Literal["what_if", "recovery"] = "what_if"
    base_type: Literal["current", "baseline"] = "current"
    base_baseline_id: Optional[str] = None
    adjustments: List[Dict[str, Any]] = Field(default_factory=list)


class ScenarioUpdate(PlanStrict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=3000)
    scenario_type: Optional[Literal["what_if", "recovery"]] = None
    base_type: Optional[Literal["current", "baseline"]] = None
    base_baseline_id: Optional[str] = None
    adjustments: Optional[List[Dict[str, Any]]] = None
