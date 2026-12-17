"""Weekly taper targets only. Daily workout placement is a separate step."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from long_run_planner import InfeasibleSchedule, LongRunPlan, long_run_capacity
from mileage_planner import MileagePlan, display_target
from training_calendar import WeekType, generate_training_calendar
from training_profiles import RunnerProfile
from validation import _validate_positive_number


@dataclass(frozen=True)
class TaperSettings:
    # Each pair gives fractions of the original weekly and long-run baselines.
    two_week: tuple[tuple[float, float], ...] = ((0.65, 0.55),)
    three_week: tuple[tuple[float, float], ...] = ((0.80, 0.75), (0.60, 0.50))
    race_week: float = 0.25

    def __post_init__(self):
        _validate_positive_number(self.race_week, "Race-week training fraction")
        for length, stages in ((1, self.two_week), (2, self.three_week)):
            if len(stages) != length:
                raise ValueError("Each pre-race taper week needs one pair of fractions.")
            previous_weekly = previous_long = 1
            for weekly, long_run in stages:
                _validate_positive_number(weekly, "Weekly taper fraction")
                _validate_positive_number(long_run, "Long-run taper fraction")
                if not self.race_week < weekly < previous_weekly or long_run >= previous_long:
                    raise ValueError("Taper fractions must decrease from the loading baseline.")
                previous_weekly, previous_long = weekly, long_run


@dataclass(frozen=True)
class TaperWeek:
    week: int
    week_type: WeekType
    training_miles: Decimal
    long_run_miles: Decimal | None
    race_miles: Decimal = Decimal("0.0")

    @property
    def total_miles(self):
        return self.training_miles + self.race_miles


@dataclass(frozen=True)
class TaperPlan:
    weeks: tuple[TaperWeek, ...]
    weekly_baseline: Decimal
    long_run_baseline: Decimal
    warnings: tuple[str, ...]


def _tenths(value):
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def generate_taper_plan(profile: RunnerProfile, mileage: MileagePlan, long_runs: LongRunPlan,
                        *, settings: TaperSettings = TaperSettings()) -> TaperPlan:
    """Derive taper length from the calendar, counting race week exactly once.

    Established baselines already incorporate reduced completions. Without reports
    they are forecasts based on the scheduled loading weeks, never desired goals.
    """
    length = sum(w.week_type in (WeekType.TAPER, WeekType.RACE) for w in mileage.weeks)
    calendar = generate_training_calendar(profile, taper_weeks=length)
    expected = [(w.week, w.week_type) for w in calendar]
    for plan in (mileage, long_runs):
        if [(w.week, w.week_type) for w in plan.weeks] != expected:
            raise ValueError("The runner, mileage and long-run calendars must agree.")

    weekly_base = Decimal(str(mileage.taper_baseline))
    long_base = Decimal(str(long_runs.taper_baseline))
    last_week = mileage.weeks[-length - 1]
    last_run = long_runs.weeks[-length - 1]
    if last_run.completed_miles == 0 or min(weekly_base, long_base) <= 0:
        raise InfeasibleSchedule("Review missed training before assigning taper distances.")

    # A short plan can end its loading phase with recovery. Never rebound in taper.
    weekly_cap = min(weekly_base, Decimal(last_week.display_miles))
    run_cap = min(long_base, Decimal(str(last_run.scheduled_miles)))
    stages = settings.two_week if length == 2 else settings.three_week
    weeks = []
    warnings = []
    for phase, (weekly_fraction, long_fraction) in zip(calendar[-length:-1], stages):
        weekly = Decimal(display_target(weekly_base * Decimal(str(weekly_fraction)), weekly_cap))
        capacity = long_run_capacity(weekly, len(profile.running_days), long_runs.limits)
        # Non-increasing sessions also stay within the previous session's
        # percentage, absolute and rolling 30-day increase limits.
        desired = long_base * Decimal(str(long_fraction))
        long_run = Decimal(display_target(desired, min(capacity, run_cap)))
        if long_run <= 0:
            raise InfeasibleSchedule(
                f"Week {phase.week} cannot fit a positive long run and the other running days."
            )
        if long_run < _tenths(desired):
            warnings.append(f"Week {phase.week}: long run limited to {long_run} miles by available mileage.")
        weeks.append(TaperWeek(phase.week, phase.week_type, weekly, long_run))
        weekly_cap, run_cap = weekly, long_run

    training = Decimal(display_target(weekly_base * Decimal(str(settings.race_week)), weekly_cap))
    weeks.append(TaperWeek(profile.weeks, WeekType.RACE, training, None, Decimal("26.2")))
    return TaperPlan(tuple(weeks), weekly_base, long_base, tuple(warnings))
