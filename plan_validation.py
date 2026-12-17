"""Cross-module guarantees for a complete schedule, independent of transport."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from math import isfinite

from long_run_planner import DEFAULT_LIMITS as LONG, InfeasibleSchedule, long_run_capacity
from mileage_planner import DEFAULT_LIMITS as WEEKLY
from training_calendar import WeekType, generate_training_calendar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from training_plan import TrainingPlan
from validation import DAYS
from workout_scheduler import WorkoutType


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise InfeasibleSchedule(message)


def _increase(previous: Decimal, current: Decimal, limits) -> bool:
    return current - previous <= min(previous * Decimal(str(limits.rate)), Decimal(str(limits.miles)))


def validate_plan(plan: TrainingPlan, previous: TrainingPlan | None = None) -> None:
    profile = plan.profile
    calendar = generate_training_calendar(profile, taper_weeks=plan.taper_weeks)
    _require(len(plan.weeks) == profile.weeks, "Incorrect number of training weeks.")
    if previous:
        last = plan.history[-1].week if plan.history else 0
        _require(plan.weeks[:last] == previous.weeks[:last] and
                 plan.history[:len(previous.history)] == previous.history, "Past training was changed.")
    for goal in (plan.weekly_goal, plan.long_run_goal):
        _require(all(isfinite(v) and v >= 0 for v in (goal.desired, goal.projected, goal.scheduled)
                     if v is not None), "Invalid goal distance.")
    races = streak = 0
    last_hard = None
    limits = LONG[profile.experience]
    load = Decimal(str(profile.starting_mileage))
    long = Decimal(str(profile.current_long_run))
    sessions = plan.prior_sessions + tuple(s for report in plan.history for s in report.sessions)
    for phase, week in zip(calendar, plan.weeks):
        _require((phase.week, phase.week_type) == (week.week, week.week_type), "Invalid calendar phase.")
        _require(len(week.days) == 7, "Each week must contain seven days.")
        _require(week.target_training_miles.is_finite() and week.target_training_miles >= 0,
                 "Invalid weekly mileage.")
        _require(week.unallocated_miles >= 0 and (week.feasible or
                 any(n.week == week.week for n in plan.conflicts)), "Unreported allocation conflict.")
        race_week = phase.week_type == WeekType.RACE
        loading = phase.week_type in (WeekType.PEAK, WeekType.BUILD)
        streak = streak + 1 if loading else 0
        _require(streak <= 3, "Too many consecutive loading weeks.")
        if loading:
            _require(_increase(load, week.target_training_miles, WEEKLY[profile.experience]),
                     f"Week {week.week} exceeds weekly progression.")
            load = week.target_training_miles
        if phase.week_type == WeekType.RECOVERY:
            _require(week.target_training_miles <= load, "Recovery cannot exceed loading mileage.")
        if phase.week_type in (WeekType.TAPER, WeekType.RACE):
            prior_week = plan.weeks[week.week - 2]
            _require(week.target_training_miles <= prior_week.target_training_miles, "Taper volume increased.")
        if not race_week:
            distance = week.long_run_miles
            _require(distance is not None and distance <= long_run_capacity(
                week.training_miles, len(profile.running_days), limits),
                f"Week {week.week} cannot support its long run with scheduled mileage.")
            if phase.week_type == WeekType.RECOVERY:
                _require(distance <= long, "Recovery long run increased.")
            if phase.week_type == WeekType.TAPER:
                _require(distance <= prior_week.long_run_miles, "Taper long run increased.")
            if loading:
                _require(_increase(long, distance, limits.growth), "Long-run progression exceeded.")
                long = distance
        _require(sum(d.kind == WorkoutType.LONG_RUN for d in week.days) == int(not race_week),
                 "Invalid number of long runs.")
        for i, d in enumerate(week.days):
            _require(d.day == plan.start_date + timedelta(weeks=week.week - 1, days=i), "Invalid workout date.")
            _require(all(v.is_finite() and v >= 0 for v in (
                d.training_miles, d.race_miles, d.warmup, d.quality, d.cooldown)), "Invalid daily distance.")
            _require(d.easy_miles + d.warmup + d.quality + d.cooldown == d.training_miles,
                     "Workout components disagree.")
            if d.kind == WorkoutType.RACE:
                races += 1
                _require(race_week and DAYS[i] == profile.race_day and d.race_miles == Decimal("26.2")
                         and not d.training_miles, "Invalid marathon.")
            else:
                _require(not d.race_miles and (not races or not d.training_miles), "Invalid race-week mileage.")
                if d.training_miles:
                    _require(DAYS[i] in profile.running_days, "Training on unavailable day.")
                    if d.kind == WorkoutType.LONG_RUN:
                        _require(DAYS[i] == profile.long_run_day, "Wrong long-run day.")
                    elif profile.non_long_run_limit is not None:
                        _require(d.training_miles <= Decimal(str(profile.non_long_run_limit)), "Daily limit exceeded.")
            if d.kind in (WorkoutType.TEMPO, WorkoutType.INTERVAL):
                _require(not race_week and d.quality > 0, "Invalid quality workout.")
            if d.kind in (WorkoutType.TEMPO, WorkoutType.INTERVAL, WorkoutType.LONG_RUN, WorkoutType.RACE):
                _require(last_hard is None or (d.day - last_hard).days > 1, "Adjacent demanding workouts.")
                last_hard = d.day
            if d.recent_completed_max is not None:
                _require(any(s.miles == d.recent_completed_max and 1 <= (d.day - s.day).days <= 30
                             for s in sessions) or any(
                    c.actual_long_run == d.recent_completed_max
                    and 7 <= (d.day - plan.start_date).days - 7 * (c.week - 1) <= 30
                    for c in plan.history), "Unsubstantiated completed session.")
    _require(races == 1, "Exactly one marathon is required.")
