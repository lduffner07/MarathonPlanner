# ExtraMile

**extramile.** Built for the miles that matter.

A local React and Python application that turns a runner's training history, goals and availability into a dated marathon schedule. A local FastAPI service exposes the redesigned engine. The original command-line planner still runs independently.

**Local development only.** SQLite stores plans, reports, proposals and revisions in `marathon.sqlite3` across restarts. There is no login or per-user isolation. Use fictional data, keep the server on loopback, and use one worker. Planning limits are configurable assumptions. Validation checks the schedule's consistency and cannot establish medical readiness or guarantee injury prevention.

See the [database guide](docs/database.md) for the schema diagram, migrations, restart walkthrough and SQLite inspection commands. Try the [example SQL queries](examples/queries.sql) after creating a plan.

![ExtraMile dashboard after an accepted adjustment](docs/dashboard.png)

[View the mobile dashboard](docs/mobile.png). Both captures use an isolated browser test with fictional inputs and a fixed date. The app uses the local calendar and your saved plans.

## Architecture

- React, TypeScript and React Router render onboarding, Home, Plan, Activity, adjustment review, Insights and Profile. [Tailwind and CSS tokens](frontend/src/style.css) set the palette and responsive layouts. The race illustration is an [original local SVG](frontend/public/road.svg) over a forest green fallback. Fonts ship locally through Fontsource.
- [The API client](frontend/src/data.ts) calls FastAPI using [types generated from OpenAPI](frontend/src/schema.d.ts). Recharts and Lucide provide charts and icons. Vite proxies local API calls.
- FastAPI services run the Python engine and use SQLAlchemy to persist plans in SQLite. Alembic manages schema changes. The four optional personalization fields belong to each plan and never enter training calculations.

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

## Start the frontend

Leave the backend running. In another terminal from the project root, use Node.js 24 and npm 11 (tested versions).

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [ExtraMile](http://127.0.0.1:5173). With no saved plans, onboarding starts automatically. Otherwise use **Profile → New plan**. Set the race date and duration to calculate a Monday start. Changing the start recalculates the duration.

The default API base is `/api/v1`. To change the Vite proxy target, set `API_PROXY=http://127.0.0.1:8001` in the shell when launching Vite. For a direct browser connection, set `VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1` in `frontend/.env.local`, restart Vite and use an allowed browser origin. Vite client variables are public. Keep secrets and the backend-only `DATABASE_URL` out of them.

## Training workflow

1. Generate a plan and compare requested, projected and scheduled peaks on Home. Open Plan to expand a workout or select a week. The marathon is separate from training miles.
2. Choose **Log Workout** on Home, in an expanded calendar day, or in Activity. Distance, actual date and run type are enough. Add elapsed time for a pace preview. Multiple runs can link to one scheduled workout. Choose **Unscheduled run** to leave the schedule untouched.
3. Filter Activity by date or week. Expand a run to compare it with its original workout, edit it or confirm deletion. Use **Skip workout** or **Undo skip** in Plan. Missing activities never imply a skip. Check the [mobile logging form](docs/log.png).
4. In **Activity → Weekly check-in**, review dated training runs, total miles and longest run. Use **Include missing training** to enter the full corrected total and longest distance. For example, two logged 4-mile runs plus a missing 6-mile run give 14 weekly miles and a longest run of 6. The engine receives two dated sessions. No third date is guessed.
5. With no daily entries, enter totals manually, optionally adding dated sessions. Enter 0 to confirm no training. Race week excludes the marathon and has no training long-run input. A custom recovery reduction appears only before recovery weeks.
6. **Review before submitting.** Reports are chronological. Saving locks the reported week and earlier weeks, including gaps. There is no supported correction or backfill for closed weeks. Correct the log first. Logging alone never triggers a new training schedule.
7. Generate an adjustment, inspect the comparison and accept or reject it. Refreshing a review retrieves the saved proposal. You can also reopen it from Activity. New reports or a competing acceptance invalidate older proposals. Only acceptance changes the active revision. Illness, injury or confirmed zero training uses the existing review safeguards.
8. Review Insights and restart FastAPI to verify persistence. Switch plans or confirm permanent deletion in Profile. Only the selected plan ID is stored in localStorage. Preferences are read-only after creation. This version has no account isolation or device synchronization.

## Reading the metrics

- Weeks start on Monday. Calendar dates use local today and date-only arithmetic. The dashboard previews the first week before training and shows the last week after race day. Block progress is elapsed days from the start divided by days from the start to race day, bounded to 0–100%.
- Open weeks sum daily training miles. Final reports replace those totals, including any reconciled undated miles. Cumulative mileage adds each week once. Race miles, pre-plan history and forecasts are excluded. Unreported weeks remain gaps. Closed gaps may retain partial logged mileage.
- Longest runs use the largest recorded training session or reported long run. Counts cover dated training sessions only. Undated mileage cannot establish an activity count. A linked workout is partial until the sum of linked distances reaches the scheduled distance. A run on another date in the same week contributes to actual mileage on its run date.
- Adherence is actual training divided by scheduled training, expressed as a whole percentage. Final reports use the original planned mileage. A zero denominator leaves a gap. Consistency counts fully elapsed weeks with positive logged training.
- Actual pace is elapsed seconds divided by miles. Weekly pace divides total timed seconds by total timed miles. Untimed runs contribute mileage but no pace. The separate goal pace chart shows the fast end of each prescribed range.
- Activity dates are bounded by the plan calendar, not the server clock. The UI trusts the runner to record completed runs. The marathon can be logged only on race day and should be saved before closing race week.
- The [activity SQL examples](examples/activity_queries.sql) demonstrate revision-aware joins and weekly aggregation. See the [database guide](docs/database.md) for the snapshot policy and migration instructions.

### Phase 5.1 verification

The local suite covers 185 Python tests, five frontend unit tests and three Chromium workflows. The browser tests include desktop and mobile logging, skip removal, editing, deletion, weekly reconciliation, proposal recovery after refresh, acceptance, stale decisions and restart persistence.

## Frontend checks

Run from `frontend/` after installing both environments. The browser suite uses the project root's `.venv`, temporary SQLite storage and two loopback ports (5188 and 8198). It starts and restarts a separate FastAPI process. Only the loading and retry test intercepts responses.

```sh
npm run typecheck
npm run lint
npm test
npx playwright install chromium --only-shell
npm run e2e
npm run build
```

Use `CAPTURE=1 npm run e2e` to refresh the README screenshots. Run `npm run schema` after changing the FastAPI schema and review the generated types. The build output goes to `frontend/dist/`. Vite's proxy is for local development.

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
| POST, GET | /plans/{id}/activities | Create a run or list runs with optional inclusive start, end and week filters |
| GET, PUT, DELETE | /plans/{id}/activities/{activity_id} | Read, replace or delete one activity |
| PUT, DELETE | /plans/{id}/skips/{day} | Mark or unmark an explicit skip on a scheduled date |
| GET | /plans/{id}/activity-weeks | Week totals, runs, sessions, skips and lock status |
| GET | /plans/{id}/adjustments/pending | Current pending proposals for the active revision and report count |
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
| backend/activities.py | Daily logging, weekly totals and snapshot validation |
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
- The React client fetches JSON and renders each week, warnings and proposal comparisons. Local browser origins allowed are localhost ports 5173 and 3000, plus 127.0.0.1 port 5173. CORS does not provide access control.
