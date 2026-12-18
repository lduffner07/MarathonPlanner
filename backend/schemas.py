"""The HTTP contract. All distances are miles; numeric times are minutes."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

from checkins import Effort, Fatigue, Health
from training_calendar import WeekType
from workout_scheduler import WorkoutType

Miles = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Experience = Literal["beginner", "intermediate", "advanced"]
Day = Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", allow_inf_nan=False)


class Session(Model):
    day: date
    miles: Miles = Field(gt=0)


class Profile(Model):
    experience: Experience
    starting_mileage: Miles = Field(gt=0)
    desired_peak_mileage: Miles = Field(gt=0)
    current_long_run: Miles = Field(gt=0)
    desired_peak_long_run: Miles = Field(gt=0)
    weeks: StrictInt = Field(ge=4, le=52, description="API planning horizon in weeks.")
    running_days: list[Day] = Field(min_length=1, max_length=7)
    long_run_day: Day
    speed_workout_days: list[Day] = Field(default_factory=list, max_length=7)
    automatic_speed_workouts: StrictBool = False
    non_long_run_limit: Miles | None = Field(None, gt=0)
    race_day: Day
    goal_minutes_total: Miles = Field(gt=0, description="Marathon goal in minutes.")


EXAMPLES = {
    level: {"summary": level.title(), "value": dict(
        experience=level, starting_mileage=start, desired_peak_mileage=peak,
        current_long_run=first, desired_peak_long_run=long, weeks=duration,
        running_days=days, long_run_day="Sunday", race_day="Sunday",
        goal_minutes_total=minutes, automatic_speed_workouts=True,
        start_date="2027-01-04", taper_weeks=3)}
    for level, start, peak, first, long, duration, days, minutes in [
        ("beginner", 20, 40, 6, 16, 18, ["Tuesday", "Thursday", "Saturday", "Sunday"], 240),
        ("intermediate", 35, 55, 10, 20, 16, ["Tuesday", "Wednesday", "Thursday", "Saturday", "Sunday"], 210),
        ("advanced", 50, 65, 16, 22, 16, ["Monday", "Tuesday", "Wednesday", "Thursday", "Saturday", "Sunday"], 180),
    ]
}


class Personalization(Model):
    display_name: str | None = Field(None, max_length=80)
    race_name: str | None = Field(None, max_length=120)
    race_location: str | None = Field(None, max_length=120)
    motivation: str | None = Field(None, max_length=500)


class PlanRequest(Profile, Personalization):
    start_date: date = Field(description="Monday of the first training week.")
    taper_weeks: StrictInt = Field(ge=2, le=3, description="Includes race week.")
    prior_sessions: list[Session] = Field(default_factory=list, max_length=500)


class CheckInRequest(Model):
    week: StrictInt = Field(ge=1)
    actual_mileage: Miles = Field(description="Training only, excluding the race.")
    actual_long_run: Miles | None = Field(description="Zero if missed; null in race week.")
    effort: Effort = Effort.MANAGEABLE
    fatigue: Fatigue = Fatigue.NORMAL
    recovery_successful: StrictBool = True
    recovery_reduction: Miles | None = Field(None, ge=0.15, lt=1, description="Optional reduction for an immediately following recovery week.")
    health: Health = Health.HEALTHY
    resume_after_review: StrictBool = False
    sessions: list[Session] = Field(default_factory=list, max_length=100)
    notes: str = Field("", max_length=4000)


class CheckInSubmission(CheckInRequest):
    activity_ids: list[UUID] | None = Field(None, description="Reviewed training runs in activity-week order.")


class CheckInResponse(CheckInRequest):
    checkin_id: UUID
    planned_mileage: Miles
    planned_long_run: Miles | None
    plan_revision: int


class WarningResponse(Model):
    code: str
    message: str
    week: int | None = None


class WorkoutResponse(Model):
    day: date
    kind: WorkoutType
    training_miles: float
    race_miles: float
    total_miles: float
    easy_miles: float
    warmup: float
    quality: float
    cooldown: float
    pace: str | None
    details: str
    recent_completed_max: float | None
    recent_forecast_max: float | None


class WeekResponse(Model):
    week: int
    week_type: WeekType
    target_training_miles: float
    training_miles: float
    long_run_miles: float | None
    race_miles: float
    total_miles: float
    unallocated_miles: float
    feasible: bool
    warnings: list[str]
    days: list[WorkoutResponse]


class GoalResponse(Model):
    desired: float
    projected: float | None
    scheduled: float | None
    achievable: bool | None


class Summary(Personalization):
    plan_id: UUID
    revision: int
    start_date: date
    experience: Experience
    duration_weeks: int
    requires_review: bool


class PlanResponse(Summary):
    profile: Profile
    taper_weeks: int
    marathon_pace: float
    paces: dict[str, str]
    weekly_goal: GoalResponse
    long_run_goal: GoalResponse
    weeks: list[WeekResponse]
    warnings: list[WarningResponse]
    conflicts: list[WarningResponse]
    prior_sessions: list[Session]
    checkins: list[CheckInResponse]


class Change(Model):
    week: int
    previous_miles: float
    updated_miles: float
    previous_long_run: float | None
    updated_long_run: float | None


class ProposalResponse(Model):
    adjustment_id: UUID
    status: Literal["pending", "accepted", "rejected"]
    original: PlanResponse
    proposed: PlanResponse
    changes: list[Change]
    reasons: list[str]


class RevisionSummary(Model):
    revision_id: UUID
    revision: int
    created_at: datetime
    adjustment_id: UUID | None
    weekly_goal: GoalResponse
    long_run_goal: GoalResponse
    changed_weeks: list[int]
    requires_review: bool


class Problem(Model):
    code: str
    message: str
    fields: list[str] = Field(default_factory=list)


class ActivityInput(Model):
    day: date
    miles: Miles = Field(gt=0, le=10000)
    duration_seconds: StrictInt | None = Field(None, gt=0, le=2147483647)
    kind: Literal["Easy", "Long Run", "Tempo", "Interval", "Recovery", "Race", "Other"]
    scheduled_day: date | None = None
    effort: Literal["Easy", "Moderate", "Hard", "Very Hard"] | None = None
    feeling: Literal["Great", "Good", "Okay", "Poor"] | None = None
    notes: str = Field("", max_length=4000)


    @field_validator("day", "scheduled_day", mode="before")
    @classmethod
    def calendar_dates(cls, value):
        if value is not None and not isinstance(value, date):
            if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
                raise ValueError("Use a calendar date in YYYY-MM-DD format.")
        return value


class ActivityResponse(ActivityInput):
    id: UUID
    plan_id: UUID
    week: int
    average_pace_seconds: float | None
    scheduled_revision: int | None
    scheduled: WorkoutResponse | None
    created_at: datetime
    updated_at: datetime


class ActivityWeek(Model):
    week: int
    finalized: bool
    locked: bool
    training_miles: float | None
    race_miles: float | None
    longest: float | None
    count: int | None
    average_pace_seconds: float | None
    activities: list[ActivityResponse]
    skipped: list[date]
    sessions: list[Session]
