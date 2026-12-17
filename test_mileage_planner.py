"""Weekly targets and feedback boundaries, independent of the CLI."""

from dataclasses import replace
from decimal import Decimal
import unittest

from mileage_planner import (
    Completion, DEFAULT_LIMITS, ProgressionLimits, display_target,
    generate_weekly_mileage, maximum_increase, required_growth_rate, simulate_peak,
)
from training_calendar import WeekType
from training_profiles import RunnerProfile


class MileagePlannerTests(unittest.TestCase):
    def setUp(self):
        self.runner = RunnerProfile(
            experience="beginner", starting_mileage=20, desired_peak_mileage=40,
            current_long_run=6, desired_peak_long_run=16, weeks=18,
            running_days=["Monday", "Wednesday", "Sunday"], long_run_day="Sunday",
            race_day="Sunday", goal_minutes_total=240,
        )

    def plan(self, **kwargs):
        return generate_weekly_mileage(self.runner, taper_weeks=3, **kwargs)

    def test_three_example_runners(self):
        cases = [
            ("beginner", 20, 40, 18, 11, "22.7", "19.3", "37.6"),
            ("intermediate", 35, 55, 16, 9, "38.7", "32.9", "52.3"),
            ("advanced", 50, 65, 16, 9, "53.0", "45.1", "63.1"),
        ]
        for level, start, goal, weeks, steps, third, fourth, last_build in cases:
            with self.subTest(level=level):
                profile = replace(self.runner, experience=level, starting_mileage=start,
                                  desired_peak_mileage=goal, weeks=weeks)
                plan = generate_weekly_mileage(profile, taper_weeks=3)
                self.assertAlmostEqual(plan.growth_rate, (goal / start) ** (1 / steps) - 1)
                self.assertEqual(plan.projected_peak_mileage, goal)
                self.assertEqual(plan.weeks[-4].display_miles, f"{goal}.0")
                builds = [w for w in plan.weeks if w.week_type == WeekType.BUILD]
                self.assertEqual(builds[-1].display_miles, last_build)
                self.assertEqual(plan.weeks[2].display_miles, third)
                self.assertEqual(plan.weeks[3].display_miles, fourth)

    def test_unreachable_goal_is_retained(self):
        profile = replace(self.runner, weeks=16, desired_peak_mileage=60)
        plan = generate_weekly_mileage(profile, taper_weeks=3)
        self.assertEqual(plan.desired_peak_mileage, 60)
        self.assertAlmostEqual(plan.projected_peak_mileage, 20 * 1.07 ** 9)
        self.assertEqual(plan.growth_rate, 0.07)

    def test_absolute_limits_and_profile_override(self):
        for level, cap in (("beginner", 2.5), ("intermediate", 3), ("advanced", 3.5)):
            self.assertEqual(maximum_increase(100, DEFAULT_LIMITS[level]), cap)
        plan = self.plan(limits=ProgressionLimits(0.10, 1))
        self.assertEqual(plan.projected_peak_mileage, 31)
        self.assertEqual(self.plan().projected_peak_mileage, 40)

    def test_capped_compounding_still_finds_reachable_goal(self):
        limits = ProgressionLimits(0.10, 2.2)
        # 20 -> 22 -> 24.2 -> 26.4, with the absolute cap binding last.
        plain_rate = (26.35 / 20) ** (1 / 3) - 1
        self.assertLess(simulate_peak(20, 3, limits, plain_rate), 26.35)
        rate = required_growth_rate(20, 26.35, 3, limits)
        self.assertAlmostEqual(simulate_peak(20, 3, limits, rate), 26.35)
        self.assertLessEqual(rate, limits.rate)

    def test_recovery_rebound_uses_last_loading_week(self):
        plan = self.plan(completions={4: Completion(19.3)})
        third, fourth, fifth = [week.training_miles for week in plan.weeks[2:5]]
        self.assertAlmostEqual(fourth, third * 0.85)
        self.assertAlmostEqual(fifth, third * (1 + plan.growth_rate))

    def test_failed_or_fatigued_recovery_holds_next_target(self):
        for result in (Completion(19.3, recovery_successful=False),
                       Completion(19.3, elevated_fatigue=True), Completion(15)):
            with self.subTest(result=result):
                plan = self.plan(completions={4: result})
                self.assertLessEqual(plan.weeks[4].training_miles, result.actual_miles)
                self.assertLess(plan.projected_peak_mileage, 40)

    def test_missed_miles_never_increase_required_rate(self):
        plan = self.plan(completions={2: Completion(16)})
        self.assertEqual(plan.growth_rate, self.plan().growth_rate)
        self.assertAlmostEqual(plan.weeks[2].training_miles, 16 * (1 + plan.growth_rate))
        self.assertLess(plan.projected_peak_mileage, plan.desired_peak_mileage)

    def test_fatigue_and_zero_mileage(self):
        plan = self.plan(completions={2: Completion(20, elevated_fatigue=True)})
        self.assertEqual(plan.weeks[2].training_miles, 20)
        self.assertEqual(self.plan(completions={2: Completion(0)}).projected_peak_mileage, 0)

    def test_extra_mileage_does_not_raise_future_targets(self):
        self.assertEqual(self.plan(completions={2: Completion(50)}), self.plan())

    def test_maintenance_and_short_plans(self):
        plan = generate_weekly_mileage(replace(self.runner, desired_peak_mileage=20), taper_weeks=3)
        self.assertEqual(plan.projected_peak_mileage, 20)
        self.assertEqual(plan.weeks[3].training_miles, 17)
        self.assertEqual(plan.growth_rate, 0)
        for taper in (2, 3):
            for duration in range(4, taper + 5):
                plan = generate_weekly_mileage(replace(self.runner, weeks=duration), taper_weeks=taper)
                self.assertIsNone(plan.projected_peak_mileage)
                self.assertEqual(plan.growth_rate, 0)
                self.assertTrue(all(w.training_miles <= 20 for w in plan.weeks[:-taper]))

    def test_taper_and_race_targets_are_pending(self):
        for week in self.plan().weeks[-3:]:
            self.assertIsNone(week.training_miles)
            self.assertIsNone(week.display_miles)

    def test_rounding_cannot_push_above_a_cap(self):
        self.assertEqual(display_target(21.39, 21.39), "21.3")
        self.assertEqual(display_target(21.35, 21.4), "21.4")
        plan = self.plan(limits=ProgressionLimits(0.069, 2.5))
        self.assertNotEqual(plan.weeks[1].training_miles, float(plan.weeks[1].display_miles))

    def test_invalid_limits_and_observations(self):
        with self.assertRaises(ValueError):
            ProgressionLimits(0.1, 0)
        for bad in (-1, float("nan")):
            with self.assertRaises(ValueError):
                Completion(bad)
        with self.assertRaises(TypeError):
            Completion(False)
        for week in (0, 16, 18, 19):
            with self.assertRaises(ValueError):
                self.plan(completions={week: Completion(10)})

    def test_progression_invariants_across_calendars(self):
        for level, limits in DEFAULT_LIMITS.items():
            for duration in range(4, 53):
                for taper in (2, 3):
                    with self.subTest(level=level, duration=duration, taper=taper):
                        profile = replace(self.runner, experience=level, weeks=duration,
                                          starting_mileage=35.75, desired_peak_mileage=85)
                        plan = generate_weekly_mileage(profile, taper_weeks=taper)
                        baseline = profile.starting_mileage
                        visible = Decimal("35.75")
                        for week in plan.weeks[:-taper]:
                            miles = week.training_miles
                            self.assertGreaterEqual(miles, 0)
                            self.assertLessEqual(miles, profile.desired_peak_mileage)
                            if week.week_type == WeekType.RECOVERY:
                                self.assertAlmostEqual(miles, baseline * 0.85)
                                continue
                            self.assertGreaterEqual(miles, baseline)
                            self.assertLessEqual(miles, baseline + min(baseline * limits.rate, limits.miles))
                            shown = Decimal(week.display_miles)
                            self.assertLessEqual(shown - visible, visible * Decimal(str(limits.rate)))
                            self.assertLessEqual(shown - visible, Decimal(str(limits.miles)))
                            baseline, visible = miles, shown
