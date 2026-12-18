from dataclasses import asdict
from datetime import date
from sqlalchemy import select
from typing import Annotated, Iterator
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request, Response

from sqlalchemy.exc import IntegrityError

from long_run_planner import DEFAULT_LIMITS as LONG
from mileage_planner import DEFAULT_LIMITS as WEEKLY
from taper_planner import TaperSettings
from training_profiles import EXPERIENCE_LEVELS
from validation import DAYS
from workout_scheduler import WorkoutSettings, WorkoutType

from . import activities, schemas as api, services
from .models import ProposalRow
from .repository import snapshot_codec
from .repository import SQLRepository, Conflict, NotFound


def repository(request: Request) -> Iterator[SQLRepository]:
    """Commit before sending a successful response. Roll back on any error."""
    writing = request.method in ("POST", "PUT", "DELETE")
    try:
        with request.app.state.sessions.begin() as session:
            session.connection(execution_options={"plan_write": writing})
            yield SQLRepository(session, writing=writing)
    except IntegrityError as exc:
        raise Conflict("Database constraint conflict. Refresh the plan and try again.") from exc


Repo = Annotated[SQLRepository, Depends(repository, scope="function")]
router = APIRouter(prefix="/api/v1", responses={code: {"model": api.Problem}
                                              for code in (404, 409, 422, 500)})


@router.get("/training-options")
def training_options() -> dict:
    """Planning defaults are configurable engine settings, not medical guarantees."""
    return dict(experience_levels=EXPERIENCE_LEVELS, weekdays=DAYS, taper_weeks=[2, 3],
                workout_types=[w.value for w in WorkoutType], recovery_reduction=0.15,
                weekly_limits=WEEKLY, long_run_limits=LONG, taper=asdict(TaperSettings()),
                workouts=asdict(WorkoutSettings()))


@router.post("/plans", status_code=201)
def create_plan(repo: Repo, data: Annotated[api.PlanRequest, Body(openapi_examples=api.EXAMPLES)]) -> api.PlanResponse:
    """Create a Monday-first schedule. Review conflicts and unallocated miles before use."""
    record = services.create(repo, data)
    return services.response(record, record.active)


@router.get("/plans")
def list_plans(repo: Repo) -> list[api.Summary]:
    """List saved training plans."""
    return services.list_plans(repo)


@router.get("/plans/{plan_id}")
def get_plan(plan_id: UUID, repo: Repo) -> api.PlanResponse:
    """Return the active revision and all recorded check-ins."""
    record = repo.get(plan_id)
    return services.response(record, record.active)


@router.get("/plans/{plan_id}/weeks/{week_number}")
def get_week(plan_id: UUID, week_number: int, repo: Repo) -> api.WeekResponse:
    """Get a single training week, numbered from one."""
    plan = repo.get(plan_id).active
    if not 1 <= week_number <= len(plan.weeks):
        raise NotFound("Week outside this plan.")
    return api.WeekResponse.model_validate(plan.weeks[week_number - 1])


@router.post("/plans/{plan_id}/checkins", status_code=201)
def record_checkin(plan_id: UUID, data: Annotated[api.CheckInSubmission, Body(openapi_examples={
    "build": {"summary": "Ordinary build week", "value": {
        "week": 1, "actual_mileage": 30, "actual_long_run": 8, "effort": "manageable",
        "fatigue": "normal", "health": "healthy"}},
})], repo: Repo) -> api.CheckInResponse:
    """Log actual miles in chronological order. Planned values come from the active revision."""
    record = repo.get(plan_id)
    return services.checkin_response(services.record_checkin(repo, record, data))


@router.get("/plans/{plan_id}/checkins")
def list_checkins(plan_id: UUID, repo: Repo) -> list[api.CheckInResponse]:
    """Missing weeks are omitted. Zero mileage is an explicit report."""
    record = repo.get(plan_id)
    return [services.checkin_response(c) for c in record.checkins]


@router.post("/plans/{plan_id}/adjustments", status_code=201)
def propose_adjustment(plan_id: UUID, repo: Repo) -> api.ProposalResponse:
    """Compare the proposed schedule with the active one without replacing it."""
    record = repo.get(plan_id)
    return services.propose(repo, record)


