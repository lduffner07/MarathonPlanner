# Marathon Planner

A Python learning project that turns a runner's training history, goals and availability into a dated marathon schedule. A local FastAPI service exposes the redesigned engine. The original command-line planner still runs independently.

**Local development only.** SQLite stores plans, reports, proposals and revisions in `marathon.sqlite3` across restarts. There is no login or per-user isolation. Use fictional data, keep the server on loopback, and use one worker. Planning limits are configurable assumptions. Validation checks the schedule's consistency and cannot establish medical readiness or guarantee injury prevention.

See the [database guide](docs/database.md) for the schema diagram, migrations, restart walkthrough and SQLite inspection commands. Try the [example SQL queries](examples/queries.sql) after creating a plan.

## Set up

From the repository root, with Python 3.13 (the tested version) and a POSIX shell, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m unittest discover -v
```

To run the original terminal planner, use `python marathon_planner.py`. Its legacy weekly formulas and check-ins are separate from the redesigned engine. The legacy planner retains its original limitations including a 22-mile cap and possible inconsistent low-mileage weeks. For the redesigned engine use the API or the Python interface below.

To run the backend, activate the environment and start Uvicorn

```sh
source .venv/bin/activate
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Stop with Ctrl+C. Use `--reload` while editing. Run `python -m alembic upgrade head` before first startup and after pulling new migrations. No global package installations are needed.

## Try Swagger

