"""Check the training engine against the original planner behavior."""

import unittest

import training_engine as planner


class WeeklyPlanTests(unittest.TestCase):
    def setUp(self):
        # Each test starts with a fresh 16-week plan.
        self.plan = planner.calculate_weekly_plan(30, 50, 16)

    def test_weekly_progression(self):
        self.assertEqual([w["week"] for w in self.plan], list(range(1, 17)))
        self.assertEqual(
            [w["mileage"] for w in self.plan[:12]],
            [30, 32, 34, 30, 33, 36, 39, 35, 38, 41, 45, 49],
        )
        down_weeks = [w["week"] for w in self.plan if w["label"] == "Down Week"]
        self.assertEqual(down_weeks, [4, 8])

    def test_peak_taper_and_race_weeks(self):
        self.assertEqual(
            self.plan[12:],
            [
                {"week": 13, "label": "Peak Week", "mileage": 50, "long_run": 20},
                {"week": 14, "label": "Taper Week 1", "mileage": 42, "long_run": 10},
                {"week": 15, "label": "Taper Week 2", "mileage": 37, "long_run": 7},
                {"week": 16, "label": "Race Week", "mileage": 25, "long_run": None},
            ],
        )

    def test_long_run_cap(self):
        plan = planner.calculate_weekly_plan(40, 70, 16)
        self.assertEqual(max(w["long_run"] for w in plan[:-1]), 22)

    def test_overrides_change_only_selected_mileage(self):
        actual = planner.build_current_plan(30, 50, 16, {2: 31, 5: 32})
        # Week numbers start at 1, but list indexes start at 0.
        self.plan[1]["mileage"] = 31
        self.plan[4]["mileage"] = 32
        self.assertEqual(actual, self.plan)


class DailyMileageTests(unittest.TestCase):
    def test_rest_day_long_run_and_remainder(self):
        week = {"mileage": 30, "long_run": 9}
        daily = planner.allocate_daily_mileage(week, planner.DAYS, "Monday", "Sunday")
        # The first of five remaining days gets the extra mile.
        self.assertEqual(daily, {
            "Monday": 0, "Tuesday": 5, "Wednesday": 4, "Thursday": 4,
            "Friday": 4, "Saturday": 4, "Sunday": 9,
        })
        self.assertEqual(sum(daily.values()), 30)

    def test_race_week_without_long_run(self):
        week = {"mileage": 25, "long_run": None}
        daily = planner.allocate_daily_mileage(week, planner.DAYS, "Monday", "Sunday")
        self.assertEqual(daily["Monday"], 0)
        self.assertEqual(daily["Tuesday"], 5)
        self.assertEqual(daily["Sunday"], 4)
        self.assertEqual(sum(daily.values()), 25)


class PaceTests(unittest.TestCase):
    def test_format_pace(self):
        self.assertEqual(planner.format_pace(8.5), "8:30")
        self.assertEqual(planner.format_pace(8.05), "8:03")

    def test_seconds_round_up_to_next_minute(self):
        self.assertEqual(planner.format_pace(7.999), "8:00")

    def test_workout_paces(self):
        expected = {
            "Marathon": "8:00 / mile",
            "Recovery": "9:51 - 10:09 / mile",
            "Easy": "9:30 - 9:45 / mile",
            "Long Run": "9:00 - 9:18 / mile",
            "Tempo": "7:39 - 7:42 / mile",
            "Interval": "6:57 - 7:03 / mile",
        }
        for workout, pace in expected.items():
            with self.subTest(workout=workout):
                self.assertEqual(planner.workout_pace(workout, 8.0), pace)
