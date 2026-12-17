"""Long-run targets for build, recovery and peak weeks only."""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from math import isclose
from typing import Mapping, Sequence

from mileage_planner import Completion, MileagePlan, ProgressionLimits, display_target, required_growth_rate
from training_calendar import WeekType
from training_profiles import RunnerProfile
from validation import DAYS, _validate_positive_number


@dataclass(frozen=True)
class LongRunLimits:
    growth: ProgressionLimits
    weekly_share: float
    recovery_reduction: float = 0.15
    recent_increase: float = 0.10
    reserve_per_day: float = 1.0

    def __post_init__(self):
        for name in ("weekly_share", "recovery_reduction", "recent_increase", "reserve_per_day"):
            _validate_positive_number(getattr(self, name), name)
        if self.weekly_share > 1 or self.recovery_reduction >= 1 or self.reserve_per_day < 1:
            raise ValueError("Invalid mileage share, recovery reduction or daily reserve.")


DEFAULT_LIMITS = {
    "beginner": LongRunLimits(ProgressionLimits(0.08, 1), 0.40),
    "intermediate": LongRunLimits(ProgressionLimits(0.09, 1.5), 0.38),
    "advanced": LongRunLimits(ProgressionLimits(0.06, 1.5), 0.35),
}


@dataclass(frozen=True)
class CompletedSession:
    day: date
    miles: float

    def __post_init__(self):
        if type(self.day) is not date:
            raise TypeError("Session day must be a date.")
        _validate_positive_number(self.miles, "Completed session distance")


@dataclass(frozen=True)
class LongRunWeek:
    week: int
    week_type: WeekType
    scheduled_miles: float | None
    completed_miles: float | None = None
    recent_completed_max: float | None = None
    recent_forecast_max: float | None = None


@dataclass(frozen=True)
class LongRunPlan:
    weeks: tuple[LongRunWeek, ...]
    desired_peak_long_run: float
    projected_peak_long_run: float | None
    scheduled_peak_long_run: float | None
    warnings: tuple[str, ...]
    taper_baseline: float
    limits: LongRunLimits
    first_long_run: date
    completed_sessions: tuple[CompletedSession, ...]


class InfeasibleSchedule(ValueError):
    """Weekly mileage cannot accommodate the selected running days."""


def recent_session_max(sessions, day):
    """Include the preceding 30 days, excluding the day being planned."""
    return max((s.miles for s in sessions if 1 <= (day - s.day).days <= 30), default=None)


def _decimal(value):
    return Decimal(str(value))


def long_run_capacity(weekly_miles, running_days, limits):
    total = _decimal(weekly_miles)
    reserve = (running_days - 1) * _decimal(limits.reserve_per_day)
    return min(total * _decimal(limits.weekly_share), total - reserve)


def _loading_ceiling(baseline, growth):
    return baseline + min(baseline * _decimal(growth.rate), _decimal(growth.miles))


def _targets(ideal, baseline, rate, limits, ceiling, scheduled_cap, *, recovery, hold):
    """Return a full-precision projection and a separately capped one-decimal target."""
    if recovery:
        factor = 1 - _decimal(limits.recovery_reduction)
        target = min(ideal * factor, ceiling)
        scheduled_cap = min(scheduled_cap, baseline)
        candidate = baseline * factor
    elif hold or not rate:
        target = min(ideal, ceiling)
        scheduled_cap = min(baseline, scheduled_cap)
        candidate = target
    else:
        target = min(ideal * (1 + _decimal(rate)), _loading_ceiling(ideal, limits.growth), ceiling)
        scheduled_cap = min(_loading_ceiling(baseline, limits.growth), scheduled_cap)
        candidate = target

    return target, Decimal(display_target(candidate, scheduled_cap))


