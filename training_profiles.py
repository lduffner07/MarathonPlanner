"""Runner inputs only. Training rules for each experience level belong separately."""

from dataclasses import dataclass

from validation import DAYS, _validate_choice, _validate_integer, _validate_positive_number


EXPERIENCE_LEVELS = ("beginner", "intermediate", "advanced")


def _validate_days(days, name):
    """Copy an ordered selection so later changes to an input list cannot affect it."""
    if not isinstance(days, (list, tuple)):
        raise TypeError(f"{name} must be a list or tuple of weekdays.")
    for day in days:
        _validate_choice(day, name, DAYS)
    if len(set(days)) != len(days):
        raise ValueError(f"{name} cannot contain duplicate days.")
    return tuple(days)


@dataclass(frozen=True, kw_only=True)
class RunnerProfile:
    """Distances are in miles. Goal time is in total minutes, including fractions."""

    experience: str
    starting_mileage: float
    desired_peak_mileage: float
    current_long_run: float
    desired_peak_long_run: float
    weeks: int
    running_days: tuple[str, ...] | list[str]
    long_run_day: str
    race_day: str
    goal_minutes_total: float
    speed_workout_days: tuple[str, ...] | list[str] = ()

    automatic_speed_workouts: bool = False
    non_long_run_limit: float | None = None

    def __post_init__(self):
        if not isinstance(self.automatic_speed_workouts, bool):
            raise TypeError("Automatic scheduling must be a Boolean.")
        if self.non_long_run_limit is not None:
            _validate_positive_number(self.non_long_run_limit, "Non-long-run limit")
        _validate_choice(self.experience, "experience level", EXPERIENCE_LEVELS)
        _validate_integer(self.weeks, "Training weeks", 4)
        _validate_positive_number(self.goal_minutes_total, "Marathon goal time")
        _validate_positive_number(self.starting_mileage, "Starting mileage")
        _validate_positive_number(self.desired_peak_mileage, "Desired peak mileage")
        _validate_positive_number(self.current_long_run, "Current long run")
        _validate_positive_number(self.desired_peak_long_run, "Desired peak long run")

        if self.desired_peak_mileage < self.starting_mileage:
            raise ValueError("Peak mileage cannot be below starting mileage.")
        if self.current_long_run > self.starting_mileage:
            raise ValueError("Current long run cannot exceed starting mileage.")
        if self.desired_peak_long_run > self.desired_peak_mileage:
            raise ValueError("Peak long run cannot exceed peak mileage.")
        if self.desired_peak_long_run < self.current_long_run:
            raise ValueError("Peak long run cannot be below the current long run.")

        running = _validate_days(self.running_days, "Running days")
        speed = _validate_days(self.speed_workout_days, "Speed workout days")
        if speed and self.automatic_speed_workouts:
            raise ValueError("Choose automatic scheduling or preferred speed days, not both.")
        if not running:
            raise ValueError("Select at least one running day.")
        _validate_choice(self.long_run_day, "long-run day", running)
        # Race day is a one-time event and may differ from normal availability.
        _validate_choice(self.race_day, "race day", DAYS)
        for day in speed:
            if day not in running:
                raise ValueError(f"Speed workout day {day} must be a running day.")
            if day == self.long_run_day:
                raise ValueError("Speed workouts and the long run cannot share a day.")

        # Frozen dataclasses allow this initialization step before use.
        object.__setattr__(self, "running_days", running)
        object.__setattr__(self, "speed_workout_days", speed)
