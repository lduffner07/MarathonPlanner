# Marathon Planner database

## Start locally

From the project root with the [README](../README.md) dependencies installed, run

```sh
source .venv/bin/activate
python -m alembic upgrade head
python -m alembic current
python -m alembic check
python -m unittest discover
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Alembic applies pending schema changes and records the installed version in
`alembic_version`. File-backed databases need this initialization before serving plans.
The tests use disposable databases. The default file is `marathon.sqlite3` in the
project root. Keep it private. Anyone who can reach the API can read or delete plans.

To use a different file, export `DATABASE_URL=sqlite:////absolute/path/to/plans.sqlite3`
before both migration and startup. The directory must exist. The app reads the
environment directly. Keep credentials out of source and configuration files.
A PostgreSQL URL would require a separate driver and database-specific testing.

When changing [models](../backend/models.py), back up the database first. Run
`python -m alembic revision --autogenerate -m "describe change"`, review both
upgrade and downgrade in the generated file, then run upgrade and check again.
Test downgrades on a disposable copy. Downgrading the initial migration drops all data.

## Verify persistence

1. Open [Swagger](http://127.0.0.1:8000/docs). POST the intermediate example to
   `/api/v1/plans`. Copy the returned plan ID and note revision 1.
2. POST the build-week example to that plan's `/checkins`, then POST to
   `/adjustments`. Save the adjustment ID and proposed schedule.
3. Stop Uvicorn with Ctrl+C and repeat the startup command using the same database.
   GET the plan and its `/checkins`. The report is saved and revision 1 remains active.
4. POST to `/api/v1/plans/{plan_id}/adjustments/{adjustment_id}/accept`.
   Restart again. GET the plan and its `/revisions`. Expect the reviewed schedule
   at revision 2 and two history entries. Repeating acceptance should give HTTP 409.

## Inspect SQLite

Run these read-only commands from the project root. An empty database returns no
training rows until you create a plan.

```sh
sqlite3 -readonly marathon.sqlite3 '.tables'
sqlite3 -readonly marathon.sqlite3 '.schema check_ins'
sqlite3 -readonly marathon.sqlite3 'PRAGMA foreign_key_check'
sqlite3 -readonly -header -column marathon.sqlite3 < examples/queries.sql
```

SQLite stores API UUIDs as 32 hexadecimal digits. To filter by an API ID use
`WHERE plan_id = replace('paste-your-uuid-here', '-', '')` on a table with a plan_id.
The [five sample queries](../examples/queries.sql) cover weekly mileage, actuals,
daily workouts, revisions and report statistics.

## Relationships

```mermaid
erDiagram
    training_plans ||--|| runner_profiles : captures
    training_plans ||--|{ plan_revisions : retains
    plan_revisions ||--|{ training_weeks : contains
    training_weeks ||--|{ daily_workouts : schedules
    training_weeks ||--o| check_ins : receives
    training_plans ||--o{ completed_sessions : owns
    check_ins o|--o{ completed_sessions : reports
    plan_revisions ||--o{ adjustment_proposals : inspires
    adjustment_proposals o|--o| plan_revisions : creates
```

A primary key (PK) identifies one row. A foreign key (FK) requires a matching
parent. Parentheses group columns that work together as one key. For example,
joining on week alone would mix the same week across runners and revisions.

| Table and purpose | Keys and references | Other columns |
|---|---|---|
| training_plans stores stable schedule settings | PK id | start_date, taper_weeks, marathon_pace, paces |
| runner_profiles captures original goals and availability per plan | PK plan_id also FK to training_plans.id | experience, starting_mileage, desired_peak_mileage, current_long_run, desired_peak_long_run, weeks, running_days, long_run_day, speed_workout_days, automatic_speed_workouts, non_long_run_limit, race_day, goal_minutes_total |
| plan_revisions stores each accepted schedule including the initial plan | PK id, FK plan_id to training_plans.id, unique (plan_id, revision) | created_at (UTC), report_count, projected_peak_mileage, scheduled_peak_mileage, projected_peak_long_run, scheduled_peak_long_run, requires_review, warnings, changed_weeks |
| training_weeks records allocation targets | PK (plan_id, revision, week), FK (plan_id, revision) to plan_revisions | week_type, target_training_miles, warnings |
| daily_workouts stores dated forecasts including rest and race days | PK (plan_id, revision, day), indexed FK (plan_id, revision, week) to training_weeks | kind, training_miles, race_miles, warmup, quality, cooldown, pace, details, recent_completed_max, recent_forecast_max |
| check_ins preserves the actual report against the schedule used | PK id, FK (plan_id, revision, week) to training_weeks, unique (plan_id, week) and (plan_id, id) | planned_mileage, actual_mileage, planned_long_run, actual_long_run, effort, fatigue, recovery_successful, recovery_reduction, health, resume_after_review, notes |
| completed_sessions stores dated actuals including prior history | PK id, FK plan_id to training_plans.id, FK (plan_id, checkin_id) to check_ins(plan_id, id), unique (plan_id, checkin_id, position) | position, day, miles. Index on (plan_id, day). Null checkin_id means prior training |
| adjustment_proposals keeps the exact offered change | PK id, FKs (plan_id, base_revision) and (plan_id, accepted_revision) to plan_revisions(plan_id, revision). The second pair is unique when accepted | report_count, status, snapshot |

The highest revision per plan is active. Each revision stores its full schedule,
trading space for simple history queries. Check-ins are append-only in increasing
week order, so report_count identifies the reports included in a revision.
Scheduled mileage sums daily training miles, excluding the race. Any unallocated
miles explain the difference from the target. Partial session logs may sum to
less than a check-in's reported mileage.

Paces, weekday lists, warnings, changed weeks and proposal snapshots use JSON.
The snapshot preserves the schedule, changes and reasons shown before acceptance.
Future changes to those Python structures may require migrating existing snapshots.

## From Python to SQL

In [the repository](../backend/repository.py), the expression
`select(PlanRow).where(PlanRow.id == key)` builds a parameterized
`SELECT ... FROM training_plans WHERE id = ?`. Calling `session.scalar(...)`
executes it and returns the mapped plan. SQLAlchemy binds the UUID separately.
`selectinload` fetches related rows in batches. The history example uses a
LEFT JOIN so revision 1 survives even though it has no proposal.

Adding an object queues an INSERT. A flush sends changes inside the current
transaction. FastAPI's repository dependency commits on success before sending
the response and rolls back on errors. SQLite reserves its single writer with
BEGIN IMMEDIATE before reading a proposal. Acceptance checks pending status,
base revision and reports, inserts the next revision and updates the proposal
in that same transaction. Rejection leaves the schedule unchanged.

Deleting a plan runs DELETE on training_plans. Foreign keys cascade to its
entire history. The application enables SQLite foreign keys on every connection.
An independent SQLite shell has its own settings. Use the API for writes.