def generate_long_run_plan(
    profile: RunnerProfile, mileage: MileagePlan, *, first_long_run: date,
    sessions: Sequence[CompletedSession] = (),
    completions: Sequence[Completion] | Mapping[int, Completion] = (),
    completed_through: int = 0,
    past_targets: tuple[float, ...] = (),
    limits: LongRunLimits | None = None,
) -> LongRunPlan:
    """Use weekly long-run reports from week one, independent of weekly totals.

    Sequence reports use the selected weekday for legacy callers. With sparse
    mappings only explicitly dated sessions count toward 30-day history.
    """
    limits = limits or DEFAULT_LIMITS[profile.experience]
    if type(first_long_run) is not date or first_long_run.weekday() != DAYS.index(profile.long_run_day):
        raise ValueError("First long-run date must match the preferred weekday.")
    if len(mileage.weeks) != profile.weeks:
        raise ValueError("Mileage plan duration must match the runner profile.")
    days = len(profile.running_days)
    active = [w for w in mileage.weeks if w.week_type not in (WeekType.TAPER, WeekType.RACE)]
    sparse = isinstance(completions, Mapping)
    reports = dict(completions) if sparse else dict(enumerate(completions, 1))
    if any(type(k) is not int or not 1 <= k <= len(active) for k in reports):
        raise ValueError("Long-run reports cannot extend into taper or race week.")
    if any(not isinstance(c, Completion) for c in reports.values()):
        raise TypeError("Long-run reports must be Completion objects.")
    completed_through = max(completed_through, max(reports, default=0))
    history = list(sessions)
    if any(not isinstance(s, CompletedSession) for s in history):
        raise TypeError("History must contain only completed sessions.")
    cutoff = first_long_run + timedelta(weeks=completed_through)
    if any(s.day >= cutoff for s in history):
        raise ValueError("Completed sessions must precede the first unreported long run.")

    goal = profile.desired_peak_long_run
    steps = sum(w.week_type != WeekType.RECOVERY for w in active[1:])
    has_peak = any(w.week_type == WeekType.PEAK for w in active)
    rate = required_growth_rate(profile.current_long_run, goal, steps, limits.growth) if has_peak else 0
    # Keep the mathematical trajectory separate from the executable tenths.
    ideal = baseline = _decimal(profile.current_long_run)
    forecast = {}  # Date -> (unrounded projection, scheduled distance).
    warnings = []
    weeks = []
    projected = scheduled = None
    hold = False
    missed = False

    for week in mileage.weeks:
        number, phase = week.week, week.week_type
        if phase in (WeekType.TAPER, WeekType.RACE):
            weeks.append(LongRunWeek(number, phase, None))
            continue
        if week.display_miles is None:
            raise InfeasibleSchedule(f"Week {number} has no scheduled training mileage.")
        day = first_long_run + timedelta(weeks=number - 1)
        report = reports.get(number)
        actual_max = recent_session_max(history, day)
        if sparse:
            # Only count undated reports whose whole week is in the preceding 30 days.
            for i, observed in reports.items():
                age = (number - i) * 7 + day.weekday()
                if 7 <= age <= 30 and observed.actual_miles:
                    actual_max = max(actual_max or 0, observed.actual_miles)
        recent_forecasts = [pair for d, pair in forecast.items() if 1 <= (day - d).days <= 30]
        forecast_max = max((scheduled for _, scheduled in recent_forecasts), default=None)
        projected_max = max((ideal_run for ideal_run, _ in recent_forecasts), default=0)
        recent = max(actual_max or 0, forecast_max or 0)
        if number <= len(past_targets):
            scheduled_run = past_targets[number - 1]
            weeks.append(LongRunWeek(number, phase, scheduled_run,
                                     report.actual_miles if report else None, actual_max, None))
            if report is None:
                hold = True
            elif not report.actual_miles:
                missed = hold = True
                warnings.append(f"Week {number}: missed long run. Hold progression pending review.")
                if phase == WeekType.RECOVERY:
                    ideal = baseline = min(baseline, _decimal(scheduled_run))
            elif (phase == WeekType.RECOVERY and report.recovery_successful
                  and not report.elevated_fatigue and report.actual_miles >= scheduled_run
                  and number - 1 in reports and not missed):
                pass
            else:
                missed = False
                ideal = baseline = _decimal(min(scheduled_run, report.actual_miles))
                hold = report.elevated_fatigue or report.actual_miles < scheduled_run or phase == WeekType.RECOVERY
            if phase == WeekType.PEAK:
                projected, scheduled = float(ideal), scheduled_run
            continue
        capacity = long_run_capacity(week.display_miles, days, limits)
        if capacity < Decimal("0.1"):
            raise InfeasibleSchedule(f"Week {number} cannot reserve mileage for {days - 1} other runs.")
        ceiling = scheduled_cap = min(capacity, _decimal(goal))
        if recent:
            factor = 1 + _decimal(limits.recent_increase)
            ceiling = min(ceiling, max(projected_max, _decimal(actual_max or 0)) * factor)
            scheduled_cap = min(scheduled_cap, _decimal(recent) * factor)
        else:
            warnings.append(f"Week {number}: no recent session reference. Confirm the starting baseline.")
            ceiling = scheduled_cap = min(ceiling, baseline)
        if number == 1 and baseline > ceiling:
            warnings.append("Reported starting long run exceeds the schedule constraints. History retained.")

        recovery = phase == WeekType.RECOVERY
        previous = reports.get(number - 1)
        stage_limits = limits
        if recovery and previous and previous.recovery_reduction is not None:
            stage_limits = replace(limits, recovery_reduction=previous.recovery_reduction)
        target, miles = _targets(ideal, baseline, rate, stage_limits, ceiling, scheduled_cap,
                                 recovery=recovery, hold=number == 1 or hold)
        if miles <= 0:
            raise InfeasibleSchedule(f"Week {number} cannot schedule a positive long run within limits.")
        if days == 1 and miles != Decimal(week.display_miles):
            raise InfeasibleSchedule(
                f"Week {number}: one running day allows {miles} long-run miles "
                f"but the training target is {week.display_miles}."
            )
        weeks.append(LongRunWeek(number, phase, float(miles), report.actual_miles if report else None,
                                 actual_max, forecast_max))
        if phase == WeekType.PEAK:
            projected, scheduled = float(target), float(miles)
            if isclose(projected, goal, rel_tol=1e-14) and ceiling >= _decimal(goal):
                projected = goal

        if report is None:
            if number > completed_through:
                forecast[day] = (target, float(miles))
        elif not sparse and report.actual_miles > 0:
            history.append(CompletedSession(day, report.actual_miles))

        if number <= completed_through and report is None:
            # Unknown history cannot establish a new loading baseline.
            hold = True
            continue
        if report and report.actual_miles == 0:
            warnings.append(f"Week {number}: missed long run. Hold progression and review before resuming.")
            missed = hold = True
            if recovery:
                ideal = baseline = min(baseline, miles)
            continue

        if report:
            missed = False
        if recovery:
            if report and (report.elevated_fatigue or not report.recovery_successful
                           or _decimal(report.actual_miles) < miles):
                ideal = baseline = min(miles, _decimal(report.actual_miles))
                hold = True
            continue

        ideal, baseline = target, miles
        hold = missed or bool(report and report.elevated_fatigue)
        if report and _decimal(report.actual_miles) < miles:
            ideal = baseline = _decimal(report.actual_miles)
            hold = True

    if scheduled is not None:
        if scheduled < goal:
            warnings.append(f"Desired long run {goal} mi exceeds scheduled peak {scheduled:.1f} mi.")
        if _decimal(scheduled) * (1 + _decimal(limits.recent_increase)) < Decimal("26.2"):
            warnings.append(f"Marathon distance exceeds scheduled peak by {26.2 - scheduled:.1f} mi. "
                            "Review the distance gap separately from training targets.")
    return LongRunPlan(tuple(weeks), goal, projected, scheduled, tuple(warnings),
                       float(baseline), limits, first_long_run, tuple(history))
