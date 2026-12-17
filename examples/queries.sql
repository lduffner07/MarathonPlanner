-- Active weeks only. Race distance is separate from training.
WITH active AS (
    SELECT plan_id, MAX(revision) AS revision
    FROM plan_revisions GROUP BY plan_id
)
SELECT w.plan_id, w.revision, w.week, w.week_type, w.target_training_miles,
       ROUND(SUM(d.training_miles), 1) AS scheduled, SUM(d.race_miles) AS race
FROM active a
JOIN training_weeks w USING (plan_id, revision)
JOIN daily_workouts d USING (plan_id, revision, week)
GROUP BY w.plan_id, w.revision, w.week, w.week_type, w.target_training_miles
ORDER BY w.plan_id, w.week;

-- Compare against the schedule in effect when the runner checked in.
SELECT c.plan_id, c.revision, c.week, w.week_type, c.planned_mileage,
       c.actual_mileage, c.actual_mileage - c.planned_mileage AS difference
FROM check_ins c
JOIN training_weeks w USING (plan_id, revision, week)
ORDER BY c.plan_id, c.week;

-- First week of the original schedule. Change the filters to explore revisions.
SELECT plan_id, day, kind, training_miles, race_miles, pace, details
FROM daily_workouts
WHERE revision = 1 AND week = 1
ORDER BY plan_id, day;

-- History includes the original schedule, which has no accepting proposal.
SELECT r.plan_id, r.revision, r.created_at, p.desired_peak_mileage,
       r.projected_peak_mileage, r.scheduled_peak_mileage, a.id AS adjustment_id
FROM plan_revisions r
JOIN runner_profiles p ON p.plan_id = r.plan_id
LEFT JOIN adjustment_proposals a
  ON a.plan_id = r.plan_id AND a.accepted_revision = r.revision
ORDER BY r.plan_id, r.revision;

-- Aggregate reports directly so multiple sessions never duplicate a week's miles.
SELECT plan_id, COUNT(*) AS reports, SUM(actual_mileage) AS miles,
       AVG(actual_mileage) AS average_week, MAX(actual_long_run) AS longest
FROM check_ins
GROUP BY plan_id;
