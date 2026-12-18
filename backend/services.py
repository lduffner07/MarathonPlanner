"""Translate API requests into domain calls and manage revision decisions."""
from datetime import timezone
from uuid import UUID

from checkins import CheckIn, review_required
from long_run_planner import CompletedSession
from training_adjustments import propose_adjustment, validate_checkin
from training_plan import TrainingPlan, generate_training_plan
from training_profiles import RunnerProfile

from . import activities, schemas as api
from .repository import Conflict, SQLRepository, Record, Recorded, goals


def create(repo: SQLRepository, request: api.PlanRequest) -> Record:
    profile = RunnerProfile(**request.model_dump(include=set(api.Profile.model_fields)))
    sessions = tuple(CompletedSession(s.day, s.miles) for s in request.prior_sessions)
    plan = generate_training_plan(profile, start_date=request.start_date,
                                  taper_weeks=request.taper_weeks, prior_sessions=sessions)
    return repo.create(plan, **request.model_dump(include=set(api.Personalization.model_fields)))


def summary(record: Record, plan: TrainingPlan) -> api.Summary:
    return api.Summary(**record.metadata, plan_id=record.id, revision=plan.revision, start_date=plan.start_date,
                       experience=plan.profile.experience, duration_weeks=plan.profile.weeks,
                       requires_review=plan.requires_review or review_required(tuple(r.report for r in record.checkins)))


def checkin_response(entry: Recorded) -> api.CheckInResponse:
    return api.CheckInResponse(**vars(entry.report), checkin_id=entry.id, plan_revision=entry.revision)


def response(record: Record, plan: TrainingPlan) -> api.PlanResponse:
    return api.PlanResponse(**summary(record, plan).model_dump(), profile=plan.profile,
        taper_weeks=plan.taper_weeks, marathon_pace=plan.marathon_pace, paces=plan.paces,
        weekly_goal=plan.weekly_goal, long_run_goal=plan.long_run_goal, weeks=plan.weeks,
        warnings=plan.warnings, conflicts=plan.conflicts, prior_sessions=plan.prior_sessions,
        checkins=[checkin_response(c) for c in record.checkins])


def record_checkin(repo: SQLRepository, record: Record, data: api.CheckInSubmission) -> Recorded:
    if data.week > len(record.active.weeks):
        raise ValueError("Check-in week outside the training plan.")
    if record.checkins and data.week <= record.checkins[-1].report.week:
        raise Conflict("Duplicate or out-of-order check-in. Submit a later week.")
    week = record.active.weeks[data.week - 1]
    report = CheckIn(**data.model_dump(exclude={"sessions", "activity_ids"}),
                     sessions=tuple(CompletedSession(s.day, s.miles) for s in activities.snapshot(repo, record, data)),
                     planned_mileage=float(week.training_miles),
                     planned_long_run=float(week.long_run_miles) if week.long_run_miles is not None else None)
    validate_checkin(record.active, tuple(c.report for c in record.checkins), report)
    entry = Recorded(report, record.active.revision)
    repo.add_checkin(record.id, entry)
    return entry


def propose(repo: SQLRepository, record: Record) -> api.ProposalResponse:
    if len(record.active.history) >= len(record.checkins):
        raise Conflict("Record a new check-in before requesting another adjustment.")
    adjustment = propose_adjustment(record.active, tuple(c.report for c in record.checkins))
    key = repo.add_proposal(record, adjustment)
    result = api.ProposalResponse(adjustment_id=key, status="pending",
                                  original=response(record, adjustment.original),
                                  proposed=response(record, adjustment.proposed),
                                  changes=adjustment.changes, reasons=adjustment.reasons)
    return result


def list_plans(repo: SQLRepository) -> list[api.Summary]:
    return [api.Summary(**api.Personalization.model_validate(row).model_dump(), plan_id=row.id, revision=rev.revision, start_date=row.start_date,
                        experience=profile.experience, duration_weeks=profile.weeks,
                        requires_review=rev.requires_review or review_required(
                            tuple(c.report for c in repo.checkins(row.id))))
            for row, profile, rev in repo.list()]


def revisions(repo: SQLRepository, key: UUID) -> list[api.RevisionSummary]:
    profile, rows = repo.revisions(key)
    summaries = []
    for rev, adjustment_id in rows:
        weekly, long_run = goals(profile, rev)
        # SQLite drops the timezone flag. All revision timestamps are written in UTC.
        created = rev.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        summaries.append(api.RevisionSummary(
            revision_id=rev.id, revision=rev.revision, created_at=created, adjustment_id=adjustment_id,
            weekly_goal=weekly, long_run_goal=long_run, changed_weeks=rev.changed_weeks,
            requires_review=rev.requires_review))
    return summaries
