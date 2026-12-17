"""Turn weekly plans into dated workouts without modifying completed sessions."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from enum import Enum
from itertools import combinations
from fractions import Fraction

from long_run_planner import InfeasibleSchedule, LongRunPlan, long_run_capacity, recent_session_max
from mileage_planner import MileagePlan
from taper_planner import TaperPlan
from training_calendar import WeekType, generate_training_calendar
from training_engine import WORKOUT_BANK, calculate_marathon_pace, workout_pace
from training_profiles import EXPERIENCE_LEVELS, RunnerProfile
from validation import DAYS, _validate_integer, _validate_positive_number


class WorkoutType(str, Enum):
    REST = "Rest"
    EASY = "Easy"
    TEMPO = "Tempo"
    INTERVAL = "Interval"
    LONG_RUN = "Long Run"
    RACE = "Race"


@dataclass(frozen=True)
class PhaseRule:
    # Maximum speed sessions in beginner, intermediate, advanced order.
    maximums: tuple[int, int, int]
    quality_fraction: float

    def __post_init__(self):
        if len(self.maximums) != 3:
            raise ValueError("Supply a maximum for each experience level.")
        for limit in self.maximums:
            _validate_integer(limit, "Speed frequency", 0)
        _validate_positive_number(self.quality_fraction, "Quality fraction")
        if self.quality_fraction > 1:
            raise ValueError("Quality fraction cannot exceed one.")


@dataclass(frozen=True)
class WorkoutSettings:
    build: PhaseRule = PhaseRule((1, 2, 2), 1)
    recovery: PhaseRule = PhaseRule((0, 1, 1), 0.5)
    peak: PhaseRule = PhaseRule((1, 1, 1), 0.75)
    early_taper: PhaseRule = PhaseRule((1, 1, 1), 0.6)
    final_taper: PhaseRule = PhaseRule((0, 1, 1), 0.4)
    availability: tuple[int, ...] = (0, 0, 1, 1, 2, 2, 2)
    intervening_days: int = 1
    quality_weight: float = 1.25
    minimum_workout: float = 3
    maximum_quality: float = 3
    short_warmup: float = 0.5
    long_warmup: float = 1
    long_threshold: float = 5

    def __post_init__(self):
        if len(self.availability) != 7:
            raise ValueError("Provide a frequency limit for each possible number of running days.")
        for limit in self.availability:
            _validate_integer(limit, "Availability limit", 0)
        _validate_integer(self.intervening_days, "Intervening days", 1)
        for field in ("quality_weight", "minimum_workout", "maximum_quality",
                      "short_warmup", "long_warmup", "long_threshold"):
            _validate_positive_number(getattr(self, field), field)


ZERO = Decimal("0.0")


@dataclass(frozen=True)
class Workout:
    day: date
    kind: WorkoutType
    training_miles: Decimal = ZERO
    race_miles: Decimal = ZERO
    warmup: Decimal = ZERO
    quality: Decimal = ZERO
    cooldown: Decimal = ZERO
    pace: str | None = None
    details: str = ""
    recent_completed_max: float | None = None
    recent_forecast_max: Decimal | None = None

    @property
    def easy_miles(self) -> Decimal:
        return self.training_miles if self.kind in (WorkoutType.EASY, WorkoutType.LONG_RUN) else ZERO

    @property
    def total_miles(self) -> Decimal:
        return self.training_miles + self.race_miles


@dataclass(frozen=True)
class WorkoutWeek:
    week: int
    week_type: WeekType
    target_training_miles: Decimal
    days: tuple[Workout, ...]
    warnings: tuple[str, ...]

    @property
    def training_miles(self):
        return sum((day.training_miles for day in self.days), ZERO)

    @property
    def race_miles(self):
        return sum((day.race_miles for day in self.days), ZERO)

    @property
    def total_miles(self):
        return self.training_miles + self.race_miles

    @property
    def long_run_miles(self) -> Decimal | None:
        return next((d.training_miles for d in self.days if d.kind == WorkoutType.LONG_RUN), None)

    @property
    def unallocated_miles(self):
        return self.target_training_miles - self.training_miles

    @property
    def feasible(self):
        return self.unallocated_miles == 0


def _decimal(value):
    return Decimal(str(value))


def _units(distance):
    """Floor a nonnegative cap to whole tenths."""
    return int(_decimal(distance) * 10)


def _rule(settings, phase, weeks_left):
    if phase == WeekType.TAPER:
        return settings.final_taper if weeks_left == 1 else settings.early_taper
    if phase == WeekType.RACE:
        return None
    return {WeekType.BUILD: settings.build, WeekType.RECOVERY: settings.recovery,
            WeekType.PEAK: settings.peak}[phase]


def _quality_parts(units, rule, settings):
    miles = Decimal(units) / 10
    if miles < _decimal(settings.minimum_workout):
        return None
    minimum = settings.long_warmup if miles >= _decimal(settings.long_threshold) else settings.short_warmup
    side = int((_decimal(minimum) * 10).to_integral_value(rounding=ROUND_CEILING))
    normal = min(units - 2 * side, _units(settings.maximum_quality))
    quality = int(normal * _decimal(rule.quality_fraction))
    if quality < 1:
        return None
    warmup = (units - quality) // 2
    return tuple(Decimal(x) / 10 for x in (warmup, quality, units - warmup - quality))


def _weighted_split(total, weights, caps, minimum):
    """Allocate integer tenths proportionally, redistributing around fixed bounds."""
    if not weights:
        return {}
    if any(cap < minimum for cap in caps.values()) or total < minimum * len(weights):
        raise InfeasibleSchedule("Daily limits conflict with the reserved mileage per running day.")
    available = min(total, sum(caps.values()))
    if available == sum(caps.values()):
        return caps.copy()

    # Find the common weight multiplier between consecutive lower/upper
    # bounds. Work depends on the number of days, not the number of miles.
    ratios = {day: Fraction(weight) for day, weight in weights.items()}
    bounds = sorted({Fraction(bound) / ratios[d] for d in ratios for bound in (minimum, caps[d])})
    previous = Fraction(0)
    allocated = minimum * len(weights)
    for bound in bounds:
        amounts = {d: min(caps[d], max(minimum, bound * w)) for d, w in ratios.items()}
        new_total = sum(amounts.values())
        if new_total >= available:
            if new_total > allocated:
                scale = previous + (bound - previous) * (available - allocated) / (new_total - allocated)
                amounts = {d: min(caps[d], max(minimum, scale * w)) for d, w in ratios.items()}
            result = {d: int(amount) for d, amount in amounts.items()}
            order = sorted(result, key=lambda d: amounts[d] - result[d], reverse=True)
            for d in order[:available - sum(result.values())]:
                result[d] += 1
            return result
        previous, allocated = bound, new_total
    raise InfeasibleSchedule("Weighted allocation has no feasible solution.")


def _references(day, runs, forecast):
    actual = recent_session_max(runs.completed_sessions, day)
    # A reported weekly long run without a date is recent only when its entire
    # calendar week lies inside the window. Do not assign a fictional date.
    start = runs.first_long_run - timedelta(days=runs.first_long_run.weekday())
    for w in runs.weeks:
        age = (day - start).days - 7 * (w.week - 1)
        if 7 <= age <= 30 and w.completed_miles:
            actual = max(actual or 0, w.completed_miles)
    assumed = max((m for d, m in forecast.items() if 1 <= (day - d).days <= 30), default=None)
    return actual, assumed


def _allocate(days, speed, total, profile, settings, runs, forecast, minimum):
    weights = {d: _decimal(settings.quality_weight) if d in speed else Decimal(1) for d in days}
    limit = profile.non_long_run_limit
    caps = {d: total if limit is None else min(total, _units(limit)) for d in days}
    factor = 1 + _decimal(runs.limits.recent_increase)
    # Check in date order. A fixed cap frees mileage for the other days.
    for _ in range(len(days) + 1):
        split = _weighted_split(total, weights, caps, minimum)
        assumed = dict(forecast)
        for day, units in sorted(split.items()):
            actual, predicted = _references(day, runs, assumed)
            reference = max(_decimal(actual or 0), predicted or ZERO)
            if reference and units > _units(reference * factor):
                caps[day] = _units(reference * factor)
                break
            if not any(s.day == day for s in runs.completed_sessions):
                assumed[day] = Decimal(units) / 10
        else:
            return split
    raise InfeasibleSchedule("Unable to distribute mileage within the recent-session limits.")


def _choose_speed(candidates, maximum, fixed, spacing):
    for count in range(min(maximum, len(candidates)), -1, -1):
        for selection in combinations(candidates, count):
            if all(abs((day - other).days) > spacing for day in selection for other in fixed):
                if all(abs((a - b).days) > spacing for a, b in combinations(selection, 2)):
                    yield selection


def _workout(day, kind, units, week, pace, refs, parts=None):
    miles = Decimal(units) / 10
    if kind == WorkoutType.REST:
        return Workout(day, kind)
    if kind == WorkoutType.RACE:
        return Workout(day, kind, race_miles=miles, pace=workout_pace("Marathon", pace),
                       details="Marathon", recent_completed_max=refs[0], recent_forecast_max=refs[1])
    if parts:
        warmup, quality, cooldown = parts
        # Time-based templates cannot guarantee an exact distance budget.
        details = (f"{warmup} mi easy, {quality} mi {kind.value.lower()} block, "
                   f"{cooldown} mi easy.")
    else:
        warmup = quality = cooldown = ZERO
        options = WORKOUT_BANK[kind.value]
        index = (week.week - 1) % len(options) if week.week_type == WeekType.BUILD else 0
        details = options[index].format(miles=miles)
    return Workout(day, kind, miles, ZERO, warmup, quality, cooldown,
                   workout_pace(kind.value, pace), details, *refs)


def generate_workout_schedule(
    profile: RunnerProfile, mileage: MileagePlan, runs: LongRunPlan, taper: TaperPlan,
    *, settings: WorkoutSettings = WorkoutSettings(),
    preserved: tuple[WorkoutWeek, ...] = (),
    easy_only: frozenset[int] = frozenset(),
) -> tuple[WorkoutWeek, ...]:
    """Schedule a Monday-first calendar. Check feasible before using each week.

    If daily ceilings prohibit full allocation, retain the requested target and
    report the deficit. Never move training past the race to close a deficit.
    """
    calendar = generate_training_calendar(profile, taper_weeks=len(taper.weeks))
    expected = [(w.week, w.week_type) for w in calendar]
    for plan, phases in ((mileage, expected), (runs, expected), (taper, expected[-len(taper.weeks):])):
        if [(w.week, w.week_type) for w in plan.weeks] != phases:
            raise ValueError("Calendars must agree.")
    if DAYS[runs.first_long_run.weekday()] != profile.long_run_day:
        raise ValueError("Regenerate long runs for the selected weekday.")

    start = runs.first_long_run - timedelta(days=runs.first_long_run.weekday())
    race = start + timedelta(weeks=profile.weeks - 1, days=DAYS.index(profile.race_day))
    fixed = {runs.first_long_run + timedelta(weeks=i) for i in range(profile.weeks - 1)}
    if (race - max(fixed)).days <= settings.intervening_days:
        raise InfeasibleSchedule("The last long run conflicts with race day. Review the long-run day.")
    fixed.add(race)
    if settings.intervening_days >= 7:
        raise InfeasibleSchedule("The requested spacing conflicts with weekly long runs.")

    taper_by_week = {w.week: w for w in taper.weeks}
    pace = calculate_marathon_pace(profile.goal_minutes_total)
    forecast = {}
    schedule = list(preserved)
    for past in preserved:
        fixed.update(d.day for d in past.days if d.kind in (WorkoutType.TEMPO, WorkoutType.INTERVAL))
    for week, volume, long_run in zip(calendar, mileage.weeks, runs.weeks):
        if week.week <= len(preserved):
            continue
        offset = week.week - 1
        dates = [start + timedelta(weeks=offset, days=i) for i in range(7)]
        race_week = week.week_type == WeekType.RACE
        long_day = None if race_week else dates[DAYS.index(profile.long_run_day)]
        stage = taper_by_week.get(week.week)
        target = stage.training_miles if stage else Decimal(volume.display_miles)
        distance = stage.long_run_miles if stage else _decimal(long_run.scheduled_miles)
        days = [d for d in dates if DAYS[d.weekday()] in profile.running_days and d != long_day and d < race]
        if long_day:
            capacity = long_run_capacity(target, len(profile.running_days), runs.limits)
            if distance is None or distance <= 0 or distance > capacity:
                raise InfeasibleSchedule(f"Week {week.week}: invalid long-run allocation.")
            if long_run.completed_miles is None:
                forecast[long_day] = distance
        remaining = _units(target - (distance or ZERO))
        minimum = 0 if race_week else int((_decimal(runs.limits.reserve_per_day) * 10)
                                         .to_integral_value(rounding=ROUND_CEILING))
        rule = _rule(settings, week.week_type, profile.weeks - week.week)
        maximum = 0
        if rule and week.week not in easy_only:
            maximum = min(rule.maximums[EXPERIENCE_LEVELS.index(profile.experience)],
                          settings.availability[len(profile.running_days) - 1])
        candidates = [d for d in days if profile.automatic_speed_workouts
                      or DAYS[d.weekday()] in profile.speed_workout_days]
        warnings = []
        # Try alternate placements before reducing the number of speed sessions.
        best = None
        for selection in _choose_speed(candidates, maximum, fixed, settings.intervening_days):
            try:
                split = _allocate(days, selection, remaining, profile, settings, runs, forecast, minimum)
            except InfeasibleSchedule as error:
                if selection:
                    continue
                raise InfeasibleSchedule(f"Week {week.week}: {error}") from error
            parts = {d: _quality_parts(split[d], rule, settings) for d in selection}
            if not all(parts.values()):
                continue
            if best is None or sum(split.values()) > sum(best[0].values()):
                best = split, parts
            if sum(split.values()) == remaining:
                break
        split, parts = best
        fixed.update(parts)
        if len(parts) < len(candidates) and not race_week and not profile.automatic_speed_workouts:
            skipped = ", ".join(DAYS[d.weekday()] for d in candidates if d not in parts)
            warnings.append(f"{skipped}: easy instead of speed due to frequency, spacing or mileage limits.")
        elif profile.automatic_speed_workouts and len(parts) < maximum:
            warnings.append("Fewer speed sessions fit the spacing and mileage requirements.")
        if sum(split.values()) != remaining:
            deficit = Decimal(remaining - sum(split.values())) / 10
            reason = "no selected training days before the race" if race_week and not days else (
                "selected days and distance limits cannot accommodate the target"
            )
            warnings.append(f"Infeasible week: {deficit} training miles unallocated because {reason}.")

        workouts = []
        for day in dates:
            refs = _references(day, runs, forecast)
            if day == race:
                kind, units = WorkoutType.RACE, _units(stage.race_miles)
            elif day == long_day:
                kind, units = WorkoutType.LONG_RUN, _units(distance)
            elif day in parts:
                kind = WorkoutType.TEMPO if day == min(parts) else WorkoutType.INTERVAL
                units = split[day]
            elif split.get(day, 0):
                kind, units = WorkoutType.EASY, split[day]
            else:
                kind, units = WorkoutType.REST, 0
            workout = _workout(day, kind, units, week, pace, refs, parts.get(day))
            workouts.append(workout)
            if day in split and units and not any(s.day == day for s in runs.completed_sessions):
                forecast[day] = workout.training_miles
        schedule.append(WorkoutWeek(week.week, week.week_type, target, tuple(workouts), tuple(warnings)))
    return tuple(schedule)
