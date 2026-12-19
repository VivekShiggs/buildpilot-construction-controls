from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from backend.app.services.scheduling import (
    ActivityInput,
    CalendarSpec,
    RelationshipInput,
    ScheduleOptions,
    SchedulingError,
    run_cpm,
)

# Import the calendar helpers directly from the engine package.
from backend.app.services.scheduling.calendars import standard_calendar

MON = date(2026, 1, 5)  # Monday
TUE = date(2026, 1, 6)
WED = date(2026, 1, 7)
THU = date(2026, 1, 8)
FRI = date(2026, 1, 9)
SAT = date(2026, 1, 10)
NEXT_MON = date(2026, 1, 12)


# =========================================================================== #
# Calendar maths
# =========================================================================== #
def test_standard_calendar_working_days():
    cal = standard_calendar()
    assert cal.is_working(MON)
    assert not cal.is_working(SAT)
    assert cal.on_or_after(SAT) == NEXT_MON
    assert cal.on_or_before(SAT) == FRI
    assert cal.next_working(FRI) == NEXT_MON
    assert cal.prev_working(NEXT_MON) == FRI


def test_calendar_add_and_diff_workdays():
    cal = standard_calendar()
    assert cal.add_workdays(MON, 0) == MON
    assert cal.add_workdays(MON, 4) == FRI
    assert cal.add_workdays(MON, 5) == NEXT_MON
    assert cal.add_workdays(NEXT_MON, -5) == MON
    assert cal.diff_workdays(MON, FRI) == 4
    assert cal.diff_workdays(MON, NEXT_MON) == 5
    assert cal.diff_workdays(FRI, MON) == -4
    assert cal.diff_workdays(MON, MON) == 0


def test_calendar_finish_for_start_and_start_for_finish():
    cal = standard_calendar()
    # 3-day task starting Monday finishes Wednesday (inclusive).
    assert cal.finish_for_start(MON, 3) == WED
    assert cal.start_for_finish(WED, 3) == MON
    # 5-day task lands Friday, 6-day task lands next Monday.
    assert cal.finish_for_start(MON, 5) == FRI
    assert cal.finish_for_start(MON, 6) == NEXT_MON
    # Milestones are zero duration and start/finish the same working day.
    assert cal.finish_for_start(SAT, 0) == NEXT_MON
    assert cal.start_for_finish(SAT, 0) == NEXT_MON
    assert cal.start_for_finish(FRI, 1) == FRI


def test_calendar_exceptions_holidays_and_extra_working_day():
    cal = CalendarSpec(
        id="c1",
        name="With holiday",
        workweek={0, 1, 2, 3, 4},
        exceptions={WED: False, SAT: True},
    )
    assert not cal.is_working(WED)
    assert cal.is_working(SAT)
    # Monday + 2 working days skips Wednesday => Thursday
    assert cal.add_workdays(MON, 2) == THU
    assert cal.finish_for_start(MON, 3) == THU
    assert cal.diff_workdays(MON, THU) == 2
    # Saturday is a working day now
    assert cal.next_working(FRI) == SAT


def test_six_day_and_seven_day_calendars():
    six = CalendarSpec(id="six", name="Six day", workweek={0, 1, 2, 3, 4, 5})
    assert six.finish_for_start(MON, 6) == SAT
    assert six.next_working(SAT) == NEXT_MON
    seven = CalendarSpec(id="seven", name="Seven day", workweek={0, 1, 2, 3, 4, 5, 6})
    assert seven.finish_for_start(MON, 7) == date(2026, 1, 11)
    assert seven.next_working(date(2026, 1, 11)) == NEXT_MON


def test_calendar_without_working_days_raises():
    cal = CalendarSpec(id="none", name="Closed", workweek=set())
    with pytest.raises(SchedulingError):
        cal.on_or_after(MON)


# =========================================================================== #
# CPM helpers
# =========================================================================== #
def _cal():
    return {"std": CalendarSpec(id="std", name="Standard", workweek={0, 1, 2, 3, 4})}


