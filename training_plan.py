"""Public orchestration for the redesigned engine, independent of FastAPI."""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal, ROUND_FLOOR

from checkins import CheckIn, validate_history
from long_run_planner import CompletedSession, InfeasibleSchedule, generate_long_run_plan, long_run_capacity
from mileage_planner import Completion, generate_weekly_mileage
from taper_planner import generate_taper_plan
from plan_validation import validate_plan
from training_calendar import WeekType
from training_engine import PACE_OFFSETS, calculate_marathon_pace, workout_pace
from training_profiles import RunnerProfile
from validation import DAYS
from workout_scheduler import WorkoutWeek, generate_workout_schedule


@dataclass(frozen=True)
class Notice:
    code: str
    message: str
    week: int | None = None


@dataclass(frozen=True)
class Goal:
    desired: float
    projected: float | None
    scheduled: float | None

    @property
    def achievable(self) -> bool | None:
        return None if self.scheduled is None else self.scheduled >= self.desired


@dataclass(frozen=True)
class TrainingPlan:
    profile: RunnerProfile
    start_date: date
    taper_weeks: int
    marathon_pace: float
    paces: dict[str, str]
    weeks: tuple[WorkoutWeek, ...]
    weekly_goal: Goal
    long_run_goal: Goal
    warnings: tuple[Notice, ...]
    history: tuple[CheckIn, ...] = ()
    prior_sessions: tuple[CompletedSession, ...] = ()
    revision: int = 1
    requires_review: bool = False

    @property
    def conflicts(self) -> tuple[Notice, ...]:
        return tuple(n for n in self.warnings if n.code == "allocation")


def generate_training_plan(profile: RunnerProfile, *, start_date: date, taper_weeks: int,
                           prior_sessions: tuple[CompletedSession, ...] = ()) -> TrainingPlan:
    """Generate a Monday-first forecast. Start date is explicit for reproducibility."""
    return _build(profile, start_date, taper_weeks, tuple(prior_sessions))


def _build(profile: RunnerProfile, start: date, taper: int, prior: tuple[CompletedSession, ...],
           history: tuple[CheckIn, ...] = (), previous: TrainingPlan | None = None) -> TrainingPlan:
    if type(start) is not date or start.weekday() != 0:
        raise ValueError("Start date must be a Monday.")
    if profile.weeks > (date.max - start).days // 7:
        raise ValueError("Calendar exceeds the supported date range.")
    if any(s.day >= start for s in prior):
        raise ValueError("Prior sessions must precede the plan start.")
    validate_history(history, start, profile.weeks)
    last = history[-1].week if history else 0
    through = min(last, profile.weeks - taper)
    frozen = previous.weeks[:last] if previous else ()
    weekly = {}
    long_runs = {}
    sessions = list(prior)
    easy = set()
    for report in history:
        n = report.week
        sessions.extend(report.sessions)
        if report.tired:
            easy.add(n + 1)
        if n > through:
            continue
        weekly[n] = Completion(report.actual_mileage, report.tired, report.recovery_successful, report.recovery_reduction)
        if report.actual_long_run is not None:
            long_runs[n] = Completion(report.actual_long_run, report.tired, report.recovery_successful, report.recovery_reduction)

    # Preserve compound precision when every target was met. Re-seed from
    # scheduled targets and actuals after a gap, shortfall or flagged week.
    reset = last != len(history) or any(
        r.tired or r.actual_mileage < r.planned_mileage or
        (r.planned_long_run is not None and r.actual_long_run < r.planned_long_run)
        for r in history
    )
    past = frozen[:through] if reset else ()
    mileage = generate_weekly_mileage(profile, taper_weeks=taper, completions=weekly,
                                      completed_through=through,
                                      past_targets=tuple(float(w.training_miles) for w in past))
    first = start + timedelta(days=DAYS.index(profile.long_run_day))
    runs = generate_long_run_plan(profile, mileage, first_long_run=first, sessions=sessions,
                                  completions=long_runs, completed_through=last,
                                  past_targets=tuple(float(w.long_run_miles) for w in past))
    tail = generate_taper_plan(profile, mileage, runs)
    if last > through:
        # Never increase training in the remaining taper after a shortfall.
        latest = history[-1]
        cap = Decimal(str(latest.actual_mileage))
        long_cap = Decimal(str(latest.actual_long_run or 0))
        adjusted = []
        for stage in tail.weeks:
            if stage.week <= last:
                adjusted.append(stage)
                continue
            # The active taper already reflects the accepted loading baseline.
            active = previous.weeks[stage.week - 1]
            cap = min(active.training_miles, cap.quantize(Decimal("0.1"), rounding=ROUND_FLOOR))
            distance = None
            if stage.long_run_miles is not None:
                long_cap = min(long_cap, active.long_run_miles,
                               long_run_capacity(cap, len(profile.running_days), runs.limits))
                distance = long_cap.quantize(Decimal("0.1"), rounding=ROUND_FLOOR)
                if distance <= 0:
                    raise InfeasibleSchedule("Review the taper after incomplete training.")
            adjusted.append(replace(stage, training_miles=cap, long_run_miles=distance))
        tail = replace(tail, weeks=tuple(adjusted))
    weeks = generate_workout_schedule(profile, mileage, runs, tail, preserved=frozen,
                                       easy_only=frozenset(easy))
    peak = next((w for w in weeks if w.week_type == WeekType.PEAK), None)
    weekly_goal = Goal(profile.desired_peak_mileage, mileage.projected_peak_mileage,
                       float(peak.training_miles) if peak else None)
    long_goal = Goal(profile.desired_peak_long_run, runs.projected_peak_long_run,
                     float(peak.long_run_miles) if peak else None)
    if previous and last > through:
        weekly_goal, long_goal = previous.weekly_goal, previous.long_run_goal
    notices = [Notice("long_run", m) for m in runs.warnings]
    notices.extend(Notice("taper", m) for m in tail.warnings)
    if not peak:
        notices.append(Notice("short_plan", "No peak is designated within this duration."))
    for label, goal in (("weekly", weekly_goal), ("long run", long_goal)):
        if goal.achievable is False:
            notices.append(Notice("goal", f"Requested {label} {goal.desired} mi; scheduled {goal.scheduled} mi."))
    for week in weeks:
        for message in week.warnings:
            code = "allocation" if message.startswith("Infeasible") else "workout"
            notices.append(Notice(code, message, week.week))
    if len(history) < last:
        notices.append(Notice("missing", "Unreported weeks are unknown and have no recorded mileage."))
    pace = calculate_marathon_pace(profile.goal_minutes_total)
    plan = TrainingPlan(profile, start, taper, pace, {k: workout_pace(k, pace) for k in PACE_OFFSETS},
                        weeks, weekly_goal, long_goal, tuple(notices), history, prior,
                        previous.revision + 1 if previous else 1)
    validate_plan(plan, previous)
    return plan
