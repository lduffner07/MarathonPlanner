"""Tests for the runner's personal inputs, independent of plan generation."""

import unittest
from dataclasses import FrozenInstanceError

from training_profiles import RunnerProfile


class RunnerProfileTests(unittest.TestCase):
    def setUp(self):
        self.inputs = dict(
            experience="intermediate",
            starting_mileage=35.25,
            desired_peak_mileage=55.5,
            current_long_run=10.75,
            desired_peak_long_run=23.25,
            weeks=16,
            running_days=["Tuesday", "Thursday", "Saturday", "Sunday"],
            long_run_day="Sunday",
            speed_workout_days=["Tuesday", "Thursday"],
            race_day="Sunday",
            goal_minutes_total=210.5,
        )

    def profile(self, **changes):
        return RunnerProfile(**{**self.inputs, **changes})

    def test_all_experience_levels_preserve_personal_goals(self):
        for level in ("beginner", "intermediate", "advanced"):
            with self.subTest(level=level):
                runner = self.profile(experience=level)
                self.assertEqual(runner.experience, level)
                self.assertEqual(runner.starting_mileage, 35.25)
                self.assertEqual(runner.desired_peak_mileage, 55.5)
                self.assertEqual(runner.current_long_run, 10.75)
                self.assertEqual(runner.desired_peak_long_run, 23.25)
                self.assertEqual(runner.goal_minutes_total, 210.5)

    def test_unknown_experience(self):
        with self.assertRaises(ValueError):
            self.profile(experience="unknown")

    def test_four_week_maintenance_plan(self):
        runner = self.profile(weeks=4, desired_peak_mileage=35.25, desired_peak_long_run=10.75)
        self.assertEqual(runner.weeks, 4)

    def test_invalid_duration(self):
        for weeks, error in ((3, ValueError), (4.5, TypeError), (True, TypeError)):
            with self.subTest(weeks=weeks), self.assertRaises(error):
                self.profile(weeks=weeks)

    def test_positive_finite_distances_and_time(self):
        for field in ("starting_mileage", "desired_peak_mileage", "current_long_run",
                      "desired_peak_long_run", "goal_minutes_total"):
            for value in (0, -1, float("nan"), float("inf")):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.profile(**{field: value})
            for value in (True, "20", None):
                with self.subTest(field=field, value=value), self.assertRaises(TypeError):
                    self.profile(**{field: value})

    def test_inconsistent_distances(self):
        for changes in ({"desired_peak_mileage": 35}, {"current_long_run": 36, "desired_peak_long_run": 40},
                        {"desired_peak_long_run": 56}, {"desired_peak_long_run": 10}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.profile(**changes)

    def test_race_can_fall_outside_regular_schedule(self):
        self.assertEqual(self.profile(race_day="Monday").race_day, "Monday")

    def test_speed_preferences_are_optional(self):
        del self.inputs["speed_workout_days"]
        self.assertEqual(self.profile().speed_workout_days, ())

    def test_weekday_conflicts(self):
        for changes in ({"running_days": []}, {"running_days": ["Sunday", "Sunday"]},
                        {"long_run_day": "Monday"}, {"race_day": "Funday"},
                        {"speed_workout_days": ["Tuesday", "Tuesday"]},
                        {"speed_workout_days": ["Monday"]}, {"speed_workout_days": ["Sunday"]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.profile(**changes)

    def test_invalid_day_types(self):
        for changes in ({"running_days": "Sunday"}, {"race_day": None},
                        {"speed_workout_days": [True]}):
            with self.subTest(changes=changes), self.assertRaises(TypeError):
                self.profile(**changes)

    def test_validated_preferences_cannot_be_mutated(self):
        runner = self.profile()
        self.inputs["running_days"].clear()
        self.inputs["speed_workout_days"].clear()
        self.assertIn("Sunday", runner.running_days)
        self.assertEqual(runner.speed_workout_days, ("Tuesday", "Thursday"))
        with self.assertRaises(FrozenInstanceError):
            runner.weeks = 2