def _run(activities, relationships, start=MON, **option_kwargs):
    options = ScheduleOptions(schedule_start=start, **option_kwargs)
    return run_cpm(activities, relationships, _cal(), options, "std")


def test_simple_fs_chain_and_critical_path():
    acts = [
        ActivityInput(id="a", duration_days=3, code="A", name="Excavate"),
        ActivityInput(id="b", duration_days=2, code="B", name="Footing"),
        ActivityInput(id="c", duration_days=1, code="C", name="Backfill"),
    ]
    rels = [
        RelationshipInput(id="r1", predecessor_id="a", successor_id="b", rel_type="FS"),
        RelationshipInput(id="r2", predecessor_id="b", successor_id="c", rel_type="FS"),
    ]
    result = _run(acts, rels)
    a, b, c = (result.activities[k] for k in "abc")
    assert a["early_start"] == MON and a["early_finish"] == WED
    assert b["early_start"] == THU and b["early_finish"] == FRI
    assert c["early_start"] == NEXT_MON and c["early_finish"] == NEXT_MON
    assert result.project_start == MON
    assert result.project_finish == NEXT_MON
    # Whole chain is critical with zero float.
    for key in "abc":
        assert result.activities[key]["total_float"] == 0
        assert result.activities[key]["is_critical"] is True
    assert result.relationships["r1"]["is_driving"] is True
    assert result.critical_count == 3


def test_parallel_paths_float_and_driving_logic():
    # A(4) -> C(2); B(2) -> C(2). B has 2 days float.
    acts = [
        ActivityInput(id="a", duration_days=4, code="A"),
        ActivityInput(id="b", duration_days=2, code="B"),
        ActivityInput(id="c", duration_days=2, code="C"),
    ]
    rels = [
        RelationshipInput(id="ra", predecessor_id="a", successor_id="c", rel_type="FS"),
        RelationshipInput(id="rb", predecessor_id="b", successor_id="c", rel_type="FS"),
    ]
    result = _run(acts, rels)
    assert result.activities["a"]["total_float"] == 0
    assert result.activities["b"]["total_float"] == 2
    assert result.activities["b"]["free_float"] == 2
    assert result.activities["b"]["is_critical"] is False
    assert result.relationships["ra"]["is_driving"] is True
    assert result.relationships["rb"]["is_driving"] is False
    assert result.activities["c"]["early_start"] == FRI  # after A finishes Thu


def test_fs_lag_positive_and_negative():
    acts = [
        ActivityInput(id="a", duration_days=2, code="A"),
        ActivityInput(id="b", duration_days=2, code="B"),
    ]
    result = _run(
        acts,
        [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="FS", lag_days=3)],
    )
    # A finishes Tue; nominal FS start is Wed; +3 working days lag => next Mon.
    assert result.activities["a"]["early_finish"] == TUE
    assert result.activities["b"]["early_start"] == NEXT_MON
    assert result.activities["b"]["early_finish"] == date(2026, 1, 13)

    result_neg = _run(
        acts,
        [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="FS", lag_days=-1)],
    )
    # Lead of 1: successor may start on the same day the predecessor finishes.
    assert result_neg.activities["b"]["early_start"] == TUE


def test_ss_ff_sf_relationships():
    # SS with lag 2: successor starts 2 days after predecessor starts.
    acts = [
        ActivityInput(id="a", duration_days=4, code="A"),
        ActivityInput(id="b", duration_days=3, code="B"),
    ]
    ss = _run(acts, [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="SS", lag_days=2)])
    assert ss.activities["b"]["early_start"] == WED
    assert ss.activities["b"]["early_finish"] == FRI

    # FF with lag 1: successor finishes at least 1 day after predecessor finishes.
    ff = _run(acts, [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="FF", lag_days=1)])
    # A finishes Thu, +1 => Fri. B (3d) finishes Fri => starts Wed.
    assert ff.activities["b"]["early_finish"] == FRI
    assert ff.activities["b"]["early_start"] == WED

    # SF with lag 2: successor finishes 2 days after predecessor starts.
    sf = _run(acts, [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="SF", lag_days=2)])
    # A starts Mon, +2 => Wed finish for B => B starts Mon.
    assert sf.activities["b"]["early_finish"] == WED
    assert sf.activities["b"]["early_start"] == MON


