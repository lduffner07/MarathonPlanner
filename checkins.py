"""Immutable training reports. Missing weeks are absent, not zero-mile reports."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from math import isfinite

from long_run_planner import CompletedSession
from validation import _validate_integer


class Effort(str, Enum):
    EASY = "easy"
    MANAGEABLE = "manageable"
    DIFFICULT = "difficult"


class Fatigue(str, Enum):
    NORMAL = "normal"
    ELEVATED = "elevated"
    HIGH = "high"


class Health(str, Enum):
    HEALTHY = "healthy"
    ILLNESS = "illness"
    INJURY = "injury"


@dataclass(frozen=True, kw_only=True)
class CheckIn:
    week: int
    actual_mileage: float
    actual_long_run: float | None
    planned_mileage: float
    planned_long_run: float | None
    effort: Effort = Effort.MANAGEABLE
    fatigue: Fatigue = Fatigue.NORMAL
    recovery_successful: bool = True
    recovery_reduction: float | None = None
    health: Health = Health.HEALTHY
    resume_after_review: bool = False
    notes: str = ""
    sessions: tuple[CompletedSession, ...] = ()

    def __post_init__(self):
        _validate_integer(self.week, "Week", 1)
        for label, total, distance in (("Actual", self.actual_mileage, self.actual_long_run),
                                        ("Planned", self.planned_mileage, self.planned_long_run)):
            for value in (total,) if distance is None else (total, distance):
                if type(value) not in (int, float) or not isfinite(value) or value < 0:
                    raise ValueError(f"{label} distances must be finite nonnegative numbers.")
            if distance is not None and distance > total:
                raise ValueError(f"{label} long run exceeds weekly mileage.")
        for field, kind in (("health", Health), ("effort", Effort), ("fatigue", Fatigue)):
            object.__setattr__(self, field, kind(getattr(self, field)))
        if self.recovery_reduction is not None and (
                type(self.recovery_reduction) not in (float, int) or not 0.15 <= self.recovery_reduction < 1):
            raise ValueError("Recovery reduction must be at least 0.15 and below 1.")
        if type(self.recovery_successful) is not bool or type(self.resume_after_review) is not bool:
            raise ValueError("Review and recovery flags must be Boolean.")
        if self.resume_after_review and (self.health != Health.HEALTHY or not self.actual_mileage):
            raise ValueError("Resuming requires a healthy report with updated nonzero training.")
        object.__setattr__(self, "sessions", tuple(self.sessions))
        if any(not isinstance(s, CompletedSession) for s in self.sessions):
            raise ValueError("Invalid completed session.")
        # Distinct activities can have identical dates and distances. The API
        # checks duplicate manual entries before creating this immutable snapshot.
        if sum(Decimal(str(s.miles)) for s in self.sessions) > Decimal(str(self.actual_mileage)):
            raise ValueError("Dated training exceeds completed training mileage.")

    @property
    def tired(self) -> bool:
        return (self.effort == Effort.DIFFICULT or self.fatigue != Fatigue.NORMAL
                or not self.recovery_successful)


def validate_history(reports: tuple[CheckIn, ...], start: date, weeks: int) -> None:
    previous = 0
    for report in reports:
        if report.week <= previous or report.week > weeks:
            raise ValueError("Check-ins must be unique, within the plan, and in increasing week order.")
        first = start + timedelta(weeks=report.week - 1)
        if any(not first <= s.day < first + timedelta(days=7) for s in report.sessions):
            raise ValueError("Workout date outside its reported week.")
        previous = report.week


def review_required(reports: tuple[CheckIn, ...]) -> bool:
    paused = False
    for report in reports:
        if report.health != Health.HEALTHY or report.actual_mileage == 0:
            paused = True
        elif report.resume_after_review:
            paused = False
    return paused
