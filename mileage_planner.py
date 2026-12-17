"""Pre-taper training mileage. The taper planner consumes the final loading baseline."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from math import isfinite
from typing import Mapping

from training_calendar import WeekType, generate_training_calendar
from training_profiles import RunnerProfile
from validation import _validate_integer, _validate_positive_number


@dataclass(frozen=True)
class ProgressionLimits:
    rate: float
    miles: float

    def __post_init__(self):
        _validate_positive_number(self.rate, "Growth rate")
        _validate_positive_number(self.miles, "Mileage increase")


# Configurable planning defaults, not validated safety thresholds.
DEFAULT_LIMITS = {
    "beginner": ProgressionLimits(0.07, 2.5),
    "intermediate": ProgressionLimits(0.06, 3.0),
    "advanced": ProgressionLimits(0.05, 3.5),
}


@dataclass(frozen=True)
class Completion:
    """Optional observations for a loading or recovery week."""
    actual_miles: float
    elevated_fatigue: bool = False
    recovery_successful: bool = True
    recovery_reduction: float | None = None

    def __post_init__(self):
        if isinstance(self.actual_miles, bool) or not isinstance(self.actual_miles, (float, int)):
            raise TypeError("Completed mileage must be a number.")
        if not isfinite(self.actual_miles) or self.actual_miles < 0:
            raise ValueError("Completed mileage must be finite and nonnegative.")
        if self.recovery_reduction is not None:
            _validate_positive_number(self.recovery_reduction, "Recovery reduction")
            if not 0.15 <= self.recovery_reduction < 1:
                raise ValueError("Recovery reduction must be at least 0.15 and below 1.")
        if not isinstance(self.elevated_fatigue, bool) or not isinstance(self.recovery_successful, bool):
            raise TypeError("Feedback flags must be Boolean.")


@dataclass(frozen=True)
class MileageWeek:
    week: int
    week_type: WeekType
    training_miles: float | None
    display_miles: str | None


@dataclass(frozen=True)
class MileagePlan:
    weeks: tuple[MileageWeek, ...]
    desired_peak_mileage: float
    projected_peak_mileage: float | None
    growth_rate: float
    taper_baseline: float

    @property
    def scheduled_peak_mileage(self) -> float | None:
        """Runner-facing peak after all one-decimal scheduling limits."""
        for week in self.weeks:
            if week.week_type == WeekType.PEAK and week.display_miles is not None:
                return float(week.display_miles)
        return None


def maximum_increase(baseline, limits):
    return min(baseline * limits.rate, limits.miles)


def recovery_mileage(baseline):
    return baseline * 0.85


def simulate_peak(baseline, opportunities, limits, rate=None):
    """Apply both ceilings at every step, even if the binding ceiling changes."""
    if rate is None:
        rate = limits.rate
    for _ in range(opportunities):
        baseline += min(baseline * rate, maximum_increase(baseline, limits))
    return baseline


def required_growth_rate(baseline, goal, opportunities, limits):
    """Choose the initial rate once. Never solve again to make up missed miles."""
    if opportunities == 0 or goal <= baseline:
        return 0.0
    if simulate_peak(baseline, opportunities, limits) <= goal:
        return limits.rate

    compound = (goal / baseline) ** (1 / opportunities) - 1
    # The absolute cap can truncate later increases. Find the lowest rate
    # that reaches the goal by bisecting the feasible range.
    low, high = 0.0, limits.rate
    if simulate_peak(baseline, opportunities, limits, compound) >= goal:
        high = min(compound, high)
    else:
        low = compound
    for _ in range(60):
        mid = (low + high) / 2
        if simulate_peak(baseline, opportunities, limits, mid) < goal:
            low = mid
        else:
            high = mid
    return high


def _display_ceiling(baseline, limits):
    # Decimal arithmetic avoids introducing binary float noise at a tenth boundary.
    miles = Decimal(str(baseline))
    return miles + min(miles * Decimal(str(limits.rate)), Decimal(str(limits.miles)))


def display_target(target, ceiling):
    """Round for display only, flooring a ceiling that falls between tenths."""
    tenth = Decimal("0.1")
    rounded = Decimal(str(target)).quantize(tenth, rounding=ROUND_HALF_UP)
    cap = Decimal(str(ceiling)).quantize(tenth, rounding=ROUND_FLOOR)
    return str(min(rounded, cap))


def generate_weekly_mileage(
    profile: RunnerProfile, *, taper_weeks: int,
    limits: ProgressionLimits | None = None,
    completions: Mapping[int, Completion] | None = None,
    completed_through: int = 0,
    past_targets: tuple[float, ...] = (),
) -> MileagePlan:
    """Project loading targets. Unreported weeks assume successful completion."""
    calendar = generate_training_calendar(profile, taper_weeks=taper_weeks)
    limits = limits or DEFAULT_LIMITS[profile.experience]
    completions = completions or {}
    for number, result in completions.items():
        _validate_integer(number, "Completed week", 1)
        if number > profile.weeks - taper_weeks:
            raise ValueError("Only build, peak and recovery weeks accept mileage observations.")
        if not isinstance(result, Completion):
            raise TypeError("Expected a Completion for each reported week.")

    goal = profile.desired_peak_mileage
    baseline = profile.starting_mileage
    shown_baseline = baseline
    has_peak = any(w.week_type == WeekType.PEAK for w in calendar)
    opportunities = sum(w.week_type in (WeekType.BUILD, WeekType.PEAK) for w in calendar[1:])
    rate = required_growth_rate(baseline, goal, opportunities, limits) if has_peak else 0.0

    weeks = []
    projected = None
    hold = False
    for week in calendar:
        phase = week.week_type
        result = completions.get(week.week)
        if phase in (WeekType.TAPER, WeekType.RACE):
            weeks.append(MileageWeek(week.week, phase, None, None))
            continue

        previous = completions.get(week.week - 1)
        if week.week <= len(past_targets):
            # Historical targets are reference data, never synthetic completions.
            scheduled = past_targets[week.week - 1]
            weeks.append(MileageWeek(week.week, phase, scheduled, f"{scheduled:.1f}"))
            if result is None:
                hold = True
            elif (phase == WeekType.RECOVERY and result.recovery_successful
                  and not result.elevated_fatigue and result.actual_miles >= scheduled):
                if previous is None:
                    # No previous loading observation to rebound from.
                    baseline = shown_baseline = min(scheduled, result.actual_miles)
                    hold = True
            else:
                baseline = shown_baseline = min(scheduled, result.actual_miles)
                hold = result.elevated_fatigue or phase == WeekType.RECOVERY
            if phase == WeekType.PEAK:
                projected = baseline
            continue
        if phase == WeekType.RECOVERY:
            target = recovery_mileage(baseline)
            if previous and previous.recovery_reduction is not None:
                target = baseline * (1 - previous.recovery_reduction)
            shown = display_target(target, baseline)
            # Successful recovery preserves the pre-recovery loading baseline.
            if result and (not result.recovery_successful or result.elevated_fatigue
                           or result.actual_miles < float(shown)):
                baseline = min(result.actual_miles, target)
                shown_baseline = min(float(shown), baseline)
                hold = True
        else:
            can_grow = week.week > 1 and not hold and rate > 0
            if can_grow:
                ceiling = min(goal, baseline + maximum_increase(baseline, limits))
                target = min(ceiling, baseline + baseline * rate)
                # Also check the limit against the last visible loading target.
                display_cap = min(Decimal(str(goal)), _display_ceiling(baseline, limits),
                                  _display_ceiling(shown_baseline, limits))
            else:
                target = display_cap = baseline
            shown = display_target(target, display_cap)
            if week.week <= completed_through and not result:
                weeks.append(MileageWeek(week.week, phase, target, shown))
                hold = True
                continue
            baseline, shown_baseline = target, float(shown)
            hold = False
            if result:
                if result.actual_miles < float(shown):
                    baseline = min(target, result.actual_miles)
                shown_baseline = min(shown_baseline, result.actual_miles)
                hold = result.elevated_fatigue
            if phase == WeekType.PEAK:
                projected = baseline

        weeks.append(MileageWeek(week.week, phase, target, shown))

    return MileagePlan(tuple(weeks), goal, projected, rate, float(shown_baseline))