def test_milestones_zero_duration():
    acts = [
        ActivityInput(id="a", duration_days=2, code="A"),
        ActivityInput(id="m", duration_days=5, activity_type="milestone", code="M"),
        ActivityInput(id="b", duration_days=1, code="B"),
    ]
    rels = [
        RelationshipInput(id="r1", predecessor_id="a", successor_id="m", rel_type="FS"),
        RelationshipInput(id="r2", predecessor_id="m", successor_id="b", rel_type="FS"),
    ]
    result = _run(acts, rels)
    assert result.activities["m"]["early_start"] == WED
    assert result.activities["m"]["early_finish"] == WED
    assert result.activities["m"]["duration_days"] == 0
    assert result.activities["b"]["early_start"] == THU


def test_constraints_snet_and_must_finish_negative_float():
    acts = [
        ActivityInput(id="a", duration_days=2, code="A"),
        ActivityInput(id="b", duration_days=2, code="B", constraint_type="SNET", constraint_date=WED),
        ActivityInput(id="c", duration_days=1, code="C"),
    ]
    rels = [
        RelationshipInput(id="r1", predecessor_id="b", successor_id="c", rel_type="FS"),
    ]
    result = _run(acts, rels, must_finish_date=THU)
    # B cannot start before Wed, runs Wed-Thu, C Fri => early finish Fri > must finish Thu.
    assert result.activities["b"]["early_start"] == WED
    assert result.activities["c"]["early_finish"] == FRI
    assert result.project_finish == THU
    assert result.activities["b"]["total_float"] == -1
    assert result.activities["c"]["total_float"] == -1
    # A (no logic) finishes Tue, float positive.
    assert result.activities["a"]["total_float"] > 0
    kinds = {w["type"] for w in result.warnings}
    assert "negative_float" in kinds
    assert "must_finish_exceeded" in kinds
    assert result.negative_float_count == 2


def test_constraint_mso_and_mfo_and_alap():
    acts = [
        ActivityInput(id="a", duration_days=2, code="A"),
        ActivityInput(id="b", duration_days=2, code="B", constraint_type="MSO", constraint_date=THU),
        ActivityInput(id="c", duration_days=1, code="C", constraint_type="MFO", constraint_date=FRI),
    ]
    rels = [RelationshipInput(id="r", predecessor_id="b", successor_id="c", rel_type="FS")]
    result = _run(acts, rels)
    assert result.activities["b"]["early_start"] == THU
    assert result.activities["b"]["early_finish"] == FRI
    # C must finish Fri; magnitude-1 duration means start=finish=Fri, conflicting
    # with its predecessor B which also finishes Fri.
    assert result.activities["c"]["early_finish"] == FRI
    assert result.activities["c"]["early_start"] == FRI
    kinds = {w["type"] for w in result.warnings}
    assert "constraint_conflict" in kinds


def test_constraint_fnet_pushes_finish_and_overrides_incoming_logic():
    acts = [
        ActivityInput(id="x", duration_days=1, code="X"),
        ActivityInput(id="a", duration_days=2, code="A", constraint_type="FNET", constraint_date=THU),
        ActivityInput(id="b", duration_days=1, code="B"),
    ]
    rels = [
        RelationshipInput(id="r_xa", predecessor_id="x", successor_id="a"),
        RelationshipInput(id="r_ab", predecessor_id="a", successor_id="b"),
    ]
    result = _run(acts, rels)
    # A would naturally be Tue-Wed; FNET Thu pushes it to Wed-Thu and B to Fri.
    assert result.activities["a"]["early_start"] == WED
    assert result.activities["a"]["early_finish"] == THU
    assert result.activities["b"]["early_start"] == FRI
    assert result.activities["x"]["total_float"] == 1
    assert result.relationships["r_xa"]["is_driving"] is False
    assert result.relationships["r_ab"]["is_driving"] is True


