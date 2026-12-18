"""SQLAlchemy persistence. The request owns the transaction, never a helper."""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from checkins import CheckIn
from long_run_planner import CompletedSession
from training_adjustments import Adjustment, WeekChange
from training_calendar import WeekType
from training_plan import Goal, Notice, TrainingPlan
from training_profiles import RunnerProfile
from workout_scheduler import Workout, WorkoutType, WorkoutWeek

from .models import (CheckinRow, PlanRow, ProfileRow, ProposalRow, RevisionRow,
                     SessionRow, WeekRow, WorkoutRow)


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


@dataclass(frozen=True)
class Recorded:
    report: CheckIn
    revision: int
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class Record:
    active: TrainingPlan
    id: UUID = field(default_factory=uuid4)
    checkins: tuple[Recorded, ...] = ()
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Snapshot:
    """A proposal must survive a restart without rerunning the algorithms."""
    proposed: TrainingPlan
    changes: tuple[WeekChange, ...]
    reasons: tuple[str, ...]


snapshot_codec = TypeAdapter(Snapshot)


def _sessions(rows: list[SessionRow]) -> tuple[CompletedSession, ...]:
    return tuple(CompletedSession(s.day, s.miles) for s in rows)


def _session_rows(key: UUID, sessions: tuple[CompletedSession, ...]) -> list[SessionRow]:
    return [SessionRow(plan_id=key, position=i, day=s.day, miles=s.miles)
            for i, s in enumerate(sessions)]


def _revision(key: UUID, plan: TrainingPlan, changes: tuple[WeekChange, ...] = ()) -> RevisionRow:
    return RevisionRow(
        id=uuid4(), plan_id=key, revision=plan.revision, created_at=datetime.now(timezone.utc),
        report_count=len(plan.history), changed_weeks=[c.week for c in changes],
        projected_peak_mileage=plan.weekly_goal.projected, scheduled_peak_mileage=plan.weekly_goal.scheduled,
        projected_peak_long_run=plan.long_run_goal.projected, scheduled_peak_long_run=plan.long_run_goal.scheduled,
        requires_review=plan.requires_review, warnings=[asdict(n) for n in plan.warnings],
        weeks=[WeekRow(week=w.week, week_type=w.week_type.value, target_training_miles=w.target_training_miles,
                       warnings=list(w.warnings), days=[WorkoutRow(**vars(d)) for d in w.days])
               for w in plan.weeks],
    )


def workout(d: WorkoutRow) -> Workout:
    return Workout(d.day, WorkoutType(d.kind), d.training_miles, d.race_miles, d.warmup,
                   d.quality, d.cooldown, d.pace, d.details, d.recent_completed_max,
                   d.recent_forecast_max)


def _week(row: WeekRow) -> WorkoutWeek:
    days = tuple(workout(d) for d in row.days)
    return WorkoutWeek(row.week, WeekType(row.week_type), row.target_training_miles, days, tuple(row.warnings))


def goals(profile: ProfileRow, rev: RevisionRow) -> tuple[Goal, Goal]:
    return (Goal(profile.desired_peak_mileage, rev.projected_peak_mileage, rev.scheduled_peak_mileage),
            Goal(profile.desired_peak_long_run, rev.projected_peak_long_run, rev.scheduled_peak_long_run))


