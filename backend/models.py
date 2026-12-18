"""SQLAlchemy mappings. IDs are UUIDs except for plan-local composite keys."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class PlanRow(Base):
    __tablename__ = "training_plans"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    display_name: Mapped[str | None]
    race_name: Mapped[str | None]
    race_location: Mapped[str | None]
    motivation: Mapped[str | None]
    start_date: Mapped[date]
    taper_weeks: Mapped[int]
    marathon_pace: Mapped[float]
    paces: Mapped[dict] = mapped_column(JSON)
    profile: Mapped["ProfileRow"] = relationship(passive_deletes="all")
    revisions: Mapped[list["RevisionRow"]] = relationship(order_by="RevisionRow.revision", passive_deletes="all")
    __table_args__ = (CheckConstraint("taper_weeks IN (2, 3)"),)


class ProfileRow(Base):
    __tablename__ = "runner_profiles"
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("training_plans.id", ondelete="CASCADE"), primary_key=True)
    experience: Mapped[str]
    starting_mileage: Mapped[float]
    desired_peak_mileage: Mapped[float]
    current_long_run: Mapped[float]
    desired_peak_long_run: Mapped[float]
    weeks: Mapped[int]
    running_days: Mapped[list] = mapped_column(JSON)
    long_run_day: Mapped[str]
    speed_workout_days: Mapped[list] = mapped_column(JSON)
    automatic_speed_workouts: Mapped[bool]
    non_long_run_limit: Mapped[float | None]
    race_day: Mapped[str]
    goal_minutes_total: Mapped[float]
    __table_args__ = (
        CheckConstraint("weeks >= 4 AND goal_minutes_total > 0"),
        CheckConstraint("starting_mileage > 0 AND desired_peak_mileage >= starting_mileage"),
        CheckConstraint("current_long_run > 0 AND desired_peak_long_run >= current_long_run"),
        CheckConstraint("current_long_run <= starting_mileage AND desired_peak_long_run <= desired_peak_mileage"),
    )


class RevisionRow(Base):
    __tablename__ = "plan_revisions"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("training_plans.id", ondelete="CASCADE"))
    revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report_count: Mapped[int]
    projected_peak_mileage: Mapped[float | None]
    scheduled_peak_mileage: Mapped[float | None]
    projected_peak_long_run: Mapped[float | None]
    scheduled_peak_long_run: Mapped[float | None]
    requires_review: Mapped[bool]
    warnings: Mapped[list] = mapped_column(JSON)
    changed_weeks: Mapped[list] = mapped_column(JSON)
    weeks: Mapped[list["WeekRow"]] = relationship(order_by="WeekRow.week", passive_deletes="all")
    __table_args__ = (UniqueConstraint("plan_id", "revision"),
                      CheckConstraint("revision >= 1 AND report_count >= 0"))


class WeekRow(Base):
    __tablename__ = "training_weeks"
    plan_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    week: Mapped[int] = mapped_column(primary_key=True)
    week_type: Mapped[str]
    target_training_miles: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    warnings: Mapped[list] = mapped_column(JSON)
    days: Mapped[list["WorkoutRow"]] = relationship(order_by="WorkoutRow.day", passive_deletes="all")
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "revision"], ["plan_revisions.plan_id", "plan_revisions.revision"],
                             ondelete="CASCADE"),
        CheckConstraint("week >= 1 AND target_training_miles >= 0"),
    )


def week_reference():
    return ForeignKeyConstraint(["plan_id", "revision", "week"],
                                ["training_weeks.plan_id", "training_weeks.revision", "training_weeks.week"],
                                ondelete="CASCADE")


class WorkoutRow(Base):
    __tablename__ = "daily_workouts"
    plan_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    week: Mapped[int]
    day: Mapped[date] = mapped_column(primary_key=True)
    kind: Mapped[str]
    training_miles: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    race_miles: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    warmup: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    quality: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    cooldown: Mapped[Decimal] = mapped_column(Numeric(14, 1))
    pace: Mapped[str | None]
    details: Mapped[str]
    recent_completed_max: Mapped[float | None]
    recent_forecast_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 1))
    __table_args__ = (
        week_reference(), Index("ix_workouts_week", "plan_id", "revision", "week"),
        CheckConstraint("training_miles >= 0 AND race_miles >= 0 AND warmup >= 0 AND quality >= 0 AND cooldown >= 0"),
    )


class CheckinRow(Base):
    __tablename__ = "check_ins"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    plan_id: Mapped[UUID]
    revision: Mapped[int]
    week: Mapped[int]
    planned_mileage: Mapped[float]
    actual_mileage: Mapped[float]
    planned_long_run: Mapped[float | None]
    actual_long_run: Mapped[float | None]
    effort: Mapped[str]
    fatigue: Mapped[str]
    recovery_successful: Mapped[bool]
    recovery_reduction: Mapped[float | None]
    health: Mapped[str]
    resume_after_review: Mapped[bool]
    notes: Mapped[str]
    sessions: Mapped[list["SessionRow"]] = relationship(order_by="SessionRow.position", passive_deletes="all")
    __table_args__ = (
        week_reference(), UniqueConstraint("plan_id", "week"), UniqueConstraint("plan_id", "id"),
        CheckConstraint("actual_mileage >= 0 AND planned_mileage >= 0"),
        CheckConstraint("actual_long_run IS NULL OR actual_long_run BETWEEN 0 AND actual_mileage"),
    )


class SessionRow(Base):
    __tablename__ = "completed_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("training_plans.id", ondelete="CASCADE"))
    checkin_id: Mapped[UUID | None]
    position: Mapped[int]
    day: Mapped[date]
    miles: Mapped[float]
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "checkin_id"], ["check_ins.plan_id", "check_ins.id"], ondelete="CASCADE"),
        UniqueConstraint("plan_id", "checkin_id", "position"),
        Index("ix_sessions_history", "plan_id", "day"), CheckConstraint("miles > 0 AND position >= 0"),
    )


class ProposalRow(Base):
    __tablename__ = "adjustment_proposals"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    plan_id: Mapped[UUID]
    base_revision: Mapped[int]
    report_count: Mapped[int]
    status: Mapped[str]
    accepted_revision: Mapped[int | None]
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "base_revision"], ["plan_revisions.plan_id", "plan_revisions.revision"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["plan_id", "accepted_revision"], ["plan_revisions.plan_id", "plan_revisions.revision"],
                             ondelete="CASCADE"),
        UniqueConstraint("plan_id", "accepted_revision"),
        Index("ix_proposals_base", "plan_id", "base_revision"),
        CheckConstraint("report_count > 0"),
        CheckConstraint("(status IN ('pending','rejected') AND accepted_revision IS NULL) OR "
                        "(status = 'accepted' AND accepted_revision IS NOT NULL AND accepted_revision = base_revision + 1)"),
    )


class ActivityRow(Base):
    """Editable log. A linked workout always belongs to the same plan and revision."""
    __tablename__ = "activities"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("training_plans.id", ondelete="CASCADE"))
    day: Mapped[date]
    miles: Mapped[float]
    duration_seconds: Mapped[int | None]
    kind: Mapped[str]
    scheduled_day: Mapped[date | None]
    scheduled_revision: Mapped[int | None]
    effort: Mapped[str | None]
    feeling: Mapped[str | None]
    notes: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "scheduled_revision", "scheduled_day"],
                             ["daily_workouts.plan_id", "daily_workouts.revision", "daily_workouts.day"],
                             ondelete="CASCADE"),
        CheckConstraint("(scheduled_day IS NULL) = (scheduled_revision IS NULL)"),
        CheckConstraint("miles > 0 AND (duration_seconds IS NULL OR duration_seconds > 0)"),
        Index("ix_activity_date", "plan_id", "day"),
        Index("ix_activity_schedule", "plan_id", "scheduled_day"),
    )


class SkipRow(Base):
    __tablename__ = "skipped_workouts"
    plan_id: Mapped[UUID] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    revision: Mapped[int]
    __table_args__ = (
        ForeignKeyConstraint(["plan_id", "revision", "day"],
                             ["daily_workouts.plan_id", "daily_workouts.revision", "daily_workouts.day"],
                             ondelete="CASCADE"),
    )