@router.post("/plans/{plan_id}/adjustments/{adjustment_id}/accept")
def accept(plan_id: UUID, adjustment_id: UUID, repo: Repo) -> api.PlanResponse:
    """Activate a current proposal and save the revision."""
    record = repo.get(plan_id)
    return services.response(record, repo.decide(record, adjustment_id, True))


@router.post("/plans/{plan_id}/adjustments/{adjustment_id}/reject")
def reject(plan_id: UUID, adjustment_id: UUID, repo: Repo) -> api.PlanResponse:
    """Close the proposal without changing the schedule or deleting check-ins."""
    record = repo.get(plan_id)
    return services.response(record, repo.decide(record, adjustment_id, False))


@router.get("/plans/{plan_id}/revisions")
def revisions(plan_id: UUID, repo: Repo) -> list[api.RevisionSummary]:
    """List the initial plan and accepted revisions in order."""
    return services.revisions(repo, plan_id)


@router.delete("/plans/{plan_id}", status_code=204)
def delete_plan(plan_id: UUID, repo: Repo) -> Response:
    """Remove this plan, its history and proposals from the database."""
    repo.delete(plan_id)
    return Response(status_code=204)


@router.get("/plans/{plan_id}/activities")
def list_activities(plan_id: UUID, repo: Repo, week: int | None = None,
                    start: date | None = None, end: date | None = None) -> list[api.ActivityResponse]:
    """Filter actual dates inclusively and optionally intersect with a training week."""
    record = repo.get(plan_id)
    return [activities.view(repo, record, row) for row in activities.entries(repo, record, week, start, end)]


@router.post("/plans/{plan_id}/activities", status_code=201)
def log_activity(plan_id: UUID, data: api.ActivityInput, repo: Repo) -> api.ActivityResponse:
    return activities.save(repo, repo.get(plan_id), data)


@router.get("/plans/{plan_id}/activities/{activity_id}")
def get_activity(plan_id: UUID, activity_id: UUID, repo: Repo) -> api.ActivityResponse:
    record = repo.get(plan_id)
    return activities.view(repo, record, activities.find(repo, record, activity_id))


@router.put("/plans/{plan_id}/activities/{activity_id}")
def update_activity(plan_id: UUID, activity_id: UUID, data: api.ActivityInput, repo: Repo) -> api.ActivityResponse:
    return activities.save(repo, repo.get(plan_id), data, activity_id)


@router.delete("/plans/{plan_id}/activities/{activity_id}", status_code=204)
def delete_activity(plan_id: UUID, activity_id: UUID, repo: Repo) -> Response:
    record = repo.get(plan_id)
    row = activities.find(repo, record, activity_id)
    activities.editable(record, row.day)
    repo.session.delete(row)
    return Response(status_code=204)


@router.put("/plans/{plan_id}/skips/{day}", status_code=204)
def skip_workout(plan_id: UUID, day: date, repo: Repo) -> Response:
    activities.skip(repo, repo.get(plan_id), day)
    return Response(status_code=204)


@router.delete("/plans/{plan_id}/skips/{day}", status_code=204)
def undo_skip(plan_id: UUID, day: date, repo: Repo) -> Response:
    activities.skip(repo, repo.get(plan_id), day, remove=True)
    return Response(status_code=204)


@router.get("/plans/{plan_id}/activity-weeks")
def activity_weeks(plan_id: UUID, repo: Repo) -> list[api.ActivityWeek]:
    return list(activities.summaries(repo, repo.get(plan_id)))


@router.get("/plans/{plan_id}/adjustments/pending")
def pending(plan_id: UUID, repo: Repo) -> list[api.ProposalResponse]:
    """Only proposals still applicable to this revision and check-in history."""
    record = repo.get(plan_id)
    rows = repo.session.scalars(select(ProposalRow).where(
        ProposalRow.plan_id == plan_id, ProposalRow.status == "pending",
        ProposalRow.base_revision == record.active.revision,
        ProposalRow.report_count == len(record.checkins)).order_by(ProposalRow.id))
    results = []
    for row in rows:
        saved = snapshot_codec.validate_python(row.snapshot)
        results.append(api.ProposalResponse(
            adjustment_id=row.id, status="pending", original=services.response(record, record.active),
            proposed=services.response(record, saved.proposed), reasons=saved.reasons, changes=saved.changes))
    return results