class SQLRepository:
    def __init__(self, session: Session, *, writing: bool = False):
        self.session = session
        self.writing = writing

    def create(self, plan: TrainingPlan, **metadata) -> Record:
        record = Record(plan, metadata=metadata)
        self.session.add(PlanRow(id=record.id, **metadata, start_date=plan.start_date, taper_weeks=plan.taper_weeks,
                                marathon_pace=plan.marathon_pace, paces=plan.paces,
                                profile=ProfileRow(**vars(plan.profile)),
                                revisions=[_revision(record.id, plan)]))
        self.session.flush()
        self.session.add_all(_session_rows(record.id, plan.prior_sessions))
        return record

    def _plan(self, key: UUID) -> PlanRow:
        stmt = select(PlanRow).where(PlanRow.id == key)
        if self.writing:
            stmt = stmt.with_for_update()  # SQLite reserves the writer at transaction start.
        row = self.session.scalar(stmt)
        if row is None:
            raise NotFound("Plan not found.")
        return row

    def checkins(self, key: UUID) -> tuple[Recorded, ...]:
        stmt = (select(CheckinRow).where(CheckinRow.plan_id == key).order_by(CheckinRow.week)
                .options(selectinload(CheckinRow.sessions)))
        result = []
        for row in self.session.scalars(stmt):
            fields = {k: getattr(row, k) for k in CheckIn.__dataclass_fields__ if k != "sessions"}
            result.append(Recorded(CheckIn(**fields, sessions=_sessions(row.sessions)), row.revision, row.id))
        return tuple(result)

    def get(self, key: UUID) -> Record:
        row = self._plan(key)
        rev = self.session.scalar(
            select(RevisionRow).where(RevisionRow.plan_id == key).order_by(RevisionRow.revision.desc())
            .limit(1).options(selectinload(RevisionRow.weeks).selectinload(WeekRow.days)))
        profile = RunnerProfile(**{k: getattr(row.profile, k) for k in RunnerProfile.__dataclass_fields__})
        recorded = self.checkins(key)
        prior = self.session.scalars(select(SessionRow).where(
            SessionRow.plan_id == key, SessionRow.checkin_id.is_(None)).order_by(SessionRow.position)).all()
        plan = TrainingPlan(
            profile, row.start_date, row.taper_weeks, row.marathon_pace, row.paces,
            tuple(_week(w) for w in rev.weeks), *goals(row.profile, rev),
            tuple(Notice(**warning) for warning in rev.warnings),
            tuple(entry.report for entry in recorded[:rev.report_count]), _sessions(prior),
            rev.revision, rev.requires_review)
        return Record(plan, key, recorded, {k: getattr(row, k) for k in (
            "display_name", "race_name", "race_location", "motivation")})

    def list(self):
        """Get only the latest metadata for each plan, without loading workouts."""
        latest = (select(RevisionRow.plan_id, func.max(RevisionRow.revision).label("number"))
                  .group_by(RevisionRow.plan_id).subquery())
        return self.session.execute(
            select(PlanRow, ProfileRow, RevisionRow).join(ProfileRow, ProfileRow.plan_id == PlanRow.id)
            .join(latest, latest.c.plan_id == PlanRow.id)
            .join(RevisionRow, (RevisionRow.plan_id == PlanRow.id) & (RevisionRow.revision == latest.c.number))
            .order_by(RevisionRow.created_at)).all()

    def revisions(self, key: UUID):
        profile = self._plan(key).profile
        stmt = (select(RevisionRow, ProposalRow.id)
                .outerjoin(ProposalRow, (ProposalRow.plan_id == RevisionRow.plan_id) &
                           (ProposalRow.accepted_revision == RevisionRow.revision))
                .where(RevisionRow.plan_id == key).order_by(RevisionRow.revision))
        return profile, self.session.execute(stmt).all()

    def add_checkin(self, key: UUID, entry: Recorded) -> None:
        fields = vars(entry.report).copy()
        sessions = fields.pop("sessions")
        self.session.add(CheckinRow(id=entry.id, plan_id=key, revision=entry.revision, **fields,
                                    sessions=_session_rows(key, sessions)))
        self.session.flush()

    def add_proposal(self, record: Record, change: Adjustment) -> UUID:
        key = uuid4()
        snapshot = Snapshot(change.proposed, change.changes, change.reasons)
        self.session.add(ProposalRow(id=key, plan_id=record.id, status="pending",
                                     base_revision=record.active.revision, report_count=len(record.checkins),
                                     snapshot=snapshot_codec.dump_python(snapshot, mode="json")))
        return key

    def decide(self, record: Record, key: UUID, accept: bool) -> TrainingPlan:
        proposal = self.session.get(ProposalRow, key)
        if proposal is None or proposal.plan_id != record.id:
            raise NotFound("Adjustment not found.")
        if proposal.status != "pending":
            raise Conflict(f"Adjustment already {proposal.status}.")
        if (proposal.base_revision != record.active.revision or
                proposal.report_count != len(record.checkins)):
            raise Conflict("Stale adjustment. Generate a new proposal for the current check-ins.")
        plan = record.active
        if accept:
            snapshot = snapshot_codec.validate_python(proposal.snapshot)
            plan = snapshot.proposed
            if plan.revision != record.active.revision + 1 or plan.history != tuple(c.report for c in record.checkins):
                raise Conflict("Proposal does not match the current revision or training history.")
            self.session.add(_revision(record.id, plan, snapshot.changes))
            # Insert parent and all workouts before linking the accepted proposal.
            self.session.flush()
        result = self.session.execute(update(ProposalRow).where(
            ProposalRow.id == key, ProposalRow.status == "pending").values(
                status="accepted" if accept else "rejected",
                accepted_revision=plan.revision if accept else None))
        if result.rowcount != 1:
            raise Conflict("Adjustment has already been decided.")
        return plan

    def delete(self, key: UUID) -> None:
        if not self.session.execute(delete(PlanRow).where(PlanRow.id == key)).rowcount:
            raise NotFound("Plan not found.")
