"""Translate API requests into domain calls and manage revision decisions."""
from uuid import UUID

from checkins import CheckIn, review_required
from long_run_planner import CompletedSession
from training_adjustments import propose_adjustment, validate_checkin
from training_plan import TrainingPlan, generate_training_plan
from training_profiles import RunnerProfile

from . import schemas as api
from .repository import Conflict, MemoryRepository, NotFound, Proposal, Record, Recorded, Revision


def create(repo: MemoryRepository, request: api.PlanRequest) -> Record:
    profile = RunnerProfile(**request.model_dump(exclude={"start_date", "taper_weeks", "prior_sessions"}))
    sessions = tuple(CompletedSession(s.day, s.miles) for s in request.prior_sessions)
    plan = generate_training_plan(profile, start_date=request.start_date,
                                  taper_weeks=request.taper_weeks, prior_sessions=sessions)
    return repo.create(plan)


def summary(record: Record, plan: TrainingPlan) -> api.Summary:
    return api.Summary(plan_id=record.id, revision=plan.revision, start_date=plan.start_date,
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


def record_checkin(record: Record, data: api.CheckInRequest) -> Recorded:
    if data.week > len(record.active.weeks):
        raise ValueError("Check-in week outside the training plan.")
    if record.checkins and data.week <= record.checkins[-1].report.week:
        raise Conflict("Duplicate or out-of-order check-in. Submit a later week.")
    week = record.active.weeks[data.week - 1]
    report = CheckIn(**data.model_dump(exclude={"sessions"}),
                     sessions=tuple(CompletedSession(s.day, s.miles) for s in data.sessions),
                     planned_mileage=float(week.training_miles),
                     planned_long_run=float(week.long_run_miles) if week.long_run_miles is not None else None)
    validate_checkin(record.active, tuple(c.report for c in record.checkins), report)
    entry = Recorded(report, record.active.revision)
    record.checkins.append(entry)
    return entry


def propose(record: Record) -> api.ProposalResponse:
    if len(record.active.history) >= len(record.checkins):
        raise Conflict("Record a new check-in before requesting another adjustment.")
    adjustment = propose_adjustment(record.active, tuple(c.report for c in record.checkins))
    proposal = Proposal(adjustment, len(record.checkins))
    result = api.ProposalResponse(adjustment_id=proposal.id, status=proposal.status,
                                  original=response(record, adjustment.original),
                                  proposed=response(record, adjustment.proposed),
                                  changes=adjustment.changes, reasons=adjustment.reasons)
    record.proposals[proposal.id] = proposal
    return result


def decide(record: Record, key: UUID, accept: bool) -> api.PlanResponse:
    if key not in record.proposals:
        raise NotFound("Adjustment not found.")
    proposal = record.proposals[key]
    if proposal.status != "pending":
        raise Conflict(f"Adjustment already {proposal.status}.")
    change = proposal.adjustment
    if record.active.revision != change.original.revision or proposal.report_count != len(record.checkins):
        raise Conflict("Stale adjustment. Generate a new proposal for the current check-ins.")
    plan = change.decide(accept)
    output = response(record, plan)
    if accept:
        record.revisions.append(Revision(plan, key, tuple(c.week for c in change.changes)))
    proposal.status = "accepted" if accept else "rejected"
    return output


def revision_summary(item: Revision) -> api.RevisionSummary:
    return api.RevisionSummary(revision_id=item.id, revision=item.plan.revision, created_at=item.created_at,
                               adjustment_id=item.adjustment_id, weekly_goal=item.plan.weekly_goal,
                               long_run_goal=item.plan.long_run_goal, changed_weeks=item.changed_weeks,
                               requires_review=item.plan.requires_review)
