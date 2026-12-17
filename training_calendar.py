"""Plan week types without assigning mileage or choosing a taper for the runner."""

from dataclasses import dataclass
from enum import Enum

from training_profiles import RunnerProfile
from validation import _validate_integer


class WeekType(str, Enum):
    BUILD = "build"
    RECOVERY = "recovery"
    PEAK = "peak"
    TAPER = "taper"
    RACE = "race"


@dataclass(frozen=True)
class TrainingWeek:
    week: int
    week_type: WeekType
    race_day: str | None = None


CYCLE_WEEKS = 4  # Three build slots followed by one recovery.


def generate_training_calendar(
    profile: RunnerProfile, *, taper_weeks: int
) -> tuple[TrainingWeek, ...]:
    """Count race week inside the requested two- or three-week taper.

    Reserve a peak immediately before taper after at least one full cycle.
    Move a conflicting recovery earlier so peak is never a fourth loading week.
    Build slots do not require mileage increases.
    """
    _validate_integer(taper_weeks, "Taper weeks", 2)
    if taper_weeks > 3:
        raise ValueError("Taper must be two or three weeks including race week.")

    before_taper = profile.weeks - taper_weeks
    peak_week = before_taper if before_taper > CYCLE_WEEKS else None
    recoveries = set(range(CYCLE_WEEKS, before_taper + 1, CYCLE_WEEKS))
    if peak_week in recoveries:
        recoveries.remove(peak_week)
        recoveries.add(peak_week - 1)

    calendar = []
    for week in range(1, profile.weeks + 1):
        if week == profile.weeks:
            calendar.append(TrainingWeek(week, WeekType.RACE, profile.race_day))
            continue
        if week > before_taper:
            phase = WeekType.TAPER
        elif week == peak_week:
            phase = WeekType.PEAK
        elif week in recoveries:
            phase = WeekType.RECOVERY
        else:
            phase = WeekType.BUILD
        calendar.append(TrainingWeek(week, phase))

    return tuple(calendar)
