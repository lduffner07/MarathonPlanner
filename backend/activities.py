"""Editable training log and the boundary between live data and final reports."""
from datetime import date, datetime, timezone
from decimal import Decimal
from math import isfinite
from uuid import UUID, uuid4

from sqlalchemy import select

from . import schemas as api
from .models import ActivityRow, SkipRow, WorkoutRow
from .repository import Conflict, NotFound, Record, SQLRepository, workout


def number(record: Record, day: date) -> int:
    week = (day - record.active.start_date).days // 7 + 1
    if not 1 <= week <= len(record.active.weeks):
        raise ValueError("Activity date outside this plan.")
    return week


def locked(record, week):
    return bool(record.checkins and week <= record.checkins[-1].report.week)


def editable(record, day):
    if locked(record, number(record, day)):
        raise Conflict("This week is closed. Changes would invalidate finalized training history.")


def scheduled(record, day):
    week = record.active.weeks[number(record, day) - 1]
    target = week.days[day.weekday()]
    if not target.training_miles and not target.race_miles:
        raise ValueError("No scheduled run on this date. Log an unscheduled activity instead.")
    return target


def find(repo, record, key: UUID):
    row = repo.session.get(ActivityRow, key)
    if not row or row.plan_id != record.id:
        raise NotFound("Activity not found.")
    return row


def view(repo, record, row):
    planned = None
    if row.scheduled_day:
        key = (row.plan_id, row.scheduled_revision, row.scheduled_day)
        planned = workout(repo.session.get(WorkoutRow, key))
    return api.ActivityResponse(
        **api.ActivityInput.model_validate(row).model_dump(),
        id=row.id, plan_id=row.plan_id, week=number(record, row.day),
        scheduled=planned, scheduled_revision=row.scheduled_revision,
        average_pace_seconds=row.duration_seconds / row.miles if row.duration_seconds else None,
        created_at=row.created_at.replace(tzinfo=timezone.utc),
        updated_at=row.updated_at.replace(tzinfo=timezone.utc))


def save(repo: SQLRepository, record: Record, data: api.ActivityInput, key=None):
    now = datetime.now(timezone.utc)
    row = find(repo, record, key) if key else ActivityRow(id=uuid4(), plan_id=record.id, created_at=now)
    if key:
        editable(record, row.day)
    editable(record, data.day)
    race = next(d.day for d in record.active.weeks[-1].days if d.race_miles)
    if data.day > race or (data.day == race) != (data.kind == "Race"):
        raise ValueError("Log training before race day and the marathon only on race day.")
    if data.duration_seconds and not isfinite(data.duration_seconds / data.miles):
        raise ValueError("Distance is too small to calculate pace.")
    if data.scheduled_day:
        if number(record, data.day) != number(record, data.scheduled_day):
            raise ValueError("Link a workout in the same training week or choose unscheduled.")
        if repo.session.get(SkipRow, (record.id, data.scheduled_day)):
            raise Conflict("Remove the skip before linking this workout.")
        if data.scheduled_day != row.scheduled_day:
            target = scheduled(record, data.scheduled_day)
            if bool(target.race_miles) != (data.kind == "Race"):
                raise ValueError("Marathon and training links must remain separate.")
            row.scheduled_revision = record.active.revision
        elif (row.kind == "Race") != (data.kind == "Race"):
            raise ValueError("Remove the scheduled link before changing race status.")
    else:
        row.scheduled_revision = None
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    row.updated_at = now
    repo.session.add(row)
    repo.session.flush()
    return view(repo, record, row)


def skip(repo, record, day, remove=False):
    editable(record, day)
    row = repo.session.get(SkipRow, (record.id, day))
    if remove:
        if row:
            repo.session.delete(row)
    elif not row:
        scheduled(record, day)
        if repo.session.scalar(select(ActivityRow.id).where(
                ActivityRow.plan_id == record.id, ActivityRow.scheduled_day == day)):
            raise Conflict("A linked activity already exists for this workout.")
        repo.session.add(SkipRow(plan_id=record.id, day=day, revision=record.active.revision))


def entries(repo, record, week=None, start=None, end=None):
    if start and end and start > end:
        raise ValueError("Start must be on or before end.")
    query = select(ActivityRow).where(ActivityRow.plan_id == record.id)
    if week is not None:
        if not 1 <= week <= len(record.active.weeks):
            raise ValueError("Week outside the plan.")
        days = record.active.weeks[week - 1].days
        query = query.where(ActivityRow.day.between(days[0].day, days[-1].day))
    if start:
        query = query.where(ActivityRow.day >= start)
    if end:
        query = query.where(ActivityRow.day <= end)
    return repo.session.scalars(query.order_by(ActivityRow.day, ActivityRow.created_at, ActivityRow.id)).all()


def mileage(rows):
    return float(sum(Decimal(str(r.miles)) for r in rows))


def summaries(repo, record):
    activities = [view(repo, record, row) for row in entries(repo, record)]
    skipped = repo.session.scalars(select(SkipRow.day).where(SkipRow.plan_id == record.id)).all()
    reports = {r.report.week: r.report for r in record.checkins}
    for w in record.active.weeks:
        report = reports.get(w.week)
        runs = [a for a in activities if a.week == w.week]
        training = [a for a in runs if a.kind != "Race"]
        races = [a for a in runs if a.kind == "Race"]
        timed = [a for a in training if a.duration_seconds]
        sessions = report.sessions if report else training
        total = report.actual_mileage if report else mileage(training) if training else None
        lengths = [s.miles for s in sessions]
        if report and report.actual_long_run is not None:
            lengths.append(report.actual_long_run)
        yield api.ActivityWeek(
            week=w.week, finalized=bool(report), locked=locked(record, w.week),
            training_miles=total, race_miles=mileage(races) if races else None,
            count=len(sessions) if sessions or total == 0 else None,
            longest=max(lengths, default=None),
            average_pace_seconds=sum(a.duration_seconds for a in timed) / mileage(timed) if timed else None,
            activities=runs, skipped=[d for d in skipped if number(record, d) == w.week],
            sessions=[api.Session(day=s.day, miles=s.miles) for s in sessions])


def snapshot(repo, record, data):
    """Re-read under the plan write lock. Never append client copies to the log."""
    rows = [r for r in entries(repo, record, data.week) if r.kind != "Race"]
    if data.activity_ids is not None and [r.id for r in rows] != data.activity_ids:
        raise Conflict("Activity list changed. Reload and review the week before submitting.")
    if not rows:
        if len({(s.day, s.miles) for s in data.sessions}) != len(data.sessions):
            raise ValueError("Duplicate manual session. Log separate runs individually.")
        return data.sessions
    sessions = [api.Session(day=r.day, miles=r.miles) for r in rows]
    if "sessions" in data.model_fields_set and data.sessions != sessions:
        raise Conflict("Training log changed. Reload and review the dated sessions before submitting.")
    if data.actual_mileage < mileage(rows):
        raise ValueError("Weekly miles cannot be below logged miles.")
    if data.actual_long_run is not None:
        longest = max(r.miles for r in rows)
        extra = Decimal(str(data.actual_mileage)) - Decimal(str(mileage(rows)))
        if data.actual_long_run < longest or (data.actual_long_run > longest and
                                              Decimal(str(data.actual_long_run)) > extra):
            raise ValueError("Use the longest logged run or include the full missing run in your weekly total.")
    return sessions
