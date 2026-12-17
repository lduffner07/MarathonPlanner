"""Taper calculations without day-by-day scheduling."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest

from long_run_planner import DEFAULT_LIMITS, InfeasibleSchedule, generate_long_run_plan
from mileage_planner import Completion, generate_weekly_mileage
from taper_planner import TaperSettings, generate_taper_plan
from training_calendar import WeekType
from training_profiles import RunnerProfile
from validation import DAYS


class TaperTests(unittest.TestCase):
    def setUp(self):
        self.runner = RunnerProfile(
            experience="intermediate", weeks=16, starting_mileage=35, desired_peak_mileage=55,
            current_long_run=10, desired_peak_long_run=20, running_days=DAYS[-5:],
            long_run_day="Sunday", race_day="Sunday", goal_minutes_total=210,
        )

    def plans(self, length=3, runner=None, weekly=None, runs=(), limits=None):
        runner = runner or self.runner
        mileage = generate_weekly_mileage(runner, taper_weeks=length, completions=weekly)
        long_runs = generate_long_run_plan(runner, mileage, first_long_run=date(2026, 1, 4),
                                           completions=runs, limits=limits)
        return runner, mileage, long_runs

    def test_three_week_taper_and_marathon_accounting(self):
        plan = generate_taper_plan(*self.plans())
        self.assertEqual([(w.training_miles, w.long_run_miles) for w in plan.weeks],
                         [(44, 15), (33, 10), (Decimal("13.8"), None)])
        race = plan.weeks[-1]
        self.assertEqual(race.race_miles, Decimal("26.2"))
        self.assertEqual(race.total_miles, Decimal("40.0"))
        self.assertEqual(sum(w.race_miles for w in plan.weeks), race.race_miles)

    def test_two_week_taper(self):
        plan = generate_taper_plan(*self.plans(2))
        self.assertEqual(plan.weeks[0].training_miles, Decimal("35.8"))
        self.assertEqual(plan.weeks[0].long_run_miles, 11)
        self.assertEqual(plan.weeks[1].training_miles, Decimal("13.8"))

    def test_uses_actionable_peak_instead_of_requested_or_unrounded_projection(self):
        runner = replace(self.runner, experience="beginner", starting_mileage=20,
                         desired_peak_mileage=60, current_long_run=6)
        args = self.plans(runner=runner)
        plan = generate_taper_plan(*args)
        self.assertEqual(plan.weekly_baseline, Decimal("36.2"))
        self.assertEqual(plan.long_run_baseline, Decimal(str(args[2].scheduled_peak_long_run)))
        self.assertEqual(plan.weeks[0].training_miles, Decimal("29.0"))

    def test_partial_peak_completions_reduce_both_bases(self):
        runner, mileage, long_runs = self.plans()
        runs = [Completion(w.scheduled_miles) for w in long_runs.weeks[:12]] + [Completion(16)]
        plan = generate_taper_plan(*self.plans(weekly={13: Completion(45)}, runs=runs))
        self.assertEqual((plan.weekly_baseline, plan.long_run_baseline), (45, 16))
        self.assertEqual((plan.weeks[0].training_miles, plan.weeks[0].long_run_miles), (36, 12))

    def test_extra_miles_do_not_inflate_taper(self):
        plan = generate_taper_plan(*self.plans(weekly={13: Completion(60)}))
        self.assertEqual(plan.weekly_baseline, 55)

    def test_short_plan_uses_last_loading_week_even_when_recovery_precedes_taper(self):
        for duration in (4, 7):
            with self.subTest(duration=duration):
                plan = generate_taper_plan(*self.plans(runner=replace(self.runner, weeks=duration)))
                self.assertEqual((plan.weekly_baseline, plan.long_run_baseline), (35, 10))
                self.assertEqual(plan.weeks[0].training_miles, 28)
                self.assertEqual(plan.weeks[0].long_run_miles, Decimal("7.5"))

    def test_failed_recovery_before_short_taper(self):
        runner = replace(self.runner, weeks=7)
        runs = [Completion(10)] * 3 + [Completion(6, recovery_successful=False)]
        plan = generate_taper_plan(*self.plans(runner=runner, weekly={4: Completion(22)}, runs=runs))
        self.assertEqual((plan.weekly_baseline, plan.long_run_baseline), (22, 6))

    def test_missed_final_long_run_needs_review(self):
        with self.assertRaises(InfeasibleSchedule):
            generate_taper_plan(*self.plans(runner=replace(self.runner, weeks=4), runs=[Completion(0)]))

    def test_weekly_share_caps_long_run_after_weekly_shortfall(self):
        plan = generate_taper_plan(*self.plans(weekly={13: Completion(40)}))
        self.assertEqual(plan.weeks[0].long_run_miles, Decimal("12.1"))
        self.assertTrue(plan.warnings)

    def test_custom_reserve_is_carried_over(self):
        limits = replace(DEFAULT_LIMITS["intermediate"], reserve_per_day=4.5)
        runner = replace(self.runner, weeks=4)
        plan = generate_taper_plan(*self.plans(runner=runner, limits=limits))
        self.assertEqual(plan.weeks[1].long_run_miles, 3)
        self.assertEqual(plan.weeks[1].training_miles - plan.weeks[1].long_run_miles, 18)

    def test_impossible_taper_fails_explicitly(self):
        runner = replace(self.runner, weeks=4, starting_mileage=7, current_long_run=1,
                         running_days=DAYS)
        with self.assertRaisesRegex(InfeasibleSchedule, "Week 2"):
            generate_taper_plan(*self.plans(runner=runner))

    def test_configurable_fractions(self):
        settings = TaperSettings(two_week=((0.7, 0.6),), race_week=0.2)
        plan = generate_taper_plan(*self.plans(2), settings=settings)
        self.assertEqual(plan.weeks[0].training_miles, Decimal("38.5"))
        self.assertEqual(plan.weeks[0].long_run_miles, 12)
        self.assertEqual(plan.weeks[1].training_miles, 11)

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            TaperSettings(three_week=((0.8, 0.6),))
        with self.assertRaises(ValueError):
            TaperSettings(two_week=((0.2, 0.5),))
        with self.assertRaises(TypeError):
            TaperSettings(race_week=True)

    def test_calendar_mismatch(self):
        runner, weekly, _ = self.plans(2)
        with self.assertRaises(ValueError):
            generate_taper_plan(runner, weekly, self.plans(3)[2])

    def test_all_durations_and_profiles(self):
        for level, limits in DEFAULT_LIMITS.items():
            for length in (2, 3):
                for duration in range(4, 53):
                    with self.subTest(level=level, length=length, duration=duration):
                        runner = replace(self.runner, experience=level, weeks=duration)
                        plan = generate_taper_plan(*self.plans(length, runner))
                        self.assertEqual(len(plan.weeks), length)
                        weekly, distance = plan.weekly_baseline, plan.long_run_baseline
                        for week in plan.weeks:
                            self.assertLessEqual(week.training_miles, weekly)
                            weekly = week.training_miles
                            if week.week_type == WeekType.RACE:
                                self.assertEqual(week.week, duration)
                                self.assertIsNone(week.long_run_miles)
                                continue
                            self.assertLessEqual(week.long_run_miles, distance)
                            self.assertLessEqual(week.long_run_miles, weekly * Decimal(str(limits.weekly_share)))
                            self.assertGreaterEqual(weekly - week.long_run_miles, 4)
                            distance = week.long_run_miles
