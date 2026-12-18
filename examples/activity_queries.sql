-- Date and distance belong to the actual run. The optional link keeps the original schedule.
SELECT a.plan_id, a.id, a.day, a.kind, a.miles,
       ROUND(a.duration_seconds / a.miles, 1) AS seconds_per_mile,
       w.day AS scheduled_day, w.kind AS planned_kind, w.training_miles, w.race_miles
FROM activities a
LEFT JOIN daily_workouts w
  ON w.plan_id = a.plan_id AND w.revision = a.scheduled_revision AND w.day = a.scheduled_day
ORDER BY a.day DESC, a.created_at DESC;

-- One row per active week. Use the final total when reported, even for zero.
-- No join to completed_sessions here because those rows are frozen copies.
WITH latest AS (
    SELECT plan_id, MAX(revision) AS revision FROM plan_revisions GROUP BY plan_id
), runs AS (
    SELECT a.plan_id, 1 + CAST((julianday(a.day) - julianday(p.start_date)) / 7 AS INTEGER) AS week,
           COUNT(*) AS daily_runs, SUM(a.miles) AS logged,
           SUM(a.duration_seconds) / SUM(CASE WHEN a.duration_seconds IS NOT NULL THEN a.miles END) AS timed_pace
    FROM activities a JOIN training_plans p ON p.id = a.plan_id
    WHERE a.kind <> 'Race'
    GROUP BY a.plan_id, week
)
SELECT w.plan_id, w.week, r.daily_runs, ROUND(r.timed_pace, 1) AS seconds_per_mile,
       COALESCE(c.actual_mileage, r.logged) AS training_miles,
       CASE WHEN c.id IS NOT NULL THEN 'Final'
            WHEN r.logged IS NOT NULL THEN 'Partial' ELSE 'Unreported' END AS state
FROM training_weeks w JOIN latest USING (plan_id, revision)
LEFT JOIN runs r ON r.plan_id = w.plan_id AND r.week = w.week
LEFT JOIN check_ins c ON c.plan_id = w.plan_id AND c.week = w.week
ORDER BY w.plan_id, w.week;

-- Explicit skips only. A missing run never creates a skip.
SELECT s.plan_id, s.day, w.kind, w.training_miles
FROM skipped_workouts s JOIN daily_workouts w USING (plan_id, revision, day)
ORDER BY s.day;
