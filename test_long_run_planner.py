"""Long-run forecasts and actual session history have distinct guarantees."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import unittest

from long_run_planner import (
    CompletedSession, DEFAULT_LIMITS, InfeasibleSchedule, generate_long_run_plan,
    recent_session_max,
)
from mileage_planner import Completion, generate_weekly_mileage
from training_calendar import WeekType
from training_profiles import RunnerProfile
from validation import DAYS


class LongRunTests(unittest.TestCase):
    def setUp(self):
        self.first = date(2026, 1, 4)
        self.runner = RunnerProfile(
            experience="beginner", starting_mileage=20, desired_peak_mileage=40,
            current_long_run=6, desired_peak_long_run=16, weeks=18,
            running_days=DAYS[-4:], long_run_day="Sunday", race_day="Sunday",
            goal_minutes_total=240,
        )

    def plan(self, runner=None, weekly=None, **kwargs):
        runner = runner or self.runner
        weekly = weekly or generate_weekly_mileage(runner, taper_weeks=3)
        return generate_long_run_plan(runner, weekly, first_long_run=self.first, **kwargs)

    def test_examples(self):
        for level, start, goal, current, desired, weeks, days, peak in (
            ("beginner", 20, 40, 6, 16, 18, 4, 13.1),
            ("intermediate", 35, 55, 10, 20, 16, 5, 20),
            ("advanced", 50, 65, 16, 22, 16, 6, 22),
        ):
            with self.subTest(level=level):
                runner = replace(self.runner, experience=level, starting_mileage=start,
                                 desired_peak_mileage=goal, current_long_run=current,
                                 desired_peak_long_run=desired, weeks=weeks, running_days=DAYS[-days:])
                plan = self.plan(runner, sessions=[CompletedSession(date(2026, 1, 1), current)])
                self.assertEqual(plan.desired_peak_long_run, desired)
                self.assertEqual(plan.scheduled_peak_long_run, peak)
                self.assertEqual(plan.weeks[-4].scheduled_miles, peak)
                self.assertTrue(any("Marathon distance" in warning for warning in plan.warnings))
                self.assertTrue(all(w.scheduled_miles is None for w in plan.weeks[-3:]))

    def test_weekly_mathematical_and_scheduled_peak(self):
        runner = replace(self.runner, weeks=16, desired_peak_mileage=60)
        weekly = generate_weekly_mileage(runner, taper_weeks=3)
        self.assertEqual(weekly.desired_peak_mileage, 60)
        self.assertAlmostEqual(weekly.projected_peak_mileage, 36.7691842484)
        self.assertEqual(weekly.scheduled_peak_mileage, 36.2)

    def test_unreachable_goal_is_not_forced(self):
        plan = self.plan()
        self.assertAlmostEqual(plan.projected_peak_long_run, 6 * 1.08 ** 10 + 1)
        self.assertLess(plan.scheduled_peak_long_run, plan.projected_peak_long_run)
        self.assertLess(plan.projected_peak_long_run, plan.desired_peak_long_run)
        self.assertTrue(any("Desired long run" in warning for warning in plan.warnings))

    def test_configurable_share_and_recovery(self):
        limits = replace(DEFAULT_LIMITS["beginner"], weekly_share=0.30, recovery_reduction=0.20)
        plan = self.plan(limits=limits)
        self.assertLessEqual(plan.weeks[1].scheduled_miles, 6.3)
        self.assertAlmostEqual(plan.weeks[3].scheduled_miles,
                               plan.weeks[2].scheduled_miles * 0.8, delta=0.051)
        self.assertLessEqual(plan.scheduled_peak_long_run, 12)
        with self.assertRaises(ValueError):
            replace(limits, reserve_per_day=0.5)

    def test_missed_recovery_does_not_restore_prior_loading_baseline(self):
        reports = [Completion(m) for m in (6, 6.4, 6.9, 0)]
        weeks = self.plan(completions=reports).weeks
        self.assertEqual(weeks[4].scheduled_miles, 5.9)
        self.assertEqual(weeks[4].recent_completed_max, 6.9)

    def test_no_universal_cap(self):
        runner = replace(self.runner, starting_mileage=75, desired_peak_mileage=90,
                         current_long_run=20, desired_peak_long_run=26, experience="advanced")
        plan = self.plan(runner)
        self.assertEqual(plan.scheduled_peak_long_run, 26)
        self.assertFalse(any("Marathon distance" in warning for warning in plan.warnings))

    def test_thirty_day_window(self):
        sessions = [CompletedSession(self.first - timedelta(days=d), m)
                    for d, m in ((31, 20), (30, 12), (1, 6), (0, 15))]
        self.assertEqual(recent_session_max(sessions, self.first), 12)
        self.assertIsNone(recent_session_max(sessions[:1], self.first))
        history = sessions[1:3]
        plan = self.plan(sessions=history, completions=[Completion(6)])
        self.assertEqual(plan.weeks[0].recent_completed_max, 12)
        self.assertEqual(plan.weeks[1].recent_completed_max, 6)
        self.assertEqual(plan.weeks[1].scheduled_miles, 6.4)
        self.assertEqual(len(history), 2)

    def test_missing_history_keeps_forecasts_separate(self):
        plan = self.plan()
        self.assertTrue(any("no recent session" in s for s in plan.warnings))
        self.assertTrue(all(w.completed_miles is None and w.recent_completed_max is None
                            for w in plan.weeks))
        self.assertEqual(plan.weeks[1].recent_forecast_max, 6)
        self.assertIsNone(plan.weeks[0].recent_forecast_max)

    def test_recent_ceiling_and_conservative_rounding(self):
        plan = self.plan(sessions=[CompletedSession(date(2026, 1, 2), 4.99)])
        self.assertEqual(plan.weeks[0].scheduled_miles, 5.4)
        self.assertEqual(plan.weeks[0].recent_completed_max, 4.99)

    def test_start_conflict_preserves_actual_distance(self):
        runner = replace(self.runner, current_long_run=12)
        plan = self.plan(runner, completions=[Completion(12)])
        self.assertEqual(plan.weeks[0].scheduled_miles, 8)
        self.assertEqual(plan.weeks[0].completed_miles, 12)
        self.assertEqual(plan.weeks[1].recent_completed_max, 12)
        self.assertLessEqual(plan.weeks[1].scheduled_miles, 8.6)
        self.assertTrue(any("starting long run" in s for s in plan.warnings))

    def test_successful_recovery(self):
        reports = [Completion(m) for m in (6, 6.4, 6.9, 5.9)]
        weeks = self.plan(completions=reports).weeks
        self.assertEqual(weeks[3].scheduled_miles, 5.9)
        self.assertEqual(weeks[4].scheduled_miles, 7.4)
        self.assertIsNone(weeks[4].recent_forecast_max)

    def test_failed_recovery_and_fatigue(self):
        prior = [Completion(m) for m in (6, 6.4, 6.9)]
        for outcome in (Completion(5.9, recovery_successful=False),
                        Completion(5.9, elevated_fatigue=True), Completion(4)):
            with self.subTest(outcome=outcome):
                weeks = self.plan(completions=prior + [outcome]).weeks
                self.assertLessEqual(weeks[4].scheduled_miles, outcome.actual_miles)
        weeks = self.plan(completions=[Completion(6, elevated_fatigue=True)]).weeks
        self.assertEqual(weeks[1].scheduled_miles, 6)

    def test_missed_run_is_independent_of_weekly_completion(self):
        weekly = generate_weekly_mileage(self.runner, taper_weeks=3, completions={1: Completion(20)})
        plan = self.plan(weekly=weekly, completions=[Completion(0)])
        self.assertEqual(plan.weeks[0].completed_miles, 0)
        self.assertIsNone(plan.weeks[1].recent_completed_max)
        self.assertEqual(plan.scheduled_peak_long_run, 6)
        self.assertTrue(any("missed long run" in s for s in plan.warnings))

    def test_incomplete_long_run_does_not_trigger_catch_up(self):
        plan = self.plan(completions=[Completion(4)])
        self.assertEqual(plan.weeks[1].scheduled_miles, 4)
        self.assertEqual(plan.weeks[2].scheduled_miles, 4.3)
        self.assertLess(plan.scheduled_peak_long_run, self.plan().scheduled_peak_long_run)

    def test_reserve_can_bind_before_share(self):
        runner = replace(self.runner, starting_mileage=7, running_days=DAYS)
        self.assertEqual(self.plan(runner).weeks[0].scheduled_miles, 1)

    def test_infeasible_availability(self):
        with self.assertRaisesRegex(InfeasibleSchedule, "Week 1"):
            self.plan(replace(self.runner, starting_mileage=6, running_days=DAYS))
        with self.assertRaises(InfeasibleSchedule):
            self.plan(replace(self.runner, running_days=["Sunday"]))

    def test_maintenance_and_no_peak(self):
        plan = self.plan(replace(self.runner, desired_peak_long_run=6))
        self.assertEqual(plan.scheduled_peak_long_run, 6)
        runner = replace(self.runner, weeks=4)
        weekly = generate_weekly_mileage(runner, taper_weeks=3)
        self.assertIsNone(weekly.scheduled_peak_mileage)
        short = self.plan(runner)
        self.assertIsNone(short.projected_peak_long_run)
        self.assertIsNone(short.scheduled_peak_long_run)

    def test_invalid_history_and_dates(self):
        with self.assertRaises(ValueError):
            self.plan(sessions=[CompletedSession(self.first, 10)])
        with self.assertRaises(TypeError):
            CompletedSession(self.first, True)
        with self.assertRaises(ValueError):
            self.plan(replace(self.runner, long_run_day="Saturday"))
        with self.assertRaises(ValueError):
            self.plan(completions=[Completion(6)] * 16)

    def test_constraints_across_profiles_and_calendars(self):
        for level, limits in DEFAULT_LIMITS.items():
            for n in range(4, 53):
                for taper in (2, 3):
                    with self.subTest(level=level, weeks=n, taper=taper):
                        runner = replace(self.runner, experience=level, weeks=n,
                                         desired_peak_mileage=100, desired_peak_long_run=50)
                        weekly = generate_weekly_mileage(runner, taper_weeks=taper)
                        plan = self.plan(runner, weekly)
                        last = Decimal("6")
                        for run, week in zip(plan.weeks[:-taper], weekly.weeks):
                            miles = Decimal(str(run.scheduled_miles))
                            total = Decimal(week.display_miles)
                            self.assertGreater(miles, 0)
                            self.assertGreaterEqual(total - miles, 3)
                            self.assertLessEqual(miles, total * Decimal(str(limits.weekly_share)))
                            if run.week_type == WeekType.RECOVERY:
                                self.assertLessEqual(miles, last)
                            else:
                                self.assertLessEqual(miles - last, last * Decimal(str(limits.growth.rate)))
                                self.assertLessEqual(miles - last, Decimal(str(limits.growth.miles)))
                                last = miles