def test_constraints_snlt_and_fnlt_reduce_float():
    acts = [
        ActivityInput(id="x", duration_days=5, code="X"),
        ActivityInput(id="a", duration_days=2, code="A", constraint_type="SNLT", constraint_date=TUE),
        ActivityInput(id="y", duration_days=2, code="Y"),
        ActivityInput(id="z", duration_days=2, code="Z", constraint_type="FNLT", constraint_date=TUE),
    ]
    rels = [RelationshipInput(id="r", predecessor_id="y", successor_id="z")]
    result = _run(acts, rels)
    # Project finish is Fri (from X). A would start Thu-Fri (float 3); SNLT Tue
    # caps it at Mon-Tue (float 1).
    assert result.activities["x"]["early_finish"] == FRI
    assert result.activities["a"]["late_start"] == TUE
    assert result.activities["a"]["early_start"] == MON
    assert result.activities["a"]["total_float"] == 1
    # Z would naturally finish Thu; FNLT Tue forces negative float on the chain.
    assert result.activities["z"]["early_finish"] == THU
    assert result.activities["z"]["total_float"] == -2
    assert result.activities["y"]["total_float"] == -2
    neg = [w for w in result.warnings if w["type"] == "negative_float"]
    assert {w.get("activity_code") for w in neg} >= {"Y", "Z"}


def test_alap_schedules_late_within_free_float():
    # Unconstrained ALAP activity moves to the project finish.
    result = _run(
        [
            ActivityInput(id="a", duration_days=1, code="A", constraint_type="ALAP"),
            ActivityInput(id="b", duration_days=5, code="B"),
        ],
        [],
    )
    assert result.activities["a"]["early_start"] == FRI
    assert result.activities["a"]["early_finish"] == FRI
    assert result.activities["b"]["early_start"] == MON
    # With a successor, ALAP consumes free float without moving the successor.
    result2 = _run(
        [
            ActivityInput(id="a", duration_days=1, code="A", constraint_type="ALAP"),
            ActivityInput(id="b", duration_days=5, code="B"),
            ActivityInput(id="d", duration_days=1, code="D"),
        ],
        [
            RelationshipInput(id="ra", predecessor_id="a", successor_id="d"),
            RelationshipInput(id="rb", predecessor_id="b", successor_id="d"),
        ],
    )
    assert result2.activities["a"]["early_start"] == FRI
    assert result2.activities["d"]["early_start"] == NEXT_MON
    assert result2.activities["d"]["early_finish"] == NEXT_MON


def test_near_critical_threshold():
    # Chain A(5)->B(1); parallel X(4)->B. X float = 1.
    acts = [
        ActivityInput(id="a", duration_days=5, code="A"),
        ActivityInput(id="x", duration_days=4, code="X"),
        ActivityInput(id="b", duration_days=1, code="B"),
    ]
    rels = [
        RelationshipInput(id="r1", predecessor_id="a", successor_id="b", rel_type="FS"),
        RelationshipInput(id="r2", predecessor_id="x", successor_id="b", rel_type="FS"),
    ]
    result = _run(acts, rels, near_critical_days=2)
    assert result.activities["a"]["is_critical"] is True
    assert result.activities["x"]["total_float"] == 1
    assert result.activities["x"]["is_near_critical"] is True
    assert result.activities["x"]["is_critical"] is False
    assert result.near_critical_count == 1


def test_cycle_and_duplicate_logic_detection():
    acts = [
        ActivityInput(id="a", duration_days=1, code="A"),
        ActivityInput(id="b", duration_days=1, code="B"),
    ]
    with pytest.raises(SchedulingError, match="Circular logic"):
        _run(
            acts,
            [
                RelationshipInput(id="r1", predecessor_id="a", successor_id="b"),
                RelationshipInput(id="r2", predecessor_id="b", successor_id="a"),
            ],
        )
    with pytest.raises(SchedulingError, match="its own predecessor"):
        _run(acts, [RelationshipInput(id="r", predecessor_id="a", successor_id="a")])
    with pytest.raises(SchedulingError, match="Duplicate"):
        _run(
            acts,
            [
                RelationshipInput(id="r1", predecessor_id="a", successor_id="b"),
                RelationshipInput(id="r2", predecessor_id="a", successor_id="b"),
            ],
        )


