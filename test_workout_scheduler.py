from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import unittest

from long_run_planner import CompletedSession, InfeasibleSchedule, generate_long_run_plan
from mileage_planner import generate_weekly_mileage
from taper_planner import generate_taper_plan
from training_profiles import RunnerProfile
from validation import DAYS
from workout_scheduler import WorkoutSettings, WorkoutType, generate_workout_schedule


SPEED = {WorkoutType.TEMPO, WorkoutType.INTERVAL}
HARD = SPEED | {WorkoutType.LONG_RUN, WorkoutType.RACE}


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.profile = RunnerProfile(
            experience="intermediate", weeks=16, starting_mileage=35, desired_peak_mileage=55,
            current_long_run=10, desired_peak_long_run=20, running_days=DAYS,
            long_run_day="Sunday", race_day="Sunday", goal_minutes_total=210,
        )

    def schedule(self, *, settings=WorkoutSettings(), sessions=(), taper=3, **changes):
        runner = replace(self.profile, **changes)
        weekly = generate_weekly_mileage(runner, taper_weeks=taper)
        first = date(2026, 1, 5) + timedelta(days=DAYS.index(runner.long_run_day))
        runs = generate_long_run_plan(runner, weekly, first_long_run=first, sessions=sessions)
        tail = generate_taper_plan(runner, weekly, runs)
        return generate_workout_schedule(runner, weekly, runs, tail, settings=settings)

    def test_no_speed_by_default(self):
        for week in self.schedule():
            self.assertFalse(any(day.kind in SPEED for day in week.days))

    def test_explicit_choices(self):
        with self.assertRaises(ValueError):
            self.schedule(automatic_speed_workouts=True, speed_workout_days=["Tuesday"])
        with self.assertRaises(TypeError):
            self.schedule(automatic_speed_workouts=1)
        with self.assertRaises(ValueError):
            self.schedule(non_long_run_limit=0)

    def test_preferred_days_and_templates(self):
        week = self.schedule(speed_workout_days=["Tuesday", "Thursday"])[0]
        self.assertEqual(week.days[1].kind, WorkoutType.TEMPO)
        self.assertEqual(week.days[3].kind, WorkoutType.INTERVAL)
        self.assertEqual(week.days[6].kind, WorkoutType.LONG_RUN)
        self.assertIn("mile", week.days[1].pace)
        self.assertIn("long-run pace", week.days[6].details)
        self.assertGreater(week.days[1].training_miles, week.days[2].training_miles)

    def test_preferred_day_conflict_downgrades_without_relocating(self):
        week = self.schedule(speed_workout_days=["Friday", "Saturday"])[0]
        self.assertEqual(week.days[4].kind, WorkoutType.TEMPO)
        self.assertEqual(week.days[5].kind, WorkoutType.EASY)
        self.assertIn("Saturday", week.warnings[0])
        self.assertEqual(sum(d.kind in SPEED for d in week.days), 1)

    def test_previous_sunday_excludes_monday(self):
        weeks = self.schedule(speed_workout_days=["Monday"])
        self.assertEqual(weeks[0].days[0].kind, WorkoutType.TEMPO)
        self.assertEqual(weeks[1].days[0].kind, WorkoutType.EASY)

    def test_next_monday_excludes_sunday(self):
        weeks = self.schedule(long_run_day="Monday", speed_workout_days=["Sunday"])
        self.assertEqual(weeks[0].days[-1].kind, WorkoutType.EASY)

    def test_profile_and_phase_maximums(self):
        for level, expected in [("beginner", [1, 0, 1, 1, 0, 0]),
                                ("intermediate", [2, 1, 1, 1, 1, 0]),
                                ("advanced", [2, 1, 1, 1, 1, 0])]:
            weeks = self.schedule(experience=level, automatic_speed_workouts=True)
            counts = [sum(d.kind in SPEED for d in weeks[i].days) for i in (0, 3, 12, 13, 14, 15)]
            self.assertEqual(counts, expected)

    def test_availability_limits(self):
        for n, count in ((2, 0), (3, 1), (4, 1), (5, 2)):
            with self.subTest(days=n):
                week = self.schedule(running_days=DAYS[-n:], automatic_speed_workouts=True)[0]
                self.assertLessEqual(sum(d.kind in SPEED for d in week.days), count)
                self.assertTrue(all(d.kind == WorkoutType.REST for d in week.days[:7-n]))

    def test_one_day_feasibility(self):
        with self.assertRaisesRegex(InfeasibleSchedule, "one running day"):
            self.schedule(running_days=["Sunday"])

    def test_quality_reduction_and_exact_segments(self):
        weeks = self.schedule(automatic_speed_workouts=True)
        for index, cap in [(0, "3"), (3, "1.5"), (12, "2.25"), (13, "1.8"), (14, "1.2")]:
            speed = [d for d in weeks[index].days if d.kind in SPEED]
            self.assertTrue(speed)
            for day in speed:
                self.assertLessEqual(day.quality, Decimal(cap))
                minimum = Decimal("1" if day.training_miles >= 5 else "0.5")
                self.assertGreaterEqual(min(day.warmup, day.cooldown), minimum)
                self.assertEqual(day.training_miles, day.warmup + day.quality + day.cooldown)

    def test_too_short_for_quality(self):
        week = self.schedule(starting_mileage=12, current_long_run=4,
                             speed_workout_days=["Tuesday"])[0]
        self.assertEqual(week.days[1].kind, WorkoutType.EASY)
        self.assertTrue(week.warnings)

    def test_configurable_limits(self):
        settings = WorkoutSettings(quality_weight=1, intervening_days=2)
        weeks = self.schedule(automatic_speed_workouts=True, settings=settings)
        hard = [day.day for w in weeks for day in w.days if day.kind in HARD]
        self.assertTrue(all((b - a).days > 2 for a, b in zip(hard, hard[1:])))

    def test_race_on_unselected_day_no_later_runs(self):
        race = self.schedule(running_days=["Monday", "Tuesday", "Wednesday", "Friday", "Sunday"],
                             race_day="Thursday", automatic_speed_workouts=True)[-1]
        self.assertEqual(race.days[3].kind, WorkoutType.RACE)
        self.assertTrue(all(d.kind == WorkoutType.REST for d in race.days[4:]))
        self.assertTrue(all(d.kind not in SPEED | {WorkoutType.LONG_RUN} for d in race.days))
        self.assertEqual(race.training_miles, Decimal("13.8"))
        self.assertEqual(race.race_miles, Decimal("26.2"))
        self.assertEqual(race.total_miles, 40)

    def test_monday_race_keeps_unallocated_target(self):
        race = self.schedule(long_run_day="Saturday", race_day="Monday")[-1]
        self.assertFalse(race.feasible)
        self.assertEqual(race.training_miles, 0)
        self.assertEqual(race.unallocated_miles, Decimal("13.8"))
        self.assertEqual(race.total_miles, Decimal("26.2"))
        self.assertTrue(race.warnings)

    def test_impossible_fixed_event_spacing(self):
        with self.assertRaisesRegex(InfeasibleSchedule, "race day"):
            self.schedule(race_day="Monday")

    def test_individual_limit_and_unallocated_training(self):
        week = self.schedule(non_long_run_limit=3)[0]
        self.assertFalse(week.feasible)
        self.assertEqual(week.unallocated_miles, 7)
        self.assertEqual(week.days[6].training_miles, 10)
        self.assertTrue(all(d.training_miles <= 3 for d in week.days[:-1]))
        self.assertTrue(week.warnings)

    def test_history_and_forecast_references_are_distinct(self):
        history = [CompletedSession(date(2026, 1, 3), 3)]
        weeks = self.schedule(sessions=history)
        first, second = weeks[0].days[:2]
        self.assertEqual(first.recent_completed_max, 3)
        self.assertIsNone(first.recent_forecast_max)
        self.assertLessEqual(first.training_miles, Decimal("3.3"))
        self.assertEqual(second.recent_forecast_max, first.training_miles)
        self.assertIsNone(weeks[5].days[0].recent_completed_max)
        self.assertEqual(len(history), 1)

    def test_quality_weight_is_redistributed_under_personal_limit(self):
        week = self.schedule(speed_workout_days=["Tuesday"], non_long_run_limit=4.5)[0]
        self.assertTrue(week.feasible)
        self.assertEqual(week.days[1].training_miles, Decimal("4.5"))
        self.assertEqual(week.training_miles, 35)

    def test_actual_day_is_not_added_to_forecast_history(self):
        history = [CompletedSession(date(2026, 1, 5), 6)]
        tuesday = self.schedule(sessions=history)[0].days[1]
        self.assertEqual(tuesday.recent_completed_max, 6)
        self.assertIsNone(tuesday.recent_forecast_max)

    def test_early_race_cannot_override_personal_limit(self):
        race = self.schedule(race_day="Tuesday", non_long_run_limit=6)[-1]
        self.assertEqual(race.training_miles, 6)
        self.assertEqual(race.unallocated_miles, Decimal("7.8"))
        self.assertEqual(race.days[1].race_miles, Decimal("26.2"))
        self.assertTrue(all(d.kind == WorkoutType.REST for d in race.days[2:]))

    def test_exact_totals_and_spacing(self):
        for taper in (2, 3):
            for duration in (4, 8, 15, 16, 18):
                with self.subTest(taper=taper, duration=duration):
                    weeks = self.schedule(taper=taper, weeks=duration, automatic_speed_workouts=True)
                    days = [d for w in weeks for d in w.days]
                    self.assertEqual(sum(d.kind == WorkoutType.RACE for d in days), 1)
                    self.assertFalse(any(a.kind in HARD and b.kind in HARD for a, b in zip(days, days[1:])))
                    for week in weeks:
                        self.assertEqual(len(week.days), 7)
                        self.assertTrue(week.feasible)
                        self.assertEqual(week.training_miles, week.target_training_miles)
                        self.assertTrue(all(d.training_miles >= 0 for d in week.days))
                        for d in week.days:
                            self.assertEqual(d.total_miles, d.easy_miles + d.warmup + d.quality
                                             + d.cooldown + d.race_miles)