1. Open [Swagger UI](http://127.0.0.1:8000/docs) or [the OpenAPI definition](http://127.0.0.1:8000/openapi.json).
2. Expand **POST /api/v1/plans**, click **Try it out**, select the beginner, intermediate or advanced example and click **Execute**. Pick intermediate to follow the check-in example.
3. A successful response has status 201. Copy the `plan_id`. Review the weekly goals, warnings, conflicts and seven dated days in each week.
4. Try **GET /api/v1/plans/{plan_id}/weeks/{week_number}** with that ID and week 1.
5. In **POST /api/v1/plans/{plan_id}/checkins**, paste [this report](examples/checkin.json). The server reads planned values from the active schedule. Use actual distances, excluding race miles.
6. Call **POST /api/v1/plans/{plan_id}/adjustments** with no body. Inspect `original`, `proposed`, `changes` and `reasons`. Check `requires_review` and any warnings before deciding.
7. Copy the `adjustment_id` into the accept or reject endpoint. A proposal becomes stale if another report arrives or another revision is accepted. Rejection keeps the check-in. A new proposal can be made from the recorded reports.
8. Inspect revisions, then use DELETE only when you want to remove the entire plan and its saved history.

The three request bodies are [beginner](examples/beginner.json), [intermediate](examples/intermediate.json) and [advanced](examples/advanced.json). The [complete intermediate response](examples/complete-plan.json) has every day and workout. Its example UUID is not registered on your server.

## Try curl

Keep Uvicorn running. In a second terminal, from the same project folder, run

```sh
source .venv/bin/activate
BASE=http://127.0.0.1:8000/api/v1
curl -sS http://127.0.0.1:8000/health
curl -sS "$BASE/training-options" | python -m json.tool
ID=$(curl -fsS "$BASE/plans" -H 'Content-Type: application/json' \
  --data @examples/intermediate.json | python -c 'import json,sys; print(json.load(sys.stdin)["plan_id"])')
echo "$ID"
curl -sS "$BASE/plans/$ID/weeks/1" | python -m json.tool
curl -sS "$BASE/plans/$ID/checkins" -H 'Content-Type: application/json' \
  --data @examples/checkin.json | python -m json.tool
PROPOSAL=$(curl -fsS -X POST "$BASE/plans/$ID/adjustments")
echo "$PROPOSAL" | python -c 'import json,sys; p=json.load(sys.stdin); print(p["changes"], p["reasons"], p["proposed"]["warnings"])'
ADJ=$(echo "$PROPOSAL" | python -c 'import json,sys; print(json.load(sys.stdin)["adjustment_id"])')
```

After reviewing the proposal, use the following to accept it. Replace `accept` with `reject` to decline.

```sh
curl -sS -X POST "$BASE/plans/$ID/adjustments/$ADJ/accept" | python -m json.tool
curl -sS "$BASE/plans/$ID/revisions" | python -m json.tool
```

## Endpoint reference

The base path is `/api/v1` except for `/health`. Here `{id}` is the plan UUID and `{aid}` the proposal UUID.

| Method | Path | Result |
|---|---|---|
| GET | /health | Server health |
| GET | /training-options | Profiles, weekdays, workout types and planning defaults |
| POST | /plans | Create and return a plan |
| GET | /plans | Saved plan summaries |
| GET | /plans/{id} | Active plan and check-in log |
| GET | /plans/{id}/weeks/{week_number} | One-based training week |
| POST | /plans/{id}/checkins | Record actual training |
| GET | /plans/{id}/checkins | Ordered reports |
| POST | /plans/{id}/adjustments | Propose a revision |
| POST | /plans/{id}/adjustments/{aid}/accept | Activate a pending proposal |
| POST | /plans/{id}/adjustments/{aid}/reject | Close it without replacing the plan |
| GET | /plans/{id}/revisions | Initial and accepted revision summaries |
| DELETE | /plans/{id} | Erase the record and its history |

JSON response codes include 200 for reads and decisions, 201 for creation and 204 for deletion. Errors use `code`, `message` and `fields`. Look for 404 for missing records or weeks, 409 for state conflicts, 422 for invalid inputs or impossible schedules and 500 for unexpected failures. JSON dates are ISO calendar dates, IDs are UUID strings, and mileage is numeric in miles. Goal time is in minutes and mathematical marathon pace is minutes per mile. Formatted workout paces are strings.

## Architecture

| Module | Responsibility |
|---|---|
| training_profiles.py, validation.py | Immutable preferences and shared checks |
| training_calendar.py | Build, recovery, peak, taper and race placement |
| mileage_planner.py | Compounded weekly growth and capped peak simulation |
| long_run_planner.py | Long-run progress, allocation capacity and session history |
| taper_planner.py | Taper percentages and separate race mileage |
| workout_scheduler.py | Dated sessions, quality components, exact weighted distribution |
| training_engine.py | Original CLI calculations, pace utilities and templates |
| training_plan.py, plan_validation.py | Public orchestration, goals, notices and final checks |
| checkins.py, training_adjustments.py | Reports, review flags, proposals and future-only recalculation |
| backend/main.py, backend/routes.py | App construction, local CORS, HTTP routes and errors |
| backend/schemas.py | Pydantic JSON inputs and outputs |
| backend/services.py | Convert inputs, coordinate the engine and revision decisions |
| backend/repository.py | SQLAlchemy persistence and revision checks |

Python example, without running a web server

```python
from datetime import date
from training_profiles import RunnerProfile
from training_plan import generate_training_plan
from training_adjustments import propose_adjustment
from checkins import CheckIn

runner = RunnerProfile(
    experience="intermediate", starting_mileage=35, desired_peak_mileage=55,
    current_long_run=10, desired_peak_long_run=20, weeks=16,
    running_days=["Tuesday", "Wednesday", "Thursday", "Saturday", "Sunday"],
    automatic_speed_workouts=True, long_run_day="Sunday", race_day="Sunday",
    goal_minutes_total=210,
)
plan = generate_training_plan(runner, start_date=date(2027, 1, 4), taper_weeks=3)
report = CheckIn(week=1, planned_mileage=35, actual_mileage=30,
                 planned_long_run=10, actual_long_run=8)
proposal = propose_adjustment(plan, (report,))
print(proposal.changes[0])
# After a decision, proposal.decide(True) returns the new plan.
```

## Planning assumptions and limitations

- The API supports 4–52 weeks starting on Monday. Two- and three-week tapers include the final race week. Very short plans have no designated peak. Goals remain separate from mathematical projections and actionable rounded targets.
- Three loading slots precede each recovery. A conflicting final recovery moves one week earlier. A normal recovery reduces established mileage by 15%. A runner can request a deeper reduction using `recovery_reduction` (e.g. 0.20) on the check-in immediately before recovery. Neither weekly nor long-run growth rates accelerate to make up missed miles.
- Long runs use the scheduled weekly mileage, availability reserves, individual progression limits and a recent-session comparison. Dated reports remain separate from forecasts. An undated long-run report counts toward recent distance only when the whole week falls inside the previous 30 days.
- Either request automatic placement, list preferred speed days, or omit both for no speed workouts. The optional `non_long_run_limit` applies to ordinary training sessions. There is no universal long-run distance cap. The engine can reject one-day schedules when other mileage has nowhere to go.
- Quality blocks include mileage for warm-up and cooldown in the total. Easy and long runs use existing templates. Exact quality mileage takes precedence over the old timed repetition descriptions. Scheduling uses tenths and accounts for spacing across week boundaries. It is a deterministic planner, not a global optimizer.
- Check `target_training_miles`, scheduled `training_miles`, `unallocated_miles` and `conflicts`. A partially allocated week reports the deficit. A conflict that prevents even a consistent partial schedule returns 422. Race week contains one 26.2-mile event and no ordinary training on or after race day.
- Reports must be submitted in increasing week order. Gaps are allowed but cannot be backfilled in this version. Zero means explicitly missed. Use zero for a missed long run and null in race week. Submitted dated sessions may be partial. Completed weeks retain their original scheduled workouts alongside the separate actual log.
- Illness, injury or zero weekly training pauses progression. While `requires_review` is true the previous schedule is retained for comparison only. A later healthy nonzero report with `resume_after_review: true` allows a new proposal. An allocation failure during adjustment can also trigger review. The engine does not diagnose or prescribe treatment.
- A React client can fetch JSON and render each week, warnings and proposal diffs. Local browser origins allowed are localhost ports 5173 and 3000, plus 127.0.0.1 port 5173. CORS does not provide access control.