def test_open_end_warnings_only_when_logic_exists():
    acts = [ActivityInput(id="a", duration_days=1, code="A"), ActivityInput(id="b", duration_days=1, code="B")]
    no_logic = _run(acts, [])
    assert not any(w["type"] in ("open_start", "open_finish") for w in no_logic.warnings)
    with_logic = _run(acts, [RelationshipInput(id="r", predecessor_id="a", successor_id="b")])
    kinds = {w["type"] for w in with_logic.warnings}
    assert "open_start" in kinds  # A has no predecessor
    assert "open_finish" in kinds  # B has no successor


def test_in_progress_retained_logic_and_data_date():
    acts = [
        ActivityInput(
            id="a", duration_days=5, code="A", status="in_progress", actual_start=MON,
            percent_complete=40, remaining_duration=3,
        ),
        ActivityInput(id="b", duration_days=2, code="B"),
    ]
    rels = [RelationshipInput(id="r", predecessor_id="a", successor_id="b", rel_type="FS")]
    # Data date is Wednesday: remaining work resumes from Wed, 3 days => Wed, Thu, Fri.
    result = _run(acts, rels, data_date=WED)
    a = result.activities["a"]
    assert a["remaining_duration"] == 3
    assert a["early_finish"] == FRI
    assert result.activities["b"]["early_start"] == NEXT_MON
    assert result.activities["b"]["early_finish"] == date(2026, 1, 13)


def test_completed_activity_locks_actuals():
    acts = [
        ActivityInput(
            id="a", duration_days=5, code="A", status="completed",
            actual_start=MON, actual_finish=TUE, percent_complete=100,
        ),
        ActivityInput(id="b", duration_days=2, code="B"),
    ]
    rels = [RelationshipInput(id="r", predecessor_id="a", successor_id="b")]
    result = _run(acts, rels)
    assert result.activities["a"]["early_start"] == MON
    assert result.activities["a"]["early_finish"] == TUE
    assert result.activities["b"]["early_start"] == WED
    assert result.topo_order == ["a", "b"]


def test_out_of_sequence_warning():
    acts = [
        ActivityInput(id="a", duration_days=5, code="A"),
        ActivityInput(
            id="b", duration_days=2, code="B", status="in_progress",
            actual_start=MON, percent_complete=10, remaining_duration=2,
        ),
    ]
    rels = [RelationshipInput(id="r", predecessor_id="a", successor_id="b")]
    result = _run(acts, rels, data_date=MON)
    assert any(w["type"] == "out_of_sequence" for w in result.warnings)


def test_custom_calendar_used_per_activity_and_lag():
    calendars = {
        "std": CalendarSpec(id="std", name="5-day", workweek={0, 1, 2, 3, 4}),
        "six": CalendarSpec(id="six", name="6-day", workweek={0, 1, 2, 3, 4, 5}),
    }
    acts = [
        ActivityInput(id="a", duration_days=5, calendar_id="std", code="A"),
        ActivityInput(id="b", duration_days=2, calendar_id="six", code="B"),
    ]
    rels = [
        RelationshipInput(
            id="r", predecessor_id="a", successor_id="b", rel_type="FS", lag_calendar_id="six"
        )
    ]
    result = run_cpm(acts, rels, calendars, ScheduleOptions(schedule_start=MON), "std")
    # A Mon-Fri; with a 6-day lag calendar the FS handoff is Saturday; B works Sat+Mon.
    assert result.activities["a"]["early_finish"] == FRI
    assert result.activities["b"]["early_start"] == SAT
    assert result.activities["b"]["early_finish"] == NEXT_MON
